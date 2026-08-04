from __future__ import annotations

import importlib
import os
import tempfile
import textwrap
import unittest
from pathlib import Path


def load_gate(testcase: unittest.TestCase):
    try:
        return importlib.import_module("app.template_gate")
    except ModuleNotFoundError:
        testcase.fail("app.template_gate 尚未实现")


def validator_script(root: Path, body: str) -> Path:
    path = root / "validator.py"
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


INPUT = {
    "template_inputs": {"reference_lyrics": "测试物料"},
    "lyrics": "第一行",
    "content_version": 1,
    "public_gate": {"pass": True},
}


class TemplateGateRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_recomputes_failed_result_from_real_checks(self):
        module = load_gate(self)
        with tempfile.TemporaryDirectory() as directory:
            script = validator_script(
                Path(directory),
                """
                import json
                import sys
                json.load(sys.stdin)
                print(json.dumps({
                    "pass": False,
                    "checks": [{
                        "id": "young_scene",
                        "passed": False,
                        "evidence": "第3行只有口号没有场景",
                        "affected_lines": [3],
                        "scope": "local"
                    }]
                }, ensure_ascii=False))
                """,
            )

            result = await module.TemplateGateRunner(timeout_seconds=2).run(script, INPUT)

            self.assertFalse(result.passed)
            self.assertEqual(result.affected_lines, (3,))
            self.assertEqual(result.scope, "local")
            self.assertEqual(result.checks[0]["id"], "young_scene")

    async def test_empty_checks_and_inconsistent_self_report_fail_closed(self):
        module = load_gate(self)
        fixtures = [
            'print(\'{"pass": true, "checks": []}\')',
            """
            import json
            print(json.dumps({
                "pass": True,
                "checks": [{
                    "id": "style",
                    "passed": False,
                    "evidence": "失败",
                    "affected_lines": [2],
                    "scope": "local"
                }]
            }))
            """,
        ]
        with tempfile.TemporaryDirectory() as directory:
            for index, body in enumerate(fixtures):
                with self.subTest(index=index):
                    script = validator_script(Path(directory), body)
                    with self.assertRaises(module.TemplateGateFault) as raised:
                        await module.TemplateGateRunner(timeout_seconds=2).run(script, INPUT)
                    self.assertEqual(raised.exception.code, "template_gate_invalid_output")

    async def test_timeout_and_output_limit_are_distinct_blocking_codes(self):
        module = load_gate(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            slow = validator_script(
                root,
                """
                import time
                time.sleep(2)
                """,
            )
            with self.assertRaises(module.TemplateGateFault) as timeout:
                await module.TemplateGateRunner(timeout_seconds=0.05).run(slow, INPUT)
            self.assertEqual(timeout.exception.code, "template_gate_timeout")

            noisy = validator_script(
                root,
                """
                print("x" * 4096)
                """,
            )
            with self.assertRaises(module.TemplateGateFault) as output:
                await module.TemplateGateRunner(
                    timeout_seconds=2,
                    output_limit_bytes=512,
                ).run(noisy, INPUT)
            self.assertEqual(output.exception.code, "template_gate_output_limit")

    async def test_worker_environment_does_not_inherit_application_secret(self):
        module = load_gate(self)
        with tempfile.TemporaryDirectory() as directory:
            script = validator_script(
                Path(directory),
                """
                import json
                import os
                import sys
                json.load(sys.stdin)
                leaked = bool(os.environ.get("PI_TEMPLATE_TEST_SECRET"))
                print(json.dumps({
                    "checks": [{
                        "id": "minimal_env",
                        "passed": not leaked,
                        "evidence": "secret inherited" if leaked else "clean",
                        "affected_lines": [1] if leaked else [],
                        "scope": "local"
                    }]
                }))
                """,
            )
            previous = os.environ.get("PI_TEMPLATE_TEST_SECRET")
            os.environ["PI_TEMPLATE_TEST_SECRET"] = "must-not-leak"
            try:
                result = await module.TemplateGateRunner(timeout_seconds=2).run(script, INPUT)
            finally:
                if previous is None:
                    os.environ.pop("PI_TEMPLATE_TEST_SECRET", None)
                else:
                    os.environ["PI_TEMPLATE_TEST_SECRET"] = previous

            self.assertTrue(result.passed)
            self.assertEqual(result.checks[0]["evidence"], "clean")


class TemplateBlockingActionTests(unittest.TestCase):
    def test_blocking_codes_cannot_expand_into_generic_agent_continue(self):
        state = importlib.import_module("app.state")
        self.assertTrue(
            hasattr(state, "blocking_allowed_actions"),
            "blocking action matrix 尚未实现",
        )

        self.assertEqual(
            state.blocking_allowed_actions("template_gate_timeout"),
            ("retry_gate", "cancel"),
        )
        self.assertEqual(
            state.blocking_allowed_actions("provider_failure"),
            ("retry_agent", "cancel"),
        )
        self.assertEqual(
            state.blocking_allowed_actions("repair_budget_exhausted"),
            ("provide_human_decision", "cancel"),
        )
        self.assertEqual(
            state.blocking_allowed_actions("template_snapshot_invalid"),
            (),
        )
        self.assertEqual(state.blocking_allowed_actions("unknown"), ("cancel",))

    def test_evaluation_and_quarantine_are_terminal_states(self):
        state = importlib.import_module("app.state")
        self.assertTrue(
            hasattr(state.CaseStatus, "EVALUATION_COMPLETE")
            and hasattr(state.CaseStatus, "QUARANTINED"),
            "模板 Case 终态尚未实现",
        )
        self.assertEqual(state.CASE_TRANSITIONS[state.CaseStatus.EVALUATION_COMPLETE], set())
        self.assertEqual(state.CASE_TRANSITIONS[state.CaseStatus.QUARANTINED], set())
        self.assertIn(
            state.CaseStatus.EVALUATION_COMPLETE,
            state.CASE_TRANSITIONS[state.CaseStatus.RUNNING],
        )
        self.assertIn(
            state.CaseStatus.QUARANTINED,
            state.CASE_TRANSITIONS[state.CaseStatus.RUNNING],
        )


if __name__ == "__main__":
    unittest.main()
