"""Offline, copy-only v5 -> v6 migration. The original ledger stays intact."""
from __future__ import annotations

import copy
import os
import shutil
import tempfile
from pathlib import Path

import sjs_store as store
from sjs_config import (LEGACY_POLICY, ROOT, WORKFLOW_ONLY_POLICY, digest,
                        prepare_config, require, template_identity, valid_approval,
                        validate_overrides)


def _policy(old, *, task=False):
    obsolete = LEGACY_POLICY | (WORKFLOW_ONLY_POLICY if task else set())
    return {k: v for k, v in old.items() if k not in obsolete and k != "independent_review"}


def _preview(source, target, options):
    require(store.load_run(source)["schema"] == "sjs-run/v5", "V5_SOURCE_REQUIRED")
    require(not target.is_relative_to(source) and not target.is_relative_to(ROOT.resolve()),
            "INVALID_MIGRATION_TARGET")
    require(not target.exists(), "TARGET_EXISTS")
    require(set(options) <= {"route_key", "reporting", "confirm", "must_confirm", "approval", "preview_id"},
            "UNKNOWN_MIGRATION_OPTION")
    require(not (source / "records").is_symlink(), "LOG_PATH_ESCAPE")
    state = store.rebuild(source, persist=False)
    require(state["schema"] == "sjs-state/v5", "V5_SOURCE_REQUIRED")
    old = state["config"]
    cfg = copy.deepcopy(old)
    cfg.update(schema="sjs-run/v6", template=template_identity(),
               route_key=options.get("route_key", old["route_key"] + "-v6"))
    previous = {k: t["policy"] for k, t in state["tasks"].items() if t.get("policy")}
    # Offer conservative checkpoints and bind approval to that exact preview.
    manual = any(x.get("mode") in {"manual", "conditional"} for x in [old["policy"], *previous.values()])
    suggested = ["start", "nest", "apply_direction", "accept"] if manual else []
    cfg["policy"] = dict(_policy(old["policy"]), reporting=options.get("reporting", "milestones"),
                         confirm=options.get("confirm", suggested), independent_review=True)
    if "must_confirm" in options:
        cfg["authorization"]["must_confirm"] = options["must_confirm"]
    prepared = prepare_config(cfg)
    require(prepared["ok"], "INVALID_MIGRATION_CONFIG", missing=prepared.get("missing"))
    cfg = prepared["config"]
    # Keep opaque project values, paths and bindings byte-for-byte in the new policy context.
    for key in ("parameters", "feishu", "estimates", "overrides"):
        if key in old:
            cfg[key] = copy.deepcopy(old[key])
    policies = {k: _policy(t.get("policy", {}), task=True) for k, t in state["tasks"].items()}
    summary = {"source": str(source), "target": str(target), "revision": state["revision"],
               "source_digest": digest(state), "old_policy": old["policy"], "old_task_policies": previous,
               "goal": cfg["goal"], "workspace": cfg["workspace"], "budget": cfg.get("budget", {}),
               "authorization": cfg["authorization"], "policy": cfg["policy"], "modules": cfg["modules"],
               "route_key": cfg["route_key"], "tasks": len(state["tasks"]), "template": cfg["template"],
               "paused": list(state.get("pauses", {})), "halted": state["halted"],
               "sync_status": state["sync"].get("provision_status"), "offline": True}
    return state, cfg, policies, {**summary, "preview_id": digest(summary)}


def migrate(source, target, options, *, dry_run):
    source, target = Path(source).resolve(), Path(target).resolve()
    state, cfg, policies, summary = _preview(source, target, options)
    if dry_run:
        return {"ok": True, "dry_run": True, **summary}
    require(valid_approval(options.get("approval")), "MIGRATION_APPROVAL_REQUIRED")
    require(options.get("preview_id") == summary["preview_id"], "MIGRATION_PREVIEW_CHANGED")
    import check_skill_integrity
    require(check_skill_integrity.check_manifest()["ok"], "TEMPLATE_INTEGRITY_FAILED")
    workspace = Path(cfg["workspace"]).resolve()
    require(not workspace.is_relative_to(target) and not workspace.is_relative_to(source),
            "INVALID_MIGRATION_WORKSPACE")
    registry_file = workspace / ".serial-job-session" / "instances.json"
    key = store.normalize_route(cfg["route_key"])
    with store.file_lock(store.private_dir(source) / "writer.lock"), store.file_lock(registry_file.with_suffix(".lock")):
        registry = store.read_json(registry_file) if registry_file.exists() else {"schema": "sjs-registry/v5", "instances": {}}
        require(registry["schema"] == "sjs-registry/v5", "UNSUPPORTED_REGISTRY")
        require(key not in registry["instances"], "ROUTE_KEY_CONFLICT")
        require(not target.exists(), "TARGET_EXISTS")
        target.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".v6-") as tmp:
            stage = Path(tmp) / "instance"
            (stage / "records").mkdir(parents=True)
            for rel in state["cursors"]:
                src = source / rel
                require(src.resolve().is_relative_to(source), "LOG_PATH_ESCAPE")
                shutil.copyfile(src, stage / rel)
            artifacts = source / "artifacts"
            if artifacts.exists():
                require(artifacts.resolve().is_relative_to(source), "ARTIFACT_PATH_ESCAPE")
                (stage / "artifacts").mkdir()
                for path in artifacts.iterdir():
                    require(path.is_file() and path.resolve().is_relative_to(artifacts.resolve()),
                            "INVALID_ARTIFACT", path=path.name)
                    shutil.copyfile(path, stage / "artifacts" / path.name)
            for owner in [cfg, *state["tasks"].values()]:
                for entry in owner.get("overrides", []):
                    validate_overrides([copy.deepcopy(entry)], source)
                    (stage / "overrides").mkdir(exist_ok=True)
                    shutil.copyfile(source / entry["path"], stage / entry["path"])
            before = store.rebuild(source, persist=False)
            require(digest(before) == summary["source_digest"], "MIGRATION_PREVIEW_CHANGED")
            run = {**cfg, "migration": {"source_hash": state["run_hash"], "preview_id": summary["preview_id"],
                                        "approval": options["approval"]}}
            store.atomic_json(stage / "run.json", run)
            event = {"schema": "sjs-event/v6", "command_id": "migrate-" + summary["preview_id"],
                     "request_hash": digest(run), "seq": state["revision"] + 1,
                     "stream": "tasks", "at": store.now(), "actor": {"kind": "human", "id": options["approval"]["by"]},
                     "operations": [{"op": "migrate_v6", "config": cfg, "source_hash": state["run_hash"],
                                     "approval": options["approval"], "task_policies": policies, "run_hash": digest(run)}]}
            rel = store.segment_name("tasks", state["segments"]["tasks"]["index"])
            store._append(stage / rel, event)
            migrated = store.rebuild(stage, persist=False)
            require(migrated["schema"] == "sjs-state/v6" and migrated["sync"] == state["sync"],
                    "MIGRATION_CHECK_FAILED")
            store._save_state(stage, migrated)
            registry["instances"][key] = {"id": cfg["instance_id"], "path": os.path.relpath(target, workspace).replace("\\", "/")}
            os.rename(stage, target)
            try:
                store.atomic_json(registry_file, registry)
            except OSError:
                os.rename(target, stage)
                raise
    return {"ok": True, "instance": str(target), "revision": migrated["revision"], "route_key": cfg["route_key"],
            "offline": True, "source_preserved": True}
