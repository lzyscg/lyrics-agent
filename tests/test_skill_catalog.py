"""Tests for app/skill_catalog.py - Skill manifest, restricted read, LoadReceipt, UseLease.

Covers P0/P1 contracts from:
- progressive-skill-disclosure-design.md §5 (Case restricted Skill Loader)
- progressive-skill-disclosure-design.md §5.4 (cross-Turn SkillUseLease)
- progressive-skill-disclosure-design.md §4.3 (sibling SKILL.md read rejection)
- progressive-skill-disclosure-design.md §10 (Session, repeat load, budget)
"""

import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from app.skill_catalog import (
    SkillManifest,
    SkillCatalogScanner,
    SkillLoadReceipt,
    SkillUseLease,
    LeaseStatus,
    RestrictedReadValidator,
    SkillReadResult,
    SkillPolicy,
)


def _make_skill_file(path: Path, name: str, description: str, content: str = "body"):
    skill_dir = path / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(f"---\nname: {name}\ndescription: {description}\n---\n{content}\n")
    return skill_md


class SkillCatalogScannerTests(unittest.TestCase):
    """§7: Template Skill directory contract. Each Skill must have valid frontmatter."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_scan_extracts_frontmatter(self):
        root = Path(self.tmpdir) / "generator"
        root.mkdir(parents=True)
        _make_skill_file(root, "shan-song-event", "构建单一具体演唱事件。")
        scanner = SkillCatalogScanner()
        skills = scanner.scan_role(root)
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0].name, "shan-song-event")
        self.assertIn("演唱事件", skills[0].description)

    def test_scan_multiple_skills(self):
        root = Path(self.tmpdir) / "generator"
        root.mkdir(parents=True)
        for name, desc in [
            ("shan-song-analysis-generate", "对标分析"),
            ("shan-song-event", "事件构建"),
            ("shan-song-arc", "结构规划"),
            ("shan-song-compose", "歌词生成"),
        ]:
            _make_skill_file(root, name, desc)
        scanner = SkillCatalogScanner()
        skills = scanner.scan_role(root)
        self.assertEqual(len(skills), 4)

    def test_scan_rejects_missing_frontmatter(self):
        root = Path(self.tmpdir) / "generator"
        root.mkdir(parents=True)
        skill_dir = root / "bad-skill"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("No frontmatter here")
        scanner = SkillCatalogScanner()
        skills = scanner.scan_role(root)
        self.assertEqual(len(skills), 0)

    def test_scan_computes_digest(self):
        root = Path(self.tmpdir) / "generator"
        root.mkdir(parents=True)
        skill_path = _make_skill_file(root, "test-skill", "test desc", "content")
        scanner = SkillCatalogScanner()
        skills = scanner.scan_role(root)
        self.assertEqual(len(skills), 1)
        self.assertIsNotNone(skills[0].digest)
        self.assertEqual(len(skills[0].digest), 64)  # SHA-256 hex

    def test_scan_rejects_symlink(self):
        root = Path(self.tmpdir) / "generator"
        root.mkdir(parents=True)
        real_skill = Path(self.tmpdir) / "real"
        real_skill.mkdir()
        (real_skill / "SKILL.md").write_text("---\nname: real\ndescription: real\n---\nbody")
        link_dir = root / "linked-skill"
        link_dir.mkdir(parents=True)
        try:
            os.symlink(real_skill / "SKILL.md", link_dir / "SKILL.md")
        except OSError:
            self.skipTest("Cannot create symlinks")
        scanner = SkillCatalogScanner()
        skills = scanner.scan_role(root)
        # Symlink should be rejected
        real_count = sum(1 for s in skills if s.name == "real")
        self.assertEqual(real_count, 0)


class RestrictedReadValidatorTests(unittest.TestCase):
    """§5.1-5.2: Restricted read only accepts canonical absolute paths from allowlist.
    Rejects: undisclosed absolute paths, relative paths, directory enumeration,
    '..', symlink, hardlink, other Case/role skills."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.skill_dir = Path(self.tmpdir) / "skills" / "generator"
        self.skill_dir.mkdir(parents=True)
        self.skill_path = _make_skill_file(
            self.skill_dir, "shan-song-event", "事件构建", "skill body content"
        )
        self.ref_dir = self.skill_dir / "shan-song-event" / "references"
        self.ref_dir.mkdir(exist_ok=True)
        self.ref_path = self.ref_dir / "ref.md"
        self.ref_path.write_text("reference content")

        # Build allowlist with actual file content digest
        skill_content = self.skill_path.read_text()
        ref_content = self.ref_path.read_text()
        self.allowlist = {
            str(self.skill_path): {
                "name": "shan-song-event",
                "digest": hashlib.sha256(skill_content.encode("utf-8")).hexdigest(),
            },
            str(self.ref_path): {
                "name": "shan-song-event/ref",
                "digest": hashlib.sha256(ref_content.encode("utf-8")).hexdigest(),
            },
        }
        self.validator = RestrictedReadValidator(self.allowlist)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_valid_canonical_absolute_path_accepted(self):
        result = self.validator.read(str(self.skill_path))
        self.assertTrue(result.success)
        self.assertIn("skill body content", result.content)
        self.assertIsNotNone(result.load_receipt)
        self.assertIsNotNone(result.pending_lease)

    def test_relative_path_rejected(self):
        result = self.validator.read("skills/generator/shan-song-event/SKILL.md")
        self.assertFalse(result.success)
        self.assertIn("relative_path", result.error_code)

    def test_dotdot_rejected(self):
        malicious = str(self.skill_path.parent / ".." / ".." / ".." / "etc" / "passwd")
        result = self.validator.read(malicious)
        self.assertFalse(result.success)
        self.assertIn("path_escape", result.error_code)

    def test_undisclosed_absolute_path_rejected(self):
        other_path = str(Path(self.tmpdir) / "secret.txt")
        Path(other_path).write_text("secret")
        result = self.validator.read(other_path)
        self.assertFalse(result.success)
        self.assertIn("not_in_allowlist", result.error_code)

    def test_symlink_rejected(self):
        link_path = Path(self.tmpdir) / "link.md"
        try:
            os.symlink(self.skill_path, link_path)
        except OSError:
            self.skipTest("Cannot create symlinks")
        result = self.validator.read(str(link_path))
        self.assertFalse(result.success)
        self.assertIn("symlink", result.error_code)

    def test_directory_enumeration_rejected(self):
        result = self.validator.read(str(self.skill_dir))
        self.assertFalse(result.success)
        # Directory is either not in allowlist or not a file - both reject
        self.assertIn(result.error_code, ("not_in_allowlist", "not_a_file"))

    def test_reference_path_accepted(self):
        result = self.validator.read(str(self.ref_path))
        self.assertTrue(result.success)
        self.assertEqual(result.content, "reference content")


class SkillLoadReceiptTests(unittest.TestCase):
    """§5.3: LoadReceipt contains skill_name, version, digest, role, content,
    referenced_resources, receipt_id, pending_lease_id, compaction_generation."""

    def test_load_receipt_has_required_fields(self):
        receipt = SkillLoadReceipt(
            receipt_id="rct-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            skill_name="shan-song-event",
            skill_version="v2",
            skill_digest="abc123",
            role="generator",
            content="skill body",
            referenced_resources=["references/ref.md"],
            pending_lease_id="lease-1",
            compaction_generation=0,
        )
        self.assertEqual(receipt.skill_name, "shan-song-event")
        self.assertEqual(receipt.pending_lease_id, "lease-1")
        self.assertEqual(receipt.compaction_generation, 0)

    def test_load_receipt_is_frozen(self):
        receipt = SkillLoadReceipt(
            receipt_id="rct-1", case_id="c", turn_id="t", attempt_id="a",
            session_id="s", skill_name="n", skill_version="v", skill_digest="d",
            role="r", content="c", referenced_resources=[],
            pending_lease_id="l", compaction_generation=0,
        )
        with self.assertRaises(Exception):
            receipt.skill_name = "other"

    def test_load_receipt_and_lease_created_in_same_transaction(self):
        """First restricted read must create LoadReceipt + pending Lease atomically."""
        # This is tested through RestrictedReadValidator.read()
        # which returns both in the result
        tmpdir = tempfile.mkdtemp()
        try:
            skill_dir = Path(tmpdir) / "skills" / "generator"
            skill_dir.mkdir(parents=True)
            skill_path = _make_skill_file(skill_dir, "test", "desc", "content")
            file_content = skill_path.read_text()
            allowlist = {
                str(skill_path): {
                    "name": "test",
                    "digest": hashlib.sha256(file_content.encode("utf-8")).hexdigest(),
                }
            }
            validator = RestrictedReadValidator(allowlist)
            result = validator.read(str(skill_path))
            self.assertTrue(result.success)
            self.assertIsNotNone(result.load_receipt)
            self.assertIsNotNone(result.pending_lease)
            self.assertEqual(result.load_receipt.pending_lease_id, result.pending_lease.lease_id)
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)


class SkillUseLeaseTests(unittest.TestCase):
    """§5.4: Cross-Turn SkillUseLease.
    - pending lease can't be used for Artifact commit
    - activation requires persistent tool result entry
    - compaction/fork/branch change invalidates lease"""

    def test_pending_lease_cannot_be_used_for_artifact(self):
        lease = SkillUseLease(
            lease_id="lease-1",
            load_receipt_id="rct-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            status=LeaseStatus.PENDING,
            compaction_generation=0,
            tool_call_id="tc1",
        )
        self.assertFalse(lease.is_active())

    def test_activated_lease_can_be_used(self):
        lease = SkillUseLease(
            lease_id="lease-1",
            load_receipt_id="rct-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            status=LeaseStatus.ACTIVATED,
            compaction_generation=0,
            tool_call_id="tc1",
        )
        self.assertTrue(lease.is_active())

    def test_lease_invalidated_on_compaction_generation_change(self):
        lease = SkillUseLease(
            lease_id="lease-1",
            load_receipt_id="rct-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            status=LeaseStatus.ACTIVATED,
            compaction_generation=0,
            tool_call_id="tc1",
        )
        # Different compaction generation -> invalidated
        self.assertFalse(lease.is_valid_for(compaction_generation=1))

    def test_lease_valid_with_same_compaction_generation(self):
        lease = SkillUseLease(
            lease_id="lease-1",
            load_receipt_id="rct-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            status=LeaseStatus.ACTIVATED,
            compaction_generation=0,
            tool_call_id="tc1",
        )
        self.assertTrue(lease.is_valid_for(compaction_generation=0))

    def test_lease_expired_after_fork(self):
        lease = SkillUseLease(
            lease_id="lease-1",
            load_receipt_id="rct-1",
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            session_id="sess1",
            status=LeaseStatus.EXPIRED,
            compaction_generation=0,
            tool_call_id="tc1",
        )
        self.assertFalse(lease.is_active())


class SkillPolicyTests(unittest.TestCase):
    """§7.1: skill-policy.json declares role skills, workflow_order, use_when."""

    def test_policy_has_workflow_order(self):
        policy = SkillPolicy(
            role="generator",
            skills=["analysis-generate", "event", "arc", "compose", "line-revise"],
            workflow_order=["analysis-generate", "event", "arc", "compose"],
            use_when={
                "analysis-generate": "初次生成",
                "event": "初次生成或Event重建",
                "arc": "初次生成、Arc重建或Event重建",
                "compose": "初次生成或任何影响完整歌词的上游重建",
                "line-revise": "存在合法local RepairTicket时",
            },
            allowed_artifact_types=["reference_analysis", "event_card", "arc_plan", "lyric_draft", "repair_notes"],
            max_skill_loads_per_turn=5,
            max_skill_bytes_per_turn=512 * 1024,
        )
        self.assertEqual(len(policy.workflow_order), 4)
        self.assertIn("analysis-generate", policy.skills)

    def test_policy_repair_workflow(self):
        """§8: Repair by RepairTicket selects minimal Skill set."""
        policy = SkillPolicy(
            role="generator",
            skills=["analysis-generate", "event", "arc", "compose", "line-revise"],
            workflow_order=["analysis-generate", "event", "arc", "compose"],
            use_when={},
            allowed_artifact_types=[],
            max_skill_loads_per_turn=5,
            max_skill_bytes_per_turn=512 * 1024,
        )
        # local_line repair only requires line-revise
        local_skills = policy.skills_for_repair("local_line")
        self.assertEqual(local_skills, ["line-revise"])

        # stanza_rewrite requires compose
        stanza_skills = policy.skills_for_repair("stanza_rewrite")
        self.assertIn("compose", stanza_skills)

        # arc_rebuild requires arc -> compose
        arc_skills = policy.skills_for_repair("arc_rebuild")
        self.assertEqual(arc_skills, ["arc", "compose"])

        # event_rebuild requires event -> arc -> compose
        event_skills = policy.skills_for_repair("event_rebuild")
        self.assertEqual(event_skills, ["event", "arc", "compose"])

        # full_regeneration requires all initial
        full_skills = policy.skills_for_repair("full_regeneration")
        self.assertEqual(full_skills, ["analysis-generate", "event", "arc", "compose"])


class SiblingSkillReadTests(unittest.TestCase):
    """§4.3: One assistant message only allows one SKILL.md read.
    Initial ordered workflow skills must be in different model Steps."""

    def test_one_skill_read_per_message(self):
        """Multiple SKILL.md reads in same assistant message should be rejected."""
        tmpdir = tempfile.mkdtemp()
        try:
            skill_dir = Path(tmpdir) / "skills" / "generator"
            skill_dir.mkdir(parents=True)
            p1 = _make_skill_file(skill_dir, "skill1", "desc1")
            p2 = _make_skill_file(skill_dir, "skill2", "desc2")
            c1 = p1.read_text()
            c2 = p2.read_text()
            allowlist = {
                str(p1): {"name": "skill1", "digest": hashlib.sha256(c1.encode()).hexdigest()},
                str(p2): {"name": "skill2", "digest": hashlib.sha256(c2.encode()).hexdigest()},
            }
            validator = RestrictedReadValidator(allowlist)
            # First read succeeds
            r1 = validator.read(str(p1), message_id="same_message")
            self.assertTrue(r1.success)
            # Second read in same message should be rejected
            r2 = validator.read(str(p2), message_id="same_message")
            self.assertFalse(r2.success)
            self.assertIn("sibling_skill_read", r2.error_code)
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_different_message_allows_second_read(self):
        tmpdir = tempfile.mkdtemp()
        try:
            skill_dir = Path(tmpdir) / "skills" / "generator"
            skill_dir.mkdir(parents=True)
            p1 = _make_skill_file(skill_dir, "skill1", "desc1")
            p2 = _make_skill_file(skill_dir, "skill2", "desc2")
            c1 = p1.read_text()
            c2 = p2.read_text()
            allowlist = {
                str(p1): {"name": "skill1", "digest": hashlib.sha256(c1.encode()).hexdigest()},
                str(p2): {"name": "skill2", "digest": hashlib.sha256(c2.encode()).hexdigest()},
            }
            validator = RestrictedReadValidator(allowlist)
            r1 = validator.read(str(p1), message_id="msg1")
            self.assertTrue(r1.success)
            # Different message -> allowed
            r2 = validator.read(str(p2), message_id="msg2")
            self.assertTrue(r2.success)
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
