from __future__ import annotations

import importlib
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from app.journal import CaseJournal


def load_bundle(testcase: unittest.TestCase):
    try:
        return importlib.import_module("app.runtime_bundle")
    except ModuleNotFoundError:
        testcase.fail("app.runtime_bundle 尚未实现")


def make_bundle(root: Path, files: dict[str, str] | None = None) -> Path:
    bundle = root / "bundle"
    for relative, content in (
        files
        or {
            "manifest.json": '{"template_id":"test"}\n',
            "skills/generator/SKILL.md": "# generator\n",
            "prompts/generator.md": "生成风格\n",
        }
    ).items():
        path = bundle / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return bundle


class RuntimeBundleTests(unittest.TestCase):
    def test_length_framed_digest_distinguishes_naive_concatenation_collision(self):
        module = load_bundle(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            left = make_bundle(root / "left", {"a": "bc"})
            right = make_bundle(root / "right", {"ab": "c"})

            self.assertNotEqual(module.digest_tree(left), module.digest_tree(right))

    def test_copy_rejects_symlink_and_hardlink(self):
        module = load_bundle(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            symlink_bundle = make_bundle(root / "symlink")
            (symlink_bundle / "escape").symlink_to(root / "outside")
            with self.assertRaises(module.RuntimeBundleError):
                module.copy_runtime_bundle(symlink_bundle, root / "symlink-copy")

            hardlink_bundle = make_bundle(root / "hardlink")
            os.link(
                hardlink_bundle / "manifest.json",
                hardlink_bundle / "manifest-copy.json",
            )
            with self.assertRaises(module.RuntimeBundleError):
                module.copy_runtime_bundle(hardlink_bundle, root / "hardlink-copy")

    def test_atomic_publish_seals_snapshot_and_records_first_event_before_rename(self):
        module = load_bundle(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = make_bundle(root / "source")
            cases_root = root / "cases"
            expected = module.digest_tree(source)
            publisher = module.AtomicCasePublisher(cases_root)

            published = publisher.publish(
                case_id="case-template-test",
                bundle_source=source,
                expected_digest=expected,
                case_kind="template_production",
                runtime_contract_digest="runtime-contract-test",
                metadata={"case_id": "case-template-test", "input": {"reference_lyrics": "测试"}},
                initial_state={"status": "created", "phase": "initial"},
            )

            self.assertEqual(published.bundle_digest, expected)
            self.assertEqual(published.case_dir, cases_root / "case-template-test")
            self.assertTrue((published.case_dir / "ready_to_publish.json").is_file())
            journal = CaseJournal(published.case_dir, "case-template-test")
            self.assertEqual(journal.events[0]["event_type"], "case_created")
            self.assertEqual(journal.events[0]["payload"]["case_kind"], "template_production")
            snapshot_file = published.bundle_dir / "manifest.json"
            self.assertEqual(stat.S_IMODE(snapshot_file.stat().st_mode) & 0o222, 0)
            self.assertTrue(module.verify_bundle(published.bundle_dir, expected))

            snapshot_file.chmod(0o600)
            snapshot_file.write_text('{"template_id":"tampered"}\n', encoding="utf-8")
            self.assertFalse(module.verify_bundle(published.bundle_dir, expected))

    def test_digest_mismatch_leaves_no_visible_or_temporary_case(self):
        module = load_bundle(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = make_bundle(root / "source")
            cases_root = root / "cases"
            publisher = module.AtomicCasePublisher(cases_root)

            with self.assertRaises(module.RuntimeBundleError):
                publisher.publish(
                    case_id="case-rejected",
                    bundle_source=source,
                    expected_digest="0" * 64,
                    case_kind="template_production",
                    runtime_contract_digest="runtime-contract-test",
                    metadata={"case_id": "case-rejected"},
                    initial_state={"status": "created"},
                )

            self.assertFalse((cases_root / "case-rejected").exists())
            self.assertEqual(list(cases_root.glob(".case-rejected.tmp-*")), [])

    def test_ready_recovery_uses_caller_predicate_and_orphans_invalid_build(self):
        module = load_bundle(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases_root = root / "cases"
            cases_root.mkdir()
            source = make_bundle(root / "source")
            digest = module.digest_tree(source)
            for case_id, accepted in (
                ("case-recover-good", True),
                ("case-recover-stale", False),
            ):
                temp = cases_root / f".{case_id}.tmp-crash"
                temp.mkdir()
                module.copy_runtime_bundle(source, temp / "runtime_bundle")
                (temp / "ready_to_publish.json").write_text(
                    json.dumps(
                        {
                            "case_id": case_id,
                            "case_kind": "template_production",
                            "bundle_digest": digest,
                            "platform_runtime_contract_digest": "runtime-contract-test",
                            "accepted": accepted,
                            "ready": True,
                        }
                    ),
                    encoding="utf-8",
                )
                (temp / "input.json").write_text(
                    json.dumps({"case_id": case_id}),
                    encoding="utf-8",
                )
                (temp / "journal.jsonl").write_text("{}\n", encoding="utf-8")

            publisher = module.AtomicCasePublisher(cases_root)
            result = publisher.recover_ready(
                lambda marker: bool(marker.get("accepted"))
            )

            self.assertEqual(result["published"], ["case-recover-good"])
            self.assertEqual(result["orphaned"], ["case-recover-stale"])
            self.assertTrue((cases_root / "case-recover-good").is_dir())
            self.assertTrue(
                any(
                    path.name.startswith(".case-recover-stale.tmp-crash")
                    for path in (cases_root / "orphaned-case-builds").iterdir()
                )
            )


if __name__ == "__main__":
    unittest.main()
