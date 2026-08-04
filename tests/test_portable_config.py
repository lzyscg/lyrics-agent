from __future__ import annotations

import json
import unittest

from app.config import LiteProfile, RoleProfile
from app.portable_config import PortableModelOverride


PROFILE = LiteProfile(
    profile_version="test-v1",
    name="test",
    roles={
        "supervisor": RoleProfile("opencode/deepseek-v4-pro", "medium", "supervisor", True),
        "generator": RoleProfile("opencode/deepseek-v4-pro", "high", "generator", True),
        "reviewer": RoleProfile("opencode/deepseek-v4-pro", "high", "reviewer", False),
    },
)


class PortableModelOverrideTests(unittest.TestCase):
    def test_valid_environment_locks_each_role_without_disclosing_key(self):
        override = PortableModelOverride.from_environ(
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "deepseek-v4-flash",
                "OPENCODE_API_KEY": "secret-for-test",
            }
        )

        self.assertIsNotNone(override)
        assert override is not None
        selected = override.selection(PROFILE.roles)
        self.assertEqual(
            selected["supervisor"],
            {"model": "opencode/deepseek-v4-flash", "thinking": "medium"},
        )
        self.assertEqual(selected["generator"]["thinking"], "high")
        self.assertEqual(selected["reviewer"]["thinking"], "high")
        self.assertNotIn("secret-for-test", json.dumps(override.public()))

    def test_absent_environment_disables_override(self):
        self.assertIsNone(PortableModelOverride.from_environ({}))

    def test_partial_or_invalid_environment_is_rejected_without_value_echo(self):
        cases = (
            {"PI_PORTABLE_MODE": "1"},
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "other-provider",
                "PI_MODEL": "deepseek-v4-flash",
                "OPENCODE_API_KEY": "secret-for-test",
            },
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "owner/model",
                "OPENCODE_API_KEY": "secret-for-test",
            },
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "bad\x00model",
                "OPENCODE_API_KEY": "secret-for-test",
            },
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "\ndeepseek-v4-flash",
                "OPENCODE_API_KEY": "secret-for-test",
            },
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "deepseek-v4-flash\n",
                "OPENCODE_API_KEY": "secret-for-test",
            },
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "deepseek\x7f-v4-flash",
                "OPENCODE_API_KEY": "secret-for-test",
            },
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "deepseek\x85-v4-flash",
                "OPENCODE_API_KEY": "secret-for-test",
            },
            {
                "PI_PORTABLE_MODE": "1",
                "PI_PROVIDER": "opencode",
                "PI_MODEL": "deepseek-v4-flash",
            },
        )

        for environ in cases:
            with self.subTest(environ=environ):
                with self.assertRaises(RuntimeError) as raised:
                    PortableModelOverride.from_environ(environ)
                self.assertNotIn("secret-for-test", str(raised.exception))
                self.assertNotIn("other-provider", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
