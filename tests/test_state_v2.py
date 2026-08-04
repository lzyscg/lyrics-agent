"""Tests for Agent Loop v2 workflow phases, action matrix and delivery predicate.

Spec: docs/superpowers/specs/2026-07-30-supervisor-semantic-adjudication-design.md
(§6 action enum, §7 delivery joint predicate, §8 phase/action matrix).
"""

from __future__ import annotations

import unittest

from app.state import (
    PHASE_TRANSITIONS,
    SupervisorAction,
    WorkflowPhase,
    allowed_actions_v2,
    can_deliver,
)


ALL_CONDITIONS_MET = dict(
    case_phase="review_completed",
    content_version="v3",
    latest_version="v3",
    hard_gate_passed=True,
    template_gate_passed=True,
    review_artifact_exists=True,
    review_turn_completed=True,
    review_session_is_cold=True,
    supervisor_refs_match=True,
    no_open_tickets=True,
    no_runtime_drift=True,
    attempt_is_winning=True,
    budget_ok=True,
)

# 每个 can_deliver 参数（及其破坏方式）对应的稳定错误码（§7 条件 1-10）。
CONDITION_FAILURES = {
    "case_phase": ("gates_passed", "case_not_deliverable_phase"),
    "content_version": ("v2", "content_version_not_latest"),
    "hard_gate_passed": (False, "hard_gate_not_passed"),
    "template_gate_passed": (False, "template_gate_not_passed"),
    "review_artifact_exists": (False, "review_artifact_missing"),
    "review_turn_completed": (False, "review_turn_not_completed"),
    "review_session_is_cold": (False, "review_session_not_cold"),
    "supervisor_refs_match": (False, "supervisor_refs_mismatch"),
    "no_open_tickets": (False, "open_tickets_or_turns"),
    "no_runtime_drift": (False, "runtime_contract_drift"),
    "attempt_is_winning": (False, "attempt_not_winning"),
    "budget_ok": (False, "budget_exceeded"),
}


class WorkflowPhaseTests(unittest.TestCase):
    def test_enum_has_all_expected_phases(self):
        self.assertEqual(
            {member.value for member in WorkflowPhase},
            {
                "initial",
                "generator_candidate_ready",
                "gates_passed",
                "gates_failed",
                "review_completed",
                "generator_dispatch_pending",
                "review_dispatch_pending",
                "gate_pending",
                "repair_dispatch_pending",
                "delivery_pending",
            },
        )

    def test_members_are_string_valued(self):
        self.assertEqual(WorkflowPhase.INITIAL, "initial")
        self.assertEqual(WorkflowPhase.GENERATOR_CANDIDATE_READY, "generator_candidate_ready")
        self.assertEqual(WorkflowPhase.GATES_PASSED, "gates_passed")
        self.assertEqual(WorkflowPhase.GATES_FAILED, "gates_failed")
        self.assertEqual(WorkflowPhase.REVIEW_COMPLETED, "review_completed")
        self.assertEqual(WorkflowPhase.GENERATOR_DISPATCH_PENDING, "generator_dispatch_pending")
        self.assertEqual(WorkflowPhase.REVIEW_DISPATCH_PENDING, "review_dispatch_pending")
        self.assertEqual(WorkflowPhase.GATE_PENDING, "gate_pending")
        self.assertEqual(WorkflowPhase.REPAIR_DISPATCH_PENDING, "repair_dispatch_pending")
        self.assertEqual(WorkflowPhase.DELIVERY_PENDING, "delivery_pending")


class SupervisorActionTests(unittest.TestCase):
    def test_enum_has_all_eight_actions(self):
        self.assertEqual(
            {member.value for member in SupervisorAction},
            {
                "send_generator",
                "accept_generated_lyric",
                "send_to_review",
                "request_local_repair",
                "request_structural_repair",
                "request_input_repair",
                "deliver",
                "ask_human",
            },
        )
        self.assertEqual(len(SupervisorAction), 8)


class AllowedActionsV2Tests(unittest.TestCase):
    def test_supervisor_phases_follow_spec_matrix(self):
        self.assertEqual(
            allowed_actions_v2("initial"),
            frozenset({"send_generator", "ask_human"}),
        )
        self.assertEqual(
            allowed_actions_v2("generator_candidate_ready"),
            frozenset({"accept_generated_lyric", "ask_human"}),
        )
        self.assertEqual(
            allowed_actions_v2("gates_passed"),
            frozenset(
                {
                    "send_to_review",
                    "request_local_repair",
                    "request_structural_repair",
                    "ask_human",
                }
            ),
        )
        self.assertEqual(
            allowed_actions_v2("gates_failed"),
            frozenset({"request_local_repair", "request_structural_repair", "ask_human"}),
        )
        self.assertEqual(
            allowed_actions_v2("review_completed"),
            frozenset(
                {
                    "deliver",
                    "request_local_repair",
                    "request_structural_repair",
                    "request_input_repair",
                    "ask_human",
                }
            ),
        )

    def test_pending_phases_allow_no_supervisor_actions(self):
        for phase in (
            "generator_dispatch_pending",
            "review_dispatch_pending",
            "gate_pending",
            "repair_dispatch_pending",
            "delivery_pending",
        ):
            with self.subTest(phase=phase):
                self.assertEqual(allowed_actions_v2(phase), frozenset())

    def test_unknown_phase_fails_closed_to_ask_human(self):
        self.assertEqual(allowed_actions_v2("some_unknown_phase"), frozenset({"ask_human"}))
        self.assertEqual(allowed_actions_v2(""), frozenset({"ask_human"}))
        self.assertEqual(allowed_actions_v2("delivered"), frozenset({"ask_human"}))

    def test_matrix_only_uses_known_actions(self):
        valid = {action.value for action in SupervisorAction}
        for phase in WorkflowPhase:
            with self.subTest(phase=phase.value):
                self.assertTrue(allowed_actions_v2(phase.value) <= valid)

    def test_returns_immutable_sets(self):
        self.assertIsInstance(allowed_actions_v2("initial"), frozenset)
        self.assertIsInstance(allowed_actions_v2("gate_pending"), frozenset)


class PhaseTransitionTests(unittest.TestCase):
    def test_pending_to_running_mappings(self):
        self.assertEqual(
            PHASE_TRANSITIONS,
            {
                "generator_dispatch_pending": "generator_running",
                "review_dispatch_pending": "review_running",
                "gate_pending": "gates_running",
                "repair_dispatch_pending": "generator_running",
                "delivery_pending": "delivered",
            },
        )

    def test_only_pending_phases_have_transitions(self):
        self.assertEqual(
            set(PHASE_TRANSITIONS),
            {
                WorkflowPhase.GENERATOR_DISPATCH_PENDING.value,
                WorkflowPhase.REVIEW_DISPATCH_PENDING.value,
                WorkflowPhase.GATE_PENDING.value,
                WorkflowPhase.REPAIR_DISPATCH_PENDING.value,
                WorkflowPhase.DELIVERY_PENDING.value,
            },
        )


class CanDeliverTests(unittest.TestCase):
    def test_all_conditions_met_allows_delivery(self):
        ok, failures = can_deliver(**ALL_CONDITIONS_MET)
        self.assertTrue(ok)
        self.assertEqual(failures, [])

    def test_each_failed_condition_produces_specific_reason(self):
        for parameter, (broken_value, reason) in CONDITION_FAILURES.items():
            with self.subTest(parameter=parameter):
                kwargs = dict(ALL_CONDITIONS_MET)
                kwargs[parameter] = broken_value
                ok, failures = can_deliver(**kwargs)
                self.assertFalse(ok)
                self.assertIn(reason, failures)
                self.assertEqual(len(failures), 1)

    def test_any_single_failed_condition_blocks_delivery(self):
        for parameter, (broken_value, _) in CONDITION_FAILURES.items():
            with self.subTest(parameter=parameter):
                kwargs = dict(ALL_CONDITIONS_MET)
                kwargs[parameter] = broken_value
                ok, _ = can_deliver(**kwargs)
                self.assertFalse(ok)

    def test_multiple_failures_are_all_reported_in_spec_order(self):
        kwargs = dict(ALL_CONDITIONS_MET)
        kwargs["template_gate_passed"] = False
        kwargs["review_session_is_cold"] = False
        kwargs["budget_ok"] = False
        ok, failures = can_deliver(**kwargs)
        self.assertFalse(ok)
        self.assertEqual(
            failures,
            ["template_gate_not_passed", "review_session_not_cold", "budget_exceeded"],
        )

    def test_only_review_completed_is_deliverable(self):
        for phase in WorkflowPhase:
            kwargs = dict(ALL_CONDITIONS_MET)
            kwargs["case_phase"] = phase.value
            ok, failures = can_deliver(**kwargs)
            if phase is WorkflowPhase.REVIEW_COMPLETED:
                self.assertTrue(ok)
                self.assertEqual(failures, [])
            else:
                with self.subTest(phase=phase.value):
                    self.assertFalse(ok)
                    self.assertIn("case_not_deliverable_phase", failures)

    def test_stale_content_version_is_rejected(self):
        kwargs = dict(ALL_CONDITIONS_MET)
        kwargs["content_version"] = "v2"
        kwargs["latest_version"] = "v3"
        ok, failures = can_deliver(**kwargs)
        self.assertFalse(ok)
        self.assertEqual(failures, ["content_version_not_latest"])


if __name__ == "__main__":
    unittest.main()
