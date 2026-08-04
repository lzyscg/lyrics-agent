"""Durable lightweight index with Case directories as recovery truth."""

from __future__ import annotations

import json
import logging
import os
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .file_lock import exclusive_file_lock

logger = logging.getLogger(__name__)


class CaseIndex:
    def __init__(self, cases_root: Path) -> None:
        self.cases_root = Path(cases_root)
        self.cases_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.cases_root / "case-index.json"
        self.lock_path = self.cases_root / ".case-index.lock"
        self.records = self._load()

    def reconcile(self) -> list[dict[str, Any]]:
        rebuilt: dict[str, dict[str, Any]] = {}
        for case_dir in sorted(self.cases_root.glob("case-*")):
            if not case_dir.is_dir() or case_dir.is_symlink():
                continue
            rebuilt[case_dir.name] = self._record_from_case(case_dir)
        self.records = rebuilt
        self._write()
        return self.list_records()

    def upsert(self, record: dict[str, Any]) -> None:
        case_id = record.get("case_id")
        if not isinstance(case_id, str) or not case_id.startswith("case-"):
            raise ValueError("Case index 记录缺少合法 case_id")
        current = self.records.get(case_id, {})
        self.records[case_id] = {**current, **record}
        self._write()

    def list_records(self) -> list[dict[str, Any]]:
        return [
            dict(self.records[case_id])
            for case_id in sorted(self.records, reverse=True)
        ]

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict) or raw.get("schema_version") != "case-index-v1":
            return {}
        records = raw.get("records")
        if not isinstance(records, list):
            return {}
        result: dict[str, dict[str, Any]] = {}
        for item in records:
            if (
                isinstance(item, dict)
                and isinstance(item.get("case_id"), str)
                and item["case_id"].startswith("case-")
            ):
                result[item["case_id"]] = dict(item)
        return result

    def _record_from_case(self, case_dir: Path) -> dict[str, Any]:
        try:
            metadata = _read_object(case_dir / "input.json")
            if metadata.get("case_id") != case_dir.name:
                raise ValueError("case_id 与目录不一致")
            snapshot_path = case_dir / "case.snapshot.json"
            snapshot = _read_object(snapshot_path)
            creation_schema = metadata.get("creation_schema_version")
            case_kind = (
                metadata.get("case_kind")
                if creation_schema
                else "historical_legacy"
            )
            status = str(snapshot.get("status") or "failed")
            input_data = metadata.get("input") or {}
            template_id = snapshot.get("template_id") or metadata.get("template_id")
            template_version = snapshot.get("template_version") or metadata.get("template_version")
            return {
                "case_id": case_dir.name,
                "case_kind": case_kind,
                "creation_schema_version": creation_schema,
                "status": status,
                "phase": str(snapshot.get("phase") or status),
                "content_version": int(snapshot.get("content_version") or 0),
                "task_title": snapshot.get("task_title")
                or input_data.get("golden_line")
                or "未命名歌词任务",
                "template_id": template_id,
                "template_version": template_version,
                "task_style": (
                    snapshot.get("task_style")
                    or input_data.get("style")
                    or (
                        f"{template_id}/{template_version}"
                        if template_id and template_version
                        else "未指定风格"
                    )
                ),
                "repair_count": int(snapshot.get("repair_count") or 0),
                "max_repairs": int(snapshot.get("max_repairs") or metadata.get("max_repairs") or 0),
                "turn_count": int(snapshot.get("turn_count") or 0),
                "current_role": snapshot.get("current_role"),
                "blocking_code": (
                    (snapshot.get("blocking") or {}).get("code")
                    if isinstance(snapshot.get("blocking"), dict)
                    else None
                ),
                "updated_at": snapshot.get("updated_at") or datetime.fromtimestamp(
                    snapshot_path.stat().st_mtime,
                    tz=timezone.utc,
                ).isoformat(),
                "load_error_code": None,
                "load_error": None,
            }
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            code, reason = _safe_load_error(exc, case_dir)
            logger.info(
                "Case recovery quarantined %s (%s)",
                case_dir.name,
                code,
                exc_info=exc,
            )
            return {
                "case_id": case_dir.name,
                "case_kind": "invalid",
                "creation_schema_version": None,
                "status": "quarantined",
                "phase": "quarantined",
                "content_version": 0,
                "task_title": "损坏的 Case",
                "template_id": None,
                "template_version": None,
                "task_style": "未指定风格",
                "repair_count": 0,
                "max_repairs": 0,
                "turn_count": 0,
                "current_role": None,
                "blocking_code": "case_metadata_invalid",
                "updated_at": _filesystem_updated_at(case_dir),
                "load_error_code": code,
                "load_error": reason,
            }

    def _write(self) -> None:
        payload = {
            "schema_version": "case-index-v1",
            "records": self.list_records(),
        }
        encoded = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with self._lock():
            temp = self.cases_root / f".case-index.tmp-{secrets.token_hex(4)}"
            descriptor = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                view = memoryview(encoded)
                while view:
                    written = os.write(descriptor, view)
                    view = view[written:]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.replace(temp, self.path)
            _fsync_directory(self.cases_root)

    @contextmanager
    def _lock(self) -> Iterator[None]:
        with exclusive_file_lock(self.lock_path):
            yield


def _read_object(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name} 根必须为 object")
    return raw


def _safe_load_error(exc: Exception, case_dir: Path) -> tuple[str, str]:
    if isinstance(exc, FileNotFoundError):
        input_path = case_dir / "input.json"
        if not input_path.exists():
            return (
                "case_input_missing",
                "Case 输入元数据缺失，已隔离并等待人工检查",
            )
        return (
            "case_snapshot_missing",
            "Case 快照缺失，已隔离并等待人工检查",
        )
    if isinstance(exc, json.JSONDecodeError):
        return ("case_json_invalid", "Case 持久化数据格式损坏，已隔离并等待人工检查")
    if isinstance(exc, UnicodeDecodeError):
        return ("case_text_invalid", "Case 持久化文本无法读取，已隔离并等待人工检查")
    if isinstance(exc, (TypeError, ValueError)):
        return ("case_metadata_invalid", "Case 元数据不符合恢复合同，已隔离并等待人工检查")
    return ("case_storage_unavailable", "Case 持久化数据暂时无法读取，已隔离并等待人工检查")


def _filesystem_updated_at(path: Path) -> str | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()
    except OSError:
        return None


def _fsync_directory(path: Path) -> None:
    if os.name == "nt":
        return
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
