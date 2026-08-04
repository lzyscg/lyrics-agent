"""Cross-module mechanism tests for Pi Agent Loop v2 P0/P1 contracts.

Verifies the frozen mechanism contracts from:
- docs/superpowers/specs/2026-07-30-supervisor-semantic-adjudication-design.md §11.1
- docs/superpowers/specs/2026-07-30-progressive-skill-disclosure-design.md §14.1

These are integration-level mechanism tests: each test exercises one numbered
P0/P1 contract across the already-implemented modules (agent_steps,
capability_broker, skill_catalog, stage_artifacts, dispatch_outbox, state,
canonical, pi_stream). All storage is tempfile-backed; no app/ module is
modified.

Run:
    python3 -m unittest tests.test_v2_mechanism -v
"""

from __future__ import annotations

import hashlib
import inspect
import json
import shutil
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

import app.stage_artifacts as stage_artifacts_module
from app.agent_steps import (
    BusinessTurnBudget,
    StepTracker,
    StepType,
    TerminalCheck,
    TerminalMode,
    UsageReceipt,
)
from app.canonical import canonicalize_lyric, changed_line_numbers, locked_lines_unchanged
from app.capability_broker import (
    AttemptCapability,
    AttemptTerminalStatus,
    CapabilityBroker,
    CapabilityMismatch,
    IdempotencyConflict,
)
from app.dispatch_outbox import (
    CommandStatus,
    DispatchOutbox,
    DispatchOutboxError,
    SupervisorDecision,
)
from app.pi_stream import PiEventParser
from app.skill_catalog import (
    LeaseStatus,
    RestrictedReadValidator,
    SkillUseLease,
)
from app.stage_artifacts import (
    ArtifactNotFromWinningAttempt,
    LyricCandidateArtifact,
    LyricDigestMismatch,
    ReviewArtifact,
    StageArtifact,
    StageArtifactStore,
)
from app.state import (
    DELIVERABLE_PHASES,
    PHASE_TRANSITIONS,
    CaseStatus,
    SupervisorAction,
    TURN_TRANSITIONS,
    TurnState,
    TurnStatus,
    WorkflowPhase,
    allowed_actions_v2,
    can_deliver,
)


# ---------------------------------------------------------------------------
# Shared fixtures / builders
# ---------------------------------------------------------------------------

#: Canonical 4x4 mountain-song lyrics (16 lines).
LINES_16 = (
    "山风吹过老屋檐",
    "溪声一路到村前",
    "阿婆摇着旧蒲扇",
    "讲那过去的年月",
    "火把照亮青石阶",
    "歌声飞过万重山",
    "少年心里有一团火",
    "誓要把那天唱圆",
    "雨水打湿旧衣裳",
    "泥路弯弯向远方",
    "一声号子冲天起",
    "满山回声久久响",
    "如今又是三月三",
    "锣鼓敲得人心欢",
    "山歌代代传下去",
    "唱得日子比蜜甜",
)


def canonical_text_of(lines: tuple[str, ...]) -> str:
    return "\n\n".join("\n".join(lines[i : i + 4]) for i in range(0, 16, 4))


CANONICAL_TEXT = canonical_text_of(LINES_16)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


CANONICAL_DIGEST = sha256_text(CANONICAL_TEXT)


def make_stage_artifact(**overrides) -> StageArtifact:
    defaults = dict(
        artifact_id="art-stage-0001",
        case_id="case1",
        role="generator",
        session_id="sess-gen-1",
        turn_id="turn1",
        attempt_id="att1",
        model_step_index=1,
        content_version=0,
        template_id="mountain-song",
        template_version="v2",
        template_digest=sha256_text("mountain-song-v2"),
        platform_runtime_contract_version="prc-v1",
        platform_runtime_contract_digest=sha256_text("prc-v1"),
        source_skill_use_lease_ids=("sul-lease-1",),
        source_skill_load_receipt_ids=("slr-receipt-1",),
        source_skill_names=("shan-song-compose",),
        source_skill_digests=(sha256_text("shan-song-compose"),),
        compaction_generation=0,
        source_attempt_state_at_write="attempt_state_snapshot_1",
        kind="lyric_draft",
        content=CANONICAL_TEXT,
        content_digest=CANONICAL_DIGEST,
        created_at="2026-07-30T10:00:00+00:00",
        supersedes_artifact_id=None,
    )
    defaults.update(overrides)
    return StageArtifact(**defaults)


def make_candidate(**overrides) -> LyricCandidateArtifact:
    defaults = dict(
        artifact_id="cand-0001",
        case_id="case1",
        source_role="generator",
        source_generator_turn_id="turn1",
        source_generator_session_id="sess-gen-1",
        source_attempt_id="att1",
        content_version_base=0,
        lines=LINES_16,
        canonical_text=CANONICAL_TEXT,
        content_digest=CANONICAL_DIGEST,
        template_id="mountain-song",
        template_version="v2",
        template_digest=sha256_text("mountain-song-v2"),
        platform_runtime_contract_version="prc-v1",
        platform_runtime_contract_digest=sha256_text("prc-v1"),
        source_skill_use_lease_ids=("sul-lease-1",),
        source_attempt_state_at_write="attempt_state_snapshot_1",
        durable_receipt_id="rct-cand-0001",
    )
    defaults.update(overrides)
    return LyricCandidateArtifact(**defaults)


def make_capability(
    *,
    case_id="case1",
    turn_id="turn1",
    attempt_id="att1",
    role="generator",
    allowed_tools=("read", "save_stage_artifact", "submit_lyric_candidate"),
) -> AttemptCapability:
    return AttemptCapability(
        capability_id=f"cap-{attempt_id}",
        case_id=case_id,
        turn_id=turn_id,
        attempt_id=attempt_id,
        role=role,
        pid=12345,
        allowed_tools=tuple(allowed_tools),
        deadline=time.time() + 3600,
        template_digest=sha256_text("mountain-song-v2"),
    )


def make_proposal(
    *,
    proposal_id="prop-1",
    case_id="case1",
    action_name="generate",
    action_arguments=None,
    payload_digest="pd-1",
):
    return SimpleNamespace(
        proposal_id=proposal_id,
        case_id=case_id,
        action_name=action_name,
        action_arguments={} if action_arguments is None else action_arguments,
        payload_digest=payload_digest,
    )


def make_decision(
    *,
    decision_id="dec-1",
    supervisor_turn_id="turn-sup-1",
    phase="review_completed",
    action_name="generate",
    action_arguments=None,
    referenced_artifact_ids=(),
    source_proposal_id="prop-1",
):
    return SupervisorDecision(
        decision_id=decision_id,
        supervisor_turn_id=supervisor_turn_id,
        phase=phase,
        public_rationale="机制测试裁决",
        action_name=action_name,
        action_arguments={} if action_arguments is None else action_arguments,
        referenced_artifact_ids=tuple(referenced_artifact_ids),
        validation_result={"ok": True},
        source_proposal_id=source_proposal_id,
    )


def all_true_deliver_kwargs(**overrides) -> dict:
    kwargs = dict(
        case_phase=WorkflowPhase.REVIEW_COMPLETED.value,
        content_version="v2",
        latest_version="v2",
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
    kwargs.update(overrides)
    return kwargs


#: Baseline kwargs for a fully-settled natural-output terminal check.
NATURAL_OK = dict(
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


class TempDirTestCase(unittest.TestCase):
    """Base: a per-test temp directory, removed on teardown."""

    def setUp(self) -> None:
        self.tmpdir = Path(tempfile.mkdtemp(prefix="v2mech-"))
        self.uid = uuid.uuid4().hex[:12]

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def case_dir(self, name: str = "case") -> Path:
        path = self.tmpdir / f"{name}-{self.uid}"
        path.mkdir(parents=True, exist_ok=True)
        return path


# ===========================================================================
# Contract 1 (P0): review text is stored verbatim, never parsed for routing
# ===========================================================================


class ReviewTextNotParsedTests(TempDirTestCase):
    """§11.1-1/2: review prose containing '**通过**' is raw evidence only.

    The ReviewArtifact stores raw_text verbatim, exposes no decision/scope
    fields, and forming it cannot produce semantic_output_invalid.
    """

    def test_pass_keyword_text_stored_verbatim_without_decision_fields(self):
        store = StageArtifactStore(self.case_dir())
        raw_text = "**通过**。整首歌词结构完整，意象清晰，可以交付。"
        review = store.create_review_artifact(
            case_id="case1",
            content_version=1,
            reviewer_turn_id="rev-turn-1",
            reviewer_session_id="sess-rev-1",
            source_reviewer_attempt_id="att-rev-1",
            agent_raw_output_id="raw-0001",
            raw_text=raw_text,
            template_digest=sha256_text("mountain-song-v2"),
            platform_runtime_contract_digest=sha256_text("prc-v1"),
            attempt_transcript_checkpoint_id="ckpt-1",
            deterministic_commit_receipt_id="rct-1",
            winning_attempt_ids=("att-rev-1",),
        )
        # Verbatim storage: not truncated, rewritten, or normalized away.
        self.assertEqual(review.raw_text, raw_text)
        self.assertIn("通过", review.raw_text)
        self.assertEqual(review.content_digest, sha256_text(raw_text))
        # No parsed routing fields exist on the artifact at all.
        self.assertFalse(hasattr(review, "decision"))
        self.assertFalse(hasattr(review, "scope"))
        self.assertFalse(hasattr(review, "affected_lines"))
        # Forming the artifact completed normally; nothing was rejected as
        # semantic_output_invalid.
        self.assertEqual(review.status, "completed")

    def test_store_exposes_no_review_text_parser(self):
        """There is no code path that parses review prose into a decision."""
        store = StageArtifactStore(self.case_dir())
        parse_apis = [
            name
            for name in dir(store)
            if "parse" in name.lower() or "extract_decision" in name.lower()
        ]
        self.assertEqual(parse_apis, [])
        module_parse_apis = [
            name
            for name in dir(stage_artifacts_module)
            if "parse_review" in name.lower()
        ]
        self.assertEqual(module_parse_apis, [])


# ===========================================================================
# Contract 2 (P0): mixed pass/repair keywords do not affect routing
# ===========================================================================


class ReviewMixedKeywordsTests(TempDirTestCase):
    """§11.1-2: prose discussing both 通过 and 返修 is never parsed; the
    supervisor can still submit a proposal afterwards."""

    def test_mixed_keywords_not_parsed_and_supervisor_can_propose(self):
        store = StageArtifactStore(self.case_dir())
        raw_text = (
            "## 审核意见\n\n前两段基本通过，意象清晰；"
            "但第三段节奏松散，建议返修第三段后再交付。"
        )
        review = store.create_review_artifact(
            case_id="case1",
            content_version=1,
            reviewer_turn_id="rev-turn-1",
            reviewer_session_id="sess-rev-1",
            source_reviewer_attempt_id="att-rev-1",
            agent_raw_output_id="raw-0001",
            raw_text=raw_text,
            template_digest=sha256_text("mountain-song-v2"),
            platform_runtime_contract_digest=sha256_text("prc-v1"),
            attempt_transcript_checkpoint_id="ckpt-1",
            deterministic_commit_receipt_id="rct-1",
            winning_attempt_ids=("att-rev-1",),
        )
        self.assertEqual(review.raw_text, raw_text)
        self.assertIn("通过", review.raw_text)
        self.assertIn("返修", review.raw_text)
        self.assertFalse(hasattr(review, "decision"))
        self.assertFalse(hasattr(review, "scope"))

        # Routing is driven by phase, not by review prose: at
        # review_completed the supervisor may still propose every
        # adjudication action.
        allowed = allowed_actions_v2(WorkflowPhase.REVIEW_COMPLETED.value)
        self.assertIn(SupervisorAction.DELIVER.value, allowed)
        self.assertIn(SupervisorAction.REQUEST_LOCAL_REPAIR.value, allowed)
        self.assertIn(SupervisorAction.REQUEST_STRUCTURAL_REPAIR.value, allowed)
        self.assertIn(SupervisorAction.REQUEST_INPUT_REPAIR.value, allowed)
        self.assertIn(SupervisorAction.ASK_HUMAN.value, allowed)

        # And the supervisor's proposal is persistable through the Broker
        # right after the mixed-keyword review was stored.
        broker = CapabilityBroker(self.case_dir("broker"))
        attempt_id = f"att-sup-{self.uid}"
        cap = make_capability(
            attempt_id=attempt_id,
            role="supervisor",
            allowed_tools=("read", "propose_supervisor_action"),
        )
        receipt = broker.durable_write(
            cap,
            tool_call_id="tc-prop-1",
            artifact_type="supervisor_action_proposal",
            payload={
                "action_name": SupervisorAction.REQUEST_LOCAL_REPAIR.value,
                "rationale": "第三段返修",
                "review_artifact_id": review.artifact_id,
            },
        )
        self.assertEqual(receipt.artifact_type, "supervisor_action_proposal")


# ===========================================================================
# Contract 3 (P0): partial / incomplete / timeout never form completion
# ===========================================================================


class TerminalPartialCompletionTests(unittest.TestCase):
    """§11.1-3: exit_code!=0, missing agent_settled, or missing
    evidence_sealed each independently veto terminal completion."""

    def test_fully_settled_natural_output_completes(self):
        result = TerminalCheck.check_natural_output(**NATURAL_OK)
        self.assertTrue(result.is_complete)
        self.assertEqual(result.failure_reasons, [])
        self.assertEqual(result.mode, TerminalMode.NATURAL_OUTPUT)
        self.assertEqual(len(result.predicate_digest), 64)

    def test_nonzero_exit_code_prevents_completion(self):
        result = TerminalCheck.check_natural_output(**{**NATURAL_OK, "exit_code": 137})
        self.assertFalse(result.is_complete)
        self.assertIn("exit_code", result.failure_reasons)

    def test_missing_agent_settled_prevents_completion(self):
        result = TerminalCheck.check_natural_output(
            **{**NATURAL_OK, "agent_settled_observed": False}
        )
        self.assertFalse(result.is_complete)
        self.assertIn("agent_settled_observed", result.failure_reasons)

    def test_missing_evidence_sealed_prevents_completion(self):
        result = TerminalCheck.check_natural_output(
            **{**NATURAL_OK, "attempt_evidence_sealed": False}
        )
        self.assertFalse(result.is_complete)
        self.assertIn("attempt_evidence_sealed", result.failure_reasons)

    def test_partial_state_settled_but_not_sealed_never_completes(self):
        result = TerminalCheck.check_natural_output(
            **{**NATURAL_OK, "attempt_evidence_sealed": False, "exit_code": 1}
        )
        self.assertFalse(result.is_complete)
        self.assertIn("exit_code", result.failure_reasons)
        self.assertIn("attempt_evidence_sealed", result.failure_reasons)

    def test_timeout_style_budget_exhaustion_prevents_completion(self):
        result = TerminalCheck.check_natural_output(
            **{**NATURAL_OK, "budget_ok": False, "last_stop_reason": "max_tokens"}
        )
        self.assertFalse(result.is_complete)
        self.assertIn("budget_exceeded", result.failure_reasons)
        self.assertIn("stop_reason", result.failure_reasons)

    def test_predicate_digest_is_deterministic_and_sensitive(self):
        r1 = TerminalCheck.check_natural_output(**NATURAL_OK)
        r2 = TerminalCheck.check_natural_output(**NATURAL_OK)
        r3 = TerminalCheck.check_natural_output(**{**NATURAL_OK, "exit_code": 1})
        self.assertEqual(r1.predicate_digest, r2.predicate_digest)
        self.assertNotEqual(r1.predicate_digest, r3.predicate_digest)


# ===========================================================================
# Contract 4 (P0): supervisor illegal actions fail closed
# ===========================================================================


class SupervisorIllegalActionTests(unittest.TestCase):
    """§11.1-4: the phase→action matrix rejects illegal supervisor actions
    and fails closed for pending/unknown phases."""

    def test_initial_phase_rejects_adjudication_actions(self):
        allowed = allowed_actions_v2(WorkflowPhase.INITIAL.value)
        self.assertEqual(
            allowed,
            frozenset(
                {
                    SupervisorAction.SEND_GENERATOR.value,
                    SupervisorAction.ASK_HUMAN.value,
                }
            ),
        )
        self.assertNotIn(SupervisorAction.DELIVER.value, allowed)
        self.assertNotIn(SupervisorAction.ACCEPT_GENERATED_LYRIC.value, allowed)
        self.assertNotIn(SupervisorAction.REQUEST_LOCAL_REPAIR.value, allowed)

    def test_candidate_ready_phase_only_accepts_or_asks(self):
        allowed = allowed_actions_v2(
            WorkflowPhase.GENERATOR_CANDIDATE_READY.value
        )
        self.assertIn(SupervisorAction.ACCEPT_GENERATED_LYRIC.value, allowed)
        # Delivering straight from candidate-ready (skipping gates + review)
        # is illegal.
        self.assertNotIn(SupervisorAction.DELIVER.value, allowed)
        self.assertNotIn(SupervisorAction.SEND_TO_REVIEW.value, allowed)

    def test_pending_phases_allow_no_supervisor_action(self):
        for phase in (
            WorkflowPhase.GENERATOR_DISPATCH_PENDING.value,
            WorkflowPhase.REVIEW_DISPATCH_PENDING.value,
            WorkflowPhase.GATE_PENDING.value,
            WorkflowPhase.REPAIR_DISPATCH_PENDING.value,
            WorkflowPhase.DELIVERY_PENDING.value,
        ):
            self.assertEqual(
                allowed_actions_v2(phase),
                frozenset(),
                f"pending phase {phase} must allow no supervisor action",
            )

    def test_unknown_phase_fails_closed_to_ask_human_only(self):
        self.assertEqual(
            allowed_actions_v2("no_such_phase"),
            frozenset({SupervisorAction.ASK_HUMAN.value}),
        )

    def test_illegal_action_is_not_in_any_reachable_set(self):
        """deliver is legal only at review_completed across the whole matrix."""
        for phase in WorkflowPhase:
            allowed = allowed_actions_v2(phase.value)
            if phase is WorkflowPhase.REVIEW_COMPLETED:
                self.assertIn(SupervisorAction.DELIVER.value, allowed)
            else:
                self.assertNotIn(SupervisorAction.DELIVER.value, allowed)


# ===========================================================================
# Contract 5 (P0): delivery passes only with every predicate true
# ===========================================================================


class DeliverAllPredicatesTests(unittest.TestCase):
    """§11.1-5: can_deliver with all predicates True -> (True, [])."""

    def test_all_predicates_true_allows_delivery(self):
        ok, failures = can_deliver(**all_true_deliver_kwargs())
        self.assertTrue(ok)
        self.assertEqual(failures, [])


# ===========================================================================
# Contract 6 (P0): any hard-gate failure vetoes delivery
# ===========================================================================


class DeliverHardGateVetoTests(unittest.TestCase):
    """§11.1-6: each failing predicate vetoes delivery with a stable code;
    failures accumulate; no 'best-effort' downgrade exists."""

    def test_hard_gate_failure_vetoes(self):
        ok, failures = can_deliver(**all_true_deliver_kwargs(hard_gate_passed=False))
        self.assertFalse(ok)
        self.assertIn("hard_gate_not_passed", failures)

    def test_template_gate_failure_vetoes(self):
        ok, failures = can_deliver(
            **all_true_deliver_kwargs(template_gate_passed=False)
        )
        self.assertFalse(ok)
        self.assertIn("template_gate_not_passed", failures)

    def test_every_single_predicate_failure_vetoes_with_its_own_code(self):
        expected_codes = {
            "case_phase": "case_not_deliverable_phase",
            "latest_version": "content_version_not_latest",
            "hard_gate_passed": "hard_gate_not_passed",
            "template_gate_passed": "template_gate_not_passed",
            "review_artifact_exists": "review_artifact_missing",
            "review_turn_completed": "review_turn_not_completed",
            "review_session_is_cold": "review_session_not_cold",
            "supervisor_refs_match": "supervisor_refs_mismatch",
            "no_open_tickets": "open_tickets_or_turns",
            "no_runtime_drift": "runtime_contract_drift",
            "attempt_is_winning": "attempt_not_winning",
            "budget_ok": "budget_exceeded",
        }
        for field_name, code in expected_codes.items():
            bad_value = (
                "initial" if field_name == "case_phase" else
                "v1" if field_name == "latest_version" else
                False
            )
            ok, failures = can_deliver(
                **all_true_deliver_kwargs(**{field_name: bad_value})
            )
            self.assertFalse(ok, f"{field_name}=falsy must veto delivery")
            self.assertIn(code, failures, f"{field_name} failure must map to {code}")

    def test_multiple_failures_all_reported(self):
        ok, failures = can_deliver(
            **all_true_deliver_kwargs(
                hard_gate_passed=False,
                attempt_is_winning=False,
                budget_ok=False,
            )
        )
        self.assertFalse(ok)
        self.assertIn("hard_gate_not_passed", failures)
        self.assertIn("attempt_not_winning", failures)
        self.assertIn("budget_exceeded", failures)
        self.assertEqual(len(failures), 3)


# ===========================================================================
# Contracts 7 & 27 (P0): local/partial repair freezes non-problem lines
# ===========================================================================


class LockedLinesUnchangedTests(unittest.TestCase):
    """§11.1-7/27: locked_lines_unchanged only permits changes on allowed
    lines; the other 15 lines must match byte-for-byte."""

    def setUp(self) -> None:
        self.before = canonicalize_lyric(CANONICAL_TEXT)
        changed = list(LINES_16)
        changed[3] = "讲那从前的岁月"  # line 4 only
        self.after_line4 = canonicalize_lyric(canonical_text_of(tuple(changed)))

    def test_single_allowed_line_change_passes(self):
        self.assertTrue(
            locked_lines_unchanged(self.before, self.after_line4, allowed_lines=[4])
        )

    def test_change_outside_allowed_line_fails(self):
        changed = list(LINES_16)
        changed[3] = "讲那从前的岁月"  # line 4 (allowed)
        changed[11] = "满山回声久久长"  # line 12 (NOT allowed)
        after = canonicalize_lyric(canonical_text_of(tuple(changed)))
        self.assertFalse(
            locked_lines_unchanged(self.before, after, allowed_lines=[4])
        )

    def test_exactly_fifteen_other_lines_match(self):
        """With allowed_lines=[4], the other 15 lines must all match."""
        changed_positions = changed_line_numbers(self.before, self.after_line4)
        self.assertEqual(changed_positions, [4])
        matching = sum(
            1
            for old, new in zip(self.before.lines, self.after_line4.lines)
            if old == new
        )
        self.assertEqual(matching, 15)
        self.assertTrue(
            locked_lines_unchanged(self.before, self.after_line4, allowed_lines=[4])
        )

    def test_empty_allowed_lines_freezes_everything(self):
        self.assertFalse(
            locked_lines_unchanged(self.before, self.after_line4, allowed_lines=[])
        )

    def test_tuple_allowed_lines_equivalent_to_list(self):
        self.assertTrue(
            locked_lines_unchanged(self.before, self.after_line4, allowed_lines=(4,))
        )


# ===========================================================================
# Contract 8 (P0): repair routing only from legal phases; new version needs
# a cold review again
# ===========================================================================


class RepairWorkflowPhaseTests(unittest.TestCase):
    """§11.1-8: request_local_repair is only allowed in gates_passed,
    gates_failed and review_completed; after repair the new version must be
    re-reviewed in a cold session before delivery."""

    def test_local_repair_allowed_only_in_post_generation_phases(self):
        for phase in (
            WorkflowPhase.GATES_PASSED.value,
            WorkflowPhase.GATES_FAILED.value,
            WorkflowPhase.REVIEW_COMPLETED.value,
        ):
            self.assertIn(
                SupervisorAction.REQUEST_LOCAL_REPAIR.value,
                allowed_actions_v2(phase),
                f"request_local_repair must be allowed in {phase}",
            )
        for phase in (
            WorkflowPhase.INITIAL.value,
            WorkflowPhase.GENERATOR_CANDIDATE_READY.value,
        ):
            self.assertNotIn(
                SupervisorAction.REQUEST_LOCAL_REPAIR.value,
                allowed_actions_v2(phase),
                f"request_local_repair must be illegal in {phase}",
            )

    def test_input_repair_only_after_review(self):
        self.assertIn(
            SupervisorAction.REQUEST_INPUT_REPAIR.value,
            allowed_actions_v2(WorkflowPhase.REVIEW_COMPLETED.value),
        )
        self.assertNotIn(
            SupervisorAction.REQUEST_INPUT_REPAIR.value,
            allowed_actions_v2(WorkflowPhase.GATES_FAILED.value),
        )

    def test_repaired_version_cannot_deliver_without_cold_review(self):
        """A new version after repair has no cold review yet -> vetoed."""
        ok, failures = can_deliver(
            **all_true_deliver_kwargs(
                content_version="v2",
                latest_version="v2",
                review_artifact_exists=False,
                review_turn_completed=False,
                review_session_is_cold=False,
            )
        )
        self.assertFalse(ok)
        self.assertIn("review_artifact_missing", failures)
        self.assertIn("review_turn_not_completed", failures)
        self.assertIn("review_session_not_cold", failures)

    def test_repair_dispatch_is_a_pending_phase_with_no_delivery(self):
        self.assertEqual(
            PHASE_TRANSITIONS[WorkflowPhase.REPAIR_DISPATCH_PENDING.value],
            "generator_running",
        )
        self.assertNotIn(
            WorkflowPhase.REPAIR_DISPATCH_PENDING.value, DELIVERABLE_PHASES
        )
        self.assertEqual(DELIVERABLE_PHASES, frozenset({"review_completed"}))


# ===========================================================================
# Contract 9 (P1): multiple model Steps produce no routing side effects
# ===========================================================================


class StepTrackerNoRoutingTests(unittest.TestCase):
    """§11.1-9: 3 model steps + 2 tool calls count correctly and produce no
    routing/dispatch/delivery side effects."""

    def test_three_model_steps_two_tool_calls_counted(self):
        tracker = StepTracker()
        parser = PiEventParser(step_tracker=tracker)
        for i in range(3):
            parser.feed_line(
                json.dumps(
                    {
                        "type": "message_start",
                        "message": {
                            "role": "assistant",
                            "provider": "anthropic",
                            "model": "claude-sonnet",
                        },
                    }
                )
            )
            if i < 2:
                tool_call_id = f"tc-{i}"
                parser.feed_line(
                    json.dumps(
                        {
                            "type": "tool_execution_start",
                            "toolName": "save_stage_artifact",
                            "toolCallId": tool_call_id,
                        }
                    )
                )
                parser.feed_line(
                    json.dumps(
                        {
                            "type": "tool_execution_end",
                            "toolCallId": tool_call_id,
                            "status": "success",
                        }
                    )
                )
                stop_reason = "toolUse"
            else:
                stop_reason = "stop"
            parser.feed_line(
                json.dumps(
                    {
                        "type": "message_end",
                        "message": {
                            "role": "assistant",
                            "stopReason": stop_reason,
                            "id": f"msg-{i}",
                            "content": [{"type": "text", "text": f"step {i}"}],
                        },
                    }
                )
            )

        self.assertEqual(tracker.model_step_count, 3)
        self.assertEqual(tracker.tool_call_count, 2)
        self.assertEqual(tracker.attempt_number, 1)
        # Only step events were recorded — every event is a model step,
        # tool call, or tool result; nothing else.
        for step in tracker.steps:
            self.assertIn(
                step.step_type,
                {StepType.MODEL_STEP, StepType.TOOL_CALL, StepType.TOOL_RESULT},
            )

    def test_step_tracker_has_no_routing_dispatch_or_delivery_api(self):
        tracker = StepTracker()
        routing_attrs = [
            name
            for name in dir(tracker)
            if any(
                keyword in name.lower()
                for keyword in ("route", "dispatch", "deliver", "decision", "gate")
            )
        ]
        self.assertEqual(routing_attrs, [])

    def test_new_attempt_resets_step_counters_but_shares_budget(self):
        tracker = StepTracker()
        for i in range(2):
            tracker.record_message_start(provider="anthropic", model="claude")
        tracker.start_new_attempt()
        self.assertEqual(tracker.attempt_number, 2)
        self.assertEqual(tracker.model_step_count, 0)
        tracker.record_message_start(provider="anthropic", model="claude")
        self.assertEqual(tracker.model_step_count, 1)


# ===========================================================================
# Contract 10 (P0): StageArtifact cannot create LyricArtifact directly
# ===========================================================================


class StageArtifactNoLyricCreationTests(TempDirTestCase):
    """§11.1-10: save_stage_artifact never creates a lyric artifact, even
    when the content is a full 16-line lyric."""

    def test_lyric_draft_stage_artifact_creates_no_lyric(self):
        store = StageArtifactStore(self.case_dir())
        store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            baseline_artifact_id="draft-base-0",
            activation_state_version="sv-1",
        )
        saved = store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="draft-1",
                kind="lyric_draft",
                content=CANONICAL_TEXT,
                content_digest=CANONICAL_DIGEST,
                supersedes_artifact_id="draft-base-0",
            )
        )
        self.assertEqual(saved.artifact_id, "draft-1")
        # No LyricArtifact exists for this id or any other id.
        self.assertIsNone(store.get_lyric_artifact("draft-1"))
        self.assertEqual(store._lyrics_by_id, {})

    def test_store_has_no_direct_stage_to_lyric_path(self):
        store = StageArtifactStore(self.case_dir())
        for forbidden in (
            "create_lyric_from_stage_artifact",
            "create_lyric_from_stage",
            "promote_stage_to_lyric",
            "upgrade_stage_to_lyric",
            "deliver",
        ):
            self.assertFalse(
                hasattr(store, forbidden),
                f"StageArtifactStore must not expose {forbidden}",
            )

    def test_lyric_creation_requires_candidate_promotion(self):
        """The only lyric-creation path is promote_candidate_to_lyric."""
        store = StageArtifactStore(self.case_dir())
        signature = inspect.signature(store.promote_candidate_to_lyric)
        self.assertIn("candidate_artifact_id", signature.parameters)
        self.assertIn("content_digest", signature.parameters)
        self.assertNotIn("lines", signature.parameters)
        self.assertNotIn("content", signature.parameters)


# ===========================================================================
# Contract 11 (P0): budget exhaustion -> preflight fails, Turn incomplete
# ===========================================================================


class BudgetExhaustionTests(unittest.TestCase):
    """§11.1-11: an exhausted BusinessTurn budget fails preflight checks and
    corresponds to an incomplete (never completed) Turn."""

    def test_model_step_exhaustion_fails_preflight(self):
        budget = BusinessTurnBudget(
            role="generator",
            max_model_steps=3,
            max_tool_calls=8,
            max_wall_seconds=120,
        )
        self.assertTrue(budget.preflight_provider_request())
        for _ in range(3):
            budget.consume_model_step()
        self.assertFalse(budget.has_model_step_budget())
        self.assertFalse(budget.preflight_provider_request())

    def test_tool_call_exhaustion_fails_tool_preflight(self):
        budget = BusinessTurnBudget(
            role="reviewer",
            max_model_steps=8,
            max_tool_calls=2,
            max_wall_seconds=120,
        )
        self.assertTrue(budget.preflight_tool_call())
        budget.consume_tool_call()
        budget.consume_tool_call()
        self.assertFalse(budget.has_tool_call_budget())
        self.assertFalse(budget.preflight_tool_call())

    def test_budget_is_cumulative_across_attempts(self):
        budget = BusinessTurnBudget(
            role="generator",
            max_model_steps=3,
            max_tool_calls=8,
            max_wall_seconds=120,
        )
        budget.consume_model_step()
        budget.consume_model_step()
        budget.start_new_attempt()  # retry shares the same budget
        self.assertEqual(budget.consumed_model_steps, 2)
        budget.consume_model_step()
        self.assertFalse(budget.preflight_provider_request())

    def test_exhausted_turn_is_incomplete_and_cannot_resume(self):
        turn = TurnState(
            turn_id="turn1",
            role="generator",
            token="tok-1",
            status=TurnStatus.RUNNING,
        )
        # INCOMPLETE is a legal terminal transition from RUNNING...
        self.assertIn(TurnStatus.INCOMPLETE, TURN_TRANSITIONS[TurnStatus.RUNNING])
        turn.transition(TurnStatus.INCOMPLETE, token="tok-1")
        self.assertEqual(turn.status, TurnStatus.INCOMPLETE)
        # ...and a terminal state: it can never resume or complete.
        self.assertEqual(TURN_TRANSITIONS[TurnStatus.INCOMPLETE], set())
        with self.assertRaises(ValueError):
            turn.transition(TurnStatus.RUNNING, token="tok-1")
        with self.assertRaises(ValueError):
            turn.transition(TurnStatus.COMPLETED, token="tok-1")


# ===========================================================================
# Contract 12 (P0): multiple proposals in one batch -> Attempt invalid
# ===========================================================================


class MultipleProposalBatchTests(unittest.TestCase):
    """§11.1-12: the supervisor terminal predicate requires exactly one
    propose_supervisor_action; a batch of two invalidates the Attempt."""

    def test_single_valid_proposal_completes(self):
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[
                {"name": "propose_supervisor_action", "tool_call_id": "tc1"}
            ],
            tool_results=[
                {"tool_call_id": "tc1", "success": True, "terminate": True}
            ],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertTrue(result.is_complete)
        self.assertEqual(result.mode, TerminalMode.SUPERVISOR_PROPOSAL)
        self.assertEqual(result.failure_reasons, [])

    def test_two_proposals_in_one_batch_invalidate_attempt(self):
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
        self.assertIn("tool_result_count", result.failure_reasons)

    def test_zero_proposals_invalid(self):
        result = TerminalCheck.check_supervisor_proposal(
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
            last_stop_reason="toolUse",
            tool_calls=[],
            tool_results=[],
            has_llm_followup=False,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("not_proposal_tool", result.failure_reasons)

    def test_sibling_tool_and_followup_invalid(self):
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
                {"tool_call_id": "tc1", "success": True, "terminate": True}
            ],
            has_llm_followup=True,
            has_pending_tool=False,
            has_pending_retry=False,
            has_pending_compaction=False,
            has_pending_continuation=False,
            budget_ok=True,
        )
        self.assertFalse(result.is_complete)
        self.assertIn("sibling_tool", result.failure_reasons)
        self.assertIn("llm_followup", result.failure_reasons)


# ===========================================================================
# Contract 13 (P0): agent_end + retry is not a terminal boundary
# ===========================================================================


class AgentEndRetryNotTerminalTests(unittest.TestCase):
    """§11.1-13: agent_end followed by retry leaves terminal_seen False; only
    a stopReason=stop message boundary sets it."""

    def test_agent_end_with_retry_keeps_terminal_false(self):
        parser = PiEventParser()
        events = parser.feed_line(
            json.dumps(
                {
                    "type": "agent_end",
                    "willRetry": True,
                    "messages": [
                        {
                            "role": "assistant",
                            "content": [{"type": "text", "text": "中间输出"}],
                        }
                    ],
                }
            )
        )
        self.assertEqual(events[0].kind, "pi_lifecycle")
        self.assertTrue(events[0].payload["will_retry"])
        self.assertFalse(parser.terminal_seen)
        self.assertEqual(parser.final_text, "中间输出")

        # Provider retry: a fresh agent/message cycle starts...
        parser.feed_line(json.dumps({"type": "agent_start"}))
        parser.feed_line(
            json.dumps(
                {
                    "type": "message_start",
                    "message": {
                        "role": "assistant",
                        "provider": "anthropic",
                        "model": "claude-sonnet",
                    },
                }
            )
        )
        # ...and the Attempt is still not terminally complete.
        self.assertFalse(parser.terminal_seen)

    def test_raw_agent_settled_is_not_trusted_terminal(self):
        parser = PiEventParser()
        events = parser.feed_line(json.dumps({"type": "agent_settled"}))
        self.assertEqual(events[0].kind, "pi_agent_settled_raw")
        self.assertTrue(parser.agent_settled_raw_seen)
        self.assertFalse(parser.terminal_seen)

    def test_only_stop_message_boundary_sets_terminal(self):
        parser = PiEventParser()
        parser.feed_line(
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "stopReason": "toolUse",
                        "id": "m1",
                        "content": [],
                    },
                }
            )
        )
        self.assertFalse(parser.terminal_seen)
        parser.feed_line(
            json.dumps(
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "stopReason": "stop",
                        "id": "m2",
                        "content": [{"type": "text", "text": "完成"}],
                    },
                }
            )
        )
        self.assertTrue(parser.terminal_seen)
        self.assertEqual(parser.final_text, "完成")


# ===========================================================================
# Contract 14 (P0): failed Attempt artifacts do not flow
# ===========================================================================


class FailedAttemptNoFlowTests(TempDirTestCase):
    """§11.1-14: an artifact written by a known-failed Attempt is never
    eligible and that Attempt can never win."""

    def test_failed_attempt_artifact_not_eligible(self):
        broker = CapabilityBroker(self.case_dir())
        attempt_id = f"att-fail-{self.uid}"
        cap = make_capability(attempt_id=attempt_id)
        receipt = broker.durable_write(
            cap,
            tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"kind": "lyric_draft", "content": "x"},
        )
        broker.record_attempt_terminal(
            case_id="case1",
            turn_id="turn1",
            attempt_id=attempt_id,
            status=AttemptTerminalStatus.KNOWN_FAILED,
            exit_code=1,
            agent_settled_observed=False,
            attempt_evidence_sealed=False,
        )
        self.assertFalse(
            broker.select_winning_attempt(
                case_id="case1", turn_id="turn1", attempt_id=attempt_id
            )
        )
        self.assertIsNone(
            broker.get_winning_attempt(case_id="case1", turn_id="turn1")
        )
        self.assertFalse(broker.is_artifact_eligible(receipt.receipt_id))

    def test_ambiguous_and_killed_attempts_cannot_win(self):
        broker = CapabilityBroker(self.case_dir())
        for status in (
            AttemptTerminalStatus.AMBIGUOUS,
            AttemptTerminalStatus.KILLED,
            AttemptTerminalStatus.SUPERSEDED,
        ):
            attempt_id = f"att-{status.value}-{self.uid}"
            cap = make_capability(attempt_id=attempt_id)
            broker.durable_write(
                cap,
                tool_call_id="tc1",
                artifact_type="stage_artifact",
                payload={"kind": "event_card", "content": status.value},
            )
            broker.record_attempt_terminal(
                case_id="case1",
                turn_id=f"turn-{status.value}",
                attempt_id=attempt_id,
                status=status,
                exit_code=0,
                agent_settled_observed=True,
                attempt_evidence_sealed=True,
            )
            self.assertFalse(
                broker.select_winning_attempt(
                    case_id="case1",
                    turn_id=f"turn-{status.value}",
                    attempt_id=attempt_id,
                ),
                f"{status} attempt must not win",
            )

    def test_succeeded_but_unsettled_attempt_cannot_win(self):
        broker = CapabilityBroker(self.case_dir())
        attempt_id = f"att-unsettled-{self.uid}"
        broker.record_attempt_terminal(
            case_id="case1",
            turn_id="turn1",
            attempt_id=attempt_id,
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0,
            agent_settled_observed=False,  # missing settled observation
            attempt_evidence_sealed=True,
        )
        self.assertFalse(
            broker.select_winning_attempt(
                case_id="case1", turn_id="turn1", attempt_id=attempt_id
            )
        )


# ===========================================================================
# Contract 15 (P0): idempotent key + same payload = same durable receipt
# ===========================================================================


class IdempotentReceiptTests(TempDirTestCase):
    """§11.1-15: same (case, turn, attempt, tool_call_id) + same canonical
    payload returns the identical receipt, even across a Broker restart;
    a different payload is a conflict."""

    def test_duplicate_write_returns_same_receipt(self):
        broker = CapabilityBroker(self.case_dir())
        cap = make_capability(attempt_id=f"att-{self.uid}")
        payload = {"kind": "event_card", "content": "主角在山间听到古老歌谣"}
        r1 = broker.durable_write(
            cap, tool_call_id="tc-dup", artifact_type="stage_artifact", payload=payload
        )
        r2 = broker.durable_write(
            cap,
            tool_call_id="tc-dup",
            artifact_type="stage_artifact",
            payload=dict(payload),  # equal but distinct object
        )
        self.assertEqual(r1.receipt_id, r2.receipt_id)
        self.assertEqual(r1.artifact_id, r2.artifact_id)
        self.assertEqual(r1.payload_digest, r2.payload_digest)

    def test_same_receipt_after_broker_restart(self):
        case_dir = self.case_dir()
        cap = make_capability(attempt_id=f"att-{self.uid}")
        payload = {"kind": "arc_plan", "content": "起承转合"}
        broker1 = CapabilityBroker(case_dir)
        r1 = broker1.durable_write(
            cap, tool_call_id="tc-dup", artifact_type="stage_artifact", payload=payload
        )
        broker2 = CapabilityBroker(case_dir)  # restart
        r2 = broker2.durable_write(
            cap, tool_call_id="tc-dup", artifact_type="stage_artifact", payload=payload
        )
        self.assertEqual(r1.receipt_id, r2.receipt_id)
        self.assertEqual(r1.artifact_path, r2.artifact_path)

    def test_same_key_different_payload_conflicts(self):
        broker = CapabilityBroker(self.case_dir())
        cap = make_capability(attempt_id=f"att-{self.uid}")
        broker.durable_write(
            cap,
            tool_call_id="tc-conflict",
            artifact_type="stage_artifact",
            payload={"kind": "event_card", "content": "v1"},
        )
        with self.assertRaises(IdempotencyConflict):
            broker.durable_write(
                cap,
                tool_call_id="tc-conflict",
                artifact_type="stage_artifact",
                payload={"kind": "event_card", "content": "v2"},
            )

    def test_role_cannot_write_foreign_artifact_type(self):
        broker = CapabilityBroker(self.case_dir())
        supervisor_cap = make_capability(
            attempt_id=f"att-sup-{self.uid}",
            role="supervisor",
            allowed_tools=("read", "propose_supervisor_action"),
        )
        with self.assertRaises(CapabilityMismatch):
            broker.durable_write(
                supervisor_cap,
                tool_call_id="tc-x",
                artifact_type="stage_artifact",
                payload={"kind": "event_card", "content": "x"},
            )


# ===========================================================================
# Contract 16 (P0): supervisor references candidate id + digest; the system
# copies lines verbatim
# ===========================================================================


class VerbatimPromotionTests(TempDirTestCase):
    """§11.1-16: promote_candidate_to_lyric takes only a candidate id +
    digest and copies the candidate byte-for-byte; provenance comes from the
    candidate, not the supervisor."""

    def test_promotion_copies_lines_exactly(self):
        store = StageArtifactStore(self.case_dir())
        candidate = make_candidate(
            artifact_id=f"cand-{self.uid}",
            source_attempt_id=f"att-{self.uid}",
        )
        store.save_lyric_candidate(candidate)
        lyric = store.promote_candidate_to_lyric(
            candidate_artifact_id=candidate.artifact_id,
            content_digest=CANONICAL_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=(candidate.source_attempt_id,),
        )
        self.assertEqual(lyric.lines, candidate.lines)
        self.assertEqual(lyric.canonical_text, candidate.canonical_text)
        self.assertEqual(lyric.content_digest, candidate.content_digest)
        self.assertEqual(
            lyric.source_candidate_artifact_id, candidate.artifact_id
        )
        # Provenance is the generator's, not the supervisor's.
        self.assertEqual(
            lyric.source_generator_turn_id, candidate.source_generator_turn_id
        )
        self.assertEqual(
            lyric.source_generator_session_id,
            candidate.source_generator_session_id,
        )
        self.assertEqual(lyric.created_by_supervisor_turn_id, "turn-sup-1")
        # Every one of the 16 lines matches byte-for-byte.
        for candidate_line, lyric_line in zip(candidate.lines, lyric.lines):
            self.assertEqual(candidate_line, lyric_line)


# ===========================================================================
# Contract 17 (P0): missing usage fails closed
# ===========================================================================


class MissingUsageFailsClosedTests(unittest.TestCase):
    """§11.1-17: consume_usage(None) raises and poisons the budget; missing
    usage can never be treated as 0."""

    def test_missing_usage_raises_value_error(self):
        budget = BusinessTurnBudget(
            role="generator",
            max_model_steps=12,
            max_tool_calls=16,
            max_wall_seconds=120,
        )
        with self.assertRaises(ValueError):
            budget.consume_usage(None)

    def test_missing_usage_marks_violation_and_blocks_preflight(self):
        budget = BusinessTurnBudget(
            role="generator",
            max_model_steps=12,
            max_tool_calls=16,
            max_wall_seconds=120,
        )
        try:
            budget.consume_usage(None)
        except ValueError:
            pass
        self.assertTrue(budget.has_usage_violation)
        self.assertFalse(budget.preflight_provider_request())
        self.assertFalse(budget.preflight_tool_call())
        self.assertFalse(budget.preflight_broker_commit())

    def test_valid_usage_accumulates_tokens(self):
        budget = BusinessTurnBudget(
            role="reviewer",
            max_model_steps=8,
            max_tool_calls=10,
            max_wall_seconds=120,
        )
        receipt = UsageReceipt(
            input_tokens=100, output_tokens=50, cache_read_tokens=10, cache_write_tokens=5
        )
        self.assertEqual(receipt.total, 165)
        budget.consume_usage(receipt)
        self.assertEqual(budget.consumed_tokens, 165)
        self.assertFalse(budget.has_usage_violation)


# ===========================================================================
# Contract 18 (P0): crash recovery replays committed unacked commands
# ===========================================================================


class OutboxCrashRecoveryPendingTests(TempDirTestCase):
    """§11.1-18: after a crash between commit and ACK, a restarted outbox
    returns the committed command as pending and can dispatch it."""

    def test_committed_unacked_command_replayed_on_restart(self):
        case_dir = self.case_dir()
        outbox1 = DispatchOutbox(case_dir, "case-cr")
        proposal = make_proposal(
            proposal_id="prop-cr", case_id="case-cr", action_name="generate"
        )
        decision = make_decision(
            action_name="generate", source_proposal_id="prop-cr"
        )
        command = outbox1.commit_decision(decision, proposal, case_state_version=1)
        self.assertEqual(command.status, CommandStatus.COMMITTED)
        # Crash: outbox1 dropped without ACK.

        outbox2 = DispatchOutbox(case_dir, "case-cr")
        pending = outbox2.get_pending_commands()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].command_id, command.command_id)
        self.assertEqual(pending[0].action, "generate")
        self.assertEqual(pending[0].status, CommandStatus.COMMITTED)

        # The replayed command is dispatchable with the committed version.
        receipt = outbox2.dispatch_effect(
            command.command_id,
            case_status=CaseStatus.RUNNING,
            case_phase="generator_dispatch_pending",
            state_version=command.committed_pending_state_version,
        )
        self.assertEqual(receipt["status"], "dispatched")
        self.assertEqual(receipt["target_phase"], "generator_running")

    def test_acked_command_not_replayed_as_pending(self):
        case_dir = self.case_dir()
        outbox1 = DispatchOutbox(case_dir, "case-ack")
        proposal = make_proposal(
            proposal_id="prop-ack", case_id="case-ack", action_name="review"
        )
        decision = make_decision(action_name="review", source_proposal_id="prop-ack")
        command = outbox1.commit_decision(decision, proposal, case_state_version=1)
        outbox1.ack_command(command.command_id)
        # Crash after ACK.

        outbox2 = DispatchOutbox(case_dir, "case-ack")
        self.assertEqual(outbox2.get_pending_commands(), [])


# ===========================================================================
# Contract 19 (P0): delivery_pending != delivered
# ===========================================================================


class DeliveryPendingNotDeliveredTests(TempDirTestCase):
    """§11.1-19: committing a deliver decision yields delivery_pending only;
    is_delivered() flips True solely via the delivery effect transaction."""

    def test_commit_deliver_is_pending_not_delivered(self):
        outbox = DispatchOutbox(self.case_dir(), "case-del")
        proposal = make_proposal(
            proposal_id="prop-del", case_id="case-del", action_name="deliver"
        )
        decision = make_decision(
            action_name="deliver",
            source_proposal_id="prop-del",
            referenced_artifact_ids=("lyric-1", "review-1"),
        )
        command = outbox.commit_decision(decision, proposal, case_state_version=5)
        self.assertEqual(command.target_effect_type, "delivery_pending")
        self.assertEqual(command.committed_pending_state_version, 6)
        # The commit transaction alone NEVER produces delivered.
        self.assertFalse(outbox.is_delivered())

    def test_only_dispatch_effect_produces_delivered(self):
        outbox = DispatchOutbox(self.case_dir(), "case-del2")
        proposal = make_proposal(
            proposal_id="prop-del2", case_id="case-del2", action_name="deliver"
        )
        decision = make_decision(
            action_name="deliver", source_proposal_id="prop-del2"
        )
        command = outbox.commit_decision(decision, proposal, case_state_version=5)
        receipt = outbox.dispatch_effect(
            command.command_id,
            case_status=CaseStatus.RUNNING,
            case_phase="delivery_pending",
            state_version=6,
        )
        self.assertEqual(receipt["target_phase"], "delivered")
        self.assertTrue(outbox.is_delivered())

    def test_non_delivery_effect_never_sets_delivered(self):
        outbox = DispatchOutbox(self.case_dir(), "case-gen")
        proposal = make_proposal(
            proposal_id="prop-gen", case_id="case-gen", action_name="generate"
        )
        decision = make_decision(
            action_name="generate", source_proposal_id="prop-gen"
        )
        command = outbox.commit_decision(decision, proposal, case_state_version=1)
        outbox.dispatch_effect(
            command.command_id,
            case_status=CaseStatus.RUNNING,
            case_phase="generator_dispatch_pending",
            state_version=2,
        )
        self.assertFalse(outbox.is_delivered())

    def test_effect_guards_phase_and_version(self):
        outbox = DispatchOutbox(self.case_dir(), "case-guard")
        proposal = make_proposal(
            proposal_id="prop-g", case_id="case-guard", action_name="deliver"
        )
        decision = make_decision(action_name="deliver", source_proposal_id="prop-g")
        command = outbox.commit_decision(decision, proposal, case_state_version=5)
        with self.assertRaises(DispatchOutboxError):
            outbox.dispatch_effect(
                command.command_id,
                case_status=CaseStatus.RUNNING,
                case_phase="review_completed",  # wrong: expected delivery_pending
                state_version=6,
            )
        with self.assertRaises(DispatchOutboxError):
            outbox.dispatch_effect(
                command.command_id,
                case_status=CaseStatus.RUNNING,
                case_phase="delivery_pending",
                state_version=99,  # state drift
            )
        with self.assertRaises(DispatchOutboxError):
            outbox.dispatch_effect(
                command.command_id,
                case_status=CaseStatus.CANCELLED,  # terminal case
                case_phase="delivery_pending",
                state_version=6,
            )
        self.assertFalse(outbox.is_delivered())


# ===========================================================================
# Contract 20 (P0): sibling SKILL.md reads in one message are rejected
# ===========================================================================


class SiblingSkillReadTests(TempDirTestCase):
    """§11.1-20: one SKILL.md read per assistant message; a second SKILL.md
    read in the same message fails closed with sibling_skill_read."""

    def _make_skill_tree(self):
        skills_root = self.tmpdir / "skills"
        paths = {}
        digests = {}
        for name, body in (
            ("shan-song-compose", "Body A: 写作流程"),
            ("shan-song-arc", "Body B: 弧线设计"),
        ):
            skill_dir = skills_root / name
            skill_dir.mkdir(parents=True, exist_ok=True)
            skill_md = skill_dir / "SKILL.md"
            content = f"---\nname: {name}\ndescription: {name} skill\n---\n\n{body}\n"
            skill_md.write_text(content, encoding="utf-8")
            paths[name] = str(skill_md)
            digests[name] = sha256_text(content)
        allowlist = {
            paths[name]: {"digest": digests[name], "name": name}
            for name in paths
        }
        return paths, allowlist

    def test_second_skill_read_in_same_message_rejected(self):
        paths, allowlist = self._make_skill_tree()
        validator = RestrictedReadValidator(allowlist)
        kwargs = dict(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            role="generator",
            compaction_generation=0,
        )
        first = validator.read(paths["shan-song-compose"], message_id="msg-1", **kwargs)
        self.assertTrue(first.success, first.error_code)
        self.assertIsNotNone(first.load_receipt)
        self.assertIsNotNone(first.pending_lease)
        self.assertEqual(first.pending_lease.status, LeaseStatus.PENDING)

        sibling = validator.read(paths["shan-song-arc"], message_id="msg-1", **kwargs)
        self.assertFalse(sibling.success)
        self.assertEqual(sibling.error_code, "sibling_skill_read")

    def test_new_message_may_read_another_skill(self):
        paths, allowlist = self._make_skill_tree()
        validator = RestrictedReadValidator(allowlist)
        kwargs = dict(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            role="generator",
            compaction_generation=0,
        )
        self.assertTrue(
            validator.read(paths["shan-song-compose"], message_id="msg-1", **kwargs).success
        )
        second_message = validator.read(
            paths["shan-song-arc"], message_id="msg-2", **kwargs
        )
        self.assertTrue(second_message.success, second_message.error_code)
        # And now the first skill is blocked in msg-2 as well.
        third = validator.read(
            paths["shan-song-compose"], message_id="msg-2", **kwargs
        )
        self.assertFalse(third.success)
        self.assertEqual(third.error_code, "sibling_skill_read")

    def test_undisclosed_and_relative_paths_rejected(self):
        paths, allowlist = self._make_skill_tree()
        validator = RestrictedReadValidator(allowlist)
        undisclosed = validator.read(
            str(self.tmpdir / "skills" / "shan-song-compose" / "references" / "x.md"),
            message_id="msg-1",
        )
        self.assertFalse(undisclosed.success)
        self.assertEqual(undisclosed.error_code, "not_in_allowlist")
        relative = validator.read("skills/shan-song-compose/SKILL.md", message_id="msg-1")
        self.assertFalse(relative.success)
        self.assertEqual(relative.error_code, "relative_path")


# ===========================================================================
# Contract 21 (P0): session fork / compaction invalidates the skill lease
# ===========================================================================


class SkillLeaseForkInvalidationTests(TempDirTestCase):
    """§11.1-21: an activated SkillUseLease is valid only for its own
    compaction generation; a fork/compaction bump invalidates it, and a
    pending lease is never valid."""

    def test_lease_invalid_after_compaction_generation_change(self):
        lease = SkillUseLease(
            lease_id="sul-1",
            load_receipt_id="slr-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            status=LeaseStatus.ACTIVATED,
            compaction_generation=1,
            tool_call_id="tc-1",
        )
        self.assertTrue(lease.is_active())
        self.assertTrue(lease.is_valid_for(compaction_generation=1))
        # Session fork / compaction -> generation differs -> invalid.
        self.assertFalse(lease.is_valid_for(compaction_generation=2))
        self.assertFalse(lease.is_valid_for(compaction_generation=0))

    def test_pending_lease_never_valid(self):
        lease = SkillUseLease(
            lease_id="sul-2",
            load_receipt_id="slr-2",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            status=LeaseStatus.PENDING,
            compaction_generation=1,
            tool_call_id="tc-2",
        )
        self.assertFalse(lease.is_active())
        self.assertFalse(lease.is_valid_for(compaction_generation=1))

    def test_activated_lease_via_validator_fails_after_fork(self):
        skill_dir = self.tmpdir / "skill"
        skill_dir.mkdir()
        skill_md = skill_dir / "SKILL.md"
        content = "---\nname: shan-song-event\ndescription: event\n---\n\nBody\n"
        skill_md.write_text(content, encoding="utf-8")
        path = str(skill_md)
        validator = RestrictedReadValidator(
            {path: {"digest": sha256_text(content), "name": "shan-song-event"}}
        )
        result = validator.read(
            path,
            message_id="msg-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            role="generator",
            compaction_generation=0,
        )
        self.assertTrue(result.success)
        activated = validator.activate_lease(
            result.pending_lease.lease_id,
            tool_result_entry_id="tre-1",
            compaction_generation=0,
        )
        self.assertIsNotNone(activated)
        self.assertTrue(activated.is_valid_for(compaction_generation=0))
        # Fork: new compaction generation invalidates the lease.
        self.assertFalse(activated.is_valid_for(compaction_generation=1))


# ===========================================================================
# Contract 22 (P0): baseline freeze + cross-Turn activation chain
# ===========================================================================


class BaselineCrossTurnActivationTests(TempDirTestCase):
    """§11.1-22: each Attempt freezes its baseline + activation state
    version; a later Turn's Attempt supersedes the previous leaf, and stale
    baselines are detected by the winner CAS helper."""

    def test_cross_turn_activation_chain_and_stale_baseline(self):
        store = StageArtifactStore(self.case_dir())
        # Turn 1: att1 freezes base-0 @ sv-1 and saves a1.
        store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            baseline_artifact_id="base-0",
            activation_state_version="sv-1",
        )
        store.save_stage_artifact(
            make_stage_artifact(artifact_id="a1", supersedes_artifact_id="base-0")
        )

        # Turn 2 (repair): att2 freezes a1 @ sv-2 and saves a2 -> a1.
        store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn2",
            attempt_id="att2",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            baseline_artifact_id="a1",
            activation_state_version="sv-2",
        )
        store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2",
                turn_id="turn2",
                attempt_id="att2",
                supersedes_artifact_id="a1",
            )
        )

        # Winning ledger join: each Turn's winner resolves its own leaf.
        active_t2 = store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            winning_attempt_ids=("att2",),
        )
        self.assertEqual(active_t2.artifact_id, "a2")
        active_t1 = store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active_t1.artifact_id, "a1")

        # Winner CAS freshness: att1's baseline is stale once sv-2 is
        # current; att2's is fresh.
        self.assertFalse(
            store.verify_baseline_fresh(
                case_id="case1",
                turn_id="turn1",
                attempt_id="att1",
                role="generator",
                kind="lyric_draft",
                content_version=0,
                current_activation_state_version="sv-2",
            )
        )
        self.assertTrue(
            store.verify_baseline_fresh(
                case_id="case1",
                turn_id="turn2",
                attempt_id="att2",
                role="generator",
                kind="lyric_draft",
                content_version=0,
                current_activation_state_version="sv-2",
            )
        )

    def test_activation_chain_survives_store_restart(self):
        case_dir = self.case_dir()
        store = StageArtifactStore(case_dir)
        store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            baseline_artifact_id="base-0",
            activation_state_version="sv-1",
        )
        store.save_stage_artifact(
            make_stage_artifact(artifact_id="a1", supersedes_artifact_id="base-0")
        )
        store.save_stage_artifact(
            make_stage_artifact(artifact_id="a2", supersedes_artifact_id="a1")
        )
        restarted = StageArtifactStore(case_dir)
        active = restarted.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active.artifact_id, "a2")


# ===========================================================================
# Contract 23 (P0): winning vs failed Attempt eligibility (winner CAS)
# ===========================================================================


class WinnerCasEligibilityTests(TempDirTestCase):
    """§11.1-23: select_winning_attempt is a compare-and-set; only the
    unique winner's artifacts become eligible; the CAS survives restart."""

    def test_winner_cas_and_eligibility(self):
        broker = CapabilityBroker(self.case_dir())
        att_w1 = f"att-w1-{self.uid}"
        att_w2 = f"att-w2-{self.uid}"
        r1 = broker.durable_write(
            make_capability(attempt_id=att_w1),
            tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"kind": "event_card", "content": "w1"},
        )
        r2 = broker.durable_write(
            make_capability(attempt_id=att_w2),
            tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"kind": "event_card", "content": "w2"},
        )
        for attempt_id in (att_w1, att_w2):
            broker.record_attempt_terminal(
                case_id="case1",
                turn_id="turn1",
                attempt_id=attempt_id,
                status=AttemptTerminalStatus.SUCCEEDED,
                exit_code=0,
                agent_settled_observed=True,
                attempt_evidence_sealed=True,
            )

        # CAS: the first selection wins; the second is refused.
        self.assertTrue(
            broker.select_winning_attempt(
                case_id="case1", turn_id="turn1", attempt_id=att_w1
            )
        )
        self.assertFalse(
            broker.select_winning_attempt(
                case_id="case1", turn_id="turn1", attempt_id=att_w2
            )
        )
        self.assertEqual(
            broker.get_winning_attempt(case_id="case1", turn_id="turn1"), att_w1
        )
        # Only the winner's artifact may flow.
        self.assertTrue(broker.is_artifact_eligible(r1.receipt_id))
        self.assertFalse(broker.is_artifact_eligible(r2.receipt_id))

    def test_winner_cas_survives_restart(self):
        case_dir = self.case_dir()
        att_w = f"att-w-{self.uid}"
        broker1 = CapabilityBroker(case_dir)
        broker1.record_attempt_terminal(
            case_id="case1",
            turn_id="turn1",
            attempt_id=att_w,
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        self.assertTrue(
            broker1.select_winning_attempt(
                case_id="case1", turn_id="turn1", attempt_id=att_w
            )
        )
        broker2 = CapabilityBroker(case_dir)  # restart
        self.assertEqual(
            broker2.get_winning_attempt(case_id="case1", turn_id="turn1"), att_w
        )
        # The CAS is durable: no second winner can be selected post-restart.
        att_other = f"att-other-{self.uid}"
        broker2.record_attempt_terminal(
            case_id="case1",
            turn_id="turn1",
            attempt_id=att_other,
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0,
            agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        self.assertFalse(
            broker2.select_winning_attempt(
                case_id="case1", turn_id="turn1", attempt_id=att_other
            )
        )

    def test_attempt_without_terminal_record_cannot_win(self):
        broker = CapabilityBroker(self.case_dir())
        self.assertFalse(
            broker.select_winning_attempt(
                case_id="case1",
                turn_id="turn1",
                attempt_id=f"att-ghost-{self.uid}",
            )
        )


# ===========================================================================
# Contract 24 (P0): candidate id/digest verbatim upgrade guards
# ===========================================================================


class CandidateDigestGuardTests(TempDirTestCase):
    """§11.1-24: promotion with a wrong digest raises LyricDigestMismatch;
    unknown or non-winning candidates are refused."""

    def setUp(self) -> None:
        super().setUp()
        self.store = StageArtifactStore(self.case_dir())
        self.candidate = make_candidate(
            artifact_id=f"cand-{self.uid}",
            source_attempt_id=f"att-{self.uid}",
        )
        self.store.save_lyric_candidate(self.candidate)

    def test_wrong_digest_raises_lyric_digest_mismatch(self):
        with self.assertRaises(LyricDigestMismatch):
            self.store.promote_candidate_to_lyric(
                candidate_artifact_id=self.candidate.artifact_id,
                content_digest=sha256_text("tampered-content"),
                content_version=1,
                created_by_supervisor_turn_id="turn-sup-1",
                winning_attempt_ids=(self.candidate.source_attempt_id,),
            )

    def test_candidate_from_non_winning_attempt_refused(self):
        with self.assertRaises(ArtifactNotFromWinningAttempt):
            self.store.promote_candidate_to_lyric(
                candidate_artifact_id=self.candidate.artifact_id,
                content_digest=CANONICAL_DIGEST,
                content_version=1,
                created_by_supervisor_turn_id="turn-sup-1",
                winning_attempt_ids=("att-not-the-winner",),
            )

    def test_unknown_candidate_refused(self):
        with self.assertRaises(ArtifactNotFromWinningAttempt):
            self.store.promote_candidate_to_lyric(
                candidate_artifact_id="cand-never-saved",
                content_digest=CANONICAL_DIGEST,
                content_version=1,
                created_by_supervisor_turn_id="turn-sup-1",
                winning_attempt_ids=(self.candidate.source_attempt_id,),
            )

    def test_no_lyric_exists_after_any_failed_promotion(self):
        for digest, winners in (
            (sha256_text("tampered"), (self.candidate.source_attempt_id,)),
            (CANONICAL_DIGEST, ("att-other",)),
        ):
            with self.assertRaises(Exception):
                self.store.promote_candidate_to_lyric(
                    candidate_artifact_id=self.candidate.artifact_id,
                    content_digest=digest,
                    content_version=1,
                    created_by_supervisor_turn_id="turn-sup-1",
                    winning_attempt_ids=winners,
                )
        self.assertEqual(self.store._lyrics_by_id, {})


# ===========================================================================
# Contract 25 (P0): decision/outbox/effect/ACK full crash-recovery lifecycle
# ===========================================================================


class OutboxFullLifecycleRecoveryTests(TempDirTestCase):
    """§11.1-25: crash at every point of decision -> commit -> effect -> ACK
    leaves the journal replayable; lost-ACK replay returns the original
    receipt; terminal commands are never revived."""

    def test_full_lifecycle_with_restart_at_each_boundary(self):
        case_dir = self.case_dir()

        # 1. Commit decision + command, then crash.
        outbox1 = DispatchOutbox(case_dir, "case-lc")
        proposal = make_proposal(
            proposal_id="prop-lc",
            case_id="case-lc",
            action_name="generate",
            action_arguments={"version": 1},
        )
        decision = make_decision(
            action_name="generate",
            action_arguments={"version": 1},
            source_proposal_id="prop-lc",
        )
        command = outbox1.commit_decision(decision, proposal, case_state_version=3)

        # 2. Restart: committed command is pending; dispatch the effect.
        outbox2 = DispatchOutbox(case_dir, "case-lc")
        self.assertEqual(
            [c.command_id for c in outbox2.get_pending_commands()],
            [command.command_id],
        )
        receipt = outbox2.dispatch_effect(
            command.command_id,
            case_status=CaseStatus.RUNNING,
            case_phase="generator_dispatch_pending",
            state_version=4,
        )
        self.assertEqual(receipt["effect_id"], "eff-" + command.command_id[:16])

        # 3. Crash before ACK; restart: lost-ACK replay returns the same
        #    receipt without duplicating it.
        outbox3 = DispatchOutbox(case_dir, "case-lc")
        replayed = outbox3.dispatch_effect(
            command.command_id,
            case_status=CaseStatus.RUNNING,
            case_phase="generator_dispatch_pending",
            state_version=4,
        )
        self.assertEqual(replayed, receipt)
        # Command is still committed (never ACKed) -> still pending.
        self.assertEqual(
            [c.command_id for c in outbox3.get_pending_commands()],
            [command.command_id],
        )

        # 4. ACK, crash, restart: nothing pending any more.
        outbox3.ack_command(command.command_id)
        outbox4 = DispatchOutbox(case_dir, "case-lc")
        self.assertEqual(outbox4.get_pending_commands(), [])

    def test_rejected_command_is_never_dispatched_or_revived(self):
        case_dir = self.case_dir()
        outbox = DispatchOutbox(case_dir, "case-rej")
        proposal = make_proposal(
            proposal_id="prop-rej", case_id="case-rej", action_name="repair"
        )
        decision = make_decision(
            action_name="repair", source_proposal_id="prop-rej"
        )
        command = outbox.commit_decision(decision, proposal, case_state_version=1)
        outbox.reject_command(command.command_id, "state drift")
        with self.assertRaises(DispatchOutboxError):
            outbox.dispatch_effect(
                command.command_id,
                case_status=CaseStatus.RUNNING,
                case_phase="repair_dispatch_pending",
                state_version=2,
            )
        # Restart: rejection is durable; the command is not pending.
        outbox2 = DispatchOutbox(case_dir, "case-rej")
        self.assertEqual(outbox2.get_pending_commands(), [])

    def test_commit_validates_proposal_decision_lineage(self):
        outbox = DispatchOutbox(self.case_dir(), "case-lin")
        proposal = make_proposal(
            proposal_id="prop-a", case_id="case-lin", action_name="generate"
        )
        decision = make_decision(
            action_name="generate", source_proposal_id="prop-OTHER"
        )
        with self.assertRaises(DispatchOutboxError):
            outbox.commit_decision(decision, proposal, case_state_version=1)
        # Nothing was committed by the failed transaction.
        self.assertEqual(outbox.get_pending_commands(), [])


# ===========================================================================
# Contract 26 (P0): cold review session per version
# ===========================================================================


class ColdReviewSessionTests(unittest.TestCase):
    """§11.1-26: delivery requires a review Turn completed in a cold Session
    for the very version being delivered; review dispatch is a distinct
    pending effect per cycle."""

    def test_warm_session_vetoes_delivery(self):
        ok, failures = can_deliver(
            **all_true_deliver_kwargs(review_session_is_cold=False)
        )
        self.assertFalse(ok)
        self.assertEqual(failures, ["review_session_not_cold"])

    def test_incomplete_review_turn_vetoes_delivery(self):
        ok, failures = can_deliver(
            **all_true_deliver_kwargs(review_turn_completed=False)
        )
        self.assertFalse(ok)
        self.assertEqual(failures, ["review_turn_not_completed"])

    def test_review_artifact_must_exist_for_version(self):
        ok, failures = can_deliver(
            **all_true_deliver_kwargs(review_artifact_exists=False)
        )
        self.assertFalse(ok)
        self.assertEqual(failures, ["review_artifact_missing"])

    def test_review_dispatch_is_its_own_pending_effect(self):
        # Each review cycle goes through its own pending phase and running
        # effect; a new (cold) session is created per dispatch.
        self.assertEqual(
            PHASE_TRANSITIONS[WorkflowPhase.REVIEW_DISPATCH_PENDING.value],
            "review_running",
        )
        self.assertNotIn(
            WorkflowPhase.REVIEW_DISPATCH_PENDING.value, DELIVERABLE_PHASES
        )
        # send_to_review is the only way to reach review, and only after gates.
        self.assertIn(
            SupervisorAction.SEND_TO_REVIEW.value,
            allowed_actions_v2(WorkflowPhase.GATES_PASSED.value),
        )
        self.assertNotIn(
            SupervisorAction.SEND_TO_REVIEW.value,
            allowed_actions_v2(WorkflowPhase.INITIAL.value),
        )

    def test_stale_version_review_does_not_satisfy_delivery(self):
        """If the delivered version moved on, the review refs mismatch."""
        ok, failures = can_deliver(
            **all_true_deliver_kwargs(content_version="v1", latest_version="v2")
        )
        self.assertFalse(ok)
        self.assertIn("content_version_not_latest", failures)


# ===========================================================================
# Cross-module smoke: review -> proposal -> commit -> dispatch consistency
# ===========================================================================


class EndToEndMechanismSmokeTests(TempDirTestCase):
    """Ties the contracts together: review evidence (unparsed) -> supervisor
    proposal (legal phase) -> outbox commit/dispatch -> delivery veto chain."""

    def test_review_to_delivery_mechanism_chain(self):
        # 1. Review evidence stored unparsed.
        store = StageArtifactStore(self.case_dir("store"))
        review = store.create_review_artifact(
            case_id="case1",
            content_version=1,
            reviewer_turn_id="rev-turn-1",
            reviewer_session_id="sess-rev-cold-1",
            source_reviewer_attempt_id="att-rev-1",
            agent_raw_output_id="raw-1",
            raw_text="整体通过，建议交付。",
            template_digest=sha256_text("mountain-song-v2"),
            platform_runtime_contract_digest=sha256_text("prc-v1"),
            attempt_transcript_checkpoint_id="ckpt-1",
            deterministic_commit_receipt_id="rct-1",
            winning_attempt_ids=("att-rev-1",),
        )
        self.assertFalse(hasattr(review, "decision"))

        # 2. Supervisor proposal at review_completed is legal + persisted.
        allowed = allowed_actions_v2(WorkflowPhase.REVIEW_COMPLETED.value)
        self.assertIn(SupervisorAction.DELIVER.value, allowed)
        broker = CapabilityBroker(self.case_dir("broker"))
        cap = make_capability(
            attempt_id=f"att-sup-{self.uid}",
            role="supervisor",
            allowed_tools=("read", "propose_supervisor_action"),
        )
        broker.durable_write(
            cap,
            tool_call_id="tc-propose",
            artifact_type="supervisor_action_proposal",
            payload={
                "action_name": SupervisorAction.DELIVER.value,
                "review_artifact_id": review.artifact_id,
            },
        )

        # 3. Outbox commit stays pending; effect delivers.
        outbox = DispatchOutbox(self.case_dir("outbox"), "case1")
        proposal = make_proposal(
            proposal_id="prop-e2e", case_id="case1", action_name="deliver"
        )
        decision = make_decision(
            action_name="deliver",
            source_proposal_id="prop-e2e",
            referenced_artifact_ids=(review.artifact_id,),
        )
        command = outbox.commit_decision(decision, proposal, case_state_version=7)
        self.assertFalse(outbox.is_delivered())
        outbox.dispatch_effect(
            command.command_id,
            case_status=CaseStatus.RUNNING,
            case_phase="delivery_pending",
            state_version=8,
        )
        self.assertTrue(outbox.is_delivered())

        # 4. The delivery predicate agrees only when every gate holds.
        ok, failures = can_deliver(**all_true_deliver_kwargs())
        self.assertTrue(ok)
        self.assertEqual(failures, [])
        ok2, failures2 = can_deliver(
            **all_true_deliver_kwargs(review_session_is_cold=False)
        )
        self.assertFalse(ok2)
        self.assertIn("review_session_not_cold", failures2)


if __name__ == "__main__":
    unittest.main()
