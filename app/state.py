"""Code-owned Case, Turn, and Attempt state transitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CaseStatus(str, Enum):
    CREATED = "created"
    RUNNING = "running"
    WAITING_HUMAN = "waiting_human"
    DELIVERED = "delivered"
    EVALUATION_COMPLETE = "evaluation_complete"
    QUARANTINED = "quarantined"
    CANCELLED = "cancelled"
    FAILED = "failed"


class TurnStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INCOMPLETE = "incomplete"
    ORPHANED = "orphaned"
    CANCELLED = "cancelled"


class AttemptStatus(str, Enum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    KNOWN_FAILED = "known_failed"
    AMBIGUOUS = "ambiguous"
    KILLED = "killed"


CASE_TRANSITIONS = {
    CaseStatus.CREATED: {
        CaseStatus.RUNNING,
        CaseStatus.QUARANTINED,
        CaseStatus.CANCELLED,
        CaseStatus.FAILED,
    },
    CaseStatus.RUNNING: {
        CaseStatus.WAITING_HUMAN,
        CaseStatus.DELIVERED,
        CaseStatus.EVALUATION_COMPLETE,
        CaseStatus.QUARANTINED,
        CaseStatus.CANCELLED,
        CaseStatus.FAILED,
    },
    CaseStatus.WAITING_HUMAN: {
        CaseStatus.RUNNING,
        CaseStatus.QUARANTINED,
        CaseStatus.CANCELLED,
        CaseStatus.FAILED,
    },
    CaseStatus.DELIVERED: set(),
    CaseStatus.EVALUATION_COMPLETE: set(),
    CaseStatus.QUARANTINED: set(),
    CaseStatus.CANCELLED: set(),
    CaseStatus.FAILED: set(),
}

TURN_TRANSITIONS = {
    TurnStatus.QUEUED: {TurnStatus.RUNNING, TurnStatus.CANCELLED},
    TurnStatus.RUNNING: {
        TurnStatus.COMPLETED,
        TurnStatus.FAILED,
        TurnStatus.INCOMPLETE,
        TurnStatus.ORPHANED,
        TurnStatus.CANCELLED,
    },
    TurnStatus.COMPLETED: set(),
    TurnStatus.FAILED: set(),
    TurnStatus.INCOMPLETE: set(),
    TurnStatus.ORPHANED: set(),
    TurnStatus.CANCELLED: set(),
}


def require_transition(current: Enum, target: Enum, table: dict) -> None:
    if target not in table[current]:
        raise ValueError(f"非法状态转换：{current.value} → {target.value}")


@dataclass(slots=True)
class TurnState:
    turn_id: str
    role: str
    token: str
    status: TurnStatus = TurnStatus.QUEUED
    parent_turn_id: str | None = None
    attempts: list[dict[str, Any]] = field(default_factory=list)

    def transition(self, target: TurnStatus, *, token: str | None = None) -> None:
        if token is not None and token != self.token:
            raise ValueError("Turn token 不匹配")
        require_transition(self.status, target, TURN_TRANSITIONS)
        self.status = target


def allowed_actions(
    *,
    phase: str,
    hard_pass: bool | None = None,
    review_decision: str | None = None,
    review_scope: str | None = None,
) -> tuple[str, ...]:
    if phase == "initial":
        return ("SEND_GENERATOR", "ASK_HUMAN")
    if phase == "generated" and hard_pass:
        return ("SEND_REVIEWER", "ASK_HUMAN")
    if phase == "generated" and hard_pass is False:
        return ("SEND_GENERATOR", "ASK_HUMAN")
    if phase == "reviewed":
        if review_decision == "APPROVE" and review_scope == "NONE" and hard_pass:
            return ("DELIVER", "SEND_GENERATOR", "ASK_HUMAN")
        if review_decision == "REPAIR" and review_scope == "LOCAL":
            return ("SEND_GENERATOR", "ASK_HUMAN")
        if review_decision == "REPAIR" and review_scope in {"STRUCTURAL", "INPUT"}:
            return ("ASK_HUMAN",)
    return ("ASK_HUMAN",)


def blocking_allowed_actions(code: str) -> tuple[str, ...]:
    if code in {
        "template_gate_timeout",
        "template_gate_crash",
        "template_gate_invalid_output",
        "template_gate_output_limit",
        "template_gate_invalid_entrypoint",
    }:
        return ("retry_gate", "cancel")
    if code in {
        "repair_budget_exhausted",
        "hard_gate_no_safe_scope",
        "template_gate_no_safe_scope",
    }:
        return ("provide_human_decision", "cancel")
    if code in {
        "provider_failure",
        "model_failure",
        "agent_known_failure",
    }:
        return ("retry_agent", "cancel")
    if code in {
        "template_snapshot_invalid",
        "runtime_contract_incompatible",
        "quarantined",
    }:
        return ()
    return ("cancel",)


# ---------------------------------------------------------------------------
# Agent Loop v2：总控语义裁决工作流阶段与动作矩阵。
# Spec: docs/superpowers/specs/2026-07-30-supervisor-semantic-adjudication-design.md
# 以下内容为纯新增，v1 的 status enum、allowed_actions 与转换表保持只读不变。
# ---------------------------------------------------------------------------


class WorkflowPhase(str, Enum):
    """v2 工作流/调度阶段（spec §8）。

    pending 阶段不扩展根 PLAN 的高层 Case status；pending 期间高层
    status 仍为 running。
    """

    INITIAL = "initial"
    GENERATOR_CANDIDATE_READY = "generator_candidate_ready"
    GATES_PASSED = "gates_passed"
    GATES_FAILED = "gates_failed"
    REVIEW_COMPLETED = "review_completed"
    GENERATOR_DISPATCH_PENDING = "generator_dispatch_pending"
    REVIEW_DISPATCH_PENDING = "review_dispatch_pending"
    GATE_PENDING = "gate_pending"
    REPAIR_DISPATCH_PENDING = "repair_dispatch_pending"
    DELIVERY_PENDING = "delivery_pending"


class SupervisorAction(str, Enum):
    """总控唯一提案工具 propose_supervisor_action 的动作枚举（spec §6）。"""

    SEND_GENERATOR = "send_generator"
    ACCEPT_GENERATED_LYRIC = "accept_generated_lyric"
    SEND_TO_REVIEW = "send_to_review"
    REQUEST_LOCAL_REPAIR = "request_local_repair"
    REQUEST_STRUCTURAL_REPAIR = "request_structural_repair"
    REQUEST_INPUT_REPAIR = "request_input_repair"
    DELIVER = "deliver"
    ASK_HUMAN = "ask_human"


_V2_ACTION_MATRIX: dict[str, frozenset[str]] = {
    WorkflowPhase.INITIAL.value: frozenset(
        {SupervisorAction.SEND_GENERATOR.value, SupervisorAction.ASK_HUMAN.value}
    ),
    WorkflowPhase.GENERATOR_CANDIDATE_READY.value: frozenset(
        {SupervisorAction.ACCEPT_GENERATED_LYRIC.value, SupervisorAction.ASK_HUMAN.value}
    ),
    WorkflowPhase.GATES_PASSED.value: frozenset(
        {
            SupervisorAction.SEND_TO_REVIEW.value,
            SupervisorAction.REQUEST_LOCAL_REPAIR.value,
            SupervisorAction.REQUEST_STRUCTURAL_REPAIR.value,
            SupervisorAction.ASK_HUMAN.value,
        }
    ),
    WorkflowPhase.GATES_FAILED.value: frozenset(
        {
            SupervisorAction.REQUEST_LOCAL_REPAIR.value,
            SupervisorAction.REQUEST_STRUCTURAL_REPAIR.value,
            SupervisorAction.ASK_HUMAN.value,
        }
    ),
    WorkflowPhase.REVIEW_COMPLETED.value: frozenset(
        {
            SupervisorAction.DELIVER.value,
            SupervisorAction.REQUEST_LOCAL_REPAIR.value,
            SupervisorAction.REQUEST_STRUCTURAL_REPAIR.value,
            SupervisorAction.REQUEST_INPUT_REPAIR.value,
            SupervisorAction.ASK_HUMAN.value,
        }
    ),
    WorkflowPhase.GENERATOR_DISPATCH_PENDING.value: frozenset(),
    WorkflowPhase.REVIEW_DISPATCH_PENDING.value: frozenset(),
    WorkflowPhase.GATE_PENDING.value: frozenset(),
    WorkflowPhase.REPAIR_DISPATCH_PENDING.value: frozenset(),
    WorkflowPhase.DELIVERY_PENDING.value: frozenset(),
}


def allowed_actions_v2(phase: str) -> frozenset[str]:
    """阶段 → 总控允许动作集合（spec §8）。

    pending 阶段无总控动作；未知阶段 fail closed，仅允许 ask_human。
    """

    return _V2_ACTION_MATRIX.get(phase, frozenset({SupervisorAction.ASK_HUMAN.value}))


# pending phase → running/effect-completed phase 的固定转换（spec §6.8）。
# delivered 只能由 delivery effect 成功事务产生。
PHASE_TRANSITIONS: dict[str, str] = {
    WorkflowPhase.GENERATOR_DISPATCH_PENDING.value: "generator_running",
    WorkflowPhase.REVIEW_DISPATCH_PENDING.value: "review_running",
    WorkflowPhase.GATE_PENDING.value: "gates_running",
    WorkflowPhase.REPAIR_DISPATCH_PENDING.value: "generator_running",
    WorkflowPhase.DELIVERY_PENDING.value: "delivered",
}


# 只有 review_completed 阶段允许提交 deliver（spec §8）。
DELIVERABLE_PHASES: frozenset[str] = frozenset({WorkflowPhase.REVIEW_COMPLETED.value})


def can_deliver(
    *,
    case_phase: str,
    content_version: str,
    latest_version: str,
    hard_gate_passed: bool,
    template_gate_passed: bool,
    review_artifact_exists: bool,
    review_turn_completed: bool,
    review_session_is_cold: bool,
    supervisor_refs_match: bool,
    no_open_tickets: bool,
    no_runtime_drift: bool,
    attempt_is_winning: bool,
    budget_ok: bool,
) -> tuple[bool, list[str]]:
    """交付联合谓词（spec §7）：全部条件满足才允许交付。

    返回 ``(can_deliver, failures)``。``failures`` 按 §7 条件顺序给出稳定
    错误码；任一条件不满足即否决，不能降级为“尽量交付”。

    条件映射：
    1. case_phase 属于可交付阶段 → case_not_deliverable_phase
    2. content_version 为当前唯一最新版本 → content_version_not_latest
    3. 公共硬门与模板门禁均通过 → hard_gate_not_passed / template_gate_not_passed
    4. 审核 artifact 属于该版本 → review_artifact_missing
    5. 审核 Turn completed 且审核 Session 为该版本冷 Session
       → review_turn_not_completed / review_session_not_cold
    6. 总控裁决引用同一版本与同一审核 artifact → supervisor_refs_mismatch
    7. 无未完成 Turn / 未解决 RepairTicket → open_tickets_or_turns
    8. 模板摘要与平台运行合同摘要无漂移 → runtime_contract_drift
    9. 来源 Attempt 为唯一 winning completed Attempt → attempt_not_winning
    10. BusinessTurn 累计预算未超限且无 pending 工作 → budget_exceeded
    """

    failures: list[str] = []
    if case_phase not in DELIVERABLE_PHASES:
        failures.append("case_not_deliverable_phase")
    if content_version != latest_version:
        failures.append("content_version_not_latest")
    if not hard_gate_passed:
        failures.append("hard_gate_not_passed")
    if not template_gate_passed:
        failures.append("template_gate_not_passed")
    if not review_artifact_exists:
        failures.append("review_artifact_missing")
    if not review_turn_completed:
        failures.append("review_turn_not_completed")
    if not review_session_is_cold:
        failures.append("review_session_not_cold")
    if not supervisor_refs_match:
        failures.append("supervisor_refs_mismatch")
    if not no_open_tickets:
        failures.append("open_tickets_or_turns")
    if not no_runtime_drift:
        failures.append("runtime_contract_drift")
    if not attempt_is_winning:
        failures.append("attempt_not_winning")
    if not budget_ok:
        failures.append("budget_exceeded")
    return (not failures, failures)
