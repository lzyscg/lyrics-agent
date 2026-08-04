from __future__ import annotations

import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_template_schema import VALID_SCHEMA


def load_registry(testcase: unittest.TestCase):
    try:
        return importlib.import_module("app.template_registry")
    except ModuleNotFoundError:
        testcase.fail("app.template_registry 尚未实现")


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def build_template(
    root: Path,
    template_id: str,
    *,
    status: str,
    include_attestation: bool = True,
    escaped_prompt: bool = False,
    recommended_model: str = "deepseek/deepseek-chat",
) -> Path:
    template_dir = root / template_id
    version_dir = template_dir / "versions" / "v1"
    skill_dir = version_dir / "skills"
    prompt_dir = version_dir / "prompts"
    (skill_dir / "generator").mkdir(parents=True)
    (skill_dir / "reviewer").mkdir(parents=True)
    prompt_dir.mkdir(parents=True)
    (skill_dir / "generator" / "SKILL.md").write_text("# generator\n", encoding="utf-8")
    (skill_dir / "reviewer" / "SKILL.md").write_text("# reviewer\n", encoding="utf-8")
    (prompt_dir / "generator.md").write_text("生成风格\n", encoding="utf-8")
    (prompt_dir / "reviewer.md").write_text("审核标准\n", encoding="utf-8")
    write_json(version_dir / "input.schema.json", VALID_SCHEMA)
    write_json(
        version_dir / "skill-sources.json",
        {
            "generator": [
                {
                    "name": "test-generator-skill",
                    "source": "skills/generator/SKILL.md",
                    "sha256": "a" * 64,
                }
            ],
            "reviewer": [
                {
                    "name": "test-reviewer-skill",
                    "source": "skills/reviewer/SKILL.md",
                    "sha256": "b" * 64,
                }
            ],
        },
    )
    write_json(
        version_dir / "manifest.json",
        {
            "template_id": template_id,
            "template_version": "v1",
            "input_schema": "input.schema.json",
            "skill_sources": "skill-sources.json",
            "roles": {
                "generator": {
                    "skill": "skills/generator/SKILL.md",
                    "prompt": "../outside.md" if escaped_prompt else "prompts/generator.md",
                },
                "reviewer": {
                    "skill": "skills/reviewer/SKILL.md",
                    "prompt": "prompts/reviewer.md",
                },
            },
            "validator": None,
            "recommended_models": {
                "supervisor": {"model": recommended_model, "thinking": "off"},
                "generator": {"model": recommended_model, "thinking": "off"},
                "reviewer": {"model": recommended_model, "thinking": "off"},
            },
            "template_sdk_version": "template-sdk-v1",
        },
    )
    release = {
        "template_id": template_id,
        "display_name": template_id,
        "description": "测试模板",
        "versions": {
            "v1": {
                "status": status,
                "attestation": "acceptance/v1/attestation.json" if status == "active" else None,
            }
        },
    }
    if status == "active":
        release["default_version"] = "v1"
    else:
        release["development_version"] = "v1"
    write_json(template_dir / "template.json", release)
    if status == "active" and include_attestation:
        from app.runtime_bundle import digest_tree

        write_json(
            template_dir / "acceptance" / "v1" / "attestation.json",
            {
                "template_id": template_id,
                "template_version": "v1",
                "template_digest": digest_tree(version_dir),
                "status": "active",
                "evidence": {
                    "evaluation_case_id": "case-safe-evidence",
                    "note": "/private/runtime_bundle/prompt.md api_key=sk-private-note",
                    "report_path": "/private/reports/attestation.md",
                    "provider_secret": "sk-private-evidence",
                },
            },
        )
    return template_dir


class TemplateRegistryTests(unittest.TestCase):
    def test_scan_isolates_invalid_template_and_hides_draft_by_default(self):
        module = load_registry(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            build_template(root, "mountain-song", status="active")
            build_template(root, "young-contemporary", status="draft")
            build_template(root, "broken-path", status="active", escaped_prompt=True)

            registry = module.TemplateRegistry(root)
            registry.scan()

            self.assertEqual(
                [item["template_id"] for item in registry.public_catalog()],
                ["mountain-song"],
            )
            development = {
                item["template_id"]: item for item in registry.public_catalog(include_development=True)
            }
            self.assertEqual(development["young-contemporary"]["status"], "draft")
            self.assertEqual(development["broken-path"]["status"], "disabled")
            self.assertIn("路径", development["broken-path"]["disabled_reason"])

    def test_active_template_without_attestation_is_disabled_not_service_fatal(self):
        module = load_registry(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            build_template(
                root,
                "missing-evidence",
                status="active",
                include_attestation=False,
            )
            build_template(root, "healthy", status="active")

            registry = module.TemplateRegistry(root)
            registry.scan()

            self.assertEqual(
                [item["template_id"] for item in registry.public_catalog()],
                ["healthy"],
            )
            disabled = {
                item["template_id"]: item for item in registry.public_catalog(include_development=True)
            }["missing-evidence"]
            self.assertEqual(disabled["status"], "disabled")
            self.assertIn("attestation", disabled["disabled_reason"])

    def test_active_template_attestation_must_bind_exact_runtime_digest(self):
        module = load_registry(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template_dir = build_template(root, "mountain-song", status="active")
            attestation = template_dir / "acceptance" / "v1" / "attestation.json"
            payload = json.loads(attestation.read_text(encoding="utf-8"))
            payload["template_digest"] = "0" * 64
            write_json(attestation, payload)

            registry = module.TemplateRegistry(root)
            registry.scan()

            record = registry.public_catalog(include_development=True)[0]
            self.assertEqual(record["status"], "disabled")
            self.assertIn("摘要", record["disabled_reason"])

    def test_active_template_normalizes_non_object_attestation_evidence(self):
        module = load_registry(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template_dir = build_template(root, "mountain-song", status="active")
            attestation_path = template_dir / "acceptance" / "v1" / "attestation.json"
            attestation = json.loads(attestation_path.read_text(encoding="utf-8"))
            attestation["evidence"] = ["not", "an", "object"]
            write_json(attestation_path, attestation)

            registry = module.TemplateRegistry(root)
            registry.scan()

            summary = registry.require_active("mountain-song", "v1").public_runtime_summary()
            self.assertEqual(
                summary["acceptance"],
                {
                    "status": "active",
                    "template_digest": attestation["template_digest"],
                    "case_ids": [],
                    "note": "",
                },
            )

    def test_cli_validate_reports_machine_readable_registry_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            build_template(root, "mountain-song", status="active")
            script = Path(__file__).resolve().parents[1] / "scripts" / "template_cli.py"

            result = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "scan",
                    "--templates-root",
                    str(root),
                    "--json",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["templates"][0]["template_id"], "mountain-song")
            self.assertEqual(payload["templates"][0]["status"], "active")

    def test_cli_exposes_offline_evaluate_and_activate_lifecycle(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "template_cli.py"

        result = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            timeout=10,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("evaluate", result.stdout)
        self.assertIn("activate", result.stdout)

    def test_activate_recomputes_evaluation_case_before_publishing(self):
        from app.runtime_bundle import copy_runtime_bundle, digest_tree

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            template_dir = build_template(
                root / "templates",
                "young-contemporary",
                status="draft",
            )
            version_dir = template_dir / "versions" / "v1"
            digest = digest_tree(version_dir)
            case_dir = root / "case-evaluation"
            case_dir.mkdir()
            copy_runtime_bundle(version_dir, case_dir / "runtime_bundle")
            write_json(
                case_dir / "input.json",
                {
                    "case_id": "case-evaluation",
                    "case_kind": "template_evaluation",
                    "template_id": "young-contemporary",
                    "template_version": "v1",
                    "template_digest": digest,
                    "platform_runtime_contract_digest": "runtime-test",
                },
            )
            write_json(
                case_dir / "case.snapshot.json",
                {
                    "status": "evaluation_complete",
                    "final_lyric": "完整歌词",
                    "content_version": 2,
                    "hard_validation": {"pass": True},
                    "template_gate": {"pass": True},
                    "review": {"decision": "APPROVE", "scope": "NONE"},
                    "session_ids": {"reviewer": "cold-review-v2"},
                },
            )
            events = [
                {"event_type": "message_completed", "payload": {"role": role}}
                for role in ("supervisor", "generator", "reviewer")
            ]
            (case_dir / "journal.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in events),
                encoding="utf-8",
            )
            script = Path(__file__).resolve().parents[1] / "scripts" / "template_cli.py"

            result = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "activate",
                    "young-contemporary",
                    "--version",
                    "v1",
                    "--evaluation-case-dir",
                    str(case_dir),
                    "--templates-root",
                    str(root / "templates"),
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            registry = load_registry(self).TemplateRegistry(root / "templates")
            registry.scan()
            self.assertEqual(
                [item["template_id"] for item in registry.public_catalog()],
                ["young-contemporary"],
            )


if __name__ == "__main__":
    unittest.main()
