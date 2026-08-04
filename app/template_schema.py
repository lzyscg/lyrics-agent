"""Restricted template input schema and canonical normalization."""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from typing import Any


MAX_SCHEMA_BYTES = 64 * 1024
MAX_INPUT_BYTES = 512 * 1024
MAX_PROPERTIES = 16
MAX_SCHEMA_DEPTH = 3

ROOT_KEYS = {
    "$schema",
    "type",
    "additionalProperties",
    "properties",
    "required",
    "title",
    "description",
}
STRING_KEYS = {"type", "title", "description", "default", "minLength", "maxLength"}
ARRAY_KEYS = {"type", "title", "description", "default", "minItems", "maxItems", "items"}
FORBIDDEN_KEYS = {
    "$ref",
    "$defs",
    "pattern",
    "format",
    "allOf",
    "anyOf",
    "oneOf",
    "not",
    "if",
    "then",
    "else",
    "dependentSchemas",
    "unevaluatedProperties",
}


class TemplateSchemaError(ValueError):
    """The template-owned schema is outside the platform subset."""


class TemplateInputError(ValueError):
    """Case input does not satisfy the selected template schema."""


@dataclass(frozen=True, slots=True)
class NormalizedTemplateInputs:
    schema_values: dict[str, Any]
    golden_line: str | None

    def runtime_values(self) -> dict[str, Any]:
        return {**self.schema_values, "golden_line": self.golden_line}


@dataclass(frozen=True, slots=True)
class RestrictedTemplateSchema:
    raw: dict[str, Any]
    properties: dict[str, dict[str, Any]]
    required: frozenset[str]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RestrictedTemplateSchema":
        if not isinstance(raw, dict):
            raise TemplateSchemaError("输入 Schema 根必须为 object")
        try:
            encoded = json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise TemplateSchemaError("输入 Schema 不是合法 JSON") from exc
        if len(encoded) > MAX_SCHEMA_BYTES:
            raise TemplateSchemaError("输入 Schema 超过 64 KiB")
        _reject_forbidden(raw)
        unknown_root = set(raw) - ROOT_KEYS
        if unknown_root:
            raise TemplateSchemaError(f"输入 Schema 根字段不允许：{sorted(unknown_root)}")
        if raw.get("type") != "object" or raw.get("additionalProperties") is not False:
            raise TemplateSchemaError("输入 Schema 必须是 additionalProperties=false 的 object")
        properties = raw.get("properties")
        if not isinstance(properties, dict) or not properties:
            raise TemplateSchemaError("输入 Schema properties 不能为空")
        if len(properties) > MAX_PROPERTIES:
            raise TemplateSchemaError("输入 Schema 字段超过 16 个")
        required_raw = raw.get("required", [])
        if (
            not isinstance(required_raw, list)
            or any(not isinstance(item, str) or not item for item in required_raw)
            or len(set(required_raw)) != len(required_raw)
        ):
            raise TemplateSchemaError("输入 Schema required 无效")
        if not set(required_raw) <= set(properties):
            raise TemplateSchemaError("required 引用了未声明字段")
        for name, field_schema in properties.items():
            if not isinstance(name, str) or not name:
                raise TemplateSchemaError("输入字段名不能为空")
            _validate_field_schema(name, field_schema)
        if _schema_depth(raw) > MAX_SCHEMA_DEPTH:
            raise TemplateSchemaError("输入 Schema 嵌套超过 3 层")
        return cls(
            raw=json.loads(json.dumps(raw, ensure_ascii=False)),
            properties=properties,
            required=frozenset(required_raw),
        )

    def normalize(self, values: dict[str, Any]) -> NormalizedTemplateInputs:
        if not isinstance(values, dict):
            raise TemplateInputError("模板输入必须为 JSON object")
        try:
            encoded = json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise TemplateInputError("模板输入不是合法 JSON") from exc
        if len(encoded) > MAX_INPUT_BYTES:
            raise TemplateInputError("模板输入超过 512 KiB")
        self._validate_values(values)
        normalized: dict[str, Any] = {}
        for name, value in values.items():
            kind = self.properties[name]["type"]
            if kind == "string":
                text = unicodedata.normalize("NFC", value).strip()
                if name == "golden_line" and not text:
                    continue
                normalized[name] = text
            else:
                items: list[str] = []
                seen: set[str] = set()
                for item in value:
                    text = unicodedata.normalize("NFC", item).strip()
                    if not text or text in seen:
                        continue
                    seen.add(text)
                    items.append(text)
                normalized[name] = items
        self._validate_values(normalized)
        return NormalizedTemplateInputs(
            schema_values=normalized,
            golden_line=normalized.get("golden_line"),
        )

    def _validate_values(self, values: dict[str, Any]) -> None:
        unknown = set(values) - set(self.properties)
        if unknown:
            raise TemplateInputError(f"模板输入包含未声明字段：{sorted(unknown)}")
        missing = self.required - set(values)
        if missing:
            raise TemplateInputError(f"模板输入缺少必填字段：{sorted(missing)}")
        for name, value in values.items():
            schema = self.properties[name]
            if schema["type"] == "string":
                if not isinstance(value, str):
                    raise TemplateInputError(f"{name} 必须为 string")
                _validate_length(name, len(value), schema, "Length")
                continue
            if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
                raise TemplateInputError(f"{name} 必须为 string array")
            _validate_length(name, len(value), schema, "Items")
            item_schema = schema["items"]
            for item in value:
                _validate_length(name, len(item), item_schema, "Length")


def _reject_forbidden(value: Any) -> None:
    if isinstance(value, dict):
        forbidden = set(value) & FORBIDDEN_KEYS
        if forbidden:
            raise TemplateSchemaError(f"输入 Schema 关键字不允许：{sorted(forbidden)}")
        for child in value.values():
            _reject_forbidden(child)
    elif isinstance(value, list):
        for child in value:
            _reject_forbidden(child)


def _validate_field_schema(name: str, schema: Any) -> None:
    if not isinstance(schema, dict):
        raise TemplateSchemaError(f"{name} 字段 Schema 必须为 object")
    kind = schema.get("type")
    allowed = STRING_KEYS if kind == "string" else ARRAY_KEYS if kind == "array" else None
    if allowed is None:
        raise TemplateSchemaError(f"{name} 只允许 string 或 array")
    unknown = set(schema) - allowed
    if unknown:
        raise TemplateSchemaError(f"{name} 字段关键字不允许：{sorted(unknown)}")
    if kind == "array":
        items = schema.get("items")
        if not isinstance(items, dict) or items.get("type") != "string":
            raise TemplateSchemaError(f"{name} array items 必须为 string")
        item_unknown = set(items) - STRING_KEYS
        if item_unknown:
            raise TemplateSchemaError(f"{name} items 关键字不允许：{sorted(item_unknown)}")
        _validate_bounds(name, schema, "Items")
        _validate_bounds(name, items, "Length")
    else:
        _validate_bounds(name, schema, "Length")


def _validate_bounds(name: str, schema: dict[str, Any], suffix: str) -> None:
    minimum = schema.get(f"min{suffix}", 0)
    maximum = schema.get(f"max{suffix}")
    if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 0:
        raise TemplateSchemaError(f"{name} min{suffix} 无效")
    if maximum is not None and (
        not isinstance(maximum, int)
        or isinstance(maximum, bool)
        or maximum < minimum
    ):
        raise TemplateSchemaError(f"{name} max{suffix} 无效")


def _validate_length(name: str, length: int, schema: dict[str, Any], suffix: str) -> None:
    minimum = schema.get(f"min{suffix}", 0)
    maximum = schema.get(f"max{suffix}")
    if length < minimum or (maximum is not None and length > maximum):
        raise TemplateInputError(f"{name} 长度不符合 Schema")


def _schema_depth(value: Any, depth: int = 0) -> int:
    if isinstance(value, dict):
        return max([depth, *(_schema_depth(child, depth + 1) for child in value.values())])
    if isinstance(value, list):
        return max([depth, *(_schema_depth(child, depth + 1) for child in value)])
    return max(0, depth - 1)
