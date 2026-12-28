"""Installed CLI integration, without monkeypatching release integrity."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sjs_config import ROOT
import sjs_store as store
from test_sjs_v5 import configuration, create, assessment


class CliTests(unittest.TestCase):
    def test_native_init_apply_handoff_stats_guard_and_check(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary).resolve()
            instance = base / "instance"
            config_path = base / "config.json"
            config_path.write_text(json.dumps(configuration()), encoding="utf-8")
            def cli(command, *, payload=None, expected=0, extra=()):
                args = [sys.executable, "-X", "utf8", str(ROOT / "scripts/sjs.py"), command, "--instance", str(instance), *extra]
                if payload is not None:
                    args += ["--input", "-"]
                response = subprocess.run(args, input=json.dumps(payload) if payload is not None else None,
                                          capture_output=True, text=True, encoding="utf-8", cwd=base)
                self.assertEqual(response.returncode, expected, response.stdout + response.stderr)
                return json.loads(response.stdout)
            preview = cli("init", payload=configuration(), extra=("--dry-run",))
            self.assertTrue(preview["dry_run"])
            self.assertFalse(instance.exists())
            cli("init", payload=configuration())
            self.assertEqual(len([p for p in instance.rglob("*") if p.is_file()]), 4)
            def apply(*ops):
                state = store.load_snapshot(instance)
                return cli("apply", payload={"command_id": str(state["revision"]), "expected_revision": state["revision"],
                           "actor": {"id": "controller", "kind": "agent"}, "operations": list(ops)})
            apply(create(), {"op": "assess", "task_id": "a", "phase": "feasibility", "assessment": assessment()},
                  {"op": "progress", "task_id": "a", "summary": "Baseline ready", "next_steps": ["Implement candidate"]})
            before = {p: p.read_bytes() for p in instance.rglob("*") if p.is_file()}
            preview = cli("preflight", extra=("--task-id", "a"))
            self.assertEqual(preview["tasks"]["a"]["verdict"], "eligible")
            self.assertFalse(preview["reserves_resources"])
            brief = cli("context", extra=("--view", "summary", "--task-id", "a"))
            self.assertEqual(brief["task"]["progress"]["next_steps"], ["Implement candidate"])
            self.assertEqual(brief["preflight"]["eligible"], ["a"])
            self.assertIn("authorization", brief)
            self.assertEqual(before, {p: p.read_bytes() for p in instance.rglob("*") if p.is_file()})
            cli("start", extra=("--task-id", "a", "--command-id", "start-a"))
            details = {"data/v1": {"turn~out": ["initial", "confirmed"]}, "bad~2escape": True}
            apply({"op": "set_parameters", "task_id": "a", "parameters": details, "reason": "Import fixture"})
            pointer = "/parameters/data~1v1/turn~0out/1"
            args = ("--task-id", "a", "--view", "full", "--pointer")
            part = cli("context", extra=(*args, pointer))
            self.assertEqual(part["revision"], store.load_snapshot(instance)["revision"])
            self.assertEqual(part["task_id"], "a")
            self.assertEqual(part["pointer"], pointer)
            self.assertEqual(part["value"], "confirmed")
            index = cli("handoff", extra=(*args, "/parameters/data~1v1", "--keys-only"))
            self.assertEqual(index["keys"], ["turn~out"])
            self.assertNotIn("value", index)
            invalid_index = cli("context", extra=(*args, pointer, "--keys-only"), expected=1)
            self.assertEqual(invalid_index["error"], "POINTER_OBJECT_REQUIRED")
            array_pointer = "/parameters/data~1v1/turn~0out"
            for invalid in ("/parameters/missing", array_pointer + "/-1", array_pointer + "/01", "/parameters/bad~2escape"):
                with self.subTest(pointer=invalid):
                    self.assertFalse(cli("context", extra=(*args, invalid), expected=1)["ok"])
            handoff = cli("handoff", extra=("--task-id", "a", "--role", "worker", "--view", "full"))
            self.assertEqual(handoff["task"]["progress"]["summary"], "Baseline ready")
            self.assertEqual(cli("handoff", extra=("--task-id", "a", "--role", "worker", "--view", "full")), handoff)
            self.assertEqual(cli("handoff", extra=("--view", "full"), expected=1)["error"], "TASK_ID_REQUIRED")
            for name in ("context", "handoff"):
                recovered = cli(name, extra=("--view", "recovery"))
                self.assertEqual(recovered["schema"], "sjs-recovery/v6")
                self.assertEqual(recovered["task_id"], "a")
                self.assertEqual(recovered["task"]["progress"], handoff["task"]["progress"])
                self.assertFalse(recovered["dispatch"]["allowed"])
            wrong_view = cli("context", extra=("--view", "recovery", "--pointer", pointer), expected=1)
            self.assertEqual(wrong_view["error"], "POINTER_REQUIRES_FULL_VIEW")
            invalid_write = cli("apply", payload={}, extra=("--view", "recovery"), expected=1)
            self.assertEqual(invalid_write["error"], "CONTEXT_OPTIONS_REQUIRE_READ_COMMAND")
            self.assertEqual(store.load_snapshot(instance)["revision"], part["revision"])
            reported = apply({"op": "report", "task_id": "a", "candidate_version": "v1", "by": {"id": "worker", "kind": "agent"}, "evidence": ["artifacts/proof.json"]})
            before = {p: p.read_bytes() for p in instance.rglob("*") if p.is_file()}
            request = {"task_id": "a", "contract_version": 1, "candidate_version": "v1"}
            self.assertEqual(cli("reviewer-check", expected=1)["error"], "INPUT_REQUIRED")
            self.assertEqual(cli("reviewer-check", payload=[], expected=1)["error"], "INPUT_OBJECT_REQUIRED")
            self.assertFalse(cli("reviewer-check", payload=request)["eligible"])
            denied = cli("reviewer-check", payload={**request, "by": {"id": "worker", "kind": "agent"}})
            self.assertFalse(denied["eligible"])
            self.assertEqual(denied["reason"], "REVIEWER_NOT_INDEPENDENT")
            request["by"] = {"id": "reviewer", "kind": "agent"}
            eligible = cli("reviewer-check", payload=request)
            self.assertTrue(eligible["eligible"])
            self.assertEqual(eligible["revision"], reported["revision"])
            self.assertEqual(before, {p: p.read_bytes() for p in instance.rglob("*") if p.is_file()})
            data = assessment("acceptance", candidate_version="v1", contract_version=1, by={"id": "reviewer", "kind": "agent"},
                              checks={"works": {"status": "passed", "evidence": ["artifacts/proof.json"]}})
            apply({"op": "assess", "task_id": "a", "phase": "acceptance", "assessment": data}, {"op": "accept", "task_id": "a"})
            self.assertFalse(cli("reviewer-check", payload=request)["eligible"])
            self.assertTrue(cli("check")["ok"])
            self.assertEqual(cli("stats", expected=1)["error"], "ESTIMATES_DISABLED")
            self.assertEqual(cli("sync", expected=1)["error"], "FEISHU_DISABLED")
            (instance / "state.json").unlink()
            self.assertEqual(cli("context", extra=("--task-id", "a"))["task"]["status"], "accepted")
            self.assertTrue(cli("rebuild")["ok"])
            self.assertTrue(cli("check")["ok"])

    def test_shared_document_links_exist(self):
        sources = list(ROOT.glob("*.md")) + list((ROOT / "references").glob("*.md"))
        for path in sources:
            text = path.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if "://" in target or target.startswith("#"):
                    continue
                with self.subTest(document=path.name, target=target):
                    self.assertTrue((path.parent / target.split("#")[0]).exists())


if __name__ == "__main__":
    unittest.main()
