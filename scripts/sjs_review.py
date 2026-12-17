"""Read-only reviewer eligibility and shared checks for the v6 reducer."""
from __future__ import annotations

import copy

from sjs_config import SJSError, effective_policy, require

REVIEW_SCHEMA = "sjs-review/v1"


def recorded_reviewer(data):
    # Before the binding protocol, extra fields were unvalidated host metadata.
    by = data.get("by", {})
    if data.get("review_schema") == REVIEW_SCHEMA:
        return by
    return {"id": by.get("id"), "kind": by.get("kind")}


def valid_id(value):
    return isinstance(value, str) and bool(value) and value.strip() == value


def _identities(by, error):
    # Keep both keys: changing a principal cannot hide an already known handle,
    # and changing a handle cannot hide the same host-verified principal.
    require(isinstance(by, dict) and by.get("kind") in ("agent", "human")
            and valid_id(by.get("id")) and valid_id(by.get("principal_id", by["id"])), error)
    return {by["id"], by.get("principal_id", by["id"])}


def _valid_version(value):
    return valid_id(value) or type(value) is int and value > 0


def _matches_version(value, expected):
    return type(value) is type(expected) and _valid_version(value) and value == expected


def _source_contributors(state, task, refs):
    require(isinstance(refs, list), "INVALID_REUSE_SOURCES")
    contributors = set()
    for ref in refs:
        require(isinstance(ref, dict) and set(ref) == {"task_id", "contract_version", "candidate_version"}
                and valid_id(ref.get("task_id"))
                and ref["task_id"] != task["id"], "INVALID_REUSE_SOURCE")
        source = state["tasks"].get(ref["task_id"])
        require(source is not None, "REUSE_SOURCE_NOT_FOUND", task_id=ref["task_id"])
        candidate = source.get("candidate")
        require(candidate and _matches_version(ref.get("contract_version"), source["contract_version"])
                and _matches_version(ref.get("candidate_version"), candidate["version"])
                and candidate["contract_version"] == source["contract_version"],
                "STALE_REUSE_SOURCE", task_id=ref["task_id"])
        known = source.get("contributors")
        require(isinstance(known, list) and known and all(valid_id(key) for key in known),
                "REUSE_CONTRIBUTORS_REQUIRED", task_id=ref["task_id"])
        contributors.update(known)
    return contributors


def report_contributors(state, task, op, actor):
    require(_valid_version(op.get("candidate_version")), "INVALID_CANDIDATE_VERSION")
    contributors = op.get("contributors", [])
    require(isinstance(contributors, list) and all(valid_id(key) for key in contributors), "INVALID_CONTRIBUTORS")
    authors = _identities(op.get("by", actor), "CONTRIBUTOR_IDENTITY_REQUIRED")
    return authors.union(contributors, _source_contributors(state, task, op.get("reuse_from", [])))


def require_reviewer(state, task, request, *, recorded=False):
    """Validate a proposed or recorded assessment; return extra source identities."""
    require(task["status"] not in ("accepted", "failed", "cancelled"), "TASK_NOT_ACTIVE")
    candidate = task.get("candidate")
    require(candidate and _matches_version(request.get("candidate_version"), candidate["version"]), "STALE_CANDIDATE")
    require(_matches_version(request.get("contract_version"), task["contract_version"])
            and candidate["contract_version"] == task["contract_version"], "STALE_CONTRACT")
    require(task["status"] == "awaiting_acceptance", "NOT_AWAITING_ACCEPTANCE")
    reviewer = _identities(recorded_reviewer(request) if recorded else request.get("by"), "REVIEWER_IDENTITY_REQUIRED")
    pinned = _source_contributors(state, task, candidate.get("reuse_from", []))
    # New assessment sources have already been pinned to the candidate at commit.
    extra = set() if recorded else _source_contributors(state, task, request.get("reuse_from", []))
    if effective_policy(state["config"], task, state["tasks"])["independent_review"]:
        contributors = task.get("contributors")
        require(isinstance(contributors, list) and contributors and all(valid_id(key) for key in contributors),
                "CONTRIBUTOR_IDENTITY_REQUIRED")
        require(reviewer.isdisjoint(contributors) and reviewer.isdisjoint(pinned | extra), "REVIEWER_NOT_INDEPENDENT")
    if task["attempt"] >= 2:
        require(reviewer.isdisjoint(task["reviewers"]), "FRESH_REVIEWER_REQUIRED")
    return extra


def reviewer_check(state, request):
    """Check identity and version eligibility only. Never dispatch or record a review."""
    task_id = request.get("task_id")
    result = {"revision": state["revision"], "task_id": task_id, "eligible": False, "reason": None}
    try:
        require(valid_id(task_id), "TASK_ID_REQUIRED")
        task = state["tasks"].get(task_id)
        require(task is not None, "TASK_NOT_FOUND", task_id=task_id)
        candidate = task.get("candidate") or {}
        result.update(task_revision=task["revision"], contract_version=task["contract_version"],
                      candidate_version=candidate.get("version"), attempt=task["attempt"],
                      independent_review=effective_policy(state["config"], task, state["tasks"])["independent_review"],
                      reuse_from=copy.deepcopy(candidate.get("reuse_from", [])))
        if isinstance(request.get("reuse_from"), list):
            result["reuse_from"].extend(copy.deepcopy(request["reuse_from"]))
        require_reviewer(state, task, request)
        result["eligible"] = True
    except SJSError as exc:
        result["reason"] = exc.code
        if exc.details:
            result["details"] = exc.details
    return result
