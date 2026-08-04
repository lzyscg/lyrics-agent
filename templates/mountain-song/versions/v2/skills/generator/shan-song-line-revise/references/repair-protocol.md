# Repair Protocol Examples

## Local Repair

Original context: a singer sends a long call after a departing person.

- Flagged: `尾音追着脚步送远`
- Problem: the result lacks a clear person or destination.
- Local repair: `尾音追着你的脚步走远`

The repair keeps the same singer, listener, sound action, direction, stage, and cadence. No other line needs to change.

## Do Not Flatten

- Flagged: `你又一声落到坡弯`
- Weak repair: `你又回答了我的问题`
- Better repair: `你又把长腔送到坡弯`

The weak repair is grammatical but explains communication instead of performing it.

## Needs Regeneration

If one stanza says the boat has left, the next returns it to shore, and the golden-line stanza asks it to turn a second time, the problem is state planning rather than one awkward line. Return `needs_regeneration`; do not invent four replacement lines to conceal the broken arc.

## Immutable Input Risk

If lines 9 and 13 correctly reproduce a required golden line but the reviewer dislikes wording already present in that input, do not add either line to the repair allow-list. Return `needs_input_owner_review` and preserve both occurrences byte-for-byte. A fixed input cannot be both mandatory to reproduce and eligible for local rewriting.
