"""Pure event reducer and governance for v6. No filesystem or host calls."""
from __future__ import annotations

import copy
from datetime import datetime, timezone

from sjs_config import (prepare_config, RISKS, WORKFLOW_ONLY_POLICY, SJSError, capped_value, clean,
                        digest, effective_policy, human, merge, number,
                        parameter_constraints, policy_errors, require, within)
from sjs_pauses import PAUSE_CONTROLS, RECORD_ONLY, change_pause, require_unpaused
from sjs_resources import TRANSFERS, Occupancy, check_transfer, transfer
from sjs_review import REVIEW_SCHEMA, recorded_reviewer, report_contributors, require_reviewer, valid_id

STATUSES = ("ready", "doing", "awaiting_acceptance", "accepted", "failed", "cancelled")
TERMINAL = {"accepted", "failed", "cancelled"}
ROLES = {"orchestrator", "assessor", "worker", "reviewer", "committer", "recorder"}


def empty_state():
    return {"schema": "sjs-state/v6", "revision": 0, "config": {}, "tasks": {},
            "directions": {}, "route": None, "roles": {}, "knowledge": {},
            "commands": {}, "cursors": {}, "segments": {}, "sync": {},
            "halted": False, "tokens_used": 0}


def actor_record(value):
    require(isinstance(value, dict) and isinstance(value.get("id"), str) and value["id"].strip()
            and value.get("kind") in {"agent", "human"}, "ACTOR_REQUIRED")
    return value


def assessment(value, phase, actor, task=None):
    require(isinstance(value, dict), "ASSESSMENT_REQUIRED", phase=phase)
    data = copy.deepcopy(value)
    require(data.get("id") and isinstance(data["id"], str), "ASSESSMENT_ID_REQUIRED")
    data.setdefault("unknowns", [])
    data.setdefault("recovery_cost", "unspecified")
    data["by"] = actor_record(data.get("by", actor))
    require(data.get("score") is None or number(data["score"], 0, 100), "INVALID_SCORE")
    require(data.get("risk") in RISKS, "RISK_REQUIRED")
    require(data.get("conclusion") in {"pass", "blocking", "uncertain"}, "ASSESSMENT_CONCLUSION_REQUIRED")
    require(isinstance(data.get("evidence"), list), "EVIDENCE_REQUIRED")
    require(isinstance(data.get("unknowns"), list), "UNKNOWNS_REQUIRED")
    require(data.get("rationale") and "recovery_cost" in data, "ASSESSMENT_RATIONALE_REQUIRED")
    data["phase"] = phase
    if task:
        data["contract_version"] = task["contract_version"]
    return data


def has_evidence(refs):
    return isinstance(refs, list) and any(
        (isinstance(ref, str) and ref.strip()) or (isinstance(ref, dict) and ref) for ref in refs)


def decision(policy, phase, evaluated, actor, approval=None):
    if phase == "apply_direction" and policy.get("direction_must_pass"):
        if not evaluated or evaluated.get("conclusion") != "pass":
            return {"allowed": False, "reason": "direction_not_passed"}
        if not any(isinstance(ref, str) and ref.strip() or isinstance(ref, dict) and ref
                   for ref in evaluated.get("evidence", [])):
            return {"allowed": False, "reason": "evidence_missing"}
    if human(actor, approval):
        return {"allowed": True, "by": "human", "source": approval or actor["id"]}
    if phase in policy["confirm"]:
        return {"allowed": False, "reason": "human_decision"}
    if evaluated and evaluated.get("conclusion") == "blocking":
        return {"allowed": False, "reason": "assessment_blocked"}
    return {"allowed": True, "by": "agent"}


def task_by_id(state, task_id):
    require(task_id in state["tasks"], "TASK_NOT_FOUND", task_id=task_id)
    return state["tasks"][task_id]


def blocked_dependencies(state, task):
    return [ref for ref in task["depends_on"] if state["tasks"].get(ref, {}).get("status") != "accepted"]


def ancestors(state, task):
    chain = []
    while task.get("parent_id"):
        chain.append(task["parent_id"])
        task = task_by_id(state, task["parent_id"])
    return chain


def _validate_policy_change(base, updates, actor, approval, *, task_scope=False):
    require(isinstance(updates, dict), "INVALID_POLICY")
    require(not task_scope or WORKFLOW_ONLY_POLICY.isdisjoint(updates), "WORKFLOW_POLICY_ONLY")
    combined = merge(base, updates)
    require(not policy_errors(combined), "INVALID_POLICY", fields=policy_errors(combined))
    if not human(actor, approval):
        relaxed = not set(base["confirm"]).issubset(combined["confirm"])
        relaxed |= base.get("direction_must_pass", False) and not combined.get("direction_must_pass")
        relaxed |= not set(base.get("capped_parameters", [])).issubset(combined.get("capped_parameters", []))
        relaxed |= combined["max_retries"] > base["max_retries"]
        require(not relaxed, "POLICY_RELAXATION_REQUIRES_HUMAN")
    return combined


def _validate_existing_caps(cfg, tasks):
    if cfg["policy"].get("capped_parameters"):
        parameter_constraints(cfg)
        for task in tasks.values():
            parameter_constraints(cfg, task, tasks)


def _validate_radar_parameters(parameters):
    if "task_radar" not in parameters:
        return
    radar = parameters["task_radar"]
    require(isinstance(radar, dict), "INVALID_TASK_RADAR")
    if "estimated_hours" in radar:
        require(number(radar["estimated_hours"]) and radar["estimated_hours"] > 0,
                "INVALID_TASK_RADAR_ESTIMATE")
    if "difficulty" in radar:
        value = radar["difficulty"]
        require(number(value, .5, 5) and (2 * value) % 1 == 0, "INVALID_TASK_RADAR_DIFFICULTY")


def _validate_contract(contract):
    require(isinstance(contract, dict) and contract.get("goal"), "CONTRACT_GOAL_REQUIRED")
    checks = contract.get("checks")
    require(isinstance(checks, list) and checks, "CONTRACT_CHECKS_REQUIRED")
    ids = []
    for check in checks:
        require(isinstance(check, dict) and isinstance(check.get("id"), str) and check.get("description"), "INVALID_CHECK")
        require(isinstance(check.get("required", True), bool), "INVALID_CHECK")
        ids.append(check["id"])
    require(len(set(ids)) == len(ids), "DUPLICATE_CHECK")


def _validate_graph(state):
    visited, visiting = set(), set()
    def visit(key):
        require(key not in visiting, "DEPENDENCY_CYCLE", task_id=key)
        if key in visited:
            return
        visiting.add(key)
        task = state["tasks"][key]
        for ref in task["depends_on"]:
            require(ref in state["tasks"], "DEPENDENCY_NOT_FOUND", task_id=ref)
            require(ref not in ancestors(state, task), "ANCESTOR_DEPENDENCY")
            visit(ref)
        # Parent completion depends on required children, even if their edge
        # is not written in depends_on. Include it in cycle detection.
        for child in state["tasks"].values():
            if child.get("parent_id") == key and child.get("required", True):
                visit(child["id"])
        visiting.remove(key)
        visited.add(key)
    for key in state["tasks"]:
        visit(key)


def _check_scope(cfg, task, parent=None):
    auth = cfg["authorization"]
    scopes = parent["paths"] if parent else auth["paths"]
    tools = parent["tools"] if parent else auth["tools"]
    require(all(within(p, scopes, cfg["workspace"]) for p in task["paths"]), "PATH_NOT_AUTHORIZED")
    require(set(task["tools"]) <= set(tools), "TOOL_NOT_AUTHORIZED")


def _start_resources(state, task, occupancy=None):
    (occupancy or Occupancy(state)).check(task, ancestors(state, task))


def start_decision(state, task, actor, now, approval=None, *, occupancy=None, reacquire=False):
    """The common read/write decision. Callers prepare the template and overrides first."""
    require_unpaused(state, task)
    require(task is not None, "TASK_NOT_READY")
    if reacquire:
        require(task["status"] == "doing" and task.get("resource_yield"), "RESOURCES_NOT_YIELDED")
        _check_scope(state["config"], task)
    else:
        require(task["status"] == "ready", "TASK_NOT_READY")
    missing = blocked_dependencies(state, task)
    require(not missing, "DEPENDENCY_BLOCKED", dependencies=missing)
    require(all(state["tasks"][p]["status"] == "doing" for p in ancestors(state, task)), "PARENT_NOT_ACTIVE")
    _budget(state, now, task, reacquire=reacquire)
    policy = effective_policy(state["config"], task, state["tasks"])
    verdict = decision(policy, "start", task["assessments"].get("feasibility"), actor, approval)
    if verdict["allowed"]:
        _start_resources(state, task, occupancy)
    return verdict


def _budget(state, now, task, *, reacquire=False):
    cfg = state["config"]
    budget = cfg.get("budget", {})
    require(not state["halted"], "WORKFLOW_HALTED")
    if budget.get("deadline"):
        require(datetime.fromisoformat(now) <= datetime.fromisoformat(budget["deadline"]), "DEADLINE_EXCEEDED")
    if not reacquire and budget.get("max_tasks") is not None and not task.get("parent_id"):
        started = sum(bool(t.get("started_at")) and not t.get("parent_id") for t in state["tasks"].values())
        require(started < budget["max_tasks"], "TASK_BUDGET_EXHAUSTED")
    if budget.get("max_tokens") is not None:
        require(state["tokens_used"] < budget["max_tokens"], "TOKEN_BUDGET_EXHAUSTED")


def reduce_command(state, command, *, replay=False):
    """Reduce one durable envelope, validating only on its initial commit."""
    result = copy.deepcopy(state)
    operations = command["operations"]
    actor, now, seq = command["actor"], command["at"], command["seq"]
    outcomes = []
    for index, op in enumerate(operations):
        name = op.get("op")
        cfg = result["config"]
        task = result["tasks"].get(op.get("task_id"))
        if not replay:
            if name not in {"start", "accept", "apply_direction", "nest"} and name in cfg.get("policy", {}).get("confirm", []):
                require(human(actor, op.get("approval")), "HUMAN_CONFIRMATION_REQUIRED", operation=name)
            if op.get("requires_confirmation"):
                require(human(actor, op.get("approval")), "HUMAN_CONFIRMATION_REQUIRED", operation=name)
            if name == "block":
                # Persist an explicit pause. Old block events have no such semantics.
                require(task is not None, "TASK_NOT_ACTIVE")
                require(op.get("reason"), "REASON_REQUIRED")
                op["op"] = name = "pause"
                op.setdefault("pause_id", f"block-{seq}-{index}")
                op.setdefault("source", command["command_id"])
                op.setdefault("resume_when", "Confirm the recorded blocker is resolved")
            target = result["tasks"].get(op.get("parent_id")) if name == "create" else task
            if name not in RECORD_ONLY and name not in PAUSE_CONTROLS and name != "yield_resources":
                require_unpaused(result, target)
            if target and name not in PAUSE_CONTROLS and name not in TRANSFERS:
                if target.get("resource_yield") and name not in (RECORD_ONLY | {"cancel", "fail"}):
                    raise SJSError("RESOURCES_YIELDED", task_id=target["id"])
                if target.get("resource_epoch") and name not in {"flag_risk", "invalidate_role"}:
                    require(op.get("expected_epoch") == target["resource_epoch"], "STALE_RESOURCE_EPOCH")
        if name == "initialize":
            if not replay:
                require(result["revision"] == 0, "ALREADY_INITIALIZED")
            result["schema"] = command["schema"].replace("event", "state")
            result["config"] = copy.deepcopy(op["config"])
            result["run_hash"] = op["run_hash"]
        elif name == "migrate_v6":
            require(replay and result["schema"] == "sjs-state/v5"
                    and result["run_hash"] == op["source_hash"], "INVALID_MIGRATION")
            result["schema"] = "sjs-state/v6"
            result["config"] = copy.deepcopy(op["config"])
            result["run_hash"] = op["run_hash"]
            for key, current in result["tasks"].items():
                current["policy"] = copy.deepcopy(op["task_policies"][key])
            for binding in result["roles"].values():
                binding.update(status="invalid", reason="migrated")
        elif name == "create":
            key = op.get("task_id")
            parent = result["tasks"].get(op.get("parent_id"))
            policy = op.get("policy", {})
            if not replay:
                require(isinstance(key, str) and key.strip() and len(key) <= 160, "TASK_ID_REQUIRED")
                require(key not in result["tasks"], "TASK_EXISTS")
                _validate_contract(op.get("contract"))
                if op.get("parent_id"):
                    require(parent is not None and parent["status"] == "doing", "PARENT_NOT_ACTIVE")
                    require(parent.get("nesting_authorized"), "NESTING_NOT_AUTHORIZED")
                    require(len(ancestors(result, parent)) + 1 <= cfg["limits"]["max_depth"], "DEPTH_LIMIT")
                    require(sum(t.get("parent_id") == parent["id"] for t in result["tasks"].values()) < cfg["limits"]["max_children"], "CHILD_LIMIT")
                if "policy" in op:
                    _validate_policy_change(effective_policy(cfg, parent, result["tasks"]), policy,
                                            actor, op.get("approval"), task_scope=True)
                require(isinstance(op.get("parameters", {}), dict), "INVALID_PARAMETERS")
                _validate_radar_parameters(op.get("parameters", {}))
            scopes = parent if parent else cfg["authorization"]
            task = {"id": key, "title": op.get("title", op["contract"]["goal"]),
                    "contract": copy.deepcopy(op["contract"]), "contract_version": 1,
                    "depends_on": list(op.get("depends_on", [])), "parent_id": op.get("parent_id"),
                    "required": op.get("required", True), "status": "ready", "attempt": 0,
                    "policy": copy.deepcopy(policy),
                    "parameters": clean(op.get("parameters", {})),
                    "policy_source": op.get("approval") or actor, "policy_revision": seq,
                    "paths": list(op.get("paths", scopes["paths"])), "tools": list(op.get("tools", scopes["tools"])),
                    "resources": sorted(set(op.get("resources", [])) | set((parent or {}).get("resources", []))),
                    "domain": op.get("domain", (parent or {}).get("domain", "default")),
                    "assessments": {}, "used_assessment_ids": [], "candidate": None,
                    "candidate_versions": [], "reviewers": [], "contributors": [],
                    "overrides": op.get("overrides", []), "revision": seq, "created_at": now}
            if not replay:
                _check_scope(cfg, task, parent)
                require(isinstance(task["required"], bool), "INVALID_REQUIRED_FLAG")
                parameter_constraints(cfg, {**task, "parameters": op.get("parameters", {})}, result["tasks"])
            result["tasks"][key] = task
        elif name == "assess":
            if not replay:
                require(task is not None and task["status"] not in TERMINAL, "TASK_NOT_ACTIVE")
                require(op.get("phase") in {"feasibility", "acceptance"}, "INVALID_ASSESSMENT_PHASE")
            phase = op["phase"]
            data = assessment(op["assessment"], phase, actor, task) if not replay else copy.deepcopy(op["assessment"])
            if not replay:
                require(data["id"] not in task["used_assessment_ids"], "ASSESSMENT_ID_REUSED")
                op.pop("reuse_contributors", None)
                if phase == "acceptance":
                    # Check the submitted identity and version before defaults
                    # can substitute the controller or the current contract.
                    extra = require_reviewer(result, task, op["assessment"])
                    data["review_schema"] = REVIEW_SCHEMA
                    if extra:
                        op["reuse_contributors"] = sorted(extra)
                elif "contract_version" in op["assessment"]:
                    require(op["assessment"]["contract_version"] == task["contract_version"], "STALE_CONTRACT")
                op["assessment"] = copy.deepcopy(data)
            if phase == "acceptance" and data.get("review_schema") == REVIEW_SCHEMA and op.get("reuse_contributors"):
                task["contributors"] = sorted(set(task["contributors"]).union(op["reuse_contributors"]))
                pinned = task["candidate"].setdefault("reuse_from", [])
                for ref in data["reuse_from"]:
                    if ref not in pinned:
                        pinned.append(copy.deepcopy(ref))
            task["assessments"][phase] = data
            task["used_assessment_ids"].append(data["id"])
        elif name == "start":
            verdict = op["verdict"] if replay else start_decision(result, task, actor, now, op.get("approval"))
            op["verdict"] = verdict
            if verdict["allowed"]:
                task.update(status="doing", started_at=now, blocked_reason=None)
            else:
                task["blocked_reason"] = verdict["reason"]
            outcomes.append({"task_id": task["id"], "decision": verdict})
        elif name in TRANSFERS:
            if not replay:
                require(len(operations) == 1, "RESOURCE_TRANSFER_MUST_BE_SINGLE")
                check_transfer(result, task, op)
                if name == "reacquire_resources":
                    verdict = start_decision(result, task, actor, now, op.get("approval"), reacquire=True)
                    require(verdict["allowed"], "RESOURCE_RESUME_DENIED", reason=verdict.get("reason"))
            outcomes.append(transfer(result, task, op, seq))
        elif name == "report":
            if not replay:
                require(task is not None and task["status"] in {"doing", "awaiting_acceptance"}, "TASK_NOT_DOING")
                children = [t["id"] for t in result["tasks"].values() if t.get("parent_id") == task["id"] and t["required"] and t["status"] != "accepted"]
                require(not children, "CHILDREN_NOT_ACCEPTED", children=children)
                require(op.get("candidate_version") and op["candidate_version"] not in task["candidate_versions"], "CANDIDATE_VERSION_REUSED")
                require(isinstance(op.get("evidence"), list) and op["evidence"], "CANDIDATE_EVIDENCE_REQUIRED")
                op["contributors"] = sorted(report_contributors(result, task, op, actor))
                op["review_schema"] = REVIEW_SCHEMA
            contributor = op.get("by", actor)["id"]
            task["contributors"] = sorted(set(task["contributors"]) | {contributor} | set(op.get("contributors", [])))
            task["candidate_versions"].append(op["candidate_version"])
            task["candidate"] = {"version": op["candidate_version"], "contract_version": task["contract_version"],
                                 "evidence": copy.deepcopy(op["evidence"]), "summary": op.get("summary", "")}
            if op.get("review_schema") == REVIEW_SCHEMA and op.get("reuse_from"):
                task["candidate"]["reuse_from"] = copy.deepcopy(op["reuse_from"])
            if "environment" in op:
                task["candidate"]["environment"] = copy.deepcopy(op["environment"])
            task["assessments"].pop("acceptance", None)
            task.update(status="awaiting_acceptance", blocked_reason=None)
        elif name == "accept":
            data = (task or {}).get("assessments", {}).get("acceptance")
            if not replay:
                require(task is not None and task["status"] == "awaiting_acceptance", "NOT_AWAITING_ACCEPTANCE")
                require(data is not None, "ACCEPTANCE_ASSESSMENT_REQUIRED")
                require(data["candidate_version"] == task["candidate"]["version"] and data["contract_version"] == task["contract_version"], "STALE_ACCEPTANCE")
                require_reviewer(result, task, data, recorded=True)
                require(data["conclusion"] == "pass", "ACCEPTANCE_NOT_PASSED")
                checks = data.get("checks", {})
                for check in task["contract"]["checks"]:
                    if check.get("required", True):
                        observed = checks.get(check["id"], {})
                        require(observed.get("status") == "passed" and has_evidence(observed.get("evidence")), "REQUIRED_CHECK_NOT_PASSED", check_id=check["id"])
                children = [t["id"] for t in result["tasks"].values() if t.get("parent_id") == task["id"] and t["required"] and t["status"] != "accepted"]
                require(not children, "CHILDREN_NOT_ACCEPTED", children=children)
                require(not blocked_dependencies(result, task), "DEPENDENCY_BLOCKED")
            verdict = op.get("verdict") if replay else decision(effective_policy(cfg, task, result["tasks"]), "accept", data, actor, op.get("approval"))
            op["verdict"] = verdict
            if verdict["allowed"]:
                task.update(status="accepted", accepted_at=now, closed_at=now, blocked_reason=None,
                            accepted_version=task["candidate"]["version"], learning=op.get("learning", "none"))
                for child in result["tasks"].values():
                    if child["status"] not in TERMINAL and task["id"] in ancestors(result, child):
                        child.update(status="cancelled", closed_at=now, revision=seq,
                                     last_feedback="Parent accepted; unfinished optional scope cancelled", recovery="Preserve optional results for a separately authorized task.")
            else:
                task["blocked_reason"] = verdict["reason"]
            outcomes.append({"task_id": task["id"], "decision": verdict})
        elif name in {"reject", "fail", "cancel"}:
            if not replay:
                require(task is not None and task["status"] not in TERMINAL, "TASK_NOT_ACTIVE")
                require(op.get("reason"), "REASON_REQUIRED")
            if name == "reject":
                if not replay:
                    require(task["status"] == "awaiting_acceptance", "NOT_AWAITING_ACCEPTANCE")
                reviewer = recorded_reviewer(task["assessments"].get("acceptance", {}))
                if reviewer.get("id"):
                    task["reviewers"].append(reviewer["id"])
                    if reviewer.get("principal_id") and reviewer["principal_id"] != reviewer["id"]:
                        task["reviewers"].append(reviewer["principal_id"])
                if task["attempt"] < effective_policy(cfg, task, result["tasks"])["max_retries"]:
                    task.update(status="doing", attempt=task["attempt"] + 1, blocked_reason=None)
                else:
                    task.update(status="failed", closed_at=now)
            else:
                task.update(status="failed" if name == "fail" else "cancelled", closed_at=now)
            task["last_feedback"] = op["reason"]
            task["preserved_results"] = op.get("preserved_results", (task.get("candidate") or {}).get("evidence", []))
            task["recovery"] = op.get("recovery", "Preserve artifacts; do not reset or stash shared changes.")
            if task["status"] in {"failed", "cancelled"}:
                task["learning"] = op.get("learning", "none")
                if task["status"] == "failed" and effective_policy(cfg, task, result["tasks"])["on_failure"] == "stop":
                    result["halted"] = True
                for child in result["tasks"].values():
                    if child["status"] not in TERMINAL and task["id"] in ancestors(result, child):
                        child.update(status="cancelled", closed_at=now, revision=seq, last_feedback="Parent " + task["status"],
                                     recovery="Preserve child results; parent is no longer executable.")
                failed = task
                while failed.get("parent_id") and failed.get("required", True):
                    parent = result["tasks"][failed["parent_id"]]
                    if parent["status"] in TERMINAL:
                        break
                    parent.update(status="failed", closed_at=now, revision=seq,
                                  last_feedback="Required child did not complete: " + failed["id"],
                                  preserved_results=(parent.get("candidate") or {}).get("evidence", []),
                                  recovery="Preserve branch results; create a new explicitly scoped contract if needed.")
                    if effective_policy(cfg, parent, result["tasks"])["on_failure"] == "stop":
                        result["halted"] = True
                    for child in result["tasks"].values():
                        if child["status"] not in TERMINAL and parent["id"] in ancestors(result, child):
                            child.update(status="cancelled", closed_at=now, revision=seq,
                                         last_feedback="Required sibling failed; branch cannot complete", recovery="Preserve branch results.")
                    failed = parent
        elif name == "revise_contract":
            if not replay:
                require(task is not None and task["status"] not in TERMINAL, "TASK_NOT_ACTIVE")
                _validate_contract(op.get("contract"))
                require(op.get("reason"), "REASON_REQUIRED")
                require(not any((task["id"] in t["depends_on"] or t.get("parent_id") == task["id"]) and t.get("started_at") for t in result["tasks"].values()), "DOWNSTREAM_ALREADY_STARTED")
                old = {c["id"]: c for c in task["contract"]["checks"] if c.get("required", True)}
                new = {c["id"]: c for c in op["contract"]["checks"] if c.get("required", True)}
                if any(k not in new or old[k] != new[k] for k in old):
                    require(human(actor, op.get("approval")), "REQUIRED_CHECK_CHANGE_REQUIRES_HUMAN")
                if task["contract"]["goal"] != op["contract"]["goal"]:
                    require(human(actor, op.get("approval")), "GOAL_CHANGE_REQUIRES_HUMAN")
            task["contract"] = copy.deepcopy(op["contract"])
            task["contract_version"] += 1
            task["candidate"] = None
            task["assessments"] = {}
            task["contract_change_reason"] = op["reason"]
            if task.get("started_at"):
                task["status"] = "doing"
        elif name == "patch":
            if not replay:
                require(task is not None and task["status"] == "accepted", "PATCH_REQUIRES_ACCEPTED_TASK")
                require(op.get("summary") and op.get("evidence"), "PATCH_EVIDENCE_REQUIRED")
                require(not any(k in op for k in ("contract", "candidate_version", "policy", "status")), "PATCH_CANNOT_CHANGE_CONTRACT")
            task["last_patch"] = {"summary": op["summary"], "evidence": op["evidence"], "seq": seq}
        elif name in {"pause", "release_pause"}:
            outcomes.append(change_pause(result, op, actor, seq, replay=replay))
        elif name == "block":  # Historical v5 advisory, replay only.
            task["blocked_reason"] = op["reason"]
        elif name == "progress":
            if not replay:
                require(task is not None and task["status"] not in TERMINAL, "TASK_NOT_ACTIVE")
                require(isinstance(op.get("summary"), str) and op["summary"].strip(), "PROGRESS_SUMMARY_REQUIRED")
                for key in ("questions", "decisions", "next_steps"):
                    require(isinstance(op.get(key, []), list), "INVALID_PROGRESS", field=key)
            task["progress"] = {"summary": op["summary"], "questions": op.get("questions", []),
                                "decisions": op.get("decisions", []), "next_steps": op.get("next_steps", []), "seq": seq}
            if command.get("schema") == "sjs-event/v6":
                if "direction_trigger" in op:
                    trigger = op["direction_trigger"]
                    require(trigger in ("stalled", "external_dependency", "rewrite", "evidence_conflict"),
                            "INVALID_DIRECTION_TRIGGER")
                    task["direction_review"] = {"trigger": trigger, "seq": seq, "summary": op["summary"],
                                                "next_steps": op.get("next_steps", [])}
                if "direction_resolution" in op:
                    require(task.get("direction_review") and valid_id(op["direction_resolution"])
                            and "direction_trigger" not in op, "INVALID_DIRECTION_RESOLUTION")
                    task.pop("direction_review")
                    task["progress"]["direction_resolution"] = op["direction_resolution"]
                task["progress"].update(contract_version=task["contract_version"],
                                        candidate_version=(task.get("candidate") or {}).get("version"))
        elif name == "set_policy":
            base = effective_policy(cfg, task, result["tasks"])
            if not replay:
                require("task_id" not in op or task is not None, "TASK_NOT_FOUND")
                _validate_policy_change(base, op.get("policy"), actor, op.get("approval"), task_scope=task is not None)
            if task:
                task["policy"] = merge(task["policy"], op["policy"])
                task["policy_source"] = op.get("approval") or actor
                task["policy_revision"] = seq
            else:
                cfg["policy"] = merge(cfg["policy"], op["policy"])
                cfg["policy_revision"] = seq
                if not replay and "capped_parameters" in op["policy"]:
                    _validate_existing_caps(cfg, result["tasks"])
        elif name == "nest":
            if not replay:
                require(task is not None and task["status"] == "doing", "TASK_NOT_DOING")
                require(op.get("reason"), "NESTING_REASON_REQUIRED")
            data = task["assessments"].get("feasibility")
            verdict = op.get("verdict") if replay else decision(effective_policy(cfg, task, result["tasks"]), "nest", data, actor, op.get("approval"))
            op["verdict"] = verdict
            task["nesting_authorized"] = verdict["allowed"]
            task["nesting_reason"] = op["reason"]
            outcomes.append({"task_id": task["id"], "decision": verdict})
        elif name == "assess_direction":
            data = assessment(op["assessment"], "direction", actor) if not replay else copy.deepcopy(op["assessment"])
            if not replay:
                require(data["id"] not in result["directions"], "ASSESSMENT_ID_REUSED")
                require(data.get("route") and data.get("candidates"), "DIRECTION_OPTIONS_REQUIRED")
                data["goal"] = cfg["goal"]
                op["assessment"] = copy.deepcopy(data)
            result["directions"][data["id"]] = data
        elif name == "apply_direction":
            data = result["directions"].get(op.get("assessment_id"))
            if not replay:
                require(data is not None and data.get("goal") == cfg["goal"], "DIRECTION_ASSESSMENT_REQUIRED")
            verdict = op.get("verdict") if replay else decision(cfg["policy"], "apply_direction", data, actor, op.get("approval"))
            op["verdict"] = verdict
            if verdict["allowed"]:
                result["route"] = {"assessment_id": data["id"], "route": data["route"], "seq": seq}
            outcomes.append({"decision": verdict})
        elif name == "assign_role":
            slot = op.get("slot")
            if not replay:
                require(slot and op.get("role") in ROLES and op.get("domain") and op.get("handle") and op.get("host_session"), "ROLE_BINDING_REQUIRED")
                require("principal_id" not in op or valid_id(op["principal_id"]), "INVALID_PRINCIPAL_ID")
                op["review_schema"] = REVIEW_SCHEMA
                if task and op["role"] == "worker" and "model" in op:
                    require(task["status"] not in TERMINAL, "TASK_NOT_ACTIVE")
                    require(isinstance(op["model"], str) and 0 < len(op["model"].strip()) <= 70,
                            "INVALID_WORKER_MODEL")
                if cfg.get("budget", {}).get("max_active_agents") is not None:
                    active = sum(v["status"] == "active" and k != slot for k, v in result["roles"].items())
                    require(active < cfg["budget"]["max_active_agents"], "AGENT_BUDGET_EXHAUSTED")
            result["roles"][slot] = {k: op[k] for k in ("role", "domain", "handle", "host_session")}
            if op.get("review_schema") == REVIEW_SCHEMA and "principal_id" in op:
                result["roles"][slot]["principal_id"] = op["principal_id"]
            if task and op["role"] == "worker" and isinstance(op.get("model"), str):
                result["roles"][slot].update(task_id=task["id"], attempt=task["attempt"],
                                             contract_version=task["contract_version"], model=op["model"].strip())
            result["roles"][slot].update(status="active", definition_version=2 if command.get("schema") == "sjs-event/v6" else 1, seq=seq)
        elif name == "set_overrides":
            if not replay:
                require(op.get("reason"), "OVERRIDE_REASON_REQUIRED")
            if task:
                task["overrides"] = copy.deepcopy(op["overrides"])
            else:
                cfg["overrides"] = copy.deepcopy(op["overrides"])
        elif name == "set_parameters":
            target = task if task is not None else cfg
            if not replay:
                require("task_id" not in op or task is not None, "TASK_NOT_FOUND")
                require(isinstance(op.get("parameters"), dict) and op.get("reason"), "INVALID_PARAMETERS")
                _validate_radar_parameters(op["parameters"])
                for pointer in cfg["policy"].get("capped_parameters", []):
                    updated = capped_value(op["parameters"], pointer)
                    previous = capped_value(target.get("parameters", {}), pointer)
                    if updated is not None and previous is not None and updated > previous:
                        require(human(actor, op.get("approval")), "POLICY_RELAXATION_REQUIRES_HUMAN", pointer=pointer)
            target["parameters"] = merge(target.get("parameters", {}), clean(op["parameters"]))
            target["parameters_revision"] = seq
            if not replay:
                _validate_existing_caps(cfg, result["tasks"])
        elif name == "invalidate_role":
            if not replay:
                require(op.get("slot") in result["roles"] and op.get("reason"), "ROLE_NOT_FOUND")
            result["roles"][op["slot"]].update(status="invalid", reason=op["reason"])
        elif name == "set_modules":
            if not replay:
                require(human(actor, op.get("approval")), "MODULE_CHANGE_REQUIRES_HUMAN")
                require(isinstance(op.get("modules"), dict) and op["modules"], "INVALID_MODULES")
                updates = {k: op[k] for k in ("modules", "estimates", "feishu") if k in op}
                if "feishu" in updates and result["sync"]:
                    require(updates["feishu"] == cfg.get("feishu"), "BOUND_TARGET_CHANGE")
                merged = {**cfg, **updates, "modules": {**cfg["modules"], **updates["modules"]}}
                prepared = prepare_config(merged)
                require(prepared["ok"], "INVALID_MODULES", missing=prepared.get("missing"))
                for key in updates:
                    op[key] = prepared["config"][key]
            for key in ("modules", "estimates", "feishu"):
                if key in op:
                    cfg[key] = copy.deepcopy(op[key])
        elif name == "flag_risk":
            risks = result.setdefault("evidence_risks", {})
            if not replay:
                require(task and task.get("candidate") and valid_id(op.get("id")) and op["id"] not in risks,
                        "INVALID_EVIDENCE_RISK")
                require(op.get("reason") and op.get("evidence"), "RISK_EVIDENCE_REQUIRED")
            risks[op["id"]] = {"task_id": task["id"], "contract_version": task["contract_version"],
                               "candidate_version": task["candidate"]["version"], "seq": seq,
                               "reason": op["reason"], "evidence": copy.deepcopy(op["evidence"])}
        elif name == "resolve_risk":
            risk = result.get("evidence_risks", {}).get(op.get("id"))
            require(risk and not risk.get("resolution") and op.get("reason")
                    and op.get("evidence"), "INVALID_RISK_RESOLUTION")
            risk["resolution"] = {"seq": seq, "by": actor, "reason": op["reason"],
                                  "evidence": copy.deepcopy(op["evidence"])}
        elif name == "knowledge":
            if not replay:
                require(op.get("id") and op.get("text") and op.get("evidence"), "KNOWLEDGE_EVIDENCE_REQUIRED")
                require(isinstance(op.get("tags", []), list), "INVALID_TAGS")
            for old in op.get("replaces", []):
                result["knowledge"].pop(old, None)
            result["knowledge"][op["id"]] = {k: copy.deepcopy(op.get(k)) for k in ("text", "evidence", "tags", "task_id")}
        elif name == "timing":
            if not replay:
                require(cfg["modules"]["estimates"] and task is not None, "ESTIMATES_DISABLED_OR_TASK_MISSING")
                sample = op["sample"]
                previous = task.get("timing", {}).get(sample["id"])
                if previous and previous.get("thread_id"):
                    require((previous.get("thread_id"), previous.get("turn_id")) == (sample.get("thread_id"), sample.get("turn_id")), "TIMING_CONTEXT_CHANGED")
                if sample.get("thread_id"):
                    for other in result["tasks"].values():
                        for key, old in other.get("timing", {}).items():
                            if (other["id"], key) != (task["id"], sample["id"]):
                                require((old.get("thread_id"), old.get("turn_id")) != (sample["thread_id"], sample["turn_id"]), "DUPLICATE_TIMING_CONTEXT")
            task.setdefault("timing", {})[op["sample"]["id"]] = copy.deepcopy(op["sample"])
        elif name == "estimate":
            if not replay:
                require(cfg["modules"]["estimates"] and task is not None, "ESTIMATES_DISABLED_OR_TASK_MISSING")
                require(number(op.get("hours")) and op.get("source"), "INVALID_ESTIMATE")
            task["estimate"] = {"hours": op["hours"], "source": op["source"], "group": op.get("group", "default")}
            task.setdefault("initial_estimate", copy.deepcopy(task["estimate"]))
        elif name == "sync_receipt":
            if not replay:
                require(cfg["modules"]["feishu"], "FEISHU_DISABLED")
            result["sync"].update(copy.deepcopy(op["receipt"]))
        elif name == "usage":
            if not replay:
                require(number(op.get("tokens")) and op.get("source"), "INVALID_USAGE")
            result["tokens_used"] += op["tokens"]
        elif name == "rebind_template":
            if not replay:
                require(human(actor, op.get("approval")) and op.get("reason"), "TEMPLATE_REBIND_REQUIRES_HUMAN")
            cfg["template"] = copy.deepcopy(op["template"])
        elif name == "resume":
            if not replay:
                require(human(actor, op.get("approval")), "RESUME_REQUIRES_HUMAN")
            result["halted"] = False
        else:
            raise SJSError("UNKNOWN_OPERATION", operation=name)
        if not replay and name in {"accept", "reject", "fail", "cancel"}:
            # A parent close or a required sibling failure may cancel a paused
            # branch indirectly. Reject the whole uncommitted envelope.
            for pause in result.get("pauses", {}).values():
                owner = result["tasks"].get(pause["task_id"])
                if owner and owner["status"] in TERMINAL:
                    require_unpaused(result, owner)
        if task is not None:
            task["revision"] = seq
            task["updated_at"] = now
    if not replay:
        _validate_graph(result)
    result["revision"] = seq
    result["commands"][command["command_id"]] = {"seq": seq, "request_hash": command["request_hash"], "outcomes": outcomes}
    result["updated_at"] = now
    return result, outcomes
