"""Dispatch parity, ownership lifecycle and crash/replay tests. No project data."""
import hashlib
import json
from unittest import mock

import sjs_config as config
import sjs_context as context
import sjs_preflight as checks
import sjs_store as store
from sjs_resources import epoch
from test_sjs_v5 import WorkflowCase, create


class PreflightTests(WorkflowCase):
    def test_paused_owner_and_candidate_competition(self):
        self.init(limits={"max_parallel": 3})
        self.apply(create(resources=["editor"], paths=["src"]),
                   create("b", resources=["editor"], paths=["src/ui"]),
                   create("c", paths=["src"]),
                   create("d", paths=["docs"], depends_on=["a"]))
        before = self.state()
        pre = checks.preflight(before, root=self.root)
        self.assertEqual(pre["tasks"]["a"]["competes_with"], ["b", "c"])
        self.assertEqual(self.state(), before)
        self.start()
        self.apply({"op": "block", "task_id": "a", "reason": "stop"})
        pre = checks.preflight(self.state(), root=self.root)
        self.assertEqual(pre["counts"], {"blocked": 4})
        self.assertEqual(pre["tasks"]["a"]["primary"], "PAUSE_ACTIVE")
        self.assertEqual(pre["tasks"]["b"]["conflicts"][0],
                         {"owner": "a", "resources": ["editor"], "paths": ["src/ui"],
                          "path_overlap_count": 1, "owner_paused": True})
        for key, reason in [("b", "RESOURCE_BUSY"), ("c", "WRITE_SCOPE_OVERLAP"), ("d", "DEPENDENCY_BLOCKED")]:
            self.assertEqual(pre["tasks"][key]["primary"], reason)
            self.error(reason, lambda: self.start(key))
        view = context.build_context(self.state(), view="recovery")
        self.assertEqual(view["preflight"]["blocked_by_owner"], {"a": 2})
        self.assertEqual(view["preflight"]["waiting_on"], {"a": ["b", "c"]})
        self.assertFalse(view["preflight"]["eligible"])
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_short_summary_keeps_pauses_and_measures_itself(self):
        self.init()
        self.apply(create())
        self.start()
        self.apply({"op": "block", "task_id": "a", "reason": "operator stop"})
        view = context.build_context(self.state(), view="summary", max_chars=80)
        self.assertTrue(view["dispatch"]["hard_paused"])
        self.assertEqual(view["task"]["preflight"]["ownership"]["state"], "held")
        self.assertIn("authorization", view)
        self.assertEqual(view["measurements"]["chars"], len(config.canonical(view)))
        self.assertEqual(view["measurements"]["bytes"], len(config.canonical(view).encode()))

    def test_confirm_and_stale_snapshot(self):
        self.init("manual")
        self.apply(create(), create("b"))
        old = self.state()
        self.assertEqual(checks.preflight(old)["tasks"]["a"]["verdict"], "needs_confirmation")
        user = {"id": "user", "kind": "human"}
        self.assertEqual(checks.preflight(old, actor=user)["tasks"]["a"]["verdict"], "eligible")
        self.start(human=True)
        self.error("REVISION_CONFLICT", lambda: self.apply({"op": "start", "task_id": "b"},
                                                          human=True, revision=old["revision"]))
        self.assertEqual(checks.preflight(self.state(), actor=user)["tasks"]["b"]["primary"], "PARALLEL_LIMIT")
        old["config"]["template"]["method"] = "different"
        self.assertEqual(checks.preflight(old)["tasks"]["a"]["verdict"], "unknown")

    def test_all_rows_before_menu_truncation_and_budget(self):
        self.init(budget={"max_tasks": 1})
        self.apply(*(create(f"t{i:02}") for i in range(36)))
        self.assertEqual(context.build_context(self.state())["preflight"]["counts"], {"eligible": 36})
        self.start("t35")
        self.assertEqual(checks.preflight(self.state())["tasks"]["t34"]["primary"], "TASK_BUDGET_EXHAUSTED")

    def test_batch_rechecks_and_rollback(self):
        self.init(limits={"max_parallel": 2})
        self.apply(create(), create("b"))
        before = self.state()
        self.error("WRITE_SCOPE_OVERLAP", lambda: self.apply({"op": "start", "task_id": "a"},
                                                            {"op": "start", "task_id": "b"}))
        self.assertEqual(before, self.state())

    def test_final_note_no_longer_commands_next_steps(self):
        self.init()
        self.apply(create())
        self.start()
        self.report()
        self.apply({"op": "progress", "task_id": "a", "summary": "pending", "next_steps": ["retry"]})
        self.assess(phase="acceptance")
        self.apply({"op": "accept", "task_id": "a"})
        item = context.build_context(self.state(), view="recovery", task_id="a")["task"]
        self.assertEqual(item["historical_progress"]["summary"], "pending")
        self.assertEqual(item["evidence_summary"]["next_steps"], [])


class TransferTests(WorkflowCase):
    def prepare(self, **options):
        self.init(**options)
        self.apply(create(resources=["editor"]), create("b", resources=["editor"]))
        self.start()
        self.pause = self.apply({"op": "block", "task_id": "a", "reason": "wait"})["outcomes"][0]["pause"]
        self.original = self.state()["tasks"]["a"]

    def release(self, pause=None):
        pause = pause or self.pause
        return self.apply({"op": "release_pause", "task_id": "a", "pause_id": pause["pause_id"],
                           "version": pause["version"], "reason": "checked", "source": "decision"})

    def operation(self, reacquire=False, **extra):
        s = self.state()
        t = s["tasks"]["a"]
        base = {"task_id": "a", "expected_epoch": epoch(s, t), "contract_version": t["contract_version"]}
        if reacquire:
            base.update(yield_ref=t["resource_yield"]["seq"])
            fields = {"previous_input_digest": t["resource_yield"]["input_digest"]}
        else:
            base.update(pause_id=self.pause["pause_id"], pause_version=self.pause["version"])
            fields = {"external_settled": True, "pending_writes": 0, "execution": "stopped"}
        data = dict(base, **fields, instance_id=s["config"]["instance_id"], revision=s["revision"],
                    input_digest="1"*64, evidence="receipts/batch-1")
        data.update(extra)
        raw = json.dumps(data).encode()
        path = self.base / f"proof-{s['revision']}.json"
        path.write_bytes(raw)
        base["op"] = "reacquire_resources" if reacquire else "yield_resources"
        base["input_review" if reacquire else "receipt"] = {"ref": path.name, "digest": hashlib.sha256(raw).hexdigest()}
        return base

    def test_transfer_and_resume(self):
        self.prepare(limits={"max_parallel": 2})
        parked = self.operation()
        self.apply(parked, command_id="park")
        self.assertTrue(self.apply(parked, command_id="park")["duplicate"])
        self.error("RESOURCES_ALREADY_YIELDED", lambda: self.apply(self.operation()))
        self.assertIn(self.pause["pause_id"], self.state()["pauses"])
        self.assertEqual(checks.preflight(self.state())["tasks"]["b"]["verdict"], "eligible")
        self.start("b")
        self.error("PAUSE_ACTIVE", lambda: self.apply(self.operation(True)))
        self.release()
        self.error("RESOURCE_BUSY", lambda: self.apply(self.operation(True)))
        self.assertEqual(checks.preflight(self.state())["tasks"]["a"]["primary"], "RESOURCE_BUSY")
        self.finish("b")
        self.assertEqual(checks.preflight(self.state())["tasks"]["a"]["primary"], "INPUT_REVIEW_REQUIRED")
        self.error("INPUT_DRIFT_REVIEW_REQUIRED", lambda: self.apply(self.operation(True, input_digest="2"*64)))
        resume = self.operation(True, input_digest="2"*64, affected_checks=["works"], change_review="rerun")
        view = checks.preflight(self.state(), task_id="a", input_review=resume["input_review"])
        self.assertEqual(view["tasks"]["a"]["verdict"], "eligible")
        self.apply(resume, command_id="resume-owner")
        self.assertTrue(self.apply(resume, command_id="resume-owner")["duplicate"])
        state = self.state()
        t = state["tasks"]["a"]
        for key in ("started_at", "attempt", "contract", "resources", "paths", "tools"):
            self.assertEqual(t[key], self.original[key])
        self.assertNotEqual(epoch(state, t), parked["expected_epoch"])
        report = {"op": "report", "task_id": "a", "candidate_version": "new", "evidence": ["proof"]}
        self.error("STALE_RESOURCE_EPOCH", lambda: self.apply(report))
        self.error("STALE_RESOURCE_EPOCH", lambda: self.apply(dict(report, expected_epoch=parked["expected_epoch"])))
        self.apply(dict(report, expected_epoch=epoch(state, t)))
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_unverified_receipts_and_stale_identity(self):
        self.prepare()
        before = self.state()
        for field in [dict(execution="unknown"), dict(pending_writes=1), dict(external_settled=False)]:
            self.error("RESOURCE_STOP_UNVERIFIED", lambda: self.apply(self.operation(**field)))
        for field in [dict(revision=1), dict(task_id="b"), dict(instance_id="other"), dict(expected_epoch="old")]:
            self.error("RESOURCE_RECEIPT_MISMATCH", lambda: self.apply(self.operation(**field)))
        op = self.operation()
        self.error("RESOURCE_TRANSFER_MUST_BE_SINGLE", lambda: self.apply(op, op))
        self.error("STALE_PAUSE", lambda: self.apply(dict(op, pause_version=1)))
        self.error("STALE_RESOURCE_EPOCH", lambda: self.apply(dict(op, expected_epoch="stale")))
        (self.base / op["receipt"]["ref"]).write_bytes(b"{}")
        self.error("RESOURCE_RECEIPT_CHANGED", lambda: self.apply(op))
        self.error("RESOURCE_RECEIPT_PATH", lambda: self.apply(dict(op, receipt={"ref": "../bad"})))
        self.assertEqual(before, self.state())

    def test_multiple_pauses_and_bypass(self):
        self.prepare()
        p = self.apply({"op": "block", "task_id": "a", "reason": "second"})["outcomes"][0]["pause"]
        self.apply(self.operation())
        self.release()
        self.error("PAUSE_ACTIVE", lambda: self.apply(self.operation(True)))
        self.release(p)
        for op in [{"op": name, "task_id": "a"} for name in ("report","accept","nest","revise_contract","start")]+[
                create("child", parent_id="a")]:
            self.error("RESOURCES_YIELDED", lambda: self.apply(op))
        self.apply({"op": "cancel", "task_id": "a", "reason": "no longer needed"})
        self.assertEqual(self.state()["tasks"]["a"]["status"], "cancelled")

    def test_excludes_nested_running_children(self):
        self.init()
        self.apply(create())
        self.start()
        self.apply({"op":"nest","reason":"split","task_id":"a"}, create("child",parent_id="a"))
        self.pause = self.apply({"op":"block","task_id":"a","reason":"wait"})["outcomes"][0]["pause"]
        self.error("RESOURCE_TOP_LEVEL_LEAF_REQUIRED", lambda: self.apply(self.operation()))

    def test_crash_after_log_commit_and_old_snapshot_guard(self):
        self.prepare(budget={"max_tasks": 1})
        op = self.operation()
        with mock.patch.object(store, "_save_state", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.apply(op, command_id="park")
        (self.base / op["receipt"]["ref"]).unlink()
        self.assertTrue(self.apply(op, command_id="park")["duplicate"])
        self.release()
        self.apply(self.operation(True))
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))
        self.assertEqual(store.read_json(self.root/"state.json")["schema"], "sjs-state/v6+resources")

    def test_confirmation_and_workflow_pause(self):
        self.prepare(policy={"confirm": ["yield_resources", "reacquire_resources"]})
        self.error("HUMAN_CONFIRMATION_REQUIRED", lambda: self.apply(self.operation()))
        self.apply({"op":"pause", "pause_id":"global", "reason":"stop", "source":"owner", "resume_when":"ok"})
        self.error("PAUSE_ACTIVE", lambda: self.apply(self.operation(), human=True))
        version = self.state()["pauses"]["global"]["version"]
        self.apply({"op":"release_pause", "pause_id":"global", "version":version, "reason":"ok", "source":"owner"})
        self.apply(self.operation(), human=True)
        self.release()
        self.error("HUMAN_CONFIRMATION_REQUIRED", lambda: self.apply(self.operation(True)))
        self.apply(self.operation(True), human=True)
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_repeated_cycles_fence_stale_receipts(self):
        self.prepare()
        initial = self.operation()
        self.apply(initial)
        self.release()
        resume = self.operation(True)
        self.apply(resume)
        self.pause = self.apply({"op":"block", "task_id":"a", "reason":"other stop"})["outcomes"][0]["pause"]
        again = self.operation()
        self.error("STALE_RESOURCE_EPOCH", lambda: self.apply(dict(again, expected_epoch=initial["expected_epoch"])))
        self.apply(again)
        self.release()
        self.error("STALE_RESOURCE_EPOCH", lambda: self.apply(resume))
        self.error("STALE_RESOURCE_YIELD", lambda: self.apply(dict(self.operation(True), yield_ref=resume["yield_ref"])))
        self.apply(self.operation(True))
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))
