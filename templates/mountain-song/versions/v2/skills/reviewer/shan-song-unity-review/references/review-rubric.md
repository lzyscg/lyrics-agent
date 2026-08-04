# Review Rubric

## Production Rubric

| Axis | Points | Full-credit evidence |
|---|---:|---|
| Natural language | 25 | Every generation-owned line has a natural ordinary-Chinese paraphrase and valid subject-verb-object relation; immutable golden lines are judged on faithful reproduction and contextual integration |
| People and scene | 20 | Singer, listener, relationship, place, and ongoing action stay clear |
| Line continuity | 20 | Adjacent lines carry reaction, consequence, object use, or changed repetition; physical state never repeats |
| Performance | 15 | Calls, answers, space, repetition, or release are audible in syntax |
| Theme and golden line | 10 | Lines 1–8 make the golden line necessary; the two returns deepen it differently |
| Substyle | 5 | Functional anchors and vocal behavior form one supported route |
| Anti-homogeneity | 5 | The event has specific material behavior instead of stock rustic imagery |

`direct` requires all hard gates, at least 85 points, and zero generation-owned blocking problem lines. Optional polish and accepted immutable-input warnings do not block generation delivery. `light_edit` covers one to four local generation-owned blocking lines when the event and arc remain valid. Any obvious病句, broken reference, role switch, action contradiction, or unsupported route in an editable line is blocking.

## Blocking Versus Optional

- Blocking: `脚步踏着石坎声声响` because footsteps cannot naturally perform `踏` as the agent; repair the subject-verb relation.
- Blocking: `走到转弯我停下脚步` because `转弯` is an action used as an unmarked place; name the bend or perform the turn.
- Optional: `山坳还没送来回答` because the personification is conventional, immediately understandable, and preserves the call-and-response event.
- Optional: `脚下尘土落回沟底` when dust has just been raised by walking; `回` has a recoverable physical source and does not break the state.

## Immutable Input Ownership

When the interface requires a golden line verbatim, mark lines 9 and 13 as `immutable_input` before review.

- If the lyric changes, omits, misplaces, poorly prepares, or functionally detaches the golden line, the generated artifact can still be blocking.
- If the lyric reproduces it exactly and the only defect is wording already present in the source input, record one `input_constraint_risk`; do not create two blocking line edits.
- Use severity `warning` when the phrase is immediately understandable and production evidence accepts it. The lyric may remain `direct` with `release_status: ready_with_accepted_input_risk`.
- Use `needs_input_owner_review` when the meaning is recoverable but no acceptance evidence exists. Do not send it to line revision.
- Use `blocked_by_input` only when the immutable text is unintelligible, contradictory, or unsafe. This blocks release but is not a generation failure.

## Root-Cause Examples

- `performance_added_late`: the lyric is ordinary prose until a few rustic nouns are inserted; fix the singing event and syntax, not the noun count.
- `explanatory_meta_language`: the lyric tells the listener that a question, answer, voice, or song is happening instead of making it happen in the line; restore direct address and physical reaction.
- `cadence_overridden_language`: rhyme or line length causes compressed words, repeated verbs, or unnatural endings; loosen cadence before adding more rhyme rules.
- `forced_figurative_collocation`: sound, light, gaze, or emotion is given a visually striking but unnatural verb; replace it with an ordinary audible or visible action.
- `action_state_repeated`: the same irreversible action is completed in more than one stage; repair state progression before polishing lines.
- `route_mixed`: one lyric combines incompatible regional props or singing mechanisms; return to the event card and select one route.
- `golden_line_detached`: lines 1-8 do not make the golden line necessary; repair the reaction chain, not the chorus wording.
