"""Fail-closed ownership checks for the Windows portable server process."""

from __future__ import annotations

import hashlib
import json
import ntpath
import os
import secrets
import subprocess
import time
import webbrowser
from pathlib import Path
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psutil

from .runtime_env import RuntimeEnv


class StaleInstanceRecordError(RuntimeError):
    """The recorded PID no longer refers to a live process."""


def _normalized_process_path(value: str) -> str:
    """Normalize executable paths without weakening Windows path identity."""
    try:
        resolved = str(Path(value).resolve(strict=False))
    except (OSError, RuntimeError, ValueError):
        resolved = str(value)
    if os.name == "nt":
        return ntpath.normcase(ntpath.normpath(resolved))
    return os.path.normcase(os.path.normpath(resolved))


def _same_process_executable(recorded: str, actual: str) -> bool:
    try:
        if os.path.samefile(recorded, actual):
            return True
    except (OSError, ValueError):
        pass
    return _normalized_process_path(recorded) == _normalized_process_path(actual)


def _same_process_command(recorded: list[str], actual: list[str]) -> bool:
    if len(recorded) != len(actual) or not recorded or not actual:
        return False
    return _same_process_executable(recorded[0], actual[0]) and recorded[1:] == actual[1:]


class PortableController:
    def __init__(
        self,
        portable_root: str | Path,
        *,
        local_appdata: str | Path | None = None,
        config_path: str | Path | None = None,
        port: int = 8791,
        startup_timeout: float = 15.0,
        startup_poll_interval: float = 0.2,
    ) -> None:
        self.root = Path(portable_root).resolve()
        self.manifest_path = self.root / "RELEASE-MANIFEST.json"
        raw_local_appdata = local_appdata or os.environ.get("LOCALAPPDATA")
        if not raw_local_appdata:
            raise RuntimeError("LOCALAPPDATA 未设置")
        self.local_appdata = Path(raw_local_appdata).resolve()
        self.config_path = Path(config_path or self.root / "config" / "runtime.env")
        self.port = int(port)
        self.startup_timeout = float(startup_timeout)
        self.startup_poll_interval = float(startup_poll_interval)
        if self.startup_timeout <= 0 or self.startup_poll_interval < 0:
            raise ValueError("启动等待参数无效")
        self.run_dir = self.local_appdata / "PiSwimlaneLite" / "run"
        self.instance_path = self.run_dir / "instance.json"
        self.identity = self._load_identity()
        self.instance_id = self.identity["manifest_sha256"]
        self.health_url = f"http://127.0.0.1:{self.port}/api/health"
        self.ui_url = f"http://127.0.0.1:{self.port}/tasks"

    def _load_identity(self) -> dict[str, str]:
        try:
            raw = self.manifest_path.read_bytes()
            manifest = json.loads(raw)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            raise RuntimeError("发布 manifest 无效") from exc
        if (
            not isinstance(manifest, dict)
            or manifest.get("schema_version") != "pi-song-portable-release-v1"
            or not isinstance(manifest.get("git_commit"), str)
            or not manifest["git_commit"].strip()
            or not isinstance(manifest.get("release_version"), str)
            or not manifest["release_version"].strip()
        ):
            raise RuntimeError("发布 manifest 无效")
        return {
            "git_commit": manifest["git_commit"],
            "release_version": manifest["release_version"],
            "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        }

    def _read_record(self) -> dict[str, Any] | None:
        if not self.instance_path.exists():
            return None
        try:
            item = json.loads(self.instance_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            raise RuntimeError("实例记录无效") from exc
        if not isinstance(item, dict):
            raise RuntimeError("实例记录无效")
        return item

    def _process_for_record(self, record: Mapping[str, Any]) -> psutil.Process:
        try:
            pid = int(record["pid"])
            try:
                process = psutil.Process(pid)
            except (psutil.NoSuchProcess, psutil.ZombieProcess) as exc:
                raise StaleInstanceRecordError("实例记录已过期") from exc
            if abs(process.create_time() - float(record["create_time"])) > 0.001:
                raise RuntimeError("实例 PID 验证失败")
            recorded_exe = str(record["executable"])
            if not _same_process_executable(recorded_exe, process.exe()):
                raise RuntimeError("实例 PID 验证失败")
            recorded_command = record["command"]
            if (
                not isinstance(recorded_command, list)
                or not all(isinstance(part, str) for part in recorded_command)
                or not _same_process_command(recorded_command, process.cmdline())
            ):
                raise RuntimeError("实例 PID 验证失败")
        except (KeyError, TypeError, ValueError, psutil.Error, OSError) as exc:
            raise RuntimeError("实例 PID 验证失败") from exc
        if record.get("git_commit") != self.identity["git_commit"]:
            raise RuntimeError("实例发布版本验证失败")
        if record.get("release_version") != self.identity["release_version"]:
            raise RuntimeError("实例发布版本验证失败")
        if record.get("instance_id") != self.instance_id:
            raise RuntimeError("实例 identity 验证失败")
        if record.get("manifest_sha256", self.instance_id) != self.instance_id:
            raise RuntimeError("实例 manifest 验证失败")
        return process

    def _health(self) -> dict[str, Any] | None:
        try:
            with urlopen(self.health_url, timeout=2) as response:  # nosec B310: loopback constant
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise RuntimeError("端口响应不是本生产台 health") from exc
        except (URLError, OSError, TimeoutError):
            return None
        except (ValueError, UnicodeDecodeError) as exc:
            raise RuntimeError("端口响应不是本生产台 health") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("端口响应不是本生产台 health")
        return payload

    def _health_matches(self, health: Mapping[str, Any] | None) -> bool:
        return bool(
            health
            and health.get("ok") is True
            and health.get("app_id") == "pi-song-swimlane-lite"
            and health.get("portable") is True
            and health.get("release_version") == self.identity["release_version"]
            and health.get("instance_id") == self.instance_id
            and health.get("git_commit") == self.identity["git_commit"]
        )

    def _post(self, path: str, token: str) -> dict[str, Any]:
        request = Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=b"{}",
            method="POST",
            headers={"Content-Type": "application/json", "X-Pi-Instance-Token": token},
        )
        try:
            with urlopen(request, timeout=5) as response:  # nosec B310: loopback constant
                payload = json.loads(response.read().decode("utf-8"))
        except (URLError, OSError, TimeoutError, ValueError, UnicodeDecodeError) as exc:
            raise RuntimeError("实例控制请求失败") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("实例控制响应无效")
        return payload

    def _child_environment(self, config: RuntimeEnv, token: str) -> dict[str, str]:
        environment = config.child_environment(os.environ)
        runtime = self.root / "runtime"
        ordered_paths = [
            runtime / "python",
            runtime / "node",
            runtime / "pi" / "node_modules" / ".bin",
            runtime / "git" / "bin",
            runtime / "git" / "cmd",
        ]
        environment.update({
            "PATH": os.pathsep.join(str(path) for path in ordered_paths),
            "PI_PORTABLE_MODE": "1",
            "PI_CODING_AGENT_DIR": str(runtime / "pi"),
            "PI_SWIMLANE_DATA_DIR": str(self.local_appdata / "PiSwimlaneLite" / "data"),
            "PI_RELEASE_MANIFEST": str(self.manifest_path),
            "PI_INSTANCE_ID": self.instance_id,
            "PI_INSTANCE_TOKEN": token,
            "PI_SWIMLANE_PORT": str(self.port),
            "PI_SWIMLANE_HOST": "127.0.0.1",
        })
        return environment

    def _command(self) -> list[str]:
        executable = self.root / "runtime" / "python" / "python.exe"
        return [
            str(executable), "-m", "uvicorn", "app.server:app",
            "--host", "127.0.0.1", "--port", str(self.port),
        ]

    def _write_record(self, process: subprocess.Popen[Any], token: str, command: list[str]) -> None:
        verified = psutil.Process(process.pid)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "pid": process.pid,
            "create_time": verified.create_time(),
            "executable": str(Path(verified.exe()).resolve()),
            "command": command,
            "git_commit": self.identity["git_commit"],
            "release_version": self.identity["release_version"],
            "manifest_sha256": self.instance_id,
            "instance_id": self.instance_id,
            "instance_token": token,
            "health_url": self.health_url,
        }
        temporary = self.instance_path.with_suffix(".json.tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.instance_path)

    def _remove_record(self) -> None:
        self.instance_path.unlink(missing_ok=True)

    @staticmethod
    def _cleanup_child(process: subprocess.Popen[Any]) -> None:
        try:
            process.terminate()
        except (OSError, ProcessLookupError):
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except (OSError, ProcessLookupError):
                pass
            try:
                process.wait(timeout=5)
            except (OSError, ProcessLookupError, subprocess.TimeoutExpired):
                pass

    def _wait_for_startup_health(self, process: subprocess.Popen[Any]) -> None:
        def fail(message: str, cause: BaseException | None = None) -> None:
            self._remove_record()
            self._cleanup_child(process)
            if cause is None:
                raise RuntimeError(message)
            raise RuntimeError(message) from cause

        deadline = time.monotonic() + self.startup_timeout
        while True:
            if process.poll() is not None:
                fail("生产台子进程在 health 就绪前退出")
            try:
                health = self._health()
            except RuntimeError as exc:
                fail("端口已被非本生产台占用", exc)
            if health is not None:
                if self._health_matches(health):
                    return
                fail("端口已被 foreign 实例占用或 identity 不匹配")
            if time.monotonic() >= deadline:
                fail("生产台启动超时，health 未就绪")
            time.sleep(self.startup_poll_interval)

    def _open_browser(self) -> None:
        try:
            webbrowser.open(self.ui_url)
        except Exception:
            # Browser integration is best-effort only; a verified local runtime
            # is still a successful start.
            pass

    def start(self) -> dict[str, Any]:
        record = self._read_record()
        if record is not None:
            try:
                self._process_for_record(record)
            except StaleInstanceRecordError:
                # A crashed/closed server cannot be harmed by removing its
                # private record.  Continue through the normal port check so
                # a foreign listener is still rejected fail-closed.
                self._remove_record()
                record = None
            except RuntimeError:
                # A live process with mismatched identity must not be used to
                # take ownership of another process. The user must resolve it
                # explicitly through the original package instance.
                raise
            if record is not None and self._health_matches(self._health()):
                self._open_browser()
                return {"status": "reused", "health_url": self.health_url}
            if record is not None:
                raise RuntimeError("实例 identity 或端口不匹配")
        active = self._health()
        if active is not None:
            raise RuntimeError("端口已被非本实例占用")
        config = RuntimeEnv.load(self.config_path)
        token = secrets.token_urlsafe(32)
        executable = self.root / "runtime" / "python" / "python.exe"
        if not executable.is_file():
            raise RuntimeError("内置 Python 不存在")
        command = self._command()
        process = subprocess.Popen(
            command,
            cwd=str(self.root),
            env=self._child_environment(config, token),
            close_fds=True,
        )
        self._write_record(process, token, command)
        self._wait_for_startup_health(process)
        self._open_browser()
        return {"status": "started", "health_url": self.health_url}

    def stop(self) -> dict[str, Any]:
        record = self._read_record()
        if record is None:
            return {"status": "not_running"}
        try:
            process = self._process_for_record(record)
        except StaleInstanceRecordError:
            self._remove_record()
            return {"status": "not_running"}
        if not self._health_matches(self._health()):
            raise RuntimeError("实例 identity 或端口不匹配")
        token = record.get("instance_token")
        if not isinstance(token, str) or not token:
            raise RuntimeError("实例控制凭据无效")
        drained = self._post("/api/runtime/drain", token)
        running = drained.get("running_case_ids")
        if not isinstance(running, list):
            raise RuntimeError("实例控制响应无效")
        if running:
            self._post("/api/runtime/cancel-drain", token)
            return {"status": "drain_cancelled", "running_case_ids": running}
        # Revalidate every ownership field immediately before termination.
        try:
            process = self._process_for_record(record)
        except StaleInstanceRecordError:
            self._remove_record()
            return {"status": "not_running"}
        if not self._health_matches(self._health()):
            raise RuntimeError("实例 identity 或端口不匹配")
        process.terminate()
        try:
            process.wait(timeout=10)
        except psutil.TimeoutExpired as exc:
            raise RuntimeError("实例未能在安全期限内停止") from exc
        self.instance_path.unlink(missing_ok=True)
        return {"status": "stopped"}

    def configure(self, *, provider: str | None = None, model: str | None = None) -> RuntimeEnv:
        existing = RuntimeEnv.load_for_configuration(self.config_path) if self.config_path.exists() else None
        return RuntimeEnv.configure(
            self.config_path,
            provider=provider or (existing.provider if existing else "opencode"),
            model=model or (existing.model if existing else "deepseek-v4-flash"),
        )
