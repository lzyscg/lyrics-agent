from __future__ import annotations

import hashlib
import json
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from packaging.windows.archive_audit import ArchiveAuditError, audit_archive
from packaging.windows.inject_trial_config import inject_trial_config


RUNTIME_ENV = b"PI_PROVIDER=opencode\nPI_MODEL=deepseek-v4-flash\nPI_API_KEY=\n"


def _manifest(files: dict[str, bytes]) -> bytes:
    return (json.dumps({
        "schema_version": "pi-song-portable-release-v1",
        "release_version": "test-v1",
        "git_commit": "a" * 40,
        "files": [
            {"path": path, "sha256": hashlib.sha256(content).hexdigest()}
            for path, content in sorted(files.items())
        ],
    }, sort_keys=True) + "\n").encode("utf-8")


def _write_archive(path: Path, files: dict[str, bytes], *, manifest: bytes | None = None,
                   symlink: str | None = None, duplicate: str | None = None) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr("RELEASE-MANIFEST.json", _manifest(files) if manifest is None else manifest)
        if symlink:
            entry = zipfile.ZipInfo(symlink)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(entry, "target")
        if duplicate:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                archive.writestr(duplicate, b"duplicate")


def _write_windows_shape_archive(path: Path, files: dict[str, bytes], *, directories: bool = True) -> None:
    package = "PiSong/"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if directories:
            archive.writestr(package, b"")
            for directory in ("config/", "app/"):
                archive.writestr(package + directory, b"")
        for name, content in files.items():
            archive.writestr(package + name, content)
        archive.writestr(package + "RELEASE-MANIFEST.json", _manifest(files))


class ArchiveAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def archive(self, files: dict[str, bytes], **kwargs: object) -> Path:
        target = self.root / f"archive-{len(list(self.root.glob('*.zip')))}.zip"
        _write_archive(target, files, **kwargs)
        return target

    def test_audits_base_archive_and_returns_only_public_summary(self):
        archive = self.archive({"config/runtime.env": RUNTIME_ENV, "app/server.py": b"ok\n"})

        report = audit_archive(archive, configured=False)

        self.assertEqual(report.file_count, 2)
        self.assertEqual(report.total_bytes, len(RUNTIME_ENV) + len(b"ok\n"))
        self.assertRegex(report.archive_sha256, r"^[0-9a-f]{64}$")
        self.assertFalse(report.configured)
        self.assertEqual(tuple(report.__dataclass_fields__), ("file_count", "total_bytes", "archive_sha256", "configured"))

    def test_accepts_windows_directory_entries_and_injects_wrapped_package(self):
        base = self.root / "windows-shape-base.zip"
        _write_windows_shape_archive(base, {"config/runtime.env": RUNTIME_ENV, "app/server.py": b"ok\n"})
        secret = self.root / "external-secret.txt"
        secret.write_text("not-a-real-key-for-tests\n", encoding="utf-8")
        configured = self.root / "windows-shape-configured.zip"

        self.assertFalse(audit_archive(base, configured=False).configured)
        report = inject_trial_config(base, configured, secret)

        self.assertTrue(report.configured)
        self.assertEqual(audit_archive(configured, configured=True), report)
        with zipfile.ZipFile(configured) as archive:
            self.assertIn(b"PI_API_KEY=not-a-real-key-for-tests\n", archive.read("PiSong/config/runtime.env"))

    def test_rejects_forbidden_artifacts_and_unsafe_member_names(self):
        forbidden = (
            ".git/config", ".venv/bin/python", "pi_sessions/run.json", "events.jsonl",
            "auth.json", "api-key.txt", ".DS_Store", "__pycache__/module.pyc",
            "/absolute.txt", "C:/absolute.txt", "../escape.txt", "nested/../../escape.txt",
        )
        for name in forbidden:
            with self.subTest(name=name):
                archive = self.archive({"config/runtime.env": RUNTIME_ENV, name: b"x"})
                with self.assertRaises(ArchiveAuditError):
                    audit_archive(archive, configured=False)

    def test_rejects_symlinks_duplicates_and_manifest_mismatch(self):
        base = {"config/runtime.env": RUNTIME_ENV, "app/server.py": b"ok\n"}
        cases = (
            {"symlink": "app/link"},
            {"duplicate": "app/server.py"},
            {"manifest": _manifest({"config/runtime.env": RUNTIME_ENV, "app/server.py": b"wrong\n"})},
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                archive = self.archive(base, **kwargs)
                with self.assertRaises(ArchiveAuditError):
                    audit_archive(archive, configured=False)

    def test_rejects_casefolded_path_collision_before_windows_extraction(self):
        archive = self.root / "case-collision.zip"
        _write_windows_shape_archive(archive, {
            "config/runtime.env": RUNTIME_ENV,
            "app/server.py": b"lower\n",
            "app/SERVER.py": b"upper\n",
        }, directories=False)

        with self.assertRaises(ArchiveAuditError):
            audit_archive(archive, configured=False)

    def test_rejects_key_in_base_or_outside_configured_runtime_env(self):
        key = b"not-a-real-key-for-tests"
        base = self.archive({"config/runtime.env": RUNTIME_ENV.replace(b"PI_API_KEY=", b"PI_API_KEY=" + key)})
        with self.assertRaises(ArchiveAuditError) as base_error:
            audit_archive(base, configured=False)
        self.assertNotIn(key.decode(), str(base_error.exception))

        configured_env = RUNTIME_ENV.replace(b"PI_API_KEY=", b"PI_API_KEY=" + key)
        configured = self.archive({
            "config/runtime.env": configured_env,
            "notes.txt": b"OPENCODE_API_KEY=" + key + b"\n",
        })
        with self.assertRaises(ArchiveAuditError) as configured_error:
            audit_archive(configured, configured=True)
        self.assertNotIn(key.decode(), str(configured_error.exception))

    def test_configured_archive_requires_a_strict_key_file_and_injection_rewrites_manifest(self):
        base = self.archive({"config/runtime.env": RUNTIME_ENV, "app/server.py": b"ok\n"})
        secret = self.root / "external-secret.txt"
        secret.write_text("not-a-real-key-for-tests\n", encoding="utf-8")
        configured = self.root / "configured.zip"

        report = inject_trial_config(base, configured, secret)

        self.assertTrue(report.configured)
        self.assertEqual(report.file_count, 2)
        self.assertEqual(audit_archive(configured, configured=True), report)
        with zipfile.ZipFile(configured) as archive:
            env = archive.read("config/runtime.env")
        self.assertIn(b"PI_API_KEY=not-a-real-key-for-tests\n", env)

    def test_rejects_configured_archive_with_missing_or_malformed_runtime_env(self):
        cases = (
            b"PI_PROVIDER=opencode\nPI_MODEL=deepseek-v4-flash\nPI_API_KEY=\n",
            b"PI_PROVIDER=opencode\nPI_MODEL=deepseek-v4-flash\nPI_API_KEY=a key\n",
            b"PI_PROVIDER=opencode\nPI_MODEL=deepseek-v4-flash\nPI_API_KEY=value\nEXTRA=value\n",
        )
        for env in cases:
            with self.subTest(env=env):
                archive = self.archive({"config/runtime.env": env})
                with self.assertRaises(ArchiveAuditError):
                    audit_archive(archive, configured=True)

    def test_injector_script_exposes_only_file_path_arguments(self):
        script = Path(__file__).resolve().parents[1] / "packaging" / "windows" / "inject_trial_config.py"
        result = subprocess.run([sys.executable, str(script), "--help"], text=True, capture_output=True, check=False)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("base_archive output_archive secret_file", result.stdout)
        self.assertNotIn("--api-key", result.stdout)

    def test_cleanup_failure_reports_residual_temporary_directory_without_key(self):
        base = self.archive({"config/runtime.env": RUNTIME_ENV, "app/server.py": b"ok\n"})
        secret = self.root / "external-secret.txt"
        secret.write_text("not-a-real-key-for-tests\n", encoding="utf-8")
        residual: list[Path] = []
        real_rmtree = shutil.rmtree

        def fail_cleanup(path: str | Path, *args: object, **kwargs: object) -> None:
            residual.append(Path(path))
            raise OSError("forced cleanup failure")

        with patch("packaging.windows.inject_trial_config.shutil.rmtree", side_effect=fail_cleanup):
            with self.assertRaisesRegex(ArchiveAuditError, "temporary directory cleanup failed; residual path:") as raised:
                inject_trial_config(base, self.root / "configured.zip", secret)

        self.assertEqual(len(residual), 1)
        self.assertIn(str(residual[0]), str(raised.exception))
        self.assertNotIn("not-a-real-key-for-tests", str(raised.exception))
        real_rmtree(residual[0])


if __name__ == "__main__":
    unittest.main()
