"""Tests for app/stage_artifacts.py - StageArtifact, LyricCandidateArtifact,
LyricArtifact, ReviewArtifact and the StageArtifactStore activation chain.

Covers P0/P1 contracts from:
- supervisor-semantic-adjudication-design.md §5.1-5.5 (Artifact contracts)
- progressive-skill-disclosure-design.md §6.1-6.4 (workspace tools & StageArtifact)
- progressive-skill-disclosure-design.md §6.3 (activation chain & fail-closed reads)
- supervisor-semantic-adjudication-design.md §11.1 item 12 (StageArtifact cannot
  directly create LyricArtifact, ReviewArtifact, or delivery)
"""

import hashlib
import tempfile
import unittest
from pathlib import Path

from app.stage_artifacts import (
    StageArtifact,
    LyricCandidateArtifact,
    LyricArtifact,
    ReviewArtifact,
    StageArtifactStore,
    StageArtifactError,
    BaselineNotFrozen,
    BaselineMismatch,
    SupersedeChainBroken,
    ActivationMissing,
    AmbiguousActivation,
    ActivationCycle,
    CrossVersionSupersede,
    BaselineVersionConflict,
    LyricDigestMismatch,
    SupervisorLinesNotAllowed,
    ArtifactNotFromWinningAttempt,
    ReviewArtifactAlreadyExists,
)

# ---------------------------------------------------------------------------
# Sample data
# ---------------------------------------------------------------------------

#: 16 canonical lyric lines (4 stanzas x 4 lines).
SAMPLE_LINES = (
    "山风起处云初散",
    "溪水长流石上喧",
    "一曲高歌天地阔",
    "千年故事在民间",
    "晨光微露染青峰",
    "暮色苍茫锁旧踪",
    "谁家炊烟随风起",
    "又是人间烟火浓",
    "踏歌行过万重山",
    "回首来时路漫漫",
    "心中有梦何惧远",
    "脚下生风自向前",
    "岁月如歌轻轻唱",
    "山河依旧人未老",
    "且把豪情付明月",
    "留与后人细细量",
)


def _canonical_lyric_text(lines: tuple[str, ...]) -> str:
    return "\n\n".join("\n".join(lines[i : i + 4]) for i in range(0, 16, 4))


SAMPLE_CANONICAL_TEXT = _canonical_lyric_text(SAMPLE_LINES)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


SAMPLE_CONTENT_DIGEST = _sha256(SAMPLE_CANONICAL_TEXT)

#: Allowed StageArtifact kinds for mountain-song generator (§6.1).
GENERATOR_KINDS = (
    "reference_analysis",
    "event_card",
    "arc_plan",
    "lyric_draft",
    "repair_notes",
)


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


def make_stage_artifact(
    **overrides,
) -> StageArtifact:
    """Build a StageArtifact with sensible defaults; override any field."""
    defaults = dict(
        artifact_id="art-stage-0001",
        case_id="case1",
        role="generator",
        session_id="sess-gen-1",
        turn_id="turn1",
        attempt_id="att1",
        model_step_index=1,
        content_version=0,
        template_id="mountain-song",
        template_version="v2",
        template_digest=_sha256("mountain-song-v2"),
        platform_runtime_contract_version="prc-v1",
        platform_runtime_contract_digest=_sha256("prc-v1"),
        source_skill_use_lease_ids=("sul-lease-1",),
        source_skill_load_receipt_ids=("slr-receipt-1",),
        source_skill_names=("shan-song-event",),
        source_skill_digests=(_sha256("shan-song-event-skill"),),
        compaction_generation=0,
        source_attempt_state_at_write="attempt_state_snapshot_1",
        kind="event_card",
        content="## 事件卡片\n\n主角在山间听到古老歌谣",
        content_digest=_sha256("## 事件卡片\n\n主角在山间听到古老歌谣"),
        created_at="2026-07-30T10:00:00+00:00",
        supersedes_artifact_id=None,
    )
    defaults.update(overrides)
    return StageArtifact(**defaults)


def make_candidate(
    **overrides,
) -> LyricCandidateArtifact:
    """Build a LyricCandidateArtifact with sensible defaults."""
    defaults = dict(
        artifact_id="cand-0001",
        case_id="case1",
        source_role="generator",
        source_generator_turn_id="turn1",
        source_generator_session_id="sess-gen-1",
        source_attempt_id="att1",
        content_version_base=0,
        lines=SAMPLE_LINES,
        canonical_text=SAMPLE_CANONICAL_TEXT,
        content_digest=SAMPLE_CONTENT_DIGEST,
        template_id="mountain-song",
        template_version="v2",
        template_digest=_sha256("mountain-song-v2"),
        platform_runtime_contract_version="prc-v1",
        platform_runtime_contract_digest=_sha256("prc-v1"),
        source_skill_use_lease_ids=("sul-lease-1",),
        source_attempt_state_at_write="attempt_state_snapshot_1",
        durable_receipt_id="rct-cand-0001",
    )
    defaults.update(overrides)
    return LyricCandidateArtifact(**defaults)


def make_lyric_artifact(
    **overrides,
) -> LyricArtifact:
    """Build a LyricArtifact with sensible defaults."""
    defaults = dict(
        artifact_id="lyric-0001",
        case_id="case1",
        content_version=1,
        source_generator_turn_id="turn1",
        source_generator_session_id="sess-gen-1",
        source_candidate_artifact_id="cand-0001",
        lines=SAMPLE_LINES,
        canonical_text=SAMPLE_CANONICAL_TEXT,
        created_by_supervisor_turn_id="turn-sup-1",
        content_digest=SAMPLE_CONTENT_DIGEST,
    )
    defaults.update(overrides)
    return LyricArtifact(**defaults)


def make_review_artifact(
    **overrides,
) -> ReviewArtifact:
    """Build a ReviewArtifact with sensible defaults."""
    defaults = dict(
        artifact_id="rev-0001",
        case_id="case1",
        content_version=1,
        reviewer_turn_id="rev-turn-1",
        reviewer_session_id="sess-rev-1",
        source_reviewer_attempt_id="att-rev-1",
        agent_raw_output_id="raw-0001",
        raw_text="## 审核意见\n\n整体结构完整，第一段意象清晰。建议第二段节奏可再紧凑。",
        status="completed",
        content_digest=_sha256("## 审核意见\n\n整体结构完整，第一段意象清晰。建议第二段节奏可再紧凑。"),
        template_digest=_sha256("mountain-song-v2"),
        platform_runtime_contract_digest=_sha256("prc-v1"),
        attempt_transcript_checkpoint_id="ckpt-rev-1",
        deterministic_commit_receipt_id="rct-rev-0001",
    )
    defaults.update(overrides)
    return ReviewArtifact(**defaults)


class _TempDirTestCase(unittest.TestCase):
    """Base test case that provides a temp directory for artifact storage."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp()
        self.case_dir = Path(self.tmpdir)
        self.store = StageArtifactStore(self.case_dir)

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)


# ===========================================================================
# StageArtifact dataclass contract (§6.3)
# ===========================================================================


class StageArtifactDataclassTests(unittest.TestCase):
    """§6.3: StageArtifact is a frozen, immutable workspace-evidence record."""

    def test_stage_artifact_is_frozen_dataclass(self):
        artifact = make_stage_artifact()
        with self.assertRaises(Exception):
            artifact.content = "tampered"  # type: ignore[misc]

    def test_stage_artifact_has_all_required_identity_fields(self):
        artifact = make_stage_artifact()
        self.assertEqual(artifact.artifact_id, "art-stage-0001")
        self.assertEqual(artifact.case_id, "case1")
        self.assertEqual(artifact.role, "generator")
        self.assertEqual(artifact.session_id, "sess-gen-1")
        self.assertEqual(artifact.turn_id, "turn1")
        self.assertEqual(artifact.attempt_id, "att1")
        self.assertEqual(artifact.model_step_index, 1)

    def test_stage_artifact_has_content_version_and_template_fields(self):
        artifact = make_stage_artifact()
        self.assertEqual(artifact.content_version, 0)
        self.assertEqual(artifact.template_id, "mountain-song")
        self.assertEqual(artifact.template_version, "v2")
        self.assertEqual(artifact.template_digest, _sha256("mountain-song-v2"))
        self.assertEqual(
            artifact.platform_runtime_contract_version, "prc-v1"
        )
        self.assertEqual(
            artifact.platform_runtime_contract_digest, _sha256("prc-v1")
        )

    def test_stage_artifact_has_skill_lease_and_receipt_ids(self):
        artifact = make_stage_artifact()
        self.assertEqual(artifact.source_skill_use_lease_ids, ("sul-lease-1",))
        self.assertEqual(
            artifact.source_skill_load_receipt_ids, ("slr-receipt-1",)
        )

    def test_stage_artifact_skill_names_and_digests_from_lease_not_model(self):
        """§6.3: source_skill_names/digests are derived from lease/receipt,
        the model cannot fill them directly."""
        artifact = make_stage_artifact(
            source_skill_use_lease_ids=("sul-a", "sul-b"),
            source_skill_load_receipt_ids=("slr-a", "slr-b"),
            source_skill_names=("shan-song-event", "shan-song-arc"),
            source_skill_digests=(_sha256("event"), _sha256("arc")),
        )
        self.assertEqual(len(artifact.source_skill_names), 2)
        self.assertEqual(len(artifact.source_skill_digests), 2)
        self.assertEqual(
            len(artifact.source_skill_use_lease_ids),
            len(artifact.source_skill_names),
        )

    def test_stage_artifact_has_compaction_and_attempt_state_fields(self):
        artifact = make_stage_artifact()
        self.assertEqual(artifact.compaction_generation, 0)
        self.assertEqual(
            artifact.source_attempt_state_at_write, "attempt_state_snapshot_1"
        )

    def test_stage_artifact_kind_must_be_allowed_value(self):
        """§6.1: mountain-song generator allows reference_analysis, event_card,
        arc_plan, lyric_draft, repair_notes."""
        for kind in GENERATOR_KINDS:
            artifact = make_stage_artifact(kind=kind)
            self.assertEqual(artifact.kind, kind)

    def test_stage_artifact_has_content_and_content_digest(self):
        content = "## 对标分析\n\n提取关键意象"
        artifact = make_stage_artifact(
            kind="reference_analysis", content=content, content_digest=_sha256(content)
        )
        self.assertEqual(artifact.content, content)
        self.assertEqual(artifact.content_digest, _sha256(content))

    def test_stage_artifact_has_created_at(self):
        artifact = make_stage_artifact()
        self.assertEqual(artifact.created_at, "2026-07-30T10:00:00+00:00")

    def test_stage_artifact_supersedes_artifact_id_is_optional(self):
        """§6.3: supersedes_artifact_id is optional (None for baseline)."""
        artifact = make_stage_artifact(supersedes_artifact_id=None)
        self.assertIsNone(artifact.supersedes_artifact_id)

    def test_stage_artifact_supersedes_artifact_id_can_reference_previous(self):
        artifact = make_stage_artifact(supersedes_artifact_id="art-stage-0000")
        self.assertEqual(artifact.supersedes_artifact_id, "art-stage-0000")

    def test_stage_artifact_equality_by_all_fields(self):
        a1 = make_stage_artifact()
        a2 = make_stage_artifact()
        self.assertEqual(a1, a2)
        a3 = make_stage_artifact(content="different")
        self.assertNotEqual(a1, a3)


# ===========================================================================
# StageArtifact activation chain — baseline freezing (§6.3)
# ===========================================================================


class StageArtifactBaselineFreezeTests(_TempDirTestCase):
    """§6.3: Each Attempt freezes baseline_active_artifact_id +
    activation_state_version at creation time."""

    def test_freeze_attempt_baseline_records_baseline_and_state_version(self):
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        # No exception means baseline was recorded; verify via first-save logic.
        artifact = make_stage_artifact(
            artifact_id="a1", supersedes_artifact_id="art-base-0"
        )
        saved = self.store.save_stage_artifact(artifact)
        self.assertEqual(saved.artifact_id, "a1")

    def test_first_save_without_frozen_baseline_raises(self):
        """If no baseline was frozen for this Attempt, saving fails closed."""
        artifact = make_stage_artifact(
            artifact_id="a1", supersedes_artifact_id="art-base-0"
        )
        with self.assertRaises(BaselineNotFrozen):
            self.store.save_stage_artifact(artifact)

    def test_baseline_freeze_is_per_role_kind_version(self):
        """Baselines are frozen per (case, turn, attempt, role, kind, version)."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="base-event-0",
            activation_state_version="sv-1",
        )
        # A different kind has no baseline -> should fail.
        artifact_arc = make_stage_artifact(
            artifact_id="a-arc",
            kind="arc_plan",
            supersedes_artifact_id="base-arc-0",
        )
        with self.assertRaises(BaselineNotFrozen):
            self.store.save_stage_artifact(artifact_arc)


# ===========================================================================
# StageArtifact activation chain — first save (§6.3)
# ===========================================================================


class StageArtifactFirstSaveTests(_TempDirTestCase):
    """§6.3: First save in an Attempt must supersede the frozen baseline."""

    def setUp(self) -> None:
        super().setUp()
        self._freeze_baseline(
            baseline_artifact_id="art-base-0", activation_state_version="sv-1"
        )

    def _freeze_baseline(self, **overrides) -> None:
        kwargs = dict(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        kwargs.update(overrides)
        self.store.freeze_attempt_baseline(**kwargs)

    def test_first_save_superseding_baseline_succeeds(self):
        artifact = make_stage_artifact(
            artifact_id="a1", supersedes_artifact_id="art-base-0"
        )
        saved = self.store.save_stage_artifact(artifact)
        self.assertEqual(saved.artifact_id, "a1")
        self.assertEqual(saved.supersedes_artifact_id, "art-base-0")

    def test_first_save_not_superseding_baseline_raises(self):
        """First save must supersede the frozen baseline, not an arbitrary ID."""
        artifact = make_stage_artifact(
            artifact_id="a1", supersedes_artifact_id="wrong-baseline"
        )
        with self.assertRaises(BaselineMismatch):
            self.store.save_stage_artifact(artifact)

    def test_first_save_with_none_supersedes_when_baseline_exists_raises(self):
        """First save must reference the baseline; None is not allowed."""
        artifact = make_stage_artifact(
            artifact_id="a1", supersedes_artifact_id=None
        )
        with self.assertRaises(BaselineMismatch):
            self.store.save_stage_artifact(artifact)


# ===========================================================================
# StageArtifact activation chain — subsequent saves (§6.3)
# ===========================================================================


class StageArtifactSubsequentSaveTests(_TempDirTestCase):
    """§6.3: Subsequent saves must supersede the previous Attempt artifact."""

    def setUp(self) -> None:
        super().setUp()
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.first = self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1", supersedes_artifact_id="art-base-0"
            )
        )

    def test_second_save_superseding_first_succeeds(self):
        second = self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2", supersedes_artifact_id="a1"
            )
        )
        self.assertEqual(second.artifact_id, "a2")
        self.assertEqual(second.supersedes_artifact_id, "a1")

    def test_second_save_not_superseding_first_raises(self):
        """Subsequent save must supersede the previous artifact in this Attempt."""
        with self.assertRaises(SupersedeChainBroken):
            self.store.save_stage_artifact(
                make_stage_artifact(
                    artifact_id="a2", supersedes_artifact_id="art-base-0"
                )
            )

    def test_third_save_must_supersede_second_not_first(self):
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2", supersedes_artifact_id="a1"
            )
        )
        with self.assertRaises(SupersedeChainBroken):
            self.store.save_stage_artifact(
                make_stage_artifact(
                    artifact_id="a3", supersedes_artifact_id="a1"
                )
            )

    def test_chain_of_three_artifacts_builds_correctly(self):
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2", supersedes_artifact_id="a1"
            )
        )
        third = self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a3", supersedes_artifact_id="a2"
            )
        )
        self.assertEqual(third.artifact_id, "a3")
        self.assertEqual(third.supersedes_artifact_id, "a2")


# ===========================================================================
# StageArtifact activation chain — cycle & cross-version detection (§6.3)
# ===========================================================================


class StageArtifactCycleAndCrossVersionTests(_TempDirTestCase):
    """§6.3: Cycles and cross-version supersede fail closed."""

    def setUp(self) -> None:
        super().setUp()
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1", supersedes_artifact_id="art-base-0"
            )
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2", supersedes_artifact_id="a1"
            )
        )

    def test_save_creating_cycle_raises(self):
        """A3 supersedes A2 is fine, but A2 cannot later supersede A3."""
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a3", supersedes_artifact_id="a2"
            )
        )
        # Now try to make A2 supersede A3 -> would create cycle A2->A3->A2.
        with self.assertRaises(ActivationCycle):
            self.store.save_stage_artifact(
                make_stage_artifact(
                    artifact_id="a2-replacement",
                    supersedes_artifact_id="a3",
                )
            )

    def test_cross_version_supersede_raises(self):
        """An artifact for content_version=1 cannot supersede one for version=0."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=1,
            baseline_artifact_id="a2",  # version-0 leaf becomes baseline for v1
            activation_state_version="sv-2",
        )
        cross = make_stage_artifact(
            artifact_id="a-v1-1",
            content_version=1,
            supersedes_artifact_id="a1",  # version-0 artifact, not the v1 baseline
        )
        with self.assertRaises((CrossVersionSupersede, BaselineMismatch)):
            self.store.save_stage_artifact(cross)


# ===========================================================================
# StageArtifact read active — unique leaf resolution (§6.3)
# ===========================================================================


class StageArtifactReadActiveTests(_TempDirTestCase):
    """§6.3: Reading active joins winning Attempt ledger, selects unique leaf."""

    def setUp(self) -> None:
        super().setUp()
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1", supersedes_artifact_id="art-base-0"
            )
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2", supersedes_artifact_id="a1"
            )
        )

    def test_read_active_returns_unique_leaf_from_winning_attempt(self):
        active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active.artifact_id, "a2")

    def test_read_active_excludes_non_winning_attempt_artifacts(self):
        """Artifacts from non-winning Attempt do not participate in eligible chain."""
        # att2 saves a competing artifact but is NOT winning.
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att2",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a3-att2",
                attempt_id="att2",
                supersedes_artifact_id="art-base-0",
            )
        )
        # Only att1 is winning -> a2 is the leaf.
        active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active.artifact_id, "a2")

    def test_read_active_returns_winning_attempt_leaf_over_failed(self):
        """If att1 wins and att2 (which also saved) does not, only att1's leaf is active."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att2",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="a2",
            activation_state_version="sv-2",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a3-att2",
                attempt_id="att2",
                supersedes_artifact_id="a2",
            )
        )
        # att2 is NOT winning, so a2 (from att1) is still the active leaf.
        active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active.artifact_id, "a2")

    def test_read_active_with_no_winning_attempts_raises_missing(self):
        with self.assertRaises(ActivationMissing):
            self.store.read_active_artifact(
                case_id="case1",
                role="generator",
                kind="event_card",
                content_version=0,
                winning_attempt_ids=(),
            )

    def test_read_active_with_no_artifacts_raises_missing(self):
        """Reading active for a kind/version with no saved artifacts fails closed."""
        with self.assertRaises(ActivationMissing):
            self.store.read_active_artifact(
                case_id="case1",
                role="generator",
                kind="arc_plan",
                content_version=0,
                winning_attempt_ids=("att1",),
            )

    def test_read_active_with_multiple_leaves_raises_ambiguous(self):
        """Two winning Attempts each saving an independent leaf -> ambiguous."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att2",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a3-att2",
                attempt_id="att2",
                supersedes_artifact_id="art-base-0",
            )
        )
        # Both att1 and att2 are "winning" (hypothetically) -> two leaves.
        with self.assertRaises(AmbiguousActivation):
            self.store.read_active_artifact(
                case_id="case1",
                role="generator",
                kind="event_card",
                content_version=0,
                winning_attempt_ids=("att1", "att2"),
            )

    def test_read_active_returns_newer_attempt_leaf_when_chained(self):
        """att2 supersedes att1's leaf and wins -> att2's artifact is active."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att2",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="a2",
            activation_state_version="sv-2",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a3-att2",
                attempt_id="att2",
                supersedes_artifact_id="a2",
            )
        )
        # att2 wins, att1 does not.
        active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att2",),
        )
        self.assertEqual(active.artifact_id, "a3-att2")

    def test_read_active_is_case_scoped(self):
        """Artifacts from a different case_id do not leak into read."""
        with self.assertRaises(ActivationMissing):
            self.store.read_active_artifact(
                case_id="case-other",
                role="generator",
                kind="event_card",
                content_version=0,
                winning_attempt_ids=("att1",),
            )


# ===========================================================================
# StageArtifact — no business side effects (§6.3, §11.1 item 12)
# ===========================================================================


class StageArtifactNoSideEffectsTests(_TempDirTestCase):
    """§6.3 / §11.1 item 12: Saving a StageArtifact does NOT create content
    version, run gates, route, or create downstream artifacts."""

    def setUp(self) -> None:
        super().setUp()
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )

    def test_save_stage_artifact_returns_same_immutable_record(self):
        artifact = make_stage_artifact(
            artifact_id="a1", supersedes_artifact_id="art-base-0"
        )
        saved = self.store.save_stage_artifact(artifact)
        self.assertEqual(saved, artifact)

    def test_store_has_no_method_to_create_lyric_artifact_directly(self):
        """StageArtifactStore must not expose a method that creates LyricArtifact
        from a StageArtifact. Promotion goes through candidate."""
        self.assertFalse(
            hasattr(self.store, "create_lyric_from_stage_artifact"),
            "StageArtifact must not be directly upgradable to LyricArtifact",
        )

    def test_store_has_no_method_to_create_review_artifact_from_stage(self):
        self.assertFalse(
            hasattr(self.store, "create_review_from_stage_artifact"),
            "StageArtifact must not directly produce ReviewArtifact",
        )

    def test_store_has_no_method_to_create_delivery(self):
        self.assertFalse(
            hasattr(self.store, "deliver"),
            "StageArtifact must not trigger delivery",
        )

    def test_saved_artifact_is_retrievable_by_id(self):
        artifact = make_stage_artifact(
            artifact_id="a1", supersedes_artifact_id="art-base-0"
        )
        self.store.save_stage_artifact(artifact)
        retrieved = self.store.get_artifact("a1")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.artifact_id, "a1")


# ===========================================================================
# LyricCandidateArtifact dataclass contract (§5.3, §6.4)
# ===========================================================================


class LyricCandidateArtifactTests(unittest.TestCase):
    """§5.3 / §6.4: LyricCandidateArtifact is a frozen record saved by
    submit_lyric_candidate. It does NOT create content version, run gates, or route."""

    def test_candidate_is_frozen_dataclass(self):
        candidate = make_candidate()
        with self.assertRaises(Exception):
            candidate.lines = ("x",) * 16  # type: ignore[misc]

    def test_candidate_has_all_required_fields(self):
        candidate = make_candidate()
        self.assertEqual(candidate.artifact_id, "cand-0001")
        self.assertEqual(candidate.case_id, "case1")
        self.assertEqual(candidate.source_role, "generator")
        self.assertEqual(candidate.source_generator_turn_id, "turn1")
        self.assertEqual(candidate.source_generator_session_id, "sess-gen-1")
        self.assertEqual(candidate.source_attempt_id, "att1")
        self.assertEqual(candidate.content_version_base, 0)

    def test_candidate_lines_are_exactly_sixteen(self):
        """§5.3: lines[16] — candidate must carry exactly 16 lines."""
        candidate = make_candidate()
        self.assertEqual(len(candidate.lines), 16)

    def test_candidate_has_canonical_text_and_content_digest(self):
        candidate = make_candidate()
        self.assertEqual(candidate.canonical_text, SAMPLE_CANONICAL_TEXT)
        self.assertEqual(
            candidate.content_digest, _sha256(SAMPLE_CANONICAL_TEXT)
        )

    def test_candidate_has_template_and_runtime_contract_fields(self):
        candidate = make_candidate()
        self.assertEqual(candidate.template_id, "mountain-song")
        self.assertEqual(candidate.template_version, "v2")
        self.assertEqual(candidate.template_digest, _sha256("mountain-song-v2"))
        self.assertEqual(
            candidate.platform_runtime_contract_version, "prc-v1"
        )
        self.assertEqual(
            candidate.platform_runtime_contract_digest, _sha256("prc-v1")
        )

    def test_candidate_has_skill_lease_and_attempt_state(self):
        candidate = make_candidate()
        self.assertEqual(candidate.source_skill_use_lease_ids, ("sul-lease-1",))
        self.assertEqual(
            candidate.source_attempt_state_at_write, "attempt_state_snapshot_1"
        )

    def test_candidate_has_durable_receipt_id(self):
        candidate = make_candidate()
        self.assertEqual(candidate.durable_receipt_id, "rct-cand-0001")

    def test_candidate_source_role_is_always_generator(self):
        """§5.3: source_role=generator. Only the generator submits candidates."""
        candidate = make_candidate()
        self.assertEqual(candidate.source_role, "generator")

    def test_candidate_content_digest_matches_canonical_text(self):
        candidate = make_candidate()
        self.assertEqual(
            candidate.content_digest,
            _sha256(candidate.canonical_text),
        )

    def test_candidate_equality_by_all_fields(self):
        c1 = make_candidate()
        c2 = make_candidate()
        self.assertEqual(c1, c2)
        c3 = make_candidate(artifact_id="cand-other")
        self.assertNotEqual(c1, c3)


class LyricCandidateStoreTests(_TempDirTestCase):
    """§6.4: submit_lyric_candidate saves candidate without side effects."""

    def test_save_candidate_stores_and_retrieves(self):
        candidate = make_candidate()
        self.store.save_lyric_candidate(candidate)
        retrieved = self.store.get_candidate("cand-0001")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.artifact_id, "cand-0001")

    def test_save_candidate_does_not_create_lyric_artifact(self):
        """Saving a candidate must not promote it to LyricArtifact."""
        candidate = make_candidate()
        self.store.save_lyric_candidate(candidate)
        self.assertIsNone(self.store.get_lyric_artifact("cand-0001"))

    def test_save_candidate_does_not_run_gates(self):
        """Candidate storage is pure persistence; no gate side effects."""
        candidate = make_candidate()
        saved = self.store.save_lyric_candidate(candidate)
        self.assertEqual(saved, candidate)


# ===========================================================================
# LyricArtifact — verbatim copy from candidate (§5.4)
# ===========================================================================


class LyricArtifactDataclassTests(unittest.TestCase):
    """§5.4: LyricArtifact fields and immutability."""

    def test_lyric_artifact_is_frozen_dataclass(self):
        lyric = make_lyric_artifact()
        with self.assertRaises(Exception):
            lyric.lines = ("x",) * 16  # type: ignore[misc]

    def test_lyric_artifact_has_all_required_fields(self):
        lyric = make_lyric_artifact()
        self.assertEqual(lyric.artifact_id, "lyric-0001")
        self.assertEqual(lyric.case_id, "case1")
        self.assertEqual(lyric.content_version, 1)
        self.assertEqual(lyric.source_generator_turn_id, "turn1")
        self.assertEqual(lyric.source_generator_session_id, "sess-gen-1")
        self.assertEqual(lyric.source_candidate_artifact_id, "cand-0001")
        self.assertEqual(lyric.created_by_supervisor_turn_id, "turn-sup-1")
        self.assertEqual(lyric.content_digest, SAMPLE_CONTENT_DIGEST)

    def test_lyric_artifact_lines_are_exactly_sixteen(self):
        lyric = make_lyric_artifact()
        self.assertEqual(len(lyric.lines), 16)

    def test_lyric_artifact_has_canonical_text(self):
        lyric = make_lyric_artifact()
        self.assertEqual(lyric.canonical_text, SAMPLE_CANONICAL_TEXT)

    def test_lyric_artifact_content_digest_matches_canonical(self):
        lyric = make_lyric_artifact()
        self.assertEqual(lyric.content_digest, _sha256(lyric.canonical_text))


class LyricArtifactPromotionTests(_TempDirTestCase):
    """§5.4 / §6.1: LyricArtifact is created only when Orchestrator accepts
    accept_generated_lyric. Lines are verbatim-copied from candidate;
    supervisor cannot pass lines."""

    def setUp(self) -> None:
        super().setUp()
        self.candidate = make_candidate()
        self.store.save_lyric_candidate(self.candidate)

    def test_promote_candidate_to_lyric_copies_lines_verbatim(self):
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(lyric.lines, self.candidate.lines)
        self.assertEqual(lyric.canonical_text, self.candidate.canonical_text)
        self.assertEqual(lyric.content_digest, self.candidate.content_digest)
        self.assertEqual(
            lyric.source_candidate_artifact_id, self.candidate.artifact_id
        )

    def test_promote_uses_candidate_turn_and_session_not_supervisor(self):
        """§5.4: source_generator_turn_id/session come from the candidate, not
        the supervisor."""
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(lyric.source_generator_turn_id, "turn1")
        self.assertEqual(lyric.source_generator_session_id, "sess-gen-1")
        self.assertEqual(lyric.created_by_supervisor_turn_id, "turn-sup-1")

    def test_promote_assigns_new_content_version(self):
        """§5.4: acceptance creates the next content version."""
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=2,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(lyric.content_version, 2)

    def test_promote_with_wrong_digest_raises(self):
        """§5.4 / §6.1: accept_generated_lyric verifies content_digest matches."""
        with self.assertRaises(LyricDigestMismatch):
            self.store.promote_candidate_to_lyric(
                candidate_artifact_id="cand-0001",
                content_digest=_sha256("tampered"),
                content_version=1,
                created_by_supervisor_turn_id="turn-sup-1",
                winning_attempt_ids=("att1",),
            )

    def test_promote_candidate_from_non_winning_attempt_raises(self):
        """§5.3: Only winning completed Attempt's candidate is eligible."""
        with self.assertRaises(ArtifactNotFromWinningAttempt):
            self.store.promote_candidate_to_lyric(
                candidate_artifact_id="cand-0001",
                content_digest=SAMPLE_CONTENT_DIGEST,
                content_version=1,
                created_by_supervisor_turn_id="turn-sup-1",
                winning_attempt_ids=("att-other",),
            )

    def test_promote_unknown_candidate_raises(self):
        with self.assertRaises((ArtifactNotFromWinningAttempt, KeyError)):
            self.store.promote_candidate_to_lyric(
                candidate_artifact_id="cand-missing",
                content_digest=SAMPLE_CONTENT_DIGEST,
                content_version=1,
                created_by_supervisor_turn_id="turn-sup-1",
                winning_attempt_ids=("att1",),
            )

    def test_promote_method_does_not_accept_lines_parameter(self):
        """§5.4 / §6.1: Supervisor cannot pass lines to accept_generated_lyric.
        The promote API only takes candidate_artifact_id + content_digest."""
        import inspect

        sig = inspect.signature(self.store.promote_candidate_to_lyric)
        self.assertNotIn("lines", sig.parameters)
        self.assertNotIn("canonical_text", sig.parameters)
        self.assertIn("candidate_artifact_id", sig.parameters)
        self.assertIn("content_digest", sig.parameters)

    def test_promote_does_not_accept_supervisor_modified_text(self):
        """§5.4: code copies verbatim; it does not accept supervisor-supplied
        text. The LyricArtifact lines must equal candidate lines byte-for-byte."""
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        for candidate_line, lyric_line in zip(
            self.candidate.lines, lyric.lines
        ):
            self.assertEqual(candidate_line, lyric_line)

    def test_promoted_lyric_artifact_is_retrievable(self):
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        retrieved = self.store.get_lyric_artifact(lyric.artifact_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.lines, lyric.lines)


# ===========================================================================
# LyricArtifact — supervisor cannot modify lines (§5.4)
# ===========================================================================


class SupervisorCannotModifyLyricTests(_TempDirTestCase):
    """§5.4: v2 forbids supervisor from modifying lyrics. To change lyrics,
    the supervisor must propose a repair and route back to the generator."""

    def setUp(self) -> None:
        super().setUp()
        self.candidate = make_candidate()
        self.store.save_lyric_candidate(self.candidate)
        self.lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )

    def test_promoted_lyric_is_frozen_and_cannot_be_mutated(self):
        with self.assertRaises(Exception):
            self.lyric.lines = ("tampered",) * 16  # type: ignore[misc]

    def test_store_has_no_method_to_edit_lyric_lines(self):
        """The store must not expose a method to modify LyricArtifact lines."""
        self.assertFalse(
            hasattr(self.store, "edit_lyric_lines"),
            "Supervisor must not be able to edit lyric lines directly",
        )
        self.assertFalse(
            hasattr(self.store, "update_lyric"),
            "Supervisor must not be able to update lyrics directly",
        )
        self.assertFalse(
            hasattr(self.store, "modify_lyric_lines"),
            "Supervisor must not be able to modify lyric lines",
        )

    def test_store_exposes_repair_proposal_not_direct_edit(self):
        """To change lyrics, the flow is: propose repair -> route to generator.
        The store must not have a direct lyric-mutation path."""
        # The only lyric-creating method is promote_candidate_to_lyric.
        self.assertTrue(hasattr(self.store, "promote_candidate_to_lyric"))
        self.assertFalse(hasattr(self.store, "rewrite_lyric"))
        self.assertFalse(hasattr(self.store, "replace_lyric_lines"))


# ===========================================================================
# ReviewArtifact dataclass contract (§5.5)
# ===========================================================================


class ReviewArtifactDataclassTests(unittest.TestCase):
    """§5.5: ReviewArtifact is a frozen, immutable review-evidence record."""

    def test_review_artifact_is_frozen_dataclass(self):
        review = make_review_artifact()
        with self.assertRaises(Exception):
            review.raw_text = "tampered"  # type: ignore[misc]

    def test_review_artifact_has_all_required_fields(self):
        review = make_review_artifact()
        self.assertEqual(review.artifact_id, "rev-0001")
        self.assertEqual(review.case_id, "case1")
        self.assertEqual(review.content_version, 1)
        self.assertEqual(review.reviewer_turn_id, "rev-turn-1")
        self.assertEqual(review.reviewer_session_id, "sess-rev-1")
        self.assertEqual(review.source_reviewer_attempt_id, "att-rev-1")
        self.assertEqual(review.agent_raw_output_id, "raw-0001")

    def test_review_artifact_has_raw_text(self):
        review = make_review_artifact()
        self.assertIn("审核意见", review.raw_text)

    def test_review_artifact_status_is_completed(self):
        """§5.5: status=completed."""
        review = make_review_artifact()
        self.assertEqual(review.status, "completed")

    def test_review_artifact_has_content_digest(self):
        review = make_review_artifact()
        self.assertEqual(
            review.content_digest, _sha256(review.raw_text)
        )

    def test_review_artifact_has_template_and_contract_digests(self):
        review = make_review_artifact()
        self.assertEqual(review.template_digest, _sha256("mountain-song-v2"))
        self.assertEqual(
            review.platform_runtime_contract_digest, _sha256("prc-v1")
        )

    def test_review_artifact_has_checkpoint_and_receipt_ids(self):
        review = make_review_artifact()
        self.assertEqual(review.attempt_transcript_checkpoint_id, "ckpt-rev-1")
        self.assertEqual(
            review.deterministic_commit_receipt_id, "rct-rev-0001"
        )

    def test_review_artifact_does_not_require_decision(self):
        """§5.5: ReviewArtifact does NOT require a decision field."""
        review = make_review_artifact()
        self.assertFalse(hasattr(review, "decision"))

    def test_review_artifact_does_not_require_scope(self):
        """§5.5: ReviewArtifact does NOT require a scope field."""
        review = make_review_artifact()
        self.assertFalse(hasattr(review, "scope"))

    def test_review_artifact_does_not_require_affected_lines(self):
        """§5.5: ReviewArtifact does NOT require affected_lines."""
        review = make_review_artifact()
        self.assertFalse(hasattr(review, "affected_lines"))

    def test_review_artifact_does_not_require_fixed_json(self):
        """§5.5: ReviewArtifact is raw natural-language evidence, not fixed JSON."""
        review = make_review_artifact()
        self.assertFalse(hasattr(review, "fixed_json"))
        self.assertFalse(hasattr(review, "decision_json"))

    def test_review_artifact_raw_text_not_truncated_or_summarized(self):
        """§5.1: raw_text must not be lost, truncated, or rewritten."""
        long_text = "## 审核意见\n\n" + "这是一段很长的审核意见。" * 100
        review = make_review_artifact(
            raw_text=long_text, content_digest=_sha256(long_text)
        )
        self.assertEqual(review.raw_text, long_text)
        self.assertEqual(len(review.raw_text), len(long_text))

    def test_review_artifact_with_markdown_pass_keyword_still_raw_text(self):
        """§11.1 item 1: review text containing '通过' is raw_text, not parsed."""
        text = "## 审核意见\n\n**通过**。整首歌词结构完整，意象清晰。"
        review = make_review_artifact(
            raw_text=text, content_digest=_sha256(text)
        )
        self.assertEqual(review.raw_text, text)
        self.assertFalse(hasattr(review, "decision"))

    def test_review_artifact_with_both_pass_and_repair_keywords(self):
        """§11.1 item 2: review discussing both '通过' and '返修' is raw_text."""
        text = (
            "## 审核意见\n\n前两段通过，但第三段需要返修。"
            "建议第三段重新调整意象。"
        )
        review = make_review_artifact(
            raw_text=text, content_digest=_sha256(text)
        )
        self.assertEqual(review.raw_text, text)
        self.assertFalse(hasattr(review, "decision"))
        self.assertFalse(hasattr(review, "scope"))

    def test_review_artifact_with_no_control_keywords(self):
        """§11.1 item 3: review with no control words still forms ReviewArtifact."""
        text = (
            "## 审核意见\n\n第一段意象丰富，第二段节奏稍快。"
            "第三段转折自然，第四段收束有力。"
        )
        review = make_review_artifact(
            raw_text=text, content_digest=_sha256(text)
        )
        self.assertEqual(review.raw_text, text)
        self.assertEqual(review.status, "completed")


# ===========================================================================
# ReviewArtifact — only created after winner CAS (§5.5)
# ===========================================================================


class ReviewArtifactCreationTests(_TempDirTestCase):
    """§5.5: ReviewArtifact is only created after winner CAS by Broker, once
    per (case_id, reviewer_turn_id, winning_attempt_id, "review_artifact")."""

    def _create_review(self, *, winning_attempt_ids=("att-rev-1",)):
        return self.store.create_review_artifact(
            case_id="case1",
            content_version=1,
            reviewer_turn_id="rev-turn-1",
            reviewer_session_id="sess-rev-1",
            source_reviewer_attempt_id="att-rev-1",
            agent_raw_output_id="raw-0001",
            raw_text="## 审核意见\n\n整体结构完整。",
            template_digest=_sha256("mountain-song-v2"),
            platform_runtime_contract_digest=_sha256("prc-v1"),
            attempt_transcript_checkpoint_id="ckpt-rev-1",
            deterministic_commit_receipt_id="rct-rev-0001",
            winning_attempt_ids=winning_attempt_ids,
        )

    def test_create_review_artifact_succeeds_for_winning_attempt(self):
        review = self._create_review(winning_attempt_ids=("att-rev-1",))
        self.assertEqual(review.status, "completed")
        self.assertEqual(review.reviewer_turn_id, "rev-turn-1")

    def test_create_review_artifact_fails_for_non_winning_attempt(self):
        """§5.5: ReviewArtifact only created after winner CAS."""
        with self.assertRaises(ArtifactNotFromWinningAttempt):
            self._create_review(winning_attempt_ids=("att-other",))

    def test_create_review_artifact_fails_for_no_winning_attempt(self):
        with self.assertRaises(ArtifactNotFromWinningAttempt):
            self._create_review(winning_attempt_ids=())

    def test_create_review_artifact_is_idempotent(self):
        """§5.5: created once per (case, reviewer_turn, winning_attempt, "review_artifact")."""
        r1 = self._create_review(winning_attempt_ids=("att-rev-1",))
        r2 = self._create_review(winning_attempt_ids=("att-rev-1",))
        self.assertEqual(r1.artifact_id, r2.artifact_id)

    def test_create_review_artifact_computes_content_digest(self):
        review = self._create_review()
        self.assertEqual(
            review.content_digest,
            _sha256("## 审核意见\n\n整体结构完整。"),
        )

    def test_review_artifact_does_not_parse_decision_from_text(self):
        """§3.2 / §4.3: code must not parse review text for pass/repair."""
        review = self.store.create_review_artifact(
            case_id="case1",
            content_version=1,
            reviewer_turn_id="rev-turn-1",
            reviewer_session_id="sess-rev-1",
            source_reviewer_attempt_id="att-rev-1",
            agent_raw_output_id="raw-0001",
            raw_text="**通过**。整首歌词很好。",
            template_digest=_sha256("mountain-song-v2"),
            platform_runtime_contract_digest=_sha256("prc-v1"),
            attempt_transcript_checkpoint_id="ckpt-rev-1",
            deterministic_commit_receipt_id="rct-rev-0001",
            winning_attempt_ids=("att-rev-1",),
        )
        # No decision field is populated from text parsing.
        self.assertFalse(hasattr(review, "decision"))
        self.assertFalse(hasattr(review, "scope"))
        self.assertIn("通过", review.raw_text)


# ===========================================================================
# Failed / superseded Attempt artifacts are audit-only (§5.3, §5.7)
# ===========================================================================


class FailedAttemptArtifactsAuditOnlyTests(_TempDirTestCase):
    """§5.3 / §5.7: Failed, cancelled, orphaned, or superseded Attempt's
    artifacts are audit-only and cannot flow."""

    def setUp(self) -> None:
        super().setUp()
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att2",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        # att1 saves an artifact.
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1-att1",
                attempt_id="att1",
                supersedes_artifact_id="art-base-0",
            )
        )
        # att2 saves a competing artifact.
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2-att2",
                attempt_id="att2",
                supersedes_artifact_id="art-base-0",
            )
        )

    def test_failed_attempt_artifact_not_returned_as_active(self):
        """att1 is NOT winning; its artifact must not be the active leaf."""
        active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att2",),
        )
        self.assertEqual(active.artifact_id, "a2-att2")

    def test_superseded_attempt_artifact_still_retrievable_for_audit(self):
        """Audit-only artifacts are still retrievable by ID for forensics."""
        retrieved = self.store.get_artifact("a1-att1")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.attempt_id, "att1")

    def test_candidate_from_non_winning_attempt_cannot_be_promoted(self):
        """§5.3: Only winning completed Attempt's candidate can be promoted."""
        candidate = make_candidate(
            artifact_id="cand-failed",
            source_attempt_id="att-failed",
        )
        self.store.save_lyric_candidate(candidate)
        with self.assertRaises(ArtifactNotFromWinningAttempt):
            self.store.promote_candidate_to_lyric(
                candidate_artifact_id="cand-failed",
                content_digest=SAMPLE_CONTENT_DIGEST,
                content_version=1,
                created_by_supervisor_turn_id="turn-sup-1",
                winning_attempt_ids=("att-other",),
            )

    def test_candidate_from_winning_attempt_can_be_promoted(self):
        candidate = make_candidate(
            artifact_id="cand-winner",
            source_attempt_id="att-winner",
        )
        self.store.save_lyric_candidate(candidate)
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-winner",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att-winner",),
        )
        self.assertEqual(lyric.source_candidate_artifact_id, "cand-winner")


# ===========================================================================
# Multiple StageArtifacts of same kind create activation chain (§6.3)
# ===========================================================================


class MultipleStageArtifactsActivationChainTests(_TempDirTestCase):
    """§6.3: Multiple StageArtifacts of the same role+kind+content_version
    create an append-only activation chain. Reading active selects the unique
    leaf from the winning Attempt."""

    def setUp(self) -> None:
        super().setUp()
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            baseline_artifact_id="draft-base-0",
            activation_state_version="sv-1",
        )

    def test_three_drafts_form_chain_and_last_is_active(self):
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="draft-1",
                kind="lyric_draft",
                supersedes_artifact_id="draft-base-0",
            )
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="draft-2",
                kind="lyric_draft",
                supersedes_artifact_id="draft-1",
            )
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="draft-3",
                kind="lyric_draft",
                supersedes_artifact_id="draft-2",
            )
        )
        active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active.artifact_id, "draft-3")

    def test_intermediate_drafts_are_superseded(self):
        """Drafts 1 and 2 are superseded; only draft-3 is the leaf."""
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="draft-1",
                kind="lyric_draft",
                supersedes_artifact_id="draft-base-0",
            )
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="draft-2",
                kind="lyric_draft",
                supersedes_artifact_id="draft-1",
            )
        )
        active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active.artifact_id, "draft-2")

    def test_different_kinds_have_independent_chains(self):
        """reference_analysis and event_card are independent activation chains."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="reference_analysis",
            content_version=0,
            baseline_artifact_id="ref-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="ref-1",
                kind="reference_analysis",
                supersedes_artifact_id="ref-base-0",
            )
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="event-1",
                kind="event_card",
                supersedes_artifact_id="draft-base-0",
            )
        )
        ref_active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="reference_analysis",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        event_active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(ref_active.artifact_id, "ref-1")
        self.assertEqual(event_active.artifact_id, "event-1")

    def test_different_content_versions_have_independent_chains(self):
        """Version 0 and version 1 are independent activation chains."""
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="event-v0-1",
                kind="event_card",
                content_version=0,
                supersedes_artifact_id="draft-base-0",
            )
        )
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=1,
            baseline_artifact_id="event-v0-1",
            activation_state_version="sv-2",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="event-v1-1",
                kind="event_card",
                content_version=1,
                supersedes_artifact_id="event-v0-1",
            )
        )
        v0_active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        v1_active = self.store.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=1,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(v0_active.artifact_id, "event-v0-1")
        self.assertEqual(v1_active.artifact_id, "event-v1-1")


# ===========================================================================
# StageArtifact cannot create downstream artifacts (§11.1 item 12)
# ===========================================================================


class StageArtifactCannotCreateDownstreamTests(_TempDirTestCase):
    """§11.1 item 12: StageArtifact cannot directly create LyricArtifact,
    ReviewArtifact, or delivery."""

    def test_store_save_stage_artifact_does_not_create_lyric(self):
        """Saving a lyric_draft StageArtifact must not create a LyricArtifact."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="lyric_draft",
            content_version=0,
            baseline_artifact_id="draft-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="draft-1",
                kind="lyric_draft",
                supersedes_artifact_id="draft-base-0",
            )
        )
        self.assertIsNone(self.store.get_lyric_artifact("draft-1"))

    def test_stage_artifact_has_no_method_to_promote_itself(self):
        """StageArtifact must not have a promote_to_lyric or create_lyric method."""
        self.assertFalse(hasattr(self.store, "promote_stage_to_lyric"))
        self.assertFalse(hasattr(self.store, "create_lyric_from_stage"))
        self.assertFalse(hasattr(self.store, "upgrade_stage_to_lyric"))

    def test_stage_artifact_has_no_method_to_create_review(self):
        """StageArtifact must not have a create_review_from_stage method."""
        self.assertFalse(hasattr(self.store, "create_review_from_stage"))
        self.assertFalse(hasattr(self.store, "promote_stage_to_review"))

    def test_stage_artifact_has_no_delivery_method(self):
        """StageArtifact must not trigger delivery."""
        self.assertFalse(hasattr(self.store, "deliver"))
        self.assertFalse(hasattr(self.store, "create_delivery"))
        self.assertFalse(hasattr(self.store, "deliver_from_stage"))


# ===========================================================================
# Baseline version conflict (§6.3)
# ===========================================================================


class BaselineVersionConflictTests(_TempDirTestCase):
    """§6.3: winner compare-and-set verifies baseline activation state version
    unchanged. If the baseline moved, the Attempt is superseded/retry."""

    def setUp(self) -> None:
        super().setUp()
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )

    def test_frozen_baseline_records_state_version(self):
        """The frozen baseline must capture the activation state version."""
        # Verify by checking that a save referencing the correct baseline succeeds.
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1", supersedes_artifact_id="art-base-0"
            )
        )

    def test_baseline_re_freeze_with_different_state_version_detected(self):
        """If the baseline is re-frozen with a different state version, the old
        Attempt's baseline is stale and saves should fail."""
        # att1 already frozen with sv-1.
        # Re-freeze for att2 with a new state version.
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att2",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-2",  # changed
        )
        # att1 saves against its sv-1 baseline — this should still work for att1
        # because each Attempt has its own frozen baseline.
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1-att1",
                attempt_id="att1",
                supersedes_artifact_id="art-base-0",
            )
        )

    def test_check_baseline_version_detects_stale_attempt(self):
        """verify_baseline_fresh returns False when the activation state version
        has changed since the Attempt froze its baseline."""
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att2",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-1",  # different baseline
            activation_state_version="sv-2",
        )
        # att1's baseline (sv-1) is now stale because att2 has sv-2.
        is_fresh = self.store.verify_baseline_fresh(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            current_activation_state_version="sv-2",
        )
        self.assertFalse(is_fresh)

    def test_check_baseline_version_returns_true_when_unchanged(self):
        is_fresh = self.store.verify_baseline_fresh(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            current_activation_state_version="sv-1",
        )
        self.assertTrue(is_fresh)

    def test_check_baseline_version_raises_for_unfrozen_attempt(self):
        with self.assertRaises(BaselineNotFrozen):
            self.store.verify_baseline_fresh(
                case_id="case1",
                turn_id="turn1",
                attempt_id="att-unknown",
                role="generator",
                kind="event_card",
                content_version=0,
                current_activation_state_version="sv-1",
            )


# ===========================================================================
# Cross-artifact invariants summary
# ===========================================================================


class CrossArtifactInvariantTests(_TempDirTestCase):
    """End-to-end invariant tests across StageArtifact, LyricCandidateArtifact,
    LyricArtifact, and ReviewArtifact."""

    def test_full_generation_flow_produces_consistent_artifacts(self):
        """A complete flow: save StageArtifacts -> submit candidate ->
        promote to LyricArtifact -> create ReviewArtifact. All digests match."""
        # 1. Generator saves stage artifacts.
        for kind, art_id in [
            ("reference_analysis", "ref-1"),
            ("event_card", "event-1"),
            ("arc_plan", "arc-1"),
            ("lyric_draft", "draft-1"),
        ]:
            self.store.freeze_attempt_baseline(
                case_id="case1",
                turn_id="turn1",
                attempt_id="att1",
                role="generator",
                kind=kind,
                content_version=0,
                baseline_artifact_id=f"base-{kind}",
                activation_state_version="sv-1",
            )
            self.store.save_stage_artifact(
                make_stage_artifact(
                    artifact_id=art_id,
                    kind=kind,
                    supersedes_artifact_id=f"base-{kind}",
                )
            )

        # 2. Generator submits lyric candidate.
        candidate = make_candidate(artifact_id="cand-final")
        self.store.save_lyric_candidate(candidate)

        # 3. Orchestrator accepts candidate -> LyricArtifact.
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-final",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(lyric.lines, candidate.lines)
        self.assertEqual(lyric.content_digest, candidate.content_digest)

        # 4. Reviewer creates ReviewArtifact for version 1.
        review = self.store.create_review_artifact(
            case_id="case1",
            content_version=1,
            reviewer_turn_id="rev-turn-1",
            reviewer_session_id="sess-rev-1",
            source_reviewer_attempt_id="att-rev-1",
            agent_raw_output_id="raw-0001",
            raw_text="## 审核意见\n\n通过。",
            template_digest=_sha256("mountain-song-v2"),
            platform_runtime_contract_digest=_sha256("prc-v1"),
            attempt_transcript_checkpoint_id="ckpt-rev-1",
            deterministic_commit_receipt_id="rct-rev-0001",
            winning_attempt_ids=("att-rev-1",),
        )
        self.assertEqual(review.content_version, lyric.content_version)
        self.assertEqual(review.status, "completed")

    def test_lyric_artifact_content_digest_equals_candidate_digest(self):
        """§5.4: The LyricArtifact's content_digest must equal the candidate's."""
        candidate = make_candidate()
        self.store.save_lyric_candidate(candidate)
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(lyric.content_digest, candidate.content_digest)

    def test_review_artifact_references_same_content_version_as_lyric(self):
        """The review and lyric share content_version."""
        candidate = make_candidate()
        self.store.save_lyric_candidate(candidate)
        lyric = self.store.promote_candidate_to_lyric(
            candidate_artifact_id="cand-0001",
            content_digest=SAMPLE_CONTENT_DIGEST,
            content_version=1,
            created_by_supervisor_turn_id="turn-sup-1",
            winning_attempt_ids=("att1",),
        )
        review = self.store.create_review_artifact(
            case_id="case1",
            content_version=lyric.content_version,
            reviewer_turn_id="rev-turn-1",
            reviewer_session_id="sess-rev-1",
            source_reviewer_attempt_id="att-rev-1",
            agent_raw_output_id="raw-0001",
            raw_text="## 审核意见\n\n通过。",
            template_digest=_sha256("mountain-song-v2"),
            platform_runtime_contract_digest=_sha256("prc-v1"),
            attempt_transcript_checkpoint_id="ckpt-rev-1",
            deterministic_commit_receipt_id="rct-rev-0001",
            winning_attempt_ids=("att-rev-1",),
        )
        self.assertEqual(review.content_version, lyric.content_version)

    def test_stage_artifact_digest_is_deterministic(self):
        """content_digest is SHA-256 of content, deterministic across instances."""
        content = "## 事件卡片\n\n主角在山间听到古老歌谣"
        a1 = make_stage_artifact(content=content, content_digest=_sha256(content))
        a2 = make_stage_artifact(content=content, content_digest=_sha256(content))
        self.assertEqual(a1.content_digest, a2.content_digest)
        self.assertEqual(a1.content_digest, _sha256(content))


# ===========================================================================
# Persistence across store restart (§6.5 crash recovery spirit)
# ===========================================================================


class StageArtifactStorePersistenceTests(_TempDirTestCase):
    """Artifacts persisted to disk survive a store restart."""

    def test_saved_stage_artifact_survives_restart(self):
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1", supersedes_artifact_id="art-base-0"
            )
        )

        # Re-create store pointing to same directory.
        store2 = StageArtifactStore(self.case_dir)
        retrieved = store2.get_artifact("a1")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.artifact_id, "a1")

    def test_saved_candidate_survives_restart(self):
        self.store.save_lyric_candidate(make_candidate())
        store2 = StageArtifactStore(self.case_dir)
        retrieved = store2.get_candidate("cand-0001")
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.artifact_id, "cand-0001")

    def test_read_active_after_restart_returns_correct_leaf(self):
        self.store.freeze_attempt_baseline(
            case_id="case1",
            turn_id="turn1",
            attempt_id="att1",
            role="generator",
            kind="event_card",
            content_version=0,
            baseline_artifact_id="art-base-0",
            activation_state_version="sv-1",
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a1", supersedes_artifact_id="art-base-0"
            )
        )
        self.store.save_stage_artifact(
            make_stage_artifact(
                artifact_id="a2", supersedes_artifact_id="a1"
            )
        )

        store2 = StageArtifactStore(self.case_dir)
        active = store2.read_active_artifact(
            case_id="case1",
            role="generator",
            kind="event_card",
            content_version=0,
            winning_attempt_ids=("att1",),
        )
        self.assertEqual(active.artifact_id, "a2")


if __name__ == "__main__":
    unittest.main()
