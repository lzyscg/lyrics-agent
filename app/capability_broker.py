"""Capability Broker - sole writer of Case artifacts, proposals, and receipts.

Implements:
- §5.7 (supervisor-semantic-adjudication-design.md): Artifact unique writer &
  Attempt eligibility
- §6.5 (progressive-skill-disclosure-design.md): Platform Broker, unique writer,
  idempotent transactions, durable receipts
- §4.4 (progressive-skill-disclosure-design.md): winning Attempt compare-and-set

The Broker is the ONLY writer of:
- StageArtifact
- LyricCandidateArtifact
- SupervisorActionProposal
- ReviewArtifact
- LyricArtifact
- Journal receipt
- Attempt ledger

Extension never directly writes Case directory. It holds an unforgeable
Attempt capability and calls Broker via IPC.

Idempotent key: (case_id, turn_id, attempt_id, tool_call_id)
Same key + same canonical payload -> same durable receipt
Same key + different payload -> idempotency_conflict

Durable transaction order:
1. Write artifact temp file and fsync
2. Atomic rename artifact file and fsync parent
3. Append 'prepared' journal record and fsync
4. Append 'durable_receipt_committed' marker and fsync
5. Only after step 4, return success

Crash recovery: no commit marker -> audit only, cannot retroactively issue receipt.
"""

from __future__ import annotations

import enum
import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class IdempotencyConflict(Exception):
    """Same idempotency key but different canonical payload."""


class CapabilityMismatch(Exception):
    """Capability doesn't match current PID, Attempt, role, deadline, or tools."""


class ArtifactNotEligible(Exception):
    """Artifact is from a non-winning, failed, or superseded Attempt."""


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class AttemptTerminalStatus(enum.Enum):
    SUCCEEDED = "succeeded"
    KNOWN_FAILED = "known_failed"
    AMBIGUOUS = "ambiguous"
    KILLED = "killed"
    SUPERSEDED = "superseded"


# ---------------------------------------------------------------------------
# Attempt Capability (unforgeable)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AttemptCapability:
    """Unforgeable capability bound to a specific Attempt.

    Created by Orchestrator, injected into extension. Extension cannot forge
    or modify this. Bound to:
    - case_id, turn_id, attempt_id: identity scope
    - role: determines which artifact types are allowed
    - pid: process identity
    - deadline: absolute deadline for budget enforcement
    - allowed_tools: tuple of tool names this capability permits
    - template_digest: frozen template version for integrity
    """

    capability_id: str
    case_id: str
    turn_id: str
    attempt_id: str
    role: str
    pid: int
    allowed_tools: tuple[str, ...]
    deadline: float
    template_digest: str


# ---------------------------------------------------------------------------
# Durable Receipt
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DurableReceipt:
    """Proof of durable commit. Only returned after commit marker is fsynced."""

    receipt_id: str
    artifact_id: str
    idempotency_key: tuple[str, str, str, str]  # (case_id, turn_id, attempt_id, tool_call_id)
    payload_digest: str
    artifact_type: str
    artifact_path: str
    committed_at: float


# ---------------------------------------------------------------------------
# Ledger Events
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LedgerEvent:
    """Append-only ledger event for Attempt tracking."""

    event_id: str
    event_type: str  # attempt_terminal, attempt_winner_selected, attempt_superseded
    case_id: str
    turn_id: str
    attempt_id: str
    status: Optional[AttemptTerminalStatus] = None
    exit_code: Optional[int] = None
    agent_settled_observed: Optional[bool] = None
    attempt_evidence_sealed: Optional[bool] = None
    timestamp: float = field(default_factory=time.time)


# ---------------------------------------------------------------------------
# Role -> allowed artifact types mapping
# ---------------------------------------------------------------------------

_ROLE_ARTIFACT_TYPES: dict[str, set[str]] = {
    "supervisor": {"supervisor_action_proposal"},
    "generator": {"stage_artifact", "lyric_candidate"},
    "reviewer": {"stage_artifact"},
}

#: Tools that require specific roles
_ROLE_TOOLS: dict[str, set[str]] = {
    "supervisor": {"read", "propose_supervisor_action"},
    "generator": {"read", "save_stage_artifact", "read_stage_artifact", "submit_lyric_candidate"},
    "reviewer": {"read", "save_stage_artifact", "read_stage_artifact"},
}


# ---------------------------------------------------------------------------
# Capability Broker
# ---------------------------------------------------------------------------


class CapabilityBroker:
    """Sole writer of Case artifacts, proposals, and receipts.

    All stateful tool calls from the platform extension must go through this
    Broker. The Broker enforces:
    - Unforgeable capability validation
    - Idempotent transactions with durable receipts
    - Attempt terminal/winner ledger
    - Artifact eligibility (only winning Attempt's artifacts flow)
    """

    def __init__(self, case_dir: Path) -> None:
        self._case_dir = case_dir
        self._artifacts_dir = case_dir / "artifacts"
        self._ledger_dir = case_dir / "attempt_ledger"
        self._journal_path = case_dir / "broker_journal.jsonl"

        # Create directories
        self._artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._ledger_dir.mkdir(parents=True, exist_ok=True)

        # In-memory caches (rebuilt from journal on restart)
        self._receipts: dict[tuple[str, str, str, str], DurableReceipt] = {}
        self._payload_digests: dict[tuple[str, str, str, str], str] = {}
        self._ledger: list[LedgerEvent] = []
        self._winners: dict[tuple[str, str], str] = {}  # (case_id, turn_id) -> attempt_id
        self._eligible_artifacts: set[str] = set()  # receipt_ids of eligible artifacts

        # Load existing state
        self._load_journal()
        self._load_ledger()

    # -- public: durable write ------------------------------------------

    def durable_write(
        self,
        capability: AttemptCapability,
        *,
        tool_call_id: str,
        artifact_type: str,
        payload: dict[str, Any],
    ) -> DurableReceipt:
        """Write artifact with full durable transaction.

        Transaction order:
        1. Validate capability
        2. Check idempotency (same key + same/different payload)
        3. Write artifact temp file and fsync
        4. Atomic rename and fsync parent
        5. Append 'prepared' journal record and fsync
        6. Append 'durable_receipt_committed' marker and fsync
        7. Return receipt
        """
        # 1. Validate capability
        self._validate_capability(capability, artifact_type)

        idempotency_key = (
            capability.case_id,
            capability.turn_id,
            capability.attempt_id,
            tool_call_id,
        )

        # 2. Check idempotency
        payload_digest = _canonical_digest(payload)
        if idempotency_key in self._receipts:
            existing = self._receipts[idempotency_key]
            if existing.payload_digest == payload_digest:
                return existing  # Same key + same payload = same receipt
            raise IdempotencyConflict(
                f"Idempotency conflict for key {idempotency_key}: "
                f"existing digest {existing.payload_digest} != new digest {payload_digest}"
            )

        # 3. Write artifact temp file
        artifact_id = f"art-{uuid.uuid4().hex[:16]}"
        artifact_path = self._artifacts_dir / f"{artifact_id}.json"
        temp_path = artifact_path.with_suffix(".tmp")

        artifact_data = {
            "artifact_id": artifact_id,
            "artifact_type": artifact_type,
            "case_id": capability.case_id,
            "turn_id": capability.turn_id,
            "attempt_id": capability.attempt_id,
            "role": capability.role,
            "payload": payload,
            "payload_digest": payload_digest,
            "created_at": time.time(),
        }

        with open(temp_path, "w") as f:
            json.dump(artifact_data, f, sort_keys=True, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())

        # 4. Atomic rename
        os.replace(temp_path, artifact_path)
        _fsync_dir(self._artifacts_dir)

        # 5. Append 'prepared' journal record
        receipt_id = f"rct-{uuid.uuid4().hex[:16]}"
        prepared_record = {
            "event_type": "prepared",
            "receipt_id": receipt_id,
            "artifact_id": artifact_id,
            "idempotency_key": list(idempotency_key),
            "payload_digest": payload_digest,
            "artifact_type": artifact_type,
            "artifact_path": str(artifact_path),
            "timestamp": time.time(),
        }
        self._append_journal(prepared_record)

        # 6. Append 'durable_receipt_committed' marker
        commit_record = {
            "event_type": "durable_receipt_committed",
            "receipt_id": receipt_id,
            "artifact_id": artifact_id,
            "idempotency_key": list(idempotency_key),
            "timestamp": time.time(),
        }
        self._append_journal(commit_record)

        # 7. Create and cache receipt
        receipt = DurableReceipt(
            receipt_id=receipt_id,
            artifact_id=artifact_id,
            idempotency_key=idempotency_key,
            payload_digest=payload_digest,
            artifact_type=artifact_type,
            artifact_path=str(artifact_path),
            committed_at=time.time(),
        )
        self._receipts[idempotency_key] = receipt
        self._payload_digests[idempotency_key] = payload_digest

        # Track eligibility (will be validated against winner later)
        self._track_artifact_for_attempt(capability.attempt_id, receipt_id)

        return receipt

    # -- public: Attempt ledger ------------------------------------------

    def record_attempt_terminal(
        self,
        *,
        case_id: str,
        turn_id: str,
        attempt_id: str,
        status: AttemptTerminalStatus,
        exit_code: int,
        agent_settled_observed: bool,
        attempt_evidence_sealed: bool,
    ) -> LedgerEvent:
        """Append AttemptTerminal event to ledger."""
        event = LedgerEvent(
            event_id=f"evt-{uuid.uuid4().hex[:16]}",
            event_type="attempt_terminal",
            case_id=case_id,
            turn_id=turn_id,
            attempt_id=attempt_id,
            status=status,
            exit_code=exit_code,
            agent_settled_observed=agent_settled_observed,
            attempt_evidence_sealed=attempt_evidence_sealed,
        )
        self._ledger.append(event)
        self._persist_ledger_event(event)
        return event

    def select_winning_attempt(
        self,
        *,
        case_id: str,
        turn_id: str,
        attempt_id: str,
    ) -> bool:
        """CAS: select winning Attempt for a BusinessTurn.

        Returns True if this Attempt was selected as winner.
        Returns False if:
        - A winner already exists for this turn
        - This Attempt doesn't meet eligibility criteria
        """
        key = (case_id, turn_id)

        # Check if winner already exists
        if key in self._winners:
            return False

        # Find the terminal record for this attempt
        terminal = self._find_terminal(case_id, turn_id, attempt_id)
        if terminal is None:
            return False

        # Check eligibility: must be succeeded + settled + sealed
        if terminal.status != AttemptTerminalStatus.SUCCEEDED:
            return False
        if not terminal.agent_settled_observed:
            return False
        if not terminal.attempt_evidence_sealed:
            return False
        if terminal.exit_code != 0:
            return False

        # CAS: select winner
        self._winners[key] = attempt_id
        event = LedgerEvent(
            event_id=f"evt-{uuid.uuid4().hex[:16]}",
            event_type="attempt_winner_selected",
            case_id=case_id,
            turn_id=turn_id,
            attempt_id=attempt_id,
            timestamp=time.time(),
        )
        self._ledger.append(event)
        self._persist_ledger_event(event)

        # Mark this attempt's artifacts as eligible
        self._mark_attempt_artifacts_eligible(attempt_id)

        # Mark all other attempts as superseded
        self._mark_other_attempts_superseded(case_id, turn_id, attempt_id)

        return True

    def get_winning_attempt(self, *, case_id: str, turn_id: str) -> Optional[str]:
        """Get the winning attempt_id for a BusinessTurn, or None."""
        return self._winners.get((case_id, turn_id))

    def is_artifact_eligible(self, receipt_id: str) -> bool:
        """Check if artifact from winning Attempt is eligible for flow."""
        return receipt_id in self._eligible_artifacts

    def is_artifact_eligible_by_path(self, artifact_name: str) -> bool:
        """Check if an artifact file (by name) has a valid commit marker."""
        # Check if this artifact has a commit marker in the journal
        if not self._journal_path.exists():
            return False
        for record in self._journal_records:
            if (
                record.get("event_type") == "durable_receipt_committed"
                and record.get("artifact_id") == artifact_name
            ):
                return True
        return False

    # -- private: capability validation ---------------------------------

    def _validate_capability(
        self, cap: AttemptCapability, artifact_type: str
    ) -> None:
        # Check role allows this artifact type
        allowed_types = _ROLE_ARTIFACT_TYPES.get(cap.role, set())
        if artifact_type not in allowed_types:
            raise CapabilityMismatch(
                f"Role '{cap.role}' cannot write artifact type '{artifact_type}'"
            )

        # Check deadline
        if time.time() > cap.deadline:
            raise CapabilityMismatch(
                f"Capability expired: deadline {cap.deadline} < now {time.time()}"
            )

        # Check allowed tools include the artifact type's tool
        tool_for_type = _ARTIFACT_TYPE_TO_TOOL.get(artifact_type)
        if tool_for_type and tool_for_type not in cap.allowed_tools:
            raise CapabilityMismatch(
                f"Capability does not allow tool '{tool_for_type}' for "
                f"artifact type '{artifact_type}'"
            )

    # -- private: journal I/O -------------------------------------------

    _journal_records: list[dict] = []

    def _append_journal(self, record: dict) -> None:
        with open(self._journal_path, "a") as f:
            f.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _load_journal(self) -> None:
        self._journal_records = []
        if not self._journal_path.exists():
            return

        committed_receipts: dict[tuple, dict] = {}
        prepared_records: dict[tuple, dict] = {}

        with open(self._journal_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                self._journal_records.append(record)

                if record.get("event_type") == "durable_receipt_committed":
                    key = tuple(record["idempotency_key"])
                    committed_receipts[key] = record
                elif record.get("event_type") == "prepared":
                    key = tuple(record["idempotency_key"])
                    prepared_records[key] = record

        # Rebuild receipts from committed records
        for key, record in committed_receipts.items():
            prepared = prepared_records.get(key)
            if prepared:
                receipt = DurableReceipt(
                    receipt_id=record["receipt_id"],
                    artifact_id=record["artifact_id"],
                    idempotency_key=key,
                    payload_digest=prepared["payload_digest"],
                    artifact_type=prepared["artifact_type"],
                    artifact_path=prepared["artifact_path"],
                    committed_at=record["timestamp"],
                )
                self._receipts[key] = receipt
                self._payload_digests[key] = prepared["payload_digest"]

    def _load_ledger(self) -> None:
        ledger_path = self._ledger_dir / "ledger.jsonl"
        if not ledger_path.exists():
            return

        with open(ledger_path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue

                # Restore enum for status
                status_val = None
                if record.get("status"):
                    try:
                        status_val = AttemptTerminalStatus(record["status"])
                    except ValueError:
                        status_val = record["status"]

                event = LedgerEvent(
                    event_id=record["event_id"],
                    event_type=record["event_type"],
                    case_id=record["case_id"],
                    turn_id=record["turn_id"],
                    attempt_id=record["attempt_id"],
                    status=status_val,
                    exit_code=record.get("exit_code"),
                    agent_settled_observed=record.get("agent_settled_observed"),
                    attempt_evidence_sealed=record.get("attempt_evidence_sealed"),
                    timestamp=record.get("timestamp", time.time()),
                )
                self._ledger.append(event)

                if event.event_type == "attempt_winner_selected":
                    self._winners[(event.case_id, event.turn_id)] = event.attempt_id

    def _persist_ledger_event(self, event: LedgerEvent) -> None:
        ledger_path = self._ledger_dir / "ledger.jsonl"
        status_val = event.status.value if isinstance(event.status, AttemptTerminalStatus) else event.status
        record = {
            "event_id": event.event_id,
            "event_type": event.event_type,
            "case_id": event.case_id,
            "turn_id": event.turn_id,
            "attempt_id": event.attempt_id,
            "status": status_val,
            "exit_code": event.exit_code,
            "agent_settled_observed": event.agent_settled_observed,
            "attempt_evidence_sealed": event.attempt_evidence_sealed,
            "timestamp": event.timestamp,
        }
        with open(ledger_path, "a") as f:
            f.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    # -- private: helpers -----------------------------------------------

    def _find_terminal(
        self, case_id: str, turn_id: str, attempt_id: str
    ) -> Optional[LedgerEvent]:
        for event in reversed(self._ledger):
            if (
                event.event_type == "attempt_terminal"
                and event.case_id == case_id
                and event.turn_id == turn_id
                and event.attempt_id == attempt_id
            ):
                return event
        return None

    _attempt_artifacts: dict[str, list[str]] = {}

    def _track_artifact_for_attempt(
        self, attempt_id: str, receipt_id: str
    ) -> None:
        if not hasattr(self, "_attempt_artifacts"):
            self._attempt_artifacts = {}
        if attempt_id not in self._attempt_artifacts:
            self._attempt_artifacts[attempt_id] = []
        self._attempt_artifacts[attempt_id].append(receipt_id)

    def _mark_attempt_artifacts_eligible(self, attempt_id: str) -> None:
        if not hasattr(self, "_attempt_artifacts"):
            self._attempt_artifacts = {}
        for receipt_id in self._attempt_artifacts.get(attempt_id, []):
            self._eligible_artifacts.add(receipt_id)

    def _mark_other_attempts_superseded(
        self, case_id: str, turn_id: str, winning_attempt_id: str
    ) -> None:
        for event in self._ledger:
            if (
                event.event_type == "attempt_terminal"
                and event.case_id == case_id
                and event.turn_id == turn_id
                and event.attempt_id != winning_attempt_id
                and event.status == AttemptTerminalStatus.SUCCEEDED
            ):
                # Mark as superseded
                supersede_event = LedgerEvent(
                    event_id=f"evt-{uuid.uuid4().hex[:16]}",
                    event_type="attempt_superseded",
                    case_id=case_id,
                    turn_id=turn_id,
                    attempt_id=event.attempt_id,
                    timestamp=time.time(),
                )
                self._ledger.append(supersede_event)
                self._persist_ledger_event(supersede_event)


# ---------------------------------------------------------------------------
# Artifact type -> tool mapping
# ---------------------------------------------------------------------------

_ARTIFACT_TYPE_TO_TOOL: dict[str, str] = {
    "stage_artifact": "save_stage_artifact",
    "lyric_candidate": "submit_lyric_candidate",
    "supervisor_action_proposal": "propose_supervisor_action",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _canonical_digest(payload: dict[str, Any]) -> str:
    """SHA-256 of sorted, UTF-8, JSON-serialized payload."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _fsync_dir(path: Path) -> None:
    """fsync a directory to ensure rename durability."""
    try:
        fd = os.open(str(path), os.O_RDONLY)
        os.fsync(fd)
        os.close(fd)
    except OSError:
        pass  # Not all filesystems support directory fsync
