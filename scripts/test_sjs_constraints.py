"""Workflow-only constraints, inheritance and deterministic legacy replay."""
import sjs_config as config
import sjs_context as context
import sjs_store as store
from test_sjs_v5 import WorkflowCase, assessment, configuration, create


CAP = "/render/samples"


def samples(value):
    return {"render": {"samples": value}}


def update(value, **scope):
    return {"op": "set_parameters", "reason": "Revise sample count", "parameters": samples(value), **scope}


class ConstraintTests(WorkflowCase):
    def choose(self, conclusion, human=False, **extra):
        data = assessment("direction", score=1, risk="high", route="A", candidates=["A", "B"],
                          conclusion=conclusion, **extra)
        self.apply({"op": "assess_direction", "assessment": data})
        result = self.apply({"op": "apply_direction", "assessment_id": data["id"]}, human=human)
        return result["outcomes"][0]["decision"]

    def test_blocking_assessment_prevents_automatic_adoption(self):
        self.init(parameters=samples(0))
        self.apply(create(parameters=samples(1)))
        view = context.build_context(self.state(), task_id="a")
        self.assertEqual(view["parameters"], samples(1))
        self.assertNotIn("parameter_constraints", view)
        self.assertFalse(self.choose("blocking")["allowed"])
        self.assertTrue(self.choose("uncertain")["allowed"])
        self.assertEqual(self.state()["route"]["route"], "A")
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())

    def test_direction_pass_does_not_bypass_confirmation(self):
        self.init(policy={"direction_must_pass": True, "confirm": ["apply_direction"]})
        self.assertEqual(self.choose("pass"), {"allowed": False, "reason": "human_decision"})
        self.assertTrue(self.choose("pass", human=True)["allowed"])

    def test_approval_requires_both_identity_and_source_as_nonblank_text(self):
        self.init(policy={"capped_parameters": [CAP]}, parameters=samples(0))
        valid = {"by": "operator", "source": "instruction-1"}
        for field in valid:
            for value in ("", "   ", 1, True, {"id": "a"}):
                op = update(1, approval={**valid, field: value})
                self.error("POLICY_RELAXATION_REQUIRES_HUMAN", lambda: self.apply(op))
        self.apply(update(1, approval=valid))
        self.assertEqual(self.state()["config"]["parameters"], samples(1))

    def test_explicit_direction_rule_checks_before_human_and_full_ai(self):
        self.init(policy={"direction_must_pass": True})
        for conclusion in ("blocking", "uncertain"):
            for human in (False, True):
                self.assertEqual(self.choose(conclusion, human), {"allowed": False, "reason": "direction_not_passed"})
        for evidence in ([], ["  "], [None]):
            self.assertEqual(self.choose("pass", evidence=evidence), {"allowed": False, "reason": "evidence_missing"})
        self.assertIsNone(self.state()["route"])
        self.assertTrue(self.choose("pass")["allowed"])
        route = self.state()["route"]
        self.assertFalse(self.choose("blocking")["allowed"])
        self.assertEqual(self.state()["route"], route)
        relax = {"op": "set_policy", "policy": {"direction_must_pass": False}}
        self.error("POLICY_RELAXATION_REQUIRES_HUMAN", lambda: self.apply(relax))
        self.apply(relax, human=True)
        self.assertFalse(self.choose("blocking")["allowed"])
        self.assertTrue(self.choose("uncertain")["allowed"])
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())

    def test_invalid_opt_in_rules_do_not_silently_disappear(self):
        for value in (None, "", 0, "true", []):
            self.error("INVALID_POLICY", lambda: self.init(policy={"direction_must_pass": value}))
        for paths in (None, "", CAP, [1], ["render/samples"], ["/~x"], [CAP, CAP]):
            self.error("INVALID_POLICY", lambda: self.init(policy={"capped_parameters": paths}))
        self.error("CAPPED_PARAMETER_REQUIRED", lambda: self.init(policy={"capped_parameters": [CAP]}))
        for value in (False, -1, "0", {}, [], float("inf"), float("nan")):
            raw = configuration(policy={"capped_parameters": [CAP]}, parameters=samples(value))
            self.error("INVALID_CAPPED_PARAMETER", lambda: config.prepare_config(raw))
        self.assertFalse(self.root.exists())

    def test_zero_cannot_be_raised_or_removed_by_replacing_a_container(self):
        self.init(policy={"capped_parameters": [CAP]}, parameters=samples(0))
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(create(parameters=samples(1))))
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(create(parameters=samples(10 ** 400))))
        self.apply(create(parameters={"render": {"width": 500}}))
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(update(1, task_id="a"), human=True))
        for invalid in ({"render": []}, {"render": False}, samples(""), samples(None), samples(-1)):
            self.error("INVALID_CAPPED_PARAMETER", lambda: self.apply(create("b", parameters=invalid)))
            op = {"op": "set_parameters", "task_id": "a", "parameters": invalid, "reason": "Test replacement"}
            self.error("INVALID_CAPPED_PARAMETER", lambda: self.apply(op))
        view = context.build_context(self.state(), task_id="a")
        self.assertEqual(view["parameters"], {"render": {"samples": 0, "width": 500}})
        self.assertEqual(view["parameter_constraints"][CAP]["ceiling"], 0)
        self.error("POLICY_RELAXATION_REQUIRES_HUMAN", lambda: self.apply(update(1)))
        self.apply(update(1), human=True)
        self.apply(update(1, task_id="a"))
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())

    def test_parent_cap_is_inherited_and_existing_overrides_rechecked(self):
        self.init(policy={"capped_parameters": [CAP]}, parameters=samples(8))
        self.apply(create(parameters=samples(4)), create("other", parameters=samples(7)))
        self.assess()
        self.start()
        self.apply({"op": "nest", "task_id": "a", "reason": "Separate subtask"})
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(create("bad", parent_id="a", parameters=samples(5))))
        self.apply(create("child", parent_id="a", parameters=samples(3)))
        old = self.state()
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(update(2, task_id="a")))
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(update(6)))
        self.assertEqual(self.state(), old)
        self.apply(update(0, task_id="child"), update(2, task_id="a"), update(7))
        view = context.build_context(self.state(), task_id="child")
        self.assertEqual(view["parameter_constraints"][CAP], {"ceiling": 0, "sources": [
            {"scope": "workflow", "value": 7}, {"scope": "task", "task_id": "a", "value": 2},
            {"scope": "task", "task_id": "child", "value": 0}]})
        self.assertEqual(view["parameters"], samples(0))
        self.error("POLICY_RELAXATION_REQUIRES_HUMAN", lambda: self.apply(update(1, task_id="child")))
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(update(3, task_id="child"), human=True))
        self.apply(update(1, task_id="child"), human=True)
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())

    def test_enabling_caps_rejects_conflicts_and_ignores_legacy_shadow_policy(self):
        self.init(parameters=samples(3))
        self.apply(create(parameters=samples(4)))
        enable = {"op": "set_policy", "policy": {"capped_parameters": [CAP], "direction_must_pass": True}}
        self.error("PARAMETER_CAP_EXCEEDED", lambda: self.apply(enable))
        self.assertNotIn("capped_parameters", self.state()["config"]["policy"])
        self.apply(update(2, task_id="a"), enable)
        shadow = {"direction_must_pass": False, "capped_parameters": []}
        self.error("WORKFLOW_POLICY_ONLY", lambda: self.apply(create("b", policy=shadow), human=True))
        self.error("WORKFLOW_POLICY_ONLY", lambda: self.apply({"op": "set_policy", "task_id": "a", "policy": shadow}))
        self.error("POLICY_RELAXATION_REQUIRES_HUMAN", lambda: self.apply({"op": "set_policy", "policy": {"capped_parameters": []}}))
        state = self.state()
        state["tasks"]["a"]["policy"].update(shadow)
        view = context.build_context(state, task_id="a")
        self.assertEqual(view["policy"]["capped_parameters"], [CAP])
        self.assertTrue(view["policy"]["direction_must_pass"])
        self.assertEqual(view["parameter_constraints"][CAP]["ceiling"], 2)
        self.assertEqual(store.rebuild(self.root, persist=False), self.state())

    def test_pointer_escapes_are_literal_and_non_capped_values_still_merge(self):
        self.init(policy={"capped_parameters": ["/a~1b/~0"]}, parameters={"a/b": {"~": 1}, "a": {"b": 0}})
        self.apply(create(parameters={"a/b": {"~": 0.5}, "a": {"b": 3}}))
        view = context.build_context(self.state(), task_id="a")
        self.assertEqual(view["parameters"], {"a/b": {"~": 0.5}, "a": {"b": 3}})
        self.assertEqual(view["parameter_constraints"]["/a~1b/~0"]["ceiling"], 0.5)
