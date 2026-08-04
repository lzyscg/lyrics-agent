"""Agent Loop v2 - Step tracking, BusinessTurn budget, and terminal predicates.

Implements:
- §4.3 Step identification (model/tool step counting within a Turn)
- §4.4 settled joint predicate & winning Attempt
- §10.1 default hard limits and budget rules
- §6 supervisor proposal terminal predicate

Budget unit is BusinessTurn, not Attempt. Provider retry, process recovery and
manual retry all share the original budget.
"""

from __future__ import annotations

import enum
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class StepType(enum.Enum):
    MODEL_STEP = "model_step"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"


class TerminalMode(enum.Enum):
    NATURAL_OUTPUT = "natural_output"
    SUPERVISOR_PROPOSAL = "supervisor_proposal"


# ---------------------------------------------------------------------------
# Step tracking
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StepEvent:
    """A single step within a Turn: a model call, tool call, or tool result."""

    step_index: int
    step_type: StepType
    attempt_number: int
    provider: Optional[str] = None
    model: Optional[str] = None
    tool_name: Optional[str] = None
    tool_call_id: Optional[str] = None
    stop_reason: Optional[str] = None
    message_id: Optional[str] = None
    success: Optional[bool] = None
    timestamp: float = field(default_factory=time.monotonic)


class StepTracker:
    """Tracks model/tool steps within a single Pi process / Attempt.

    Each assistant ``message_start`` counts as one model Step.
    ``thinking_start/delta/end`` belong to the current model Step and do NOT
    increase the model call count.

    Provider-known failure triggers a new Attempt; the previous Attempt's steps
    are preserved as history but counters reset for the new Attempt.
    """

    def __init__(self) -> None:
        self._steps: list[StepEvent] = []
        self._step_counter: int = 0
        self._attempt_number: int = 1
        # Per-attempt counters
        self._attempt_model_steps: int = 0
        self._attempt_tool_calls: int = 0
        self._last_stop_reason: Optional[str] = None
        self._last_message_id: Optional[str] = None

    # -- recording -------------------------------------------------------

    def record_message_start(
        self, *, provider: str, model: str
    ) -> StepEvent:
        evt = StepEvent(
            step_index=self._next_index(),
            step_type=StepType.MODEL_STEP,
            attempt_number=self._attempt_number,
            provider=provider,
            model=model,
        )
        self._steps.append(evt)
        self._attempt_model_steps += 1
        return evt

    def record_thinking_delta(self, *, delta: str) -> None:
        """Thinking deltas belong to the current model step; do not increment."""
        # No step event created - thinking is part of current model step
        pass

    def record_tool_call(self, *, tool_name: str, tool_call_id: str) -> StepEvent:
        evt = StepEvent(
            step_index=self._next_index(),
            step_type=StepType.TOOL_CALL,
            attempt_number=self._attempt_number,
            tool_name=tool_name,
            tool_call_id=tool_call_id,
        )
        self._steps.append(evt)
        self._attempt_tool_calls += 1
        return evt

    def record_tool_result(
        self, *, tool_call_id: str, success: bool
    ) -> StepEvent:
        evt = StepEvent(
            step_index=self._next_index(),
            step_type=StepType.TOOL_RESULT,
            attempt_number=self._attempt_number,
            tool_call_id=tool_call_id,
            success=success,
        )
        self._steps.append(evt)
        return evt

    def record_message_end(
        self, *, stop_reason: str, message_id: str
    ) -> StepEvent:
        self._last_stop_reason = stop_reason
        self._last_message_id = message_id
        evt = StepEvent(
            step_index=self._next_index(),
            step_type=StepType.MODEL_STEP,
            attempt_number=self._attempt_number,
            stop_reason=stop_reason,
            message_id=message_id,
        )
        self._steps.append(evt)
        return evt

    def start_new_attempt(self) -> None:
        """Reset per-attempt counters; keep history."""
        self._attempt_number += 1
        self._attempt_model_steps = 0
        self._attempt_tool_calls = 0

    # -- queries ---------------------------------------------------------

    def _next_index(self) -> int:
        idx = self._step_counter
        self._step_counter += 1
        return idx

    @property
    def steps(self) -> list[StepEvent]:
        return list(self._steps)

    @property
    def model_step_count(self) -> int:
        return self._attempt_model_steps

    @property
    def tool_call_count(self) -> int:
        return self._attempt_tool_calls

    @property
    def last_stop_reason(self) -> Optional[str]:
        return self._last_stop_reason

    @property
    def last_message_id(self) -> Optional[str]:
        return self._last_message_id

    @property
    def attempt_number(self) -> int:
        return self._attempt_number

    @property
    def total_model_steps_all_attempts(self) -> int:
        """Total model steps across all attempts (for audit)."""
        return sum(
            1 for s in self._steps if s.step_type == StepType.MODEL_STEP
        )


# ---------------------------------------------------------------------------
# Usage receipt
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UsageReceipt:
    """Provider usage for a single model response.

    Token formula: input_tokens + output_tokens + cache_read_tokens +
    cache_write_tokens. Same provider response is counted once.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def total(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_read_tokens
            + self.cache_write_tokens
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
        }


# ---------------------------------------------------------------------------
# Budget
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BudgetLimits:
    """Platform default hard limits per role.

    Templates may tighten but not raise these limits.
    """

    max_model_steps: int
    max_tool_calls: int
    max_wall_seconds: int


DEFAULT_BUDGETS: dict[str, BudgetLimits] = {
    "supervisor": BudgetLimits(
        max_model_steps=6, max_tool_calls=8, max_wall_seconds=480
    ),
    "generator": BudgetLimits(
        max_model_steps=12, max_tool_calls=16, max_wall_seconds=480
    ),
    "reviewer": BudgetLimits(
        max_model_steps=8, max_tool_calls=10, max_wall_seconds=480
    ),
}

#: Maximum consecutive no-progress repeats for the same tool + key params.
MAX_NO_PROGRESS_REPEAT = 2


@dataclass(slots=True)
class BudgetSnapshot:
    """Immutable snapshot of BusinessTurn budget state.

    Used in AttemptEvidenceSealed canonical payload. The digest is computed
    over the sorted, UTF-8, length-framed serialization of all fields.
    """

    consumed_model_steps: int
    consumed_tool_calls: int
    consumed_tokens: int
    started_at: float
    absolute_deadline: float
    has_usage_violation: bool
    digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "consumed_model_steps": self.consumed_model_steps,
            "consumed_tool_calls": self.consumed_tool_calls,
            "consumed_tokens": self.consumed_tokens,
            "started_at": self.started_at,
            "absolute_deadline": self.absolute_deadline,
            "has_usage_violation": self.has_usage_violation,
        }


class BusinessTurnBudget:
    """Cumulative budget for a single BusinessTurn.

    Budget is the unit, not Attempt. Provider retry, process recovery and
    manual retry all share the original budget. The budget is persisted at
    BusinessTurn creation time with ``started_at``, monotonic clock base,
    ``absolute_deadline``, cumulative counters and consumed receipts.
    """

    def __init__(
        self,
        *,
        role: str,
        max_model_steps: int,
        max_tool_calls: int,
        max_wall_seconds: int,
    ) -> None:
        self.role: str = role
        self.max_model_steps: int = max_model_steps
        self.max_tool_calls: int = max_tool_calls
        self.max_wall_seconds: int = max_wall_seconds

        self.started_at: float = time.monotonic()
        self.wall_started_at: float = time.monotonic()
        self.absolute_deadline: float = self.started_at + max_wall_seconds

        # Cumulative counters (cross-attempt)
        self._consumed_model_steps: int = 0
        self._consumed_tool_calls: int = 0
        self._consumed_tokens: int = 0
        self._has_usage_violation: bool = False

        # No-progress tracking
        self._no_progress_key: Optional[tuple[str, str]] = None
        self._no_progress_count: int = 0

    # -- factory ---------------------------------------------------------

    @classmethod
    def for_role(
        cls, role: str, *, max_wall_seconds: Optional[int] = None
    ) -> "BusinessTurnBudget":
        limits = DEFAULT_BUDGETS[role]
        wall = max_wall_seconds if max_wall_seconds is not None else limits.max_wall_seconds
        return cls(
            role=role,
            max_model_steps=limits.max_model_steps,
            max_tool_calls=limits.max_tool_calls,
            max_wall_seconds=wall,
        )

    # -- consumption -----------------------------------------------------

    def consume_model_step(self) -> None:
        self._consumed_model_steps += 1

    def consume_tool_call(self) -> None:
        self._consumed_tool_calls += 1

    def consume_usage(self, receipt: Optional[UsageReceipt]) -> None:
        if receipt is None:
            self._has_usage_violation = True
            raise ValueError("Missing usage receipt; cannot treat as 0")
        self._consumed_tokens += receipt.total

    def consume_tool_call_no_progress(
        self, tool_name: str, params_key: str
    ) -> None:
        key = (tool_name, params_key)
        if self._no_progress_key == key:
            self._no_progress_count += 1
        else:
            self._no_progress_key = key
            self._no_progress_count = 1
        self._consumed_tool_calls += 1

    def can_repeat_no_progress(
        self, tool_name: str, params_key: str
    ) -> bool:
        key = (tool_name, params_key)
        if self._no_progress_key != key:
            return True
        return self._no_progress_count < MAX_NO_PROGRESS_REPEAT

    def reset_no_progress(self) -> None:
        """Reset no-progress counter when a new artifact is produced."""
        self._no_progress_key = None
        self._no_progress_count = 0

    def start_new_attempt(self) -> None:
        """New Attempt does NOT reset consumed counters.

        Budget is cumulative across attempts.
        """
        pass  # Intentionally no-op - budget is per-BusinessTurn

    # -- queries ---------------------------------------------------------

    @property
    def consumed_model_steps(self) -> int:
        return self._consumed_model_steps

    @property
    def consumed_tool_calls(self) -> int:
        return self._consumed_tool_calls

    @property
    def consumed_tokens(self) -> int:
        return self._consumed_tokens

    @property
    def has_usage_violation(self) -> bool:
        return self._has_usage_violation

    def has_model_step_budget(self) -> bool:
        return self._consumed_model_steps < self.max_model_steps

    def has_tool_call_budget(self) -> bool:
        return self._consumed_tool_calls < self.max_tool_calls

    def has_wall_clock_budget(self) -> bool:
        return time.monotonic() < self.absolute_deadline

    def has_token_budget(self, max_tokens: Optional[int] = None) -> bool:
        if max_tokens is not None:
            return self._consumed_tokens < max_tokens
        return True  # No platform-level token limit; Case-level checked elsewhere

    def preflight_provider_request(self) -> bool:
        """Check before each provider request."""
        return (
            self.has_model_step_budget()
            and self.has_wall_clock_budget()
            and not self._has_usage_violation
        )

    def preflight_tool_call(self) -> bool:
        """Check before each tool call."""
        return (
            self.has_tool_call_budget()
            and self.has_wall_clock_budget()
            and not self._has_usage_violation
        )

    def preflight_broker_commit(self) -> bool:
        """Check before Broker commit."""
        return (
            self.has_wall_clock_budget()
            and not self._has_usage_violation
        )

    # -- snapshot --------------------------------------------------------

    def snapshot(self) -> BudgetSnapshot:
        d = self._canonical_dict()
        digest = _sha256_length_framed(d)
        return BudgetSnapshot(
            consumed_model_steps=self._consumed_model_steps,
            consumed_tool_calls=self._consumed_tool_calls,
            consumed_tokens=self._consumed_tokens,
            started_at=self.started_at,
            absolute_deadline=self.absolute_deadline,
            has_usage_violation=self._has_usage_violation,
            digest=digest,
        )

    def _canonical_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "max_model_steps": self.max_model_steps,
            "max_tool_calls": self.max_tool_calls,
            "max_wall_seconds": self.max_wall_seconds,
            "consumed_model_steps": self._consumed_model_steps,
            "consumed_tool_calls": self._consumed_tool_calls,
            "consumed_tokens": self._consumed_tokens,
            "started_at": self.started_at,
            "absolute_deadline": self.absolute_deadline,
            "has_usage_violation": self._has_usage_violation,
        }


# ---------------------------------------------------------------------------
# Terminal predicates
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TerminalPredicateResult:
    """Result of a terminal predicate check.

    ``predicate_digest`` is the SHA-256 over sorted, UTF-8, length-framed
    canonical fields. It is included in AttemptEvidenceSealed.
    """

    is_complete: bool
    mode: TerminalMode
    failure_reasons: list[str]
    predicate_digest: str


class TerminalCheck:
    """Terminal predicate checks for settled joint predicate.

    Two terminal modes:
    - Natural output (generation/review): stopReason=stop, no pending work
    - Supervisor proposal: stopReason=toolUse, single propose_supervisor_action,
      one success+terminate result, no LLM follow-up
    """

    @staticmethod
    def check_natural_output(
        *,
        exit_code: int,
        agent_settled_observed: bool,
        attempt_evidence_sealed: bool,
        last_stop_reason: str,
        has_pending_tool: bool,
        has_pending_retry: bool,
        has_pending_compaction: bool,
        has_pending_continuation: bool,
        budget_ok: bool,
    ) -> TerminalPredicateResult:
        reasons: list[str] = []

        if exit_code != 0:
            reasons.append("exit_code")
        if not agent_settled_observed:
            reasons.append("agent_settled_observed")
        if not attempt_evidence_sealed:
            reasons.append("attempt_evidence_sealed")
        if last_stop_reason != "stop":
            reasons.append("stop_reason")
        if has_pending_tool:
            reasons.append("pending_tool")
        if has_pending_retry:
            reasons.append("pending_retry")
        if has_pending_compaction:
            reasons.append("pending_compaction")
        if has_pending_continuation:
            reasons.append("pending_continuation")
        if not budget_ok:
            reasons.append("budget_exceeded")

        is_complete = len(reasons) == 0
        digest = _terminal_digest(
            mode=TerminalMode.NATURAL_OUTPUT,
            exit_code=exit_code,
            agent_settled_observed=agent_settled_observed,
            attempt_evidence_sealed=attempt_evidence_sealed,
            last_stop_reason=last_stop_reason,
            has_pending_tool=has_pending_tool,
            has_pending_retry=has_pending_retry,
            has_pending_compaction=has_pending_compaction,
            has_pending_continuation=has_pending_continuation,
            budget_ok=budget_ok,
        )
        return TerminalPredicateResult(
            is_complete=is_complete,
            mode=TerminalMode.NATURAL_OUTPUT,
            failure_reasons=reasons,
            predicate_digest=digest,
        )

    @staticmethod
    def check_supervisor_proposal(
        *,
        exit_code: int,
        agent_settled_observed: bool,
        attempt_evidence_sealed: bool,
        last_stop_reason: str,
        tool_calls: list[dict[str, Any]],
        tool_results: list[dict[str, Any]],
        has_llm_followup: bool,
        has_pending_tool: bool,
        has_pending_retry: bool,
        has_pending_compaction: bool,
        has_pending_continuation: bool,
        budget_ok: bool,
    ) -> TerminalPredicateResult:
        reasons: list[str] = []

        if exit_code != 0:
            reasons.append("exit_code")
        if not agent_settled_observed:
            reasons.append("agent_settled_observed")
        if not attempt_evidence_sealed:
            reasons.append("attempt_evidence_sealed")
        if last_stop_reason != "toolUse":
            reasons.append("stop_reason")

        # Check for exactly one propose_supervisor_action
        proposal_calls = [
            tc for tc in tool_calls
            if tc.get("name") == "propose_supervisor_action"
        ]
        non_proposal_calls = [
            tc for tc in tool_calls
            if tc.get("name") != "propose_supervisor_action"
        ]

        if len(proposal_calls) == 0:
            reasons.append("not_proposal_tool")
        elif len(proposal_calls) > 1:
            reasons.append("multiple_proposals")

        if non_proposal_calls:
            reasons.append("sibling_tool")

        # Check tool result: must be exactly one, success=True, terminate=True
        proposal_results = [
            tr for tr in tool_results
            if any(
                tc.get("tool_call_id") == tr.get("tool_call_id")
                and tc.get("name") == "propose_supervisor_action"
                for tc in tool_calls
            )
        ]
        if len(proposal_results) != 1:
            reasons.append("tool_result_count")
        else:
            r = proposal_results[0]
            if not r.get("success", False):
                reasons.append("tool_result_failed")
            if not r.get("terminate", False):
                reasons.append("terminate_not_true")

        if has_llm_followup:
            reasons.append("llm_followup")
        if has_pending_tool:
            reasons.append("pending_tool")
        if has_pending_retry:
            reasons.append("pending_retry")
        if has_pending_compaction:
            reasons.append("pending_compaction")
        if has_pending_continuation:
            reasons.append("pending_continuation")
        if not budget_ok:
            reasons.append("budget_exceeded")

        is_complete = len(reasons) == 0
        digest = _terminal_digest(
            mode=TerminalMode.SUPERVISOR_PROPOSAL,
            exit_code=exit_code,
            agent_settled_observed=agent_settled_observed,
            attempt_evidence_sealed=attempt_evidence_sealed,
            last_stop_reason=last_stop_reason,
            tool_calls=tool_calls,
            tool_results=tool_results,
            has_llm_followup=has_llm_followup,
            has_pending_tool=has_pending_tool,
            has_pending_retry=has_pending_retry,
            has_pending_compaction=has_pending_compaction,
            has_pending_continuation=has_pending_continuation,
            budget_ok=budget_ok,
        )
        return TerminalPredicateResult(
            is_complete=is_complete,
            mode=TerminalMode.SUPERVISOR_PROPOSAL,
            failure_reasons=reasons,
            predicate_digest=digest,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sha256_length_framed(d: dict[str, Any]) -> str:
    """SHA-256 over sorted keys, UTF-8, length-framed serialization.

    Each field is encoded as: ``len(key_utf8) + ":" + key_utf8 +
    len(val_utf8) + ":" + val_utf8``.
    """
    parts: list[str] = []
    for key in sorted(d.keys()):
        val = d[key]
        if isinstance(val, (dict, list)):
            val_str = json.dumps(val, sort_keys=True, ensure_ascii=False)
        elif isinstance(val, bool):
            val_str = "true" if val else "false"
        elif val is None:
            val_str = "null"
        else:
            val_str = str(val)
        key_bytes = key.encode("utf-8")
        val_bytes = val_str.encode("utf-8")
        parts.append(
            f"{len(key_bytes)}:{key_bytes.decode()}"
            f"{len(val_bytes)}:{val_bytes.decode()}"
        )
    framed = "".join(parts).encode("utf-8")
    return hashlib.sha256(framed).hexdigest()


def _terminal_digest(**kwargs: Any) -> str:
    """Compute terminal predicate digest from keyword arguments."""
    mode = kwargs.pop("mode")
    d: dict[str, Any] = {"mode": mode.value if isinstance(mode, TerminalMode) else str(mode)}
    for k, v in kwargs.items():
        if isinstance(v, (dict, list)):
            d[k] = json.dumps(v, sort_keys=True, ensure_ascii=False)
        elif isinstance(v, bool):
            d[k] = v
        elif v is None:
            d[k] = "null"
        else:
            d[k] = v
    return _sha256_length_framed(d)
