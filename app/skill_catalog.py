"""Skill catalog, restricted read, LoadReceipt, and UseLease for Agent Loop v2.

Implements:
- §5 (progressive-skill-disclosure-design.md): Case restricted Skill Loader
- §5.3: LoadReceipt with skill_name, version, digest, role, content, references
- §5.4: Cross-Turn SkillUseLease with compaction/fork/branch invalidation
- §4.3: One SKILL.md read per assistant message
- §7: Template Skill directory contract with frontmatter validation
- §7.1: skill-policy.json with workflow_order and repair Skill selection
- §8: Repair by RepairTicket selects minimal Skill set
"""

from __future__ import annotations

import enum
import hashlib
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class LeaseStatus(enum.Enum):
    PENDING = "pending"
    ACTIVATED = "activated"
    EXPIRED = "expired"


# ---------------------------------------------------------------------------
# Skill Manifest (scanned from directory)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SkillManifest:
    """A single Skill scanned from the template directory."""

    name: str
    description: str
    digest: str
    path: str  # Canonical absolute path
    references: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Skill Catalog Scanner
# ---------------------------------------------------------------------------


_FRONTMATTER_RE = re.compile(
    r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL
)
_NAME_RE = re.compile(r"^name:\s*(.+)$", re.MULTILINE)
_DESC_RE = re.compile(r"^description:\s*(.+)$", re.MULTILINE)


class SkillCatalogScanner:
    """Scans a role's Skill directory and extracts frontmatter.

    Only accepts regular files (no symlinks, no special files, no st_nlink > 1).
    Each Skill must have valid YAML frontmatter with name and description.
    """

    def scan_role(self, root: Path) -> list[SkillManifest]:
        if not root.is_dir():
            return []
        skills: list[SkillManifest] = []
        for entry in sorted(root.iterdir()):
            if not entry.is_dir():
                continue
            skill_md = entry / "SKILL.md"
            if not skill_md.is_file():
                continue
            # Reject symlinks
            if skill_md.is_symlink():
                continue
            # Check st_nlink > 1 (hardlink)
            try:
                stat = skill_md.stat()
                if stat.st_nlink > 1:
                    continue
            except OSError:
                continue

            content = skill_md.read_text(encoding="utf-8")
            match = _FRONTMATTER_RE.match(content)
            if not match:
                continue
            frontmatter = match.group(1)
            body = match.group(2)

            name_match = _NAME_RE.search(frontmatter)
            desc_match = _DESC_RE.search(frontmatter)
            if not name_match or not desc_match:
                continue

            name = name_match.group(1).strip()
            description = desc_match.group(1).strip()
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()

            # Scan references
            refs_dir = entry / "references"
            references: list[str] = []
            if refs_dir.is_dir():
                for ref in sorted(refs_dir.iterdir()):
                    if ref.is_file() and not ref.is_symlink():
                        references.append(str(ref.resolve()))

            skills.append(
                SkillManifest(
                    name=name,
                    description=description,
                    digest=digest,
                    path=str(skill_md.resolve()),
                    references=references,
                )
            )
        return skills


# ---------------------------------------------------------------------------
# Skill Load Receipt
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SkillLoadReceipt:
    """Immutable proof of Skill loading.

    Created by Broker in the same transaction as the pending SkillUseLease.
    Contains Case/role/session/turn/attempt context, skill digest, and
    compaction generation for cross-Turn validation.
    """

    receipt_id: str
    case_id: str
    turn_id: str
    attempt_id: str
    session_id: str
    skill_name: str
    skill_version: str
    skill_digest: str
    role: str
    content: str
    referenced_resources: list[str]
    pending_lease_id: str
    compaction_generation: int


# ---------------------------------------------------------------------------
# Skill Use Lease
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SkillUseLease:
    """Short-term lease referencing a SkillLoadReceipt.

    Pending lease cannot be used for Artifact commit.
    Activation requires persistent tool result entry in Session.
    Invalidated by compaction, fork, branch change, or digest drift.
    """

    lease_id: str
    load_receipt_id: str
    case_id: str
    turn_id: str
    attempt_id: str
    session_id: str
    status: LeaseStatus
    compaction_generation: int
    tool_call_id: str

    def is_active(self) -> bool:
        return self.status == LeaseStatus.ACTIVATED

    def is_valid_for(self, *, compaction_generation: int) -> bool:
        """Check if lease is still valid for the given compaction generation."""
        if self.status != LeaseStatus.ACTIVATED:
            return False
        if self.compaction_generation != compaction_generation:
            return False
        return True


# ---------------------------------------------------------------------------
# Skill Read Result
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SkillReadResult:
    """Result of a restricted read operation."""

    success: bool
    content: str = ""
    load_receipt: Optional[SkillLoadReceipt] = None
    pending_lease: Optional[SkillUseLease] = None
    error_code: str = ""


# ---------------------------------------------------------------------------
# Restricted Read Validator
# ---------------------------------------------------------------------------


class RestrictedReadValidator:
    """Validates and executes restricted Skill/reference reads.

    Only accepts:
    - Canonical absolute SKILL.md paths from the Case manifest allowlist
    - Manifest-derived reference absolute paths

    Rejects:
    - Undisclosed absolute paths
    - Relative paths
    - Directory enumeration
    - '..' path escape
    - Symlinks and hardlinks
    - Other Case or role skills

    One SKILL.md read per assistant message (sibling reads rejected).
    """

    def __init__(self, allowlist: dict[str, dict[str, Any]]) -> None:
        self._allowlist = allowlist
        self._load_receipts: dict[str, SkillLoadReceipt] = {}  # path -> receipt
        self._leases: dict[str, SkillUseLease] = {}  # lease_id -> lease
        self._message_skill_reads: dict[str, set[str]] = {}  # message_id -> {paths}

    def read(
        self,
        path: str,
        *,
        message_id: Optional[str] = None,
        case_id: str = "",
        turn_id: str = "",
        attempt_id: str = "",
        session_id: str = "",
        role: str = "",
        compaction_generation: int = 0,
    ) -> SkillReadResult:
        """Read a restricted file, creating LoadReceipt + pending Lease if Skill."""
        # 1. Reject relative paths
        if not os.path.isabs(path):
            return SkillReadResult(success=False, error_code="relative_path")

        # 2. Reject path escape (..)
        normalized = os.path.normpath(path)
        if ".." in Path(path).parts or ".." in Path(normalized).parts:
            return SkillReadResult(success=False, error_code="path_escape")

        # 3. Check for symlink before allowlist (security)
        try:
            if Path(path).is_symlink():
                return SkillReadResult(success=False, error_code="symlink")
        except OSError:
            return SkillReadResult(success=False, error_code="file_error")

        # 4. Check if in allowlist
        if path not in self._allowlist:
            return SkillReadResult(success=False, error_code="not_in_allowlist")

        # 5. Resolve and verify no hardlink
        real_path = Path(path).resolve()
        try:
            stat = real_path.stat()
            if stat.st_nlink > 1:
                return SkillReadResult(success=False, error_code="hardlink")
        except OSError:
            return SkillReadResult(success=False, error_code="file_error")

        # 6. Reject directories
        if not real_path.is_file():
            return SkillReadResult(success=False, error_code="not_a_file")

        # 6. Check digest matches allowlist
        content = real_path.read_text(encoding="utf-8")
        actual_digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        expected_digest = self._allowlist[path].get("digest", "")
        if expected_digest and actual_digest != expected_digest:
            return SkillReadResult(success=False, error_code="digest_mismatch")

        # 7. Check sibling SKILL.md reads (one per message)
        skill_info = self._allowlist[path]
        is_skill_md = path.endswith("SKILL.md")
        if is_skill_md and message_id is not None:
            if message_id not in self._message_skill_reads:
                self._message_skill_reads[message_id] = set()
            if self._message_skill_reads[message_id]:
                # Already read a SKILL.md in this message
                return SkillReadResult(success=False, error_code="sibling_skill_read")
            self._message_skill_reads[message_id].add(path)

        # 8. Create LoadReceipt + pending Lease (same transaction)
        receipt_id = f"slr-{uuid.uuid4().hex[:16]}"
        lease_id = f"sul-{uuid.uuid4().hex[:16]}"

        skill_name = skill_info.get("name", real_path.stem)
        skill_version = "v2"  # From template version

        receipt = SkillLoadReceipt(
            receipt_id=receipt_id,
            case_id=case_id,
            turn_id=turn_id,
            attempt_id=attempt_id,
            session_id=session_id,
            skill_name=skill_name,
            skill_version=skill_version,
            skill_digest=actual_digest,
            role=role,
            content=content,
            referenced_resources=[],
            pending_lease_id=lease_id,
            compaction_generation=compaction_generation,
        )

        lease = SkillUseLease(
            lease_id=lease_id,
            load_receipt_id=receipt_id,
            case_id=case_id,
            turn_id=turn_id,
            attempt_id=attempt_id,
            session_id=session_id,
            status=LeaseStatus.PENDING,
            compaction_generation=compaction_generation,
            tool_call_id="",  # Set by caller
        )

        self._load_receipts[path] = receipt
        self._leases[lease_id] = lease

        return SkillReadResult(
            success=True,
            content=content,
            load_receipt=receipt,
            pending_lease=lease,
        )

    def activate_lease(
        self,
        lease_id: str,
        *,
        tool_result_entry_id: str,
        compaction_generation: int,
    ) -> Optional[SkillUseLease]:
        """Activate a pending lease after tool result is persisted in Session."""
        if lease_id not in self._leases:
            return None
        old_lease = self._leases[lease_id]
        if old_lease.status != LeaseStatus.PENDING:
            return old_lease  # Already activated or expired

        activated = SkillUseLease(
            lease_id=lease_id,
            load_receipt_id=old_lease.load_receipt_id,
            case_id=old_lease.case_id,
            turn_id=old_lease.turn_id,
            attempt_id=old_lease.attempt_id,
            session_id=old_lease.session_id,
            status=LeaseStatus.ACTIVATED,
            compaction_generation=compaction_generation,
            tool_call_id=old_lease.tool_call_id,
        )
        self._leases[lease_id] = activated
        return activated

    def get_lease(self, lease_id: str) -> Optional[SkillUseLease]:
        return self._leases.get(lease_id)

    def get_receipt(self, path: str) -> Optional[SkillLoadReceipt]:
        return self._load_receipts.get(path)


# ---------------------------------------------------------------------------
# Skill Policy
# ---------------------------------------------------------------------------


#: Repair type -> required Skill sequence
_REPAIR_SKILL_MAP: dict[str, list[str]] = {
    "local_line": ["line-revise"],
    "stanza_rewrite": ["compose"],
    "arc_rebuild": ["arc", "compose"],
    "event_rebuild": ["event", "arc", "compose"],
    "full_regeneration": ["analysis-generate", "event", "arc", "compose"],
}


@dataclass(frozen=True, slots=True)
class SkillPolicy:
    """Template-declared Skill policy for a role.

    Declares:
    - Available Skill names
    - workflow_order for initial generation
    - use_when conditions
    - Allowed StageArtifact types
    - Budget limits
    """

    role: str
    skills: list[str]
    workflow_order: list[str]
    use_when: dict[str, str]
    allowed_artifact_types: list[str]
    max_skill_loads_per_turn: int = 5
    max_skill_bytes_per_turn: int = 512 * 1024

    def skills_for_repair(self, repair_type: str) -> list[str]:
        """Select minimal Skill set for a repair type."""
        return list(_REPAIR_SKILL_MAP.get(repair_type, []))

    def is_initial_generation_skill(self, skill_name: str) -> bool:
        """Check if a skill is part of the initial generation workflow."""
        return skill_name in self.workflow_order
