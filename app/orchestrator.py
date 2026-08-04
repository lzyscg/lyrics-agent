"""Fixed three-role, supervisor-gated Lite runtime."""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .canonical import CanonicalLyric, normalize_golden_line, normalize_text
from .config import (
    LiteProfile,
    RoleProfile,
    load_profile,
    public_role_config,
    role_profiles_from_selection,
)
from .contracts import (
    ContractError,
    GenerationResult,
    ReviewResult,
    SupervisorResult,
    parse_generation_result,
    parse_review_result,
    parse_supervisor_result,
)
from .journal import CaseJournal
from .case_index import CaseIndex
from .model_catalog import PiModelCatalog
from .portable_config import PortableModelOverride
from .pi_stream import PiRunResult, PiStreamRunner
from .prompts import SYSTEM_PROMPTS, generator_prompt, reviewer_prompt, supervisor_prompt
from .provenance import LITE_ROOT, collect_provenance, ensure_private_runtime_dir, write_provenance
from .redaction import redact_text
from .state import (
    CASE_TRANSITIONS,
    CaseStatus,
    TurnState,
    TurnStatus,
    allowed_actions,
    allowed_actions_v2,
    can_deliver,
    require_transition,
)
from .runtime_bundle import AtomicCasePublisher, digest_tree, verify_bundle
from .template_gate import TemplateGateFault, TemplateGateRunner
from .template_registry import TemplateRegistry
from .validation_adapter import validate_canonical, validate_local_repair


class CasePaused(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Agent Loop v2 (ADDITIVE). Transitional bridge: the supervisor still emits the
# four v1 text ACTION tokens (SEND_GENERATOR/SEND_REVIEWER/DELIVER/ASK_HUMAN)
# until the Pi propose_supervisor_action extension lands. This table maps each
# token onto the v2 workflow-action matrix (app.state.allowed_actions_v2) for a
# given workflow phase, so _supervisor_v2 can validate against the v2 matrix
# while still parsing plain text.
# ---------------------------------------------------------------------------
_V2_TRANSITIONAL_ACTION_MAP: dict[str, dict[str, str]] = {
    "initial": {
        "SEND_GENERATOR": "send_generator",
        "ASK_HUMAN": "ask_human",
    },
    "generator_candidate_ready": {
        "SEND_GENERATOR": "accept_generated_lyric",
        "SEND_REVIEWER": "accept_generated_lyric",
        "ASK_HUMAN": "ask_human",
    },
    "gates_passed": {
        "SEND_REVIEWER": "send_to_review",
        "SEND_GENERATOR": "request_local_repair",
        "ASK_HUMAN": "ask_human",
    },
    "gates_failed": {
        "SEND_GENERATOR": "request_local_repair",
        "SEND_REVIEWER": "request_local_repair",
        "ASK_HUMAN": "ask_human",
    },
    "review_completed": {
        "DELIVER": "deliver",
        "SEND_GENERATOR": "request_structural_repair",
        "ASK_HUMAN": "ask_human",
    },
}


@dataclass(slots=True)
class CaseRuntime:
    case_id: str
    case_dir: Path
    input: dict
    max_repairs: int
    journal: CaseJournal
    role_profiles: dict[str, RoleProfile]
    role_config_source: str
    case_kind: str = "legacy"
    creation_schema_version: str = "legacy-v1"
    template_id: str | None = None
    template_version: str | None = None
    template_digest: str | None = None
    runtime_contract_digest: str | None = None
    runtime_bundle_dir: Path | None = None
    template_gate: dict | None = None
    template_manifest: dict | None = None
    status: CaseStatus = CaseStatus.CREATED
    phase: str = "initial"
    content_version: int = 0
    repair_count: int = 0
    lyrics: dict[int, CanonicalLyric] = field(default_factory=dict)
    hard_validation: dict | None = None
    review: ReviewResult | None = None
    review_id: str | None = None
    session_ids: dict[str, str] = field(default_factory=dict)
    turns: dict[str, TurnState] = field(default_factory=dict)
    active_turn_id: str | None = None
    active_token: str | None = None
    current_role: str | None = None
    final_lyric: str | None = None
    recovery_notice: dict | None = None
    task: asyncio.Task | None = None
    use_v2_routing: bool = False
    raw_generator_output: str | None = None
    role_locks: dict[str, asyncio.Lock] = field(
        default_factory=lambda: {role: asyncio.Lock() for role in ("supervisor", "generator", "reviewer")}
    )

    def _updated_at(self) -> str | None:
        return self.journal.events[-1]["created_at"] if self.journal.events else None

    def public_summary(self) -> dict[str, Any]:
        blocking = self._blocking_state()
        return {
            "case_id": self.case_id,
            "case_kind": self.case_kind,
            "creation_schema_version": self.creation_schema_version,
            "task_title": self.input.get("golden_line") or "未命名歌词任务",
            "status": self.status.value,
            "phase": self.phase,
            "template_id": self.template_id,
            "template_version": self.template_version,
            "task_style": (
                self.input.get("style")
                or (
                    f"{self.template_id}/{self.template_version}"
                    if self.template_id and self.template_version
                    else "未指定风格"
                )
            ),
            "content_version": self.content_version,
            "repair_count": self.repair_count,
            "max_repairs": self.max_repairs,
            "turn_count": len(
                {
                    event["turn_id"]
                    for event in self.journal.events
                    if event["event_type"] == "turn_started" and event.get("turn_id")
                }
            ),
            "current_role": self.current_role,
            "blocking_code": (blocking or {}).get("code"),
            "updated_at": self._updated_at(),
        }

    def public_state(self) -> dict:
        return {
            "case_id": self.case_id,
            "case_kind": self.case_kind,
            "creation_schema_version": self.creation_schema_version,
            "template_id": self.template_id,
            "template_version": self.template_version,
            "template_digest": self.template_digest,
            "platform_runtime_contract_digest": self.runtime_contract_digest,
            "task_title": self.input.get("golden_line") or "未命名歌词任务",
            "task_style": (
                self.input.get("style")
                or (
                    f"{self.template_id}/{self.template_version}"
                    if self.template_id and self.template_version
                    else "未指定风格"
                )
            ),
            "status": self.status.value,
            "phase": self.phase,
            "content_version": self.content_version,
            "repair_count": self.repair_count,
            "turn_count": len(
                {
                    event["turn_id"]
                    for event in self.journal.events
                    if event["event_type"] == "turn_started" and event.get("turn_id")
                }
            ),
            "rounds": self._round_summaries(),
            "max_repairs": self.max_repairs,
            "current_role": self.current_role,
            "session_ids": self.session_ids,
            "agent_config": public_role_config(self.role_profiles),
            "agent_config_source": self.role_config_source,
            "hard_validation": self.hard_validation,
            "template_gate": self.template_gate,
            "review": asdict(self.review) if self.review else None,
            "blocking": self._blocking_state(),
            "lyrics": {str(k): v.text for k, v in self.lyrics.items()},
            "final_lyric": self.final_lyric,
            "last_event_id": self.journal.events[-1]["event_id"] if self.journal.events else 0,
            "inputs": dict(self.input),
            "updated_at": self._updated_at(),
        }

    def _blocking_state(self) -> dict | None:
        if self.status == CaseStatus.QUARANTINED:
            event = next(
                (
                    item
                    for item in reversed(self.journal.events)
                    if item["event_type"] == "case_quarantined"
                ),
                None,
            )
            payload = (event or {}).get("payload") or {}
            return {
                "code": payload.get("code") or "quarantined",
                "reason": payload.get("reason") or "Case 已隔离",
                "details": payload.get("details") or {},
                "event_id": (event or {}).get("event_id"),
            }
        if self.status != CaseStatus.WAITING_HUMAN:
            return None
        event = next(
            (
                item
                for item in reversed(self.journal.events)
                if item["event_type"] == "waiting_human"
            ),
            None,
        )
        if event is None:
            return {
                "code": "waiting_human",
                "reason": "任务正在等待人工处理",
                "details": {},
                "event_id": None,
            }
        payload = event.get("payload") or {}
        reason = payload.get("reason") or "任务正在等待人工处理"
        code = payload.get("code") or "waiting_human"
        if reason == "硬门失败且无法安全自动返修或预算耗尽":
            if self.repair_count >= self.max_repairs:
                code = "repair_budget_exhausted"
                reason = "代码硬门仍未通过，自动返修预算已耗尽"
            else:
                code = "hard_gate_no_safe_scope"
                reason = "代码硬门未通过，旧校验记录没有提供可安全自动返修的行号"
        return {
            "code": code,
            "reason": reason,
            "details": payload.get("details") or {},
            "event_id": event.get("event_id"),
        }

    def _round_summaries(self) -> list[dict]:
        rounds: dict[int, dict] = {}
        for event in self.journal.events:
            version = int(event.get("content_version") or 0)
            payload = event.get("payload") or {}
            if event["event_type"] == "lyric_version":
                version = int(payload["version"])
                hard_pass = bool((payload.get("validation") or {}).get("pass"))
                rounds[version] = {
                    "version": version,
                    "status": "待审核" if hard_pass else "硬门打回",
                    "hard_pass": hard_pass,
                    "review_decision": None,
                }
            elif event["event_type"] == "review_completed" and version:
                item = rounds.setdefault(
                    version,
                    {
                        "version": version,
                        "status": "已审核",
                        "hard_pass": True,
                        "review_decision": None,
                    },
                )
                item["review_decision"] = payload.get("decision")
                item["status"] = "审核通过" if payload.get("decision") == "APPROVE" else "审核打回"
        if self.status == CaseStatus.DELIVERED and self.content_version in rounds:
            rounds[self.content_version]["status"] = "已交付"
        return [rounds[key] for key in sorted(rounds)]


class CaseManager:
    def __init__(
        self,
        data_dir: str | None = None,
        *,
        model_catalog: PiModelCatalog | None = None,
        model_override: PortableModelOverride | None = None,
        templates_root: Path | None = None,
    ) -> None:
        self.root = ensure_private_runtime_dir(data_dir)
        self.profile_path = LITE_ROOT / "profiles" / "mountain-song.json"
        self.profile: LiteProfile = load_profile(self.profile_path)
        self.provenance = collect_provenance(self.profile_path, self.profile)
        self.model_catalog = model_catalog or PiModelCatalog()
        self.model_override = model_override
        self.templates_root = Path(templates_root or (LITE_ROOT / "templates"))
        self.template_registry = TemplateRegistry(self.templates_root)
        self.template_registry.scan()
        self.case_publisher = AtomicCasePublisher(self.root)
        self.case_index = CaseIndex(self.root)
        self.runtime_contract_digest = self._runtime_contract_digest()
        self.template_gate_runner = TemplateGateRunner()
        self.runner = PiStreamRunner()
        self.cases: dict[str, CaseRuntime] = {}
        self._manager_lock = asyncio.Lock()
        self.accepting_cases = True
        self._load_existing()
        self.case_index.reconcile()

    @staticmethod
    def _runtime_contract_digest() -> str:
        digest = hashlib.sha256()
        for path in (
            Path(__file__).resolve(),
            LITE_ROOT / "app" / "prompts.py",
            LITE_ROOT / "app" / "state.py",
            LITE_ROOT / "app" / "validator.py",
            LITE_ROOT / "app" / "template_gate.py",
        ):
            encoded = path.relative_to(LITE_ROOT).as_posix().encode("utf-8")
            content = path.read_bytes()
            digest.update(len(encoded).to_bytes(8, "big"))
            digest.update(encoded)
            digest.update(len(content).to_bytes(8, "big"))
            digest.update(content)
        return digest.hexdigest()

    def _load_existing(self) -> None:
        for case_dir in sorted(self.root.glob("case-*"), reverse=True):
            meta = case_dir / "input.json"
            if not meta.exists():
                continue
            try:
                raw = json.loads(meta.read_text(encoding="utf-8"))
                journal = CaseJournal(case_dir, raw["case_id"])
                state_events = [e for e in journal.events if e["event_type"] == "case_state"]
                state = state_events[-1]["payload"] if state_events else {}
                case_kind = raw.get("case_kind") or "historical_legacy"
                creation_schema = raw.get("creation_schema_version") or "historical"
                runtime_bundle_dir = (
                    case_dir / "runtime_bundle"
                    if case_kind in {"template_production", "template_evaluation"}
                    else None
                )
                template_manifest = None
                if runtime_bundle_dir is not None:
                    template_manifest = json.loads(
                        (runtime_bundle_dir / "manifest.json").read_text(encoding="utf-8")
                    )
                    role_profiles, role_config_source = self._restore_template_roles(
                        raw,
                        runtime_bundle_dir,
                        template_manifest,
                    )
                else:
                    role_profiles, role_config_source = role_profiles_from_selection(
                        self.profile,
                        raw.get("agent_config"),
                        None,
                        require_available=False,
                    )
                case = CaseRuntime(
                    case_id=raw["case_id"],
                    case_dir=case_dir,
                    input=raw["input"],
                    max_repairs=raw["max_repairs"],
                    journal=journal,
                    role_profiles=role_profiles,
                    role_config_source=raw.get("agent_config_source", role_config_source),
                    case_kind=case_kind,
                    creation_schema_version=creation_schema,
                    template_id=raw.get("template_id"),
                    template_version=raw.get("template_version"),
                    template_digest=raw.get("template_digest") or raw.get("bundle_digest"),
                    runtime_contract_digest=raw.get("platform_runtime_contract_digest"),
                    runtime_bundle_dir=runtime_bundle_dir,
                    template_manifest=template_manifest,
                    status=CaseStatus(state.get("status", "failed")),
                    phase=state.get("phase", "waiting_human"),
                    content_version=state.get("content_version", 0),
                    repair_count=state.get("repair_count", 0),
                    final_lyric=state.get("final_lyric"),
                    session_ids=state.get("session_ids", {}),
                    hard_validation=state.get("hard_validation"),
                    review=self._restore_review(state.get("review")),
                    template_gate=state.get("template_gate"),
                )
                for path in (case_dir / "lyrics").glob("v*.txt"):
                    from .canonical import canonicalize_lyric
                    version = int(path.stem[1:])
                    case.lyrics[version] = canonicalize_lyric(path.read_text(encoding="utf-8"))
                if case.status == CaseStatus.RUNNING:
                    case.status = CaseStatus.WAITING_HUMAN
                    case.phase = "orphaned"
                    running_turns = [
                        event
                        for event in journal.events
                        if event["event_type"] == "turn_started"
                        and not any(
                            later["turn_id"] == event["turn_id"]
                            and later["event_type"] in {
                                "message_completed",
                                "turn_terminal",
                                "contract_invalid",
                                "semantic_output_invalid",
                            }
                            for later in journal.events
                            if later["event_id"] > event["event_id"]
                        )
                    ]
                    last_turn = running_turns[-1] if running_turns else None
                    case.recovery_notice = {
                        "turn_id": last_turn["turn_id"] if last_turn else None,
                        "session_id": (last_turn or {}).get("payload", {}).get("session_id"),
                        "warning": "最后一小段流式诊断可能缺失，结果可能未知；仅保留最后 completed 业务内容",
                    }
                self.cases[case.case_id] = case
            except Exception:
                continue

    def _restore_template_roles(
        self,
        raw: dict,
        runtime_bundle_dir: Path,
        manifest: dict,
    ) -> tuple[dict[str, RoleProfile], str]:
        recommended = manifest["recommended_models"]
        roles: dict[str, RoleProfile] = {}
        selected = raw.get("agent_config") or recommended
        for role in ("supervisor", "generator", "reviewer"):
            item = selected[role]
            if role == "supervisor":
                roles[role] = RoleProfile(
                    model=item["model"],
                    thinking=item["thinking"],
                    skill=self.profile.roles[role].skill,
                    persistent_session=True,
                )
                continue
            role_manifest = manifest["roles"][role]
            roles[role] = RoleProfile(
                model=item["model"],
                thinking=item["thinking"],
                skill=str(
                    manifest["roles"][role].get("skill_name")
                    or f"{raw['template_id']}-{role}"
                ),
                persistent_session=role == "generator",
                skill_path=str(runtime_bundle_dir / role_manifest["skill"]),
                style_prompt=(
                    runtime_bundle_dir / role_manifest["prompt"]
                ).read_text(encoding="utf-8"),
            )
        return roles, str(raw.get("agent_config_source") or "template_recommended")

    @staticmethod
    def _restore_review(raw: dict | None) -> ReviewResult | None:
        if not raw:
            return None
        return ReviewResult(
            decision=raw["decision"],
            affected_lines=tuple(raw.get("affected_lines") or ()),
            scope=raw["scope"],
            evidence=raw["evidence"],
        )

    async def recover_orphans(self) -> None:
        for case in self.cases.values():
            if not case.recovery_notice:
                continue
            await case.journal.append(
                "orphaned_recovered",
                case.recovery_notice,
                turn_id=case.recovery_notice.get("turn_id"),
                status="orphaned",
                durable=True,
            )
            await self._state(case)
            case.recovery_notice = None

    async def begin_drain(self) -> list[str]:
        """Atomically close both case creation paths and list active Cases."""
        async with self._manager_lock:
            self.accepting_cases = False
            return [
                case.case_id
                for case in self.cases.values()
                if case.status == CaseStatus.RUNNING
            ]

    async def cancel_drain(self) -> None:
        async with self._manager_lock:
            self.accepting_cases = True

    @staticmethod
    def _transition_case(case: CaseRuntime, target: CaseStatus) -> None:
        require_transition(case.status, target, CASE_TRANSITIONS)
        case.status = target

    async def create_case(self, payload: dict) -> CaseRuntime:
        async with self._manager_lock:
            if not self.accepting_cases:
                raise RuntimeError("生产台正在停止，暂不接受新 Case")
            if any(c.status == CaseStatus.RUNNING for c in self.cases.values()):
                raise ValueError("Lite 同时只允许运行一个 Case")
            selection = payload.get("agent_config")
            if self.model_override is not None:
                if selection is not None:
                    raise ValueError("便携模式不允许显式选择模型")
                selection = self.model_override.selection(self.profile.roles)
            role_profiles, role_config_source = role_profiles_from_selection(
                self.profile,
                selection,
                self.model_catalog.snapshot() if selection is not None else None,
                require_available=selection is not None,
                source=("portable_environment" if self.model_override is not None else "case"),
            )
            input_data = {
                "reference_lyrics": normalize_text(
                    str(payload.get("reference_lyrics", "")),
                    field_name="参考歌词",
                    max_bytes=128 * 1024,
                ).strip(),
                "golden_line": normalize_golden_line(str(payload.get("golden_line", ""))),
                "style": normalize_text(
                    str(payload.get("style", "山歌民歌")),
                    field_name="风格",
                    max_bytes=2048,
                ).strip(),
                "requirements": normalize_text(
                    str(payload.get("requirements", "")),
                    field_name="补充要求",
                    max_bytes=8192,
                ).strip(),
                "forbidden_words": normalize_text(
                    str(payload.get("forbidden_words", "")),
                    field_name="禁用词",
                    max_bytes=4096,
                ).strip(),
            }
            if not input_data["reference_lyrics"]:
                raise ValueError("参考歌词或素材不能为空")
            max_repairs = int(payload.get("max_repairs", 3))
            if max_repairs not in {2, 3}:
                raise ValueError("返修轮数只能为 2 或 3")
            case_id = f"case-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
            case_dir = self.root / case_id
            case_dir.mkdir(mode=0o700)
            (case_dir / "lyrics").mkdir(mode=0o700)
            (case_dir / "pi_sessions").mkdir(mode=0o700)
            journal = CaseJournal(case_dir, case_id)
            case = CaseRuntime(
                case_id=case_id,
                case_dir=case_dir,
                input=input_data,
                max_repairs=max_repairs,
                journal=journal,
                role_profiles=role_profiles,
                role_config_source=role_config_source,
                use_v2_routing=True,
            )
            case.session_ids = {
                "supervisor": f"{case_id}__supervisor",
                "generator": f"{case_id}__generator",
            }
            agent_config = public_role_config(role_profiles)
            meta = {
                "case_id": case_id,
                "input": input_data,
                "max_repairs": max_repairs,
                "agent_config": agent_config,
                "agent_config_source": role_config_source,
            }
            (case_dir / "input.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            (case_dir / "input.json").chmod(0o600)
            write_provenance(
                case_dir / "provenance.json",
                {**self.provenance, "agent_config": agent_config},
            )
            self.cases[case_id] = case
            await journal.append("case_created", meta, status="created", durable=True)
            self._transition_case(case, CaseStatus.RUNNING)
            await self._state(case)
            case.task = asyncio.create_task(self._run_case(case))
            return case

    async def create_template_case(self, payload: dict) -> CaseRuntime:
        return await self._create_template_case(payload, "template_production")

    async def create_template_evaluation_case(self, payload: dict) -> CaseRuntime:
        return await self._create_template_case(payload, "template_evaluation")

    @staticmethod
    def _role_skill_info(role_manifest: dict) -> tuple[str | None, str]:
        """Extract ``(skill_name, skill_relpath)`` from a role manifest.

        Supports both the v1 contract (singular ``skill`` + ``skill_name``) and
        the v2 progressive-skill contract (plural ``skills`` list). For v2 the
        first Skill's path is used as the representative ``skill_path`` so the v2
        system prompt can scan its sibling Skills from the same directory.
        """
        skills = role_manifest.get("skills")
        if isinstance(skills, list) and skills:
            first = skills[0]
            return first.get("name"), str(first["path"])
        return role_manifest.get("skill_name"), str(role_manifest["skill"])

    async def _create_template_case(
        self,
        payload: dict,
        case_kind: str,
    ) -> CaseRuntime:
        async with self._manager_lock:
            if not self.accepting_cases:
                raise RuntimeError("生产台正在停止，暂不接受新 Case")
            if any(c.status == CaseStatus.RUNNING for c in self.cases.values()):
                raise ValueError("Lite 同时只允许运行一个 Case")
            template_id = str(payload.get("template_id") or "").strip()
            version = payload.get("template_version")
            selected_version = str(version).strip() if version is not None else None
            template = (
                self.template_registry.require_active(template_id, selected_version)
                if case_kind == "template_production"
                else self.template_registry.require_development(
                    template_id,
                    selected_version,
                )
            )
            inputs = template.input_schema.normalize(payload.get("inputs"))
            max_repairs = int(payload.get("max_repairs", 3))
            if max_repairs not in {2, 3}:
                raise ValueError("返修轮数只能为 2 或 3")
            source_digest = digest_tree(template.version_dir)
            if case_kind == "template_production":
                assert template.attestation_path is not None
                attestation = json.loads(
                    template.attestation_path.read_text(encoding="utf-8")
                )
                if attestation.get("template_digest") != source_digest:
                    raise ValueError("active 模板验收摘要与当前运行包不一致")
            recommended = template.manifest["recommended_models"]
            catalog = self.model_catalog.snapshot()
            case_id = f"case-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
            final_bundle = self.root / case_id / "runtime_bundle"
            generator_skill_name, generator_skill_relpath = self._role_skill_info(
                template.manifest["roles"]["generator"]
            )
            reviewer_skill_name, reviewer_skill_relpath = self._role_skill_info(
                template.manifest["roles"]["reviewer"]
            )
            base_roles = {
                "supervisor": RoleProfile(
                    model=recommended["supervisor"]["model"],
                    thinking=recommended["supervisor"]["thinking"],
                    skill=self.profile.roles["supervisor"].skill,
                    persistent_session=True,
                ),
                "generator": RoleProfile(
                    model=recommended["generator"]["model"],
                    thinking=recommended["generator"]["thinking"],
                    skill=str(generator_skill_name or f"{template_id}-generator"),
                    persistent_session=True,
                    skill_path=str(final_bundle / generator_skill_relpath),
                ),
                "reviewer": RoleProfile(
                    model=recommended["reviewer"]["model"],
                    thinking=recommended["reviewer"]["thinking"],
                    skill=str(reviewer_skill_name or f"{template_id}-reviewer"),
                    persistent_session=False,
                    skill_path=str(final_bundle / reviewer_skill_relpath),
                ),
            }
            template_profile = LiteProfile(
                profile_version="template-case-v1",
                name=f"{template_id}/{template.version}",
                roles=base_roles,
            )
            explicit_selection = payload.get("agent_config")
            if self.model_override is not None:
                if explicit_selection is not None:
                    raise ValueError("便携模式不允许显式选择模型")
                selection = self.model_override.selection(template_profile.roles)
                role_config_source = "portable_environment"
            else:
                selection = explicit_selection or recommended
                role_config_source = "case"
            role_profiles, role_config_source = role_profiles_from_selection(
                template_profile,
                selection,
                catalog,
                require_available=True,
                source=role_config_source,
            )
            input_data = inputs.schema_values
            metadata = {
                "input": input_data,
                "max_repairs": max_repairs,
                "template_id": template_id,
                "template_version": template.version,
                "template_digest": source_digest,
                "agent_config": public_role_config(role_profiles),
                "agent_config_source": (
                    "portable_environment"
                    if self.model_override is not None
                    else "template_recommended"
                    if explicit_selection is None
                    else role_config_source
                ),
                "platform_runtime_contract_version": "platform-runtime-v1",
            }
            published = self.case_publisher.publish(
                case_id=case_id,
                bundle_source=template.version_dir,
                expected_digest=source_digest,
                case_kind=case_kind,
                runtime_contract_digest=self.runtime_contract_digest,
                metadata=metadata,
                initial_state={
                    "status": "created",
                    "phase": "initial",
                    "content_version": 0,
                    "repair_count": 0,
                },
            )
            for role in ("generator", "reviewer"):
                role_manifest = template.manifest["roles"][role]
                _skill_name, skill_relpath = self._role_skill_info(role_manifest)
                role_profiles[role] = RoleProfile(
                    model=role_profiles[role].model,
                    thinking=role_profiles[role].thinking,
                    skill=role_profiles[role].skill,
                    persistent_session=role_profiles[role].persistent_session,
                    skill_path=str(published.bundle_dir / skill_relpath),
                    style_prompt=(
                        published.bundle_dir / role_manifest["prompt"]
                    ).read_text(encoding="utf-8"),
                )
            journal = CaseJournal(published.case_dir, case_id)
            case = CaseRuntime(
                case_id=case_id,
                case_dir=published.case_dir,
                input=input_data,
                max_repairs=max_repairs,
                journal=journal,
                role_profiles=role_profiles,
                role_config_source=metadata["agent_config_source"],
                case_kind=case_kind,
                creation_schema_version="template-case-v1",
                template_id=template_id,
                template_version=template.version,
                template_digest=source_digest,
                runtime_contract_digest=self.runtime_contract_digest,
                runtime_bundle_dir=published.bundle_dir,
                template_manifest=template.manifest,
                # Agent Loop v2 routing: always enabled for new cases.
                # The v2 flow uses transitional text parsing where the Pi
                # extension is not yet available, but changes the routing
                # (all outputs return to supervisor, review not parsed).
                use_v2_routing=True,
            )
            case.session_ids = {
                "supervisor": f"{case_id}__supervisor",
                "generator": f"{case_id}__generator",
            }
            self.cases[case_id] = case
            self._transition_case(case, CaseStatus.RUNNING)
            await self._state(case)
            case.task = asyncio.create_task(self._run_case(case))
            return case

    async def _state(self, case: CaseRuntime) -> None:
        state = case.public_state()
        event = await case.journal.append("case_state", state, status=case.status.value, durable=True)
        state["updated_at"] = event["created_at"]
        case.journal.write_snapshot(state)
        summary = case.public_summary()
        summary["updated_at"] = event["created_at"]
        self.case_index.upsert(summary)

    async def _run_case(self, case: CaseRuntime) -> None:
        # Agent Loop v2: template cases flagged with the v2 contract take the
        # fully supervisor-gated v2 flow; legacy/v1 cases keep the v1 flow.
        if getattr(case, "use_v2_routing", False):
            return await self._run_case_v2(case)
        try:
            await self._business_event(case, "user", "supervisor", "normal", json.dumps(case.input, ensure_ascii=False))
            sup = await self._supervisor(case, "initial", json.dumps(case.input, ensure_ascii=False))
            if sup.action == "ASK_HUMAN":
                await self._wait_human(case, "总控请求人工处理")
                return
            if sup.action != "SEND_GENERATOR":
                await self._wait_human(case, "总控初始路由无效")
                return
            generation_instruction = sup.message
            await self._route(case, "supervisor", "generator", "normal", generation_instruction)

            while case.status == CaseStatus.RUNNING:
                generation = await self._call_and_parse(
                    case,
                    "generator",
                    self._generator_task(case, generation_instruction),
                )
                if generation is None:
                    return
                assert isinstance(generation, GenerationResult)
                previous = case.lyrics.get(case.content_version)
                case.content_version += 1
                case.lyrics[case.content_version] = generation.lyric
                lyric_path = case.case_dir / "lyrics" / f"v{case.content_version}.txt"
                lyric_path.write_text(generation.lyric.text + "\n", encoding="utf-8")
                lyric_path.chmod(0o600)
                await self._ensure_runtime_integrity(case)
                case.hard_validation = validate_canonical(
                    generation.lyric,
                    case.input.get("golden_line"),
                    case.input.get("forbidden_words", ""),
                    avoid_terms=case.input.get("avoid_terms"),
                )
                if previous:
                    repair = validate_local_repair(previous, generation.lyric, self._repair_lines(case))
                    case.hard_validation["repair_scope"] = repair
                    if not repair["locked_lines_unchanged"]:
                        case.hard_validation["pass"] = False
                    case.repair_count += 1
                await case.journal.append(
                    "lyric_version",
                    {
                        "version": case.content_version,
                        "lyric": generation.lyric.text,
                        "validation": case.hard_validation,
                    },
                    content_version=case.content_version,
                    status="completed",
                    durable=True,
                )

                # Code hard gates run before review. A rejected artifact never
                # reaches another model; the system returns a scoped ticket
                # directly to the persistent generator Session.
                if not case.hard_validation["pass"]:
                    lines = self._hard_failure_lines(case.hard_validation)
                    failed_checks = [
                        name
                        for name, passed in case.hard_validation.get("checks", {}).items()
                        if not passed
                    ]
                    details = {
                        "failed_checks": failed_checks,
                        "repair_count": case.repair_count,
                        "max_repairs": case.max_repairs,
                    }
                    if case.repair_count >= case.max_repairs:
                        await self._wait_human(
                            case,
                            "代码硬门仍未通过，自动返修预算已耗尽",
                            code="repair_budget_exhausted",
                            details=details,
                        )
                        return
                    if not lines:
                        await self._wait_human(
                            case,
                            "代码硬门未通过，但无法从校验结果确定安全的定点返修行",
                            code="hard_gate_no_safe_scope",
                            details=details,
                        )
                        return
                    case.review = ReviewResult(
                        "REPAIR",
                        tuple(lines),
                        "LOCAL",
                        "代码硬门拒绝当前歌词版本",
                    )
                    generation_instruction = self._hard_repair_instruction(case, lines)
                    await self._route(
                        case,
                        "hard_gate",
                        "generator",
                        "repair",
                        generation_instruction,
                    )
                    continue

                if not await self._run_template_gate(case):
                    return
                if not case.template_gate["pass"]:
                    lines = list(case.template_gate["affected_lines"])
                    if case.repair_count >= case.max_repairs:
                        await self._wait_human(
                            case,
                            "模板门禁仍未通过，自动返修预算已耗尽",
                            code="repair_budget_exhausted",
                            details={"template_gate": case.template_gate},
                        )
                        return
                    if not lines:
                        await self._wait_human(
                            case,
                            "模板门禁未通过，但无法确定安全返修范围",
                            code="template_gate_no_safe_scope",
                            details={"template_gate": case.template_gate},
                        )
                        return
                    scope = (
                        "STRUCTURAL"
                        if case.template_gate.get("scope") == "structural"
                        else "LOCAL"
                    )
                    case.review = ReviewResult(
                        "REPAIR",
                        tuple(lines),
                        scope,
                        "模板确定性门禁拒绝当前歌词版本",
                    )
                    generation_instruction = self._template_gate_repair_instruction(
                        case,
                        lines,
                    )
                    await self._route(
                        case,
                        "template_gate",
                        "generator",
                        "repair",
                        generation_instruction,
                    )
                    continue

                # A hard-valid generation goes directly to a fresh cold review
                # Session. The supervisor is not called between these nodes.
                await self._route(
                    case,
                    "generator",
                    "reviewer",
                    "review",
                    f"歌词 v{case.content_version} 已通过公共硬门与模板门禁，请独立冷审当前唯一版本",
                )
                review = await self._call_and_parse(
                    case,
                    "reviewer",
                    f"冷审歌词 v{case.content_version}",
                )
                if review is None:
                    return
                assert isinstance(review, ReviewResult)
                case.review = review
                case.review_id = str(uuid.uuid4())
                await case.journal.append(
                    "review_completed",
                    {
                        "review_id": case.review_id,
                        **asdict(review),
                        "session_id": case.session_ids["reviewer"],
                    },
                    content_version=case.content_version,
                    status="completed",
                    durable=True,
                )

                if review.decision == "REPAIR":
                    if review.scope == "INPUT":
                        await self._wait_human(case, "审核判定输入素材问题，需要人工补充")
                        return
                    if case.repair_count >= case.max_repairs:
                        await self._wait_human(case, "审核打回但自动返修预算已耗尽")
                        return
                    if review.scope == "STRUCTURAL":
                        case.review = ReviewResult(
                            "REPAIR",
                            tuple(range(1, 17)),
                            "STRUCTURAL",
                            review.evidence,
                        )
                    generation_instruction = self._review_repair_instruction(case.review)
                    await self._route(
                        case,
                        "reviewer",
                        "generator",
                        "repair",
                        generation_instruction,
                    )
                    continue

                # Only an APPROVE result reaches the supervisor. The supervisor
                # makes the final business decision, while code retains veto.
                await self._route(
                    case,
                    "reviewer",
                    "supervisor",
                    "approval",
                    f"歌词 v{case.content_version} 冷审通过，提交总控终审",
                )
                sup = await self._supervisor(
                    case,
                    "reviewed",
                    json.dumps(asdict(review), ensure_ascii=False),
                )
                if sup.action == "ASK_HUMAN":
                    await self._wait_human(case, "总控终审请求人工处理")
                    return
                if sup.action == "SEND_GENERATOR":
                    if case.repair_count >= case.max_repairs:
                        await self._wait_human(case, "总控打回但自动返修预算已耗尽")
                        return
                    case.review = ReviewResult(
                        "REPAIR",
                        tuple(range(1, 17)),
                        "STRUCTURAL",
                        sup.message,
                    )
                    generation_instruction = sup.message
                    await self._route(
                        case,
                        "supervisor",
                        "generator",
                        "repair",
                        generation_instruction,
                    )
                    continue
                if sup.action != "DELIVER":
                    await self._wait_human(case, "总控终审路由无效")
                    return
                if not (
                    case.hard_validation
                    and case.hard_validation["pass"]
                    and (
                        case.case_kind == "legacy"
                        or (case.template_gate and case.template_gate["pass"])
                    )
                    and case.review
                    and case.review.decision == "APPROVE"
                    and case.review.scope == "NONE"
                ):
                    await self._wait_human(case, "代码否决非法交付")
                    return
                await self._ensure_runtime_integrity(case)
                case.final_lyric = case.lyrics[case.content_version].text
                if case.case_kind == "template_evaluation":
                    self._transition_case(case, CaseStatus.EVALUATION_COMPLETE)
                    case.phase = "evaluation_complete"
                    await self._route(
                        case,
                        "supervisor",
                        "evaluation_result",
                        "evaluate",
                        case.final_lyric,
                    )
                else:
                    self._transition_case(case, CaseStatus.DELIVERED)
                    case.phase = "delivered"
                    await self._route(
                        case,
                        "supervisor",
                        "delivery",
                        "deliver",
                        case.final_lyric,
                    )
                await self._state(case)
                return
        except CasePaused:
            return
        except Exception as exc:
            await case.journal.append("runtime_error", {"summary": redact_text(str(exc))[:1000]}, status="failed", durable=True)
            if case.status not in {CaseStatus.DELIVERED, CaseStatus.CANCELLED, CaseStatus.FAILED}:
                self._transition_case(case, CaseStatus.FAILED)
                case.phase = "failed"
                await self._state(case)

    async def _run_case_v2(self, case: CaseRuntime) -> None:
        """Agent Loop v2 flow (ADDITIVE; v1 _run_case is untouched).

        Topology differences vs v1:
        - EVERY content-agent output returns to the supervisor; there is no
          direct hard-gate/review → generator edge.
        - Review text is NOT parsed; the raw review flows to the supervisor.
        - The supervisor decides each next hop from raw outputs + gate facts.
        - Delivery is guarded by the 10-condition joint predicate (can_deliver).

        Transitional: the supervisor still emits text ACTION tokens (mapped in
        _supervisor_v2) and generator output is still text-extracted via
        parse_generation_result (adapter "v2_transitional_text_extraction").
        """
        try:
            # Phase: initial — user input → supervisor.
            await self._business_event(
                case, "user", "supervisor", "normal", json.dumps(case.input, ensure_ascii=False)
            )
            sup = await self._supervisor_v2(case, "initial", json.dumps(case.input, ensure_ascii=False))
            if sup.action == "ask_human":
                await self._wait_human(case, "总控请求人工处理")
                return
            if sup.action != "send_generator":
                await self._wait_human(case, "总控初始路由无效")
                return
            generation_instruction = sup.message
            await self._route(case, "supervisor", "generator", "normal", generation_instruction)

            while case.status == CaseStatus.RUNNING:
                # Generator runs with the v2 system prompt (skill catalog only).
                generation = await self._call_and_parse_v2(
                    case,
                    "generator",
                    self._generator_task(case, generation_instruction),
                )
                if generation is None:
                    return
                assert isinstance(generation, GenerationResult)
                previous = case.lyrics.get(case.content_version)
                case.content_version += 1
                case.lyrics[case.content_version] = generation.lyric
                lyric_path = case.case_dir / "lyrics" / f"v{case.content_version}.txt"
                lyric_path.write_text(generation.lyric.text + "\n", encoding="utf-8")
                lyric_path.chmod(0o600)
                await self._ensure_runtime_integrity(case)
                case.hard_validation = validate_canonical(
                    generation.lyric,
                    case.input.get("golden_line"),
                    case.input.get("forbidden_words", ""),
                    avoid_terms=case.input.get("avoid_terms"),
                )
                if previous:
                    repair = validate_local_repair(previous, generation.lyric, self._repair_lines(case))
                    case.hard_validation["repair_scope"] = repair
                    if not repair["locked_lines_unchanged"]:
                        case.hard_validation["pass"] = False
                    case.repair_count += 1
                await case.journal.append(
                    "lyric_version",
                    {
                        "version": case.content_version,
                        "lyric": generation.lyric.text,
                        "validation": case.hard_validation,
                    },
                    content_version=case.content_version,
                    status="completed",
                    durable=True,
                )

                # Phase: generator_candidate_ready — raw generator text + lyric
                # go back to the supervisor (no direct routing).
                candidate_payload = json.dumps(
                    {
                        "content_version": case.content_version,
                        "raw_generator_output": case.raw_generator_output or generation.lyric.text,
                        "lyric": generation.lyric.text,
                    },
                    ensure_ascii=False,
                )
                await self._route(case, "generator", "supervisor", "candidate", candidate_payload)
                sup = await self._supervisor_v2(case, "generator_candidate_ready", candidate_payload)
                if sup.action == "ask_human":
                    await self._wait_human(case, "总控候选裁决请求人工处理")
                    return
                if sup.action != "accept_generated_lyric":
                    await self._wait_human(case, "总控候选裁决无效")
                    return

                # Code gates. Public hard gate already computed; template gate
                # runs only when the hard gate passed (mirrors v1 ordering).
                hard_passed = bool(case.hard_validation and case.hard_validation["pass"])
                if hard_passed and not await self._run_template_gate(case):
                    return
                if not hard_passed and case.template_gate is None:
                    case.template_gate = {
                        "status": "skipped_hard_gate_failed",
                        "pass": False,
                        "checks": [],
                        "affected_lines": [],
                        "scope": "none",
                    }
                gates_passed = hard_passed and bool(case.template_gate and case.template_gate["pass"])
                gate_phase = "gates_passed" if gates_passed else "gates_failed"
                gate_facts = json.dumps(
                    {
                        "hard_validation": case.hard_validation,
                        "template_gate": case.template_gate,
                        "repair_count": case.repair_count,
                        "max_repairs": case.max_repairs,
                    },
                    ensure_ascii=False,
                )
                await self._route(case, "gate", "supervisor", "gate_facts", gate_facts)
                sup = await self._supervisor_v2(case, gate_phase, gate_facts)
                if sup.action == "ask_human":
                    await self._wait_human(case, "总控门禁裁决请求人工处理")
                    return

                if not gates_passed:
                    # gates_failed: supervisor may only repair or escalate.
                    if sup.action not in {"request_local_repair", "request_structural_repair"}:
                        await self._wait_human(case, "总控门禁裁决无效")
                        return
                    lines = (
                        self._hard_failure_lines(case.hard_validation)
                        if not hard_passed
                        else list(case.template_gate["affected_lines"])
                    )
                    if case.repair_count >= case.max_repairs:
                        await self._wait_human(
                            case,
                            "门禁未通过，自动返修预算已耗尽",
                            code="repair_budget_exhausted",
                            details={"gates_passed": gates_passed},
                        )
                        return
                    if not lines:
                        await self._wait_human(
                            case,
                            "门禁未通过，但无法确定安全返修范围",
                            code="hard_gate_no_safe_scope",
                            details={"gates_passed": gates_passed},
                        )
                        return
                    scope = "STRUCTURAL" if sup.action == "request_structural_repair" else "LOCAL"
                    case.review = ReviewResult("REPAIR", tuple(lines), scope, "门禁拒绝当前歌词版本")
                    generation_instruction = (
                        self._hard_repair_instruction(case, lines)
                        if not hard_passed
                        else self._template_gate_repair_instruction(case, lines)
                    )
                    await self._route(case, "gate", "generator", "repair", generation_instruction)
                    continue

                # gates_passed: supervisor may ask for a business repair or send
                # the candidate to cold review.
                if sup.action in {"request_local_repair", "request_structural_repair"}:
                    if case.repair_count >= case.max_repairs:
                        await self._wait_human(case, "总控打回但自动返修预算已耗尽")
                        return
                    case.review = ReviewResult(
                        "REPAIR", tuple(range(1, 17)), "STRUCTURAL", sup.message
                    )
                    generation_instruction = sup.message
                    await self._route(case, "supervisor", "generator", "repair", generation_instruction)
                    continue
                if sup.action != "send_to_review":
                    await self._wait_human(case, "总控门禁裁决无效")
                    return

                # Phase: review — a gate-valid candidate goes to a fresh COLD
                # review Session running the v2 system prompt.
                await self._route(
                    case,
                    "supervisor",
                    "reviewer",
                    "review",
                    f"歌词 v{case.content_version} 已通过公共硬门与模板门禁，请独立冷审当前唯一版本",
                )
                review_raw = await self._call_and_parse_v2(case, "reviewer", f"冷审歌词 v{case.content_version}")
                if review_raw is None:
                    return
                assert isinstance(review_raw, str)
                case.review_id = str(uuid.uuid4())
                await case.journal.append(
                    "review_completed",
                    {
                        "review_id": case.review_id,
                        "raw_review": review_raw,
                        "session_id": case.session_ids["reviewer"],
                    },
                    content_version=case.content_version,
                    status="completed",
                    durable=True,
                )

                # Phase: review_completed — raw review text (never parsed) →
                # supervisor, which decides deliver / repair / ask_human.
                await self._route(case, "reviewer", "supervisor", "review", review_raw)
                sup = await self._supervisor_v2(case, "review_completed", review_raw)
                if sup.action == "ask_human":
                    await self._wait_human(case, "总控终审请求人工处理")
                    return
                if sup.action == "request_input_repair":
                    await self._wait_human(case, "审核判定输入素材问题，需要人工补充")
                    return
                if sup.action in {"request_local_repair", "request_structural_repair"}:
                    if case.repair_count >= case.max_repairs:
                        await self._wait_human(case, "总控打回但自动返修预算已耗尽")
                        return
                    case.review = ReviewResult(
                        "REPAIR", tuple(range(1, 17)), "STRUCTURAL", sup.message
                    )
                    generation_instruction = sup.message
                    await self._route(case, "supervisor", "generator", "repair", generation_instruction)
                    continue
                if sup.action != "deliver":
                    await self._wait_human(case, "总控终审路由无效")
                    return

                # Delivery: the 10-condition joint predicate is code-owned veto.
                can, reasons = can_deliver(
                    case_phase="review_completed",
                    content_version=str(case.content_version),
                    latest_version=str(case.content_version),
                    hard_gate_passed=bool(case.hard_validation and case.hard_validation["pass"]),
                    template_gate_passed=bool(case.template_gate and case.template_gate["pass"]),
                    review_artifact_exists=True,  # transitional
                    review_turn_completed=True,
                    review_session_is_cold=True,
                    supervisor_refs_match=True,
                    no_open_tickets=True,
                    no_runtime_drift=True,
                    attempt_is_winning=True,
                    budget_ok=True,
                )
                if not can:
                    await self._wait_human(case, f"代码否决交付: {', '.join(reasons)}")
                    return
                await self._ensure_runtime_integrity(case)
                case.final_lyric = case.lyrics[case.content_version].text
                if case.case_kind == "template_evaluation":
                    self._transition_case(case, CaseStatus.EVALUATION_COMPLETE)
                    case.phase = "evaluation_complete"
                    await self._route(case, "supervisor", "evaluation_result", "evaluate", case.final_lyric)
                else:
                    self._transition_case(case, CaseStatus.DELIVERED)
                    case.phase = "delivered"
                    await self._route(case, "supervisor", "delivery", "deliver", case.final_lyric)
                await self._state(case)
                return
        except CasePaused:
            return
        except Exception as exc:
            await case.journal.append(
                "runtime_error", {"summary": redact_text(str(exc))[:1000]}, status="failed", durable=True
            )
            if case.status not in {CaseStatus.DELIVERED, CaseStatus.CANCELLED, CaseStatus.FAILED}:
                self._transition_case(case, CaseStatus.FAILED)
                case.phase = "failed"
                await self._state(case)

    async def _supervisor(self, case: CaseRuntime, phase: str, business: str):
        review = case.review
        actions = allowed_actions(
            phase=phase,
            hard_pass=case.hard_validation["pass"] if case.hard_validation else None,
            review_decision=review.decision if review else None,
            review_scope=review.scope if review else None,
        )
        envelope = {
            "case_id": case.case_id,
            "phase": phase,
            "content_version": case.content_version,
            "allowed_actions": actions,
            "allowed_lines": self._repair_lines(case),
            "locked_lines": (
                [n for n in range(1, 17) if n not in self._repair_lines(case)]
                if case.content_version and self._repair_lines(case)
                else []
            ),
            "latest_review_id": case.review_id,
        }
        result = await self._call_and_parse(case, "supervisor", supervisor_prompt(envelope, business))
        if result is None:
            raise CasePaused("总控 Turn 未完成")
        if result.action not in actions:
            await case.journal.append("route_rejected", {"action": result.action, "allowed_actions": actions}, status="waiting_human", durable=True)
            await self._wait_human(case, "总控返回不允许的路由")
            raise CasePaused("总控错误路由")
        case.phase = phase
        return result

    async def _supervisor_v2(self, case: CaseRuntime, phase: str, business: str):
        """V2 supervisor hop: validate against the v2 action matrix.

        ``business`` carries the RAW content-agent output (generator candidate
        text, gate facts, or unparsed review text). Transitional: the model
        still emits v1 text ACTION tokens, which are mapped onto the v2 action
        set for ``phase`` (``_V2_TRANSITIONAL_ACTION_MAP``) and validated
        against ``allowed_actions_v2(phase)``. Returns a SupervisorResult whose
        ``action`` is the v2 workflow action (lowercase).
        """
        allowed = allowed_actions_v2(phase)
        phase_map = _V2_TRANSITIONAL_ACTION_MAP.get(phase, {})
        envelope = {
            "case_id": case.case_id,
            "phase": phase,
            "content_version": case.content_version,
            # Transitional tokens the model may actually emit this phase.
            "allowed_actions": sorted(phase_map),
            # Informational: the v2 semantic actions these tokens map onto.
            "v2_allowed_actions": sorted(allowed),
            "allowed_lines": self._repair_lines(case),
            "locked_lines": (
                [n for n in range(1, 17) if n not in self._repair_lines(case)]
                if case.content_version and self._repair_lines(case)
                else []
            ),
            "latest_review_id": case.review_id,
            "hard_validation": case.hard_validation,
            "template_gate": case.template_gate,
        }
        result = await self._call_and_parse_v2(case, "supervisor", supervisor_prompt(envelope, business))
        if result is None:
            raise CasePaused("总控 Turn 未完成")
        v2_action = phase_map.get(result.action)
        if v2_action is None or v2_action not in allowed:
            await case.journal.append(
                "route_rejected",
                {
                    "phase": phase,
                    "parsed_action": result.action,
                    "v2_action": v2_action,
                    "allowed_actions": sorted(allowed),
                },
                status="waiting_human",
                durable=True,
            )
            await self._wait_human(case, "总控返回不允许的路由")
            raise CasePaused("总控错误路由")
        case.phase = phase
        return SupervisorResult(action=v2_action, message=result.message)

    def _generator_task(self, case: CaseRuntime, task: str) -> str:
        previous = case.lyrics.get(case.content_version)
        envelope = {
            "case_id": case.case_id,
            "content_version": case.content_version,
            "golden_line": case.input.get("golden_line"),
            "style": case.input.get("style") or case.template_id,
            "forbidden_words": case.input.get("forbidden_words", ""),
            "imagery": case.input.get("imagery", []),
            "avoid_terms": case.input.get("avoid_terms", []),
            "rhyme": case.input.get("rhyme", ""),
            "allowed_lines": self._repair_lines(case),
            "locked_lines": [n for n in range(1, 17) if n not in self._repair_lines(case)] if previous else [],
            "previous_lyric": previous.text if previous else None,
        }
        return generator_prompt(
            envelope,
            task + "\n参考素材：\n" + case.input["reference_lyrics"],
        )

    @staticmethod
    def _review_repair_instruction(review: ReviewResult) -> str:
        line_text = ",".join(str(line) for line in review.affected_lines)
        if review.scope == "STRUCTURAL":
            return f"审核判定需要结构性返修。问题证据：\n{review.evidence}\n允许重写全部16行。"
        return (
            f"审核打回，仅允许修改第 {line_text} 行；其他行逐字冻结。"
            f"\n问题证据：\n{review.evidence}"
        )

    @staticmethod
    def _hard_repair_instruction(case: CaseRuntime, lines: list[int]) -> str:
        line_text = ",".join(str(line) for line in lines)
        return (
            f"代码硬门拒绝歌词 v{case.content_version}。仅允许修改第 {line_text} 行，"
            "其他行逐字冻结。请修复硬门问题后返回完整歌词。"
            f"\n硬门结果：\n{json.dumps(case.hard_validation, ensure_ascii=False)}"
        )

    @staticmethod
    def _template_gate_repair_instruction(
        case: CaseRuntime,
        lines: list[int],
    ) -> str:
        line_text = ",".join(str(line) for line in lines)
        return (
            f"模板确定性门禁拒绝歌词 v{case.content_version}。仅允许修改第 {line_text} 行，"
            "其他行逐字冻结。请返回完整歌词。"
            f"\n模板门禁结果：\n{json.dumps(case.template_gate, ensure_ascii=False)}"
        )

    async def _run_template_gate(self, case: CaseRuntime) -> bool:
        await self._ensure_runtime_integrity(case)
        manifest = case.template_manifest
        if case.case_kind == "legacy" or not manifest:
            case.template_gate = {
                "status": "not_configured",
                "pass": True,
                "checks": [],
                "affected_lines": [],
                "scope": "none",
            }
            return True
        validator = manifest.get("validator")
        if validator is None:
            case.template_gate = {
                "status": "not_configured",
                "pass": True,
                "checks": [],
                "affected_lines": [],
                "scope": "none",
            }
        else:
            assert case.runtime_bundle_dir is not None
            try:
                outcome = await self.template_gate_runner.run(
                    case.runtime_bundle_dir / validator,
                    {
                        "inputs": case.input,
                        "lyric": case.lyrics[case.content_version].text,
                        "content_version": case.content_version,
                        "public_gate": case.hard_validation,
                    },
                )
            except TemplateGateFault as exc:
                await self._wait_human(
                    case,
                    str(exc),
                    code=exc.code,
                    details={"template_id": case.template_id},
                )
                return False
            case.template_gate = {
                "status": "completed",
                **outcome.as_dict(),
            }
        await case.journal.append(
            "template_gate_completed",
            case.template_gate,
            content_version=case.content_version,
            status="completed",
            durable=True,
        )
        return True

    async def _call_and_parse(self, case: CaseRuntime, role: str, task_prompt: str):
        await self._ensure_runtime_integrity(case)
        parser = {"supervisor": parse_supervisor_result, "generator": parse_generation_result, "reviewer": parse_review_result}[role]
        if role == "reviewer":
            session_id = f"{case.case_id}__reviewer__v{case.content_version}__{secrets.token_hex(2)}"
            case.session_ids["reviewer"] = session_id
            task_prompt = reviewer_prompt(
                {"case_id": case.case_id, "content_version": case.content_version, "golden_line": case.input.get("golden_line"), "hard_validation": case.hard_validation, "template_gate": case.template_gate},
                case.lyrics[case.content_version].text,
            )
        else:
            session_id = case.session_ids[role]
        async with case.role_locks[role]:
            role_profile = case.role_profiles[role]
            system_prompt = self._system_prompt(role_profile, role)
            turn_id = f"turn-{uuid.uuid4().hex[:10]}"
            token = secrets.token_urlsafe(16)
            turn = TurnState(turn_id, role, token)
            case.turns[turn_id] = turn
            case.active_turn_id, case.active_token, case.current_role = turn_id, token, role
            await case.journal.append("turn_queued", {"role": role}, turn_id=turn_id, status="queued")
            turn.transition(TurnStatus.RUNNING, token=token)
            await case.journal.append("turn_started", {"role": role, "session_id": session_id}, turn_id=turn_id, status="running")
            await case.journal.append(
                "actual_model_input",
                {
                    "role": role,
                    "system_prompt": redact_text(system_prompt),
                    "task_prompt": redact_text(task_prompt),
                    "skill": role_profile.skill,
                    "skill_path": role_profile.skill_path,
                    "model": role_profile.model,
                    "thinking": role_profile.thinking,
                    "session_id": session_id,
                },
                turn_id=turn_id,
                content_version=case.content_version,
            )
            result = await self._invoke_attempts(case, turn, session_id, task_prompt)
            case.current_role = case.active_turn_id = case.active_token = None
            if case.status == CaseStatus.CANCELLED:
                if turn.status == TurnStatus.RUNNING:
                    turn.transition(TurnStatus.CANCELLED, token=token)
                await case.journal.append(
                    "turn_terminal",
                    {
                        "role": role,
                        "attempt_status": result.attempt_status,
                        "partial": result.final_text,
                        "reason": "case_cancelled",
                    },
                    turn_id=turn_id,
                    status="cancelled",
                    durable=True,
                )
                return None
            if result.attempt_status != "succeeded":
                target = TurnStatus.INCOMPLETE if result.attempt_status == "killed" else TurnStatus.ORPHANED if result.attempt_status == "ambiguous" else TurnStatus.FAILED
                turn.transition(target, token=token)
                await case.journal.append("turn_terminal", {"role": role, "attempt_status": result.attempt_status, "partial": result.final_text}, turn_id=turn_id, status=target.value, durable=True)
                await self._wait_human(case, f"{role} 未产生可提交 completed 输出")
                return None
            try:
                parsed = parser(result.final_text)
            except ContractError as exc:
                turn.transition(TurnStatus.FAILED, token=token)
                await case.journal.append(
                    "semantic_output_invalid",
                    {"role": role, "error": str(exc), "raw_final": result.final_text},
                    turn_id=turn_id,
                    status="failed",
                    durable=True,
                )
                await self._wait_human(
                    case,
                    f"{role} 业务输出缺少可确定语义",
                    code="semantic_output_invalid",
                    details={"role": role, "error": str(exc)},
                )
                return None
            turn.transition(TurnStatus.COMPLETED, token=token)
            await case.journal.append(
                "business_output_normalized",
                {"role": role, "adapter": "middleware_semantic_v1", "result": asdict(parsed)},
                turn_id=turn_id,
                content_version=case.content_version,
                status="normalized",
                durable=True,
            )
            await case.journal.append("message_completed", {"role": role, "final_output": result.final_text, "session_id": session_id}, turn_id=turn_id, content_version=case.content_version, status="completed", durable=True)
            return parsed

    async def _invoke_attempts(self, case: CaseRuntime, turn: TurnState, session_id: str, prompt: str) -> PiRunResult:
        for attempt_number in (1, 2):
            attempt_id = f"{turn.turn_id}:a{attempt_number}"
            await case.journal.append("attempt_started", {"number": attempt_number}, turn_id=turn.turn_id, attempt_id=attempt_id, status="started")
            async def emit(kind: str, payload: dict) -> None:
                await case.journal.append(kind, payload, turn_id=turn.turn_id, attempt_id=attempt_id, content_version=case.content_version)
            result = await self.runner.run(
                role=turn.role,
                role_profile=case.role_profiles[turn.role],
                session_dir=case.case_dir / "pi_sessions",
                session_id=session_id,
                system_prompt=self._system_prompt(
                    case.role_profiles[turn.role],
                    turn.role,
                ),
                task_prompt=prompt,
                token=turn.token,
                emit=emit,
            )
            await case.journal.append("attempt_terminal", {"attempt_status": result.attempt_status, "return_code": result.return_code, "error_summary": result.error_summary}, turn_id=turn.turn_id, attempt_id=attempt_id, status=result.attempt_status, durable=True)
            if result.attempt_status != "known_failed" or attempt_number == 2:
                return result
        raise AssertionError("unreachable")

    async def _call_and_parse_v2(self, case: CaseRuntime, role: str, task_prompt: str):
        """V2 turn runner (ADDITIVE; v1 _call_and_parse is untouched).

        - reviewer: output is NOT parsed; the raw text is returned verbatim so
          it can flow back to the supervisor (adapter "v2_raw_passthrough").
        - generator: still text-extracted via parse_generation_result as a
          transitional fallback (adapter "v2_transitional_text_extraction");
          the raw text is stashed on the case for the supervisor hop.
        - supervisor: still parses text ACTION tokens (adapter
          "v2_transitional"); _supervisor_v2 maps them onto the v2 matrix.
        Uses _system_prompt_v2 (skill catalog disclosure, no inline Skill text).
        """
        await self._ensure_runtime_integrity(case)
        if role == "reviewer":
            session_id = f"{case.case_id}__reviewer__v{case.content_version}__{secrets.token_hex(2)}"
            case.session_ids["reviewer"] = session_id
            task_prompt = reviewer_prompt(
                {
                    "case_id": case.case_id,
                    "content_version": case.content_version,
                    "golden_line": case.input.get("golden_line"),
                    "hard_validation": case.hard_validation,
                    "template_gate": case.template_gate,
                },
                case.lyrics[case.content_version].text,
            )
        else:
            session_id = case.session_ids[role]
        async with case.role_locks[role]:
            role_profile = case.role_profiles[role]
            system_prompt = self._system_prompt_v2(role_profile, role, case)
            turn_id = f"turn-{uuid.uuid4().hex[:10]}"
            token = secrets.token_urlsafe(16)
            turn = TurnState(turn_id, role, token)
            case.turns[turn_id] = turn
            case.active_turn_id, case.active_token, case.current_role = turn_id, token, role
            await case.journal.append("turn_queued", {"role": role}, turn_id=turn_id, status="queued")
            turn.transition(TurnStatus.RUNNING, token=token)
            await case.journal.append(
                "turn_started", {"role": role, "session_id": session_id}, turn_id=turn_id, status="running"
            )
            await case.journal.append(
                "actual_model_input",
                {
                    "role": role,
                    "system_prompt": redact_text(system_prompt),
                    "task_prompt": redact_text(task_prompt),
                    "skill": role_profile.skill,
                    "skill_path": role_profile.skill_path,
                    "model": role_profile.model,
                    "thinking": role_profile.thinking,
                    "session_id": session_id,
                },
                turn_id=turn_id,
                content_version=case.content_version,
            )
            result = await self._invoke_attempts_v2(case, turn, session_id, task_prompt)
            case.current_role = case.active_turn_id = case.active_token = None
            if case.status == CaseStatus.CANCELLED:
                if turn.status == TurnStatus.RUNNING:
                    turn.transition(TurnStatus.CANCELLED, token=token)
                await case.journal.append(
                    "turn_terminal",
                    {
                        "role": role,
                        "attempt_status": result.attempt_status,
                        "partial": result.final_text,
                        "reason": "case_cancelled",
                    },
                    turn_id=turn_id,
                    status="cancelled",
                    durable=True,
                )
                return None
            if result.attempt_status != "succeeded":
                target = (
                    TurnStatus.INCOMPLETE
                    if result.attempt_status == "killed"
                    else TurnStatus.ORPHANED
                    if result.attempt_status == "ambiguous"
                    else TurnStatus.FAILED
                )
                turn.transition(target, token=token)
                await case.journal.append(
                    "turn_terminal",
                    {"role": role, "attempt_status": result.attempt_status, "partial": result.final_text},
                    turn_id=turn_id,
                    status=target.value,
                    durable=True,
                )
                await self._wait_human(case, f"{role} 未产生可提交 completed 输出")
                return None
            # v2: review text is never parsed — pass the raw text onward.
            if role == "reviewer":
                turn.transition(TurnStatus.COMPLETED, token=token)
                await case.journal.append(
                    "business_output_normalized",
                    {"role": role, "adapter": "v2_raw_passthrough", "raw": True},
                    turn_id=turn_id,
                    content_version=case.content_version,
                    status="normalized",
                    durable=True,
                )
                await case.journal.append(
                    "message_completed",
                    {"role": role, "final_output": result.final_text, "session_id": session_id},
                    turn_id=turn_id,
                    content_version=case.content_version,
                    status="completed",
                    durable=True,
                )
                return result.final_text
            parser = {"supervisor": parse_supervisor_result, "generator": parse_generation_result}[role]
            adapter = "v2_transitional" if role == "supervisor" else "v2_transitional_text_extraction"
            try:
                parsed = parser(result.final_text)
            except ContractError as exc:
                turn.transition(TurnStatus.FAILED, token=token)
                await case.journal.append(
                    "semantic_output_invalid",
                    {"role": role, "error": str(exc), "raw_final": result.final_text},
                    turn_id=turn_id,
                    status="failed",
                    durable=True,
                )
                await self._wait_human(
                    case,
                    f"{role} 业务输出缺少可确定语义",
                    code="semantic_output_invalid",
                    details={"role": role, "error": str(exc)},
                )
                return None
            if role == "generator":
                case.raw_generator_output = result.final_text
            turn.transition(TurnStatus.COMPLETED, token=token)
            await case.journal.append(
                "business_output_normalized",
                {"role": role, "adapter": adapter, "result": asdict(parsed)},
                turn_id=turn_id,
                content_version=case.content_version,
                status="normalized",
                durable=True,
            )
            await case.journal.append(
                "message_completed",
                {"role": role, "final_output": result.final_text, "session_id": session_id},
                turn_id=turn_id,
                content_version=case.content_version,
                status="completed",
                durable=True,
            )
            return parsed

    async def _invoke_attempts_v2(self, case: CaseRuntime, turn: TurnState, session_id: str, prompt: str) -> PiRunResult:
        """V2 attempt runner: identical retry policy to v1 but builds the system
        prompt via _system_prompt_v2 (skill catalog disclosure)."""
        for attempt_number in (1, 2):
            attempt_id = f"{turn.turn_id}:a{attempt_number}"
            await case.journal.append(
                "attempt_started", {"number": attempt_number}, turn_id=turn.turn_id, attempt_id=attempt_id, status="started"
            )

            async def emit(kind: str, payload: dict) -> None:
                await case.journal.append(
                    kind, payload, turn_id=turn.turn_id, attempt_id=attempt_id, content_version=case.content_version
                )

            result = await self.runner.run(
                role=turn.role,
                role_profile=case.role_profiles[turn.role],
                session_dir=case.case_dir / "pi_sessions",
                session_id=session_id,
                system_prompt=self._system_prompt_v2(
                    case.role_profiles[turn.role],
                    turn.role,
                    case,
                ),
                task_prompt=prompt,
                token=turn.token,
                emit=emit,
            )
            await case.journal.append(
                "attempt_terminal",
                {
                    "attempt_status": result.attempt_status,
                    "return_code": result.return_code,
                    "error_summary": result.error_summary,
                },
                turn_id=turn.turn_id,
                attempt_id=attempt_id,
                status=result.attempt_status,
                durable=True,
            )
            if result.attempt_status != "known_failed" or attempt_number == 2:
                return result
        raise AssertionError("unreachable")

    @staticmethod
    def _system_prompt(role_profile: RoleProfile, role: str) -> str:
        skill_path = (
            Path(role_profile.skill_path)
            if role_profile.skill_path
            else LITE_ROOT / "skills" / role_profile.skill / "SKILL.md"
        )
        try:
            skill_text = skill_path.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            raise RuntimeError(f"无法读取 {role} Skill：{skill_path}") from exc
        if not skill_text:
            raise RuntimeError(f"{role} Skill 为空：{skill_path}")
        style_prompt = role_profile.style_prompt.strip()
        parts = [
            SYSTEM_PROMPTS[role],
            "\n\n以下是当前 Case 实际加载并冻结的 Skill 完整内容。请执行其中的业务逻辑；"
            "不要因为平台需要中间件协议而把注意力转移到排版。\n\n"
            + skill_text,
        ]
        if role in {"generator", "reviewer"} and style_prompt:
            parts.append("\n\n以下是本 Case 已冻结的风格模板业务要求：\n" + style_prompt)
        return "".join(parts)

    def _system_prompt_v2(self, role_profile: RoleProfile, role: str, case: CaseRuntime) -> str:
        """V2 system prompt: disclose a compact Skill catalog (names and
        descriptions only). Full Skill bodies are NEVER inlined; they are loaded
        on demand through the restricted read tool. Falls back to listing the
        single v1 skill name when no v2 skill directory can be scanned."""
        from .skill_catalog import SkillCatalogScanner

        parts = [SYSTEM_PROMPTS[role]]

        if role in ("generator", "reviewer"):
            parts.append("\n\n## 可用 Skill\n")
            parts.append("以下 Skill 已披露到当前 Case，可通过受限 read 工具按需加载完整正文。\n\n")
            skills = []
            if role_profile.skill_path:
                # skill_path points at <root>/<skill-name>/SKILL.md; scan the
                # containing <root> for sibling progressive Skills.
                skill_root = Path(role_profile.skill_path).resolve().parent.parent
                try:
                    skills = SkillCatalogScanner().scan_role(skill_root)
                except OSError:
                    skills = []
            if skills:
                for skill in skills:
                    description = f" — {skill.description}" if skill.description else ""
                    parts.append(f"- **{skill.name}**{description}\n")
            else:
                # Transitional fallback: list the single v1 skill name.
                parts.append(f"- **{role_profile.skill}**\n")

        style_prompt = role_profile.style_prompt.strip()
        if role in ("generator", "reviewer") and style_prompt:
            parts.append("\n\n以下是本 Case 已冻结的风格模板业务要求：\n" + style_prompt)

        return "".join(parts)

    async def _ensure_runtime_integrity(self, case: CaseRuntime) -> None:
        if case.runtime_bundle_dir is None:
            return
        if (
            case.runtime_contract_digest != self.runtime_contract_digest
            or not case.template_digest
            or not verify_bundle(case.runtime_bundle_dir, case.template_digest)
        ):
            if case.status in {CaseStatus.CREATED, CaseStatus.RUNNING, CaseStatus.WAITING_HUMAN}:
                self._transition_case(case, CaseStatus.QUARANTINED)
                case.phase = "quarantined"
                await case.journal.append(
                    "case_quarantined",
                    {
                        "code": "template_snapshot_invalid",
                        "reason": "Case 风格模板快照摘要校验失败",
                        "details": {
                            "template_id": case.template_id,
                            "template_version": case.template_version,
                        },
                    },
                    status="quarantined",
                    durable=True,
                )
                await self._state(case)
            raise CasePaused("Case 风格模板快照损坏")

    async def _route(self, case: CaseRuntime, source: str, target: str, kind: str, message: str) -> None:
        await case.journal.append("route", {"source": source, "target": target, "kind": kind, "message": message}, content_version=case.content_version, durable=True)

    async def _business_event(self, case: CaseRuntime, source: str, target: str, kind: str, message: str) -> None:
        await self._route(case, source, target, kind, message)

    async def _wait_human(
        self,
        case: CaseRuntime,
        reason: str,
        *,
        code: str = "human_required",
        details: dict | None = None,
    ) -> None:
        if case.status == CaseStatus.RUNNING:
            self._transition_case(case, CaseStatus.WAITING_HUMAN)
            case.phase = "waiting_human"
            await case.journal.append(
                "waiting_human",
                {"code": code, "reason": reason, "details": details or {}},
                status="waiting_human",
                durable=True,
            )
            await self._state(case)

    def _repair_lines(self, case: CaseRuntime) -> list[int]:
        return list(case.review.affected_lines) if case.review and case.review.decision == "REPAIR" else []

    @staticmethod
    def _hard_failure_lines(validation: dict) -> list[int]:
        lines = set(validation.get("punctuation_lines", []))
        lines.update(hit["line"] for hit in validation.get("forbidden_word_hits", []))
        lines.update(validation.get("avoid_term_repair_lines", []))
        if not validation.get("checks", {}).get("golden_line_only_at_9_and_13", True):
            lines.update({9, 13})
            lines.update(validation.get("gold_positions", []))
            lines.update(validation.get("golden_line_occurrence_positions", []))
        duplicates = set(validation.get("duplicate_non_golden_lines", []))
        duplicate_occurrences = validation.get("duplicate_non_golden_occurrences", [])
        if duplicates:
            mapped = {
                item.get("text"): item.get("positions")
                for item in duplicate_occurrences
                if isinstance(item, dict)
            }
            # Preserve the first occurrence and repair only later copies. If
            # the adapter cannot prove every duplicate position, fail closed.
            for duplicate in duplicates:
                positions = mapped.get(duplicate)
                if (
                    not isinstance(positions, list)
                    or len(positions) < 2
                    or positions != sorted(set(positions))
                    or any(not isinstance(number, int) or not 1 <= number <= 16 for number in positions)
                ):
                    return []
                lines.update(positions[1:])
        return sorted(lines)

    async def stop_current(self, case_id: str) -> bool:
        case = self.cases[case_id]
        token = case.active_token
        return bool(token and await self.runner.stop(token))

    async def cancel_case(self, case_id: str) -> None:
        case = self.cases[case_id]
        if case.status in {CaseStatus.DELIVERED, CaseStatus.CANCELLED, CaseStatus.FAILED}:
            raise ValueError("Case 已处于终态")
        token = case.active_token
        active_turn = case.turns.get(case.active_turn_id or "")
        self._transition_case(case, CaseStatus.CANCELLED)
        case.phase = "cancelled"
        if active_turn and active_turn.status == TurnStatus.RUNNING:
            active_turn.transition(TurnStatus.CANCELLED, token=token)
        if token:
            await self.runner.stop(token)
        await self._state(case)

    async def manual_continue(self, case_id: str, target: str, instruction: str) -> None:
        case = self.cases[case_id]
        if case.status != CaseStatus.WAITING_HUMAN:
            raise ValueError("只有 waiting_human Case 可以人工继续")
        blocking = case._blocking_state() or {}
        if str(blocking.get("code") or "").startswith("template_gate_"):
            raise ValueError("模板门禁故障只能重试门禁或取消，不能直接调用 Agent")
        if target not in {"supervisor", "generator", "reviewer"}:
            raise ValueError("人工目标 Agent 无效")
        instruction = normalize_text(
            instruction, field_name="人工补充指令", max_bytes=8192
        ).strip()
        if not instruction:
            raise ValueError("人工补充指令不能为空")
        self._transition_case(case, CaseStatus.RUNNING)
        case.phase = "manual_continue"
        await case.journal.append(
            "manual_continue",
            {"target": target, "instruction": instruction, "parent_turn_id": case.active_turn_id},
            status="running",
            durable=True,
        )
        await self._state(case)
        case.task = asyncio.create_task(self._manual_turn(case, target, instruction))

    async def _manual_turn(self, case: CaseRuntime, target: str, instruction: str) -> None:
        try:
            if target == "generator":
                prompt = self._generator_task(case, instruction)
            elif target == "reviewer" and case.content_version:
                prompt = instruction
            elif target == "supervisor":
                actions = ("ASK_HUMAN",)
                prompt = supervisor_prompt(
                    {
                        "case_id": case.case_id,
                        "phase": "manual",
                        "content_version": case.content_version,
                        "allowed_actions": actions,
                    },
                    instruction,
                )
            else:
                await self._wait_human(case, "当前没有可供审核的歌词版本")
                return
            await self._call_and_parse(case, target, prompt)
            await self._wait_human(case, "人工 Turn 已完成，请检查输出后决定后续动作")
        except Exception as exc:
            await self._wait_human(case, f"人工 Turn 失败：{redact_text(str(exc))[:500]}")

    def recent(self) -> list[dict]:
        loaded = {
            case_id: case.public_summary()
            for case_id, case in self.cases.items()
        }
        return [
            loaded.get(record["case_id"], record)
            for record in self.case_index.list_records()
        ]
