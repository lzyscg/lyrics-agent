from __future__ import annotations

import importlib
import json
import tempfile
import unittest
from pathlib import Path

from app.orchestrator import CaseManager


def load_index(testcase: unittest.TestCase):
    try:
        return importlib.import_module("app.case_index")
    except ModuleNotFoundError:
        testcase.fail("app.case_index 尚未实现")


class CaseIndexTests(unittest.TestCase):
    def test_reconcile_preserves_task_center_summary_fields(self):
        module = load_index(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case_id = "case-20260729-summary-test"
            case_dir = root / case_id
            case_dir.mkdir()
            (case_dir / "input.json").write_text(
                json.dumps(
                    {
                        "case_id": case_id,
                        "case_kind": "template_production",
                        "creation_schema_version": "template-case-v1",
                        "template_id": "mountain-song",
                        "template_version": "v1",
                        "input": {"reference_lyrics": "参考歌词", "golden_line": "河边等你"},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (case_dir / "case.snapshot.json").write_text(
                json.dumps(
                    {
                        "status": "waiting_human",
                        "phase": "reviewed",
                        "content_version": 2,
                        "repair_count": 1,
                        "max_repairs": 3,
                        "turn_count": 5,
                        "task_title": "河边等你",
                        "task_style": "mountain-song/v1",
                        "template_id": "mountain-song",
                        "template_version": "v1",
                        "current_role": "reviewer",
                        "blocking": {"code": "review_repair"},
                        "updated_at": "2026-07-29T08:00:00+00:00",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            record = module.CaseIndex(root).reconcile()[0]

            self.assertEqual(record["template_id"], "mountain-song")
            self.assertEqual(record["template_version"], "v1")
            self.assertEqual(record["repair_count"], 1)
            self.assertEqual(record["turn_count"], 5)
            self.assertEqual(record["blocking_code"], "review_repair")
            self.assertEqual(record["updated_at"], "2026-07-29T08:00:00+00:00")
            self.assertNotIn("lyrics", record)

    def test_manager_recent_surfaces_every_case_including_corrupt_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for number in range(12):
                case_dir = root / f"case-20260727-{number:02d}"
                case_dir.mkdir()
                (case_dir / "input.json").write_text("{broken", encoding="utf-8")

            manager = CaseManager(str(root))
            recent = manager.recent()

            self.assertEqual(len(recent), 12)
            self.assertTrue(all(item["status"] == "quarantined" for item in recent))
            self.assertTrue(
                all(item["blocking_code"] == "case_metadata_invalid" for item in recent)
            )
            for item in recent:
                self.assertIsNone(item["template_id"])
                self.assertIsNone(item["template_version"])
                self.assertEqual(item["task_style"], "未指定风格")
                self.assertEqual(item["repair_count"], 0)
                self.assertEqual(item["max_repairs"], 0)
                self.assertEqual(item["turn_count"], 0)
                self.assertIsNone(item["current_role"])
                self.assertIsInstance(item["updated_at"], str)

    def test_reconcile_lists_all_case_directories_and_surfaces_corruption(self):
        module = load_index(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for number in range(12):
                case_id = f"case-20260727-0000{number:02d}-test"
                case_dir = root / case_id
                case_dir.mkdir()
                (case_dir / "input.json").write_text(
                    json.dumps(
                        {
                            "case_id": case_id,
                            "case_kind": "legacy",
                            "creation_schema_version": "legacy-v1",
                        }
                    ),
                    encoding="utf-8",
                )
                (case_dir / "case.snapshot.json").write_text(
                    json.dumps({"status": "delivered", "phase": "delivered"}),
                    encoding="utf-8",
                )
            broken = root / "case-20260727-broken-test"
            broken.mkdir()
            (broken / "input.json").write_text("{", encoding="utf-8")

            index = module.CaseIndex(root)
            records = index.reconcile()

            self.assertEqual(len(records), 13)
            broken_record = next(item for item in records if item["case_id"] == broken.name)
            self.assertEqual(broken_record["status"], "quarantined")
            self.assertEqual(broken_record["blocking_code"], "case_metadata_invalid")
            self.assertTrue((root / "case-index.json").is_file())

    def test_missing_snapshot_persists_only_path_free_quarantine_diagnostics(self):
        module = load_index(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case_id = "case-20260729-missing-snapshot"
            case_dir = root / case_id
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

            record = module.CaseIndex(root).reconcile()[0]
            persisted = json.loads((root / "case-index.json").read_text(encoding="utf-8"))
            serialized = json.dumps(
                {"record": record, "persisted": persisted},
                ensure_ascii=False,
            )

            self.assertEqual(record["status"], "quarantined")
            self.assertEqual(record["load_error_code"], "case_snapshot_missing")
            self.assertEqual(record["load_error"], "Case 快照缺失，已隔离并等待人工检查")
            self.assertNotIn(str(root), serialized)
            self.assertNotIn("case.snapshot.json", serialized)

    def test_upsert_is_durable_and_case_directory_remains_recovery_truth(self):
        module = load_index(self)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case_id = "case-20260727-index-test"
            case_dir = root / case_id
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
            (case_dir / "case.snapshot.json").write_text(
                json.dumps({"status": "running", "phase": "generated"}),
                encoding="utf-8",
            )
            index = module.CaseIndex(root)
            index.reconcile()
            index.upsert(
                {
                    "case_id": case_id,
                    "status": "waiting_human",
                    "phase": "waiting_human",
                    "case_kind": "template_production",
                }
            )

            reloaded = module.CaseIndex(root)
            self.assertEqual(reloaded.records[case_id]["status"], "waiting_human")

            (root / "case-index.json").write_text("{broken", encoding="utf-8")
            rebuilt = module.CaseIndex(root)
            records = rebuilt.reconcile()
            self.assertEqual(records[0]["status"], "running")
            self.assertTrue(case_dir.is_dir())


if __name__ == "__main__":
    unittest.main()
