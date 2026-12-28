"""Offline checks for v6-specific boundaries."""
import sjs_config as config
import sjs_context as context
import sjs_store as store
from sjs_migrate import migrate
from test_sjs_v5 import WorkflowCase, configuration, create


class V6Tests(WorkflowCase):
    def test_task_radar_metadata_and_human_action_replay(self):
        self.init()
        task = create()
        task["parameters"] = {"task_radar": {"difficulty": 2.5, "estimated_hours": 3}}
        bad = {**task, "parameters": {"task_radar": {"difficulty": 1.8}}}
        self.error("INVALID_TASK_RADAR_DIFFICULTY", lambda: self.apply(bad))
        self.apply(task)
        self.start()
        binding = {"op": "assign_role", "task_id": "a", "role": "worker", "slot": "worker-a",
                   "domain": "default", "handle": "worker-session", "host_session": "lead-session",
                   "model": "fixture-model"}
        self.apply(binding)
        worker = self.state()["roles"]["worker-a"]
        self.assertEqual((worker["task_id"], worker["model"], worker["attempt"], worker["contract_version"]),
                         ("a", "fixture-model", 0, 1))
        hold = self.apply({"op": "pause", "task_id": "a", "pause_id": "manual-step",
                           "reason": "Device operation pending", "source": "fixture",
                           "resume_when": "Device confirmation recorded", "human_action": "Confirm on the device"})
        self.assertEqual(hold["outcomes"][0]["pause"]["human_action"], "Confirm on the device")
        self.apply({"op": "release_pause", "task_id": "a", "pause_id": "manual-step",
                    "version": hold["revision"], "source": "fixture", "reason": "Confirmed"})
        self.assertFalse(self.state()["pauses"])
        self.assertEqual(self.state()["tasks"]["a"]["parameters"]["task_radar"]["estimated_hours"], 3)
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_milestones_and_modules(self):
        self.init()
        self.assertFalse(self.apply(create())["reporting"]["notify"])
        self.assertTrue(self.start()["reporting"]["notify"])
        self.assertFalse(self.report()["reporting"]["notify"])
        self.apply({"op": "set_policy", "policy": {"reporting": "detailed"}}, human=True)
        self.assertTrue(self.report(version="next")["reporting"]["notify"])
        change = {"op": "set_modules", "modules": {"context_budget": True}}
        self.error("MODULE_CHANGE_REQUIRES_HUMAN", lambda: self.apply(change))
        self.apply(change, human=True)
        self.assertTrue(self.state()["config"]["modules"]["context_budget"])
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_event_review_survives_normal_updates(self):
        self.init()
        self.apply(create())
        self.start()
        op = {"op": "progress", "task_id": "a", "summary": "Check existing endpoint"}
        result = self.apply({**op, "direction_trigger": "external_dependency"})
        self.assertEqual(result["reporting"]["lead_review"], ["a"])
        self.assertFalse(result["reporting"]["notify"])
        self.apply(op)
        self.assertIn("a", context.build_context(self.state(), view="recovery")["direction_reviews"])
        self.apply({**op, "direction_resolution": "Existing endpoint works"})
        self.assertFalse(context.build_context(self.state())["direction_reviews"])
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_current_evidence_and_advisory_risk(self):
        self.init(policy={"reporting": "minimal"})
        self.apply(create(), create("b", depends_on=["a"]))
        self.start()
        self.report()
        self.assess(phase="acceptance")
        self.apply({"op": "progress", "task_id": "a", "summary": "older result"})
        self.report(version="v2")
        view = context.build_context(self.state(), view="recovery")["task"]
        self.assertEqual(view["evidence_summary"]["unverified_required"], ["works"])
        self.assertEqual(view["historical_progress"]["summary"], "older result")
        self.assess(phase="acceptance")
        self.apply({"op": "accept", "task_id": "a"})
        flag = {"op": "flag_risk", "task_id": "a", "id": "r", "reason": "frozen frame", "evidence": ["old.png"]}
        self.assertTrue(self.apply(flag)["reporting"]["notify"])
        self.assertTrue(self.start("b")["outcomes"][0]["decision"]["allowed"])
        view = context.build_context(self.state(), view="recovery", max_chars=50)
        self.assertIn("r", view["evidence_risks"])
        self.assertEqual(self.state()["tasks"]["a"]["status"], "accepted")
        self.apply({"op": "resolve_risk", "id": "r", "reason": "new frame verified", "evidence": ["new.png"]})
        self.assertFalse(context.build_context(self.state())["evidence_risks"])
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_offline_copy_preserves_source_and_requires_current_approval(self):
        # A small legacy ledger, with no dependency on the installed v5 package.
        root = self.root
        dest = self.base / "next"
        (root / "records").mkdir(parents=True)
        (root / "artifacts").mkdir()
        (root / "artifacts" / "proof.txt").write_text("v5")
        cfg = config.prepare_config(configuration())["config"]
        cfg.update(schema="sjs-run/v5", instance_id="stable", workspace=str(self.base),
                   template={"version": "5.4.0", "integrity": "old", "method": "old"})
        cfg["policy"].pop("reporting")
        cfg["policy"].pop("confirm")
        cfg["policy"]["mode"] = "manual"
        cfg["modules"] = {"estimates": False, "feishu": True}
        cfg["feishu"] = {"mode": "create", "title": "old"}
        store.atomic_json(root / "run.json", cfg)
        tasks = root / store.segment_name("tasks", 1)
        (root / store.segment_name("direction", 1)).touch()

        def append(seq, *ops):
            store._append(tasks, {"schema": "sjs-event/v5", "seq": seq, "stream": "tasks",
                                  "actor": {"kind": "human", "id": "fixture"}, "at": "2026-01-01T00:00:00Z",
                                  "request_hash": str(seq), "command_id": str(seq), "operations": list(ops)})

        append(1, {"op": "initialize", "config": cfg, "run_hash": config.digest(cfg)})
        append(2, create(), {"op": "sync_receipt", "receipt": {"provision_status": "unknown"}})
        self.error("V5_READ_ONLY", lambda: store.apply_command(root, {}))
        preview = migrate(root, dest, {}, dry_run=True)
        self.assertFalse(dest.exists())
        self.error("MIGRATION_APPROVAL_REQUIRED", lambda: migrate(root, dest, {}, dry_run=False))
        append(3, {"op": "progress", "task_id": "a", "summary": "old"})
        options = {"preview_id": preview["preview_id"], "approval": {"by": "user", "source": "fixture"}}
        self.error("MIGRATION_PREVIEW_CHANGED", lambda: migrate(root, dest, options, dry_run=False))
        before = tasks.read_bytes()
        options["preview_id"] = migrate(root, dest, {}, dry_run=True)["preview_id"]
        migrate(root, dest, options, dry_run=False)
        self.assertEqual(tasks.read_bytes(), before)
        self.assertFalse((root / "state.json").exists())
        self.assertEqual((dest / "artifacts" / "proof.txt").read_text(), "v5")
        state = store.load_snapshot(dest)
        self.assertEqual(state["config"]["instance_id"], "stable")
        self.assertIn("accept", state["config"]["policy"]["confirm"])
        self.assertTrue(state["config"]["modules"]["feishu"])
        self.assertEqual(state["sync"]["provision_status"], "unknown")
        self.assertEqual(state, store.rebuild(dest, persist=False))
        self.assertEqual(store.resolve_route("demo-v6", self.base), dest)
