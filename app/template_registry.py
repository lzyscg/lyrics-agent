"""Startup discovery and fail-isolated registration of style templates."""

from __future__ import annotations

import json
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import ROLES
from .model_catalog import THINKING_LEVELS
from .template_schema import RestrictedTemplateSchema


TEMPLATE_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
VERSION_ID = re.compile(r"^v[1-9][0-9]*$")
MAX_FILES = 128
MAX_FILE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024


class TemplateRegistryError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class TemplateVersion:
    template_id: str
    version: str
    status: str
    version_dir: Path
    manifest: dict[str, Any]
    input_schema: RestrictedTemplateSchema
    attestation_path: Path | None
    skill_chain: tuple[dict[str, str], ...]
    acceptance: dict[str, Any] | None

    def public_runtime_summary(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "template_version": self.version,
            "status": self.status,
            "input_schema": self.input_schema.raw,
            "recommended_models": self.manifest["recommended_models"],
            "has_validator": self.manifest.get("validator") is not None,
            "template_sdk_version": self.manifest["template_sdk_version"],
            "skill_chain": [dict(item) for item in self.skill_chain],
            "acceptance": dict(self.acceptance) if self.acceptance else None,
        }


@dataclass(slots=True)
class TemplateRecord:
    template_id: str
    display_name: str
    description: str
    status: str
    default_version: str | None = None
    development_version: str | None = None
    versions: dict[str, TemplateVersion] = field(default_factory=dict)
    disabled_reason: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "display_name": self.display_name,
            "description": self.description,
            "status": self.status,
            "default_version": self.default_version,
            "development_version": self.development_version,
            "versions": [
                {
                    "version": item.version,
                    "status": item.status,
                    "input_schema": item.input_schema.raw,
                    "recommended_models": item.manifest["recommended_models"],
                }
                for item in sorted(self.versions.values(), key=lambda value: value.version)
            ],
            "disabled_reason": self.disabled_reason,
        }

    def development_summary(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "display_name": self.display_name,
            "description": self.description,
            "status": self.status,
            "development_version": self.development_version,
            "disabled_reason": self.disabled_reason,
            "versions": [
                {"version": item.version, "status": item.status}
                for item in sorted(self.versions.values(), key=lambda value: value.version)
            ],
        }


class TemplateRegistry:
    def __init__(self, templates_root: Path) -> None:
        self.templates_root = Path(templates_root)
        self.records: dict[str, TemplateRecord] = {}

    def scan(self) -> None:
        self.records = {}
        if not self.templates_root.exists():
            return
        for template_dir in sorted(self.templates_root.iterdir(), key=lambda item: item.name):
            if not template_dir.is_dir() or template_dir.name.startswith("."):
                continue
            try:
                record = self._load_template(template_dir)
            except Exception as exc:
                record = TemplateRecord(
                    template_id=template_dir.name,
                    display_name=template_dir.name,
                    description="",
                    status="disabled",
                    disabled_reason=str(exc),
                )
            self.records[record.template_id] = record

    def public_catalog(self, *, include_development: bool = False) -> list[dict[str, Any]]:
        records = sorted(self.records.values(), key=lambda item: item.template_id)
        if not include_development:
            records = [item for item in records if item.status == "active"]
            return [item.public() for item in records]
        return [
            item.public() if item.status == "active" else item.development_summary()
            for item in records
        ]

    def require_active(self, template_id: str, version: str | None = None) -> TemplateVersion:
        record = self.records.get(template_id)
        if record is None or record.status == "disabled":
            raise TemplateRegistryError(f"模板不可用：{template_id}")
        selected = version or record.default_version
        if not selected:
            raise TemplateRegistryError(f"模板没有 active 默认版本：{template_id}")
        template_version = record.versions.get(selected)
        if template_version is None or template_version.status != "active":
            raise TemplateRegistryError(f"模板版本未激活：{template_id}/{selected}")
        return template_version

    def require_development(
        self,
        template_id: str,
        version: str | None = None,
    ) -> TemplateVersion:
        record = self.records.get(template_id)
        if record is None or record.status == "disabled":
            raise TemplateRegistryError(f"模板不可用：{template_id}")
        selected = version or record.development_version
        if not selected:
            raise TemplateRegistryError(f"模板没有开发版本：{template_id}")
        template_version = record.versions.get(selected)
        if template_version is None:
            raise TemplateRegistryError(f"模板版本不存在：{template_id}/{selected}")
        return template_version

    def _load_template(self, template_dir: Path) -> TemplateRecord:
        template_id = template_dir.name
        if not TEMPLATE_ID.fullmatch(template_id):
            raise TemplateRegistryError("模板 ID 必须为小写 kebab-case")
        release = _read_json(template_dir / "template.json")
        if release.get("template_id") != template_id:
            raise TemplateRegistryError("template.json 与目录 ID 不一致")
        versions_raw = release.get("versions")
        if not isinstance(versions_raw, dict) or not versions_raw:
            raise TemplateRegistryError("模板版本列表不能为空")
        default_version = release.get("default_version")
        development_version = release.get("development_version")
        versions: dict[str, TemplateVersion] = {}
        for version, publication in versions_raw.items():
            if not isinstance(version, str) or not VERSION_ID.fullmatch(version):
                raise TemplateRegistryError(f"模板版本格式无效：{version}")
            if not isinstance(publication, dict) or publication.get("status") not in {
                "active",
                "draft",
            }:
                raise TemplateRegistryError(f"模板版本状态无效：{version}")
            versions[version] = self._load_version(
                template_dir,
                template_id,
                version,
                publication,
            )
        active_versions = [item.version for item in versions.values() if item.status == "active"]
        if default_version is not None:
            if default_version not in active_versions:
                raise TemplateRegistryError("default_version 必须引用 active 版本")
        elif active_versions:
            raise TemplateRegistryError("存在 active 版本时必须声明 default_version")
        if development_version is not None and development_version not in versions:
            raise TemplateRegistryError("development_version 不存在")
        status = "active" if default_version else "draft"
        return TemplateRecord(
            template_id=template_id,
            display_name=str(release.get("display_name") or template_id),
            description=str(release.get("description") or ""),
            status=status,
            default_version=default_version,
            development_version=development_version,
            versions=versions,
        )

    def _load_version(
        self,
        template_dir: Path,
        template_id: str,
        version: str,
        publication: dict[str, Any],
    ) -> TemplateVersion:
        version_dir = template_dir / "versions" / version
        _validate_runtime_tree(version_dir)
        manifest = _read_json(version_dir / "manifest.json")
        if (
            manifest.get("template_id") != template_id
            or manifest.get("template_version") != version
        ):
            raise TemplateRegistryError("manifest 与模板目录或版本不一致")
        input_schema_path = _safe_regular_file(
            version_dir,
            manifest.get("input_schema"),
            "输入 Schema 路径",
        )
        input_schema = RestrictedTemplateSchema.from_dict(_read_json(input_schema_path))
        skill_sources = manifest.get("skill_sources")
        skill_sources_path: Path | None = None
        if skill_sources is not None:
            skill_sources_path = _safe_regular_file(
                version_dir,
                skill_sources,
                "Skill 来源清单路径",
            )
        roles = manifest.get("roles")
        if not isinstance(roles, dict) or set(roles) != {"generator", "reviewer"}:
            raise TemplateRegistryError("模板必须且只能配置 generator/reviewer")
        for role in ("generator", "reviewer"):
            role_config = roles[role]
            if not isinstance(role_config, dict) or "prompt" not in role_config:
                raise TemplateRegistryError(f"{role} Skill/Prompt 配置无效")
            _safe_regular_file(version_dir, role_config["prompt"], f"{role} Prompt 路径")
            if "skill" in role_config:
                # v1 单 Skill 运行包
                _safe_regular_file(version_dir, role_config["skill"], f"{role} Skill 路径")
            elif (
                isinstance(role_config.get("skills"), list)
                and role_config["skills"]
                and all(isinstance(item, dict) for item in role_config["skills"])
            ):
                # v2 渐进式披露：每个 Skill 独立目录，逐项校验路径
                for item in role_config["skills"]:
                    _safe_regular_file(version_dir, item.get("path"), f"{role} Skill 路径")
            else:
                raise TemplateRegistryError(f"{role} Skill/Prompt 配置无效")
        validator = manifest.get("validator")
        if validator is not None:
            _safe_regular_file(version_dir, validator, "Validator 路径")
        recommended = manifest.get("recommended_models")
        if not isinstance(recommended, dict) or set(recommended) != set(ROLES):
            raise TemplateRegistryError("推荐模型必须包含三个 Agent")
        for role, item in recommended.items():
            if (
                not isinstance(item, dict)
                or set(item) != {"model", "thinking"}
                or "/" not in str(item["model"])
                or item["thinking"] not in THINKING_LEVELS
            ):
                raise TemplateRegistryError(f"{role} 推荐模型配置无效")
        if manifest.get("template_sdk_version") != "template-sdk-v1":
            raise TemplateRegistryError("模板 SDK 版本不兼容")
        attestation_path: Path | None = None
        skill_chain: tuple[dict[str, str], ...] = ()
        acceptance: dict[str, Any] | None = None
        if publication["status"] == "active":
            if skill_sources_path is None:
                raise TemplateRegistryError("active 版本缺少 Skill 来源清单")
            skill_sources_payload = _read_json(skill_sources_path)
            try:
                skill_chain = tuple(
                    {
                        "role": role,
                        "name": str(item["name"]),
                        "sha256": str(item["sha256"]),
                    }
                    for role in ("generator", "reviewer")
                    for item in skill_sources_payload.get(role, [])
                )
            except (KeyError, TypeError) as exc:
                raise TemplateRegistryError("Skill 来源清单格式无效") from exc
            relative = publication.get("attestation")
            if not isinstance(relative, str) or not relative:
                raise TemplateRegistryError("active 版本缺少 attestation")
            attestation_path = _safe_regular_file(template_dir, relative, "attestation 路径")
            attestation = _read_json(attestation_path)
            if (
                attestation.get("template_id") != template_id
                or attestation.get("template_version") != version
            ):
                raise TemplateRegistryError("attestation 与模板版本不一致")
            from .runtime_bundle import digest_tree

            template_digest = attestation.get("template_digest")
            if (
                not isinstance(template_digest, str)
                or len(template_digest) != 64
                or digest_tree(version_dir) != template_digest
            ):
                raise TemplateRegistryError("attestation 模板摘要与版本运行包不一致")
            evidence = attestation.get("evidence")
            if not isinstance(evidence, dict):
                evidence = {}
            acceptance = {
                "status": str(attestation["status"]),
                "template_digest": str(attestation["template_digest"]),
                "case_ids": sorted(
                    value
                    for key, value in evidence.items()
                    if key.endswith("_case_id") and isinstance(value, str)
                ),
                "note": "验收备注已记录" if evidence.get("note") else "",
            }
        return TemplateVersion(
            template_id=template_id,
            version=version,
            status=publication["status"],
            version_dir=version_dir.resolve(),
            manifest=manifest,
            input_schema=input_schema,
            attestation_path=attestation_path,
            skill_chain=skill_chain,
            acceptance=acceptance,
        )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        raise TemplateRegistryError(f"找不到普通 JSON 文件：{path.name}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise TemplateRegistryError(f"JSON 文件过大：{path.name}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TemplateRegistryError(f"JSON 文件无效：{path.name}") from exc
    if not isinstance(value, dict):
        raise TemplateRegistryError(f"JSON 根必须为 object：{path.name}")
    return value


def _safe_regular_file(root: Path, raw_relative: Any, label: str) -> Path:
    if not isinstance(raw_relative, str) or not raw_relative:
        raise TemplateRegistryError(f"{label}为空")
    relative = Path(raw_relative)
    if relative.is_absolute():
        raise TemplateRegistryError(f"{label}不得为绝对路径")
    root_resolved = root.resolve()
    candidate = root / relative
    try:
        resolved = candidate.resolve(strict=True)
    except OSError as exc:
        raise TemplateRegistryError(f"{label}不存在或路径非法") from exc
    if not resolved.is_relative_to(root_resolved):
        raise TemplateRegistryError(f"{label}逃逸版本路径")
    info = candidate.lstat()
    if candidate.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise TemplateRegistryError(f"{label}必须为无链接普通文件")
    if info.st_size > MAX_FILE_BYTES:
        raise TemplateRegistryError(f"{label}文件过大")
    return resolved


def _validate_runtime_tree(version_dir: Path) -> None:
    if not version_dir.is_dir() or version_dir.is_symlink():
        raise TemplateRegistryError("版本目录不存在或不是普通目录")
    count = 0
    total = 0
    for path in version_dir.rglob("*"):
        info = path.lstat()
        if path.is_symlink():
            raise TemplateRegistryError("版本目录包含符号链接")
        if path.is_dir():
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise TemplateRegistryError("版本目录包含链接或特殊文件")
        count += 1
        total += info.st_size
        if count > MAX_FILES or info.st_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise TemplateRegistryError("版本运行包超过文件数量或字节上限")
