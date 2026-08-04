"""Atomic action-commit + dispatch outbox (design §6.8).

Implements the "原子动作提交与调度 Outbox" described in
``docs/superpowers/specs/2026-07-30-supervisor-semantic-adjudication-design.md``
section 6.8:

* ``commit_decision`` atomically records a supervisor decision together with
  exactly one committed dispatch command. The Case stays ``running`` with a
  *pending* phase; ``delivered`` can never be produced by this transaction.
* ``dispatch_effect`` is the only transaction that may execute the pending
  effect (and, for ``deliver``, produce ``delivered``). It validates phase,
  state version, Case liveness and command integrity, and is idempotent by
  ``command_id`` (lost-ACK replay returns the original receipt).
* ``ack_command`` / ``obsolete_command`` / ``reject_command`` are append-only
  terminal transitions; they never rewrite the command record and never
  revive a terminal command.
* All state is rebuilt from the append-only JSONL journal on restart, so a
  crash between effect-commit and ACK still leaves the command replayable.

``command_id`` is the SHA-256 over a LENGTH-FRAMED encoding of
``(case_id, source_proposal_id, action_name, canonical_args_digest)``
(design §6.8.5): each component is prefixed with its byte length so shifted
boundaries cannot collide under naive concatenation. The proposal-id slot is
the committed proposal's identity (``proposal.proposal_id``), which commit
cross-validation binds to ``decision.source_proposal_id`` (directly, or via a
source proposal already known to the outbox).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

from app.state import CaseStatus

__all__ = [
    "ACTION_PENDING_PHASE",
    "ACTION_RUNNING_PHASE",
    "TERMINAL_CASE_STATUSES",
    "CommandStatus",
    "DispatchOutboxError",
    "SupervisorDecision",
    "DispatchCommand",
    "DispatchOutbox",
    "canonical_args_digest",
    "compute_command_id",
]


# ---------------------------------------------------------------------------
# Fixed phase table (design §6.8). The outbox keeps the high-level Case status
# == running while a command is pending; only a delivery *effect* transaction
# may produce `delivered`.
# ---------------------------------------------------------------------------
ACTION_PENDING_PHASE: dict[str, str] = {
    "generate": "generator_dispatch_pending",
    "review": "review_dispatch_pending",
    "gate": "gate_pending",
    "repair": "repair_dispatch_pending",
    "deliver": "delivery_pending",
}

ACTION_RUNNING_PHASE: dict[str, str] = {
    "generate": "generator_running",
    "review": "review_running",
    "gate": "gates_running",
    "repair": "generator_running",
    "deliver": "delivered",
}

TERMINAL_CASE_STATUSES: frozenset[CaseStatus] = frozenset(
    {
        CaseStatus.DELIVERED,
        CaseStatus.EVALUATION_COMPLETE,
        CaseStatus.QUARANTINED,
        CaseStatus.CANCELLED,
        CaseStatus.FAILED,
    }
)
_TERMINAL_CASE_STATUS_VALUES: frozenset[str] = frozenset(
    status.value for status in TERMINAL_CASE_STATUSES
)

_DELIVER_ACTION = "deliver"
_JOURNAL_NAME = "dispatch_outbox.jsonl"


class CommandStatus(str, Enum):
    COMMITTED = "committed"
    ACKED = "acked"
    OBSOLETED = "obsoleted"
    REJECTED = "rejected"


class DispatchOutboxError(Exception):
    """Raised when a dispatch-outbox transaction violates its contract."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Deterministic, collision-resistant command identity (design §6.8.5)
# ---------------------------------------------------------------------------
def canonical_args_digest(action_arguments: Mapping[str, Any] | None) -> str:
    """SHA-256 hex digest of the canonical JSON form of the arguments."""
    blob = json.dumps(
        dict(action_arguments or {}),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _length_framed(*parts: str | bytes) -> bytes:
    """Encode each part as ``<byte-length>:<content>``.

    Length framing makes component boundaries unambiguous so that, e.g.,
    ``("prop", "1gen")`` and ``("prop1", "gen")`` can never hash identically
    the way bare concatenation would allow (design §6.8.5).
    """
    chunks: list[bytes] = []
    for part in parts:
        raw = part.encode("utf-8") if isinstance(part, str) else bytes(part)
        chunks.append(str(len(raw)).encode("ascii") + b":" + raw)
    return b"".join(chunks)


def compute_command_id(
    case_id: str,
    proposal_id: str,
    action_name: str,
    canonical_args: Mapping[str, Any] | None,
) -> str:
    """Deterministic SHA-256 command_id over the length-framed identity tuple
    ``(case_id, source_proposal_id, action_name, canonical_args_digest)``.

    The proposal-id slot carries the committed proposal's identity; commit
    cross-validation guarantees it agrees with ``decision.source_proposal_id``.
    """
    framed = _length_framed(
        case_id,
        proposal_id,
        action_name,
        canonical_args_digest(canonical_args),
    )
    return hashlib.sha256(framed).hexdigest()


# ---------------------------------------------------------------------------
# Contract dataclasses
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SupervisorDecision:
    """The supervisor's adjudication result (design §5.6), as consumed by
    the outbox commit transaction."""

    decision_id: str
    supervisor_turn_id: str
    phase: str
    public_rationale: str
    action_name: str
    action_arguments: dict[str, Any]
    referenced_artifact_ids: tuple[str, ...]
    validation_result: dict[str, Any]
    source_proposal_id: str


@dataclass(frozen=True)
class DispatchCommand:
    """One committed dispatch command in the outbox.

    Immutable: lifecycle transitions (acked/obsoleted/rejected) are recorded
    as separate append-only journal events; the stored record is replaced in
    memory with a copy carrying the new status, never rewritten on disk.
    """

    command_id: str
    case_id: str
    action: str
    canonical_args: dict[str, Any]
    payload_digest: str
    target_effect_type: str
    source_case_state_version: int
    committed_pending_state_version: int
    source_proposal_id: str
    decision_id: str
    status: CommandStatus = CommandStatus.COMMITTED


# ---------------------------------------------------------------------------
# The outbox
# ---------------------------------------------------------------------------
class DispatchOutbox:
    """Per-Case atomic commit + dispatch outbox backed by an append-only
    JSONL journal under ``case_dir``."""

    def __init__(self, case_dir: str | Path, case_id: str) -> None:
        self._case_dir = Path(case_dir)
        self._case_id = case_id
        self._journal_path = self._case_dir / _JOURNAL_NAME
        self._commands: dict[str, DispatchCommand] = {}
        self._commit_order: list[str] = []
        self._effect_receipts: dict[str, dict[str, Any]] = {}
        self._known_proposal_ids: set[str] = set()
        self._delivered = False
        self._rebuild_from_journal()

    # -- public API ---------------------------------------------------------
    def commit_decision(
        self,
        decision: SupervisorDecision,
        proposal: Any,
        case_state_version: int,
    ) -> DispatchCommand:
        """Atomically commit a supervisor decision + one dispatch command.

        The Case stays ``running`` (pending phase); this transaction never
        produces ``delivered`` and never writes ``dispatch_effect_committed``.
        """
        self._validate_decision_proposal(decision, proposal)

        action = decision.action_name
        canonical_args = dict(decision.action_arguments or {})
        proposal_id = str(getattr(proposal, "proposal_id", ""))
        command_id = compute_command_id(
            self._case_id,
            proposal_id,
            action,
            canonical_args,
        )
        existing = self._commands.get(command_id)
        if existing is not None:
            # Idempotent commit: same identity tuple -> same command.
            return existing

        source_version = int(case_state_version)
        command = DispatchCommand(
            command_id=command_id,
            case_id=self._case_id,
            action=action,
            canonical_args=canonical_args,
            payload_digest=str(getattr(proposal, "payload_digest", "") or ""),
            target_effect_type=self._pending_phase_for(action),
            source_case_state_version=source_version,
            committed_pending_state_version=source_version + 1,
            source_proposal_id=decision.source_proposal_id,
            decision_id=decision.decision_id,
            status=CommandStatus.COMMITTED,
        )

        # Commit transaction: decision record first, then the command record.
        # Validation happened above, so nothing is appended on a bad input.
        self._append_event(
            {
                "event_type": "supervisor_action_committed",
                "case_id": self._case_id,
                "command_id": command_id,
                "decision_id": decision.decision_id,
                "supervisor_turn_id": decision.supervisor_turn_id,
                "phase": decision.phase,
                "public_rationale": decision.public_rationale,
                "action_name": action,
                "action_arguments": canonical_args,
                "referenced_artifact_ids": list(decision.referenced_artifact_ids or ()),
                "validation_result": decision.validation_result,
                "source_proposal_id": decision.source_proposal_id,
                "proposal_id": proposal_id,
                "case_state_version": source_version,
            }
        )
        self._append_event(
            {
                "event_type": "dispatch_command_committed",
                "case_id": self._case_id,
                "command_id": command_id,
                "action": action,
                "canonical_args": canonical_args,
                "payload_digest": command.payload_digest,
                "target_effect_type": command.target_effect_type,
                "source_case_state_version": command.source_case_state_version,
                "committed_pending_state_version": command.committed_pending_state_version,
                "source_proposal_id": command.source_proposal_id,
                "proposal_id": proposal_id,
                "decision_id": command.decision_id,
            }
        )
        self._commands[command_id] = command
        self._commit_order.append(command_id)
        self._known_proposal_ids.add(proposal_id)
        self._known_proposal_ids.add(decision.source_proposal_id)
        return command

    def dispatch_effect(
        self,
        command_id: str,
        *,
        case_status: CaseStatus | str,
        case_phase: str,
        state_version: int,
    ) -> dict[str, Any]:
        """Execute the pending effect for ``command_id`` (idempotent).

        Guards: command exists, record integrity intact, command still
        executable, Case not terminal, phase == the command's expected
        pending phase, and state_version == the committed pending version.
        Replaying an already-committed effect returns the original receipt
        without appending a duplicate event (lost-ACK replay safe).
        """
        command = self._commands.get(command_id)
        if command is None:
            raise DispatchOutboxError(f"unknown dispatch command: {command_id}")

        stored_receipt = self._effect_receipts.get(command_id)
        if stored_receipt is not None:
            return dict(stored_receipt)

        if command.status is not CommandStatus.COMMITTED:
            raise DispatchOutboxError(
                f"command {command_id} is terminal ({command.status.value}); "
                "its effect must not be dispatched"
            )

        status_value = getattr(case_status, "value", case_status)
        if status_value in _TERMINAL_CASE_STATUS_VALUES:
            raise DispatchOutboxError(
                f"case is in terminal status {status_value!r}; "
                f"refusing to dispatch {command_id}"
            )

        expected_phase = self._pending_phase_for(command.action)
        if case_phase != expected_phase:
            raise DispatchOutboxError(
                f"case phase mismatch for {command_id}: "
                f"expected {expected_phase!r}, got {case_phase!r}"
            )

        if int(state_version) != command.committed_pending_state_version:
            raise DispatchOutboxError(
                f"state version drift for {command_id}: expected "
                f"{command.committed_pending_state_version}, got {state_version}"
            )

        receipt = {
            "command_id": command_id,
            "effect_id": "eff-" + command_id[:16],
            "effect_type": command.target_effect_type,
            "target_phase": ACTION_RUNNING_PHASE.get(
                command.action, f"{command.action}_running"
            ),
            "status": "dispatched",
        }
        self._append_event(
            {
                "event_type": "dispatch_effect_committed",
                "case_id": self._case_id,
                "command_id": command_id,
                "case_state_version": command.committed_pending_state_version,
                "receipt": receipt,
            }
        )
        self._effect_receipts[command_id] = receipt
        if command.action == _DELIVER_ACTION:
            # `delivered` may only be produced here — by the delivery effect
            # transaction — never by commit_decision.
            self._delivered = True
        return dict(receipt)

    def ack_command(self, command_id: str) -> None:
        """Append-only ACK. Idempotent; never rewrites the command record."""
        self._close_command(command_id, CommandStatus.ACKED, "dispatch_command_acked")

    def obsolete_command(self, command_id: str, reason: str) -> None:
        """Mark a command obsoleted (e.g. case cancelled / state drift)."""
        self._close_command(
            command_id, CommandStatus.OBSOLETED, "dispatch_command_obsoleted", reason
        )

    def reject_command(self, command_id: str, reason: str) -> None:
        """Permanently reject a command so the Case never stays stuck pending."""
        self._close_command(
            command_id, CommandStatus.REJECTED, "dispatch_command_rejected", reason
        )

    def get_pending_commands(self) -> list[DispatchCommand]:
        """Committed commands that are not yet acked/obsoleted/rejected,
        in commit order."""
        return [
            self._commands[command_id]
            for command_id in self._commit_order
            if self._commands[command_id].status is CommandStatus.COMMITTED
        ]

    def is_delivered(self) -> bool:
        """True only after a delivery *effect* transaction has committed."""
        return self._delivered

    # -- internals ----------------------------------------------------------
    @staticmethod
    def _pending_phase_for(action: str) -> str:
        return ACTION_PENDING_PHASE.get(action, f"{action}_dispatch_pending")

    def _validate_decision_proposal(
        self, decision: SupervisorDecision, proposal: Any
    ) -> None:
        proposal_id = getattr(proposal, "proposal_id", None)
        proposal_action = getattr(proposal, "action_name", None)
        if proposal_action != decision.action_name:
            raise DispatchOutboxError(
                "action mismatch: proposal action "
                f"{proposal_action!r} != decision action {decision.action_name!r}"
            )
        proposal_case = getattr(proposal, "case_id", self._case_id)
        if proposal_case != self._case_id:
            raise DispatchOutboxError(
                f"case mismatch: proposal case {proposal_case!r} != "
                f"outbox case {self._case_id!r}"
            )
        proposal_args = getattr(proposal, "action_arguments", None)
        if proposal_args != decision.action_arguments:
            raise DispatchOutboxError(
                "action_arguments differ between proposal and decision"
            )
        if proposal_id != decision.source_proposal_id:
            # The supplied proposal is not the decision's source proposal
            # itself; that source must already be known to this outbox from
            # an earlier commit. Otherwise the decision/proposal lineage is
            # broken and the commit is refused atomically.
            if decision.source_proposal_id not in self._known_proposal_ids:
                raise DispatchOutboxError(
                    "proposal/decision mismatch: proposal_id "
                    f"{proposal_id!r} != source_proposal_id "
                    f"{decision.source_proposal_id!r}, and the source "
                    "proposal was never committed to this outbox"
                )

    def _close_command(
        self,
        command_id: str,
        status: CommandStatus,
        event_type: str,
        reason: str | None = None,
    ) -> None:
        command = self._commands.get(command_id)
        if command is None:
            raise DispatchOutboxError(f"unknown dispatch command: {command_id}")
        if command.status is not CommandStatus.COMMITTED:
            # Idempotent: a terminal command is never revived, and no
            # duplicate terminal event is appended.
            return
        event: dict[str, Any] = {
            "event_type": event_type,
            "case_id": self._case_id,
            "command_id": command_id,
        }
        if reason is not None:
            event["reason"] = reason
        self._append_event(event)
        self._commands[command_id] = dataclasses.replace(command, status=status)

    # -- journal ------------------------------------------------------------
    def _append_event(self, event: Mapping[str, Any]) -> None:
        record = dict(event)
        record.setdefault("created_at", _utc_now())
        line = json.dumps(record, sort_keys=True, ensure_ascii=False)
        self._journal_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._journal_path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _rebuild_from_journal(self) -> None:
        if not self._journal_path.exists():
            return
        try:
            text = self._journal_path.read_text(encoding="utf-8")
        except OSError:
            return
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                # Torn write from a crash: ignore the partial tail.
                continue
            if not isinstance(event, dict):
                continue
            event_type = event.get("event_type")
            if event_type == "dispatch_command_committed":
                self._replay_command_committed(event)
            elif event_type == "dispatch_effect_committed":
                self._replay_effect_committed(event)
            elif event_type == "dispatch_command_acked":
                self._replay_terminal(event, CommandStatus.ACKED)
            elif event_type == "dispatch_command_obsoleted":
                self._replay_terminal(event, CommandStatus.OBSOLETED)
            elif event_type == "dispatch_command_rejected":
                self._replay_terminal(event, CommandStatus.REJECTED)
            # supervisor_action_committed is informational for rebuild; the
            # command record is reconstructed from dispatch_command_committed.

    def _replay_command_committed(self, event: Mapping[str, Any]) -> None:
        try:
            command_id = str(event["command_id"])
            action = str(event["action"])
            canonical_args = dict(event["canonical_args"])
            source_proposal_id = str(event["source_proposal_id"])
            source_version = int(event["source_case_state_version"])
            pending_version = int(event["committed_pending_state_version"])
        except (KeyError, TypeError, ValueError):
            return
        case_id = str(event.get("case_id", self._case_id))
        # Integrity check (design §6.8): the stored command_id must be
        # consistent with the stored payload; a tampered/corrupted record is
        # refused, never trusted.
        if (
            compute_command_id(case_id, source_proposal_id, action, canonical_args)
            != command_id
        ):
            return
        command = DispatchCommand(
            command_id=command_id,
            case_id=case_id,
            action=action,
            canonical_args=canonical_args,
            payload_digest=str(event.get("payload_digest", "") or ""),
            target_effect_type=str(
                event.get("target_effect_type") or self._pending_phase_for(action)
            ),
            source_case_state_version=source_version,
            committed_pending_state_version=pending_version,
            source_proposal_id=source_proposal_id,
            decision_id=str(event.get("decision_id", "") or ""),
            status=CommandStatus.COMMITTED,
        )
        if command_id not in self._commands:
            self._commit_order.append(command_id)
        self._commands[command_id] = command

    def _replay_effect_committed(self, event: Mapping[str, Any]) -> None:
        command_id = event.get("command_id")
        receipt = event.get("receipt")
        if not isinstance(command_id, str) or not isinstance(receipt, dict):
            return
        self._effect_receipts[command_id] = receipt
        command = self._commands.get(command_id)
        if command is not None and command.action == _DELIVER_ACTION:
            self._delivered = True

    def _replay_terminal(self, event: Mapping[str, Any], status: CommandStatus) -> None:
        command_id = event.get("command_id")
        command = self._commands.get(command_id) if isinstance(command_id, str) else None
        if command is not None and command.status is CommandStatus.COMMITTED:
            self._commands[command_id] = dataclasses.replace(command, status=status)
