"""Build the mountain template's runtime Skill bundles from the canonical Skills.

Pi is launched with ``--no-tools`` in Lite, so the model cannot use the normal
progressive-disclosure ``read`` step to load a Skill.  The generated entrypoint
therefore embeds the canonical multi-stage Skills and the runtime output
boundary in one auditable file.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


MODULE_ROOT = Path(__file__).resolve().parents[1]
ITERATION_ROOT = MODULE_ROOT.parent
SOURCE_ROOT = ITERATION_ROOT / "skills"
VERSION_ROOT = MODULE_ROOT / "templates" / "mountain-song" / "versions" / "v1"

GENERATOR_SOURCES = (
    "shan-song-analysis-generate",
    "shan-song-event",
    "shan-song-arc",
    "shan-song-compose",
    "shan-song-line-revise",
)
REVIEWER_SOURCES = ("shan-song-unity-review",)

GENERATOR_INTRO = """---
name: mountain-song-analysis-generate
description: Run the canonical mountain-song evidence, event, arc, compose, and authorised local repair logic inside one persistent generator Session.
---

# Mountain Song Generator Runtime Bundle

This is the frozen runtime entrypoint for the mountain-song template.  It
reproduces the canonical `shan-song-analysis-generate` workflow by embedding
the source Skills below in their required order.  Event, Arc, Compose, and
Line Revise are internal production steps, not separate external agents.

Before writing, execute the internal steps in this order:

1. Extract evidence and lock one concrete singing event.
2. Build the causal 起承转合 arc and one-change-per-stage state ledger.
3. Compose the sixteen lines against those locks.
4. When a valid local RepairTicket is present, apply Line Revise only to its
   allow-list and preserve every other line byte-for-byte.

The platform owns parsing, serialization, validation, routing, and delivery.
The model owns the lyric's event, arc, performance behavior, natural Chinese,
and any authorised local repair.

## Lite output boundary

The source Skills below contain standalone contracts for other runtimes.  In
this template Case, their internal artifacts must stay in reasoning and must
not be emitted as JSON, EventCard, ArcCard, review score, or a second lyric.
Return exactly one complete latest sixteen-line lyric, with four stanzas of
four lines and no punctuation on lyric lines.  The middleware extracts the
lyric and the code-owned gates decide whether it may continue.

On a local repair, return the complete repaired lyric while changing only the
code-provided allow-list.  Never broaden the scope, copy reviewer wording, or
rewrite a locked line.

"""

REVIEWER_INTRO = """---
name: mountain-song-unity-review
description: Independently cold-review a sixteen-line mountain-song lyric using the canonical unity, language, event, arc, performance, and repair-scope audit.
---

# Mountain Song Reviewer Runtime Bundle

Use the canonical `shan-song-unity-review` inspection and decision logic below
in a fresh Session.  Review only the current lyric, the supplied immutable
inputs, and code-owned hard-gate evidence.  Do not use generation thinking,
Event/Arc planning history, or a previous review to fill missing evidence.

## Lite output boundary

The platform owns review parsing and routing.  Return one clear natural-language
decision (`通过` or `返修`) with affected line numbers, scope, and evidence when
needed.  Do not output a replacement lyric, reviewer score JSON, or a second
version.  The middleware normalizes the decision into the review contract.

"""

RUNTIME_SUFFIX = """
\n## Final platform instruction\n\nThe preceding source sections define the content and quality logic to execute.\nTheir standalone JSON or wrapper examples do not apply to this Lite runtime.\nFollow the Lite output boundary above: keep intermediate reasoning internal and\nreturn only the single business result requested by the current Agent role.\n"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_text(name: str) -> str:
    path = SOURCE_ROOT / name / "SKILL.md"
    if not path.is_file():
        raise FileNotFoundError(path)
    return path.read_text(encoding="utf-8").strip()


def compose_entrypoint(intro: str, sources: tuple[str, ...]) -> str:
    sections = [intro.rstrip()]
    for index, name in enumerate(sources, start=1):
        sections.append(
            f"\n\n---\n\n## Canonical component {index}: `{name}`\n\n{source_text(name)}"
        )
    sections.append(RUNTIME_SUFFIX.rstrip())
    return "\n".join(sections).rstrip() + "\n"


def main() -> None:
    generator_path = VERSION_ROOT / "skills" / "generator" / "SKILL.md"
    reviewer_path = VERSION_ROOT / "skills" / "reviewer" / "SKILL.md"
    generator_path.parent.mkdir(parents=True, exist_ok=True)
    reviewer_path.parent.mkdir(parents=True, exist_ok=True)
    generator_path.write_text(
        compose_entrypoint(GENERATOR_INTRO, GENERATOR_SOURCES),
        encoding="utf-8",
    )
    reviewer_path.write_text(
        compose_entrypoint(REVIEWER_INTRO, REVIEWER_SOURCES),
        encoding="utf-8",
    )
    source_manifest = {
        "generator": [
            {"name": name, "source": f"skills/{name}/SKILL.md", "sha256": sha256(SOURCE_ROOT / name / "SKILL.md")}
            for name in GENERATOR_SOURCES
        ],
        "reviewer": [
            {"name": name, "source": f"skills/{name}/SKILL.md", "sha256": sha256(SOURCE_ROOT / name / "SKILL.md")}
            for name in REVIEWER_SOURCES
        ],
        "runtime_override": "template-runtime-output-boundary-v1",
    }
    (VERSION_ROOT / "skill-sources.json").write_text(
        json.dumps(source_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
