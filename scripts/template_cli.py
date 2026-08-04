#!/usr/bin/env python3
"""Offline template development and inspection CLI."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
from pathlib import Path


LITE_ROOT = Path(__file__).resolve().parents[1]
if str(LITE_ROOT) not in sys.path:
    sys.path.insert(0, str(LITE_ROOT))

from app.template_registry import TemplateRegistry  # noqa: E402
from app.orchestrator import CaseManager  # noqa: E402
from app.runtime_bundle import digest_tree, verify_bundle  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Pi Swimlane Lite 模板开发工具")
    subparsers = parser.add_subparsers(dest="command", required=True)
    scan = subparsers.add_parser("scan", help="扫描并校验全部模板")
    scan.add_argument("--templates-root", type=Path, default=LITE_ROOT / "templates")
    scan.add_argument("--json", action="store_true", dest="as_json")
    evaluate = subparsers.add_parser(
        "evaluate",
        help="用真实 Pi 运行不可交付的模板验收 Case",
    )
    evaluate.add_argument("template_id")
    evaluate.add_argument("--version")
    evaluate.add_argument("--input-file", type=Path, required=True)
    evaluate.add_argument(
        "--templates-root",
        type=Path,
        default=LITE_ROOT / "templates",
    )
    evaluate.add_argument(
        "--evaluations-root",
        type=Path,
        default=LITE_ROOT / ".runtime" / "template-evaluations",
    )
    activate = subparsers.add_parser(
        "activate",
        help="从 evaluation_complete Case 重算事实并激活模板版本",
    )
    activate.add_argument("template_id")
    activate.add_argument("--version", required=True)
    activate.add_argument("--evaluation-case-dir", type=Path, required=True)
    activate.add_argument(
        "--templates-root",
        type=Path,
        default=LITE_ROOT / "templates",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "evaluate":
        return asyncio.run(_evaluate(args))
    if args.command == "activate":
        return _activate(args)
    if args.command != "scan":
        raise AssertionError("未知命令")
    registry = TemplateRegistry(args.templates_root)
    registry.scan()
    templates = registry.public_catalog(include_development=True)
    if args.as_json:
        print(json.dumps({"templates": templates}, ensure_ascii=False, indent=2))
    else:
        for item in templates:
            reason = f" — {item['disabled_reason']}" if item["disabled_reason"] else ""
            print(f"{item['template_id']}: {item['status']}{reason}")
    return 0


async def _evaluate(args: argparse.Namespace) -> int:
    try:
        raw = json.loads(args.input_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"验收输入 JSON 不可用：{exc}") from exc
    if not isinstance(raw, dict):
        raise SystemExit("验收输入 JSON 根必须为 object")
    inputs = raw.get("inputs", raw)
    payload = {
        "template_id": args.template_id,
        "template_version": args.version,
        "inputs": inputs,
        "max_repairs": raw.get("max_repairs", 3),
    }
    if "agent_config" in raw:
        payload["agent_config"] = raw["agent_config"]
    manager = CaseManager(
        str(args.evaluations_root),
        templates_root=args.templates_root,
    )
    await manager.recover_orphans()
    case = await manager.create_template_evaluation_case(payload)
    assert case.task is not None
    await case.task
    result = {
        "case_dir": str(case.case_dir),
        "state": case.public_state(),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if case.status.value == "evaluation_complete" else 2


def _activate(args: argparse.Namespace) -> int:
    template_dir = args.templates_root / args.template_id
    version_dir = template_dir / "versions" / args.version
    case_dir = args.evaluation_case_dir.resolve()
    metadata = _read_object(case_dir / "input.json")
    snapshot = _read_object(case_dir / "case.snapshot.json")
    if (
        metadata.get("case_kind") != "template_evaluation"
        or metadata.get("template_id") != args.template_id
        or metadata.get("template_version") != args.version
        or snapshot.get("status") != "evaluation_complete"
        or not snapshot.get("final_lyric")
        or not (snapshot.get("hard_validation") or {}).get("pass")
        or not (snapshot.get("template_gate") or {}).get("pass")
        or (snapshot.get("review") or {}).get("decision") != "APPROVE"
        or (snapshot.get("review") or {}).get("scope") != "NONE"
    ):
        raise SystemExit("验收 Case 未满足联合生产谓词，拒绝激活")
    current_digest = digest_tree(version_dir)
    if (
        metadata.get("template_digest") != current_digest
        or not verify_bundle(case_dir / "runtime_bundle", current_digest)
    ):
        raise SystemExit("验收 Case 快照与待激活模板摘要不一致")
    journal_lines = [
        json.loads(line)
        for line in (case_dir / "journal.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    completed_roles = {
        event.get("payload", {}).get("role")
        for event in journal_lines
        if event.get("event_type") == "message_completed"
    }
    if completed_roles != {"supervisor", "generator", "reviewer"}:
        raise SystemExit("验收 Case 缺少三个 Agent 的 completed 证据")
    attestation = {
        "template_id": args.template_id,
        "template_version": args.version,
        "template_digest": current_digest,
        "status": "active",
        "evidence": {
            "evaluation_case_id": metadata["case_id"],
            "platform_runtime_contract_digest": metadata.get(
                "platform_runtime_contract_digest"
            ),
            "final_content_version": snapshot.get("content_version"),
            "review_session_id": (snapshot.get("session_ids") or {}).get("reviewer"),
        },
    }
    release = _read_object(template_dir / "template.json")
    release["versions"][args.version] = {
        "status": "active",
        "attestation": f"acceptance/{args.version}/attestation.json",
    }
    release["default_version"] = args.version
    _atomic_write_json(
        template_dir / "acceptance" / args.version / "attestation.json",
        attestation,
    )
    _atomic_write_json(template_dir / "template.json", release)
    print(json.dumps(attestation, ensure_ascii=False, indent=2))
    return 0


def _read_object(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"文件不可用：{path}") from exc
    if not isinstance(raw, dict):
        raise SystemExit(f"JSON 根必须为 object：{path}")
    return raw


def _atomic_write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temporary = path.parent / f".{path.name}.tmp-{secrets.token_hex(4)}"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(encoded)
        while view:
            view = view[os.write(descriptor, view) :]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    os.replace(temporary, path)
    parent = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


if __name__ == "__main__":
    raise SystemExit(main())
