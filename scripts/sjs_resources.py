"""Resource ownership is independent of the task's business pause."""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from schema_validate import validate_named
from sjs_config import SJSError, digest, require
from sjs_pauses import active_pauses


def epoch(state, task):
    # Old ledgers have no epoch field. Use immutable start identity, never progress revision.
    return task.get("resource_epoch") or digest([state["config"]["instance_id"], task["id"], task["started_at"]])


def ownership(state, task):
    if task["status"] not in {"doing", "awaiting_acceptance"}:
        return None
    if any(t.get("parent_id") == task["id"] and t["status"] not in {"accepted", "cancelled", "failed"}
           for t in state["tasks"].values()):
        return None
    parked = task.get("resource_yield")
    return {"state": "yielded" if parked else "held", "epoch": epoch(state, task),
            **({"yield_ref": parked["seq"], "input_digest": parked["input_digest"]} if parked else {})}


class Occupancy:
    """One snapshot, one path cache. Never share the index across write operations."""
    def __init__(self, state):
        self.state = state
        self.limit = state["config"]["limits"]["max_parallel"]
        self.holders = [t for t in state["tasks"].values()
                        if not t.get("resource_yield") and ownership(state, t)]
        base = Path(state["config"]["workspace"])
        self.resolve = lru_cache(maxsize=None)(lambda p: (base / p).resolve())

    def conflicts(self, task, other):
        resources = sorted(set(task["resources"]).intersection(other["resources"]))
        paths = [p for p in task["paths"] if any(
            self.resolve(p).is_relative_to(self.resolve(q)) or self.resolve(q).is_relative_to(self.resolve(p))
            for q in other["paths"])]
        if not paths and not resources:
            return None
        return {"owner": other["id"], "resources": resources, "paths": paths,
                "path_overlap_count": len(paths), "owner_paused": bool(active_pauses(self.state, other))}

    def check(self, task, ancestors):
        active = [t for t in self.holders if t["id"] != task["id"] and t["id"] not in ancestors]
        conflicts = [hit for t in active
                     if (hit := self.conflicts(task, t))]
        require(len(active) < self.limit, "PARALLEL_LIMIT", owners=[t["id"] for t in active],
                conflicts=conflicts)
        if conflicts:
            first = conflicts[0]
            require(False, "RESOURCE_BUSY" if first["resources"] else "WRITE_SCOPE_OVERLAP",
                    owner=first["owner"], conflicts=conflicts)

TRANSFERS = {"yield_resources", "reacquire_resources"}


def capture_receipt(state, op):
    """Read a project-produced receipt once under the writer lock, never on replay."""
    key = "receipt" if op["op"] == "yield_resources" else "input_review"
    ref = op.get(key)
    require(isinstance(ref, dict) and isinstance(ref.get("ref"), str) and ref["ref"].strip(),
            "RESOURCE_RECEIPT_REQUIRED")
    root = Path(state["config"]["workspace"]).resolve()
    name = Path(ref["ref"])
    require(not name.anchor and ".." not in name.parts, "RESOURCE_RECEIPT_PATH")
    try:
        path = (root / name).resolve()
        require(path.is_relative_to(root) and path.is_file(), "RESOURCE_RECEIPT_PATH")
        with path.open("rb") as stream:
            raw = stream.read(65537)
        require(len(raw) <= 65536, "RESOURCE_RECEIPT_TOO_LARGE")
        require(hashlib.sha256(raw).hexdigest() == ref.get("digest"), "RESOURCE_RECEIPT_CHANGED")
        data = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SJSError("INVALID_RESOURCE_RECEIPT") from exc
    errors = validate_named(data, "resource-receipt.schema.json")
    require(not errors, "INVALID_RESOURCE_RECEIPT", errors=errors)
    # Copy only public, replayable facts. The full project evidence stays external.
    fields = ("instance_id", "task_id", "contract_version", "expected_epoch", "revision",
              "input_digest", "evidence")
    if key == "receipt":
        fields += ("pause_id", "pause_version", "execution", "pending_writes", "external_settled")
    else:
        fields += ("yield_ref", "previous_input_digest", "change_review", "affected_checks")
    op["verified_receipt"] = {k: data[k] for k in fields if k in data}


def check_transfer(state, task, op):
    require(task and task["status"] == "doing", "TASK_NOT_DOING")
    require(not task.get("parent_id") and ownership(state, task), "RESOURCE_TOP_LEVEL_LEAF_REQUIRED")
    require(not state["halted"], "WORKFLOW_HALTED")
    require(op.get("expected_epoch") == epoch(state, task), "STALE_RESOURCE_EPOCH")
    require(type(op.get("contract_version")) is int and op["contract_version"] == task["contract_version"],
            "STALE_CONTRACT")
    data = op.get("verified_receipt")
    require(isinstance(data, dict) and data.get("instance_id") == state["config"]["instance_id"]
            and type(data.get("revision")) is int and data["revision"] == state["revision"]
            and type(data.get("contract_version")) is int
            and all(data.get(k) == op[k] for k in ("task_id", "expected_epoch", "contract_version")),
            "RESOURCE_RECEIPT_MISMATCH")
    require(isinstance(data.get("input_digest"), str) and re.fullmatch("[a-f0-9]{64}", data["input_digest"])
            and isinstance(data.get("evidence"), str) and data["evidence"].strip(), "INVALID_RESOURCE_RECEIPT")
    if op["op"] == "yield_resources":
        require(not task.get("resource_yield"), "RESOURCES_ALREADY_YIELDED")
        pauses = active_pauses(state, task)
        require(all(p["task_id"] == task["id"] for p in pauses), "PAUSE_ACTIVE")
        pause = state.get("pauses", {}).get(op.get("pause_id"))
        require(pause and pause["task_id"] == task["id"], "DIRECT_PAUSE_REQUIRED")
        require(type(op.get("pause_version")) is int and op["pause_version"] == pause["version"],
                "STALE_PAUSE")
        require(data.get("pause_id") == pause["pause_id"] and type(data.get("pause_version")) is int
                and data["pause_version"] == pause["version"], "RESOURCE_RECEIPT_MISMATCH")
        require(data.get("execution") in ("stopped", "never_started")
                and type(data.get("pending_writes")) is int and data["pending_writes"] == 0
                and data.get("external_settled") is True, "RESOURCE_STOP_UNVERIFIED")
        op["pause_versions"] = {p["pause_id"]: p["version"] for p in pauses}
    else:
        parked = task.get("resource_yield")
        require(parked, "RESOURCES_NOT_YIELDED")
        require(type(op.get("yield_ref")) is int and type(data.get("yield_ref")) is int
                and op["yield_ref"] == data["yield_ref"] == parked["seq"], "STALE_RESOURCE_YIELD")
        require(data.get("previous_input_digest") == parked["input_digest"], "RESOURCE_RECEIPT_MISMATCH")
        if data["input_digest"] != parked["input_digest"]:
            checks = data.get("affected_checks")
            valid = {c["id"] for c in task["contract"]["checks"]}
            require(isinstance(data.get("change_review"), str) and data["change_review"].strip()
                    and isinstance(checks, list) and all(isinstance(c, str) and c in valid for c in checks),
                    "INPUT_DRIFT_REVIEW_REQUIRED")


def transfer(state, task, op, seq):
    record = op["verified_receipt"]
    if op["op"] == "yield_resources":
        task["resource_yield"] = {"seq": seq, "input_digest": record["input_digest"],
                                  "pause_versions": op["pause_versions"]}
        state["resource_protocol"] = 1
    else:
        previous = task.pop("resource_yield")
        task["resource_epoch"] = digest([state["config"]["instance_id"], task["id"], seq])
        task["resource_review"] = {"seq": seq, "yield_ref": previous["seq"],
                                   "input_digest": record["input_digest"],
                                   "affected_checks": record.get("affected_checks", [])}
        # A rejected candidate can still be present on a doing task. Never promote it on resume.
        task["assessments"].pop("acceptance", None)
        task.pop("progress", None)
    return {"task_id": task["id"], "ownership": ownership(state, task)}
