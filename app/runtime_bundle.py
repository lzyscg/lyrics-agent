"""Immutable runtime bundles and atomic Case directory publication."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import stat
import struct
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from .journal import utc_now
from .file_lock import exclusive_file_lock
from .template_registry import MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES


class RuntimeBundleError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class PublishedCase:
    case_id: str
    case_dir: Path
    bundle_dir: Path
    bundle_digest: str


def digest_tree(root: Path) -> str:
    files = _regular_tree_files(Path(root))
    digest = hashlib.sha256()
    for relative, path, _ in files:
        relative_bytes = relative.as_posix().encode("utf-8")
        digest.update(struct.pack(">Q", len(relative_bytes)))
        digest.update(relative_bytes)
        size = path.stat().st_size
        digest.update(struct.pack(">Q", size))
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def verify_bundle(root: Path, expected_digest: str) -> bool:
    try:
        return digest_tree(root) == expected_digest
    except (OSError, RuntimeBundleError):
        return False


def copy_runtime_bundle(source: Path, destination: Path) -> str:
    source = Path(source)
    destination = Path(destination)
    files = _regular_tree_files(source)
    if destination.exists():
        raise RuntimeBundleError("运行快照目标已存在")
    destination.mkdir(parents=True, mode=0o700)
    try:
        for relative, path, source_info in files:
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            _copy_regular_no_follow(path, target, source_info)
        _fsync_tree(destination)
        return digest_tree(destination)
    except BaseException:
        _make_writable(destination)
        shutil.rmtree(destination, ignore_errors=True)
        raise


class AtomicCasePublisher:
    def __init__(self, cases_root: Path) -> None:
        self.cases_root = Path(cases_root)
        self.cases_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.cases_root.chmod(0o700)
        self.lock_path = self.cases_root / ".case-publish.lock"

    def publish(
        self,
        *,
        case_id: str,
        bundle_source: Path,
        expected_digest: str,
        case_kind: str,
        runtime_contract_digest: str,
        metadata: dict[str, Any],
        initial_state: dict[str, Any],
    ) -> PublishedCase:
        final_dir = self.cases_root / case_id
        if final_dir.parent != self.cases_root or not case_id.startswith("case-"):
            raise RuntimeBundleError("Case ID 无效")
        temp_dir = self.cases_root / f".{case_id}.tmp-{secrets.token_hex(6)}"
        with self._publication_lock():
            if final_dir.exists():
                raise RuntimeBundleError("Case 已存在")
            temp_dir.mkdir(mode=0o700)
            try:
                bundle_dir = temp_dir / "runtime_bundle"
                copied_digest = copy_runtime_bundle(bundle_source, bundle_dir)
                if copied_digest != expected_digest:
                    raise RuntimeBundleError("运行快照摘要与已验收摘要不一致")
                full_metadata = {
                    **metadata,
                    "case_id": case_id,
                    "case_kind": case_kind,
                    "creation_schema_version": (
                        "template-case-v1"
                        if case_kind in {"template_production", "template_evaluation"}
                        else "legacy-v1"
                    ),
                    "bundle_digest": copied_digest,
                    "platform_runtime_contract_digest": runtime_contract_digest,
                }
                for child in ("lyrics", "pi_sessions"):
                    (temp_dir / child).mkdir(mode=0o700)
                _write_json_fsync(temp_dir / "input.json", full_metadata, mode=0o600)
                _write_json_fsync(
                    temp_dir / "provenance.json",
                    {
                        "case_id": case_id,
                        "case_kind": case_kind,
                        "bundle_digest": copied_digest,
                        "platform_runtime_contract_digest": runtime_contract_digest,
                    },
                    mode=0o600,
                )
                event = {
                    "schema_version": "journal_event_v1",
                    "case_id": case_id,
                    "turn_id": None,
                    "attempt_id": None,
                    "event_id": 1,
                    "message_id": None,
                    "parent_id": None,
                    "content_version": None,
                    "status": "created",
                    "event_type": "case_created",
                    "created_at": utc_now(),
                    "payload": full_metadata,
                }
                _write_bytes_fsync(
                    temp_dir / "journal.jsonl",
                    (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"),
                    mode=0o600,
                )
                snapshot = {
                    **initial_state,
                    "case_id": case_id,
                    "case_kind": case_kind,
                    "last_event_id": 1,
                }
                _write_json_fsync(temp_dir / "case.snapshot.json", snapshot, mode=0o600)
                marker = {
                    "case_id": case_id,
                    "case_kind": case_kind,
                    "bundle_digest": copied_digest,
                    "platform_runtime_contract_digest": runtime_contract_digest,
                    "ready": True,
                }
                _write_json_fsync(
                    temp_dir / "ready_to_publish.json",
                    marker,
                    mode=0o600,
                )
                _seal_bundle(bundle_dir)
                _fsync_tree(temp_dir)
                os.rename(temp_dir, final_dir)
                _fsync_directory(self.cases_root)
            except BaseException:
                if temp_dir.exists():
                    _make_writable(temp_dir)
                    shutil.rmtree(temp_dir, ignore_errors=True)
                raise
        return PublishedCase(
            case_id=case_id,
            case_dir=final_dir,
            bundle_dir=final_dir / "runtime_bundle",
            bundle_digest=expected_digest,
        )

    def recover_ready(
        self,
        predicate: Callable[[dict[str, Any]], bool],
    ) -> dict[str, list[str]]:
        published: list[str] = []
        orphaned: list[str] = []
        orphan_root = self.cases_root / "orphaned-case-builds"
        with self._publication_lock():
            for temp_dir in sorted(self.cases_root.glob(".case-*.tmp-*")):
                case_id = temp_dir.name[1:].split(".tmp-", 1)[0]
                try:
                    marker = json.loads(
                        (temp_dir / "ready_to_publish.json").read_text(encoding="utf-8")
                    )
                    if (
                        not isinstance(marker, dict)
                        or marker.get("ready") is not True
                        or marker.get("case_id") != case_id
                        or not isinstance(marker.get("bundle_digest"), str)
                        or not verify_bundle(
                            temp_dir / "runtime_bundle",
                            marker["bundle_digest"],
                        )
                        or not (temp_dir / "input.json").is_file()
                        or not (temp_dir / "journal.jsonl").is_file()
                        or not predicate(marker)
                    ):
                        raise RuntimeBundleError("ready 恢复谓词不成立")
                    final_dir = self.cases_root / case_id
                    if final_dir.exists():
                        raise RuntimeBundleError("恢复目标 Case 已存在")
                    _seal_bundle(temp_dir / "runtime_bundle")
                    _fsync_tree(temp_dir)
                    os.rename(temp_dir, final_dir)
                    _fsync_directory(self.cases_root)
                    published.append(case_id)
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, RuntimeBundleError):
                    orphan_root.mkdir(parents=True, exist_ok=True, mode=0o700)
                    target = orphan_root / temp_dir.name
                    if target.exists():
                        target = orphan_root / f"{temp_dir.name}-{secrets.token_hex(3)}"
                    os.rename(temp_dir, target)
                    _fsync_directory(orphan_root)
                    _fsync_directory(self.cases_root)
                    orphaned.append(case_id)
        return {
            "published": published,
            "orphaned": orphaned,
        }

    @contextmanager
    def _publication_lock(self) -> Iterator[None]:
        with exclusive_file_lock(self.lock_path):
            yield


def _regular_tree_files(root: Path) -> list[tuple[Path, Path, os.stat_result]]:
    if not root.is_dir() or root.is_symlink():
        raise RuntimeBundleError("运行包根目录无效")
    files: list[tuple[Path, Path, os.stat_result]] = []
    total = 0
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        info = path.lstat()
        if path.is_symlink():
            raise RuntimeBundleError("运行包包含符号链接")
        if stat.S_ISDIR(info.st_mode):
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeBundleError("运行包包含硬链接或特殊文件")
        total += info.st_size
        files.append((path.relative_to(root), path, info))
        if (
            len(files) > MAX_FILES
            or info.st_size > MAX_FILE_BYTES
            or total > MAX_TOTAL_BYTES
        ):
            raise RuntimeBundleError("运行包超过文件数量或字节上限")
    if not files:
        raise RuntimeBundleError("运行包不能为空")
    return files


def _copy_regular_no_follow(
    source: Path,
    target: Path,
    scanned: os.stat_result,
) -> None:
    # ``os.open`` uses the C runtime's text mode on Windows unless
    # ``O_BINARY`` is explicit.  A text-mode descriptor transparently
    # rewrites CRLF/LF while copying, which makes the Case runtime snapshot
    # digest differ from the attested template even though all files appear
    # to have copied successfully.  Keep the flag optional so POSIX retains
    # its existing behavior.
    binary = getattr(os, "O_BINARY", 0)
    source_fd = os.open(
        source,
        os.O_RDONLY | binary | getattr(os, "O_NOFOLLOW", 0),
    )
    target_fd = os.open(
        target,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | binary,
        0o600,
    )
    try:
        before = os.fstat(source_fd)
        if (
            not stat.S_ISREG(before.st_mode)
            or before.st_nlink != 1
            or _identity(before) != _identity(scanned)
        ):
            raise RuntimeBundleError("运行包源文件在复制前发生变化")
        while True:
            chunk = os.read(source_fd, 1024 * 1024)
            if not chunk:
                break
            view = memoryview(chunk)
            while view:
                written = os.write(target_fd, view)
                view = view[written:]
        after = os.fstat(source_fd)
        current = source.lstat()
        if _identity(before) != _identity(after) or _identity(before) != _identity(current):
            raise RuntimeBundleError("运行包源文件在复制期间发生变化")
        os.fsync(target_fd)
    finally:
        os.close(source_fd)
        os.close(target_fd)


def _identity(value: os.stat_result) -> tuple[int, int, int, int]:
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)


def _seal_bundle(root: Path) -> None:
    for path in sorted(root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
        path.chmod(0o500 if path.is_dir() else 0o400)
    root.chmod(0o500)


def _make_writable(root: Path) -> None:
    if not root.exists():
        return
    for path in root.rglob("*"):
        try:
            path.chmod(0o700 if path.is_dir() else 0o600)
        except OSError:
            continue
    try:
        root.chmod(0o700)
    except OSError:
        pass


def _write_json_fsync(path: Path, value: dict[str, Any], *, mode: int) -> None:
    _write_bytes_fsync(
        path,
        (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        mode=mode,
    )


def _write_bytes_fsync(path: Path, value: bytes, *, mode: int) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        view = memoryview(value)
        while view:
            written = os.write(descriptor, view)
            view = view[written:]
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _fsync_tree(root: Path) -> None:
    directories = [root, *(path for path in root.rglob("*") if path.is_dir())]
    for directory in sorted(directories, key=lambda item: len(item.parts), reverse=True):
        _fsync_directory(directory)


def _fsync_directory(path: Path) -> None:
    if os.name == "nt":
        return
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
