"""Fail-closed inspection for Windows portable trial archives.

The report intentionally contains only archive metadata.  It never exposes
configuration values or archive member contents.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath


class ArchiveAuditError(RuntimeError):
    """The archive is not safe to distribute or configure."""


@dataclass(frozen=True, slots=True)
class AuditReport:
    file_count: int
    total_bytes: int
    archive_sha256: str
    configured: bool


_MANIFEST = "RELEASE-MANIFEST.json"
_RUNTIME_ENV = "config/runtime.env"
_FORBIDDEN_COMPONENTS = {".git", ".venv", "pi_sessions", "__pycache__"}
_FORBIDDEN_FILENAMES = {"events.jsonl", "auth.json", ".ds_store"}
_SECRET_ASSIGNMENT = re.compile(br"(?:PI_API_KEY|OPENCODE_API_KEY)\s*=\s*([A-Za-z0-9._~+/=-]+)", re.IGNORECASE)
_SHELL_METACHARACTERS = set("&|<>^%`$;#")


def _fail(reason: str) -> None:
    raise ArchiveAuditError(f"archive audit failed: {reason}")


def _safe_member_name(name: str, *, directory: bool = False) -> PurePosixPath:
    if directory:
        if not name.endswith("/"):
            _fail("unsafe member name")
        name = name[:-1]
    if not name or "\\" in name or "\x00" in name:
        _fail("unsafe member name")
    path = PurePosixPath(name)
    raw_parts = name.split("/")
    if path.is_absolute() or any(part in {"", ".", ".."} or ":" in part for part in raw_parts):
        _fail("unsafe member name")
    lowered = [part.lower() for part in path.parts]
    if any(part in _FORBIDDEN_COMPONENTS for part in lowered):
        _fail("forbidden archive member")
    if lowered[-1] in _FORBIDDEN_FILENAMES or "api-key" in lowered[-1] or "api_key" in lowered[-1]:
        _fail("forbidden archive member")
    return path


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return info.create_system == 3 and stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK


def _archive_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validate_value(name: str, value: str, *, allow_blank_key: bool) -> None:
    if name == "PI_API_KEY" and allow_blank_key and value == "":
        return
    if not value or value != value.strip() or any(char.isspace() for char in value):
        _fail("runtime configuration is invalid")
    if any(ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F for char in value):
        _fail("runtime configuration is invalid")
    if any(char in _SHELL_METACHARACTERS for char in value):
        _fail("runtime configuration is invalid")


def _parse_runtime_env(raw: bytes, *, configured: bool) -> None:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ArchiveAuditError("archive audit failed: runtime configuration is unreadable") from exc
    values: dict[str, str] = {}
    allowed = {"PI_PROVIDER", "PI_MODEL", "PI_API_KEY"}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in line:
            _fail("runtime configuration is invalid")
        name, value = line.split("=", 1)
        if name not in allowed or name != name.strip() or name in values:
            _fail("runtime configuration is invalid")
        _validate_value(name, value, allow_blank_key=not configured)
        values[name] = value
    if set(values) != allowed or values["PI_PROVIDER"] != "opencode" or "/" in values["PI_MODEL"]:
        _fail("runtime configuration is invalid")
    if configured != bool(values["PI_API_KEY"]):
        _fail("runtime configuration has the wrong key state")


def _logical_files(archive: zipfile.ZipFile) -> tuple[dict[str, zipfile.ZipInfo], str]:
    members: dict[str, zipfile.ZipInfo] = {}
    entries: list[tuple[str, zipfile.ZipInfo, bool]] = []
    seen_raw_names: set[str] = set()
    manifest_names: list[str] = []
    for info in archive.infolist():
        directory = info.is_dir()
        path = _safe_member_name(info.filename, directory=directory)
        if _is_symlink(info):
            _fail("symbolic links are not allowed")
        if info.filename in seen_raw_names:
            _fail("duplicate archive member")
        seen_raw_names.add(info.filename)
        raw_name = path.as_posix()
        entries.append((raw_name, info, directory))
        if directory:
            continue
        members[raw_name] = info
        if path.name == _MANIFEST:
            manifest_names.append(raw_name)
    if len(manifest_names) != 1:
        _fail("archive must contain exactly one release manifest")
    manifest_name = manifest_names[0]
    manifest_path = PurePosixPath(manifest_name)
    if manifest_path.name != _MANIFEST or len(manifest_path.parts) > 2:
        _fail("release manifest is not at the package root")
    prefix = "" if len(manifest_path.parts) == 1 else manifest_path.parts[0] + "/"
    seen_windows_paths: set[str] = set()
    logical: dict[str, zipfile.ZipInfo] = {}
    for raw_name, info, directory in entries:
        if prefix and raw_name != prefix[:-1] and not raw_name.startswith(prefix):
            _fail("archive has files outside its package root")
        logical_name = "" if raw_name == prefix[:-1] else raw_name[len(prefix):]
        if logical_name:
            windows_name = logical_name.casefold()
            if windows_name in seen_windows_paths:
                _fail("Windows path collision")
            seen_windows_paths.add(windows_name)
        if not directory:
            logical[logical_name] = info
    return logical, prefix


def _verify_manifest(archive: zipfile.ZipFile, logical: dict[str, zipfile.ZipInfo]) -> None:
    try:
        manifest = json.loads(archive.read(logical[_MANIFEST]).decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArchiveAuditError("archive audit failed: release manifest is invalid") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != "pi-song-portable-release-v1":
        _fail("release manifest is invalid")
    entries = manifest.get("files")
    if not isinstance(entries, list):
        _fail("release manifest is invalid")
    expected: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"path", "sha256"}:
            _fail("release manifest is invalid")
        name, digest = entry["path"], entry["sha256"]
        if not isinstance(name, str) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            _fail("release manifest is invalid")
        _safe_member_name(name)
        if name in expected:
            _fail("release manifest has duplicate paths")
        expected[name] = digest
    actual_names = set(logical) - {_MANIFEST}
    if set(expected) != actual_names:
        _fail("release manifest does not match archive files")
    for name, digest in expected.items():
        if hashlib.sha256(archive.read(logical[name])).hexdigest() != digest:
            _fail("release manifest digest mismatch")


def _reject_key_outside_runtime_env(archive: zipfile.ZipFile, logical: dict[str, zipfile.ZipInfo]) -> None:
    for name, info in logical.items():
        if name in {_MANIFEST, _RUNTIME_ENV}:
            continue
        carry = b""
        with archive.open(info) as stream:
            for block in iter(lambda: stream.read(64 * 1024), b""):
                if _SECRET_ASSIGNMENT.search(carry + block):
                    _fail("key material is outside runtime configuration")
                carry = (carry + block)[-128:]


def audit_archive(path: str | Path, configured: bool) -> AuditReport:
    """Validate a base or configured archive without returning secret material."""
    archive_path = Path(path)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            logical, _ = _logical_files(archive)
            _verify_manifest(archive, logical)
            if _RUNTIME_ENV not in logical:
                _fail("runtime configuration is missing")
            _parse_runtime_env(archive.read(logical[_RUNTIME_ENV]), configured=configured)
            _reject_key_outside_runtime_env(archive, logical)
            file_count = len(logical) - 1
            total_bytes = sum(info.file_size for name, info in logical.items() if name != _MANIFEST)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ArchiveAuditError("archive audit failed: archive cannot be read") from exc
    return AuditReport(file_count, total_bytes, _archive_sha256(archive_path), configured)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit a Windows portable trial ZIP without printing secrets.")
    parser.add_argument("archive", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--base", action="store_true")
    mode.add_argument("--configured", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        report = audit_archive(arguments.archive, configured=arguments.configured)
    except ArchiveAuditError as exc:
        print(str(exc))
        return 1
    print(json.dumps(asdict(report), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
