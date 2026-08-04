"""Tests for app.dispatch_outbox (Dispatch Outbox pattern, design §6.8).

These tests specify the contract of the atomic action-commit + dispatch outbox
described in `docs/superpowers/specs/2026-07-30-supervisor-semantic-adjudication-design.md`
section 6.8 ("原子动作提交与调度 Outbox").

The module under test does not exist yet; this file is written test-first so the
implementation must satisfy every assertion below. Run with::

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import dataclasses
import importlib
import json
import string
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.state import CaseStatus


# ---------------------------------------------------------------------------
# Phase table straight out of design §6.8 (fixed phase transitions).
# The outbox must keep the high-level Case status == running while a command is
# pending, and only a delivery *effect* transaction may produce `delivered`.
# ---------------------------------------------------------------------------
ACTION_PENDING_PHASE = {
    "generate": "generator_dispatch_pending",
    "review": "review_dispatch_pending",
    "gate": "gate_pending",
    "repair": "repair_dispatch_pending",
    "deliver": "delivery_pending",
}

ACTION_RUNNING_PHASE = {
    "generate": "generator_running",
    "review": "review_running",
    "gate": "gates_running",
    "repair": "generator_running",
    "deliver": "delivered",
}

_TERMINAL_STATUSES = (
    CaseStatus.DELIVERED,
    CaseStatus.EVALUATION_COMPLETE,
    CaseStatus.QUARANTINED,
    CaseStatus.CANCELLED,
    CaseStatus.FAILED,
)


def load_outbox(testcase: unittest.TestCase):
    """Import the (not-yet-existing) module with a clear failure message."""
    try:
        return importlib.import_module("app.dispatch_outbox")
    except ModuleNotFoundError:
        testcase.fail("app.dispatch_outbox 尚未实现")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def _proposal(
    *,
    proposal_id: str = "prop-1",
    case_id: str = "case-1",
    action_name: str = "generate",
    action_arguments: dict | None = None,
    payload_digest: str = "payload-digest-001",
):
    """A duck-typed SupervisorActionProposal (design §5.6) for outbox consumption."""
    return SimpleNamespace(
        proposal_id=proposal_id,
        case_id=case_id,
        action_name=action_name,
        action_arguments=action_arguments if action_arguments is not None else {"lines": [1, 2]},
        payload_digest=payload_digest,
    )


def _decision(
    module,
    *,
    decision_id: str = "dec-1",
    supervisor_turn_id: str = "turn-1",
    phase: str = "adjudication",
    public_rationale: str = "rationale",
    action_name: str = "generate",
    action_arguments: dict | None = None,
    referenced_artifact_ids=(),
    validation_result: dict | None = None,
    source_proposal_id: str = "prop-1",
):
    return module.SupervisorDecision(
        decision_id=decision_id,
        supervisor_turn_id=supervisor_turn_id,
        phase=phase,
        public_rationale=public_rationale,
        action_name=action_name,
        action_arguments=action_arguments if action_arguments is not None else {"lines": [1, 2]},
        referenced_artifact_ids=tuple(referenced_artifact_ids),
        validation_result=validation_result if validation_result is not None else {"ok": True},
        source_proposal_id=source_proposal_id,
    )


def _new_outbox(module, root: Path, case_id: str = "case-1"):
    case_dir = root / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    return module.DispatchOutbox(case_dir, case_id)


def _commit(
    module,
    root: Path,
    *,
    action_name: str = "generate",
    action_arguments: dict | None = None,
    proposal_id: str = "prop-1",
    decision_id: str = "dec-1",
    case_state_version: int = 1,
    case_id: str = "case-1",
    payload_digest: str = "payload-digest-001",
):
    """Commit a default decision+proposal and return (outbox, command, decision, proposal)."""
    outbox = _new_outbox(module, root, case_id=case_id)
    args = action_arguments if action_arguments is not None else {"lines": [1, 2]}
    proposal = _proposal(
        proposal_id=proposal_id,
        case_id=case_id,
        action_name=action_name,
        action_arguments=args,
        payload_digest=payload_digest,
    )
    decision = _decision(
        module,
        decision_id=decision_id,
        action_name=action_name,
        action_arguments=args,
        source_proposal_id=proposal_id,
    )
    command = outbox.commit_decision(decision, proposal, case_state_version)
    return outbox, command, decision, proposal


def _ok_dispatch_kwargs(command):
    """Keyword args for dispatch_effect that should satisfy every validation guard."""
    return {
        "case_status": CaseStatus.RUNNING,
        "case_phase": ACTION_PENDING_PHASE[command.action],
        "state_version": command.committed_pending_state_version,
    }


def _status_value(status) -> str:
    return getattr(status, "value", status)


def _receipt_command_id(receipt):
    if isinstance(receipt, dict):
        return receipt.get("command_id")
    return getattr(receipt, "command_id", None)


def _event_types(case_dir: Path) -> list[str]:
    """Collect every journal event_type/type/kind written under a case dir."""
    types: list[str] = []
    for path in case_dir.rglob("*.jsonl"):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            tag = obj.get("event_type") or obj.get("type") or obj.get("kind")
            if tag:
                types.append(tag)
    return types


# ===========================================================================
# SupervisorDecision dataclass contract
# ===========================================================================
class SupervisorDecisionContractTests(unittest.TestCase):
    def test_decision_is_a_frozen_dataclass(self):
        module = load_outbox(self)
        self.assertTrue(dataclasses.is_dataclass(module.SupervisorDecision))
        decision = _decision(module)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            decision.action_name = "mutated"  # type: ignore[misc]

    def test_decision_exposes_every_contract_field(self):
        module = load_outbox(self)
        names = {f.name for f in dataclasses.fields(module.SupervisorDecision)}
        expected = {
            "decision_id",
            "supervisor_turn_id",
            "phase",
            "public_rationale",
            "action_name",
            "action_arguments",
            "referenced_artifact_ids",
            "validation_result",
            "source_proposal_id",
        }
        self.assertTrue(expected <= names, f"missing fields: {expected - names}")


# ===========================================================================
# DispatchCommand dataclass + deterministic command_id
# ===========================================================================
class DispatchCommandContractTests(unittest.TestCase):
    def test_command_is_a_frozen_dataclass(self):
        module = load_outbox(self)
        self.assertTrue(dataclasses.is_dataclass(module.DispatchCommand))
        with tempfile.TemporaryDirectory() as d:
            _, command, _, _ = _commit(module, Path(d))
            with self.assertRaises(dataclasses.FrozenInstanceError):
                command.status = "acked"  # type: ignore[misc]

    def test_command_exposes_every_contract_field(self):
        module = load_outbox(self)
        names = {f.name for f in dataclasses.fields(module.DispatchCommand)}
        expected = {
            "command_id",
            "source_case_state_version",
            "committed_pending_state_version",
            "action",
            "canonical_args",
            "payload_digest",
            "target_effect_type",
            "status",
        }
        self.assertTrue(expected <= names, f"missing fields: {expected - names}")

    def test_command_id_is_a_sha256_hex_digest(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, command, _, _ = _commit(module, Path(d))
            cid = command.command_id
            self.assertEqual(len(cid), 64)
            self.assertTrue(set(cid.lower()) <= set(string.hexdigits))

    def test_command_id_is_deterministic_for_identical_inputs(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _, command_a, _, _ = _commit(module, root / "a", decision_id="dec-a")
            _, command_b, _, _ = _commit(module, root / "b", decision_id="dec-b")
            # Same case_id/proposal/action/args -> same command_id despite different decision_id.
            self.assertEqual(command_a.command_id, command_b.command_id)

    def test_command_id_differs_when_case_id_differs(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, command_a, _, _ = _commit(module, Path(d) / "a", case_id="case-1")
            _, command_b, _, _ = _commit(module, Path(d) / "b", case_id="case-2")
            self.assertNotEqual(command_a.command_id, command_b.command_id)

    def test_command_id_differs_when_source_proposal_id_differs(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, command_a, _, _ = _commit(module, Path(d) / "a", proposal_id="prop-1")
            _, command_b, _, _ = _commit(module, Path(d) / "b", proposal_id="prop-2")
            self.assertNotEqual(command_a.command_id, command_b.command_id)

    def test_command_id_differs_when_action_name_differs(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, command_a, _, _ = _commit(module, Path(d) / "a", action_name="generate")
            _, command_b, _, _ = _commit(module, Path(d) / "b", action_name="review")
            self.assertNotEqual(command_a.command_id, command_b.command_id)

    def test_command_id_differs_when_action_arguments_differ(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, command_a, _, _ = _commit(
                module, Path(d) / "a", action_arguments={"lines": [1, 2]}
            )
            _, command_b, _, _ = _commit(
                module, Path(d) / "b", action_arguments={"lines": [3, 4]}
            )
            self.assertNotEqual(command_a.command_id, command_b.command_id)

    def test_command_id_length_framing_prevents_naive_concatenation_collision(self):
        """Design §6.8.5 forbids bare string concatenation for command_id."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            same_args = {"lines": [1]}
            # (case_id, source_proposal_id, action_name) boundaries shifted so that
            # naive concatenation is identical for both:
            #   "case-1" + "prop"   + "1gen"  == "case-1" + "prop1" + "gen"
            prop_a, action_a = "prop", "1gen"
            prop_b, action_b = "prop1", "gen"
            self.assertEqual(
                "case-1" + prop_a + action_a,
                "case-1" + prop_b + action_b,
            )
            # Two separate outboxes (same case_id, distinct dirs) so neither
            # commit is rejected by the other's state-version advancement.
            outbox_a = _new_outbox(module, root / "a")
            outbox_b = _new_outbox(module, root / "b")
            command_a = outbox_a.commit_decision(
                _decision(
                    module, action_name=action_a, action_arguments=same_args,
                    source_proposal_id=prop_a,
                ),
                _proposal(proposal_id=prop_a, action_name=action_a, action_arguments=same_args),
                1,
            )
            command_b = outbox_b.commit_decision(
                _decision(
                    module, action_name=action_b, action_arguments=same_args,
                    source_proposal_id=prop_b,
                ),
                _proposal(proposal_id=prop_b, action_name=action_b, action_arguments=same_args),
                1,
            )
            self.assertNotEqual(command_a.command_id, command_b.command_id)

    def test_command_status_is_committed_right_after_commit(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, command, _, _ = _commit(module, Path(d))
            self.assertEqual(_status_value(command.status), "committed")


# ===========================================================================
# commit_decision atomic transaction
# ===========================================================================
class CommitDecisionTests(unittest.TestCase):
    def test_returns_dispatch_command_with_committed_status(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            self.assertIsInstance(command, module.DispatchCommand)
            self.assertEqual(_status_value(command.status), "committed")

    def test_writes_supervisor_action_committed_and_command_committed_events(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _, _, _, _ = _commit(module, root)
            events = _event_types(root / "case-1")
            self.assertIn("supervisor_action_committed", events)
            self.assertIn("dispatch_command_committed", events)

    def test_keeps_case_running_and_pending_not_delivered(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            # High-level status stays running; pending phase recorded; not delivered.
            self.assertFalse(outbox.is_delivered())
            self.assertTrue(command.target_effect_type)  # non-empty pending effect
            self.assertIn(command, outbox.get_pending_commands())

    def test_commit_for_delivery_action_does_not_produce_delivered(self):
        """delivery_pending != delivered (design §6.8)."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, _, _, _ = _commit(module, Path(d), action_name="deliver")
            self.assertFalse(outbox.is_delivered())
            self.assertNotIn("dispatch_effect_committed", _event_types(Path(d) / "case-1"))

    def test_cross_validates_proposal_id_matches_decision_source(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox = _new_outbox(module, Path(d))
            decision = _decision(module, source_proposal_id="prop-1")
            proposal = _proposal(proposal_id="prop-OTHER", action_name="generate")
            with self.assertRaises(Exception):
                outbox.commit_decision(decision, proposal, 1)
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_rejects_when_action_name_mismatched_between_decision_and_proposal(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox = _new_outbox(module, Path(d))
            decision = _decision(module, action_name="generate", source_proposal_id="prop-1")
            proposal = _proposal(proposal_id="prop-1", action_name="review")
            with self.assertRaises(Exception):
                outbox.commit_decision(decision, proposal, 1)
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_records_source_and_pending_state_versions_on_command(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, command, _, _ = _commit(module, Path(d), case_state_version=7)
            self.assertEqual(command.source_case_state_version, 7)
            # Committing advances the state to the pending version.
            self.assertNotEqual(
                command.source_case_state_version,
                command.committed_pending_state_version,
            )

    def test_command_carries_payload_digest_and_canonical_args(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            args = {"lines": [1, 2]}
            _, command, _, _ = _commit(
                module, Path(d), action_arguments=args, payload_digest="pd-xyz"
            )
            self.assertEqual(command.payload_digest, "pd-xyz")
            self.assertEqual(command.canonical_args, args)

    def test_target_effect_type_reflects_action(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            _, gen_cmd, _, _ = _commit(module, Path(d) / "g", action_name="generate")
            _, del_cmd, _, _ = _commit(module, Path(d) / "d", action_name="deliver")
            self.assertNotEqual(gen_cmd.target_effect_type, del_cmd.target_effect_type)


# ===========================================================================
# dispatch_effect validation + idempotency
# ===========================================================================
class DispatchEffectTests(unittest.TestCase):
    def test_creates_effect_and_writes_dispatch_effect_committed(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            receipt = outbox.dispatch_effect(
                command.command_id, **_ok_dispatch_kwargs(command)
            )
            self.assertEqual(_receipt_command_id(receipt), command.command_id)
            self.assertIn("dispatch_effect_committed", _event_types(Path(d) / "case-1"))

    def test_rejects_unknown_command_id(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            with self.assertRaises(Exception):
                outbox.dispatch_effect(
                    "0" * 64, **_ok_dispatch_kwargs(command)
                )

    def test_rejects_when_case_phase_not_the_expected_pending_phase(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            kwargs = _ok_dispatch_kwargs(command)
            kwargs["case_phase"] = "delivery_pending"  # wrong for a generate command
            with self.assertRaises(Exception):
                outbox.dispatch_effect(command.command_id, **kwargs)

    def test_rejects_when_state_version_has_drifted_stale(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            kwargs = _ok_dispatch_kwargs(command)
            kwargs["state_version"] = command.committed_pending_state_version + 1
            with self.assertRaises(Exception):
                outbox.dispatch_effect(command.command_id, **kwargs)

    def test_rejects_when_case_is_cancelled(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            kwargs = _ok_dispatch_kwargs(command)
            kwargs["case_status"] = CaseStatus.CANCELLED
            with self.assertRaises(Exception):
                outbox.dispatch_effect(command.command_id, **kwargs)

    def test_rejects_when_case_is_failed(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            kwargs = _ok_dispatch_kwargs(command)
            kwargs["case_status"] = CaseStatus.FAILED
            with self.assertRaises(Exception):
                outbox.dispatch_effect(command.command_id, **kwargs)

    def test_rejects_when_case_is_quarantined(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            kwargs = _ok_dispatch_kwargs(command)
            kwargs["case_status"] = CaseStatus.QUARANTINED
            with self.assertRaises(Exception):
                outbox.dispatch_effect(command.command_id, **kwargs)

    def test_rejects_when_case_is_already_delivered(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            kwargs = _ok_dispatch_kwargs(command)
            kwargs["case_status"] = CaseStatus.DELIVERED
            with self.assertRaises(Exception):
                outbox.dispatch_effect(command.command_id, **kwargs)

    def test_rejects_when_case_is_evaluation_complete(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            kwargs = _ok_dispatch_kwargs(command)
            kwargs["case_status"] = CaseStatus.EVALUATION_COMPLETE
            with self.assertRaises(Exception):
                outbox.dispatch_effect(command.command_id, **kwargs)

    def test_rejects_when_command_record_integrity_is_broken(self):
        """command_id must be consistent with the stored payload (design §6.8)."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _, command, _, _ = _commit(module, root)
            tampered = "f" * 64
            replaced = False
            for path in (root / "case-1").rglob("*.jsonl"):
                text = path.read_text(encoding="utf-8")
                if command.command_id in text:
                    path.write_text(
                        text.replace(command.command_id, tampered), encoding="utf-8"
                    )
                    replaced = True
            # Precondition: the on-disk journal actually stored the command_id, so a
            # silent pass is impossible when the storage format differs.
            self.assertTrue(replaced, "command_id was not found in any outbox journal")
            reloaded = _new_outbox(module, root)
            # The original command_id is now either absent or inconsistent -> the
            # dispatcher must refuse to execute its effect.
            with self.assertRaises(Exception):
                reloaded.dispatch_effect(
                    command.command_id, **_ok_dispatch_kwargs(command)
                )

    def test_idempotent_replay_returns_same_effect_receipt(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            first = outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            second = outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            self.assertEqual(_receipt_command_id(first), _receipt_command_id(second))
            self.assertEqual(first, second)

    def test_replay_does_not_create_a_duplicate_effect(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            before = len(outbox.get_pending_commands())
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            after = len(outbox.get_pending_commands())
            self.assertEqual(before, after)

    def test_delivery_effect_produces_delivered(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d), action_name="deliver")
            self.assertFalse(outbox.is_delivered())
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            self.assertTrue(outbox.is_delivered())

    def test_non_delivery_effect_does_not_produce_delivered(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d), action_name="generate")
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            self.assertFalse(outbox.is_delivered())


# ===========================================================================
# ack_command
# ===========================================================================
class AckCommandTests(unittest.TestCase):
    def test_marks_command_as_acked(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            outbox.ack_command(command.command_id)
            self.assertIn("dispatch_command_acked", _event_types(root / "case-1"))
            self.assertNotIn(command, outbox.get_pending_commands())

    def test_ack_is_idempotent(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.ack_command(command.command_id)
            outbox.ack_command(command.command_id)  # must not raise
            self.assertNotIn(command, outbox.get_pending_commands())

    def test_acked_command_excluded_from_pending(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            self.assertEqual(len(outbox.get_pending_commands()), 1)
            outbox.ack_command(command.command_id)
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_ack_is_append_only_and_does_not_rewrite_command_record(self):
        """Design §6.8: ACK uses append-only DispatchCommandAcked, no outbox rewrite."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            before = (root / "case-1").rglob("*.jsonl")
            before_text = {
                str(p): p.read_text(encoding="utf-8") for p in before
            }
            outbox.ack_command(command.command_id)
            after = {str(p): p.read_text(encoding="utf-8") for p in (root / "case-1").rglob("*.jsonl")}
            # Every original line is still present (append-only -> only growth).
            for path, text in before_text.items():
                self.assertTrue(text in after.get(path, ""))

    def test_ack_lost_then_replay_returns_original_receipt(self):
        """Effect committed but ACK lost: replay by command_id returns same receipt."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            original = outbox.dispatch_effect(
                command.command_id, **_ok_dispatch_kwargs(command)
            )
            # Simulate ACK lost: never call ack_command, then restart the outbox.
            reloaded = _new_outbox(module, root)
            replayed = reloaded.dispatch_effect(
                command.command_id, **_ok_dispatch_kwargs(command)
            )
            self.assertEqual(_receipt_command_id(replayed), command.command_id)
            self.assertEqual(
                _receipt_command_id(original), _receipt_command_id(replayed)
            )


# ===========================================================================
# obsolete_command
# ===========================================================================
class ObsoleteCommandTests(unittest.TestCase):
    def test_marks_command_obsoleted_with_reason(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            outbox.obsolete_command(command.command_id, "case_cancelled")
            self.assertIn("dispatch_command_obsoleted", _event_types(root / "case-1"))
            self.assertNotIn(command, outbox.get_pending_commands())

    def test_obsoletes_commands_when_case_is_cancelled(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            outbox.obsolete_command(command.command_id, "case_cancelled")
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_obsoleted_command_excluded_from_pending(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.obsolete_command(command.command_id, "state_drift")
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_obsoleting_already_terminal_command_does_not_revive_it(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.obsolete_command(command.command_id, "first")
            outbox.obsolete_command(command.command_id, "second")  # idempotent/terminal
            self.assertEqual(outbox.get_pending_commands(), [])


# ===========================================================================
# reject_command
# ===========================================================================
class RejectCommandTests(unittest.TestCase):
    def test_marks_command_rejected_with_reason(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            outbox.reject_command(command.command_id, "validation_failed")
            self.assertIn("dispatch_command_rejected", _event_types(root / "case-1"))
            self.assertNotIn(command, outbox.get_pending_commands())

    def test_rejected_command_excluded_from_pending(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.reject_command(command.command_id, "validation_failed")
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_rejecting_already_terminal_command_does_not_revive_it(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.reject_command(command.command_id, "first")
            outbox.reject_command(command.command_id, "second")
            self.assertEqual(outbox.get_pending_commands(), [])


# ===========================================================================
# get_pending_commands
# ===========================================================================
class PendingCommandsTests(unittest.TestCase):
    def test_returns_committed_unacked_commands_only(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox = _new_outbox(module, root)
            args = {"lines": [1]}
            d1 = _decision(module, decision_id="d1", action_arguments=args)
            p1 = _proposal(proposal_id="prop-1", action_arguments=args)
            d2 = _decision(module, decision_id="d2", action_arguments=args)
            p2 = _proposal(proposal_id="prop-2", action_arguments=args)
            c1 = outbox.commit_decision(d1, p1, 1)
            c2 = outbox.commit_decision(d2, p2, 1)
            pending = outbox.get_pending_commands()
            self.assertEqual(len(pending), 2)
            self.assertIn(c1, pending)
            self.assertIn(c2, pending)

    def test_empty_after_all_commands_acked(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox = _new_outbox(module, root)
            args = {"lines": [1]}
            d1 = _decision(module, decision_id="d1", action_arguments=args)
            p1 = _proposal(proposal_id="prop-1", action_arguments=args)
            d2 = _decision(module, decision_id="d2", action_arguments=args)
            p2 = _proposal(proposal_id="prop-2", action_arguments=args)
            c1 = outbox.commit_decision(d1, p1, 1)
            c2 = outbox.commit_decision(d2, p2, 1)
            outbox.ack_command(c1.command_id)
            outbox.ack_command(c2.command_id)
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_excludes_obsoleted_and_rejected(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox = _new_outbox(module, root)
            args = {"lines": [1]}
            c1 = outbox.commit_decision(
                _decision(module, decision_id="d1", action_arguments=args),
                _proposal(proposal_id="prop-1", action_arguments=args),
                1,
            )
            c2 = outbox.commit_decision(
                _decision(module, decision_id="d2", action_arguments=args),
                _proposal(proposal_id="prop-2", action_arguments=args),
                1,
            )
            c3 = outbox.commit_decision(
                _decision(module, decision_id="d3", action_arguments=args),
                _proposal(proposal_id="prop-3", action_arguments=args),
                1,
            )
            outbox.obsolete_command(c2.command_id, "drift")
            outbox.reject_command(c3.command_id, "bad")
            pending = outbox.get_pending_commands()
            self.assertEqual(len(pending), 1)
            self.assertIn(c1, pending)

    def test_commands_are_isolated_per_case_dir(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox_a, ca, _, _ = _commit(module, root / "case-a", case_id="case-a")
            outbox_b, cb, _, _ = _commit(module, root / "case-b", case_id="case-b")
            self.assertEqual(len(outbox_a.get_pending_commands()), 1)
            self.assertEqual(len(outbox_b.get_pending_commands()), 1)
            self.assertIn(ca, outbox_a.get_pending_commands())
            self.assertIn(cb, outbox_b.get_pending_commands())
            self.assertNotIn(cb, outbox_a.get_pending_commands())


# ===========================================================================
# is_delivered
# ===========================================================================
class IsDeliveredTests(unittest.TestCase):
    def test_false_after_delivery_pending_commit(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, _, _, _ = _commit(module, Path(d), action_name="deliver")
            self.assertFalse(outbox.is_delivered())

    def test_true_only_after_delivery_effect_transaction(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d), action_name="deliver")
            self.assertFalse(outbox.is_delivered())
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            self.assertTrue(outbox.is_delivered())

    def test_false_for_non_delivery_actions_even_after_effect(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d), action_name="generate")
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            self.assertFalse(outbox.is_delivered())


# ===========================================================================
# Crash recovery / durability
# ===========================================================================
class CrashRecoveryTests(unittest.TestCase):
    def test_rebuilds_state_from_durable_store_on_restart(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            reloaded = _new_outbox(module, root)
            pending = reloaded.get_pending_commands()
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0].command_id, command.command_id)

    def test_pending_commands_available_for_replay_after_restart(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            # Effect committed, then process crashed before ACK persisted.
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            reloaded = _new_outbox(module, root)
            # Command is still committed & unacked -> available for replay.
            pending = reloaded.get_pending_commands()
            self.assertTrue(any(c.command_id == command.command_id for c in pending))

    def test_acked_state_survives_restart(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            outbox.ack_command(command.command_id)
            reloaded = _new_outbox(module, root)
            self.assertEqual(reloaded.get_pending_commands(), [])

    def test_obsoleted_state_survives_restart(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            outbox.obsolete_command(command.command_id, "case_cancelled")
            reloaded = _new_outbox(module, root)
            self.assertEqual(reloaded.get_pending_commands(), [])

    def test_delivered_state_survives_restart(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root, action_name="deliver")
            outbox.dispatch_effect(command.command_id, **_ok_dispatch_kwargs(command))
            reloaded = _new_outbox(module, root)
            self.assertTrue(reloaded.is_delivered())


# ===========================================================================
# Cross-cutting design invariants (design §6.8)
# ===========================================================================
class DispatchInvariantTests(unittest.TestCase):
    def test_delivery_pending_is_not_delivered(self):
        """delivery_pending != delivered (design §6.8)."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, _, _, _ = _commit(module, Path(d), action_name="deliver")
            self.assertFalse(outbox.is_delivered())

    def test_decision_transaction_never_writes_dispatch_effect_committed(self):
        """`delivered` may only be produced by a delivery effect transaction,
        never by the Decision/commit transaction (design §6.8)."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _, _, _, _ = _commit(module, root, action_name="deliver")
            events = _event_types(root / "case-1")
            self.assertNotIn("dispatch_effect_committed", events)

    def test_no_permanent_pending_after_rejection(self):
        """Permanent rejection must not leave a command permanently pending."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.reject_command(command.command_id, "permanent_rejection")
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_no_permanent_pending_after_obsoletion(self):
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            outbox, command, _, _ = _commit(module, Path(d))
            outbox.obsolete_command(command.command_id, "state_drift")
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_reject_then_case_may_route_to_waiting_human(self):
        """Permanent rejection with a running case routes to waiting_human
        (no permanent pending). The outbox records the rejection; the case-level
        waiting_human/quarantined routing is the dispatcher's, but the command
        must leave pending so the case is not stuck."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            outbox, command, _, _ = _commit(module, root)
            outbox.reject_command(command.command_id, "deterministic_contract_violation")
            events = _event_types(root / "case-1")
            self.assertIn("dispatch_command_rejected", events)
            self.assertEqual(outbox.get_pending_commands(), [])

    def test_each_pending_phase_transition_has_a_matching_command(self):
        """Every effectful action produces exactly one committed command before
        its pending phase can advance (design §6.8 phase table)."""
        module = load_outbox(self)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for action in ("generate", "review", "gate", "repair", "deliver"):
                outbox, command, _, _ = _commit(
                    module, root / action, action_name=action, case_id=f"case-{action}"
                )
                self.assertEqual(_status_value(command.status), "committed")
                self.assertEqual(command.action, action)
                self.assertIn(command.action, ACTION_PENDING_PHASE)
                self.assertIn(command, outbox.get_pending_commands())


if __name__ == "__main__":
    unittest.main()
