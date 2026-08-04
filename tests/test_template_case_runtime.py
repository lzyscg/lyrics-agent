from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from collections import defaultdict
from collections import deque
from pathlib import Path

from app.orchestrator import CaseManager
from app.pi_stream import PiRunResult
from app.runtime_bundle import verify_bundle
from app.runtime_bundle import digest_tree
from tests.test_template_registry import build_template
from tests.test_template_registry import write_json


MODEL_CATALOG = {
    "models": [
        {
            "provider": "opencode",
            "model": "deepseek-v4-flash",
            "model_id": "opencode/deepseek-v4-flash",
            "thinking": True,
            "configured": True,
        }
    ],
    "configured_providers": ["opencode"],
    "thinking_levels": ["off", "minimal", "low", "medium", "high", "xhigh", "max"],
}


class StaticCatalog:
    def snapshot(self):
        return MODEL_CATALOG


def sup(action: str, message: str = "继续") -> str:
    return f"# SupervisorResult v1\nACTION: {action}\nMESSAGE:\n{message}"


GOLDEN = "我的那个心上人"
VALID_LYRIC = """山风吹过青石坡
阿妹河边洗衣裳
木槌声声催日落
心里头想那个我的郎

歌声越过清清水
妹把衣裳放石旁
抬头应他山中调
两岸回声绕山梁

我的那个心上人
你在对岸等月光
我把心声唱给你
木叶轻轻落水上

我的那个心上人
今夜歌声作桥梁
明朝同走青石路
山花开满旧村庄"""


def gen(lyric: str) -> str:
    return f"# GenerationResult v1\nSUMMARY:\n完成歌词\nLYRIC:\n{lyric}"


def approve() -> str:
    return (
        "# ReviewResult v1\nDECISION: APPROVE\nAFFECTED_LINES: NONE\n"
        "SCOPE: NONE\nEVIDENCE:\n风格与内容均通过"
    )


class ScriptedRunner:
    def __init__(self, *, generations: list[str] | None = None) -> None:
        self.responses = {
            "supervisor": deque(
                [
                    sup("SEND_GENERATOR"),
                    sup("SEND_REVIEWER"),
                    sup("SEND_REVIEWER"),
                    sup("DELIVER"),
                ]
            ),
            "generator": deque(generations or [gen(VALID_LYRIC)]),
            "reviewer": deque([approve()]),
        }
        self.calls = defaultdict(list)

    async def run(self, **kwargs):
        role = kwargs["role"]
        self.calls[role].append(kwargs)
        text = self.responses[role].popleft()
        return PiRunResult("succeeded", text, kwargs["session_id"], 0)

    async def stop(self, token: str) -> bool:
        return True


class PauseAtGenerator:
    def __init__(self) -> None:
        self.calls = defaultdict(list)
        self.generator_started = asyncio.Event()
        self.release = asyncio.Event()

    async def run(self, **kwargs):
        role = kwargs["role"]
        self.calls[role].append(kwargs)
        if role == "supervisor":
            text = sup("SEND_GENERATOR", "按模板生成")
            return PiRunResult("succeeded", text, kwargs["session_id"], 0)
        self.generator_started.set()
        await self.release.wait()
        return PiRunResult("known_failed", "", kwargs["session_id"], 1)

    async def stop(self, token: str) -> bool:
        self.release.set()
        return True


class PauseAtSupervisor:
    def __init__(self) -> None:
        self.calls = defaultdict(list)
        self.supervisor_started = asyncio.Event()
        self.release = asyncio.Event()

    async def run(self, **kwargs):
        role = kwargs["role"]
        self.calls[role].append(kwargs)
        if role != "supervisor":
            raise AssertionError("快照损坏后不得调用下一个 Agent")
        self.supervisor_started.set()
        await self.release.wait()
        text = sup("SEND_GENERATOR", "按模板生成")
        return PiRunResult("succeeded", text, kwargs["session_id"], 0)

    async def stop(self, token: str) -> bool:
        self.release.set()
        return True


class TemplateCaseRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_draft_evaluation_completes_without_production_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            templates_root = root / "templates"
            build_template(
                templates_root,
                "young-contemporary",
                status="draft",
                recommended_model="opencode/deepseek-v4-flash",
            )
            manager = CaseManager(
                str(root / "evaluations"),
                model_catalog=StaticCatalog(),
                templates_root=templates_root,
            )
            manager.runner = ScriptedRunner()

            case = await manager.create_template_evaluation_case(
                {
                    "template_id": "young-contemporary",
                    "template_version": "v1",
                    "inputs": {
                        "reference_lyrics": "测试对标",
                        "golden_line": GOLDEN,
                    },
                }
            )
            await asyncio.wait_for(case.task, timeout=3)

            self.assertEqual(case.case_kind, "template_evaluation")
            self.assertEqual(case.status.value, "evaluation_complete")
            self.assertEqual(case.phase, "evaluation_complete")
            self.assertEqual(case.final_lyric, VALID_LYRIC)
            routes = [
                event["payload"]
                for event in case.journal.events
                if event["event_type"] == "route"
            ]
            self.assertNotIn(
                "delivery",
                [item["target"] for item in routes],
            )
            self.assertIn(
                "evaluation_result",
                [item["target"] for item in routes],
            )

    async def test_restart_restores_template_case_from_private_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            templates_root = root / "templates"
            template_dir = build_template(
                templates_root,
                "mountain-song",
                status="active",
                recommended_model="opencode/deepseek-v4-flash",
            )
            manager = CaseManager(
                str(root / "cases"),
                model_catalog=StaticCatalog(),
                templates_root=templates_root,
            )
            runner = PauseAtGenerator()
            manager.runner = runner
            case = await manager.create_template_case(
                {
                    "template_id": "mountain-song",
                    "inputs": {"reference_lyrics": "测试素材"},
                }
            )
            await asyncio.wait_for(runner.generator_started.wait(), timeout=2)
            await manager.cancel_case(case.case_id)
            await asyncio.wait_for(case.task, timeout=2)
            (
                template_dir / "versions" / "v1" / "prompts" / "generator.md"
            ).write_text("全局模板已被后续修改\n", encoding="utf-8")

            restored_manager = CaseManager(
                str(root / "cases"),
                model_catalog=StaticCatalog(),
                templates_root=templates_root,
            )
            restored = restored_manager.cases[case.case_id]

            self.assertEqual(restored.case_kind, "template_production")
            self.assertEqual(restored.template_id, "mountain-song")
            self.assertEqual(restored.template_digest, case.template_digest)
            self.assertEqual(restored.status.value, "cancelled")
            self.assertIn(
                "生成风格",
                restored.role_profiles["generator"].style_prompt,
            )
            self.assertNotIn(
                "全局模板已被后续修改",
                restored.role_profiles["generator"].style_prompt,
            )
            self.assertTrue(
                restored.role_profiles["generator"].skill_path.startswith(
                    str(restored.case_dir / "runtime_bundle")
                )
            )

    async def test_template_gate_failure_returns_after_supervisor_authorization(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            templates_root = root / "templates"
            template_dir = build_template(
                templates_root,
                "mountain-song",
                status="active",
                recommended_model="opencode/deepseek-v4-flash",
            )
            version_dir = template_dir / "versions" / "v1"
            validator = version_dir / "validators" / "validator.py"
            validator.parent.mkdir()
            validator.write_text(
                """import json, sys
p = json.load(sys.stdin)
lines = [line for line in p["lyric"].splitlines() if line.strip()]
bad = "木槌" in lines[2]
json.dump({"checks":[{"id":"line3_style","passed":not bad,"evidence":"第3行不得使用木槌","affected_lines":[3] if bad else [],"scope":"local"}]}, sys.stdout, ensure_ascii=False)
""",
                encoding="utf-8",
            )
            manifest_path = version_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["validator"] = "validators/validator.py"
            write_json(manifest_path, manifest)
            attestation = template_dir / "acceptance" / "v1" / "attestation.json"
            write_json(
                attestation,
                {
                    "template_id": "mountain-song",
                    "template_version": "v1",
                    "template_digest": digest_tree(version_dir),
                    "status": "active",
                },
            )
            repaired = VALID_LYRIC.replace(
                "木槌声声催日落",
                "斜阳照过青石坡",
            )
            manager = CaseManager(
                str(root / "cases"),
                model_catalog=StaticCatalog(),
                templates_root=templates_root,
            )
            runner = ScriptedRunner(
                generations=[gen(VALID_LYRIC), gen(repaired)]
            )
            runner.responses["supervisor"] = deque(
                [
                    sup("SEND_GENERATOR"),
                    sup("SEND_REVIEWER"),
                    sup("SEND_GENERATOR"),
                    sup("SEND_REVIEWER"),
                    sup("SEND_REVIEWER"),
                    sup("DELIVER"),
                ]
            )
            manager.runner = runner

            case = await manager.create_template_case(
                {
                    "template_id": "mountain-song",
                    "inputs": {
                        "reference_lyrics": "河边洗衣隔岸对歌",
                        "golden_line": GOLDEN,
                    },
                }
            )
            await asyncio.wait_for(case.task, timeout=3)

            self.assertEqual(case.status.value, "delivered")
            self.assertEqual(len(runner.calls["supervisor"]), 6)
            self.assertEqual(len(runner.calls["generator"]), 2)
            self.assertEqual(
                runner.calls["generator"][0]["session_id"],
                runner.calls["generator"][1]["session_id"],
            )
            ticket = runner.calls["generator"][1]["task_prompt"]
            self.assertIn("仅允许修改第 3 行", ticket)
            self.assertEqual(
                case.hard_validation["repair_scope"]["changed_lines"],
                [3],
            )
            gate_routes = [
                (index, event)
                for index, event in enumerate(case.journal.events)
                if event["event_type"] == "route"
                and event["payload"]["source"] == "gate"
                and event["payload"]["target"] in {"supervisor", "generator"}
            ]
            self.assertEqual(gate_routes[0][1]["payload"]["target"], "supervisor")
            gate_to_supervisor = gate_routes[0][0]
            supervisor_authorization = next(
                index
                for index, event in enumerate(case.journal.events)
                if index > gate_to_supervisor
                and event["event_type"] == "message_completed"
                and event["payload"]["role"] == "supervisor"
                and event["payload"]["final_output"] == sup("SEND_GENERATOR")
            )
            repair_route = next(
                index
                for index, event in enumerate(case.journal.events)
                if index > supervisor_authorization
                and event["event_type"] == "route"
                and event["payload"]["source"] == "gate"
                and event["payload"]["target"] == "generator"
                and event["payload"]["kind"] == "repair"
            )
            self.assertLess(gate_to_supervisor, supervisor_authorization)
            self.assertLess(supervisor_authorization, repair_route)
            self.assertEqual(
                [
                    event
                    for index, event in gate_routes
                    if index < supervisor_authorization
                    and event["payload"]["target"] == "generator"
                ],
                [],
            )

    async def test_template_flow_runs_public_gate_then_cold_review_and_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            templates_root = root / "templates"
            build_template(
                templates_root,
                "mountain-song",
                status="active",
                recommended_model="opencode/deepseek-v4-flash",
            )
            manager = CaseManager(
                str(root / "cases"),
                model_catalog=StaticCatalog(),
                templates_root=templates_root,
            )
            runner = ScriptedRunner()
            manager.runner = runner

            case = await manager.create_template_case(
                {
                    "template_id": "mountain-song",
                    "inputs": {
                        "reference_lyrics": "河边洗衣隔岸对歌",
                        "golden_line": GOLDEN,
                        "avoid_terms": ["永远"],
                    },
                }
            )
            await asyncio.wait_for(case.task, timeout=3)

            self.assertEqual(case.status.value, "delivered")
            self.assertTrue(case.hard_validation["pass"])
            self.assertEqual(case.template_gate["status"], "not_configured")
            self.assertTrue(case.template_gate["pass"])
            self.assertEqual(len(runner.calls["reviewer"]), 1)
            self.assertIn("审核标准", runner.calls["reviewer"][0]["system_prompt"])
            reviewer_session = runner.calls["reviewer"][0]["session_id"]
            self.assertIn("__reviewer__v1__", reviewer_session)
            routes = [
                event["payload"]
                for event in case.journal.events
                if event["event_type"] == "route"
            ]
            self.assertIn(
                ("supervisor", "reviewer"),
                [(item["source"], item["target"]) for item in routes],
            )

    async def test_case_freezes_template_snapshot_skill_prompt_and_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            templates_root = root / "templates"
            template_dir = build_template(
                templates_root,
                "mountain-song",
                status="active",
                recommended_model="opencode/deepseek-v4-flash",
            )
            manager = CaseManager(
                str(root / "cases"),
                model_catalog=StaticCatalog(),
                templates_root=templates_root,
            )
            runner = PauseAtGenerator()
            manager.runner = runner

            case = await manager.create_template_case(
                {
                    "template_id": "mountain-song",
                    "inputs": {
                        "reference_lyrics": "河边洗衣隔岸对歌",
                        "golden_line": "",
                        "imagery": ["月光", " 月光 "],
                        "avoid_terms": ["永远"],
                        "rhyme": "ang",
                    },
                    "max_repairs": 3,
                }
            )
            await asyncio.wait_for(runner.generator_started.wait(), timeout=2)

            metadata = json.loads(
                (case.case_dir / "input.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["case_kind"], "template_production")
            self.assertEqual(metadata["creation_schema_version"], "template-case-v1")
            self.assertEqual(metadata["template_id"], "mountain-song")
            self.assertEqual(metadata["template_version"], "v1")
            self.assertNotIn("golden_line", metadata["input"])
            self.assertEqual(metadata["input"]["imagery"], ["月光"])
            self.assertTrue(
                verify_bundle(case.case_dir / "runtime_bundle", metadata["bundle_digest"])
            )
            generator_call = runner.calls["generator"][0]
            expected_skill = (
                case.case_dir / "runtime_bundle" / "skills" / "generator" / "SKILL.md"
            )
            self.assertEqual(
                generator_call["role_profile"].skill_path,
                str(expected_skill),
            )
            self.assertIn("生成风格", generator_call["system_prompt"])
            self.assertIn("## 可用 Skill", generator_call["system_prompt"])
            self.assertIn(
                "可通过受限 read 工具按需加载完整正文",
                generator_call["system_prompt"],
            )
            self.assertNotIn(
                "当前 Case 实际加载并冻结的 Skill 完整内容",
                generator_call["system_prompt"],
            )
            self.assertNotIn(str(template_dir), generator_call["system_prompt"])
            state = case.public_state()
            self.assertEqual(state["template_id"], "mountain-song")
            self.assertEqual(state["template_version"], "v1")
            self.assertEqual(state["task_style"], "mountain-song/v1")
            self.assertEqual(state["template_digest"], metadata["bundle_digest"])

            await manager.cancel_case(case.case_id)
            await asyncio.wait_for(case.task, timeout=2)

    async def test_tampered_snapshot_is_quarantined_before_next_agent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            templates_root = root / "templates"
            build_template(
                templates_root,
                "mountain-song",
                status="active",
                recommended_model="opencode/deepseek-v4-flash",
            )
            manager = CaseManager(
                str(root / "cases"),
                model_catalog=StaticCatalog(),
                templates_root=templates_root,
            )
            runner = PauseAtSupervisor()
            manager.runner = runner

            case = await manager.create_template_case(
                {
                    "template_id": "mountain-song",
                    "inputs": {"reference_lyrics": "测试素材"},
                }
            )
            await asyncio.wait_for(runner.supervisor_started.wait(), timeout=2)
            skill = case.case_dir / "runtime_bundle" / "skills" / "generator" / "SKILL.md"
            skill.chmod(0o600)
            skill.write_text("# tampered\n", encoding="utf-8")
            runner.release.set()
            await asyncio.wait_for(case.task, timeout=2)

            self.assertEqual(case.status.value, "quarantined")
            self.assertEqual(runner.calls["generator"], [])
            self.assertEqual(case.public_state()["blocking"]["code"], "template_snapshot_invalid")


if __name__ == "__main__":
    unittest.main()
