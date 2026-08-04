"""Fault-isolated execution and validation of trusted template gates."""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import resource as _resource
except ModuleNotFoundError:  # pragma: no cover - exercised on Windows
    _resource = None


CHECK_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class TemplateGateFault(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _OutputLimitExceeded(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class TemplateGateOutcome:
    passed: bool
    checks: tuple[dict[str, Any], ...]
    affected_lines: tuple[int, ...]
    scope: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "pass": self.passed,
            "checks": [dict(item) for item in self.checks],
            "affected_lines": list(self.affected_lines),
            "scope": self.scope,
        }


class TemplateGateRunner:
    def __init__(
        self,
        *,
        timeout_seconds: float = 10,
        cpu_seconds: int = 5,
        memory_bytes: int = 256 * 1024 * 1024,
        process_limit: int = 8,
        output_limit_bytes: int = 1024 * 1024,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.cpu_seconds = cpu_seconds
        self.memory_bytes = memory_bytes
        self.process_limit = process_limit
        self.output_limit_bytes = output_limit_bytes

    async def run(self, validator_path: Path, payload: dict[str, Any]) -> TemplateGateOutcome:
        validator = Path(validator_path)
        if not validator.is_file() or validator.is_symlink():
            raise TemplateGateFault("template_gate_invalid_entrypoint", "Validator 入口无效")
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        with tempfile.TemporaryDirectory(prefix="pi-template-gate-") as working:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                str(validator.resolve()),
                cwd=working,
                env={
                    "LANG": "C.UTF-8",
                    "LC_CTYPE": "UTF-8",
                    "PATH": os.defpath,
                    "PYTHONIOENCODING": "utf-8",
                },
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **_subprocess_options(self._limit_child),
            )
            assert process.stdin is not None
            process.stdin.write(encoded)
            await process.stdin.drain()
            process.stdin.close()
            try:
                stdout, stderr, return_code = await asyncio.wait_for(
                    self._collect(process),
                    timeout=self.timeout_seconds,
                )
            except TimeoutError as exc:
                await _kill_process_group(process)
                raise TemplateGateFault(
                    "template_gate_timeout",
                    "模板门禁执行超时",
                ) from exc
            except _OutputLimitExceeded as exc:
                await _kill_process_group(process)
                raise TemplateGateFault(
                    "template_gate_output_limit",
                    "模板门禁输出超过上限",
                ) from exc
        if return_code != 0:
            summary = stderr.decode("utf-8", errors="replace")[:1000]
            raise TemplateGateFault(
                "template_gate_crash",
                f"模板门禁异常退出：{summary or return_code}",
            )
        try:
            raw = json.loads(stdout)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TemplateGateFault(
                "template_gate_invalid_output",
                "模板门禁未返回合法 JSON",
            ) from exc
        return _validate_outcome(raw)

    async def _collect(
        self,
        process: asyncio.subprocess.Process,
    ) -> tuple[bytes, bytes, int]:
        assert process.stdout is not None and process.stderr is not None
        stdout_task = asyncio.create_task(
            _read_capped(process.stdout, self.output_limit_bytes)
        )
        stderr_task = asyncio.create_task(
            _read_capped(process.stderr, self.output_limit_bytes)
        )
        wait_task = asyncio.create_task(process.wait())
        tasks = (stdout_task, stderr_task, wait_task)
        try:
            stdout, stderr, return_code = await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        return stdout, stderr, return_code

    def _limit_child(self) -> None:
        if _resource is None:
            # Windows has no resource module.  The parent still enforces the
            # wall-clock and output caps, while OS-specific rlimits remain a
            # POSIX-only hardening layer.
            return
        limits = (
            (_resource.RLIMIT_CPU, (self.cpu_seconds, self.cpu_seconds)),
            (_resource.RLIMIT_AS, (self.memory_bytes, self.memory_bytes)),
            (_resource.RLIMIT_NPROC, (self.process_limit, self.process_limit)),
            (
                _resource.RLIMIT_FSIZE,
                (self.output_limit_bytes, self.output_limit_bytes),
            ),
        )
        for kind, value in limits:
            try:
                _resource.setrlimit(kind, value)
            except (OSError, ValueError):
                continue


def _subprocess_options(limit_child: Any) -> dict[str, Any]:
    """Return only subprocess options supported by the current platform."""
    if os.name == "nt":
        # ``preexec_fn`` and POSIX process groups do not exist on Windows.
        # Parent-side timeout/output caps remain active for the validator.
        creation_flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return {"creationflags": creation_flags} if creation_flags else {}
    return {"start_new_session": True, "preexec_fn": limit_child}


async def _read_capped(
    reader: asyncio.StreamReader,
    limit: int,
) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await reader.read(min(65536, limit + 1))
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        size += len(chunk)
        if size > limit:
            raise _OutputLimitExceeded


async def _kill_process_group(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        if os.name == "nt":
            try:
                process.kill()
            except ProcessLookupError:
                pass
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    await process.wait()


def _validate_outcome(raw: Any) -> TemplateGateOutcome:
    if not isinstance(raw, dict):
        raise TemplateGateFault("template_gate_invalid_output", "门禁输出根必须为 object")
    checks = raw.get("checks")
    if not isinstance(checks, list) or not checks:
        raise TemplateGateFault("template_gate_invalid_output", "门禁 checks 不得为空")
    if len(checks) > 64:
        raise TemplateGateFault("template_gate_invalid_output", "门禁 checks 超过上限")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for check in checks:
        normalized.append(_validate_check(check, seen))
    passed = all(item["passed"] for item in normalized)
    if "pass" in raw and (type(raw["pass"]) is not bool or raw["pass"] is not passed):
        raise TemplateGateFault("template_gate_invalid_output", "门禁 pass 与 checks 冲突")
    failed = [item for item in normalized if not item["passed"]]
    scope = (
        "structural"
        if any(item["scope"] == "structural" for item in failed)
        else "local"
        if failed
        else "none"
    )
    affected = (
        tuple(range(1, 17))
        if scope == "structural"
        else tuple(
            sorted(
                {
                    line
                    for item in failed
                    for line in item["affected_lines"]
                }
            )
        )
    )
    return TemplateGateOutcome(
        passed=passed,
        checks=tuple(normalized),
        affected_lines=affected,
        scope=scope,
    )


def _validate_check(raw: Any, seen: set[str]) -> dict[str, Any]:
    expected = {"id", "passed", "evidence", "affected_lines", "scope"}
    if not isinstance(raw, dict) or set(raw) != expected:
        raise TemplateGateFault("template_gate_invalid_output", "门禁检查项字段无效")
    check_id = raw["id"]
    if not isinstance(check_id, str) or not CHECK_ID.fullmatch(check_id) or check_id in seen:
        raise TemplateGateFault("template_gate_invalid_output", "门禁检查项 ID 无效或重复")
    seen.add(check_id)
    if type(raw["passed"]) is not bool:
        raise TemplateGateFault("template_gate_invalid_output", "门禁 passed 必须为 bool")
    evidence = raw["evidence"]
    if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 4000:
        raise TemplateGateFault("template_gate_invalid_output", "门禁 evidence 无效")
    lines = raw["affected_lines"]
    if (
        not isinstance(lines, list)
        or any(type(line) is not int or not 1 <= line <= 16 for line in lines)
        or lines != sorted(set(lines))
    ):
        raise TemplateGateFault("template_gate_invalid_output", "门禁问题行号无效")
    scope = raw["scope"]
    if scope not in {"local", "structural"}:
        raise TemplateGateFault("template_gate_invalid_output", "门禁返修范围无效")
    if raw["passed"] and lines:
        raise TemplateGateFault("template_gate_invalid_output", "通过项不得声明问题行")
    if not raw["passed"] and scope == "local" and not lines:
        raise TemplateGateFault("template_gate_invalid_output", "局部失败必须声明问题行")
    if not raw["passed"] and scope == "structural":
        lines = list(range(1, 17))
    return {
        "id": check_id,
        "passed": raw["passed"],
        "evidence": evidence.strip(),
        "affected_lines": lines,
        "scope": scope,
    }
