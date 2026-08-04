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
