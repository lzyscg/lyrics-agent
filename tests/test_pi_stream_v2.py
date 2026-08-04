"""Tests for pi_stream.py v2 extensions.

Covers:
- progressive-skill-disclosure-design.md §4.2 (Pi command & tool boundary)
- progressive-skill-disclosure-design.md §4.3 (Step identification)
- progressive-skill-disclosure-design.md §4.4 (agent_end is lifecycle, not terminal)
"""

import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.pi_stream import PiStreamRunner, PiEventParser, NormalizedPiEvent
from app.agent_steps import StepTracker, StepType
from app.config import RoleProfile


class PiStreamCommandV2Tests(unittest.TestCase):
    """§4.2: Pi command must use --no-skills, --no-builtin-tools, --no-extensions,
    explicit --extension, multiple --skill, and role-specific --tools."""

    def _make_profile(self, **overrides):
        defaults = dict(
            model="test/model",
            thinking="medium",
            skill="test-skill",
            skill_path="/path/to/skill",
            persistent_session=True,
            style_prompt="test prompt",
        )
        defaults.update(overrides)
        return RoleProfile(**defaults)

    def test_command_v2_disables_global_skills(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1", "/path/to/skill2"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read", "save_stage_artifact", "submit_lyric_candidate"],
        )
        self.assertIn("--no-skills", cmd)

    def test_command_v2_disables_builtin_tools(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read"],
        )
        self.assertIn("--no-builtin-tools", cmd)
        self.assertNotIn("--no-tools", cmd)

    def test_command_v2_disables_extensions_auto_discovery(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read"],
        )
        self.assertIn("--no-extensions", cmd)

    def test_command_v2_passes_extension_explicitly(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read"],
        )
        idx = cmd.index("--extension")
        self.assertEqual(cmd[idx + 1], "/path/to/ext.ts")

    def test_command_v2_supports_multiple_skills(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1", "/path/to/skill2", "/path/to/skill3"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read"],
        )
        skill_indices = [i for i, v in enumerate(cmd) if v == "--skill"]
        self.assertEqual(len(skill_indices), 3)
        self.assertEqual(cmd[skill_indices[0] + 1], "/path/to/skill1")
        self.assertEqual(cmd[skill_indices[1] + 1], "/path/to/skill2")
        self.assertEqual(cmd[skill_indices[2] + 1], "/path/to/skill3")

    def test_command_v2_passes_allowed_tools(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read", "save_stage_artifact", "submit_lyric_candidate"],
        )
        idx = cmd.index("--tools")
        tools_str = cmd[idx + 1]
        self.assertIn("read", tools_str)
        self.assertIn("save_stage_artifact", tools_str)
        self.assertIn("submit_lyric_candidate", tools_str)

    def test_command_v2_supervisor_tools(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="supervisor",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/supervisor_skill"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read", "propose_supervisor_action"],
        )
        idx = cmd.index("--tools")
        tools_str = cmd[idx + 1]
        self.assertIn("propose_supervisor_action", tools_str)

    def test_command_v2_includes_no_context_files(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read"],
        )
        self.assertIn("--no-context-files", cmd)

    def test_command_v2_includes_approve(self):
        runner = PiStreamRunner()
        cmd = runner.command_v2(
            role="generator",
            model="test/model",
            thinking="medium",
            session_dir=Path("/tmp/sessions"),
            session_id="sess1",
            system_prompt="system",
            task_prompt="task",
            skill_paths=["/path/to/skill1"],
            extension_path="/path/to/ext.ts",
            allowed_tools=["read"],
        )
        self.assertIn("--approve", cmd)


class PiEventParserV2Tests(unittest.TestCase):
    """§4.4: agent_end is lifecycle only, not terminal.
    §4.3: message_start counts as model step."""

    def test_agent_end_does_not_mark_terminal(self):
        """agent_end is a lifecycle event, not a completion boundary."""
        parser = PiEventParser()
        events = parser.feed_line(
            '{"type": "agent_end", "messages": []}'
        )
        self.assertFalse(parser.terminal_seen)
        kinds = [e.kind for e in events]
        self.assertIn("pi_lifecycle", kinds)
        self.assertNotIn("pi_terminal", kinds)

    def test_agent_end_still_extracted_for_audit(self):
        parser = PiEventParser()
        events = parser.feed_line(
            '{"type": "agent_end", "willRetry": false, "messages": []}'
        )
        lifecycle_events = [e for e in events if e.kind == "pi_lifecycle"]
        self.assertTrue(len(lifecycle_events) > 0)
        self.assertEqual(lifecycle_events[0].payload.get("type"), "agent_end")

    def test_agent_settled_recorded_separately(self):
        """agent_settled is recorded as raw lifecycle, not as trusted terminal."""
        parser = PiEventParser()
        events = parser.feed_line('{"type": "agent_settled"}')
        # Should be recorded as pi_agent_settled_raw, NOT pi_terminal
        kinds = [e.kind for e in events]
        self.assertIn("pi_agent_settled_raw", kinds)
        # terminal_seen should NOT be set by raw agent_settled
        # (trusted agent_settled_observed comes from platform extension)
        self.assertFalse(parser.terminal_seen)

    def test_message_start_records_model_step(self):
        """Each message_start with assistant role should be tracked."""
        parser = PiEventParser(step_tracker=StepTracker())
        parser.feed_line(
            '{"type": "message_start", "message": {"role": "assistant", "provider": "test", "model": "m1"}}'
        )
        self.assertEqual(parser.step_tracker.model_step_count, 1)

    def test_two_message_starts_count_as_two_model_steps(self):
        parser = PiEventParser(step_tracker=StepTracker())
        # First model step
        parser.feed_line(
            '{"type": "message_start", "message": {"role": "assistant", "provider": "test", "model": "m1"}}'
        )
        # Tool call between
        parser.feed_line(
            '{"type": "message_update", "assistantMessageEvent": {"type": "tool_execution_start", "toolName": "read"}}'
        )
        parser.feed_line(
            '{"type": "message_update", "assistantMessageEvent": {"type": "tool_execution_end", "toolName": "read"}}'
        )
        # Second model step
        parser.feed_line(
            '{"type": "message_start", "message": {"role": "assistant", "provider": "test", "model": "m1"}}'
        )
        self.assertEqual(parser.step_tracker.model_step_count, 2)

    def test_thinking_deltas_dont_add_model_steps(self):
        parser = PiEventParser(step_tracker=StepTracker())
        parser.feed_line(
            '{"type": "message_start", "message": {"role": "assistant", "provider": "test", "model": "m1"}}'
        )
        for _ in range(20):
            parser.feed_line(
                '{"type": "message_update", "assistantMessageEvent": {"type": "thinking_delta", "delta": "thinking..."}}'
            )
        self.assertEqual(parser.step_tracker.model_step_count, 1)

    def test_message_end_records_stop_reason(self):
        parser = PiEventParser(step_tracker=StepTracker())
        parser.feed_line(
            '{"type": "message_start", "message": {"role": "assistant", "provider": "test", "model": "m1"}}'
        )
        parser.feed_line(
            '{"type": "message_end", "message": {"role": "assistant", "stopReason": "stop", "content": [{"type": "text", "text": "done"}]}}'
        )
        self.assertEqual(parser.step_tracker.last_stop_reason, "stop")
        self.assertTrue(parser.terminal_seen)

    def test_message_end_with_tool_use_records_stop_reason(self):
        parser = PiEventParser(step_tracker=StepTracker())
        parser.feed_line(
            '{"type": "message_start", "message": {"role": "assistant", "provider": "test", "model": "m1"}}'
        )
        parser.feed_line(
            '{"type": "message_end", "message": {"role": "assistant", "stopReason": "toolUse", "content": []}}'
        )
        self.assertEqual(parser.step_tracker.last_stop_reason, "toolUse")

    def test_tool_events_recorded_as_tool_steps(self):
        parser = PiEventParser(step_tracker=StepTracker())
        parser.feed_line(
            '{"type": "message_start", "message": {"role": "assistant", "provider": "test", "model": "m1"}}'
        )
        parser.feed_line(
            '{"type": "tool_execution_start", "toolName": "read", "toolCallId": "tc1"}'
        )
        parser.feed_line(
            '{"type": "tool_execution_end", "toolName": "read", "toolCallId": "tc1", "status": "success"}'
        )
        self.assertEqual(parser.step_tracker.tool_call_count, 1)


class PiRunResultV2Tests(unittest.TestCase):
    """PiRunResult should carry step tracker and settled status for v2."""

    def test_run_result_has_step_tracker(self):
        from app.pi_stream import PiRunResultV2
        tracker = StepTracker()
        result = PiRunResultV2(
            attempt_status="succeeded",
            final_text="test",
            session_id="sess1",
            return_code=0,
            error_summary="",
            step_tracker=tracker,
            agent_settled_raw_seen=True,
            agent_settled_observed=False,
            last_stop_reason="stop",
        )
        self.assertIsInstance(result.step_tracker, StepTracker)
        self.assertTrue(result.agent_settled_raw_seen)
        self.assertFalse(result.agent_settled_observed)

    def test_run_result_has_last_stop_reason(self):
        from app.pi_stream import PiRunResultV2
        result = PiRunResultV2(
            attempt_status="succeeded",
            final_text="test",
            session_id="sess1",
            return_code=0,
            error_summary="",
            step_tracker=StepTracker(),
            agent_settled_raw_seen=False,
            agent_settled_observed=False,
            last_stop_reason="stop",
        )
        self.assertEqual(result.last_stop_reason, "stop")


if __name__ == "__main__":
    unittest.main()
