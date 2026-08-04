from __future__ import annotations

import json
import asyncio
import os
import tempfile
import unittest
import warnings
from pathlib import Path

warnings.filterwarnings(
    "ignore",
    message="Using `httpx` with `starlette.testclient` is deprecated",
    category=Warning,
)

from fastapi.testclient import TestClient

from app.journal import CaseJournal
from app.orchestrator import CaseManager, CaseRuntime
from app.portable_config import PortableModelOverride
from app.server import app
from tests.test_template_registry import build_template


MODEL_CATALOG = {
    "models": [
        {
            "provider": "opencode",
            "model": "deepseek-v4-pro",
            "model_id": "opencode/deepseek-v4-pro",
            "thinking": True,
            "configured": True,
        },
        {
            "provider": "opencode",
            "model": "deepseek-v4-flash",
            "model_id": "opencode/deepseek-v4-flash",
            "thinking": True,
            "configured": True,
        },
    ],
    "configured_providers": ["opencode"],
    "thinking_levels": ["off", "minimal", "low", "medium", "high", "xhigh", "max"],
}


class StaticCatalog:
    def snapshot(self):
        return MODEL_CATALOG


class RuntimeDrainApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        app.state.manager = CaseManager(self.temp.name, model_catalog=StaticCatalog())
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.token = "instance-token-for-test"
        self.old = os.environ.get("PI_INSTANCE_TOKEN")
        os.environ["PI_INSTANCE_TOKEN"] = self.token

    def tearDown(self):
        if self.old is None:
            os.environ.pop("PI_INSTANCE_TOKEN", None)
        else:
            os.environ["PI_INSTANCE_TOKEN"] = self.old

    def test_drain_hides_token_and_blocks_both_case_creation_methods(self):
        for supplied in (None, "wrong-token"):
            response = self.client.post("/api/runtime/drain", headers={} if supplied is None else {"X-Pi-Instance-Token": supplied})
            self.assertEqual(response.status_code, 404)
            self.assertNotIn(self.token, response.text)
        response = self.client.post("/api/runtime/drain", headers={"X-Pi-Instance-Token": self.token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["running_case_ids"], [])
        self.assertFalse(app.state.manager.accepting_cases)
        with self.assertRaisesRegex(RuntimeError, "停止"):
            asyncio.run(app.state.manager.create_case({}))
        with self.assertRaisesRegex(RuntimeError, "停止"):
            asyncio.run(app.state.manager.create_template_case({}))

    def test_cancel_drain_reopens_creation(self):
        headers = {"X-Pi-Instance-Token": self.token}
        self.client.post("/api/runtime/drain", headers=headers)
        response = self.client.post("/api/runtime/cancel-drain", headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["accepting_cases"])


class ServerModelSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        app.state.manager = CaseManager(self.temp.name, model_catalog=StaticCatalog())
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def payload(self):
        return {
            "reference_lyrics": "河边洗衣隔岸对歌",
            "golden_line": "我的那个心上人",
            "style": "山歌民歌",
            "requirements": "",
            "forbidden_words": "",
            "max_repairs": 3,
        }

    def test_models_endpoint_returns_catalog_and_defaults_without_secrets(self):
        response = self.client.get("/api/models")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            body["defaults"]["generator"]["model"],
            "opencode/deepseek-v4-flash",
        )
        self.assertEqual(body["configured_providers"], ["opencode"])
        self.assertNotIn("secret", response.text.lower())
        self.assertNotIn("api_key", response.text.lower())

    def test_portable_models_endpoint_locks_matching_model_and_hides_key(self):
        override = PortableModelOverride.from_environ(
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "deepseek-v4-flash",
                "OPENCODE_API_KEY": "portable-secret",
            }
        )
        app.state.manager = CaseManager(
            self.temp.name,
            model_catalog=StaticCatalog(),
            model_override=override,
        )

        response = self.client.get("/api/models")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual([item["model_id"] for item in body["models"]], ["opencode/deepseek-v4-flash"])
        self.assertEqual(body["configured_providers"], ["opencode"])
        self.assertTrue(body["selection_locked"])
        self.assertEqual(body["portable_config"]["model_id"], "opencode/deepseek-v4-flash")
        self.assertNotIn("portable-secret", response.text)

    def test_portable_models_endpoint_rejects_missing_or_unconfigured_model(self):
        override = PortableModelOverride("opencode", "missing", True)
        app.state.manager = CaseManager(
            self.temp.name,
            model_catalog=StaticCatalog(),
            model_override=override,
        )

        response = self.client.get("/api/models")

        self.assertEqual(response.status_code, 503)

    def test_portable_mode_rejects_explicit_case_model_selection_before_writing(self):
        override = PortableModelOverride("opencode", "deepseek-v4-flash", True)
        app.state.manager = CaseManager(
            self.temp.name,
            model_catalog=StaticCatalog(),
            model_override=override,
        )
        before = list(self.root.iterdir())

        response = self.client.post(
            "/api/cases",
            json={
                **self.payload(),
                "agent_config": {
                    "supervisor": {"model": "opencode/deepseek-v4-pro", "thinking": "high"},
                    "generator": {"model": "opencode/deepseek-v4-pro", "thinking": "high"},
                    "reviewer": {"model": "opencode/deepseek-v4-pro", "thinking": "high"},
                },
            },
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(list(self.root.iterdir()), before)

    def test_page_exposes_model_catalog_recovery_action(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn('id="retryModelsBtn"', response.text)
        self.assertIn("重新加载模型", response.text)

    def test_page_exposes_template_driven_composer_regions(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        for element_id in (
            "templateCatalog",
            "templateFields",
            "templateVersion",
            "templateFormError",
        ):
            self.assertIn(f'id="{element_id}"', response.text)
        self.assertNotIn('id="requirements"', response.text)
        self.assertNotIn('id="forbidden"', response.text)

    def test_page_exposes_separate_four_step_template_wizard(self):
        response = self.client.get("/tasks/new")

        self.assertEqual(response.status_code, 200)
        for element_id in (
            "createStepTemplate",
            "createStepInputs",
            "createStepModels",
            "createStepConfirm",
            "createNextBtn",
            "createBackBtn",
            "createSubmitBtn",
        ):
            self.assertIn(f'id="{element_id}"', response.text)
        self.assertNotIn('<details class="composer', response.text)

    def test_page_shell_has_case_artifact_info_and_template_regions(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        for element_id in (
            "finalDeliveryLyric",
            "copyFinalLyricBtn",
            "exportFinalLyricBtn",
            "lyricVersionTimeline",
            "lyricVersionBody",
            "lyricLineDiff",
            "reviewSessionHistory",
            "frozenLineGate",
            "caseInputSummary",
            "caseRuntimeSnapshot",
            "templateList",
            "templateDetail",
        ):
            self.assertIn(f'id="{element_id}"', response.text)

    def test_spa_routes_return_the_ui_shell(self):
        for path in (
            "/tasks",
            "/tasks/new",
            "/cases/case-demo",
            "/templates",
            "/templates/mountain-song",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn('id="appShell"', response.text)

    def test_case_catalog_is_summary_only(self):
        self.client.app.state.manager.case_index.upsert(
            {
                "case_id": "case-20260729-summary-only",
                "case_kind": "template_production",
                "creation_schema_version": "template-case-v1",
                "task_title": "摘要任务",
                "status": "delivered",
                "phase": "delivered",
                "content_version": 2,
                "template_id": "mountain-song",
                "template_version": "v1",
                "task_style": "mountain-song/v1",
                "repair_count": 1,
                "max_repairs": 3,
                "turn_count": 5,
                "current_role": None,
                "blocking_code": None,
                "updated_at": "2026-07-29T08:00:00+00:00",
            }
        )

        response = self.client.get("/api/cases")

        self.assertEqual(response.status_code, 200)
        row = next(item for item in response.json() if item["case_id"].endswith("summary-only"))
        self.assertEqual(row["task_title"], "摘要任务")
        for private in (
            "lyrics",
            "final_lyric",
            "review",
            "hard_validation",
            "agent_config",
            "inputs",
        ):
            self.assertNotIn(private, row)

    def test_case_catalog_hides_private_state_for_loaded_case(self):
        case_id = "case-20260729-loaded-summary"
        case_dir = self.root / case_id
        case = CaseRuntime(
            case_id=case_id,
            case_dir=case_dir,
            input={"golden_line": "加载中的摘要任务", "reference_lyrics": "私有参考歌词"},
            max_repairs=3,
            journal=CaseJournal(case_dir, case_id),
            role_profiles={},
            role_config_source="test",
            template_id="mountain-song",
            template_version="v1",
        )
        self.client.app.state.manager.cases[case_id] = case
        self.client.app.state.manager.case_index.upsert(
            {
                "case_id": case_id,
                "case_kind": "template_production",
                "creation_schema_version": "template-case-v1",
                "task_title": "加载中的摘要任务",
                "status": "running",
                "phase": "initial",
            }
        )

        response = self.client.get("/api/cases")

        self.assertEqual(response.status_code, 200)
        row = next(item for item in response.json() if item["case_id"] == case_id)
        self.assertEqual(row["task_title"], "加载中的摘要任务")
        for private in (
            "lyrics",
            "final_lyric",
            "review",
            "hard_validation",
            "agent_config",
            "inputs",
        ):
            self.assertNotIn(private, row)

    def test_case_catalog_quarantine_never_exposes_snapshot_path(self):
        case_id = "case-20260729-missing-snapshot-api"
        case_dir = self.root / case_id
        case_dir.mkdir()
        (case_dir / "input.json").write_text(
            json.dumps(
                {
                    "case_id": case_id,
                    "case_kind": "template_production",
                    "creation_schema_version": "template-case-v1",
                }
            ),
            encoding="utf-8",
        )
        self.client.app.state.manager.case_index.reconcile()

        response = self.client.get("/api/cases")

        self.assertEqual(response.status_code, 200)
        row = next(item for item in response.json() if item["case_id"] == case_id)
        serialized = json.dumps(response.json(), ensure_ascii=False)
        self.assertEqual(row["load_error_code"], "case_snapshot_missing")
        self.assertNotIn(str(self.root), serialized)
        self.assertNotIn("case.snapshot.json", serialized)

    def test_case_detail_includes_read_only_inputs_and_updated_at(self):
        case_id = "case-20260729-detail-inputs"
        case_dir = self.root / case_id
        case = CaseRuntime(
            case_id=case_id,
            case_dir=case_dir,
            input={"golden_line": "详情任务", "reference_lyrics": "详情参考歌词"},
            max_repairs=3,
            journal=CaseJournal(case_dir, case_id),
            role_profiles=self.client.app.state.manager.profile.roles,
            role_config_source="test",
        )
        event = asyncio.run(case.journal.append("case_created", {}, durable=True))
        self.client.app.state.manager.cases[case_id] = case

        response = self.client.get(f"/api/cases/{case_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["inputs"], case.input)
        self.assertEqual(response.json()["updated_at"], event["created_at"])

    def test_create_case_rejects_unknown_model_before_writing_case(self):
        selection = {
            "supervisor": {"model": "opencode/deepseek-v4-pro", "thinking": "high"},
            "generator": {"model": "missing/unknown", "thinking": "off"},
            "reviewer": {"model": "opencode/deepseek-v4-pro", "thinking": "high"},
        }
        before = list(self.root.iterdir())

        response = self.client.post(
            "/api/cases",
            json={**self.payload(), "agent_config": selection},
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(list(self.root.iterdir()), before)

    def test_create_case_requires_exact_three_role_contract(self):
        response = self.client.post(
            "/api/cases",
            json={
                **self.payload(),
                "agent_config": {
                    "supervisor": {
                        "model": "opencode/deepseek-v4-pro",
                        "thinking": "high",
                    }
                },
            },
        )

        self.assertEqual(response.status_code, 422)


class TemplateApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        templates = self.root / "templates"
        build_template(
            templates,
            "mountain-song",
            status="active",
            recommended_model="opencode/deepseek-v4-flash",
        )
        build_template(
            templates,
            "young-contemporary",
            status="draft",
            recommended_model="opencode/deepseek-v4-flash",
        )
        app.state.manager = CaseManager(
            str(self.root / "cases"),
            model_catalog=StaticCatalog(),
            templates_root=templates,
        )
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def test_public_template_catalog_hides_draft_and_private_content(self):
        response = self.client.get("/api/templates")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual([item["template_id"] for item in body], ["mountain-song"])
        self.assertEqual(
            set(body[0]),
            {
                "template_id",
                "display_name",
                "description",
                "status",
                "default_version",
                "development_version",
                "versions",
                "disabled_reason",
            },
        )
        self.assertEqual(
            set(body[0]["versions"][0]),
            {"version", "status", "input_schema", "recommended_models"},
        )
        self.assertNotIn(str(self.root), response.text)
        self.assertNotIn("生成风格", response.text)
        self.assertNotIn("审核标准", response.text)

        detail = self.client.get("/api/templates/mountain-song")
        version = self.client.get("/api/templates/mountain-song/versions/v1")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(version.status_code, 200)
        self.assertEqual(version.json()["template_version"], "v1")
        self.assertIn("input_schema", version.json())
        self.assertEqual(
            self.client.get("/api/templates/young-contemporary").status_code,
            404,
        )

    def test_active_template_version_exposes_safe_runtime_summary(self):
        response = self.client.get("/api/templates/mountain-song/versions/v1")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            set(body),
            {
                "template_id",
                "template_version",
                "status",
                "input_schema",
                "recommended_models",
                "has_validator",
                "template_sdk_version",
                "skill_chain",
                "acceptance",
            },
        )
        self.assertEqual(
            body["skill_chain"],
            [
                {
                    "role": "generator",
                    "name": "test-generator-skill",
                    "sha256": "a" * 64,
                },
                {
                    "role": "reviewer",
                    "name": "test-reviewer-skill",
                    "sha256": "b" * 64,
                },
            ],
        )
        self.assertEqual(
            set(body["acceptance"]),
            {"status", "template_digest", "case_ids", "note"},
        )
        self.assertEqual(body["acceptance"]["status"], "active")
        self.assertEqual(body["acceptance"]["case_ids"], ["case-safe-evidence"])
        self.assertEqual(body["acceptance"]["note"], "验收备注已记录")
        self.assertNotIn(str(self.root), response.text)
        for forbidden in (
            "source",
            "attestation_path",
            "report_path",
            "/private/runtime_bundle/prompt.md",
            "/private/reports/attestation.md",
            "sk-private-note",
            "sk-private-evidence",
        ):
            self.assertNotIn(forbidden, response.text.lower())

    def test_draft_template_cannot_request_runtime_summary(self):
        response = self.client.get("/api/templates/young-contemporary/versions/v1")

        self.assertEqual(response.status_code, 404)

    def test_development_catalog_includes_safe_draft_summary_only(self):
        response = self.client.get("/api/templates?include_development=true")

        self.assertEqual(response.status_code, 200)
        by_id = {item["template_id"]: item for item in response.json()}
        draft = by_id["young-contemporary"]
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["development_version"], "v1")
        self.assertEqual(draft["versions"], [{"version": "v1", "status": "draft"}])
        for forbidden in ("input_schema", "recommended_models", "skill", "prompt", "validator"):
            self.assertNotIn(forbidden, json.dumps(draft))

    def test_default_catalog_still_hides_draft_templates(self):
        response = self.client.get("/api/templates")

        self.assertEqual([item["template_id"] for item in response.json()], ["mountain-song"])

    def test_template_case_endpoint_fails_before_writing_for_invalid_input(self):
        before = list((self.root / "cases").glob("case-*"))

        response = self.client.post(
            "/api/template-cases",
            json={
                "template_id": "mountain-song",
                "inputs": {"golden_line": "缺少对标歌词"},
            },
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(list((self.root / "cases").glob("case-*")), before)


if __name__ == "__main__":
    unittest.main()
