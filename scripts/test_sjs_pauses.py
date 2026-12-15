"""Hard pauses cover writes, views and replay without upgrading old notes."""
import sjs_context as context
import sjs_estimates as estimates
import sjs_feishu as feishu
import sjs_store as store
from test_sjs_modules import FakeLark, host_records
from test_sjs_v5 import WorkflowCase, create


def pause(key="review", **scope):
    return {"op": "pause", "pause_id": key, "reason": "Check results",
            "source": "request-1", "resume_when": "Review confirmed", **scope}


def release(record):
    return {"op": "release_pause", "pause_id": record["pause_id"], "version": record["version"],
            "reason": "Review confirmed", "source": "receipt-1",
            **({"task_id": record["task_id"]} if record["task_id"] else {})}


class PauseTests(WorkflowCase):
    def test_block_prevents_start_and_accept_and_releases_one_version(self):
        self.init()
        self.apply(create())
        self.assess()
        block = {"op": "block", "task_id": "a", "reason": "Review pending"}
        first = self.apply(block, command_id="hold")["outcomes"][0]["pause"]
        self.assertEqual(first["source"], "hold")
        self.assertEqual(first["placed_by"], {"id": "controller", "kind": "agent"})
        view = context.build_context(self.state(), task_id="a")
        self.assertFalse(view["menu"][0]["ready"])
        self.assertEqual(view["menu"][0]["reason"], block["reason"])
        self.assertEqual(view["role"]["session"]["action"], "wait")
        recovery = context.build_context(self.state(), task_id="a", view="recovery", max_chars=60)
        self.assertEqual(view["dispatch"], recovery["dispatch"])
        self.assertEqual(view["dispatch"]["sources"][0]["value"], first)
        self.assertTrue(view["dispatch"]["hard_paused"])
        self.error("PAUSE_ACTIVE", self.start)
        self.error("PAUSE_ACTIVE", lambda: self.start(human=True))
        self.apply(release(first))
        self.assertTrue(context.build_context(self.state())["menu"][0]["ready"])
        self.start()
        self.report()
        self.assess(phase="acceptance")
        second = self.apply(block)["outcomes"][0]["pause"]
        self.assertNotEqual(first["pause_id"], second["pause_id"])
        self.error("PAUSE_ACTIVE", lambda: self.apply({"op": "accept", "task_id": "a"}))
        self.apply(release(second), {"op": "accept", "task_id": "a"})
        self.assertEqual(self.state()["tasks"]["a"]["status"], "accepted")
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())

    def test_subtree_and_independent_sibling_and_cascading_failure(self):
        self.init(limits={"max_parallel": 2})
        self.apply(create("parent"))
        self.assess("parent")
        self.start("parent")
        self.apply({"op": "nest", "task_id": "parent", "reason": "Independent branches"},
                   create("left", parent_id="parent", paths=["left"]),
                   create("right", parent_id="parent", paths=["right"]))
        self.assess("left")
        self.assess("right")
        self.apply(pause("all", task_id="parent"), pause("local", task_id="left"))
        holds = self.state()["pauses"]
        self.error("PAUSE_ACTIVE", lambda: self.apply(create("new", parent_id="parent")))
        self.error("PAUSE_ACTIVE", lambda: self.start("right"))
        self.assertEqual(len(context.build_context(self.state(), task_id="left")["dispatch"]["sources"]), 2)
        self.apply(release(holds["all"]))
        self.error("PAUSE_ACTIVE", lambda: self.start("left"))
        self.start("right")
        before = self.state()
        self.error("PAUSE_ACTIVE", lambda: self.apply({"op": "fail", "task_id": "right", "reason": "No result"}))
        self.assertEqual(self.state(), before)
        self.finish("right")
        self.apply(release(holds["local"]))
        self.start("left")
        self.finish("left")
        self.finish("parent")
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())

    def test_permissions_scope_version_idempotence_and_approval(self):
        self.init()
        self.apply(create(), pause(task_id="a"))
        unlock = release(self.state()["pauses"]["review"])
        command = self.command(unlock)
        command["actor"]["id"] = "another"
        self.error("PAUSE_RELEASE_FORBIDDEN", lambda: store.apply_command(self.root, command))
        for value in (None, "", " ", []):
            command["actor"]["principal_id"] = value
            self.error("INVALID_PRINCIPAL_ID", lambda: store.apply_command(self.root, command))
        self.error("STALE_PAUSE", lambda: self.apply({**unlock, "version": 1}))
        self.error("PAUSE_SCOPE_MISMATCH", lambda: self.apply({k: v for k, v in unlock.items() if k != "task_id"}))
        retry = self.command(unlock)
        store.apply_command(self.root, retry)
        self.assertTrue(store.apply_command(self.root, retry)["duplicate"])
        self.error("PAUSE_NOT_ACTIVE", lambda: self.apply(unlock))
        self.error("PAUSE_ID_REUSED", lambda: self.apply(pause()))
        self.apply(pause("operator"), human=True)
        self.apply(pause("relayed", approval={"by": "owner", "source": "instruction"}))
        for record in self.state()["pauses"].values():
            self.error("PAUSE_RELEASE_FORBIDDEN", lambda: self.apply(release(record)))
            self.error("INVALID_PAUSE_APPROVAL", lambda: self.apply(
                {**release(record), "approval": {"by": "owner", "source": " "}}))
            self.apply(release(record), human=True)
        self.assertEqual(self.state()["pauses"], {})

    def test_late_writes_reconciliation_and_atomic_envelopes(self):
        self.init(modules={"feishu": True}, feishu={"mode": "bind", "base_token": "base", "table_id": "table"})
        self.apply(create())
        self.assess()
        self.start()
        late = self.command({"op": "report", "task_id": "a", "candidate_version": "v1", "evidence": ["result"]})
        self.apply(pause())
        self.error("REVISION_CONFLICT", lambda: store.apply_command(self.root, late))
        self.error("PAUSE_ACTIVE", self.report)
        self.error("PAUSE_ACTIVE", lambda: self.apply({"op": "resume"}, human=True))
        self.error("PAUSE_ACTIVE", lambda: self.apply(create("new")))
        self.error("PAUSE_ACTIVE", lambda: self.apply({"op": "apply_direction", "assessment_id": "route"}))
        self.error("PAUSE_ACTIVE", lambda: self.apply({"op": "set_parameters", "parameters": {}, "reason": "retry"}))
        remote = FakeLark()
        self.error("PAUSE_ACTIVE", lambda: feishu.sync(self.root, invoke=remote))
        self.assertEqual(remote.calls, [])
        self.assertTrue(feishu.sync(self.root, event="probe", invoke=remote)["ok"])
        self.assertTrue(feishu.sync(self.root, dry_run=True, invoke=remote)["ok"])
        receipt = {"op": "sync_receipt", "receipt": {"external_id": "completed"}}
        self.error("PAUSE_ACTIVE", lambda: self.apply(receipt, late["operations"][0]))
        self.assertEqual(self.state()["sync"], {})
        self.apply(receipt, {"op": "usage", "tokens": 12, "source": "meter"},
                   {"op": "progress", "task_id": "a", "summary": "External action completed, receipt saved"})
        self.assertEqual(self.state()["sync"]["external_id"], "completed")
        self.assertIsNone(self.state()["tasks"]["a"]["candidate"])
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())
        self.apply(release(self.state()["pauses"]["review"]), pause("task", task_id="a"), create("b"))
        self.assertEqual(feishu.sync(self.root, invoke=remote)["paused"], ["a"])
        self.assertEqual(remote.upserts, 1)
        self.apply(release(self.state()["pauses"]["task"]))
        self.finish()

    def test_estimates_cannot_publish_late_or_paused_samples(self):
        self.init(modules={"estimates": True}, estimates={"library": "library.jsonl"})
        self.apply(create(), {"op": "start", "task_id": "a"},
                   {"op": "nest", "task_id": "a", "reason": "Separate output"},
                   create("child", parent_id="a"), {"op": "start", "task_id": "child"}, human=True)
        self.apply({"op": "timing", "task_id": "child", "sample": {
            "id": "s", "source": "host", "thread_id": "thread", "turn_id": "turn",
            "records": host_records(), "host_started_at": "2026-01-01T10:00:00Z"}})
        self.finish("child")
        before = self.state()
        self.apply(pause("workflow"), pause("parent", task_id="a"))
        self.error("REVISION_CONFLICT", lambda: estimates.stats(self.root, before, append_library=True))
        self.error("PAUSE_ACTIVE", lambda: estimates.stats(self.root, self.state(), append_library=True))
        self.assertTrue(estimates.stats(self.root, self.state())["ok"])
        self.apply(release(self.state()["pauses"]["workflow"]))
        self.assertEqual(estimates.stats(self.root, self.state(), append_library=True)["library_appended"], 0)
        self.apply(release(self.state()["pauses"]["parent"]))
        result = estimates.stats(self.root, self.state(), append_library=True)
        self.assertEqual(result["library_appended"], 1)
        self.assertEqual(result["calibration_factor"], 1)

    def test_legacy_block_replays_as_note_without_a_permanent_lock(self):
        self.init()
        self.apply(create())
        self.assess()
        before = self.state()
        command = self.command({"op": "block", "task_id": "a", "reason": "old note"})
        # Append the old wire format directly, without the new normalization.
        event, _ = store._prepare(self.root, before, command)
        store._append(self.root / store.segment_name("tasks", 1), event)
        state = self.state()
        self.assertEqual(state, store.rebuild(self.root, persist=False))
        dispatch = context.build_context(state, task_id="a", view="recovery")["dispatch"]
        self.assertFalse(dispatch["hard_paused"])
        self.assertEqual(dispatch["status"], "blocked")
        menu = context.build_context(state)["menu"][0]
        self.assertFalse(menu["ready"])
        self.assertTrue(menu["advisory"])
        self.start()
        self.finish()
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())
