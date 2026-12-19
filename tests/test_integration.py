from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from _helpers import make_dir, make_root, write_text

SRC = Path(__file__).resolve().parents[1] / "src"

MINIMAL_BWRAP = [
    "bwrap",
    "--ro-bind", "/usr", "/usr",
    "--ro-bind-try", "/bin", "/bin",
    "--ro-bind-try", "/lib", "/lib",
    "--ro-bind-try", "/lib64", "/lib64",
    "--proc", "/proc",
    "--dev", "/dev",
    "--tmpfs", "/tmp",
    "--clearenv",
    "--",
    "/usr/bin/true",
]


@unittest.skipUnless(shutil.which("bwrap"), "bwrap is not installed")
class IntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        probe = subprocess.run(MINIMAL_BWRAP, capture_output=True, text=True, timeout=20)
        if probe.returncode != 0:
            reason = (probe.stderr or probe.stdout).strip() or f"exit {probe.returncode}"
            self.skipTest(f"bubblewrap cannot create a sandbox here: {reason}")

    def test_generated_file_is_visible_in_sandbox(self) -> None:
        root = make_root(self)
        profile = write_text(
            root / "hello.py",
            "from bwrap_run import Home, presets\n\n"
            "def configure(ctx):\n"
            "    ctx.set_home(Home.tmpfs('/sandbox/home'))\n"
            "    ctx.use(presets.standard())\n"
            "    ctx.bind_data('integration\\n', '/etc/message')\n",
        )
        work = make_dir(root / "work")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "bwrap_run",
                "--profile-path",
                str(profile),
                "--",
                "/usr/bin/cat",
                "/etc/message",
            ],
            cwd=work,
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "integration\n")


if __name__ == "__main__":
    unittest.main()
