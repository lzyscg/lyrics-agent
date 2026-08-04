"""Tests for the Agent Loop v2 additions to app/contracts.py.

Covers the additive supervisor semantic-adjudication contracts:
- SupervisorActionProposal frozen dataclass + fields
- SUPERVISOR_ACTION_ARGS required-argument table (all 8 actions)
- validate_supervisor_proposal structural gates
- PROPOSAL_TOOL_NAME constant
"""

from __future__ import annotations

import dataclasses
import unittest

from app.contracts import (
    PROPOSAL_TOOL_NAME,
    SUPERVISOR_ACTION_ARGS,
    SupervisorActionProposal,
    validate_supervisor_proposal,
)


ALL_ACTIONS = set(SUPERVISOR_ACTION_ARGS)

EXPECTED_FIELDS = {
    "proposal_id",
    "case_id",
    "session_id",
    "turn_id",
    "attempt_id",
    "decision_nonce",
    "action_name",
    "action_arguments",
    "public_rationale_ref",
    "tool_call_id",
    "payload_digest",
    "durable_receipt_id",
    "status",
}


def _make_proposal(**overrides) -> SupervisorActionProposal:
    fields = dict(
        proposal_id="prop-1",
        case_id="case-1",
        session_id="sess-1",
        turn_id="turn-1",
        attempt_id="att-1",
        decision_nonce="nonce-1",
        action_name="send_generator",
        action_arguments={"instruction": "创作完整歌词"},
        public_rationale_ref="rat-1",
        tool_call_id="tc-1",
        payload_digest="digest-1",
        durable_receipt_id="rct-1",
    )
    fields.update(overrides)
    return SupervisorActionProposal(**fields)


class SupervisorActionProposalTests(unittest.TestCase):
    def test_is_dataclass_with_all_fields(self):
        self.assertTrue(dataclasses.is_dataclass(SupervisorActionProposal))
        names = {field.name for field in dataclasses.fields(SupervisorActionProposal)}
        self.assertEqual(names, EXPECTED_FIELDS)

    def test_constructs_with_all_fields(self):
        proposal = _make_proposal()
        self.assertEqual(proposal.proposal_id, "prop-1")
        self.assertEqual(proposal.case_id, "case-1")
        self.assertEqual(proposal.session_id, "sess-1")
        self.assertEqual(proposal.turn_id, "turn-1")
        self.assertEqual(proposal.attempt_id, "att-1")
        self.assertEqual(proposal.decision_nonce, "nonce-1")
        self.assertEqual(proposal.action_name, "send_generator")
        self.assertEqual(proposal.action_arguments, {"instruction": "创作完整歌词"})
        self.assertEqual(proposal.public_rationale_ref, "rat-1")
        self.assertEqual(proposal.tool_call_id, "tc-1")
        self.assertEqual(proposal.payload_digest, "digest-1")
        self.assertEqual(proposal.durable_receipt_id, "rct-1")

    def test_is_frozen(self):
        proposal = _make_proposal()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            proposal.status = "committed"
        with self.assertRaises(dataclasses.FrozenInstanceError):
            proposal.action_name = "deliver"

    def test_default_status_is_proposed(self):
        proposal = _make_proposal()
        self.assertEqual(proposal.status, "proposed")


class SupervisorActionArgsTests(unittest.TestCase):
    def test_has_all_eight_actions(self):
        self.assertEqual(len(SUPERVISOR_ACTION_ARGS), 8)
        self.assertEqual(
            set(SUPERVISOR_ACTION_ARGS),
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

    def test_required_fields_match_spec(self):
        self.assertEqual(SUPERVISOR_ACTION_ARGS["send_generator"], ["instruction"])
        self.assertEqual(
            SUPERVISOR_ACTION_ARGS["accept_generated_lyric"],
            ["candidate_artifact_id", "content_digest"],
        )
        self.assertEqual(SUPERVISOR_ACTION_ARGS["send_to_review"], ["content_version"])
        self.assertEqual(
            SUPERVISOR_ACTION_ARGS["request_local_repair"],
            ["source_version", "lines", "instruction", "evidence", "source_artifact_id"],
        )
        self.assertEqual(
            SUPERVISOR_ACTION_ARGS["request_structural_repair"],
            ["source_version", "instruction", "evidence", "source_artifact_id"],
        )
        self.assertEqual(SUPERVISOR_ACTION_ARGS["request_input_repair"], ["reason"])
        self.assertEqual(
            SUPERVISOR_ACTION_ARGS["deliver"],
            ["content_version", "review_artifact_id"],
        )
        self.assertEqual(SUPERVISOR_ACTION_ARGS["ask_human"], ["reason"])

    def test_optional_fields_are_not_required(self):
        self.assertNotIn("source_artifact_id", SUPERVISOR_ACTION_ARGS["send_generator"])
        self.assertNotIn(
            "source_artifact_id", SUPERVISOR_ACTION_ARGS["request_input_repair"]
        )


class ValidateSupervisorProposalTests(unittest.TestCase):
    def test_accepts_valid_send_generator(self):
        errors = validate_supervisor_proposal(
            "send_generator", {"instruction": "创作完整歌词"}, {"send_generator"}
        )
        self.assertEqual(errors, [])

    def test_accepts_valid_local_repair(self):
        errors = validate_supervisor_proposal(
            "request_local_repair",
            {
                "source_version": 3,
                "lines": [4, 11],
                "instruction": "修正第4、11行",
                "evidence": "语序不自然",
                "source_artifact_id": "art-9",
            },
            ALL_ACTIONS,
        )
        self.assertEqual(errors, [])

    def test_accepts_valid_deliver(self):
        errors = validate_supervisor_proposal(
            "deliver",
            {"content_version": 2, "review_artifact_id": "rev-1"},
            ALL_ACTIONS,
        )
        self.assertEqual(errors, [])

    def test_accepts_valid_accept_generated_lyric(self):
        errors = validate_supervisor_proposal(
            "accept_generated_lyric",
            {"candidate_artifact_id": "cand-1", "content_digest": "abc123"},
            ALL_ACTIONS,
        )
        self.assertEqual(errors, [])

    def test_accepts_all_actions_with_minimal_valid_args(self):
        valid_args = {
            "send_generator": {"instruction": "go"},
            "accept_generated_lyric": {
                "candidate_artifact_id": "cand-1",
                "content_digest": "abc",
            },
            "send_to_review": {"content_version": 1},
            "request_local_repair": {
                "source_version": 1,
                "lines": [1],
                "instruction": "i",
                "evidence": "e",
                "source_artifact_id": "a",
            },
            "request_structural_repair": {
                "source_version": 1,
                "instruction": "i",
                "evidence": "e",
                "source_artifact_id": "a",
            },
            "request_input_repair": {"reason": "r"},
            "deliver": {"content_version": 1, "review_artifact_id": "rev"},
            "ask_human": {"reason": "r"},
        }
        for action, args in valid_args.items():
            with self.subTest(action=action):
                self.assertEqual(
                    validate_supervisor_proposal(action, args, ALL_ACTIONS), []
                )

    def test_rejects_action_not_in_allowed_set(self):
        # deliver has valid args here, so the only error is "not allowed".
        errors = validate_supervisor_proposal(
            "deliver",
            {"content_version": 2, "review_artifact_id": "rev-1"},
            {"send_generator"},
        )
        self.assertTrue(errors)
        self.assertTrue(any("not in the allowed action set" in e for e in errors))

    def test_rejects_missing_required_args(self):
        errors = validate_supervisor_proposal("send_generator", {}, {"send_generator"})
        self.assertTrue(errors)
        self.assertTrue(any("instruction" in e for e in errors))

    def test_rejects_missing_required_args_for_deliver(self):
        errors = validate_supervisor_proposal(
            "deliver", {"content_version": 2}, ALL_ACTIONS
        )
        self.assertTrue(any("review_artifact_id" in e for e in errors))

    def test_rejects_invalid_line_numbers_for_local_repair(self):
        base = {
            "source_version": 3,
            "lines": [17],
            "instruction": "x",
            "evidence": "y",
            "source_artifact_id": "art-9",
        }
        errors = validate_supervisor_proposal("request_local_repair", base, ALL_ACTIONS)
        self.assertTrue(any("out of range" in e for e in errors))

        base_zero = dict(base, lines=[0])
        errors_zero = validate_supervisor_proposal(
            "request_local_repair", base_zero, ALL_ACTIONS
        )
        self.assertTrue(any("out of range" in e for e in errors_zero))

    def test_rejects_empty_lines_for_local_repair(self):
        base = {
            "source_version": 3,
            "lines": [],
            "instruction": "x",
            "evidence": "y",
            "source_artifact_id": "art-9",
        }
        errors = validate_supervisor_proposal("request_local_repair", base, ALL_ACTIONS)
        self.assertTrue(any("non-empty list" in e for e in errors))

    def test_rejects_non_integer_lines_for_local_repair(self):
        base = {
            "source_version": 3,
            "lines": ["4"],
            "instruction": "x",
            "evidence": "y",
            "source_artifact_id": "art-9",
        }
        errors = validate_supervisor_proposal("request_local_repair", base, ALL_ACTIONS)
        self.assertTrue(any("not an integer" in e for e in errors))

    def test_rejects_non_positive_deliver_version(self):
        errors = validate_supervisor_proposal(
            "deliver", {"content_version": 0, "review_artifact_id": "rev-1"}, ALL_ACTIONS
        )
        self.assertTrue(any("positive integer" in e for e in errors))

    def test_rejects_empty_accept_ids(self):
        errors = validate_supervisor_proposal(
            "accept_generated_lyric",
            {"candidate_artifact_id": "", "content_digest": "   "},
            ALL_ACTIONS,
        )
        self.assertTrue(any("candidate_artifact_id" in e for e in errors))
        self.assertTrue(any("content_digest" in e for e in errors))


class ProposalToolNameTests(unittest.TestCase):
    def test_constant_value(self):
        self.assertEqual(PROPOSAL_TOOL_NAME, "propose_supervisor_action")


if __name__ == "__main__":
    unittest.main()
