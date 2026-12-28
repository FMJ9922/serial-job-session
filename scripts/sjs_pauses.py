"""Versioned pauses. Legacy annotations remain advisory on replay."""
from __future__ import annotations

import copy

from sjs_config import require, valid_approval


# Recording completed work must not advance a candidate or dispatch new work.
RECORD_ONLY = {"flag_risk", "resolve_risk", "progress", "knowledge", "sync_receipt", "timing", "usage", "invalidate_role"}
PAUSE_CONTROLS = {"pause", "release_pause", "rebind_template"}


def active_pauses(state, task=None):
    pauses = state.get("pauses", {})
    if not pauses:
        return []
    scope = {None}
    while task:
        scope.add(task["id"])
        task = state["tasks"].get(task.get("parent_id"))
    return [p for _, p in sorted(pauses.items()) if p["task_id"] in scope]


def require_unpaused(state, task=None):
    pauses = active_pauses(state, task)
    require(not pauses, "PAUSE_ACTIVE", pauses=pauses)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def change_pause(state, op, actor, seq, *, replay):
    pauses = state.setdefault("pauses", {})
    released = state.setdefault("released_pauses", {})
    key = op.get("pause_id")
    task_id = op.get("task_id")
    scope = "task" if task_id is not None else "workflow"
    if not replay:
        principal = actor.get("principal_id", actor["id"])
        require(_text(principal) and principal == principal.strip(), "INVALID_PRINCIPAL_ID")
        require(_text(key) and key == key.strip(), "PAUSE_ID_REQUIRED")
        require(op.get("scope", scope) == scope, "PAUSE_SCOPE_MISMATCH")
        require(_text(op.get("reason")) and _text(op.get("source")), "PAUSE_REASON_AND_SOURCE_REQUIRED")
        approved = valid_approval(op.get("approval"))
        require("approval" not in op or approved, "INVALID_PAUSE_APPROVAL")
    if op["op"] == "pause":
        if not replay:
            require(key not in pauses and key not in released, "PAUSE_ID_REUSED", pause_id=key)
            require(_text(op.get("resume_when")), "RESUME_CONDITION_REQUIRED")
            require("human_action" not in op or _text(op["human_action"]), "INVALID_HUMAN_ACTION")
            if task_id is not None:
                task = state["tasks"].get(task_id)
                require(task and task["status"] in ("ready", "doing", "awaiting_acceptance"), "TASK_NOT_ACTIVE")
        record = {"pause_id": key, "scope": scope, "task_id": task_id, "version": seq,
                  "reason": op["reason"], "source": op["source"], "resume_when": op["resume_when"],
                  "placed_by": copy.deepcopy(actor)}
        if "human_action" in op:
            record["human_action"] = op["human_action"]
        if "approval" in op:
            record["approval"] = copy.deepcopy(op["approval"])
        pauses[key] = record
        return {"pause": record}
    if not replay:
        require(key in pauses, "PAUSE_NOT_ACTIVE", pause_id=key)
        record = pauses[key]
        require(record["task_id"] == task_id, "PAUSE_SCOPE_MISMATCH")
        require(type(op.get("version")) is int and op["version"] == record["version"],
                "STALE_PAUSE", version=record["version"])
        owner = record["placed_by"]
        same_agent = (owner["kind"] == actor["kind"] == "agent" and "approval" not in record
                      and principal == owner.get("principal_id", owner["id"]))
        require(actor["kind"] == "human" or approved or same_agent, "PAUSE_RELEASE_FORBIDDEN")
    del pauses[key]
    released[key] = seq
    return {"released_pause": key, "version": op["version"]}
