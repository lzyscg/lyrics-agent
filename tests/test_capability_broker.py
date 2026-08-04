"""Tests for app/capability_broker.py - Capability Broker, durable transactions,
idempotent receipts, and Attempt ledger.

Covers P0/P1 contracts from:
- supervisor-semantic-adjudication-design.md §5.7 (Artifact unique writer & Attempt eligibility)
- progressive-skill-disclosure-design.md §6.5 (Platform Broker, unique writer, idempotent)
- progressive-skill-disclosure-design.md §4.4 (winning Attempt compare-and-set)
"""

import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from app.capability_broker import (
    AttemptCapability,
    CapabilityBroker,
    DurableReceipt,
    IdempotencyConflict,
    CapabilityMismatch,
    AttemptTerminalStatus,
    LedgerEvent,
)


def make_capability(
    *,
    case_id="case1",
    turn_id="turn1",
    attempt_id="att1",
    role="generator",
    pid=12345,
    allowed_tools=("read", "save_stage_artifact", "submit_lyric_candidate"),
    deadline=9999999999.0,
    template_digest="abc123",
) -> AttemptCapability:
    return AttemptCapability(
        capability_id="cap-" + attempt_id,
        case_id=case_id,
        turn_id=turn_id,
        attempt_id=attempt_id,
        role=role,
        pid=pid,
        allowed_tools=tuple(allowed_tools),
        deadline=deadline,
        template_digest=template_digest,
    )


class AttemptCapabilityTests(unittest.TestCase):
    """Unforgeable capability bound to PID, role, Attempt, deadline, allowed tools."""

    def test_capability_is_frozen(self):
        cap = make_capability()
        with self.assertRaises(Exception):
            cap.case_id = "other"

    def test_capability_has_all_required_fields(self):
        cap = make_capability()
        self.assertEqual(cap.case_id, "case1")
        self.assertEqual(cap.turn_id, "turn1")
        self.assertEqual(cap.attempt_id, "att1")
        self.assertEqual(cap.role, "generator")
        self.assertEqual(cap.pid, 12345)
        self.assertEqual(cap.template_digest, "abc123")
        self.assertIn("read", cap.allowed_tools)
        self.assertIn("save_stage_artifact", cap.allowed_tools)

    def test_capability_id_is_unique_per_attempt(self):
        cap1 = make_capability(attempt_id="att1")
        cap2 = make_capability(attempt_id="att2")
        self.assertNotEqual(cap1.capability_id, cap2.capability_id)


class IdempotencyTests(unittest.TestCase):
    """§6.5: Idempotent key is (case_id, turn_id, attempt_id, tool_call_id).
    Same key + same canonical payload -> same durable receipt.
    Same key + different payload -> idempotency_conflict."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.broker = CapabilityBroker(Path(self.tmpdir))
        self.cap = make_capability()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_same_key_same_payload_returns_same_receipt(self):
        payload = {"type": "stage_artifact", "kind": "event_card", "content": "test"}
        receipt1 = self.broker.durable_write(
            self.cap, tool_call_id="tc1", artifact_type="stage_artifact", payload=payload
        )
        receipt2 = self.broker.durable_write(
            self.cap, tool_call_id="tc1", artifact_type="stage_artifact", payload=payload
        )
        self.assertEqual(receipt1.receipt_id, receipt2.receipt_id)
        self.assertEqual(receipt1.payload_digest, receipt2.payload_digest)

    def test_same_key_different_payload_raises_conflict(self):
        payload1 = {"type": "stage_artifact", "kind": "event_card", "content": "v1"}
        payload2 = {"type": "stage_artifact", "kind": "event_card", "content": "v2"}
        self.broker.durable_write(
            self.cap, tool_call_id="tc1", artifact_type="stage_artifact", payload=payload1
        )
        with self.assertRaises(IdempotencyConflict):
            self.broker.durable_write(
                self.cap, tool_call_id="tc1", artifact_type="stage_artifact", payload=payload2
            )

    def test_different_key_same_payload_different_receipts(self):
        payload = {"type": "stage_artifact", "content": "same"}
        r1 = self.broker.durable_write(
            self.cap, tool_call_id="tc1", artifact_type="stage_artifact", payload=payload
        )
        r2 = self.broker.durable_write(
            self.cap, tool_call_id="tc2", artifact_type="stage_artifact", payload=payload
        )
        self.assertNotEqual(r1.receipt_id, r2.receipt_id)


class CapabilityValidationTests(unittest.TestCase):
    """Capability must match current PID, Attempt, role, deadline, allowed tools."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.broker = CapabilityBroker(Path(self.tmpdir))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_wrong_role_rejected(self):
        cap = make_capability(role="reviewer", allowed_tools=("read", "save_stage_artifact"))
        with self.assertRaises(CapabilityMismatch):
            self.broker.durable_write(
                cap, tool_call_id="tc1",
                artifact_type="lyric_candidate",  # generator-only tool
                payload={"lines": ["x"] * 16},
            )

    def test_expired_capability_rejected(self):
        cap = make_capability(deadline=1.0)  # Past deadline
        with self.assertRaises(CapabilityMismatch):
            self.broker.durable_write(
                cap, tool_call_id="tc1",
                artifact_type="stage_artifact",
                payload={"content": "test"},
            )

    def test_tool_not_in_allowed_tools_rejected(self):
        cap = make_capability(
            role="reviewer",
            allowed_tools=("read", "save_stage_artifact"),  # No submit_lyric_candidate
        )
        with self.assertRaises(CapabilityMismatch):
            self.broker.durable_write(
                cap, tool_call_id="tc1",
                artifact_type="lyric_candidate",
                payload={"lines": ["x"] * 16},
            )


class DurableTransactionTests(unittest.TestCase):
    """§6.5: Durable transaction order:
    1. temp fsync -> 2. rename + parent fsync -> 3. prepared journal fsync -> 4. commit marker fsync
    Only after step 4, return success. No commit marker = audit only."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.broker = CapabilityBroker(Path(self.tmpdir))
        self.cap = make_capability()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_durable_write_creates_artifact_file(self):
        receipt = self.broker.durable_write(
            self.cap, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"kind": "event_card", "content": "test data"},
        )
        artifact_path = Path(self.tmpdir) / "artifacts" / (receipt.artifact_id + ".json")
        self.assertTrue(artifact_path.exists())

    def test_durable_write_creates_commit_marker(self):
        receipt = self.broker.durable_write(
            self.cap, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"content": "test"},
        )
        # Check that durable_receipt_committed marker exists in journal
        journal_path = Path(self.tmpdir) / "broker_journal.jsonl"
        self.assertTrue(journal_path.exists())
        content = journal_path.read_text()
        self.assertIn("durable_receipt_committed", content)

    def test_receipt_has_all_fields(self):
        receipt = self.broker.durable_write(
            self.cap, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"content": "test"},
        )
        self.assertIsNotNone(receipt.receipt_id)
        self.assertIsNotNone(receipt.payload_digest)
        self.assertIsNotNone(receipt.artifact_id)
        self.assertEqual(receipt.idempotency_key, ("case1", "turn1", "att1", "tc1"))


class AttemptLedgerTests(unittest.TestCase):
    """§5.7: Attempt terminal/winner by append-only ledger.
    Only winning completed Attempt's artifacts can participate in flow."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.broker = CapabilityBroker(Path(self.tmpdir))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_record_attempt_terminal_succeeded(self):
        event = self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        self.assertEqual(event.event_type, "attempt_terminal")
        self.assertEqual(event.attempt_id, "att1")
        self.assertEqual(event.status, AttemptTerminalStatus.SUCCEEDED)

    def test_record_attempt_terminal_failed(self):
        event = self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.KNOWN_FAILED,
            exit_code=1, agent_settled_observed=False,
            attempt_evidence_sealed=False,
        )
        self.assertEqual(event.status, AttemptTerminalStatus.KNOWN_FAILED)

    def test_select_winning_attempt_succeeds_for_first(self):
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        result = self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att1"
        )
        self.assertTrue(result)

    def test_select_winning_attempt_fails_for_second(self):
        """One BusinessTurn can only select one winning Attempt."""
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att1"
        )
        # Second attempt tries to be winner
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att2",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        result = self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att2"
        )
        self.assertFalse(result)

    def test_failed_attempt_cannot_be_winner(self):
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.KNOWN_FAILED,
            exit_code=1, agent_settled_observed=False,
            attempt_evidence_sealed=False,
        )
        result = self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att1"
        )
        self.assertFalse(result)

    def test_attempt_without_settled_cannot_be_winner(self):
        """Must have agent_settled_observed + AttemptEvidenceSealed."""
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=False,  # Missing!
            attempt_evidence_sealed=True,
        )
        result = self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att1"
        )
        self.assertFalse(result)

    def test_attempt_without_evidence_sealed_cannot_be_winner(self):
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=True,
            attempt_evidence_sealed=False,  # Missing!
        )
        result = self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att1"
        )
        self.assertFalse(result)

    def test_winning_attempt_id_queryable(self):
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att1"
        )
        winner = self.broker.get_winning_attempt(case_id="case1", turn_id="turn1")
        self.assertEqual(winner, "att1")

    def test_no_winner_returns_none(self):
        winner = self.broker.get_winning_attempt(case_id="case1", turn_id="turn1")
        self.assertIsNone(winner)

    def test_superseded_attempt_artifacts_audit_only(self):
        """Artifacts from non-winning Attempt are audit-only."""
        cap1 = make_capability(attempt_id="att1")
        cap2 = make_capability(attempt_id="att2")

        # First attempt writes artifact
        r1 = self.broker.durable_write(
            cap1, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"content": "from att1"},
        )

        # First attempt wins
        self.broker.record_attempt_terminal(
            case_id="case1", turn_id="turn1", attempt_id="att1",
            status=AttemptTerminalStatus.SUCCEEDED,
            exit_code=0, agent_settled_observed=True,
            attempt_evidence_sealed=True,
        )
        self.broker.select_winning_attempt(
            case_id="case1", turn_id="turn1", attempt_id="att1"
        )

        # Second attempt writes artifact
        r2 = self.broker.durable_write(
            cap2, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"content": "from att2"},
        )

        # Check eligibility
        self.assertTrue(self.broker.is_artifact_eligible(r1.receipt_id))
        self.assertFalse(self.broker.is_artifact_eligible(r2.receipt_id))


class CrashRecoveryTests(unittest.TestCase):
    """§6.5: No commit marker = audit only. Cannot retroactively issue receipt."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.broker = CapabilityBroker(Path(self.tmpdir))
        self.cap = make_capability()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_artifact_without_commit_marker_is_audit_only(self):
        """Simulate crash: artifact file exists but no commit marker."""
        # Manually create artifact without going through durable_write
        artifacts_dir = Path(self.tmpdir) / "artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = artifacts_dir / "orphan.json"
        artifact_path.write_text('{"content": "orphaned"}')

        # This artifact should not be eligible
        self.assertFalse(self.broker.is_artifact_eligible_by_path("orphan"))

    def test_receipt_persists_across_broker_restart(self):
        """Receipts must survive broker restart (persisted in journal)."""
        receipt = self.broker.durable_write(
            self.cap, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"content": "persisted"},
        )

        # Create new broker pointing to same directory
        broker2 = CapabilityBroker(Path(self.tmpdir))

        # Same key + same payload should return same receipt
        receipt2 = broker2.durable_write(
            self.cap, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"content": "persisted"},
        )
        self.assertEqual(receipt.receipt_id, receipt2.receipt_id)


class PayloadDigestTests(unittest.TestCase):
    """Canonical payload digest must be deterministic."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.broker = CapabilityBroker(Path(self.tmpdir))
        self.cap = make_capability()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_same_payload_different_key_order_same_digest(self):
        """JSON key order should not affect digest."""
        import json
        payload1 = {"b": 2, "a": 1}
        payload2 = {"a": 1, "b": 2}

        r1 = self.broker.durable_write(
            self.cap, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload=payload1,
        )
        r2 = self.broker.durable_write(
            self.cap, tool_call_id="tc2",
            artifact_type="stage_artifact",
            payload=payload2,
        )
        self.assertEqual(r1.payload_digest, r2.payload_digest)

    def test_different_payload_different_digest(self):
        r1 = self.broker.durable_write(
            self.cap, tool_call_id="tc1",
            artifact_type="stage_artifact",
            payload={"content": "v1"},
        )
        r2 = self.broker.durable_write(
            self.cap, tool_call_id="tc2",
            artifact_type="stage_artifact",
            payload={"content": "v2"},
        )
        self.assertNotEqual(r1.payload_digest, r2.payload_digest)


if __name__ == "__main__":
    unittest.main()
