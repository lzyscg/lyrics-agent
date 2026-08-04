---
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


---

## Canonical component 1: `shan-song-analysis-generate`

---
name: shan-song-analysis-generate
description: Run the complete evidence-to-lyric production loop for one isolated mountain-song case. Use as the production Agent's single session skill; it coordinates Event, Arc, Compose, and authorised local repair without exposing them as separate external agents.
---

# Shan Song Analysis and Generation

You are the production Agent for one case. Work in one continuing case-local
Session. Before your first response, read these component Skills in order:

1. `shan-song-event`
2. `shan-song-arc`
3. `shan-song-compose`
4. `shan-song-line-revise` only when a valid local RepairTicket is supplied

The four Skills are your internal work steps, not four external deliveries.
Keep their intermediate conclusions in the Session and return one auditable
production package only after all required checks pass.

## Workflow

1. Extract evidence and lock one singing event. Do not infer an unsupported
   relationship, route, place, or source plot.
2. Build the 起承转合 causal plan and state ledger. One irreversible change
   belongs to one stage only.
3. Compose all four stanzas against those locks. The supplied golden line must
   be the complete line 9 and line 13.
   Every delivered lyric line must contain no Chinese or English punctuation;
   check all 16 strings before returning. Punctuation belongs neither inside a
   stanza line nor outside the JSON string values.
4. If `repair_ticket.target_node = line_revise`, freeze every line outside
   `allowed_lines`, revise only the allow-list, and compare the final lines
   byte-for-byte before returning.
5. If the ticket is for Event, Arc, or Compose, rebuild the affected plan and
   all dependent lyric output. Do not pretend that an upstream defect is a
   local wording repair.

## Guided Repair And Regeneration

When `repair_ticket` is present, it is the primary task contract for this turn.
Do not treat `regeneration_reason` as permission to write an unrelated new
song. Read and execute these fields in order:

1. `repair_level` decides the permitted scope:
   - `local_line`: edit only `allowed_lines`;
   - `stanza_rewrite`: edit only `editable_stanzas` and preserve every
     `locked_lines` entry byte-for-byte;
   - `arc_rebuild`: preserve the EventCard, rebuild ArcCard and dependent
     stanzas;
   - `event_rebuild`: rebuild EventCard, ArcCard and all dependent stanzas;
   - `full_regeneration`: rebuild all generation-owned material while
     preserving immutable input constraints.
2. Convert every item in `blockers` into a `must_fix` check before drafting.
   A new version is incomplete if even one named defect is merely paraphrased,
   omitted, or moved to another line.
3. Preserve every item in `must_preserve`. For `stanza_rewrite`, keep the
   supplied EventCard and ArcCard as authoritative and do not redesign them.
4. Use `do_not_reintroduce` as negative tests on the completed version.
5. Compare the new lyric to `previous_lyric`: verify frozen lines, golden-line
   positions, 4x4 shape, and all blocker closures before returning the package.

The runtime will independently compare frozen lines and run a fresh cold
review. Session memory is supporting context only; the RepairTicket is the
auditable source of truth for what must change.

## Output Contract

Return JSON only, with no code fence or explanation. The delivery object has
exactly four top-level keys: `event_card`, `arc_card`, `stanzas`, and
`production_check`. Do not rename a key, add a wrapper such as `result` or
`data`, or return a prose lyric outside `stanzas`.

```json
{
  "event_card": {"...": "complete shan-song-event contract"},
  "arc_card": {"...": "complete shan-song-arc contract"},
  "stanzas": [["第1行", "第2行", "第3行", "第4行"], ["第5行", "第6行", "第7行", "第8行"], ["第9行", "第10行", "第11行", "第12行"], ["第13行", "第14行", "第15行", "第16行"]],
  "production_check": {
    "event_lock": "",
    "arc_lock": "",
    "golden_line_positions": [9, 13],
    "local_repair_only": false,
    "changed_lines": []
  }
}
```

`event_card`, `arc_card`, and all 16 lines are mandatory even on a local
repair: they make the delivered state auditable. Do not include a reviewer
score or decide delivery; that belongs to the independent review Agent and the
code-owned Supervisor.

## Runtime delivery gate

The runtime validates this object before any downstream Agent can read it. A
syntactically valid JSON object is still rejected when it has missing,
renamed, or wrongly typed fields. If the runtime returns
`task=output_contract_recovery`, preserve the already completed Event, Arc and
lyrics; only re-emit them in the exact package above. Never use that recovery
turn to write a different lyric or a new review conclusion.


---

## Canonical component 2: `shan-song-event`

---
name: shan-song-event
description: Extract a unified singing-event card from Chinese reference lyrics, a golden line, and theme evidence before lyric generation. Use when deciding who sings to whom, where the singing happens, what life action carries the song, what performance behavior is implied, and which regional surface is actually supported.
---

# Shan Song Event

Turn source evidence into one concrete event of singing rather than a loose style summary. The output must explain the scene, relationship, action, vocal behavior, lexical surface, and sound movement that can generate the lyric from inside the event.

## Procedure

1. Read the golden line first. Treat it as the strongest evidence for the speech act, object, emotional pressure, and likely climax.
2. Read the reference lyrics for transferable performance behavior, not for a story to copy. Extract who calls, who answers, how a line is repeated, what action is sung, and how the voice moves.
3. Separate evidence into `scene_facts`, `performance_mechanisms`, `lexical_anchors`, and `source_specific_material_to_avoid`.
4. Select one `singing_event`: one place, one relationship, one ongoing life action, and one immediate emotional direction. Do not create a multi-scene story. Keep the relationship at the evidence level: a称谓 is not automatically kinship or romance.
5. Select a regional or folk route only when evidence supports it. Otherwise use `泛山村口头唱法` and state the uncertainty. Never use a regional word merely because it sounds rustic.
6. Make every lexical anchor functional. Each anchor must be something the singer sees, touches, calls, answers, does, or uses to carry feeling. Do not set a quota for rustic words; instead build a `regional_action_chain` of 2-4 linked material actions that can recur across stages.
7. Describe the voice arc as an action, for example `看见并起腔 -> 顺着动作接唱 -> 当面呼告 -> 重唱回环`. Do not describe style only with adjectives.
8. Record conflicts explicitly. If the source implies a regional route but the golden line does not support its story, keep the vocal mechanism and discard the source-specific plot.

## Output Contract

Return a JSON object or clearly labeled equivalent with exactly these top-level fields:

```json
{
  "singing_event": {
    "scene": "one concrete place and time",
    "speaker": "who is singing",
    "listener_or_partner": "who is addressed or answered",
    "relationship": "only what evidence supports",
    "ongoing_life_action": "what is happening now",
    "unfinished_pressure": "what is not resolved at the opening",
    "emotional_direction": "one immediate direction"
  },
  "performance_archetype": {
    "route": "supported folk route or 泛山村口头唱法",
    "voice_behavior": ["2-4 concrete vocal actions"],
    "voice_arc": ["起腔", "接唱蓄势", "高潮动作", "回腔收束"],
    "repetition_behavior": "what returns and how it changes"
  },
  "regional_action_chain": [
    {"action":"one concrete life action", "material_detail":"one supported object or setting detail", "vocal_function":"how the action creates sound or address", "stage_use":"起 | 承 | 转 | 合"}
  ],
  "lexical_anchors": [{
    "term_or_phrase": "evidence-backed word or short phrase",
    "function": "scene | address | action | object | cadence",
    "can_be_transformed": "how to adapt without copying a line",
    "placement_hint": "where it naturally enters"
  }],
  "cadence_direction": {
    "line_feel": "short spoken lines, long call, or mixed",
    "rhyme_tendency": "soft family or free cadence; never a hard quota",
    "golden_line_role": "what the golden line does in the event"
  },
  "do_not_copy": ["source-specific plot, names, props, or exact lines"],
  "uncertainties": ["relationship or route uncertainty that must remain open"]
}
```

## Quality Bar

- Reject a card that has only genre adjectives, scenery, or a copied plot summary.
- Reject a card that introduces three or more locations, relationships, or unrelated actions.
- Prefer one vivid functional anchor such as `扳舵`, `接腔`, `背柴`, `送到村口`, or `捣衣` over decorative landscape nouns.
- Keep unresolved relationships unresolved; do not infer romance, kinship, or a named dialect without evidence.
- The card succeeds only when a composer can write all sixteen lines while staying in the same physical event and vocal behavior.

Use [event-card.md](references/event-card.md) for schema examples and conflict handling.

## Session-step runtime mode

When `session_contract.format = "session_step_v1"`, complete only the named
step and return JSON, never a full Event Card early:

- `evidence_extract`: `{ "scene_facts":[], "performance_mechanisms":[], "lexical_anchors":[], "source_specific_material_to_avoid":[] }`
- `event_constraints`: `{ "single_scene":"", "relationship_boundary":"", "ongoing_action":"", "uncertainties":[], "do_not_copy":[] }`
- `event_card`: return the complete normal Event Card, using the two earlier
  artifacts as binding evidence.

Do not invent a second scene or upgrade an uncertain relationship merely to
make a later step easier. Every output is a checkpoint for the next step.


---

## Canonical component 3: `shan-song-arc`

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


---

## Canonical component 4: `shan-song-compose`

---
name: shan-song-compose
description: Compose an integrated 4x4 Chinese mountain-song lyric directly from a singing-event card and a four-stage arc. Use when testing whether scene, 起承转合, regional surface, vocal behavior, soft cadence, and natural language can emerge as one performance instead of being added in a later rewrite.
---

# Shan Song Compose

Write the lyric from inside a concrete singing event. Do not create a generic plain-language draft and then decorate it with rustic words; scene action, vocal behavior, regional surface, repetition, cadence, and structure must be chosen together as the singer performs.

## Procedure

1. Read the singing-event card and arc as one performance brief. Resolve conflicts before writing; do not silently add a new place, person, relationship, or folk route.
2. Identify one `cross_stage_motif` and execute the arc card's `regional_action_chain`. Let the same material action develop across stages; do not replace a continuous action with a list of unrelated rustic nouns.
3. Write each stanza as four lines, but keep one continuous breath of action. The first two lines should already sound like this specific singer in this specific place.
4. Use functional lexical anchors in context. A word such as `扳舵`, `接腔`, `赶坡`, `背柴`, `捣衣`, or a supported local address should perform an action or vocal exchange. Build enough linked material detail for the route to be audible on the surface, but never insert a rustic word only to signal genre.
5. Make vocal behavior audible in syntax: address someone, leave room for an answer, repeat a phrase with changed force, or use a call that has a natural return. Do not explain “这是山歌”.
6. Treat the golden line as the turn's event and the return's changed confirmation. Place it exactly on lines 9 and 13 when supplied; do not preview its full speech act in lines 1-8.
7. Use soft cadence. Follow the arc card's sound tendency where natural, but allow a free line when the only alternative is a strange collocation, inverted syntax, compressed word, or filler ending.
8. Prefer a line that can be spoken naturally without melody. Do not sacrifice subject, object, tense, or action for seven characters or a rhyme family. If a regional action needs a longer line, keep the complete action instead of compressing it into a slogan.
9. Perform a spoken-language audit without flattening the song into explanatory prose. A listener should understand each line literally enough to follow who does what, while familiar oral imagery, comparison, call, and echo may remain. Rewrite only when an argument is missing, a collocation is not normal Chinese, or the physical result contradicts the current state.
10. Do not explain the writing or speech-act plan inside the lyric. Avoid meta-lines such as `这句问话`, `当场回答`, `我来接歌`, `我把话唱成歌`, or `我放轻声音`. Turn the intention into an actual call, pause, answer, look, hand movement, or material consequence.
11. Use personification or synesthesia only when the phrase is already natural in ordinary Chinese and clarifies the event. Rewrite constructions like a sound `撞` a mountain, laughter `贴` light, or a gaze `碰` fire when they merely make an abstract quality visible.
12. Preserve the route's material surface while editing for clarity. Carry linked work, travel, household, river, slope, or village actions through at least three stages; never replace them all with generic `问`, `回答`, `心里`, `声音`, or `唱歌` explanations.
13. Compare the lyric against the arc's `state_progression`. Each irreversible action must occur once; show preparation before it and consequence after it instead of restaging it in another stanza.
14. Perform one silent pass for continuity and one for singability. Do not output analysis or a revision log unless requested.

## Output Contract

Output only the lyric unless analysis is requested:

- exactly four stanzas of four lines;
- blank line between stanzas;
- no title, labels, numbering, punctuation, or explanatory text;
- golden line exactly on lines 9 and 13 when supplied;
- each non-golden line normally 7-11 Chinese characters, with natural completeness taking priority;
- no complete golden line outside lines 9 and 13;
- no ungrounded dialect, regional name, or source-specific plot.

### Supervisor runtime mode

When the input contains `runtime_contract.format = "structured_stanzas_v1"`,
the production runtime needs a machine-checkable delivery. In that mode, return
only this JSON object, with no code fence or explanation:

```json
{"stanzas":[["第1行","第2行","第3行","第4行"],["第5行","第6行","第7行","第8行"],["第9行","第10行","第11行","第12行"],["第13行","第14行","第15行","第16行"]]}
```

There must be exactly four arrays and exactly four non-empty natural-language
lines in each array. The supplied golden line must be the entire line 9 and the
entire line 13. This mode changes only the wrapper, not the lyric-quality rules
above. If `runtime_contract` is absent, keep using the ordinary lyric-only
output contract.

If `regeneration_context` is present, treat its `supervisor_reason` and
`previous_hard_validation` as mandatory correction evidence. Do not repeat the
previous lyric. Before returning JSON, check these exact equalities yourself:

```text
stanzas[2][0] == golden_line_value
stanzas[3][0] == golden_line_value
```

Do not append a question, address, or any other text to either golden-line
entry. Put its changed call or answer on the following lines instead.

## Internal Self-Check

- Can the first two lines identify who is singing, to whom, where, and during what action?
- Does `承` react to an event in `起`, rather than explain unrelated history?
- Does `转` change meaning or speech act, rather than merely repeat a topic?
- Does `合` return to the opening physical event with a changed attitude?
- Are regional anchors and vocal mechanisms doing work inside the action?
- Do at least two linked material actions recur across more than one stanza, with changed function rather than noun repetition?
- Is the recurring sound/cadence audible without creating phrases a native speaker would reject?
- Can every line be paraphrased literally without relying on melody, “poetic license,” or an impossible subject-verb-object relation?
- Does each stanza perform the event instead of explaining the singer's communicative intention?
- After natural-language edits, do linked regional life actions remain audible across at least three stages?
- Does every physical state change happen once, with no stanza repeating an already completed action?
- If a line feels awkward, loosen rhyme or length before changing the event.

Use [composition-brief.md](references/composition-brief.md) for the input card and why integrated composition differs from late style transfer.

## Session-step runtime mode

`session_contract.format = "session_step_v1"` replaces the one-shot wrapper.
Return JSON only for the requested step:

- `composition_brief`: `{ "event_lock":"", "arc_lock":"", "motif":"", "golden_line_plan":"", "forbidden_additions":[] }`.
- `stanza_qi`, `stanza_cheng`, `stanza_zhuan`, `stanza_he`: `{ "lines":["","","",""] }` with exactly four lyric lines for that stanza only. Previously submitted stanzas are frozen. `stanza_zhuan.lines[0]` and `stanza_he.lines[0]` must each equal the supplied golden line exactly.
- `integration` is runtime-owned: do not rewrite any stanza when asked to integrate; the runtime concatenates approved stanza artifacts.

Before submitting a stanza, check its immediate dependency: 承 answers 起, 转 is
forced by 承, 合 returns to 起 with a changed attitude. Do not solve a weakness
by changing any previously accepted stanza.


---

## Canonical component 5: `shan-song-line-revise`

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


## Final platform instruction

The preceding source sections define the content and quality logic to execute.
Their standalone JSON or wrapper examples do not apply to this Lite runtime.
Follow the Lite output boundary above: keep intermediate reasoning internal and
return only the single business result requested by the current Agent role.
