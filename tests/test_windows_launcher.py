from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import psutil

from launcher.process_control import PortableController
from launcher.runtime_env import RuntimeEnv


class RuntimeEnvTests(unittest.TestCase):
    def write(self, text: str) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "portable.env"
        path.write_text(text, encoding="utf-8")
        return path

    def test_loads_only_the_three_allowed_values_and_maps_key_to_child_only(self):
        config = RuntimeEnv.load(self.write("\ufeff# portable config\nPI_PROVIDER=opencode\nPI_MODEL=deepseek-v4-flash\nPI_API_KEY=secret-for-test\n"))
        child = config.child_environment({"PATH": "base"})
        self.assertEqual(child["OPENCODE_API_KEY"], "secret-for-test")
        self.assertNotIn("PI_API_KEY", child)
        self.assertEqual(child["PI_PROVIDER"], "opencode")
        self.assertEqual(child["PI_MODEL"], "deepseek-v4-flash")

    def test_rejects_duplicate_unknown_control_and_command_like_values_without_echoing_key(self):
        bad_files = (
            "PI_PROVIDER=opencode\nPI_PROVIDER=opencode\nPI_MODEL=x\nPI_API_KEY=secret-for-test\n",
            "PI_PROVIDER=opencode\nPI_MODEL=x\nPI_API_KEY=secret-for-test\nEXTRA=yes\n",
            "PI_PROVIDER=opencode\nPI_MODEL=x\x00\nPI_API_KEY=secret-for-test\n",
            "PI_PROVIDER=opencode\nPI_MODEL=%COMSPEC% /c calc\nPI_API_KEY=secret-for-test\n",
        )
        for text in bad_files:
            with self.subTest(text=text.splitlines()[0]):
                with self.assertRaises(RuntimeError) as raised:
                    RuntimeEnv.load(self.write(text))
                self.assertNotIn("secret-for-test", str(raised.exception))

    def test_requires_api_key_and_rejects_malformed_lines(self):
        for text in (
            "PI_PROVIDER=opencode\nPI_MODEL=x\n",
            "PI_PROVIDER=opencode\nPI_MODEL=x\nPI_API_KEY=\n",
            "PI_PROVIDER=opencode\nPI_MODEL=x\nnot-an-assignment\nPI_API_KEY=secret-for-test\n",
        ):
            with self.subTest(text=text):
                with self.assertRaises(RuntimeError):
                    RuntimeEnv.load(self.write(text))

    def test_configure_preserves_blank_key_and_writes_localappdata_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "config.env"
            config.write_text("PI_PROVIDER=opencode\nPI_MODEL=old\nPI_API_KEY=old-secret\n", encoding="utf-8")
            with patch.dict(os.environ, {"LOCALAPPDATA": str(root / "local")}, clear=False), patch(
                "launcher.runtime_env.getpass.getpass", return_value=""
            ):
                RuntimeEnv.configure(config, provider="opencode", model="new-model")
            loaded = RuntimeEnv.load(config)
            self.assertEqual(loaded.model, "new-model")
            self.assertEqual(loaded.api_key, "old-secret")
            backups = list((root / "local" / "PiSwimlaneLite" / "config-backup").glob("*.env"))
            self.assertEqual(len(backups), 1)


class FakeProcess:
    def __init__(self, pid: int = 101, create_time: float = 12.5, exe: str = "python.exe"):
        self.pid = pid
        self._create_time = create_time
        self._exe = exe
        self.terminated = False

    def create_time(self):
        return self._create_time

    def exe(self):
        return self._exe

    def cmdline(self):
        return [self._exe, "-m", "uvicorn", "app.server:app", "--host", "127.0.0.1", "--port", "8791"]

    def terminate(self):
        self.terminated = True

    def wait(self, timeout):
        return None


class PortableControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "portable"
        (self.root / "runtime" / "python").mkdir(parents=True)
        (self.root / "runtime" / "node").mkdir()
        (self.root / "runtime" / "pi" / "node_modules" / ".bin").mkdir(parents=True)
        (self.root / "runtime" / "git" / "bin").mkdir(parents=True)
        (self.root / "runtime" / "git" / "cmd").mkdir(parents=True)
        (self.root / "runtime" / "python" / "python.exe").write_text("", encoding="utf-8")
        (self.root / "app").mkdir()
        self.manifest = self.root / "RELEASE-MANIFEST.json"
        self.manifest.write_text(json.dumps({"schema_version": "pi-song-portable-release-v1", "release_version": "v1", "git_commit": "commit-a", "files": [{"path": "app/server.py", "sha256": "a" * 64}]}), encoding="utf-8")
        self.local = Path(self.temp.name) / "local"
        self.config = self.root / "config" / "runtime.env"
        self.config.parent.mkdir()
        self.config.write_text("PI_PROVIDER=opencode\nPI_MODEL=model-a\nPI_API_KEY=secret-for-test\n", encoding="utf-8")
        self.controller = PortableController(self.root, local_appdata=self.local, startup_timeout=0.01, startup_poll_interval=0)

    def record(self, **changes):
        item = {"pid": 101, "create_time": 12.5, "executable": str(self.root / "runtime" / "python" / "python.exe"), "command": [str(self.root / "runtime" / "python" / "python.exe"), "-m", "uvicorn", "app.server:app", "--host", "127.0.0.1", "--port", "8791"], "git_commit": "commit-a", "release_version": "v1", "instance_id": self.controller.instance_id, "instance_token": "token-for-test", "health_url": "http://127.0.0.1:8791/api/health"}
        item.update(changes)
        self.controller.instance_path.parent.mkdir(parents=True, exist_ok=True)
        self.controller.instance_path.write_text(json.dumps(item), encoding="utf-8")

    def matching_health(self, **changes):
        health = {
            "ok": True,
            "app_id": "pi-song-swimlane-lite",
            "portable": True,
            "release_version": "v1",
            "instance_id": self.controller.instance_id,
            "git_commit": "commit-a",
        }
        health.update(changes)
        return health

    def test_valid_instance_is_reused_without_spawn_and_key_stays_out_of_record(self):
        self.record()
        process = FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))
        with patch("launcher.process_control.psutil.Process", return_value=process), patch.object(self.controller, "_health", return_value=self.matching_health()), patch("launcher.process_control.subprocess.Popen") as spawn, patch("launcher.process_control.webbrowser.open") as open_browser:
            result = self.controller.start()
        self.assertEqual(result["status"], "reused")
        spawn.assert_not_called()
        open_browser.assert_called_once_with(self.controller.ui_url)
        self.assertNotIn("secret-for-test", self.controller.instance_path.read_text(encoding="utf-8"))

    def test_manifest_or_foreign_port_mismatch_blocks_start_without_killing(self):
        self.record(git_commit="other")
        process = FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))
        with patch("launcher.process_control.psutil.Process", return_value=process), patch.object(self.controller, "_health", return_value={"ok": True, "instance_id": "foreign", "git_commit": "other"}), self.assertRaisesRegex(RuntimeError, "实例"):
            self.controller.start()
        self.assertFalse(process.terminated)

    def test_stop_refuses_unverified_pid_identity(self):
        self.record(create_time=99.0)
        process = FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))
        with patch("launcher.process_control.psutil.Process", return_value=process), self.assertRaisesRegex(RuntimeError, "验证"):
            self.controller.stop()
        self.assertFalse(process.terminated)

    def test_start_discards_dead_instance_record_and_starts_new_process(self):
        self.record()
        ready = self.matching_health()
        with patch(
            "launcher.process_control.psutil.Process",
            side_effect=[
                psutil.NoSuchProcess(101),
                FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe")),
            ],
        ), patch(
            "launcher.process_control.subprocess.Popen"
        ) as spawn, patch.object(
            self.controller, "_health", side_effect=[None, ready]
        ), patch("launcher.process_control.webbrowser.open"):
            spawned = Mock(pid=101)
            spawned.poll.return_value = None
            spawn.return_value = spawned
            result = self.controller.start()

        self.assertEqual(result["status"], "started")
        self.assertTrue(self.controller.instance_path.exists())
        spawn.assert_called_once()

    def test_stop_cleans_dead_instance_record_without_killing_any_process(self):
        self.record()
        with patch(
            "launcher.process_control.psutil.Process",
            side_effect=psutil.NoSuchProcess(101),
        ):
            result = self.controller.stop()

        self.assertEqual(result["status"], "not_running")
        self.assertFalse(self.controller.instance_path.exists())

    def test_stop_refuses_pid_with_different_command_invocation(self):
        self.record()
        process = FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))
        process.cmdline = lambda: [process.exe(), "-m", "http.server"]
        with patch("launcher.process_control.psutil.Process", return_value=process), self.assertRaisesRegex(RuntimeError, "验证"):
            self.controller.stop()
        self.assertFalse(process.terminated)

    def test_pid_record_accepts_windows_case_only_executable_path_difference(self):
        self.record()
        process = FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))
        original = process.cmdline()
        process.cmdline = lambda: [original[0].upper(), *original[1:]]
        import launcher.process_control as process_control

        with patch.object(process_control.os, "name", "nt"), patch(
            "launcher.process_control.psutil.Process", return_value=process
        ):
            self.assertIs(process, self.controller._process_for_record(json.loads(self.controller.instance_path.read_text())))

    def test_stop_cancels_drain_when_cases_are_running_and_does_not_kill(self):
        self.record()
        process = FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))
        with patch("launcher.process_control.psutil.Process", return_value=process), patch.object(self.controller, "_health", return_value=self.matching_health()), patch.object(self.controller, "_post", side_effect=[{"running_case_ids": ["case-1"]}, {"accepting_cases": True}]) as post:
            result = self.controller.stop()
        self.assertEqual(result["status"], "drain_cancelled")
        self.assertFalse(process.terminated)
        self.assertEqual(post.call_count, 2)

    def test_child_environment_has_runtime_path_and_never_puts_key_in_argv(self):
        ready = self.matching_health()
        with patch("launcher.process_control.subprocess.Popen") as spawn, patch.object(self.controller, "_health", side_effect=[None, ready]), patch("launcher.process_control.webbrowser.open") as open_browser:
            spawned = Mock(pid=101)
            spawned.poll.return_value = None
            spawn.return_value = spawned
            with patch("launcher.process_control.psutil.Process", return_value=FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))):
                self.controller.start()
        args, kwargs = spawn.call_args
        self.assertNotIn("secret-for-test", json.dumps(args))
        self.assertNotIn("secret-for-test", json.dumps({k: v for k, v in kwargs["env"].items() if k != "OPENCODE_API_KEY"}))
        record = json.loads(self.controller.instance_path.read_text(encoding="utf-8"))
        self.assertEqual(record["command"], args[0])
        self.assertEqual(
            kwargs["env"]["PATH"].split(os.pathsep),
            [
                str((self.root / "runtime" / "python").resolve()),
                str((self.root / "runtime" / "node").resolve()),
                str((self.root / "runtime" / "pi" / "node_modules" / ".bin").resolve()),
                str((self.root / "runtime" / "git" / "bin").resolve()),
                str((self.root / "runtime" / "git" / "cmd").resolve()),
            ],
        )
        open_browser.assert_called_once_with(self.controller.ui_url)

    def test_default_package_layout_uses_uppercase_manifest_and_config_runtime_env(self):
        self.assertEqual(self.controller.manifest_path, (self.root / "RELEASE-MANIFEST.json").resolve())
        self.assertEqual(self.controller.config_path, (self.root / "config" / "runtime.env").resolve())

    def test_base_archive_blank_config_can_be_configured_then_started(self):
        self.config.write_text(
            "PI_PROVIDER=opencode\nPI_MODEL=deepseek-v4-flash\nPI_API_KEY=\n",
            encoding="utf-8",
        )
        with patch.dict(os.environ, {"LOCALAPPDATA": str(self.local)}, clear=False), patch(
            "launcher.runtime_env.getpass.getpass", return_value="configured-key-for-test"
        ):
            self.controller.configure()
        configured = RuntimeEnv.load(self.config)
        self.assertEqual(configured.api_key, "configured-key-for-test")

        ready = self.matching_health()
        with patch("launcher.process_control.subprocess.Popen") as spawn, patch.object(
            self.controller, "_health", side_effect=[None, ready]
        ), patch("launcher.process_control.webbrowser.open"), patch(
            "launcher.process_control.psutil.Process",
            return_value=FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe")),
        ):
            spawned = Mock(pid=101)
            spawned.poll.return_value = None
            spawn.return_value = spawned
            self.assertEqual(self.controller.start()["status"], "started")

    def test_start_removes_record_when_child_exits_before_health(self):
        with patch("launcher.process_control.subprocess.Popen") as spawn, patch.object(self.controller, "_health", return_value=None):
            spawned = Mock(pid=101)
            spawned.poll.return_value = 1
            spawn.return_value = spawned
            with patch("launcher.process_control.psutil.Process", return_value=FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))), self.assertRaisesRegex(RuntimeError, "退出"):
                self.controller.start()
        self.assertFalse(self.controller.instance_path.exists())
        spawned.terminate.assert_called_once_with()
        spawned.wait.assert_called_once()

    def test_start_removes_record_and_child_on_health_timeout(self):
        with patch("launcher.process_control.subprocess.Popen") as spawn, patch.object(self.controller, "_health", return_value=None):
            spawned = Mock(pid=101)
            spawned.poll.return_value = None
            spawn.return_value = spawned
            with patch("launcher.process_control.psutil.Process", return_value=FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))), self.assertRaisesRegex(RuntimeError, "超时"):
                self.controller.start()
        self.assertFalse(self.controller.instance_path.exists())
        spawned.terminate.assert_called_once_with()
        spawned.wait.assert_called_once()

    def test_start_removes_record_when_health_is_a_foreign_listener(self):
        foreign = {"ok": True, "instance_id": "foreign", "git_commit": "foreign"}
        with patch("launcher.process_control.subprocess.Popen") as spawn, patch.object(self.controller, "_health", side_effect=[None, foreign]):
            spawned = Mock(pid=101)
            spawned.poll.return_value = None
            spawn.return_value = spawned
            with patch("launcher.process_control.psutil.Process", return_value=FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))), self.assertRaisesRegex(RuntimeError, "端口|identity"):
                self.controller.start()
        self.assertFalse(self.controller.instance_path.exists())
        spawned.terminate.assert_called_once_with()
        spawned.wait.assert_called_once()

    def test_start_removes_record_when_listener_is_not_a_health_endpoint(self):
        with patch("launcher.process_control.subprocess.Popen") as spawn, patch.object(
            self.controller, "_health", side_effect=[None, RuntimeError("not health")]
        ):
            spawned = Mock(pid=101)
            spawned.poll.return_value = None
            spawn.return_value = spawned
            with patch("launcher.process_control.psutil.Process", return_value=FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))), self.assertRaisesRegex(RuntimeError, "非本生产台"):
                self.controller.start()
        self.assertFalse(self.controller.instance_path.exists())

    def test_start_rejects_wrong_health_identity_fields_and_cleans_child(self):
        for field, value in (("app_id", "other-app"), ("portable", False), ("release_version", "other-release")):
            with self.subTest(field=field):
                foreign = self.matching_health(**{field: value})
                with patch("launcher.process_control.subprocess.Popen") as spawn, patch.object(self.controller, "_health", side_effect=[None, foreign]):
                    spawned = Mock(pid=101)
                    spawned.poll.return_value = None
                    spawn.return_value = spawned
                    with patch("launcher.process_control.psutil.Process", return_value=FakeProcess(exe=str(self.root / "runtime" / "python" / "python.exe"))), self.assertRaisesRegex(RuntimeError, "端口|identity"):
                        self.controller.start()
                self.assertFalse(self.controller.instance_path.exists())
                spawned.terminate.assert_called_once_with()
                spawned.wait.assert_called_once()


if __name__ == "__main__":
    unittest.main()
