from __future__ import annotations

import unittest

from app.canonical import canonicalize_lyric
from app.validation_adapter import validate_canonical
from tests.test_core import VALID_LYRIC


def lyric_with_lines(replacements: dict[int, str]) -> str:
    blocks = VALID_LYRIC.split("\n\n")
    lines = [line for block in blocks for line in block.splitlines()]
    for number, text in replacements.items():
        lines[number - 1] = text
    return "\n\n".join(
        "\n".join(lines[offset : offset + 4])
        for offset in range(0, 16, 4)
    )


def template_validate(lyrics: str, *, golden_line, avoid_terms):
    try:
        return validate_canonical(
            canonicalize_lyric(lyrics),
            golden_line,
            avoid_terms=avoid_terms,
        )
    except TypeError as exc:
        raise AssertionError("模板门禁参数尚未实现") from exc


class TemplatePublicGateTests(unittest.TestCase):
    def test_missing_golden_disables_only_the_position_gate(self):
        lyric = lyric_with_lines(
            {
                9: "晚风吹动站台灯",
                13: "天亮以后再出发",
            }
        )

        result = template_validate(lyric, golden_line=None, avoid_terms=[])

        self.assertTrue(result["checks"]["golden_line_only_at_9_and_13"])
        self.assertEqual(result["gold_positions"], [])
        self.assertEqual(result["golden_line_occurrence_positions"], [])
        self.assertTrue(result["pass"])

    def test_avoid_terms_allow_four_and_fail_at_five(self):
        four = lyric_with_lines(
            {
                1: "俗套俗套俗套山路",
                2: "俗套走过河岸边",
                9: "晚风吹动站台灯",
                13: "天亮以后再出发",
            }
        )
        five = lyric_with_lines(
            {
                1: "俗套俗套俗套山路",
                2: "俗套俗套河岸边",
                9: "晚风吹动站台灯",
                13: "天亮以后再出发",
            }
        )

        four_result = template_validate(four, golden_line=None, avoid_terms=["俗套"])
        five_result = template_validate(five, golden_line=None, avoid_terms=["俗套"])

        self.assertEqual(four_result["avoid_term_total"], 4)
        self.assertTrue(four_result["checks"]["avoid_terms_below_limit"])
        self.assertEqual(five_result["avoid_term_total"], 5)
        self.assertFalse(five_result["checks"]["avoid_terms_below_limit"])
        self.assertEqual(five_result["avoid_term_repair_lines"], [2])
        self.assertFalse(five_result["pass"])

    def test_avoid_term_scan_prefers_longest_overlap_then_input_order(self):
        lyric = lyric_with_lines(
            {
                1: "俗套走过青石坡",
                9: "晚风吹动站台灯",
                13: "天亮以后再出发",
            }
        )

        result = template_validate(
            lyric,
            golden_line=None,
            avoid_terms=["套", "俗套", "俗套"],
        )

        self.assertEqual(result["avoid_term_total"], 1)
        self.assertEqual(
            result["avoid_term_hits"],
            [{"line": 1, "term": "俗套", "start": 0}],
        )


if __name__ == "__main__":
    unittest.main()
