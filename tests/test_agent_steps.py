"""Tests for app/agent_steps.py — Step tracking, BusinessTurn budget, terminal predicates.

Covers P0/P1 contracts from:
- progressive-skill-disclosure-design.md §4.3 (Step identification)
- progressive-skill-disclosure-design.md §4.4 (settled joint predicate & winning Attempt)
- progressive-skill-disclosure-design.md §10.1 (default hard limits & budget rules)
- supervisor-semantic-adjudication-design.md §6 (proposal terminal predicate)
"""

import asyncio
import time
import unittest
from dataclasses import dataclass
from unittest.mock import patch

from app.agent_steps import (
    StepTracker,
    StepEvent,
    StepType,
    BusinessTurnBudget,
    BudgetSnapshot,
    TerminalMode,
    TerminalPredicateResult,
    TerminalCheck,
    DEFAULT_BUDGETS,
    UsageReceipt,
)


class StepTrackerTests(unittest.TestCase):
    """§4.3: Each assistant message_start counts as one model Step.
    thinking_start/delta/end belong to current model Step, do not increase count."""

    def test_message_start_increments_model_step_count(self):
        tracker = StepTracker()
        tracker.record_message_start(provider="test", model="m1")
        self.assertEqual(tracker.model_step_count, 1)
        tracker.record_message_start(provider="test", model="m1")
        self.assertEqual(tracker.model_step_count, 2)

    def test_thinking_deltas_do_not_increment_model_step(self):
        tracker = StepTracker()
        tracker.record_message_start(provider="test", model="m1")
        for _ in range(50):
            tracker.record_thinking_delta(delta="thinking...")
        self.assertEqual(tracker.model_step_count, 1)

    def test_tool_call_and_result_recorded_as_tool_steps(self):
        tracker = StepTracker()
        tracker.record_message_start(provider="test", model="m1")
        tracker.record_tool_call(tool_name="read", tool_call_id="tc1")
        tracker.record_tool_result(tool_call_id="tc1", success=True)
        self.assertEqual(tracker.tool_call_count, 1)
        self.assertEqual(len(tracker.steps), 3)  # 1 model_step + 1 tool_call + 1 tool_result

    def test_step_index_monotonically_increasing(self):
        tracker = StepTracker()
        tracker.record_message_start(provider="test", model="m1")
        tracker.record_tool_call(tool_name="read", tool_call_id="tc1")
        tracker.record_tool_result(tool_call_id="tc1", success=True)
        tracker.record_message_start(provider="test", model="m1")
        indices = [s.step_index for s in tracker.steps]
        self.assertEqual(indices, sorted(indices))
        self.assertEqual(len(set(indices)), len(indices))

    def test_attempt_boundaries_preserve_previous_steps(self):
        """Provider retry creates new Attempt but preserves previous Attempt's steps."""
        tracker = StepTracker()
        tracker.record_message_start(provider="test", model="m1")
        tracker.record_tool_call(tool_name="read", tool_call_id="tc1")
        self.assertEqual(tracker.model_step_count, 1)
        # New attempt resets counters but keeps history
        tracker.start_new_attempt()
        self.assertEqual(tracker.model_step_count, 0)
        tracker.record_message_start(provider="test", model="m1")
        self.assertEqual(tracker.model_step_count, 1)

    def test_last_assistant_stop_reason_stop(self):
        tracker = StepTracker()
        tracker.record_message_start(provider="test", model="m1")
        tracker.record_message_end(stop_reason="stop", message_id="msg1")
        self.assertEqual(tracker.last_stop_reason, "stop")

    def test_last_assistant_stop_reason_tool_use(self):
        tracker = StepTracker()
        tracker.record_message_start(provider="test", model="m1")
        tracker.record_message_end(stop_reason="toolUse", message_id="msg1")
        self.assertEqual(tracker.last_stop_reason, "toolUse")


class BusinessTurnBudgetTests(unittest.TestCase):
    """§10.1: Budget unit is BusinessTurn, not Attempt.
    Provider retry, process recovery and manual retry all share original budget."""

    def test_default_budgets_per_role(self):
        self.assertEqual(DEFAULT_BUDGETS["supervisor"].max_model_steps, 6)
        self.assertEqual(DEFAULT_BUDGETS["supervisor"].max_tool_calls, 8)
        self.assertEqual(DEFAULT_BUDGETS["supervisor"].max_wall_seconds, 480)

        self.assertEqual(DEFAULT_BUDGETS["generator"].max_model_steps, 12)
        self.assertEqual(DEFAULT_BUDGETS["generator"].max_tool_calls, 16)
        self.assertEqual(DEFAULT_BUDGETS["generator"].max_wall_seconds, 480)

        self.assertEqual(DEFAULT_BUDGETS["reviewer"].max_model_steps, 8)
        self.assertEqual(DEFAULT_BUDGETS["reviewer"].max_tool_calls, 10)
        self.assertEqual(DEFAULT_BUDGETS["reviewer"].max_wall_seconds, 480)

    def test_budget_creation_persists_started_at_and_deadline(self):
        budget = BusinessTurnBudget.for_role("generator")
        self.assertIsNotNone(budget.started_at)
        self.assertIsNotNone(budget.absolute_deadline)
        self.assertGreater(budget.absolute_deadline, budget.started_at)
        self.assertEqual(budget.max_model_steps, 12)

    def test_budget_cumulative_across_attempts(self):
        """Provider retry shares the original budget."""
        budget = BusinessTurnBudget.for_role("generator")
        budget.consume_model_step()
        budget.consume_model_step()
        budget.consume_tool_call()
        self.assertEqual(budget.consumed_model_steps, 2)
        self.assertEqual(budget.consumed_tool_calls, 1)

        # New attempt should NOT reset consumed counters
        budget.start_new_attempt()
        self.assertEqual(budget.consumed_model_steps, 2)
        self.assertEqual(budget.consumed_tool_calls, 1)

        budget.consume_model_step()
        self.assertEqual(budget.consumed_model_steps, 3)

    def test_budget_model_step_exhaustion_marks_incomplete(self):
        budget = BusinessTurnBudget.for_role("supervisor")
        for _ in range(6):
            budget.consume_model_step()
        self.assertFalse(budget.has_model_step_budget())

    def test_budget_tool_call_exhaustion(self):
        budget = BusinessTurnBudget.for_role("supervisor")
        for _ in range(8):
            budget.consume_tool_call()
        self.assertFalse(budget.has_tool_call_budget())

    def test_token_accumulation_formula(self):
        """Token = input + output + cache_read + cache_write, counted once per response."""
        budget = BusinessTurnBudget.for_role("generator")
        receipt = UsageReceipt(
            input_tokens=100,
            output_tokens=50,
            cache_read_tokens=20,
            cache_write_tokens=10,
        )
        budget.consume_usage(receipt)
        self.assertEqual(budget.consumed_tokens, 180)

    def test_missing_usage_fails_closed(self):
        """Missing or invalid usage -> Attempt incomplete, not treated as 0."""
        budget = BusinessTurnBudget.for_role("generator")
        budget.consume_model_step()
        with self.assertRaises(ValueError):
            budget.consume_usage(None)
        self.assertTrue(budget.has_usage_violation)

    def test_no_progress_repeat_limit(self):
        """Same tool + same key params + no new artifact: max 2 consecutive."""
        budget = BusinessTurnBudget.for_role("generator")
        # First two are allowed
        budget.consume_tool_call_no_progress("read", "same_path")
        budget.consume_tool_call_no_progress("read", "same_path")
        # Third should be blocked
        self.assertFalse(budget.can_repeat_no_progress("read", "same_path"))

    def test_no_progress_reset_on_new_artifact(self):
        budget = BusinessTurnBudget.for_role("generator")
        budget.consume_tool_call_no_progress("read", "same_path")
        budget.consume_tool_call_no_progress("read", "same_path")
        budget.reset_no_progress()
        self.assertTrue(budget.can_repeat_no_progress("read", "same_path"))

    def test_budget_snapshot(self):
        budget = BusinessTurnBudget.for_role("generator")
        budget.consume_model_step()
        budget.consume_tool_call()
        budget.consume_usage(UsageReceipt(100, 50, 0, 0))
        snapshot = budget.snapshot()
        self.assertEqual(snapshot.consumed_model_steps, 1)
        self.assertEqual(snapshot.consumed_tool_calls, 1)
        self.assertEqual(snapshot.consumed_tokens, 150)
        self.assertIsNotNone(snapshot.started_at)
        self.assertIsNotNone(snapshot.absolute_deadline)

    def test_budget_snapshot_has_digest(self):
        """Budget snapshot must have a digest for AttemptEvidenceSealed."""
        budget = BusinessTurnBudget.for_role("generator")
        budget.consume_model_step()
        snapshot = budget.snapshot()
        self.assertIsNotNone(snapshot.digest)
        self.assertIsInstance(snapshot.digest, str)
        self.assertEqual(len(snapshot.digest), 64)  # SHA-256 hex

    def test_wall_clock_deadline_check(self):
        budget = BusinessTurnBudget.for_role("generator", max_wall_seconds=0.01)
        time.sleep(0.02)
        self.assertFalse(budget.has_wall_clock_budget())

    def test_preflight_check_before_provider_request(self):
        """Must check remaining budget before each provider request."""
        budget = BusinessTurnBudget.for_role("supervisor")
        for _ in range(6):
            budget.consume_model_step()
        # No more model step budget
        self.assertFalse(budget.preflight_provider_request())

    def test_preflight_check_before_tool_call(self):
        budget = BusinessTurnBudget.for_role("supervisor")
        for _ in range(8):
            budget.consume_tool_call()
        self.assertFalse(budget.preflight_tool_call())


class TerminalPredicateTests(unittest.TestCase):
    """§4.4: settled joint predicate & winning Attempt.
    §6: supervisor proposal terminal predicate."""

    def test_natural_output_turn_complete_with_all_conditions(self):
        """Generation/review: exit 0, agent_settled_observed, AttemptEvidenceSealed,
        stopReason=stop, no pending, budget OK."""
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertTrue(result.is_complete)
        self.assertEqual(result.mode, TerminalMode.NATURAL_OUTPUT)

    def test_natural_output_turn_fails_without_agent_settled(self):
        """agent_end alone does not complete Attempt."""
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=False,  # Only agent_end, no settled
            attempt_evidence_sealed=False,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("agent_settled_observed", result.failure_reasons)

    def test_natural_output_turn_fails_with_pending_retry(self):
        """agent_end followed by retry/compaction doesn't complete."""
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=True,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("pending_retry", result.failure_reasons)

    def test_natural_output_turn_fails_with_tool_use_stop_reason(self):
        """Natural output turn must have stopReason=stop, not toolUse."""
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)

    def test_natural_output_turn_fails_with_budget_exceeded(self):
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=False,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("budget_exceeded", result.failure_reasons)

    def test_natural_output_turn_fails_with_nonzero_exit(self):
        result = TerminalCheck.check_natural_output(
            exit_code=1,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("exit_code", result.failure_reasons)

    def test_natural_output_turn_fails_without_evidence_sealed(self):
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=False,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("attempt_evidence_sealed", result.failure_reasons)

    def test_natural_output_turn_fails_with_pending_tool(self):
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=True,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("pending_tool", result.failure_reasons)

    def test_natural_output_turn_fails_with_pending_compaction(self):
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=True,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("pending_compaction", result.failure_reasons)

    def test_natural_output_turn_fails_with_pending_continuation(self):
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=True,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("pending_continuation", result.failure_reasons)


class SupervisorProposalTerminalTests(unittest.TestCase):
    """§6: Supervisor proposal Turn terminal predicate.
    stopReason=toolUse, single propose_supervisor_action, one success+terminate result,
    no LLM follow-up."""

    def test_proposal_turn_complete_with_all_conditions(self):
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[{
                "name": "propose_supervisor_action",
                "tool_call_id": "tc1",
            }],
            tool_results=[{
                "tool_call_id": "tc1",
                "success": True,
                "terminate": True,
            }],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertTrue(result.is_complete)
        self.assertEqual(result.mode, TerminalMode.SUPERVISOR_PROPOSAL)

    def test_proposal_turn_fails_with_multiple_proposals(self):
        """Multiple propose_supervisor_action in one batch -> entire Attempt invalid."""
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[
                {"name": "propose_supervisor_action", "tool_call_id": "tc1"},
                {"name": "propose_supervisor_action", "tool_call_id": "tc2"},
            ],
            tool_results=[
                {"tool_call_id": "tc1", "success": True, "terminate": True},
                {"tool_call_id": "tc2", "success": True, "terminate": True},
            ],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("multiple_proposals", result.failure_reasons)

    def test_proposal_turn_fails_with_sibling_tool(self):
        """Proposal + sibling stateful tool in same batch -> all rejected."""
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[
                {"name": "propose_supervisor_action", "tool_call_id": "tc1"},
                {"name": "read", "tool_call_id": "tc2"},
            ],
            tool_results=[
                {"tool_call_id": "tc1", "success": True, "terminate": True},
                {"tool_call_id": "tc2", "success": True, "terminate": False},
            ],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("sibling_tool", result.failure_reasons)

    def test_proposal_turn_fails_with_llm_followup(self):
        """After proposal tool result, no LLM follow-up allowed."""
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[{"name": "propose_supervisor_action", "tool_call_id": "tc1"}],
            tool_results=[{"tool_call_id": "tc1", "success": True, "terminate": True}],
            has_llm_followup=True,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("llm_followup", result.failure_reasons)

    def test_proposal_turn_fails_without_terminate(self):
        """Tool result must have terminate=True."""
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[{"name": "propose_supervisor_action", "tool_call_id": "tc1"}],
            tool_results=[{"tool_call_id": "tc1", "success": True, "terminate": False}],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("terminate_not_true", result.failure_reasons)

    def test_proposal_turn_fails_with_failed_tool_result(self):
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[{"name": "propose_supervisor_action", "tool_call_id": "tc1"}],
            tool_results=[{"tool_call_id": "tc1", "success": False, "terminate": True}],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("tool_result_failed", result.failure_reasons)

    def test_proposal_turn_fails_with_wrong_tool_name(self):
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[{"name": "some_other_tool", "tool_call_id": "tc1"}],
            tool_results=[{"tool_call_id": "tc1", "success": True, "terminate": True}],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("not_proposal_tool", result.failure_reasons)

    def test_proposal_turn_fails_without_agent_settled(self):
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=False,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[{"name": "propose_supervisor_action", "tool_call_id": "tc1"}],
            tool_results=[{"tool_call_id": "tc1", "success": True, "terminate": True}],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("agent_settled_observed", result.failure_reasons)

    def test_proposal_turn_fails_with_stop_reason_stop(self):
        """Proposal turn must have stopReason=toolUse, not stop."""
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            tool_calls=[{"name": "propose_supervisor_action", "tool_call_id": "tc1"}],
            tool_results=[{"tool_call_id": "tc1", "success": True, "terminate": True}],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("stop_reason", result.failure_reasons)


class TerminalPredicateDigestTests(unittest.TestCase):
    """AttemptEvidenceSealed canonical payload must include terminal_predicate_digest."""

    def test_natural_output_terminal_has_digest(self):
        result = TerminalCheck.check_natural_output(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertIsNotNone(result.predicate_digest)
        self.assertEqual(len(result.predicate_digest), 64)

    def test_same_conditions_produce_same_digest(self):
        kwargs = dict(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="stop",
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        r1 = TerminalCheck.check_natural_output(**kwargs)
        r2 = TerminalCheck.check_natural_output(**kwargs)
        self.assertEqual(r1.predicate_digest, r2.predicate_digest)

    def test_different_conditions_produce_different_digest(self):
        r1 = TerminalCheck.check_natural_output(
            exit_code=0, agent_settled_observed=True, attempt_evidence_sealed=True,
            last_stop_reason="stop", has_pending_tool=False, has_pending_retry=False,
            has_pending_compaction=False, has_pending_continuation=False, budget_ok=True,
        )
        r2 = TerminalCheck.check_natural_output(
            exit_code=0, agent_settled_observed=True, attempt_evidence_sealed=True,
            last_stop_reason="stop", has_pending_tool=True, has_pending_retry=False,
            has_pending_compaction=False, has_pending_continuation=False, budget_ok=True,
        )
        self.assertNotEqual(r1.predicate_digest, r2.predicate_digest)


if __name__ == "__main__":
    unittest.main()
