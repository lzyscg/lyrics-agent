"""Tests for the mountain-song/v2 progressive-skill-disclosure template.

v2 splits the canonical shan-song capabilities into independent Skill
directories (one SKILL.md each) instead of v1's single merged runtime bundle.

Covers:
- v2 directory structure and expected files
- valid YAML frontmatter (name + description) in every SKILL.md
- skill-policy.json structure, workflow_order, and per-stage artifacts
- no duplicated skill body text (each Skill is independent)
- v1 is untouched and remains the active/default version
- manifest.json lists every skill with a matching sha256 digest
- input.schema.json is byte-identical to v1
"""

from __future__ import annotations

import hashlib
import json
import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = REPO_ROOT / "templates" / "mountain-song"
V1_DIR = TEMPLATE_DIR / "versions" / "v1"
V2_DIR = TEMPLATE_DIR / "versions" / "v2"

GENERATOR_SKILLS = [
    "shan-song-analysis-generate",
    "shan-song-event",
    "shan-song-arc",
    "shan-song-compose",
    "shan-song-line-revise",
]
REVIEWER_SKILLS = ["shan-song-unity-review"]
ALL_SKILLS = GENERATOR_SKILLS + REVIEWER_SKILLS

# Skill -> role + expected references file (relative to the skill dir)
EXPECTED_REFERENCES = {
    "shan-song-analysis-generate": None,
    "shan-song-event": "references/event-card.md",
    "shan-song-arc": "references/arc-card.md",
    "shan-song-compose": "references/composition-brief.md",
    "shan-song-line-revise": "references/repair-protocol.md",
    "shan-song-unity-review": "references/review-rubric.md",
}

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)
_NAME_RE = re.compile(r"^name:\s*(.+)$", re.MULTILINE)
_DESC_RE = re.compile(r"^description:\s*(.+)$", re.MULTILINE)


def skill_path(name: str) -> Path:
    role = "reviewer" if name in REVIEWER_SKILLS else "generator"
    return V2_DIR / "skills" / role / name / "SKILL.md"


def parse_frontmatter(text: str):
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return None, None, None
    frontmatter, body = match.group(1), match.group(2)
    name = _NAME_RE.search(frontmatter)
    desc = _DESC_RE.search(frontmatter)
    name_val = name.group(1).strip() if name else None
    desc_val = desc.group(1).strip() if desc else None
    return name_val, desc_val, body


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class V2DirectoryStructureTests(unittest.TestCase):
    def test_v2_root_files_exist(self):
        for rel in ["manifest.json", "input.schema.json", "skill-policy.json"]:
            self.assertTrue((V2_DIR / rel).is_file(), f"missing {rel}")

    def test_v2_prompts_exist(self):
        for rel in ["prompts/generator.md", "prompts/reviewer.md"]:
            self.assertTrue((V2_DIR / rel).is_file(), f"missing {rel}")

    def test_all_skill_md_exist(self):
        for name in ALL_SKILLS:
            self.assertTrue(skill_path(name).is_file(), f"missing SKILL.md for {name}")

    def test_expected_references_exist(self):
        for name, rel in EXPECTED_REFERENCES.items():
            if rel is None:
                continue
            role = "reviewer" if name in REVIEWER_SKILLS else "generator"
            ref = V2_DIR / "skills" / role / name / rel
            self.assertTrue(ref.is_file(), f"missing reference {name}/{rel}")


class SkillFrontmatterTests(unittest.TestCase):
    def test_every_skill_has_valid_frontmatter(self):
        for name in ALL_SKILLS:
            text = skill_path(name).read_text(encoding="utf-8")
            fm_name, fm_desc, body = parse_frontmatter(text)
            self.assertIsNotNone(fm_name, f"{name}: no frontmatter block")
            self.assertIsNotNone(fm_desc, f"{name}: missing description")
            self.assertEqual(fm_name, name, f"{name}: frontmatter name mismatch")
            self.assertTrue(fm_desc, f"{name}: empty description")
            self.assertTrue(body.strip(), f"{name}: empty body")

    def test_description_states_what_and_when(self):
        # Every canonical skill description states what it does and when to
        # use it (the "when" clause begins with "Use").
        for name in ALL_SKILLS:
            text = skill_path(name).read_text(encoding="utf-8")
            _, fm_desc, _ = parse_frontmatter(text)
            self.assertIn("Use", fm_desc, f"{name}: description lacks a 'when to use' clause")
            self.assertGreater(len(fm_desc), 30, f"{name}: description too short to state 'what'")


class SkillPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads((V2_DIR / "skill-policy.json").read_text(encoding="utf-8"))

    def test_valid_json_with_version(self):
        self.assertEqual(self.policy["version"], "v2")
        self.assertIn("roles", self.policy)

    def test_generator_role_structure(self):
        gen = self.policy["roles"]["generator"]
        self.assertEqual(gen["skills"], GENERATOR_SKILLS)
        self.assertEqual(
            gen["workflow_order"],
            [
                "shan-song-analysis-generate",
                "shan-song-event",
                "shan-song-arc",
                "shan-song-compose",
            ],
        )
        # use_when covers every declared skill
        self.assertEqual(set(gen["use_when"].keys()), set(GENERATOR_SKILLS))
        # required_stage_artifacts covers the full repair matrix
        for stage in [
            "initial_generation",
            "local_line",
            "stanza_rewrite",
            "arc_rebuild",
            "event_rebuild",
            "full_regeneration",
        ]:
            self.assertIn(stage, gen["required_stage_artifacts"], f"missing stage {stage}")
        self.assertIn("submit_lyric_candidate", gen["allowed_tools"])
        self.assertIn("budget", gen)

    def test_reviewer_role_structure(self):
        rev = self.policy["roles"]["reviewer"]
        self.assertEqual(rev["skills"], REVIEWER_SKILLS)
        self.assertEqual(rev["workflow_order"], ["shan-song-unity-review"])
        self.assertEqual(set(rev["use_when"].keys()), set(REVIEWER_SKILLS))
        self.assertIn("review", rev["required_stage_artifacts"])
        # reviewer must NOT be allowed to submit lyric candidates
        self.assertNotIn("submit_lyric_candidate", rev["allowed_tools"])

    def test_workflow_order_matches_spec(self):
        gen = self.policy["roles"]["generator"]
        # Initial generation workflow excludes the repair-only line-revise skill
        self.assertNotIn("shan-song-line-revise", gen["workflow_order"])
        self.assertEqual(gen["workflow_order"][0], "shan-song-analysis-generate")
        self.assertEqual(gen["workflow_order"][-1], "shan-song-compose")

    def test_declared_skills_match_directories_on_disk(self):
        for role, names in [("generator", GENERATOR_SKILLS), ("reviewer", REVIEWER_SKILLS)]:
            disk = sorted(
                p.name for p in (V2_DIR / "skills" / role).iterdir() if p.is_dir()
            )
            self.assertEqual(disk, sorted(names), f"{role} skill dirs mismatch")


class SkillIndependenceTests(unittest.TestCase):
    def test_no_duplicate_skill_bodies(self):
        bodies = {}
        for name in ALL_SKILLS:
            text = skill_path(name).read_text(encoding="utf-8")
            _, _, body = parse_frontmatter(text)
            bodies[name] = body.strip()

        # Every skill body is unique.
        unique = set(bodies.values())
        self.assertEqual(len(unique), len(ALL_SKILLS), "two skills share an identical body")

        # No skill body is embedded inside another skill (true independence).
        names = list(bodies.keys())
        for i in range(len(names)):
            for j in range(len(names)):
                if i == j:
                    continue
                self.assertNotIn(
                    bodies[names[i]],
                    bodies[names[j]],
                    f"{names[i]} body is embedded inside {names[j]}",
                )


class ManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((V2_DIR / "manifest.json").read_text(encoding="utf-8"))

    def _manifest_skills(self):
        out = {}
        for role in ("generator", "reviewer"):
            for entry in self.manifest["roles"][role]["skills"]:
                out[entry["name"]] = entry
        return out

    def test_manifest_lists_all_skills(self):
        listed = self._manifest_skills()
        self.assertEqual(set(listed.keys()), set(ALL_SKILLS))

    def test_manifest_digests_match_files(self):
        listed = self._manifest_skills()
        for name, entry in listed.items():
            actual = sha256_of(skill_path(name))
            self.assertEqual(entry["sha256"], actual, f"{name}: manifest digest mismatch")

    def test_manifest_paths_resolve(self):
        listed = self._manifest_skills()
        for name, entry in listed.items():
            target = V2_DIR / entry["path"]
            self.assertTrue(target.is_file(), f"{name}: manifest path missing")

    def test_manifest_version(self):
        self.assertEqual(self.manifest["template_version"], "v2")
        self.assertEqual(self.manifest["template_id"], "mountain-song")


class InputSchemaParityTests(unittest.TestCase):
    def test_input_schema_identical_to_v1(self):
        v1 = (V1_DIR / "input.schema.json").read_bytes()
        v2 = (V2_DIR / "input.schema.json").read_bytes()
        self.assertEqual(v1, v2, "v2 input.schema.json differs from v1")


class V1UnchangedTests(unittest.TestCase):
    def test_v1_files_still_exist(self):
        for rel in [
            "manifest.json",
            "input.schema.json",
            "skill-sources.json",
            "skills/generator/SKILL.md",
            "skills/reviewer/SKILL.md",
            "prompts/generator.md",
            "prompts/reviewer.md",
        ]:
            self.assertTrue((V1_DIR / rel).is_file(), f"v1 lost {rel}")

    def test_v1_still_single_skill_structure(self):
        # v1 must NOT have been restructured into per-skill directories.
        manifest = json.loads((V1_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["roles"]["generator"]["skill"], "skills/generator/SKILL.md")
        self.assertEqual(manifest["roles"]["reviewer"]["skill"], "skills/reviewer/SKILL.md")
        self.assertFalse(
            (V1_DIR / "skill-policy.json").exists(),
            "v1 must not gain a v2-style skill-policy.json",
        )

    def test_template_json_keeps_v1_active(self):
        tpl = json.loads((TEMPLATE_DIR / "template.json").read_text(encoding="utf-8"))
        self.assertEqual(tpl["versions"]["v1"]["status"], "active")
        self.assertEqual(tpl["default_version"], "v1")

    def test_template_json_registers_v2_as_draft(self):
        tpl = json.loads((TEMPLATE_DIR / "template.json").read_text(encoding="utf-8"))
        self.assertIn("v2", tpl["versions"])
        self.assertEqual(tpl["versions"]["v2"]["status"], "draft")
        self.assertNotEqual(tpl["versions"]["v2"]["status"], "active")
        self.assertEqual(tpl.get("development_version"), "v2")


if __name__ == "__main__":
    unittest.main()
