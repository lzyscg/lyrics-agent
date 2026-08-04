"""Validated, public-safe model selection for the portable distribution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .config import ROLES, RoleProfile


@dataclass(frozen=True, slots=True)
class PortableModelOverride:
    provider: str
    model: str
    key_configured: bool

    @property
    def model_id(self) -> str:
        return f"{self.provider}/{self.model}"

    @classmethod
    def from_environ(
        cls,
        environ: Mapping[str, object],
    ) -> PortableModelOverride | None:
        portable = str(environ.get("PI_PORTABLE_MODE", "")).strip()
        provider = str(environ.get("PI_PROVIDER", "")).strip()
        raw_model = str(environ.get("PI_MODEL", ""))
        model = raw_model.strip()
        key = str(environ.get("OPENCODE_API_KEY", "")).strip()
        if not portable and not provider and not model and not key:
            return None
        if portable != "1":
            raise RuntimeError("便携模式标识无效")
        if provider != "opencode":
            raise RuntimeError("便携包只允许 OpenCode 供应商")
        if (
            not model
            or "/" in model
            or any(ord(ch) <= 0x1F or 0x7F <= ord(ch) <= 0x9F for ch in raw_model)
        ):
            raise RuntimeError("便携包模型配置无效")
        if not key:
            raise RuntimeError("便携包 API Key 未配置")
        return cls(provider=provider, model=model, key_configured=True)

    def selection(self, base_roles: Mapping[str, RoleProfile]) -> dict[str, dict[str, str]]:
        return {
            role: {
                "model": self.model_id,
                "thinking": base_roles[role].thinking,
            }
            for role in ROLES
        }

    def public(self) -> dict[str, object]:
        return {
            "enabled": True,
            "provider": self.provider,
            "model": self.model,
            "model_id": self.model_id,
            "key_configured": self.key_configured,
        }
