"""Deterministic lyric release gates owned by Pi Swimlane Lite.

This is a local copy of the previously reused Supervisor Runtime validator.
Keeping it here makes Lite independently runnable without changing or loading
the existing Supervisor Runtime.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from itertools import combinations
from typing import Any


PUNCTUATION = re.compile(r"[，。！？；：、,.!?;:（）()《》【】\"“”‘’…—]")


def lyric_lines(lyrics: str) -> list[str]:
    return [line.strip() for line in lyrics.splitlines() if line.strip()]


def validate_lyric(
    lyrics: str,
    golden_line: str | None,
    forbidden_words: str = "",
    *,
    avoid_terms: list[str] | None = None,
) -> dict[str, Any]:
    lines = lyric_lines(lyrics)
    stanzas = [
        [line.strip() for line in block.splitlines() if line.strip()]
        for block in re.split(r"\n\s*\n", lyrics.strip())
        if block.strip()
    ]
    has_golden = bool(golden_line)
    gold_positions = (
        [number for number, line in enumerate(lines, 1) if line == golden_line]
        if has_golden
        else []
    )
    punctuation_lines = [number for number, line in enumerate(lines, 1) if PUNCTUATION.search(line)]
    duplicate_lines = sorted(
        line
        for line, count in Counter(lines).items()
        if (not has_golden or line != golden_line) and count > 1
    )
    forbidden_terms = [
        term for term in re.split(r"[\s,，、;；]+", forbidden_words.strip()) if term
    ]
    forbidden_hits = [
        {"line": number, "term": term}
        for number, line in enumerate(lines, 1)
        for term in forbidden_terms
        if term in line
    ]
    normalized_avoid_terms = _normalize_avoid_terms(avoid_terms)
    avoid_term_hits = _scan_avoid_terms(lines, normalized_avoid_terms)
    avoid_term_repair_lines = _minimum_avoid_repair_lines(avoid_term_hits)
    line_lengths = [len(re.sub(r"\s+", "", line)) for line in lines]
    short_line_numbers = [
        number
        for number, (line, length) in enumerate(zip(lines, line_lengths), 1)
        if (not has_golden or line != golden_line) and length < 7
    ]
    long_line_numbers = [
        number
        for number, (line, length) in enumerate(zip(lines, line_lengths), 1)
        if (not has_golden or line != golden_line) and length > 11
    ]
    checks = {
        "exactly_16_lines": len(lines) == 16,
        "four_stanzas_of_four": len(stanzas) == 4 and all(len(stanza) == 4 for stanza in stanzas),
        "golden_line_only_at_9_and_13": not has_golden or gold_positions == [9, 13],
        "no_punctuation": not punctuation_lines,
        "no_non_golden_duplicate": not duplicate_lines,
        "no_forbidden_words": not forbidden_hits,
    }
    if avoid_terms is not None:
        checks["avoid_terms_below_limit"] = len(avoid_term_hits) <= 4
    return {
        "pass": all(checks.values()),
        "checks": checks,
        "line_count": len(lines),
        "gold_positions": gold_positions,
        "punctuation_lines": punctuation_lines,
        "duplicate_non_golden_lines": duplicate_lines,
        "forbidden_word_hits": forbidden_hits,
        "avoid_term_hits": avoid_term_hits,
        "avoid_term_total": len(avoid_term_hits),
        "avoid_term_repair_lines": avoid_term_repair_lines,
        "soft_line_length_metrics": {
            "line_lengths": line_lengths,
            "short_line_numbers": short_line_numbers,
            "long_line_numbers": long_line_numbers,
            "is_release_gate": False,
        },
    }


def _normalize_avoid_terms(raw_terms: list[str] | None) -> list[str]:
    if raw_terms is None:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in raw_terms:
        if not isinstance(raw, str):
            raise ValueError("规避词必须为字符串数组")
        term = unicodedata.normalize("NFC", raw).strip()
        if not term or term in seen:
            continue
        seen.add(term)
        result.append(term)
    return result


def _scan_avoid_terms(lines: list[str], terms: list[str]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    order = {term: index for index, term in enumerate(terms)}
    for line_number, line in enumerate(lines, 1):
        position = 0
        while position < len(line):
            matches = [term for term in terms if line.startswith(term, position)]
            if not matches:
                position += 1
                continue
            chosen = min(matches, key=lambda term: (-len(term), order[term]))
            hits.append({"line": line_number, "term": chosen, "start": position})
            position += len(chosen)
    return hits


def _minimum_avoid_repair_lines(hits: list[dict[str, Any]]) -> list[int]:
    required = len(hits) - 4
    if required <= 0:
        return []
    counts = Counter(int(hit["line"]) for hit in hits)
    candidate_lines = sorted(counts)
    for size in range(1, len(candidate_lines) + 1):
        candidates = [
            candidate
            for candidate in combinations(candidate_lines, size)
            if sum(counts[line] for line in candidate) >= required
        ]
        if candidates:
            return list(max(candidates))
    return []
