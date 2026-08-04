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
