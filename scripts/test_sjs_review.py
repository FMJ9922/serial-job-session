"""Reviewer eligibility, reusable evidence and event replay."""
from __future__ import annotations

import sjs_context as context
import sjs_store as store
from sjs_model import reduce_command
from sjs_review import reviewer_check
from test_sjs_v5 import WorkflowCase, assessment, create


def identity(key, **extra):
    return {"id": key, "kind": "agent", **extra}


def source(key, version="v1"):
    return {"task_id": key, "contract_version": 1, "candidate_version": version}


def candidate(key="a", version="v1", **extra):
    return {"op": "report", "task_id": key, "candidate_version": version, "by": identity("worker-" + key),
            "evidence": ["artifacts/result"], **extra}


class ReviewerTests(WorkflowCase):
    def submitted(self, key="a", **extra):
        self.apply(create(key), {"op": "start", "task_id": key}, candidate(key, **extra), human=True)

    def query(self, key="a", version="v1", **extra):
        return reviewer_check(self.state(), {**source(key, version), "by": identity("independent"), **extra})

    def test_versioned_read_only_answer_and_missing_identity(self):
        self.init()
        self.submitted()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.query()
        self.assertTrue(result["eligible"])
        self.assertEqual(result["revision"], self.state()["revision"])
        self.assertEqual((result["contract_version"], result["candidate_version"]), (1, "v1"))
        self.assertEqual(reviewer_check(self.state(), source("a"))["reason"], "REVIEWER_IDENTITY_REQUIRED")
        for by in (None, {}, identity(""), identity(" worker-a "), identity("other", principal_id=""),
                   identity("other", principal_id=None), identity("other", kind=[])):
            with self.subTest(by=by):
                self.assertEqual(self.query(by=by)["reason"], "REVIEWER_IDENTITY_REQUIRED")
        for version in (True, 1.0, None, 2):
            self.assertEqual(self.query(contract_version=version)["reason"], "STALE_CONTRACT")
        self.assertEqual(self.query(key="missing")["reason"], "TASK_NOT_FOUND")
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        data = assessment(contract_version=1, candidate_version="v1")
        self.error("REVIEWER_IDENTITY_REQUIRED", lambda: self.apply({
            "op": "assess", "task_id": "a", "phase": "acceptance", "assessment": data}))

    def test_aliases_and_reviewer_role_reuse_require_known_principal(self):
        self.init()
        self.submitted(by=identity("old-handle", principal_id="author"), contributors=["coauthor"])
        for by in (identity("new-handle", principal_id="author"), identity("old-handle", principal_id="other"),
                   identity("author"), identity("coauthor")):
            with self.subTest(by=by):
                self.assertEqual(self.query(by=by)["reason"], "REVIEWER_NOT_INDEPENDENT")
                self.error("REVIEWER_NOT_INDEPENDENT", lambda: self.assess(phase="acceptance", by=by))
        role = {"op": "assign_role", "slot": "review", "role": "reviewer", "domain": "default",
                "handle": "new-handle", "host_session": "new-session"}

        def full():
            return context.build_context(self.state(), task_id="a", role="reviewer", host_session="new-session")

        self.assertEqual(full()["task"]["contributors"], ["author", "coauthor", "old-handle"])
        self.assertNotIn("contributors", context.build_context(self.state(), task_id="a", view="recovery")["task"])
        for fields, expected in (({}, "spawn"), ({"principal_id": "author"}, "spawn"),
                                 ({"principal_id": "independent"}, "reuse")):
            self.apply({**role, **fields})
            self.assertEqual(full()["role"]["session"]["action"], expected)
        self.error("INVALID_PRINCIPAL_ID", lambda: self.apply({**role, "principal_id": " "}))
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_two_rejections_require_fresh_principal_and_current_candidate(self):
        self.init()
        self.submitted()
        for i in (1, 2):
            self.assess(phase="acceptance", by=identity("session-" + str(i), principal_id="r" + str(i)))
            self.apply({"op": "reject", "task_id": "a", "reason": "failed in the host"})
            self.assertEqual(self.query(version="v" + str(i))["reason"], "NOT_AWAITING_ACCEPTANCE")
            self.apply(candidate(version="v" + str(i + 1)))
        self.assertEqual(self.query()["reason"], "STALE_CANDIDATE")
        for key in ("r1", "r2"):
            by = identity("fresh-handle", principal_id=key)
            self.assertEqual(self.query(version="v3", by=by)["reason"], "FRESH_REVIEWER_REQUIRED")
            self.error("FRESH_REVIEWER_REQUIRED", lambda: self.assess(phase="acceptance", by=by))
        self.assertTrue(self.query(version="v3")["eligible"])
        self.assess(phase="acceptance")
        self.apply({"op": "accept", "task_id": "a"})
        self.assertEqual(self.query(version="v3")["reason"], "TASK_NOT_ACTIVE")
        self.error("TASK_NOT_ACTIVE", lambda: self.assess(phase="acceptance"))
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_transitive_contributors_and_extra_review_sources_survive_replay(self):
        self.init()
        self.submitted("prior", by=identity("old", principal_id="origin"))
        self.assess("prior", "acceptance")
        self.apply({"op": "accept", "task_id": "prior"})
        self.submitted("middle", reuse_from=[source("prior")])
        self.apply({"op": "fail", "task_id": "middle", "reason": "preserve observed output"})
        self.submitted(reuse_from=[source("middle")])
        self.assertEqual(self.query()["reuse_from"], [source("middle")])
        for key in ("origin", "worker-middle"):
            by = identity("later", principal_id=key)
            self.assertEqual(self.query(by=by, reuse_from=[])["reason"], "REVIEWER_NOT_INDEPENDENT")
            self.error("REVIEWER_NOT_INDEPENDENT", lambda: self.assess(phase="acceptance", by=by))
        self.assess(phase="acceptance")
        self.apply({"op": "accept", "task_id": "a"})
        self.submitted("followup")
        refs = [source("a")]
        self.assertEqual(self.query("followup", by=identity("origin"), reuse_from=refs)["reason"],
                         "REVIEWER_NOT_INDEPENDENT")
        self.error("REVIEWER_NOT_INDEPENDENT", lambda: self.assess(
            "followup", "acceptance", by=identity("origin"), reuse_from=refs))
        self.assess("followup", "acceptance", reuse_from=refs)
        self.assertEqual(self.query("followup")["reuse_from"], refs)
        self.assertEqual(self.query("followup", by=identity("origin"))["reason"], "REVIEWER_NOT_INDEPENDENT")
        self.assertEqual(self.state(), store.rebuild(self.root, persist=False))

    def test_stale_reuse_sources_block_submission_review_and_acceptance(self):
        self.init(limits={"max_parallel": 2})
        self.apply(create("prior", paths=["first"]), {"op": "start", "task_id": "prior"},
                   candidate("prior"), human=True)
        self.apply(create("a", paths=["second"]), {"op": "start", "task_id": "a"}, human=True)
        for refs, reason in (([source("prior", "v0")], "STALE_REUSE_SOURCE"),
                             ([source("missing")], "REUSE_SOURCE_NOT_FOUND"),
                             ([source("a")], "INVALID_REUSE_SOURCE"),
                             (["prior"], "INVALID_REUSE_SOURCE"),
                             (None, "INVALID_REUSE_SOURCES")):
            self.error(reason, lambda: self.apply(candidate(reuse_from=refs)))
        self.apply(candidate(reuse_from=[source("prior")]))
        self.assess(phase="acceptance")
        self.apply(candidate("prior", "v2"))
        self.assertEqual(self.query()["reason"], "STALE_REUSE_SOURCE")
        self.error("STALE_REUSE_SOURCE", lambda: self.assess(phase="acceptance"))
        self.error("STALE_REUSE_SOURCE", lambda: self.apply({"op": "accept", "task_id": "a"}, human=True))
        self.apply(candidate(version="v2", reuse_from=[source("prior", "v2")]))
        self.assertTrue(self.query(version="v2")["eligible"])

    def test_tightening_policy_rechecks_identity_before_acceptance(self):
        self.init(policy={"independent_review": False})
        self.submitted()
        self.assertTrue(self.query(by=identity("worker-a"))["eligible"])
        self.assess(phase="acceptance", by=identity("worker-a"))
        self.apply({"op": "set_policy", "policy": {"independent_review": True}})
        self.error("REVIEWER_NOT_INDEPENDENT", lambda: self.apply({"op": "accept", "task_id": "a"}))

    def test_malformed_report_binding_fails_before_commit(self):
        self.init()
        self.apply(create(), {"op": "start", "task_id": "a"}, human=True)
        before = self.state()
        for op, reason in ((candidate(contributors="other"), "INVALID_CONTRIBUTORS"),
                           (candidate(contributors=[" "]), "INVALID_CONTRIBUTORS"),
                           (candidate(by=identity("worker", principal_id=[])), "CONTRIBUTOR_IDENTITY_REQUIRED"),
                           (candidate(version=True), "INVALID_CANDIDATE_VERSION")):
            self.error(reason, lambda: self.apply(op))
        self.assertEqual(self.state(), before)

    def test_legacy_unvalidated_metadata_is_not_a_review_binding(self):
        self.init()
        self.apply(create(), {"op": "start", "task_id": "a"}, human=True)
        state = self.state()

        def event(before, *ops):
            seq = before["revision"] + 1
            return {"seq": seq, "command_id": str(seq), "request_hash": str(seq), "at": before["updated_at"],
                    "actor": identity("controller"), "operations": list(ops)}

        data = assessment(by=identity("reviewer", principal_id="worker-a"), reuse_from="old note",
                          contract_version=1, candidate_version="v1",
                          checks={"works": {"status": "passed", "evidence": ["observation"]}})
        legacy = event(state,
                       candidate(reuse_from="project-specific text", by=identity("worker-a", principal_id="legacy")),
                       {"op": "assign_role", "role": "reviewer", "domain": "default", "slot": "review",
                        "host_session": "host", "handle": "active", "principal_id": "legacy"},
                       {"op": "assess", "task_id": "a", "phase": "acceptance", "assessment": data,
                        "reuse_contributors": ["unvalidated"]})
        recovered, _ = reduce_command(state, legacy, replay=True)
        task = recovered["tasks"]["a"]
        self.assertEqual(task["contributors"], ["worker-a"])
        self.assertNotIn("reuse_from", task["candidate"])
        self.assertNotIn("principal_id", recovered["roles"]["review"])
        rejected, _ = reduce_command(recovered, event(recovered, {"op": "reject", "task_id": "a",
                                                                 "reason": "retry"}), replay=True)
        self.assertEqual(rejected["tasks"]["a"]["reviewers"], ["reviewer"])
        accepted, _ = reduce_command(recovered, event(recovered, {"op": "accept", "task_id": "a"}))
        self.assertEqual(accepted["tasks"]["a"]["status"], "accepted")
