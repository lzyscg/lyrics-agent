import json
import unittest
from pathlib import Path

from scripts.run_real_neg_ph009_l4 import safe_pi_model_receipt

ROOT = Path(__file__).resolve().parents[1]


class RealNegReportTests(unittest.TestCase):
    def test_model_receipt_keeps_provenance_and_drops_sensitive_or_unrelated_fields(self):
        receipt = safe_pi_model_receipt(
            {
                "provider": "opencode",
                "model": "deepseek-v4-pro",
                "api_key": "must-not-leak",
                "authorization": "must-not-leak",
                "session_file": "/private/session.jsonl",
            }
        )

        self.assertEqual(
            receipt,
            {"provider": "opencode", "model": "deepseek-v4-pro"},
        )

    def test_model_receipt_rejects_incomplete_payload(self):
        self.assertIsNone(safe_pi_model_receipt({"provider": "opencode"}))
        self.assertIsNone(safe_pi_model_receipt({"model": "deepseek-v4-pro"}))
        self.assertIsNone(safe_pi_model_receipt("not-an-object"))

    def test_checked_in_real_report_proves_each_stage_model_without_secrets(self):
        report = json.loads(
            (ROOT / "reports" / "NEG-PH009-L4_real.json").read_text(encoding="utf-8")
        )

        self.assertEqual(
            report["pi_model_receipts"],
            {
                "review_v1": [{"provider": "opencode", "model": "deepseek-v4-pro"}],
                "generation": [{"provider": "opencode", "model": "deepseek-v4-flash"}],
                "review_v2": [{"provider": "opencode", "model": "deepseek-v4-pro"}],
            },
        )
        serialized = json.dumps(report["pi_model_receipts"], ensure_ascii=False).lower()
        for forbidden in (
            "opencode-go",
            "api_key",
            "authorization",
            "token",
            "password",
            "secret",
            "credential",
            "session_file",
        ):
            self.assertNotIn(forbidden, serialized)
