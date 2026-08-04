from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.config import load_profile
from app.provenance import LITE_ROOT, collect_provenance, ensure_private_runtime_dir, load_release_identity


class ReleaseIdentityTests(unittest.TestCase):
    def test_loads_valid_release_manifest_and_hashes_exact_file(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "release-manifest.json"
            payload = {
                "schema_version": "pi-song-portable-release-v1",
                "release_version": "0.1.0-internal",
                "git_commit": "1b55774-test",
                "files": [{"path": "app/server.py", "sha256": "a" * 64}],
            }
            text = json.dumps(payload)
            manifest.write_text(text, encoding="utf-8")

            identity = load_release_identity(manifest)

            self.assertEqual(identity["release_version"], "0.1.0-internal")
            self.assertEqual(identity["git_commit"], "1b55774-test")
            self.assertEqual(identity["manifest_sha256"], hashlib.sha256(text.encode()).hexdigest())

    def test_rejects_malformed_release_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "release-manifest.json"
            manifest.write_text('{"schema_version":"wrong"}', encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "发布 manifest"):
                load_release_identity(manifest)

    def test_portable_provenance_uses_manifest_without_git_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "release-manifest.json"
            manifest.write_text(json.dumps({
                "schema_version": "pi-song-portable-release-v1",
                "release_version": "0.1.0-internal",
                "git_commit": "1b55774-test",
                "files": [{"path": "app/server.py", "sha256": "a" * 64}],
            }), encoding="utf-8")
            profile_path = LITE_ROOT / "profiles" / "mountain-song.json"
            with patch.dict(os.environ, {"PI_PORTABLE_MODE": "1", "PI_RELEASE_MANIFEST": str(manifest)}), patch(
                "app.provenance.shutil.which", return_value="pi"
            ), patch("app.provenance._run", return_value="pi 0.50.0") as run:
                provenance = collect_provenance(profile_path, load_profile(profile_path))

            self.assertTrue(provenance["portable"])
            self.assertEqual(provenance["git_commit"], "1b55774-test")
            self.assertEqual(run.call_args_list[0].args, ("pi", "--version"))


class RuntimeDirectoryTests(unittest.TestCase):
    def test_posix_runtime_dir_is_exactly_private(self):
        with tempfile.TemporaryDirectory() as temp:
            runtime = Path(temp) / "runs"
            result = ensure_private_runtime_dir(str(runtime))
            self.assertEqual(result, runtime.resolve())
            self.assertEqual(result.stat().st_mode & 0o777, 0o700)

    def test_windows_runtime_dir_is_localappdata_descendant_and_write_probed(self):
        with tempfile.TemporaryDirectory() as temp:
            local_app_data = Path(temp) / "AppData" / "Local"
            runtime = local_app_data / "PiSwimlaneLite" / "runs"
            with patch("app.provenance._is_windows", return_value=True), patch.dict(
                os.environ, {"LOCALAPPDATA": str(local_app_data)}, clear=False
            ):
                result = ensure_private_runtime_dir(str(runtime))

            self.assertEqual(result, runtime.resolve())
            self.assertFalse((runtime / ".write-probe").exists())

    def test_windows_rejects_runtime_outside_localappdata(self):
        with tempfile.TemporaryDirectory() as temp:
            local_app_data = Path(temp) / "AppData" / "Local"
            elsewhere = Path(temp) / "elsewhere"
            with patch("app.provenance._is_windows", return_value=True), patch.dict(
                os.environ, {"LOCALAPPDATA": str(local_app_data)}, clear=False
            ), self.assertRaisesRegex(RuntimeError, "LOCALAPPDATA"):
                ensure_private_runtime_dir(str(elsewhere))
