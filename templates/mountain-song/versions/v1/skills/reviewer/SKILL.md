---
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


---

## Canonical component 1: `shan-song-unity-review`

---
name: shan-song-unity-review
description: Independently evaluate whether a 4x4 Chinese mountain-song lyric meets production quality by unifying its singing event, 起承转合 arc, regional surface, vocal behavior, cadence, and natural language. Use in a fresh review context after generation, when comparing skill prototypes, diagnosing plain vernacular text with folk labels, or identifying the smallest useful next experiment.
---

# Shan Song Unity Review

Diagnose unity rather than count rustic words. Review whether the lyric sounds like one person performing one situated song, and identify whether each weakness comes from the event card, arc, performance behavior, lexical surface, cadence, or language.

## Procedure

1. Run production review in a fresh context that did not compose the lyric. If you generated the lyric in the same context, return only a provisional diagnostic and require an independent reviewer before declaring production readiness.
2. Judge the lyric text before reading its event or arc rationale. Assume at least one defect may exist; do not reward an intention that is visible only in a planning card.
3. Mark every interface-required verbatim span as `immutable_input` before judging line ownership. If the lyric reproduces an immutable golden line exactly and in the required positions, its source wording cannot enter `blocking_problem_lines`; record any inherent defect once in `input_constraint_risks`. The generated setup, reference, placement, and changed function of both returns remain reviewable and can still block.
4. Audit all sixteen lines internally. Separate `blocking_problem_lines` from `optional_polish_lines`. A blocking line is editable by the generation pipeline and has an incomplete or nonidiomatic sentence, broken reference, impossible subject-verb-object relation, role/state contradiction, damage to the golden-line setup, forced compression, redundant location/action, or explanatory meta-language. Optional polish is limited to an immediately understandable conventional oral image, a true synonym preference, or mild repetition whose removal would not make the line more grammatical, concrete, or performed.
5. Reconstruct the implied singing event: speaker, listener, place, ongoing action, and physical anchor.
6. Build a stanza-by-stanza state ledger. Mark a repeated or reversed physical transition such as docking twice, leaving twice, or solving the obstacle before the golden-line turn.
7. Map the four stanzas to 起、承、转、合. Check reaction and consequence, not just topical similarity.
8. Trace performance behavior: where does the singer call, answer, leave space, repeat, intensify, or return? Also flag explanatory meta-language that names the question, answer, voice, or song instead of performing it.
9. Trace each regional or folk word to a function. Mark it `functional`, `decorative`, `unsupported`, or `source-copy-risk`.
10. Inspect cadence and line length as soft evidence. Count lengths and end sounds, but do not mark a lyric bad merely because one line is free if its speech is natural.
11. Score the lyric on the 100-point production rubric in [review-rubric.md](references/review-rubric.md). Use `direct` only when hard gates pass, production score is at least 90, natural language is at least 22/25, people-and-scene at least 17/20, performance at least 12/15, anti-homogeneity at least 4/5, there are zero generation-owned blocking lines, and the review text contains no admitted language/performance defect. A phrase cannot be called `optional` merely because it is "山歌口语" after you have identified it as redundant, compressed, omitted, unidiomatic, grammatically incomplete, a forced collocation, or explanatory meta-language. Use `light_edit` for one to four local generation-owned blocking lines when the event and arc remain valid. Use `no` for structural failure or more than four interdependent generation-owned blockers. Use `blocked_by_input` only when an immutable input is unintelligible, internally contradictory, or unsafe and requires its owner to act.
12. Classify the main failure mode: `event_missing`, `arc_pasted`, `performance_added_late`, `explanatory_meta_language`, `cadence_overridden_language`, `forced_figurative_collocation`, `action_state_repeated`, `route_mixed`, `golden_line_detached`, `input_constraint_risk`, or `unity_pass`.
13. Recommend no more than three revisions, ordered by causal leverage. Route immutable-input risks to the input contract owner, never to line revision. Do not recommend a rustic-word quota unless evidence shows a genuine lack of functional surface.

## Mandatory inspection workcard

Complete the following five passes in order before assigning a score. The
output evidence must make every pass auditable by the Supervisor.

1. `line_language`: inspect all 16 editable lines for complete sentence
   structure, literal paraphrase, reference and normal collocation. A missing
   structural particle that leaves the sentence incomplete, an impossible
   subject-verb-object relation, or an unsupported compressed phrase is a
   blocker, not optional polish.
   For every verb phrase, make a plain-Chinese back-translation without
   retaining rhyme or folk surface. Check its directional/result complement
   and object relation: a movement word cannot be attached merely to fill a
   rhyme position, and a request must state an action its requested object can
   actually perform. If the paraphrase changes the action, or a phrase is only
   defensible as rhyme-driven compression, mark that exact line as a blocker;
   do not excuse it as “山歌口语” without a complete literal paraphrase.
2. `event_reconstruction`: write one speaker, listener, place, ongoing action
   and physical anchor solely from the lyric. Also build two inventories:
   - `prop_inventory`: every material object, its first line, prior support,
     and the action it enables;
   - `time_inventory`: every explicit time marker and the elapsed-action bridge
     that makes the transition possible.
   A transition-enabling prop cannot first appear at the instant it is used
   unless the established ongoing action already implies it. For example, a
   singer washing clothes by a river cannot suddenly `解船缆` and cross in a
   boat without any earlier boat, landing, or transport anchor. Likewise, a
   brief `忽然听见` exchange cannot become `从清晨唱到日头落` without an
   intervening duration cue. These are Compose blockers, not harmless poetic
   ellipsis. If speaker, listener, place, action, prop route, or time route
   cannot be reconstructed, classify the failure as Event or Compose ownership.
   Do not demand literal noun pre-announcement for every conventional tool.
   Riverbank clothes-washing can naturally imply a washing stone or beater;
   these do not create a new route. Distinguish a nearby tool of the ongoing
   action from a boat, key, vehicle, door, rope, or other prop that suddenly
   enables a new location or irreversible transition.
3. `state_ledger`: record before/change/after for 起承转合. An irreversible
   action, request or arrival may happen once only. A request repeated after
   it has already been fulfilled is a blocker and normally belongs to Arc or
   Compose.
4. `performance_syntax`: mark direct call, answer, pause, repeat, escalation
   and release. A line that merely says someone is singing, asking or calling
   is not itself performance evidence; it may remain optional only when a
   direct performed syntax immediately carries the same stage.
5. `repair_scope`: for every blocker, choose `line_revise` only when one to
   four named lines can repair it without changing Event, Arc, singer,
   listener, place or state ledger. Otherwise route the earliest owning node.

Do not use a high total score to downgrade a blocker discovered in any pass.

Before returning the final decision, validate every proposed `minimal_fix`
with the same line-language test. A suggestion must not repeat the diagnosed
compression (`哥歌声` remains unnatural), introduce a new prop, or point to a
different line without naming that related line explicitly. When no safe
single-line wording exists, describe the required function instead of
inventing a defective replacement.

## Direct-release downgrade guard

Before returning `direct`, reread `optional_polish_lines` and all five workcard
fields. Promote the line to `blocking_problem_lines` when your own evidence
uses any of these findings: `冗余`, `压缩`, `省略`, `不自然`, `病句`, `语法`,
`搭配`, `缺主语`, `缺宾语`, `元语言`, `解释`, `硬凑`, or an equivalent factual
description. Name the line, give a minimal fix, and set `repair_owner`.

In particular, a generated line such as `姐姐山歌起了腔`, `山歌越唱声越高`,
`有人在唱歌`, `我来接歌`, or `把心意唱出来` describes singing instead of
performing a call, answer, request, or consequence. It is a generation-owned
blocker when it carries a stage's setup, escalation, or release. The presence
of a direct call elsewhere in the stanza does not cancel that defect.

Likewise, `请月亮照你回家转` fails the verb-complement check: `照` may
illuminate a road or person, but cannot make the person “回家转” in that
construction. A rhyme or dialect label never repairs this relation. Return a
named blocker and a minimal natural rewrite instead of releasing it.

Apply the same test to dialect-looking word order. `酒瓶瓶高来我慢慢倒`
does not mean a complete ordinary action: “高来” has no valid predicate role
for the bottle in that sentence and exists only to force the rhyme. Likewise,
`眼望穿` is not automatically valid because “望眼欲穿” is familiar; require
the lyric to preserve the ordinary subject and object relation in its own
sentence. If a back-translation needs the reviewer to silently insert or
change a verb, mark the line as a blocker.

Do not rescue a generated line by silently reordering its modifiers in the
back-translation. If an original order such as `那个我的郎` is rewritten in
the reviewer's paraphrase as `我的那个郎`, that reorder is itself evidence
that the generated line needs repair. Record it as a local language blocker.

Also reject an interrogative that has no recoverable center or argument.
`心里头想的是哪个` leaves “哪个” without a noun or an established choice
set; it is not a complete lyric sentence merely because the listener can
guess “人”. Mark the line as a local language blocker and require the missing
argument to be written explicitly, for example “哪个人”.

`optional_polish_lines` may contain only cosmetic preferences. Its `reason`
must never state that the line is defective. If one local line is defective,
return `light_edit`, not `direct`.

## Whole-lyric release floor

Before `direct`, reject a lyric when non-golden lines could move unchanged to
another common theme with only noun replacement; when its action chain is only
drinking, waiting, looking, feeling, or singing without a material consequence
across three stages; or when it introduces a mountain, home, road, or other
physical destination without earlier scene support. These are Compose blockers,
not optional taste differences.

Apply that floor to operational props and elapsed time as well. Boats, ropes,
vehicles, doors, keys, tools, gifts, and other objects that enable a state
transition need prior support or a naturally implied ongoing action. A new
all-day or overnight span needs an explicit bridge. Do not approve first and
call these omissions “poetic economy”.

## Output Contract

Return:

```json
{
  "overall_verdict": "pass | partial | fail",
  "production_ready": "direct | light_edit | no | blocked_by_input",
  "release_status": "ready | ready_with_accepted_input_risk | needs_input_owner_review | blocked_by_input",
  "production_score": 0,
  "hard_gates_pass": false,
  "independent_review": true,
  "checked_line_count": 16,
  "required_line_edits": 0,
  "reconstructed_event": {"speaker":"", "listener_or_partner":"", "scene":"", "ongoing_action":"", "physical_anchor":""},
  "axis_scores": {"natural_language":0, "people_and_scene":0, "line_continuity":0, "performance":0, "theme_and_golden_line":0, "substyle":0, "anti_homogeneity":0},
  "blocking_problem_lines": [{"line":1, "text":"", "literal_paraphrase":"", "reason":"", "minimal_fix":"", "repair_owner":"line_revise", "immutable_in_generation":false}],
  "optional_polish_lines": [{"line":4, "text":"", "reason":"", "possible_polish":""}],
  "input_constraint_risks": [{"type":"golden_line_naturalness", "source_text":"", "affected_lines":[9,13], "occurrence_count":2, "risk_count":1, "severity":"warning | needs_input_owner_review | blocked_by_input", "repair_owner":"input_contract_owner", "immutable_in_generation":true, "accepted_reference_evidence":"", "suggested_upstream_variant":""}],
  "state_ledger": [{"stage":"起", "state_before":"", "change":"", "state_after":""}],
  "evidence": {"起":"", "承":"", "转":"", "合":"", "performance":[], "functional_anchors":[], "awkward_lines":[]},
  "inspection_workcard": {"line_language":"", "event_reconstruction":"", "state_ledger":"", "performance_syntax":"", "repair_scope":""},
  "root_causes": [],
  "minimal_next_experiments": [],
  "do_not_fix_yet": [],
  "summary": "one concise release or repair summary"
}
```

## Scoring Guidance

- Score only evidence present in the final lyric. Cards explain root cause but cannot raise the score.
- Count only `blocking_problem_lines` in `required_line_edits`. A reviewer preference must not create an endless repair loop.
- Count a repeated immutable-input defect once in `input_constraint_risks`, never once per occurrence. Do not route it to line revision.
- For natural-language scoring, judge immutable golden lines by exact reproduction, contextual integration, reference, and performance function. Score their inherent wording only as an input risk because the generator cannot change it.
- Do not give full natural-language credit when any generation-owned line has a forced collocation, missing argument, unclear reference, or contradictory physical state.
- Do not block conventional and immediately understandable oral personification such as a valley returning an answer or dust falling back, unless it creates a real state or grammar contradiction.
- Do not give full performance credit when lines explain `问话`, `回答`, `声音`, or `唱歌` instead of enacting a call, answer, or reaction.
- A high regional-surface score requires functional anchors and a coherent route, not many rustic nouns.
- A high performance score requires call, answer, repetition, or release to be audible in the syntax.
- Name the root cause before proposing a surface fix. For example, repeated awkward rhyme is usually `cadence_overridden_language`, not a need for more rhyme instructions.

Use [review-rubric.md](references/review-rubric.md) for scoring anchors and root-cause examples.

## Session-step runtime mode

When `session_contract.format = "session_step_v1"`, this reviewer works in a
single fresh case-local Session but must keep each inspection pass separately
auditable. For `line_language`, `event_reconstruction`, `state_ledger`,
`performance_syntax`, or `repair_scope`, return only:

```json
{"evidence":"specific lyric evidence", "checked_lines":[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16], "findings":[{"line":1,"severity":"blocking | optional | none","reason":"","repair_owner":"line_revise | event | arc | compose | input_owner"}]}
```

For `review_decision`, aggregate the five stored pass artifacts into the full
normal review contract. Never erase an earlier blocking finding merely to make
the score pass; explicitly resolve it with evidence or retain it as a blocker.
`line_language` must list all sixteen line numbers in `checked_lines`; an
unlisted line is not considered inspected.
The reviewer still receives only lyric and hard-validation artifacts, never
Event/Arc cards or production history.


## Final platform instruction

The preceding source sections define the content and quality logic to execute.
Their standalone JSON or wrapper examples do not apply to this Lite runtime.
Follow the Lite output boundary above: keep intermediate reasoning internal and
return only the single business result requested by the current Agent role.
