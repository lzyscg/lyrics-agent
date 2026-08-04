"""Create a configured trial archive from a no-Key base archive."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from packaging.windows.archive_audit import AuditReport, ArchiveAuditError, audit_archive


def _read_secret(path: Path) -> str:
    try:
        raw = path.read_bytes()
        value = raw.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ArchiveAuditError("trial secret file cannot be read") from exc
    lines = value.splitlines()
    if len(lines) != 1 or not lines[0] or lines[0] != lines[0].strip():
        raise ArchiveAuditError("trial secret file is invalid")
    key = lines[0]
    if any(char.isspace() or ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F for char in key):
        raise ArchiveAuditError("trial secret file is invalid")
    if any(char in "&|<>^%`$;#" for char in key):
        raise ArchiveAuditError("trial secret file is invalid")
    return key


def _package_root(extracted: Path) -> Path:
    manifest_paths = list(extracted.rglob("RELEASE-MANIFEST.json"))
    if len(manifest_paths) != 1:
        raise ArchiveAuditError("archive audit failed: release manifest is invalid")
    root = manifest_paths[0].parent
    if root != extracted and root.parent != extracted:
        raise ArchiveAuditError("archive audit failed: release manifest is not at the package root")
    return root


def _atomic_replace(path: Path, content: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _write_manifest(root: Path) -> None:
    manifest_path = root / "RELEASE-MANIFEST.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArchiveAuditError("archive audit failed: release manifest is invalid") from exc
    files = []
    for file_path in sorted(root.rglob("*")):
        if not file_path.is_file() or file_path == manifest_path:
            continue
        relative = file_path.relative_to(root).as_posix()
        files.append({"path": relative, "sha256": hashlib.sha256(file_path.read_bytes()).hexdigest()})
    manifest["files"] = files
    _atomic_replace(manifest_path, (json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))


def _write_zip(source: Path, output: Path) -> Path:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{output.name}.", suffix=".tmp", dir=output.parent)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for file_path in sorted(source.rglob("*")):
                if file_path.is_file():
                    archive.write(file_path, file_path.relative_to(source).as_posix())
        return Path(temporary)
    except Exception:
        _remove_temporary_file(Path(temporary))
        raise


def _remove_temporary_file(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise ArchiveAuditError(f"temporary ZIP cleanup failed; residual path: {path}") from exc


def _remove_temporary_directory(path: Path) -> None:
    try:
        shutil.rmtree(path)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise ArchiveAuditError(f"temporary directory cleanup failed; residual path: {path}") from exc


def inject_trial_config(base_archive: str | Path, output_archive: str | Path, secret_file: str | Path) -> AuditReport:
    """Inject a secret supplied only by an external file and return public audit metadata."""
    base = Path(base_archive).resolve(strict=True)
    output = Path(output_archive).resolve()
    secret = Path(secret_file).resolve(strict=True)
    if base == output:
        raise ArchiveAuditError("base and output archives must differ")
    if not secret.is_file():
        raise ArchiveAuditError("trial secret file cannot be read")
    audit_archive(base, configured=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix="pi-trial-config-", dir=output.parent))
    configured_temporary: Path | None = None
    try:
        with zipfile.ZipFile(base) as archive:
            archive.extractall(temporary)
        root = _package_root(temporary)
        key = _read_secret(secret)
        runtime_env = root / "config" / "runtime.env"
        original = runtime_env.read_text(encoding="utf-8-sig")
        lines = [line for line in original.splitlines() if not line.startswith("PI_API_KEY=")]
        _atomic_replace(runtime_env, ("\n".join(lines) + f"\nPI_API_KEY={key}\n").encode("utf-8"))
        _write_manifest(root)
        configured_temporary = _write_zip(temporary, output)
        report = audit_archive(configured_temporary, configured=True)
        os.replace(configured_temporary, output)
        return report
    finally:
        cleanup_error: ArchiveAuditError | None = None
        if configured_temporary is not None:
            try:
                _remove_temporary_file(configured_temporary)
            except ArchiveAuditError as exc:
                cleanup_error = exc
        try:
            _remove_temporary_directory(temporary)
        except ArchiveAuditError as exc:
            if cleanup_error is None:
                cleanup_error = exc
        if cleanup_error is not None:
            raise cleanup_error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inject a trial key from an external file; no key CLI argument exists.")
    parser.add_argument("base_archive", type=Path)
    parser.add_argument("output_archive", type=Path)
    parser.add_argument("secret_file", type=Path)
    arguments = parser.parse_args(argv)
    try:
        report = inject_trial_config(arguments.base_archive, arguments.output_archive, arguments.secret_file)
    except (ArchiveAuditError, OSError) as exc:
        print(str(exc))
        return 1
    print(json.dumps({
        "file_count": report.file_count,
        "total_bytes": report.total_bytes,
        "archive_sha256": report.archive_sha256,
        "configured": report.configured,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
