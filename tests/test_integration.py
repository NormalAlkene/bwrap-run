from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from _helpers import make_root, write_text

SRC = Path(__file__).resolve().parents[1] / "src"

MINIMAL_BWRAP = [
    "bwrap",
    "--ro-bind",
    "/usr",
    "/usr",
    "--ro-bind-try",
    "/bin",
    "/bin",
    "--ro-bind-try",
    "/lib",
    "/lib",
    "--ro-bind-try",
    "/lib64",
    "/lib64",
    "--proc",
    "/proc",
    "--dev",
    "/dev",
    "--tmpfs",
    "/tmp",
    "--clearenv",
    "--",
    "/usr/bin/true",
]


@unittest.skipUnless(shutil.which("bwrap"), "bwrap is not installed")
class IntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        probe = subprocess.run(
            MINIMAL_BWRAP,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if probe.returncode != 0:
            reason = (probe.stderr or probe.stdout).strip() or f"exit {probe.returncode}"
            self.skipTest(f"bubblewrap cannot create a sandbox here: {reason}")

    def test_generated_file_is_visible_in_sandbox(self) -> None:
        root = make_root(self)
        package = root / "hello"
        write_text(
            package / "__init__.py",
            "from bwrap_run.api import Context\n"
            "from bwrap_run.fragments import (\n"
            "    env_userinfo, mount_homelocal, mount_runtime, mount_system,\n"
            "    mount_tmp, mount_workdir,\n"
            ")\n\n"
            "def configure(ctx: Context) -> None:\n"
            "    env_userinfo.configure(ctx)\n"
            "    mount_system.configure(ctx)\n"
            "    mount_homelocal.configure(ctx)\n"
            "    mount_runtime.configure(ctx)\n"
            "    mount_tmp.configure(ctx)\n"
            "    mount_workdir.configure(ctx)\n"
            "    ctx.bind_data(b'integration\\n', '/etc/message')\n",
        )
        env = os.environ.copy()
        env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "bwrap_run",
                "--profile-path",
                str(package),
                "--home",
                "tmpfs",
                "--sandbox-home-path",
                "/sandbox/home",
                "--",
                "/usr/bin/cat",
                "/etc/message",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "integration\n")


if __name__ == "__main__":
    unittest.main()
