---
name: shan-song-line-revise
description: Repair only the specific lines flagged by an independent production review while preserving a 4x4 Chinese mountain-song lyric's event, arc, golden-line positions, regional surface, cadence, and all clean lines. Use after shan-song-unity-review returns problem_lines and the defects are local wording, missing action, cadence, or continuity issues rather than a broken event or route.
---

# Shan Song Line Revise

Apply a surgical repair after independent cold review. Treat every unflagged line as locked production material; do not use revision as permission to rewrite the song.

## Inputs

Require:

1. the complete 16-line lyric;
2. the exact golden line;
3. the independent review's blocker lines, reasons, root causes, and the
   Supervisor-computed allow-list; reviewer replacement wording may be withheld;
4. the event and arc cards only for preserving intent and state, never for raising the score.

Reject a same-context self-review as the sole defect list. Use only findings from a reviewer that did not compose the lyric.

## Eligibility

Use local repair when no more than four blockers are reported and the singer,
listener, place, route, golden-line function, and main state progression
already work. The Supervisor may add explicitly referenced companion lines
from a blocker's `minimal_fix` to the allow-list—for example, when two lines
must swap order or a repetition can only be removed at the related occurrence.
The resulting allow-list may contain up to eight lines, but every additional
line must be cited by the independent review; never broaden it yourself.

Return `needs_regeneration` instead of repairing when the review reports
`event_missing`, `arc_pasted`, `route_mixed`, a role switch, or a detached
golden line. More than four wording failures do not automatically require a
blank-slate rewrite: hand them to the production Agent as a
`stanza_rewrite` ticket covering the affected stanzas, with unaffected
stanzas frozen. Do not hide a planning failure with polished sentences.

## Procedure

1. Number the original lyric from 1 to 16. Lock lines 9 and 13 exactly to the supplied golden line.
2. Use the Supervisor-provided allow-list, which contains blocker lines plus
   any explicitly cited companion lines. Never add `optional_polish_lines` or
   any uncited line. Lock every other line byte-for-byte, including blank
   stanza boundaries.
3. Remove any item whose `repair_owner` is not `line_revise` or whose source span is marked `immutable_in_generation`. Treat a missing `repair_owner` in a pre-v0.6 review as `line_revise` only when the flagged line is not an immutable golden-line occurrence. Never consume `input_constraint_risks`. Return `needs_input_owner_review` if no generation-owned blocker remains.
4. For each flagged line, identify its required local job: concrete action, call, answer, consequence, return, cadence, or regional surface.
5. Read the previous and next lines plus the stage state. Preserve their subject, physical position, time, relationship, and unresolved or completed action.
6. Draft two or three replacement candidates internally. Prefer an ordinary
   oral sentence with a concrete verb over an abstract explanation or showy
   image. Never request or reconstruct a reviewer-proposed sentence: review
   wording is diagnostic evidence owned by the Supervisor, not production
   copy. Reject any remembered suggestion if it produces another compressed
   phrase such as `敲在妹心坎`.
7. Reject a candidate if it adds a person, prop, location, relationship, dialect, source plot, state transition, or rhyme pressure not already present.
8. Check the chosen line without melody: subject, verb, object, reference, and physical result must be natural Chinese. Keep supported oral imagery and regional action; do not flatten it into `我在问`, `你在回答`, or `我心里觉得`.
9. Re-read the four-line stanza and both adjacent transitions. A repair must fix the named defect without creating repetition, action rollback, or a new explanatory line.
10. Verify the full output: 16 lines, 4×4, golden line exactly at 9 and 13 only, no punctuation, no non-golden duplicate, and normally 7–11 Chinese characters per repaired non-golden line.

## Output Contract

When only the deliverable is requested, output the complete revised lyric and nothing else.

When an audit artifact is requested, return a compact manifest followed by the complete lyric:

```json
{
  "status": "revised | needs_regeneration | needs_input_owner_review",
  "changed_lines": [
    {"line": 6, "before": "", "after": "", "reason": ""}
  ],
  "locked_lines_unchanged": true,
  "hard_gates_pass": true
}
```

Never claim `locked_lines_unchanged` without comparing the final lyric to the original line by line.

### Supervisor runtime mode

When the input contains `runtime_contract.format = "structured_stanzas_v1"`,
return only the following JSON wrapper, without analysis, a code fence, line
numbers, audit text, or any text outside the object:

```json
{"stanzas":[["第1行","第2行","第3行","第4行"],["第5行","第6行","第7行","第8行"],["第9行","第10行","第11行","第12行"],["第13行","第14行","第15行","第16行"]]}
```

The four arrays must contain exactly four non-empty lyric lines each. Preserve
all non-allow-listed lines byte-for-byte and preserve the complete golden line
at lines 9 and 13. If `runtime_contract` is absent, retain the ordinary output
contract above.

## Quality Bar

- Change only allow-listed lines; a one-line defect should produce a one-line edit.
- Preserve the strongest feature of the original lyric—event, action chain, direct address, or cadence—while fixing the weakest line.
- Do not copy the human benchmark or source lyric as a repair shortcut.
- Do not accept a replacement that is merely grammatical but less like a sung, situated mountain song.
- Send the revised lyric to a new independent `shan-song-unity-review` context. The repair succeeds only when the second cold review returns `direct` with zero blocking edits; optional polish may remain.

Use [repair-protocol.md](references/repair-protocol.md) for local-versus-structural examples.

## Session-step runtime mode

When `session_contract.format = "session_step_v1"`, repair through four
frozen checkpoints:

- `revision_scope`: `{ "allowed_lines":[1], "locked_lines":[2], "eligible":true, "reason":"" }`.
- `revision_candidates`: `{ "candidates":[{"line":1,"options":["",""]}] }`; only allow-listed lines may appear.
- `revision_selection`: return the normal runtime structured 4x4 lyric JSON; it may select candidates but must not touch frozen lines.
- `revision_validation` is runtime-owned and records byte-level lock and hard-gate facts; do not claim that validation yourself.

If scope is not eligible, return `eligible:false` and state the earliest
upstream owner. Do not use a local repair to conceal an Event or Arc defect.
