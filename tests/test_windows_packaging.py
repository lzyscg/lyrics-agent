from __future__ import annotations

import unittest
from pathlib import Path


class WindowsPortablePackagingTests(unittest.TestCase):
    def test_embedded_python_bootstraps_pip_and_installs_pi_from_a_verified_offline_lock(self):
        root = Path(__file__).resolve().parents[1]
        builder = (root / "packaging" / "windows" / "build-portable.ps1").read_text(encoding="utf-8")

        self.assertIn("Lib/site-packages`nimport site", builder)
        self.assertIn("ExtractToDirectory($pipWheel, $privateSite)", builder)
        self.assertNotIn("PYTHONPATH", builder)
        self.assertIn("$npm cache add $piTarball --cache $npmCache", builder)
        self.assertIn("$npm ci --offline --ignore-scripts --no-audit --no-fund --cache $npmCache --prefix $piRoot", builder)
        self.assertNotIn("--no-package-lock", builder)


if __name__ == "__main__":
    unittest.main()
