from __future__ import annotations

import importlib
import asyncio
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class CrossPlatformRuntimeTests(unittest.TestCase):
    def test_case_and_bundle_modules_import_without_fcntl(self):
        """Windows must be able to import both persistence modules."""
        with patch.dict(sys.modules, {"fcntl": None}):
            for module_name in ("app.case_index", "app.runtime_bundle"):
                sys.modules.pop(module_name, None)
                module = importlib.import_module(module_name)
                self.assertIsNotNone(module)

    def test_windows_lock_backend_uses_msvcrt_and_releases_lock(self):
        module = importlib.import_module("app.file_lock")
        fake_msvcrt = types.SimpleNamespace(LK_LOCK=1, LK_UNLCK=2, calls=[])

        def locking(descriptor: int, mode: int, count: int) -> None:
            fake_msvcrt.calls.append((descriptor, mode, count))

        fake_msvcrt.locking = locking
        with patch.dict(sys.modules, {"msvcrt": fake_msvcrt}):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "lock"
                with module.exclusive_file_lock(path, platform="nt"):
                    self.assertTrue(path.is_file())

        self.assertEqual([call[1:] for call in fake_msvcrt.calls], [(1, 1), (2, 1)])

    def test_windows_directory_fsync_is_a_safe_noop(self):
        case_index = importlib.import_module("app.case_index")
        runtime_bundle = importlib.import_module("app.runtime_bundle")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            with patch.object(case_index.os, "name", "nt"):
                case_index._fsync_directory(path)
            with patch.object(runtime_bundle.os, "name", "nt"):
                runtime_bundle._fsync_directory(path)

    def test_runtime_bundle_copy_requests_binary_descriptors(self):
        """Windows must not let the C runtime translate line endings."""
        module = importlib.import_module("app.runtime_bundle")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.txt"
            target = root / "target.txt"
            source.write_bytes(b"first\r\nsecond\nthird\r\n")
            seen_flags: list[int] = []
            real_open = module.os.open
            fake_binary = 0x4000

            def recording_open(path, flags, *args):
                seen_flags.append(flags)
                # macOS does not define O_BINARY; strip the simulated flag so
                # this test can exercise the Windows contract on every host.
                return real_open(path, flags & ~fake_binary, *args)

            with patch.object(module.os, "O_BINARY", fake_binary, create=True):
                with patch.object(module.os, "open", side_effect=recording_open):
                    scanned = source.stat()
                    module._copy_regular_no_follow(source, target, scanned)

            self.assertEqual(target.read_bytes(), source.read_bytes())
            self.assertEqual(len(seen_flags), 2)
            self.assertTrue(all(flags & fake_binary for flags in seen_flags))

    def test_template_gate_imports_without_posix_resource(self):
        """Windows must import the server even though resource is POSIX-only."""
        sys.modules.pop("app.template_gate", None)
        with patch.dict(sys.modules, {"resource": None}):
            module = importlib.import_module("app.template_gate")
            self.assertIsNone(module._resource)
            module.TemplateGateRunner()._limit_child()
        sys.modules.pop("app.template_gate", None)
        importlib.import_module("app.template_gate")

    def test_template_gate_does_not_pass_posix_preexec_on_windows(self):
        module = importlib.import_module("app.template_gate")
        with patch.object(module.os, "name", "nt"):
            options = module._subprocess_options(lambda: None)
        self.assertNotIn("preexec_fn", options)
        self.assertNotIn("start_new_session", options)

    def test_pi_stream_uses_windows_process_termination(self):
        module = importlib.import_module("app.pi_stream")

        class FakeProcess:
            pid = 31415
            returncode = None

            def __init__(self):
                self.terminated = False
                self.killed = False

            def terminate(self):
                self.terminated = True
                self.returncode = -15

            def kill(self):
                self.killed = True
                self.returncode = -9

            async def wait(self):
                return self.returncode

        process = FakeProcess()
        active = module._ActiveProcess(process=process, token="test")
        with patch.object(module.os, "name", "nt"):
            asyncio.run(module.PiStreamRunner._terminate_group(active))
        self.assertTrue(process.terminated)
        self.assertFalse(process.killed)


if __name__ == "__main__":
    unittest.main()
