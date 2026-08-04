"""Stage artifact contracts and the StageArtifactStore activation chain.

Implements the frozen artifact records and persistence for Pi Agent Loop v2:

- ``StageArtifact``           — workspace evidence written by agents (§6.3).
- ``LyricCandidateArtifact``  — candidate submitted by the generator (§5.3/§6.4).
- ``LyricArtifact``           — verbatim promotion of a candidate (§5.4).
- ``ReviewArtifact``          — raw reviewer evidence, never parsed (§5.5).

Design invariants enforced here (fail closed):

- Every Attempt freezes ``baseline_active_artifact_id`` plus the activation
  state version at creation time.  The first StageArtifact saved inside an
  Attempt must supersede the frozen baseline; subsequent saves must supersede
  the previous artifact of the same Attempt chain.
- Cross-version supersede and activation cycles are rejected.
- ``read_active_artifact`` joins the winning-Attempt ledger and only accepts a
  unique leaf; anything else fails closed.
- Lyric promotion copies lines verbatim from the candidate; the supervisor
  cannot pass lines, and only a winning Attempt's candidate is eligible.
- ReviewArtifact is created only after winner CAS, once per
  ``(case_id, reviewer_turn_id, source_reviewer_attempt_id, "review_artifact")``.
- Saving artifacts has no downstream side effects: no content version is
  created, no gate runs, nothing is routed or delivered (§11.1 item 12).

All state is persisted as JSON under ``case_dir`` and rebuilt on startup.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class StageArtifactError(Exception):
    """Base class for all stage-artifact store failures (fail closed)."""


class BaselineNotFrozen(StageArtifactError):
    """No baseline was frozen for this Attempt/key; saving fails closed."""


class BaselineMismatch(BaselineNotFrozen):
    """A baseline is frozen but the artifact supersedes the wrong artifact."""


class SupersedeChainBroken(StageArtifactError):
    """A subsequent save does not supersede the previous Attempt artifact."""


class ActivationMissing(StageArtifactError):
    """No active artifact can be resolved for the requested key."""


class AmbiguousActivation(StageArtifactError):
    """More than one candidate leaf is active for the requested key."""


class ActivationCycle(StageArtifactError):
    """Saving this artifact would create a cycle in the activation chain."""


class CrossVersionSupersede(StageArtifactError):
    """An artifact cannot supersede an artifact of a different content version."""


class BaselineVersionConflict(StageArtifactError):
    """The frozen baseline's activation state version is stale."""


class LyricDigestMismatch(StageArtifactError):
    """The accepted content_digest does not match the candidate's digest."""


class SupervisorLinesNotAllowed(StageArtifactError):
    """The supervisor may not supply lyric lines; lines come verbatim from
    the candidate."""


class ArtifactNotFromWinningAttempt(StageArtifactError):
    """The artifact's source Attempt is not a winning completed Attempt."""


class ReviewArtifactAlreadyExists(StageArtifactError):
    """A ReviewArtifact already exists for this deterministic key with a
    different payload."""


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Allowed StageArtifact kinds for the mountain-song generator (§6.1).
ALLOWED_STAGE_ARTIFACT_KINDS = (
    "reference_analysis",
    "event_card",
    "arc_plan",
    "lyric_draft",
    "repair_notes",
)

_LYRIC_LINE_COUNT = 16
_REVIEW_ARTIFACT_KEY_TYPE = "review_artifact"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _as_str_tuple(value: object, field_name: str) -> tuple[str, ...]:
    if isinstance(value, tuple):
        return value
    if isinstance(value, (list, set, frozenset)):
        return tuple(value)
    raise TypeError(f"{field_name} must be a tuple of strings")


def _as_lines(value: object, field_name: str) -> tuple[str, ...]:
    lines = _as_str_tuple(value, field_name)
    if len(lines) != _LYRIC_LINE_COUNT:
        raise ValueError(
            f"{field_name} must contain exactly {_LYRIC_LINE_COUNT} lines, "
            f"got {len(lines)}"
        )
    return lines


# ---------------------------------------------------------------------------
# Frozen dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True, eq=True)
class StageArtifact:
    """§6.3: immutable workspace-evidence record written by an agent.

    ``source_skill_names``/``source_skill_digests`` are derived from the
    skill-use lease / load receipt — the model cannot fill them directly.
    ``supersedes_artifact_id`` is ``None`` only for a true baseline artifact.
    """

    artifact_id: str
    case_id: str
    role: str
    session_id: str
    turn_id: str
    attempt_id: str
    model_step_index: int
    content_version: int
    template_id: str
    template_version: str
    template_digest: str
    platform_runtime_contract_version: str
    platform_runtime_contract_digest: str
    source_skill_use_lease_ids: tuple[str, ...]
    source_skill_load_receipt_ids: tuple[str, ...]
    source_skill_names: tuple[str, ...]
    source_skill_digests: tuple[str, ...]
    compaction_generation: int
    source_attempt_state_at_write: str
    kind: str
    content: str
    content_digest: str
    created_at: str
    supersedes_artifact_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in ALLOWED_STAGE_ARTIFACT_KINDS:
            raise ValueError(
                f"kind must be one of {ALLOWED_STAGE_ARTIFACT_KINDS}, "
                f"got {self.kind!r}"
            )
        for _field in (
            "source_skill_use_lease_ids",
            "source_skill_load_receipt_ids",
            "source_skill_names",
            "source_skill_digests",
        ):
            value = getattr(self, _field)
            if not isinstance(value, tuple):
                object.__setattr__(self, _field, _as_str_tuple(value, _field))


@dataclass(frozen=True, eq=True)
class LyricCandidateArtifact:
    """§5.3 / §6.4: candidate lyrics submitted by the generator.

    Pure evidence: saving it does NOT create a content version, run gates,
    or route anything.  ``source_role`` is always ``generator``.
    """

    artifact_id: str
    case_id: str
    source_role: str
    source_generator_turn_id: str
    source_generator_session_id: str
    source_attempt_id: str
    content_version_base: int
    lines: tuple[str, ...]
    canonical_text: str
    content_digest: str
    template_id: str
    template_version: str
    template_digest: str
    platform_runtime_contract_version: str
    platform_runtime_contract_digest: str
    source_skill_use_lease_ids: tuple[str, ...]
    source_attempt_state_at_write: str
    durable_receipt_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.lines, tuple):
            object.__setattr__(self, "lines", _as_lines(self.lines, "lines"))
        elif len(self.lines) != _LYRIC_LINE_COUNT:
            raise ValueError(
                f"lines must contain exactly {_LYRIC_LINE_COUNT} lines, "
                f"got {len(self.lines)}"
            )
        if not isinstance(self.source_skill_use_lease_ids, tuple):
            object.__setattr__(
                self,
                "source_skill_use_lease_ids",
                _as_str_tuple(
                    self.source_skill_use_lease_ids,
                    "source_skill_use_lease_ids",
                ),
            )


@dataclass(frozen=True, eq=True)
class LyricArtifact:
    """§5.4: accepted lyrics.  Lines are a verbatim copy of the winning
    candidate; the supervisor cannot modify them.  To change lyrics the
    supervisor must propose a repair and route back to the generator."""

    artifact_id: str
    case_id: str
    content_version: int
    source_generator_turn_id: str
    source_generator_session_id: str
    source_candidate_artifact_id: str
    lines: tuple[str, ...]
    canonical_text: str
    created_by_supervisor_turn_id: str
    content_digest: str

    def __post_init__(self) -> None:
        if not isinstance(self.lines, tuple):
            object.__setattr__(self, "lines", _as_lines(self.lines, "lines"))
        elif len(self.lines) != _LYRIC_LINE_COUNT:
            raise ValueError(
                f"lines must contain exactly {_LYRIC_LINE_COUNT} lines, "
                f"got {len(self.lines)}"
            )


@dataclass(frozen=True, eq=True)
class ReviewArtifact:
    """§5.5: raw natural-language review evidence.

    ``raw_text`` is stored verbatim — never truncated, rewritten, or parsed
    for pass/repair keywords (§11.1).  There is intentionally no ``decision``,
    ``scope``, ``affected_lines``, or fixed-JSON field.
    """

    artifact_id: str
    case_id: str
    content_version: int
    reviewer_turn_id: str
    reviewer_session_id: str
    source_reviewer_attempt_id: str
    agent_raw_output_id: str
    raw_text: str
    status: str
    content_digest: str
    template_digest: str
    platform_runtime_contract_digest: str
    attempt_transcript_checkpoint_id: str
    deterministic_commit_receipt_id: str


@dataclass(frozen=True)
class _FrozenBaseline:
    """Per-Attempt frozen baseline snapshot (§6.3)."""

    case_id: str
    turn_id: str
    attempt_id: str
    role: str
    kind: str
    content_version: int
    baseline_artifact_id: str
    activation_state_version: str


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


def _baseline_key(
    case_id: str,
    turn_id: str,
    attempt_id: str,
    role: str,
    kind: str,
    content_version: int,
) -> tuple:
    return (case_id, turn_id, attempt_id, role, kind, int(content_version))


def _chain_key_of(artifact: StageArtifact) -> tuple:
    return (
        artifact.case_id,
        artifact.turn_id,
        artifact.attempt_id,
        artifact.role,
        artifact.kind,
        int(artifact.content_version),
    )


def _review_key(
    case_id: str, reviewer_turn_id: str, source_reviewer_attempt_id: str
) -> tuple:
    return (
        case_id,
        reviewer_turn_id,
        source_reviewer_attempt_id,
        _REVIEW_ARTIFACT_KEY_TYPE,
    )


def _review_artifact_id(key: tuple) -> str:
    digest = _sha256_text("|".join(str(part) for part in key))
    return f"rev-art-{digest[:16]}"


def _lyric_artifact_id(candidate_artifact_id: str, content_version: int) -> str:
    return f"lyric-art-{candidate_artifact_id}-v{content_version}"


class StageArtifactStore:
    """Append-only, fail-closed artifact store scoped to one case directory.

    Persistence layout under ``case_dir``::

        stage_artifacts/<artifact_id>.json
        lyric_candidates/<artifact_id>.json
        lyric_artifacts/<artifact_id>.json
        review_artifacts/<artifact_id>.json
        baselines/<digest>.json

    In-memory state (indexes + activation chains) is rebuilt from disk on
    construction, so a restarted store resolves the same active leaf.
    """

    def __init__(self, case_dir: Path | str) -> None:
        self._case_dir = Path(case_dir)
        self._stage_dir = self._case_dir / "stage_artifacts"
        self._candidate_dir = self._case_dir / "lyric_candidates"
        self._lyric_dir = self._case_dir / "lyric_artifacts"
        self._review_dir = self._case_dir / "review_artifacts"
        self._baseline_dir = self._case_dir / "baselines"
        for directory in (
            self._stage_dir,
            self._candidate_dir,
            self._lyric_dir,
            self._review_dir,
            self._baseline_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        self._artifacts_by_id: dict[str, StageArtifact] = {}
        # chain key -> ordered list of artifact ids saved in that Attempt.
        self._chains: dict[tuple, list[str]] = {}
        self._candidates_by_id: dict[str, LyricCandidateArtifact] = {}
        self._lyrics_by_id: dict[str, LyricArtifact] = {}
        self._reviews_by_id: dict[str, ReviewArtifact] = {}
        self._reviews_by_key: dict[tuple, str] = {}
        self._baselines_by_key: dict[tuple, _FrozenBaseline] = {}
        self._next_seq = 0

        self._load_all()

    # ------------------------------------------------------------------
    # Baseline freezing (§6.3)
    # ------------------------------------------------------------------

    def freeze_attempt_baseline(
        self,
        case_id: str,
        turn_id: str,
        attempt_id: str,
        role: str,
        kind: str,
        content_version: int,
        baseline_artifact_id: str,
        activation_state_version: str,
    ) -> None:
        """Freeze the active artifact id + activation state version that this
        Attempt was created against.  Recorded per
        ``(case, turn, attempt, role, kind, content_version)``."""
        baseline = _FrozenBaseline(
            case_id=case_id,
            turn_id=turn_id,
            attempt_id=attempt_id,
            role=role,
            kind=kind,
            content_version=int(content_version),
            baseline_artifact_id=baseline_artifact_id,
            activation_state_version=activation_state_version,
        )
        key = _baseline_key(
            case_id, turn_id, attempt_id, role, kind, content_version
        )
        self._baselines_by_key[key] = baseline
        self._write_json(self._baseline_path(key), dataclasses.asdict(baseline))

    def verify_baseline_fresh(
        self,
        case_id: str,
        turn_id: str,
        attempt_id: str,
        role: str,
        kind: str,
        content_version: int,
        current_activation_state_version: str,
    ) -> bool:
        """Winner compare-and-set helper: True iff the activation state
        version recorded when this Attempt froze its baseline is unchanged.
        Raises ``BaselineNotFrozen`` if the Attempt never froze a baseline."""
        key = _baseline_key(
            case_id, turn_id, attempt_id, role, kind, content_version
        )
        baseline = self._baselines_by_key.get(key)
        if baseline is None:
            raise BaselineNotFrozen(
                f"no frozen baseline for case={case_id!r} turn={turn_id!r} "
                f"attempt={attempt_id!r} role={role!r} kind={kind!r} "
                f"content_version={content_version!r}"
            )
        if baseline.activation_state_version != current_activation_state_version:
            # Stale: the baseline moved since this Attempt was created.
            # (BaselineVersionConflict is available for callers that prefer
            # exception-based CAS; this API reports staleness via False.)
            return False
        return True

    # ------------------------------------------------------------------
    # StageArtifact activation chain (§6.3)
    # ------------------------------------------------------------------

    def save_stage_artifact(self, artifact: StageArtifact) -> StageArtifact:
        """Persist a StageArtifact and extend its Attempt's activation chain.

        Validation (fail closed, no business side effects):
        1. A baseline must have been frozen for this Attempt.
        2. The supersede target must be at the same content version.
        3. The save must not create an activation cycle.
        4. The first save in an Attempt must supersede a frozen baseline;
           subsequent saves must supersede the previous Attempt artifact.
        """
        records = self._baselines_for_attempt_of_artifact(artifact)
        if not records:
            raise BaselineNotFrozen(
                f"no frozen baseline for attempt={artifact.attempt_id!r} "
                f"role={artifact.role!r} content_version="
                f"{artifact.content_version!r}; freeze a baseline first"
            )

        target = (
            self._artifacts_by_id.get(artifact.supersedes_artifact_id)
            if artifact.supersedes_artifact_id is not None
            else None
        )
        if (
            target is not None
            and target.content_version != artifact.content_version
        ):
            # A version bump is allowed only at the boundary: the first save
            # of the new version may supersede the frozen baseline (the
            # previous version's leaf).  Superseding any other artifact of a
            # different content version fails closed.
            frozen_ids = {r.baseline_artifact_id for r in records}
            if artifact.supersedes_artifact_id not in frozen_ids:
                raise CrossVersionSupersede(
                    f"artifact {artifact.artifact_id!r} (content_version="
                    f"{artifact.content_version}) cannot supersede "
                    f"{target.artifact_id!r} (content_version="
                    f"{target.content_version})"
                )

        self._check_no_cycle(artifact)

        if artifact.artifact_id in self._artifacts_by_id:
            raise StageArtifactError(
                f"artifact_id {artifact.artifact_id!r} already exists; "
                "artifact ids must be unique"
            )

        chain_key = _chain_key_of(artifact)
        chain = self._chains.setdefault(chain_key, [])
        if not chain:
            frozen_ids = {r.baseline_artifact_id for r in records}
            if artifact.supersedes_artifact_id not in frozen_ids:
                raise BaselineMismatch(
                    f"first save in attempt {artifact.attempt_id!r} must "
                    f"supersede the frozen baseline (one of {sorted(frozen_ids)}), "
                    f"got {artifact.supersedes_artifact_id!r}"
                )
        else:
            tip = chain[-1]
            if artifact.supersedes_artifact_id != tip:
                raise SupersedeChainBroken(
                    f"subsequent save in attempt {artifact.attempt_id!r} must "
                    f"supersede the previous artifact {tip!r}, got "
                    f"{artifact.supersedes_artifact_id!r}"
                )

        seq = self._next_seq
        self._next_seq += 1
        chain.append(artifact.artifact_id)
        self._artifacts_by_id[artifact.artifact_id] = artifact
        self._write_json(
            self._stage_dir / f"{artifact.artifact_id}.json",
            {"seq": seq, "artifact": dataclasses.asdict(artifact)},
        )
        return artifact

    def read_active_artifact(
        self,
        case_id: str,
        role: str,
        kind: str,
        content_version: int,
        winning_attempt_ids: tuple[str, ...] | list[str],
    ) -> StageArtifact:
        """Resolve the unique active leaf for (case, role, kind, version).

        Joins the winning-Attempt ledger: only artifacts from winning
        Attempts are eligible, and a leaf is an eligible artifact not
        superseded by any other eligible artifact.  Fails closed with
        ``ActivationMissing`` / ``AmbiguousActivation``.
        """
        winning = set(winning_attempt_ids)
        if not winning:
            raise ActivationMissing(
                f"no winning attempts provided for case={case_id!r} "
                f"role={role!r} kind={kind!r} content_version={content_version}"
            )
        eligible = [
            artifact
            for artifact in self._artifacts_by_id.values()
            if artifact.case_id == case_id
            and artifact.role == role
            and artifact.kind == kind
            and artifact.content_version == content_version
            and artifact.attempt_id in winning
        ]
        if not eligible:
            raise ActivationMissing(
                f"no artifacts for case={case_id!r} role={role!r} "
                f"kind={kind!r} content_version={content_version} from "
                f"winning attempts {sorted(winning)}"
            )
        superseded_ids = {
            artifact.supersedes_artifact_id
            for artifact in eligible
            if artifact.supersedes_artifact_id is not None
        }
        leaves = [
            artifact
            for artifact in eligible
            if artifact.artifact_id not in superseded_ids
        ]
        if not leaves:
            raise ActivationMissing(
                f"no active leaf resolvable for case={case_id!r} "
                f"role={role!r} kind={kind!r} content_version={content_version}"
            )
        if len(leaves) > 1:
            raise AmbiguousActivation(
                f"multiple active leaves for case={case_id!r} role={role!r} "
                f"kind={kind!r} content_version={content_version}: "
                f"{sorted(a.artifact_id for a in leaves)}"
            )
        return leaves[0]

    # ------------------------------------------------------------------
    # Lyric candidate (§5.3 / §6.4)
    # ------------------------------------------------------------------

    def save_lyric_candidate(
        self, candidate: LyricCandidateArtifact
    ) -> LyricCandidateArtifact:
        """Pure persistence of a submitted candidate.  No content version,
        no gates, no routing, no promotion."""
        if candidate.artifact_id in self._candidates_by_id:
            existing = self._candidates_by_id[candidate.artifact_id]
            if existing == candidate:
                return existing
            raise StageArtifactError(
                f"candidate {candidate.artifact_id!r} already exists with a "
                "different payload"
            )
        self._candidates_by_id[candidate.artifact_id] = candidate
        self._write_json(
            self._candidate_dir / f"{candidate.artifact_id}.json",
            dataclasses.asdict(candidate),
        )
        return candidate

    # ------------------------------------------------------------------
    # Lyric promotion (§5.4)
    # ------------------------------------------------------------------

    def promote_candidate_to_lyric(
        self,
        candidate_artifact_id: str,
        content_digest: str,
        content_version: int,
        created_by_supervisor_turn_id: str,
        winning_attempt_ids: tuple[str, ...] | list[str],
    ) -> LyricArtifact:
        """Create a LyricArtifact by verbatim copy of the candidate.

        There is deliberately no ``lines`` / ``canonical_text`` parameter:
        the supervisor cannot modify lyrics.  The candidate must come from a
        winning completed Attempt, and ``content_digest`` must match the
        candidate's digest.
        """
        candidate = self._candidates_by_id.get(candidate_artifact_id)
        if candidate is None:
            raise ArtifactNotFromWinningAttempt(
                f"unknown candidate {candidate_artifact_id!r}; only a saved "
                "candidate from a winning attempt can be promoted"
            )
        if candidate.source_attempt_id not in set(winning_attempt_ids):
            raise ArtifactNotFromWinningAttempt(
                f"candidate {candidate_artifact_id!r} comes from attempt "
                f"{candidate.source_attempt_id!r}, which is not a winning "
                "completed attempt"
            )
        if content_digest != candidate.content_digest:
            raise LyricDigestMismatch(
                f"accept_generated_lyric content_digest {content_digest!r} "
                f"does not match candidate digest "
                f"{candidate.content_digest!r}"
            )

        lyric = LyricArtifact(
            artifact_id=_lyric_artifact_id(
                candidate.artifact_id, content_version
            ),
            case_id=candidate.case_id,
            content_version=int(content_version),
            # Provenance comes from the candidate, never the supervisor.
            source_generator_turn_id=candidate.source_generator_turn_id,
            source_generator_session_id=candidate.source_generator_session_id,
            source_candidate_artifact_id=candidate.artifact_id,
            # Verbatim copy — byte-for-byte identical to the candidate.
            lines=candidate.lines,
            canonical_text=candidate.canonical_text,
            created_by_supervisor_turn_id=created_by_supervisor_turn_id,
            content_digest=candidate.content_digest,
        )
        self._lyrics_by_id[lyric.artifact_id] = lyric
        self._write_json(
            self._lyric_dir / f"{lyric.artifact_id}.json",
            dataclasses.asdict(lyric),
        )
        return lyric

    # ------------------------------------------------------------------
    # Review artifact (§5.5)
    # ------------------------------------------------------------------

    def create_review_artifact(
        self,
        case_id: str,
        content_version: int,
        reviewer_turn_id: str,
        reviewer_session_id: str,
        source_reviewer_attempt_id: str,
        agent_raw_output_id: str,
        raw_text: str,
        template_digest: str,
        platform_runtime_contract_digest: str,
        attempt_transcript_checkpoint_id: str,
        deterministic_commit_receipt_id: str,
        winning_attempt_ids: tuple[str, ...] | list[str],
    ) -> ReviewArtifact:
        """Create the ReviewArtifact after winner CAS.

        Idempotent per ``(case_id, reviewer_turn_id,
        source_reviewer_attempt_id, "review_artifact")``: an identical repeat
        returns the existing record; a different payload raises
        ``ReviewArtifactAlreadyExists``.  ``raw_text`` is stored verbatim and
        is never parsed for a decision.
        """
        if source_reviewer_attempt_id not in set(winning_attempt_ids):
            raise ArtifactNotFromWinningAttempt(
                f"reviewer attempt {source_reviewer_attempt_id!r} is not a "
                "winning completed attempt; ReviewArtifact is only created "
                "after winner CAS"
            )

        key = _review_key(case_id, reviewer_turn_id, source_reviewer_attempt_id)
        review = ReviewArtifact(
            artifact_id=_review_artifact_id(key),
            case_id=case_id,
            content_version=int(content_version),
            reviewer_turn_id=reviewer_turn_id,
            reviewer_session_id=reviewer_session_id,
            source_reviewer_attempt_id=source_reviewer_attempt_id,
            agent_raw_output_id=agent_raw_output_id,
            raw_text=raw_text,
            status="completed",
            content_digest=_sha256_text(raw_text),
            template_digest=template_digest,
            platform_runtime_contract_digest=platform_runtime_contract_digest,
            attempt_transcript_checkpoint_id=attempt_transcript_checkpoint_id,
            deterministic_commit_receipt_id=deterministic_commit_receipt_id,
        )

        existing_id = self._reviews_by_key.get(key)
        if existing_id is not None:
            existing = self._reviews_by_id[existing_id]
            if existing == review:
                return existing
            raise ReviewArtifactAlreadyExists(
                f"a ReviewArtifact already exists for key {key!r} with a "
                "different payload"
            )

        self._reviews_by_id[review.artifact_id] = review
        self._reviews_by_key[key] = review.artifact_id
        self._write_json(
            self._review_dir / f"{review.artifact_id}.json",
            {"key": list(key), "artifact": dataclasses.asdict(review)},
        )
        return review

    # ------------------------------------------------------------------
    # Lookups (audit retrievable even for failed/superseded Attempts)
    # ------------------------------------------------------------------

    def get_artifact(self, artifact_id: str) -> StageArtifact | None:
        return self._artifacts_by_id.get(artifact_id)

    def get_candidate(self, artifact_id: str) -> LyricCandidateArtifact | None:
        return self._candidates_by_id.get(artifact_id)

    def get_lyric_artifact(self, artifact_id: str) -> LyricArtifact | None:
        return self._lyrics_by_id.get(artifact_id)

    def get_review_artifact(self, artifact_id: str) -> ReviewArtifact | None:
        return self._reviews_by_id.get(artifact_id)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _baselines_for_attempt_of_artifact(
        self, artifact: StageArtifact
    ) -> list[_FrozenBaseline]:
        """All frozen baselines for this Attempt's (case, turn, attempt,
        role, content_version), across kinds."""
        return [
            baseline
            for key, baseline in self._baselines_by_key.items()
            if key[0] == artifact.case_id
            and key[1] == artifact.turn_id
            and key[2] == artifact.attempt_id
            and key[3] == artifact.role
            and key[5] == artifact.content_version
        ]

    def _check_no_cycle(self, artifact: StageArtifact) -> None:
        """Fail closed if saving this artifact would bend the chain back on
        itself.  Walks the supersede ancestors of the target; the new id must
        neither equal an ancestor nor be a re-issue of one (same id prefix)."""
        if artifact.supersedes_artifact_id is None:
            return
        ancestors: set[str] = set()
        current = self._artifacts_by_id.get(artifact.supersedes_artifact_id)
        while current is not None and current.artifact_id not in ancestors:
            ancestors.add(current.artifact_id)
            current = self._artifacts_by_id.get(
                current.supersedes_artifact_id
            )
        new_id = artifact.artifact_id
        for ancestor_id in ancestors:
            if new_id == ancestor_id or new_id.startswith(ancestor_id + "-"):
                raise ActivationCycle(
                    f"saving {new_id!r} superseding "
                    f"{artifact.supersedes_artifact_id!r} would create an "
                    f"activation cycle involving {ancestor_id!r}"
                )

    # -- persistence helpers -------------------------------------------

    def _baseline_path(self, key: tuple) -> Path:
        digest = _sha256_text("|".join(str(part) for part in key))
        return self._baseline_dir / f"baseline-{digest[:24]}.json"

    @staticmethod
    def _write_json(path: Path, payload: dict) -> None:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, path)

    def _load_all(self) -> None:
        loaded: list[tuple[int, StageArtifact]] = []
        for path in sorted(self._stage_dir.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            artifact = StageArtifact(**payload["artifact"])
            self._artifacts_by_id[artifact.artifact_id] = artifact
            loaded.append((int(payload.get("seq", 0)), artifact))
        # Rebuild per-Attempt chains in save order.
        for seq, artifact in sorted(loaded, key=lambda item: item[0]):
            self._chains.setdefault(_chain_key_of(artifact), []).append(
                artifact.artifact_id
            )
        if loaded:
            self._next_seq = max(seq for seq, _ in loaded) + 1

        for path in sorted(self._candidate_dir.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            candidate = LyricCandidateArtifact(**payload)
            self._candidates_by_id[candidate.artifact_id] = candidate

        for path in sorted(self._lyric_dir.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            lyric = LyricArtifact(**payload)
            self._lyrics_by_id[lyric.artifact_id] = lyric

        for path in sorted(self._review_dir.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            review = ReviewArtifact(**payload["artifact"])
            self._reviews_by_id[review.artifact_id] = review
            self._reviews_by_key[tuple(payload["key"])] = review.artifact_id

        for path in sorted(self._baseline_dir.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            baseline = _FrozenBaseline(**payload)
            key = _baseline_key(
                baseline.case_id,
                baseline.turn_id,
                baseline.attempt_id,
                baseline.role,
                baseline.kind,
                baseline.content_version,
            )
            self._baselines_by_key[key] = baseline


__all__ = [
    "ALLOWED_STAGE_ARTIFACT_KINDS",
    "StageArtifact",
    "LyricCandidateArtifact",
    "LyricArtifact",
    "ReviewArtifact",
    "StageArtifactStore",
    "StageArtifactError",
    "BaselineNotFrozen",
    "BaselineMismatch",
    "SupersedeChainBroken",
    "ActivationMissing",
    "AmbiguousActivation",
    "ActivationCycle",
    "CrossVersionSupersede",
    "BaselineVersionConflict",
    "LyricDigestMismatch",
    "SupervisorLinesNotAllowed",
    "ArtifactNotFromWinningAttempt",
    "ReviewArtifactAlreadyExists",
]
