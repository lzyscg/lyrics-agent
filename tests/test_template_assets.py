from __future__ import annotations

import json
import unittest
from pathlib import Path

from app.runtime_bundle import digest_tree
from app.template_registry import TemplateRegistry


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"


class CheckedInTemplateAssetTests(unittest.TestCase):
    def test_mountain_is_active_and_young_is_draft(self):
        registry = TemplateRegistry(TEMPLATES)
        registry.scan()

        self.assertEqual(
            [item["template_id"] for item in registry.public_catalog()],
            ["mountain-song"],
        )
        development = {
            item["template_id"]: item
            for item in registry.public_catalog(include_development=True)
        }
        self.assertEqual(development["mountain-song"]["status"], "active")
        young = development["young-contemporary"]
        self.assertEqual(young["status"], "draft")
        self.assertEqual(young["development_version"], "v1")
        self.assertEqual(young["versions"], [{"version": "v1", "status": "draft"}])
        for private_key in ("default_version", "input_schema", "recommended_models"):
            self.assertNotIn(private_key, young)

    def test_mountain_attestation_binds_version_and_assets_are_self_contained(self):
        template_dir = TEMPLATES / "mountain-song"
        version_dir = template_dir / "versions" / "v1"
        attestation = json.loads(
            (
                template_dir / "acceptance" / "v1" / "attestation.json"
            ).read_text(encoding="utf-8")
        )
        schema = json.loads(
            (version_dir / "input.schema.json").read_text(encoding="utf-8")
        )

        self.assertEqual(attestation["template_digest"], digest_tree(version_dir))
        self.assertEqual(
            set(schema["properties"]),
            {"reference_lyrics", "golden_line", "imagery", "avoid_terms", "rhyme"},
        )
        self.assertEqual(schema["required"], ["reference_lyrics"])
        for template_id in ("mountain-song", "young-contemporary"):
            current = TEMPLATES / template_id / "versions" / "v1"
            for role in ("generator", "reviewer"):
                skill = (
                    current / "skills" / role / "SKILL.md"
                ).read_text(encoding="utf-8")
                prompt = (
                    current / "prompts" / f"{role}.md"
                ).read_text(encoding="utf-8")
                self.assertTrue(skill.startswith("---\nname:"))
                self.assertNotIn("../", skill)
                self.assertNotIn("../", prompt)
                self.assertGreater(len(skill), 300)
                self.assertGreater(len(prompt), 80)


if __name__ == "__main__":
    unittest.main()
