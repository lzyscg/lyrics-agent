from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
# The published source branch is self-contained at the repository root.  The
# original development checkout kept these canonical source Skills beside the
# nested Lite directory; the Windows source checkout keeps them under
# ``skills/`` so tests and runtime assets resolve identically after cloning.
ITERATION_ROOT = ROOT
VERSION_ROOT = ROOT / "templates" / "mountain-song" / "versions" / "v1"


class MountainTemplateSkillBundleTests(unittest.TestCase):
    def test_bundle_records_canonical_source_digests_and_runtime_boundary(self):
        manifest = json.loads((VERSION_ROOT / "skill-sources.json").read_text(encoding="utf-8"))
        generator = VERSION_ROOT / "skills" / "generator" / "SKILL.md"
        reviewer = VERSION_ROOT / "skills" / "reviewer" / "SKILL.md"

        self.assertEqual(
            [item["name"] for item in manifest["generator"]],
            [
                "shan-song-analysis-generate",
                "shan-song-event",
                "shan-song-arc",
                "shan-song-compose",
                "shan-song-line-revise",
            ],
        )
        self.assertEqual([item["name"] for item in manifest["reviewer"]], ["shan-song-unity-review"])
        self.assertEqual(manifest["runtime_override"], "template-runtime-output-boundary-v1")

        for role, skill_file in (("generator", generator), ("reviewer", reviewer)):
            text = skill_file.read_text(encoding="utf-8")
            self.assertIn("Final platform instruction", text)
            self.assertIn("standalone JSON or wrapper examples do not apply", text)
            for item in manifest[role]:
                source = ITERATION_ROOT / item["source"]
                self.assertTrue(source.is_file(), source)
                self.assertEqual(
                    hashlib.sha256(source.read_bytes()).hexdigest(),
                    item["sha256"],
                )
                self.assertIn(source.read_text(encoding="utf-8").strip(), text)

    def test_generator_runtime_bundle_exposes_each_internal_stage(self):
        text = (VERSION_ROOT / "skills" / "generator" / "SKILL.md").read_text(encoding="utf-8")
        for marker in (
            "Extract evidence and lock one singing event",
            "Build the 起承转合 causal plan and state ledger",
            "Compose all four stanzas",
            "freeze every line outside",
            "independent cold review",
        ):
            self.assertIn(marker, text)


if __name__ == "__main__":
    unittest.main()
