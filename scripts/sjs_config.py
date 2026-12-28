"""Shared v6 configuration. No host, optional-module or network discovery."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEGACY_POLICY = {"mode", "risk_ceiling", "thresholds", "confirmation"}
REPORTING = ("minimal", "milestones", "detailed")
CONFIRMABLE = ("start", "nest", "apply_direction", "accept", "report", "revise_contract", "cancel",
               "fail", "reject", "yield_resources", "reacquire_resources")
RISKS = {"low": 0, "medium": 1, "high": 2}
WORKFLOW_ONLY_POLICY = {"reporting", "confirm", "direction_must_pass", "capped_parameters"}


class SJSError(RuntimeError):
    def __init__(self, code, message=None, **details):
        super().__init__(message or code)
        self.code, self.details = code, details


def require(condition, code, **details):
    if not condition:
        raise SJSError(code, **details)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if not (v is None or isinstance(v, str) and not v.strip())}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value.strip() if isinstance(value, str) else value


def merge(base, extra):
    result = copy.deepcopy(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def number(value, minimum=0, maximum=None):
    # JSON integers have arbitrary precision. Float coercion can overflow.
    finite = type(value) is int or isinstance(value, float) and math.isfinite(value)
    return finite and value >= minimum and (maximum is None or value <= maximum)


# Release metadata that must not change the shared-method compatibility identity.
# The full manifest digest still covers it for installation integrity.
RELEASE_METADATA = {"VERSION"}


def method_files(files):
    """Return the manifest file map without release-only metadata."""
    return {key: value for key, value in files.items() if key not in RELEASE_METADATA}


def template_identity():
    # Two identities. ``integrity`` covers every tracked installation file and
    # keeps the full integrity pass authoritative for VERSION changes.
    # ``method`` excludes release-only metadata, so bumping the unified version
    # alone never forces a rebind; only shared-method files do.
    manifest = json.loads((ROOT / "skill-integrity.json").read_text(encoding="utf-8"))
    files = manifest["files"]
    return {
        "version": (ROOT / "VERSION").read_text().strip(),
        "integrity": digest(files),
        "method": digest(method_files(files)),
    }


def same_template(left, right):
    """Compare template compatibility, not the release version.

    Instances created before 5.2.0 store only ``{version, integrity}``. Compare
    their full digest so the one-time method upgrade still asks for a rebind;
    after that rebind the stored identity carries ``method`` and later version
    bumps stay compatible.
    """
    if isinstance(left, dict) and isinstance(right, dict) and "method" in left and "method" in right:
        return left["method"] == right["method"]
    return left == right


def _constraint_policy_errors(policy):
    errors = []
    if not isinstance(policy.get("direction_must_pass", False), bool):
        errors.append("policy.direction_must_pass")
    paths = policy.get("capped_parameters", [])
    if (not isinstance(paths, list)
            or not all(isinstance(p, str) and p.startswith("/") and p == p.strip()
                       and not re.search(r"~(?![01])", p) for p in paths)
            or len(paths) != len(set(paths))):
        errors.append("policy.capped_parameters")
    return errors


def policy_errors(policy):
    errors = _constraint_policy_errors(policy)
    if LEGACY_POLICY.intersection(policy):
        errors.append("policy.legacy")
    if policy.get("reporting") not in REPORTING:
        errors.append("policy.reporting")
    confirm = policy.get("confirm")
    if not isinstance(confirm, list) or any(item not in CONFIRMABLE for item in confirm):
        errors.append("policy.confirm")
    if policy.get("on_failure") not in {"skip", "stop"}:
        errors.append("policy.on_failure")
    if not isinstance(policy.get("max_retries"), int) or isinstance(policy.get("max_retries"), bool) or policy["max_retries"] < 0:
        errors.append("policy.max_retries")
    if policy.get("independent_review") is not True:
        errors.append("policy.independent_review")
    return errors


def prepare_config(raw):
    require(isinstance(raw, dict), "CONFIG_OBJECT_REQUIRED")
    # Don't silently discard a malformed opt-in rule during blank-value cleanup.
    if isinstance(raw.get("policy"), dict):
        if "confirm" in raw["policy"]:
            require(isinstance(raw["policy"]["confirm"], list), "INVALID_POLICY", fields=["policy.confirm"])
        errors = _constraint_policy_errors(raw["policy"])
        require(not errors, "INVALID_POLICY", fields=errors)
    require(raw.get("schema", "sjs-run/v6") == "sjs-run/v6", "UNSUPPORTED_PROTOCOL")
    if isinstance(raw.get("policy"), dict):
        require(not LEGACY_POLICY.intersection(raw["policy"]), "LEGACY_POLICY_REQUIRES_MIGRATION")
    raw = clean(raw)
    for key in ("policy", "authorization", "modules", "limits", "rotation", "budget", "feishu", "estimates", "parameters"):
        require(key not in raw or isinstance(raw[key], dict), "INVALID_CONFIG_SECTION", field=key)
    defaults = json.loads((ROOT / "defaults.json").read_text(encoding="utf-8"))
    cfg = merge(defaults, raw)
    parameter_constraints(cfg)
    missing = policy_errors(cfg.get("policy", {}))
    for field in ("goal", "route_key"):
        if not isinstance(cfg.get(field), str) or not cfg[field]:
            missing.append(field)
    auth = cfg.get("authorization", {})
    if not isinstance(auth.get("paths"), list) or not auth["paths"] or not all(isinstance(p, str) and p.strip() for p in auth["paths"]):
        missing.append("authorization.paths")
    if not isinstance(auth.get("tools"), list) or not all(isinstance(p, str) for p in auth["tools"]):
        missing.append("authorization.tools")
    for key in ("must_confirm", "forbidden"):
        values = auth.get(key, [])
        require(isinstance(values, list) and all(isinstance(v, str) and v.strip() for v in values),
                "INVALID_AUTHORIZATION", field=key)
    modules = cfg["modules"]
    require(set(modules) <= set(defaults["modules"]), "UNKNOWN_MODULE")
    for key in defaults["modules"]:
        if not isinstance(modules.get(key), bool):
            missing.append("modules." + key)
    if modules.get("feishu") is True:
        binding = cfg.get("feishu", {})
        if binding.get("mode") not in {"create", "bind"}:
            missing.append("feishu.mode")
        elif binding["mode"] == "create" and not binding.get("title"):
            missing.append("feishu.title")
        elif binding["mode"] == "bind" and not (binding.get("wiki_url") or binding.get("base_token") and binding.get("table_id")):
            missing.append("feishu.target")
    if modules.get("estimates") is True and not cfg.get("estimates", {}).get("library"):
        missing.append("estimates.library")
    for group in ("limits", "rotation"):
        for key, value in cfg[group].items():
            require(isinstance(value, int) and not isinstance(value, bool) and value > 0, "INVALID_LIMIT", field=group + "." + key)
    require(isinstance(cfg["context_chars"], int) and not isinstance(cfg["context_chars"], bool) and cfg["context_chars"] > 0, "INVALID_CONTEXT_BUDGET")
    for key in ("max_tasks", "max_active_agents", "max_tokens"):
        if key in cfg.get("budget", {}):
            value = cfg["budget"][key]
            require(isinstance(value, int) and not isinstance(value, bool) and value > 0, "INVALID_BUDGET", field=key)
    if cfg.get("budget", {}).get("deadline"):
        try:
            deadline = datetime.fromisoformat(cfg["budget"]["deadline"])
            require(deadline.tzinfo is not None, "DEADLINE_TIMEZONE_REQUIRED")
        except (ValueError, TypeError) as exc:
            raise SJSError("INVALID_DEADLINE") from exc
    if missing:
        return {"ok": False, "error": "DECISIONS_REQUIRED", "missing": missing,
                "choices": {"policy.reporting": list(REPORTING), "policy.confirm": list(CONFIRMABLE),
                            "policy.on_failure": ["skip", "stop"]},
                "suggestions": {"policy.on_failure": "skip", "policy.max_retries": 3}}
    import schema_validate
    errors = schema_validate.validate_named(cfg, "run.schema.json")
    require(not errors, "INVALID_CONFIG", errors=errors)
    return {"ok": True, "config": cfg}


def effective_policy(cfg, task=None, tasks=None):
    base = cfg["policy"]
    if task and task.get("parent_id") and tasks:
        base = effective_policy(cfg, tasks[task["parent_id"]], tasks)
    # Historical task overrides may contain keys that were previously ignored.
    overrides = (task or {}).get("policy", {})
    return merge(base, {k: v for k, v in overrides.items() if k not in WORKFLOW_ONLY_POLICY})


def effective_parameters(cfg, task=None, tasks=None):
    base = cfg.get("parameters", {})
    if task and task.get("parent_id") and tasks:
        base = effective_parameters(cfg, tasks[task["parent_id"]], tasks)
    return merge(base, (task or {}).get("parameters", {}))


def capped_value(parameters, pointer):
    """None means inherit. Replacing an ancestor object cannot erase a cap."""
    value = parameters
    for token in pointer.split("/")[1:]:
        key = token.replace("~1", "/").replace("~0", "~")
        require(isinstance(value, dict), "INVALID_CAPPED_PARAMETER", pointer=pointer)
        if key not in value:
            return None
        value = value[key]
    require(number(value), "INVALID_CAPPED_PARAMETER", pointer=pointer)
    return value


def parameter_constraints(cfg, task=None, tasks=None):
    """Validate and explain the numeric ceilings at each explicit scope."""
    caps = cfg["policy"].get("capped_parameters", [])
    if not caps:
        return {}
    chain = []
    while task:
        chain.append(task)
        task = tasks[task["parent_id"]] if task.get("parent_id") else None
    result = {}
    for pointer in caps:
        ceiling = capped_value(cfg.get("parameters", {}), pointer)
        require(ceiling is not None, "CAPPED_PARAMETER_REQUIRED", pointer=pointer)
        sources = [{"scope": "workflow", "value": ceiling}]
        for owner in reversed(chain):
            value = capped_value(owner.get("parameters", {}), pointer)
            if value is not None:
                require(value <= ceiling, "PARAMETER_CAP_EXCEEDED", pointer=pointer,
                        task_id=owner["id"], ceiling=ceiling, value=value)
                ceiling = value
                sources.append({"scope": "task", "task_id": owner["id"], "value": value})
        result[pointer] = {"ceiling": ceiling, "sources": sources}
    return result


def valid_approval(approval):
    return isinstance(approval, dict) and all(
        isinstance(approval.get(key), str) and approval[key].strip() for key in ("by", "source"))


def human(actor, approval=None):
    return actor.get("kind") == "human" or valid_approval(approval)


def validate_overrides(overrides, instance):
    require(isinstance(overrides, list), "INVALID_OVERRIDES")
    steps = set()
    for item in overrides:
        require(isinstance(item, dict) and item.get("step") in {"research", "implement", "verify", "report"}, "INVALID_OVERRIDE_STEP")
        rel = Path(item.get("path", ""))
        require(len(rel.parts) == 2 and rel.parts[0] == "overrides" and rel.name not in {".", ".."}, "INVALID_OVERRIDE_PATH")
        p = (Path(instance) / rel).resolve()
        require(p.is_relative_to(Path(instance).resolve()) and p.is_file(), "OVERRIDE_NOT_FOUND")
        require(item.get("reason"), "OVERRIDE_REASON_REQUIRED")
        require(item["step"] not in steps, "DUPLICATE_OVERRIDE_STEP")
        steps.add(item["step"])
        observed = hashlib.sha256(p.read_bytes()).hexdigest()
        if item.get("sha256"):
            require(item["sha256"] == observed, "OVERRIDE_CHANGED", path=item["path"])
        item["sha256"] = observed


def within(path, scopes, workspace):
    p = (Path(workspace) / path).resolve()
    return any(p.is_relative_to((Path(workspace) / scope).resolve()) for scope in scopes)
