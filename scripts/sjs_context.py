"""Bounded role-specific context from projections, never evidence contents."""
from __future__ import annotations

import copy
import json
import re

from sjs_config import (ROOT, canonical, effective_parameters, effective_policy,
                        parameter_constraints, require, same_template, template_identity)
from sjs_model import ancestors, blocked_dependencies, has_evidence
from sjs_pauses import active_pauses
from sjs_preflight import preflight, summary
from sjs_review import reviewer_check


def _select_recovery_task(state, task_id):
    tasks = state["tasks"]
    if task_id is not None:
        require(task_id in tasks, "TASK_NOT_FOUND", task_id=task_id)
        return tasks[task_id], {"reason": "explicit", "active_leaf_ids": []}
    active = [task for task in tasks.values() if task["status"] in {"doing", "awaiting_acceptance"}]
    parents = {parent for task in active for parent in ancestors(state, task)}
    leaves = [task["id"] for task in active if task["id"] not in parents]
    # A parked owner is visible in the summary, but must not displace a live worker.
    leaves = [key for key in leaves if not tasks[key].get("resource_yield")] or leaves
    if len(leaves) == 1:
        return tasks[leaves[0]], {"reason": "active_leaf", "active_leaf_ids": leaves}
    reason = "multiple_active_leaves" if leaves else "no_active_task"
    return None, {"reason": reason, "active_leaf_ids": leaves}


# Identify explicit statements in legacy progress only as clues for human review.
# Neither text classification nor this read-only view authorizes dispatch.
_PAUSE_REPORT = re.compile(
    r"^(?:用户(?:已(?:经)?)?(?:明确)?(?:要求|指示)?(?:暂停|停止派工)|"
    r"user (?:(?:has|explicitly) )*(?:paused|requested (?:a )?pause)|"
    r"(?:please )?stop dispatch)(?=$|[\s，。；;：:,!.])", re.IGNORECASE)
_RESUMED_REPORT = re.compile(
    r"[，。；;,!.]\s*(?:(?:但|随后|现)?(?:用户已(?:经)?(?:明确)?(?:要求)?恢复(?:派工|工作|执行)?|"
    r"(?:已)?(?:解除|取消|撤销)暂停)(?=$|[\s，。；;,.!])|"
    r"(?:but )?(?:user (?:has )?resumed|(?:work|dispatch) (?:has )?resumed|"
    r"pause (?:lifted|revoked))\b)", re.IGNORECASE)


def _dispatch(state, task):
    sources = []
    statuses = set()

    def note(status, task_id, field, value):
        statuses.add(status)
        sources.append({"scope": "workflow" if task_id is None else "task", "task_id": task_id,
                        "field": field, "value": copy.deepcopy(value)})

    if state["halted"]:
        note("halted", None, "halted", True)
    for pause in active_pauses(state, task):
        note("paused", pause["task_id"], "pause", pause)
    scopes = [(None, state["config"])]
    if task:
        scopes.extend((key, state["tasks"][key]) for key in reversed(ancestors(state, task)))
        scopes.append((task["id"], task))
    for task_id, owner in scopes:
        marker = owner.get("parameters", {}).get("recovery_pause")
        if isinstance(marker, dict) and isinstance(marker.get("source"), str) and marker["source"].strip():
            if isinstance(marker.get("paused"), bool):
                note("paused" if marker["paused"] else "unverified", task_id,
                     "parameters.recovery_pause", {"paused": marker["paused"], "source": marker["source"]})
        if owner.get("blocked_reason"):
            note("blocked", task_id, "blocked_reason", owner["blocked_reason"])
        if owner.get("status") in {"accepted", "failed", "cancelled"}:
            continue
        progress = owner.get("progress", {})
        statements = [progress.get("summary", ""), *progress.get("decisions", [])]
        for statement in statements:
            if (isinstance(statement, str) and _PAUSE_REPORT.match(statement.strip())
                    and not _RESUMED_REPORT.search(statement)):
                note("review_pause", task_id, "progress", statement)
    status = next((key for key in ("halted", "paused", "review_pause", "blocked") if key in statuses),
                  "unverified")
    return {"allowed": False, "status": status, "sources": sources,
            "hard_paused": any(item["field"] == "pause" for item in sources)}


def project_pointer(payload, pointer, *, keys_only=False):
    """Select an exact full-view value; object keys are opaque, including '/' and '~'."""
    require(not pointer or pointer.startswith("/"), "INVALID_JSON_POINTER", pointer=pointer)
    value = payload
    for token in pointer.split("/")[1:]:
        require(not re.search(r"~(?![01])", token), "INVALID_JSON_POINTER", pointer=pointer)
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, list):
            require(re.fullmatch(r"0|[1-9][0-9]*", key) and len(key) <= len(str(len(value)))
                    and int(key) < len(value), "POINTER_NOT_FOUND", pointer=pointer)
            value = value[int(key)]
        else:
            require(isinstance(value, dict) and key in value, "POINTER_NOT_FOUND", pointer=pointer)
            value = value[key]
    result = {"revision": payload["revision"], "task_id": payload["task_id"], "pointer": pointer}
    if keys_only:
        require(isinstance(value, dict), "POINTER_OBJECT_REQUIRED", pointer=pointer)
        result["keys"] = sorted(value)
    else:
        result["value"] = value
    return result


def evidence_summary(task):
    """Separate signed observations from progress and unreviewed claims."""
    candidate = task.get("candidate") or {}
    review = task.get("assessments", {}).get("acceptance", {})
    current = (candidate and review.get("candidate_version") == candidate["version"]
               and review.get("contract_version") == task["contract_version"]
               and task["status"] in {"awaiting_acceptance", "accepted"})
    observed = review.get("checks", {}) if current else {}
    verified, missing = {}, []
    for check in task["contract"]["checks"]:
        key = check["id"]
        row = observed.get(key, {}) if isinstance(observed, dict) else {}
        if isinstance(row, dict) and row.get("status") == "passed" and has_evidence(row.get("evidence")):
            verified[key] = row["evidence"]
        elif check.get("required", True):
            missing.append(key)
    progress = task.get("progress", {})
    linked = (task["status"] not in {"accepted", "failed", "cancelled"}
              and progress.get("contract_version") == task["contract_version"]
              and progress.get("candidate_version") == candidate.get("version"))
    return {"verified_checks": verified, "unverified_required": missing,
            "progress_scope": "current_note" if linked else "historical_note" if progress else "none",
            "next_steps": progress.get("next_steps", []) if linked else []}


def _brief(payload):
    """Decision-only view. Keep authority and risks intact, leave execution details in full."""
    brief = {key: payload[key] for key in (
        "revision", "task_id", "selection", "dispatch", "preflight", "stop_at", "goal",
        "authorization", "constraints", "policy", "limits", "budget", "halted", "evidence_risks",
        "direction_reviews", "migration_required", "rebind_required", "full_view_args", "warnings")}
    brief.update(schema="sjs-summary/v1", task=None)
    if "changes" in payload:
        brief["changes"] = payload["changes"]
    task = payload["task"]
    if task:
        item = brief["task"] = {key: task[key] for key in (
            "id", "title", "status", "contract_version", "accepted_version", "blocked_by",
            "preflight", "resource_review") if key in task}
        if task.get("last_feedback") and task["status"] != "accepted":
            item["last_feedback"] = task["last_feedback"]
        item["goal"] = task["contract"]["goal"]
        item["unverified_required"] = task["evidence_summary"]["unverified_required"]
        if task.get("progress"):
            item["progress"] = {k: task["progress"][k] for k in ("summary", "questions", "next_steps")
                                if task["progress"].get(k)}
        if task.get("candidate"):
            item["candidate"] = {k: task["candidate"][k] for k in ("version", "summary") if k in task["candidate"]}
    # Ambiguous recovery must retain the reasons and pauses of other active leaves.
    if payload["selection"]["reason"] == "multiple_active_leaves":
        brief["active_leaves"] = payload["menu"]
    return brief


def build_context(state, *, task_id=None, role="orchestrator", domain=None,
                  host_session=None, since=None, max_chars=None, handoff=False, view="full", root=None):
    definitions = json.loads((ROOT / "roles.json").read_text(encoding="utf-8"))
    require(role in definitions and role != "version", "UNKNOWN_ROLE")
    tasks, cfg = state["tasks"], state["config"]
    require(view in {"full", "recovery", "summary"}, "INVALID_CONTEXT_VIEW")
    recovery_view = view != "full"
    if recovery_view:
        task, selection = _select_recovery_task(state, task_id)
    elif task_id is not None:
        require(task_id in tasks, "TASK_NOT_FOUND", task_id=task_id)
        task = tasks[task_id]
    else:
        task = next((t for t in tasks.values() if t["status"] in {"doing", "awaiting_acceptance"}), None)
    domain = domain or (task or {}).get("domain", "default")
    candidates = [r for r in state["roles"].values() if r["status"] == "active" and r["role"] == role and r["domain"] == domain
                  and r["definition_version"] == definitions["version"] and r["host_session"] == host_session]
    if role == "reviewer":
        candidates = [r for r in candidates if task and reviewer_check(state, {
            "task_id": task["id"], "contract_version": task["contract_version"],
            "candidate_version": (task.get("candidate") or {}).get("version"),
            "by": {"id": r["handle"], "kind": "agent", "principal_id": r.get("principal_id")},
        })["eligible"]]
    reuse = {"action": "reuse", "handle": candidates[-1]["handle"], "validate_with_host": True} if candidates else {
        "action": "spawn", "reason": "No eligible handle in the current host session; use this handoff as initialization."}
    if role == "reviewer" and not candidates:
        reuse = {"action": "check_lead", "reason": "Run reviewer-check for the lead before assigning another reviewer."}
    if role == "orchestrator" and not candidates:
        reuse = {"action": "current", "reason": "Use the current lead. Verify independence before reviewing."}
    report = preflight(state, root=root, peers=False)
    dispatch = _dispatch(state, task)
    if task and task.get("resource_yield") and task["status"] == "doing" and dispatch["status"] == "unverified":
        dispatch["status"] = "resources_yielded"
    if dispatch["status"] != "unverified":
        reuse = {"action": "wait", "reason": dispatch["status"]}
    payload = {"schema": "sjs-context/v6", "revision": state["revision"], "task_id": (task or {}).get("id"),
               "preflight": summary(report), "dispatch": dispatch, "stop_at": (task or {}).get("contract", {}).get("stop_at", cfg.get("stop_at")),
               "evidence_risks": {k: v for k, v in state.get("evidence_risks", {}).items() if "resolution" not in v},
               "direction_reviews": {k: t["direction_review"] for k, t in tasks.items()
                                     if t.get("direction_review") and t["status"] not in {"accepted", "failed", "cancelled"}},
               "migration_required": state["schema"] == "sjs-state/v5",
               "goal": cfg["goal"], "authorization": cfg["authorization"], "workspace": cfg["workspace"],
               "constraints": cfg.get("constraints", []), "policy": effective_policy(cfg, task, tasks),
               "limits": cfg["limits"], "budget": cfg.get("budget", {}), "halted": state["halted"],
               "template": cfg["template"], "modules": cfg["modules"],
               "route": state["route"], "role": {"name": role, "version": definitions["version"], "instructions": definitions[role], "session": reuse},
               "task": None, "menu": [], "knowledge": [], "warnings": [], "historical_scan": False,
               "output_evidence_read": False, "same_task": bool(handoff and task)}
    if recovery_view:
        payload["preflight"]["other_pauses"] = [
            {k: p[k] for k in ("task_id", "pause_id", "version", "reason", "resume_when", "human_action") if k in p}
            for p in state.get("pauses", {}).values()
            if p.get("task_id") and p["task_id"] != payload["task_id"]]
        full_args = ["--view", "full", "--task-id", task["id"]] if task else None
        payload.update(schema="sjs-recovery/v6", selection=selection, full_view_args=full_args,
                       rebind_required=not same_template(cfg["template"], template_identity()),
                       tokens_used=state["tokens_used"])
        # Recovery reports identity only. The legacy role.session includes a spawn recommendation.
        del payload["role"]["session"]
        payload["warnings"].append("READ_ONLY_RECOVERY: check full terms, effective parameters and current user instructions before execution")
    else:
        payload["parameters"] = effective_parameters(cfg, task, tasks)
        if cfg["policy"].get("capped_parameters"):
            payload["parameter_constraints"] = parameter_constraints(cfg, task, tasks)
    if task:
        keys = ("id", "title", "parent_id", "contract", "contract_version", "status", "blocked_reason", "attempt", "revision",
                "paths", "tools", "resources", "candidate", "overrides", "progress", "last_feedback", "recovery", "accepted_version", "last_patch")
        if recovery_view:
            keys = ("id", "title", "parent_id", "contract_version", "status", "blocked_reason", "attempt",
                    "revision", "paths", "tools", "resources", "candidate", "progress", "last_feedback", "accepted_version")
        payload["task"] = {k: copy.deepcopy(task[k]) for k in keys if k in task}
        if task["id"] in report["tasks"]:
            payload["task"]["preflight"] = report["tasks"][task["id"]]
        if recovery_view:
            payload["task"]["evidence_summary"] = evidence_summary(task)
            if payload["task"]["evidence_summary"]["progress_scope"] == "historical_note":
                payload["task"]["historical_progress"] = payload["task"].pop("progress")
            item = payload["task"]
            if task.get("resource_review"):
                item["resource_review"] = copy.deepcopy(task["resource_review"])
            if item.get("candidate"):
                candidate = item["candidate"]
                if len(canonical(candidate)) > 1024:
                    item["candidate"] = {k: candidate[k] for k in ("version", "summary", "contract_version") if k in candidate}
                    item["candidate"].update(evidence_count=len(candidate.get("evidence", [])), pointer="/task/candidate")
            evidence = item["evidence_summary"]
            if len(canonical(evidence["verified_checks"])) > 1024:
                evidence["verified_counts"] = {k: len(v) for k, v in evidence.pop("verified_checks").items()}
                evidence["verified_pointer"] = "/task/assessments/acceptance/checks"
            if item.get("historical_progress"):
                item["historical_progress"] = {"summary": item["historical_progress"]["summary"],
                                               "pointer": "/task/progress"}
            payload["task"]["contract"] = {k: copy.deepcopy(task["contract"][k]) for k in ("goal", "checks")}
            payload["task"]["blocked_by"] = blocked_dependencies(state, task)
            payload["task"]["omitted_contract_pointers"] = [
                "/task/contract/" + key.replace("~", "~0").replace("/", "~1")
                for key in task["contract"] if key not in {"goal", "checks"}]
        else:
            overrides = {o["step"]: o for o in cfg.get("overrides", [])}
            overrides.update({o["step"]: o for o in task.get("overrides", [])})
            payload["task"]["overrides"] = list(overrides.values())
            payload["task"]["assessments"] = copy.deepcopy(task["assessments"])
            if task.get("resource_review"):
                payload["task"]["resource_review"] = copy.deepcopy(task["resource_review"])
            if task["status"] in {"accepted", "cancelled", "failed"}:
                payload["task"]["progress_scope"] = "historical_note" if task.get("progress") else "none"
            payload["task"]["contributors"] = list(task["contributors"])
            payload["task"]["reviewers"] = list(task["reviewers"])
            payload["task"]["dependencies"] = [{"id": key, "status": tasks[key]["status"], "version": tasks[key].get("accepted_version"),
                                                 "outputs": (tasks[key].get("candidate") or {}).get("evidence", [])} for key in task["depends_on"]]
            payload["task"]["children"] = [{"id": t["id"], "status": t["status"], "required": t["required"]} for t in tasks.values() if t.get("parent_id") == task["id"]]
            payload["task"]["risk_history"] = {k: v for k, v in state.get("evidence_risks", {}).items()
                                               if v["task_id"] == task["id"]}
            tags = set(task["contract"].get("tags", [])) | {domain}
            for key, item in state["knowledge"].items():
                if not item.get("tags") or tags & set(item["tags"]):
                    payload["knowledge"].append({"id": key, **item})
    menu_tasks = tasks.values()
    ambiguous = recovery_view and selection["reason"] == "multiple_active_leaves"
    if ambiguous:
        menu_tasks = (tasks[key] for key in selection["active_leaf_ids"])
    elif recovery_view and task:
        menu_tasks = ()
    menu_tasks = [t for t in menu_tasks if t["status"] not in {"accepted", "cancelled"}]
    payload["menu_count"] = len(menu_tasks)
    for t in (menu_tasks if ambiguous else menu_tasks[:32]):
        blocked = blocked_dependencies(state, t)
        gate = dispatch if t is task else _dispatch(state, t)
        pauses = [s["value"] for s in gate["sources"] if s["field"] == "pause"]
        item = {"id": t["id"], "title": t["title"], "status": t["status"],
                "parent_id": t.get("parent_id"), "blocked_by": blocked, "reason": t.get("blocked_reason")}
        check = report["tasks"].get(t["id"], {})
        item["preflight"] = check.get("verdict", "not_applicable")
        if check.get("primary"):
            item["reason"] = check["primary"]
        if check.get("owner"):
            item["owner"] = check["owner"]
        if check.get("ownership"):
            item["ownership"] = check["ownership"]["state"]
        if not recovery_view:
            item["ready"] = item["preflight"] == "eligible" and gate["status"] == "unverified"
        if ambiguous or gate["status"] != "unverified":
            item["dispatch_status"] = gate["status"]
        if pauses:
            item.update(reason=pauses[0]["reason"], pause_ids=[p["pause_id"] for p in pauses])
        elif gate["status"] != "unverified":
            item["reason"] = item["reason"] or gate["status"]
            item["advisory"] = not state["halted"]
        payload["menu"].append(item)
    if since is not None:
        require(isinstance(since, int) and 0 <= since <= state["revision"], "INVALID_CONTEXT_CURSOR")
        changed = [t["id"] for t in tasks.values() if t["revision"] > since]
        payload["changes"] = {"since_revision": since, "task_ids": changed[:32], "task_count": len(changed),
                              "route_changed": bool(state["route"] and state["route"]["seq"] > since),
                              "policy_changed": cfg.get("policy_revision", 1) > since}
    if payload["migration_required"]:
        payload["warnings"].append("V5_READ_ONLY: use migrate for a separate v6 copy")
        if "session" in payload["role"]:
            payload["role"]["session"] = {"action": "wait", "reason": "V5_READ_ONLY"}
    if not task:
        payload["warnings"].append("MENU_ONLY: choose a task according to the selected autonomy policy; context does not start it")
    limit = max_chars or cfg["context_chars"]
    require(isinstance(limit, int) and limit > 0, "INVALID_CONTEXT_BUDGET")
    # Include the measurement itself and any warnings in the final serialized size.
    if view == "summary":
        payload = _brief(payload)
    stats = payload["measurements"] = {"chars": 0, "bytes": 0, "limit_chars": limit}
    while True:
        if "menu" in payload and len(payload["menu"]) < payload["menu_count"] and "MENU_TRUNCATED" not in payload["warnings"]:
            payload["warnings"].append("MENU_TRUNCATED")
        text = canonical(payload)
        measured = len(text), len(text.encode("utf-8"))
        if measured != (stats["chars"], stats["bytes"]):
            stats["chars"], stats["bytes"] = measured
            continue
        if stats["chars"] <= limit:
            break
        if not ambiguous and payload.get("menu"):
            payload["menu"].pop()
        elif payload.get("knowledge"):
            payload["knowledge"].pop()
        elif not any(w.startswith("CONTEXT_OVER_BUDGET") for w in payload["warnings"]):
            payload["warnings"].append("CONTEXT_OVER_BUDGET: protected contract and authorization retained")
        else:
            break
    return payload
