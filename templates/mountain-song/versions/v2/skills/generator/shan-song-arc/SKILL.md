---
name: shan-song-arc
description: Plan an organic four-stage 起承转合 arc for a Chinese mountain-song singing event, including reaction chain, performance escalation, recurring motif, and cadence direction. Use when turning a singing-event card into a 4x4 lyric plan without writing final lines.
---

# Shan Song Arc

Convert one singing event into a four-part movement. The arc must make content structure, vocal behavior, functional regional words, and cadence emerge from the same ongoing action.

## Procedure

1. Read the event card as a performance situation, not as a topic. Identify what the singer can see, do, call, hear, and repeat in this exact place.
2. Define `起` as an unfinished action and a first sound. Establish singer, listener, physical position, and opening pressure without stating the golden line's conclusion.
3. Define `承` as an audible reaction to `起`. Continue the same action or object, let feeling change because of what just happened, and plant the need that will force `转`.
4. Define `转` as a performance event, not merely a semantic conclusion. Specify whether it is a call, question, request, answer, or declaration, and why the singer must release it now.
5. Define `合` as a changed return. Bring back the opening action or anchor, but let the repeated line carry a new attitude: waiting, trust, gratitude, continuation, or aftertaste.
6. Allocate the `regional_action_chain` across the four stages. Each stage should carry at least one linked material action or its consequence, so regional surface accumulates through life rather than appearing as isolated nouns.
7. Build a four-stage `state_progression` for the main physical action. Assign each irreversible change, such as leaving, docking, boarding, handing over, or arriving, to exactly one stage. Earlier stages may prepare it and later stages may show its consequence, but must not perform the same change again.
8. Set a soft cadence direction. Prefer a recurring sound family and natural variation over a hard rhyme scheme. Mark places where a line may remain free rather than forcing a bad ending.
9. Do not plan all sixteen lines. Plan four stage-level movements plus dependencies a composer can execute.

## Output Contract

Return a JSON object or clearly labeled equivalent with:

```json
{
  "arc_summary": "one sentence describing the complete movement",
  "stages": {
    "起": {"content_move":"", "performance_move":"", "functional_anchors":[], "action_chain_step":"", "unfinished_pressure":"", "cadence_direction":""},
    "承": {"reaction_to起":"", "development":"", "turn_seed":"", "performance_move":"", "functional_anchors":[], "action_chain_step":"", "cadence_direction":""},
    "转": {"speech_act":"call | question | request | answer | declaration", "release_trigger":"", "golden_line_function":"", "performance_move":"", "functional_anchors":[], "action_chain_step":"", "cadence_direction":"peak and release"},
    "合": {"response_to转":"", "return_anchor":"", "changed_attitude":"", "performance_move":"", "functional_anchors":[], "action_chain_step":"", "cadence_direction":"settling aftertaste"}
  },
  "state_progression": [
    {"stage":"起", "state_before":"", "one_change":"", "state_after":""},
    {"stage":"承", "state_before":"", "one_change":"", "state_after":""},
    {"stage":"转", "state_before":"", "one_change":"", "state_after":""},
    {"stage":"合", "state_before":"", "one_change":"", "state_after":""}
  ],
  "cross_stage_motif": "one physical action, object, or sound that recurs with changed meaning",
  "cadence_contract": {"line_feel":"", "rhyme_family":"optional soft family", "free_positions":[]},
  "failure_risks": []
}
```

## Quality Bar

- `承` must name a reaction to something in `起`, not background information.
- `转` must change a speech act or meaning and must be forced by the preceding action.
- `合` must return to a physical anchor from `起` with a changed attitude.
- A physical state change must happen once. Reject an arc that docks, turns, departs, arrives, or resolves the same obstacle in two stages.
- Every stage must use the same singer, listener, place, and main action unless the event card explicitly permits otherwise.
- Functional anchors must be executable by the composer; do not output a scenery or dialect word list.

Use [arc-card.md](references/arc-card.md) for examples of a valid reaction chain and common failure modes.

## Session-step runtime mode

When `session_contract.format = "session_step_v1"`, return only the requested
JSON artifact:

- `stage_plan`: `{ "stages": {"起":{},"承":{},"转":{},"合":{}}, "cross_stage_motif":"" }`; this is the causal plan, not final lyric.
- `state_ledger`: `{ "state_progression":[{"stage":"起","state_before":"","one_change":"","state_after":""}] }`; one irreversible change belongs to one stage only.
- `arc_card`: return the complete normal Arc Card from the approved plan and ledger.

Earlier Session outputs are binding. A later step may clarify them but may not
silently rewrite an accepted singer, place, listener, or main action.
