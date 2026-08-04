"""Fail-closed startup provenance and private runtime directory checks."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

from .config import LiteProfile


LITE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = LITE_ROOT
SUPERVISOR_VALIDATOR = LITE_ROOT / "app" / "validator.py"
OUTPUT_ADAPTER = LITE_ROOT / "app" / "contracts.py"


def _is_windows() -> bool:
    return os.name == "nt"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_release_identity(path: str | Path) -> dict[str, str]:
    """Load the identity embedded in a portable release, fail closed if invalid."""
    manifest = Path(path).expanduser()
    try:
        raw = manifest.read_bytes()
        payload = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"发布 manifest 无法读取或格式无效：{manifest}") from exc

    if not isinstance(payload, dict) or payload.get("schema_version") != "pi-song-portable-release-v1":
        raise RuntimeError("发布 manifest schema 无效")
    release_version = payload.get("release_version")
    git_commit = payload.get("git_commit")
    files = payload.get("files")
    if not isinstance(release_version, str) or not release_version.strip() or not isinstance(git_commit, str) or not git_commit.strip():
        raise RuntimeError("发布 manifest 缺少 release_version 或 git_commit")
    if not isinstance(files, list) or not files:
        raise RuntimeError("发布 manifest 缺少 files")
    for item in files:
        if not isinstance(item, dict):
            raise RuntimeError("发布 manifest files 无效")
        file_path, file_hash = item.get("path"), item.get("sha256")
        if (
            not isinstance(file_path, str)
            or not file_path
            or Path(file_path).is_absolute()
            or ".." in Path(file_path).parts
            or not isinstance(file_hash, str)
            or len(file_hash) != 64
            or any(char not in "0123456789abcdef" for char in file_hash)
        ):
            raise RuntimeError("发布 manifest files 无效")
    return {
        "release_version": release_version,
        "git_commit": git_commit,
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
    }


def ensure_private_runtime_dir(configured: str | None = None) -> Path:
    if _is_windows():
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            raise RuntimeError("Windows 运行目录必须位于 LOCALAPPDATA")
        local_root = Path(local_app_data).expanduser().resolve()
        path = Path(configured).expanduser() if configured else local_root / "PiSwimlaneLite" / "runs"
        if not path.is_absolute():
            raise RuntimeError("Windows 运行目录必须是 LOCALAPPDATA 下的绝对路径")
        path = path.resolve()
        try:
            path.relative_to(local_root)
        except ValueError as exc:
            raise RuntimeError("Windows 运行目录必须位于 LOCALAPPDATA") from exc
    else:
        path = (
            Path(configured).expanduser()
            if configured
            else Path.home() / "Library" / "Application Support" / "PiSwimlaneLite" / "runs"
        )
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not _is_windows():
        path.chmod(0o700)
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode != 0o700 or not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            raise RuntimeError(f"运行目录必须为当前用户私有可写目录（0700）：{path}")
    probe = path / ".write-probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        if probe.read_text(encoding="utf-8") != "ok":
            raise RuntimeError("运行目录读写探测失败")
    except OSError as exc:
        raise RuntimeError(f"运行目录不可读写：{path}") from exc
    finally:
        try:
            probe.unlink(missing_ok=True)
        except OSError as exc:
            raise RuntimeError(f"运行目录无法删除探测文件：{path}") from exc
    return path.resolve()


def _run(*args: str) -> str:
    result = subprocess.run(
        args,
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return result.stdout.strip() or result.stderr.strip()


def collect_provenance(profile_path: Path, profile: LiteProfile) -> dict:
    pi_binary = shutil.which("pi")
    if not pi_binary:
        raise RuntimeError("找不到 Pi CLI")
    pi_version = _run(pi_binary, "--version")
    portable = os.environ.get("PI_PORTABLE_MODE") == "1"
    release_identity: dict[str, str] | None = None
    if portable:
        manifest_path = os.environ.get("PI_RELEASE_MANIFEST")
        if not manifest_path:
            raise RuntimeError("便携模式必须提供 PI_RELEASE_MANIFEST")
        release_identity = load_release_identity(manifest_path)
        commit = release_identity["git_commit"]
        dirty = False
    else:
        commit = _run("git", "rev-parse", "HEAD")
        dirty = bool(_run("git", "status", "--porcelain"))
    if not SUPERVISOR_VALIDATOR.is_file():
        raise RuntimeError(f"找不到 Lite Validator：{SUPERVISOR_VALIDATOR}")

    skill_hashes: dict[str, str] = {}
    for role, role_profile in profile.roles.items():
        skill_file = LITE_ROOT / "skills" / role_profile.skill / "SKILL.md"
        if not skill_file.is_file():
            raise RuntimeError(f"找不到 {role} Lite Skill：{skill_file}")
        skill_hashes[role] = sha256_file(skill_file)

    return {
        "schema_version": "provenance_v1",
        "pi_binary": pi_binary,
        "pi_version": pi_version,
        "git_commit": commit,
        "git_dirty": dirty,
        "portable": portable,
        "release_version": release_identity["release_version"] if release_identity else None,
        "manifest_sha256": release_identity["manifest_sha256"] if release_identity else None,
        "profile_version": profile.profile_version,
        "profile_sha256": sha256_file(profile_path),
        "validator_path": str(SUPERVISOR_VALIDATOR),
        "validator_sha256": sha256_file(SUPERVISOR_VALIDATOR),
        "output_adapter": "middleware_semantic_v1",
        "output_adapter_sha256": sha256_file(OUTPUT_ADAPTER),
        "skill_sha256": skill_hashes,
    }


def write_provenance(path: Path, provenance: dict) -> None:
    path.write_text(
        json.dumps(provenance, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    path.chmod(0o600)
