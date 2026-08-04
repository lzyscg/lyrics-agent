"""Strict, non-evaluating portable runtime configuration."""

from __future__ import annotations

import getpass
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping


_ALLOWED = ("PI_PROVIDER", "PI_MODEL", "PI_API_KEY")
_SHELL_METACHARACTERS = set("&|<>^%`$;#")


def _validate_value(name: str, value: str) -> str:
    if not value or value != value.strip():
        raise RuntimeError(f"{name} 配置无效")
    if any(ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F for char in value):
        raise RuntimeError(f"{name} 配置无效")
    if any(char.isspace() for char in value):
        raise RuntimeError(f"{name} 配置无效")
    if any(char in _SHELL_METACHARACTERS for char in value):
        raise RuntimeError(f"{name} 配置无效")
    return value


@dataclass(frozen=True, slots=True)
class RuntimeEnv:
    provider: str
    model: str
    api_key: str

    @classmethod
    def load(cls, path: str | Path) -> "RuntimeEnv":
        return cls._load(path, allow_blank_api_key=False)

    @classmethod
    def load_for_configuration(cls, path: str | Path) -> "RuntimeEnv":
        """Read a base package config without making it runnable.

        This narrow mode accepts only an exactly empty PI_API_KEY.  It exists
        solely so configure() can turn the no-Key base archive into a local
        configured archive; start() continues to use load() and fails closed.
        """
        return cls._load(path, allow_blank_api_key=True)

    @classmethod
    def _load(cls, path: str | Path, *, allow_blank_api_key: bool) -> "RuntimeEnv":
        try:
            raw = Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise RuntimeError("便携配置无法读取") from exc
        values: dict[str, str] = {}
        for line in raw.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "=" not in line:
                raise RuntimeError("便携配置格式无效")
            key, value = line.split("=", 1)
            if key not in _ALLOWED or key != key.strip() or key in values:
                raise RuntimeError("便携配置字段无效")
            if key == "PI_API_KEY" and allow_blank_api_key and value == "":
                values[key] = value
            else:
                values[key] = _validate_value(key, value)
        if set(values) != set(_ALLOWED):
            raise RuntimeError("便携配置不完整")
        if values["PI_PROVIDER"] != "opencode":
            raise RuntimeError("便携配置供应商无效")
        if "/" in values["PI_MODEL"]:
            raise RuntimeError("PI_MODEL 配置无效")
        return cls(values["PI_PROVIDER"], values["PI_MODEL"], values["PI_API_KEY"])

    def child_environment(self, base: Mapping[str, str] | None = None) -> dict[str, str]:
        environ = dict(base or {})
        environ.pop("PI_API_KEY", None)
        environ.update({
            "PI_PROVIDER": self.provider,
            "PI_MODEL": self.model,
            "OPENCODE_API_KEY": self.api_key,
        })
        return environ

    @classmethod
    def configure(
        cls,
        path: str | Path,
        *,
        provider: str,
        model: str,
    ) -> "RuntimeEnv":
        target = Path(path)
        existing = cls.load_for_configuration(target) if target.exists() else None
        entered_key = getpass.getpass("OpenCode API Key（留空保留现有值）: ")
        key = entered_key if entered_key else (existing.api_key if existing else "")
        candidate = cls(provider, model, key)
        _validate_value("PI_PROVIDER", candidate.provider)
        _validate_value("PI_MODEL", candidate.model)
        _validate_value("PI_API_KEY", candidate.api_key)
        if candidate.provider != "opencode" or "/" in candidate.model:
            raise RuntimeError("便携配置无效")
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise RuntimeError("LOCALAPPDATA 未设置")
        backup_dir = Path(local) / "PiSwimlaneLite" / "config-backup"
        backup_dir.mkdir(parents=True, exist_ok=True)
        if target.exists():
            backup = backup_dir / f"portable-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.env"
            _atomic_write(backup, target.read_bytes())
        content = (
            f"PI_PROVIDER={candidate.provider}\n"
            f"PI_MODEL={candidate.model}\n"
            f"PI_API_KEY={candidate.api_key}\n"
        ).encode("utf-8")
        _atomic_write(target, content)
        return candidate


def _atomic_write(target: Path, content: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        try:
            target.chmod(0o600)
            directory = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            # Windows does not support opening directories this way; replace was
            # still atomic and the file itself was flushed above.
            pass
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
