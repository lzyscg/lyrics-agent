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
