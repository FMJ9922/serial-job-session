"""Read-only dispatch projection. No reservations, commands or host probes."""
from __future__ import annotations

from collections import Counter
from itertools import combinations

import check_skill_integrity
from sjs_config import SJSError, human, require, same_template, template_identity
from sjs_model import TERMINAL, actor_record, start_decision
from sjs_pauses import active_pauses
from sjs_resources import Occupancy, capture_receipt, check_transfer, ownership
from sjs_store import check_start_files, now


def _action(task):
    if task.get("resource_yield") and task["status"] == "doing":
        return "reacquire_resources"
    return {"ready": "start", "doing": "continue", "awaiting_acceptance": "review"}.get(task["status"], "closed")


def _probe(state, task, index, actor, at, approval, root, error, review):
    action = _action(task)
    result = {"task_id": task["id"], "contract_version": task["contract_version"],
              "action": action, "verdict": "not_applicable"}
    held = ownership(state, task)
    if held:
        result["ownership"] = held
    if action == "closed":
        return result
    if error:
        return dict(result, verdict="unknown", primary=error)
    if action in {"continue", "review"}:
        pauses = active_pauses(state, task)
        if pauses:
            return dict(result, verdict="blocked", primary="PAUSE_ACTIVE",
                        pause_ids=[p["pause_id"] for p in pauses])
        if state["halted"]:
            return dict(result, verdict="blocked", primary="WORKFLOW_HALTED")
        return result
    reacquire = action == "reacquire_resources"
    try:
        if root is None and (state["config"].get("overrides") or task.get("overrides")):
            return dict(result, verdict="unknown", primary="INSTANCE_REQUIRED")
        check_start_files(root, state, task)
        if reacquire and action in state["config"]["policy"]["confirm"] and not human(actor, approval):
            return dict(result, verdict="needs_confirmation", primary="human_decision")
        if reacquire and review and not active_pauses(state, task):
            op = {"op": action, "task_id": task["id"], "expected_epoch": held["epoch"],
                  "yield_ref": held["yield_ref"], "contract_version": task["contract_version"],
                  "input_review": review}
            capture_receipt(state, op)
            check_transfer(state, task, op)
        decision = start_decision(state, task, actor, at, approval, occupancy=index, reacquire=reacquire)
    except SJSError as exc:
        result.update(verdict="blocked", primary=exc.code, **exc.details)
        if "pauses" in result:
            result["pause_ids"] = [p["pause_id"] for p in result.pop("pauses")]
        return result
    except (OSError, ValueError, RuntimeError):
        return dict(result, verdict="unknown", primary="INPUT_UNVERIFIED")
    if not decision["allowed"]:
        reason = decision["reason"]
        return dict(result, verdict="needs_confirmation" if reason == "human_decision" else "blocked",
                    primary=reason)
    if reacquire and not review:
        return dict(result, verdict="unknown", primary="INPUT_REVIEW_REQUIRED")
    return dict(result, verdict="eligible")


def preflight(state, *, root=None, task_id=None, actor=None, approval=None, peers=True, input_review=None):
    cfg, tasks = state["config"], state["tasks"]
    actor = actor_record(actor if actor is not None else {"kind": "agent", "id": "orchestrator"})
    require(actor["kind"] == "human" or actor.get("role", "orchestrator") == "orchestrator",
            "CONTROL_WRITER_REQUIRED")
    require(task_id is None or task_id in tasks, "TASK_NOT_FOUND")
    require(approval is None or task_id is not None, "TASK_ID_REQUIRED")
    require(input_review is None or (task_id and tasks[task_id].get("resource_yield")), "RESOURCES_NOT_YIELDED")
    at, index, error = now(), Occupancy(state), None
    if state["schema"] != "sjs-state/v6":
        error = "V5_READ_ONLY"
    elif not same_template(cfg["template"], template_identity()):
        error = "TEMPLATE_CHANGED"
    elif not check_skill_integrity.check_manifest()["ok"]:
        error = "TEMPLATE_INTEGRITY_FAILED"
    selection = [task_id] if task_id is not None else sorted(k for k,t in tasks.items() if t["status"] not in TERMINAL)
    rows = {k: _probe(state, tasks[k], index, actor, at, approval, root, error, input_review) for k in selection}
    eligible = [k for k,r in rows.items() if r["verdict"] == "eligible"]
    free = max(0, index.limit - len(index.holders))
    if peers:
        for a,b in combinations(eligible, 2):
            if free < 2 or index.conflicts(tasks[a], tasks[b]):
                rows[a].setdefault("competes_with", []).append(b)
                rows[b].setdefault("competes_with", []).append(a)
    return {"revision": state["revision"], "instance_id": cfg["instance_id"], "checked_at": at,
            "reserves_resources": False,
            "external_permission": "unverified", "free_slots": free, "tasks": rows,
            "counts": dict(Counter(row["verdict"] for row in rows.values()))}


def summary(report):
    rows = report["tasks"]
    waiting = Counter(owner for row in rows.values()
                      for owner in {c["owner"] for c in row.get("conflicts", [])})
    owners = {k: [task_id for task_id, row in rows.items()
                  if any(c["owner"] == k for c in row.get("conflicts", []))][:8] for k in waiting}
    return {"waiting_on": owners, "counts": report["counts"], "free_slots": report["free_slots"],
            "active": [k for k,r in rows.items() if r["action"] == "continue" and r["verdict"] == "not_applicable"
                       and r.get("ownership")],
            "awaiting_acceptance": [k for k,r in rows.items() if r["action"] == "review" and not r.get("primary")],
            "yielded": [k for k,r in rows.items() if r["action"] == "reacquire_resources"],
            "individually_checked": True,
            "eligible": [k for k,row in rows.items() if row["verdict"] == "eligible"][:32],
            "blocked_by_owner": dict(waiting),
            "reasons": dict(Counter(row["primary"] for row in rows.values() if row.get("primary"))),
            "external_permission": "unverified", "reserves_resources": False}
