"""Optional local measurements for SJS hosts. Never writes the control ledger."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from uuid import uuid4

KINDS = {"agent", "tool", "resource_wait"}
SAFE = re.compile(r"[A-Za-z0-9_.+-]{1,96}")


def now():
    return datetime.now(timezone.utc).isoformat()


def folder(workspace, instance_id):
    base = Path(workspace).resolve()
    if not SAFE.fullmatch(instance_id) or instance_id in {".", ".."}:
        raise ValueError("Invalid instance ID")
    dest = base / ".serial-job-session" / "telemetry" / instance_id
    if dest.resolve() != dest:
        raise ValueError("Redirected telemetry location")
    return dest


def binding(state, task_id):
    """Freeze at dispatch, never rebind an old result to the latest worker."""
    task = state["tasks"][task_id]
    if task.get("resource_yield") or task["status"] != "doing":
        raise ValueError("Inactive assignment")
    instance = state["config"]["instance_id"]
    epoch = task.get("resource_epoch")
    if not epoch:
        identity = json.dumps([instance, task_id, task["started_at"]],
                              ensure_ascii=False, separators=(",", ":"))
        epoch = sha256(identity.encode()).hexdigest()
    return dict(instance_id=instance, task_id=task_id, revision=state["revision"],
                contract_version=task["contract_version"], attempt=task["attempt"], epoch=epoch)


def record(workspace, assignment, *, event_id, kind, name, started_at, finished_at=None,
           result=None, exit_code=None, model=None, tokens=None, error_code=None):
    """Record only bounded labels and counts. Retry a sample with the same event_id."""
    try:
        if os.environ.get("SJS_TELEMETRY") == "0" or kind not in KINDS:
            return False
        row = {field: assignment[field] for field in
               ("instance_id", "task_id", "revision", "contract_version", "attempt", "epoch")}
        if not all(SAFE.fullmatch(x) for x in (name, event_id)):
            return False
        start = datetime.fromisoformat(started_at)
        if start.utcoffset() is None:
            return False
        row.update(schema="sjs-activity/v1", event_id=event_id, kind=kind, name=name,
                   started_at=started_at)
        if finished_at is not None:
            end = datetime.fromisoformat(finished_at)
            if end < start or result not in {"success", "failure", "unknown"}:
                return False
            row.update(finished_at=finished_at, result=result)
            if type(exit_code) is int:
                row["exit_code"] = exit_code
            if type(tokens) is int and tokens >= 0 and kind == "agent":
                row["tokens"] = tokens
        for field, label in (("model", model), ("error_code", error_code)):
            if isinstance(label, str) and SAFE.fullmatch(label):
                row[field] = label
        raw = (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        if len(raw) > 2048:
            return False
        dest = folder(workspace, row["instance_id"])
        dest.mkdir(parents=True, exist_ok=True)
        # Single append per sample. Shard by process to avoid cross-process file locking.
        path = dest / f"activity-{now()[:10]}-{os.getpid()}.jsonl"
        if path.resolve() != path:
            return False
        with path.open("ab", buffering=0) as stream:
            return stream.write(raw) == len(raw)
    except Exception:
        return False


@contextmanager
def activity(workspace, state, task_id, name, *, kind="tool", event_id=None):
    """No tool arguments or log contents. Always propagate the original tool exception."""
    outcome = {}
    sample = None
    try:
        sample = dict(workspace=workspace, assignment=binding(state, task_id),
                      event_id=event_id or uuid4().hex, kind=kind, name=name, started_at=now())
        record(**sample)
    except Exception:
        pass
    try:
        yield outcome
    except BaseException as exc:
        outcome.update(result="failure", error_code=type(exc).__name__)
        raise
    finally:
        if sample:
            try:
                record(**sample, finished_at=now(), result=outcome.get("result", "unknown"),
                       exit_code=outcome.get("exit_code"), error_code=outcome.get("error_code"))
            except Exception:
                pass


def prune(workspace, instance_id, *, keep_days=90, dry_run=True):
    """Opt-in cleanup of old, closed UTC days. Never follow redirects or touch the ledger."""
    if type(keep_days) is not int or keep_days < 1:
        raise ValueError("Keep at least one day")
    today = datetime.now(timezone.utc).date()
    selected = []
    for path in folder(workspace, instance_id).glob("activity-*.jsonl"):
        match = re.fullmatch(r"activity-(\d{4}-\d{2}-\d{2})-\d+\.jsonl", path.name)
        if not match or not path.is_file() or path.resolve() != path:
            continue
        if (today - datetime.fromisoformat(match[1]).date()).days >= keep_days:
            selected.append(path.name)
            if not dry_run:
                path.unlink()
    return selected
