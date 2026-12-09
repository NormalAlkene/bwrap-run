from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from bwrap_run.fragments import mount_homelocal, mount_system, mount_workdir

from _helpers import make_context, make_root


class FragmentTests(unittest.TestCase):
    def test_mount_system_sets_path_before_homelocal(self) -> None:
        root = make_root(self)
        (root / ".local" / "bin").mkdir(parents=True)
        (root / ".local" / "lib").mkdir(parents=True)

        ctx = make_context(host_real_home=str(root))
        mount_system.configure(ctx)
        mount_homelocal.configure(ctx)

        self.assertEqual(
            ctx.env.get("PATH"),
            "/sandbox/home/.local/bin:/usr/local/bin:/usr/bin:/bin",
        )
        destinations = {
            str(mount.destination)
            for mount in ctx._mounts
            if hasattr(mount, "destination")
        }
        self.assertIn("/sandbox/home/.local/bin", destinations)
        self.assertIn("/sandbox/home/.local/lib", destinations)

    def test_homelocal_does_not_add_missing_bin(self) -> None:
        ctx = make_context(host_real_home="/host/home")
        mount_system.configure(ctx)
        mount_homelocal.configure(ctx)
        self.assertEqual(
            ctx.env.get("PATH"),
            "/usr/local/bin:/usr/bin:/bin",
        )

    def test_workdir_readonly_flag(self) -> None:
        ctx = make_context()
        with patch.dict(os.environ, {"CWD_IS_READONLY": "1"}, clear=False):
            mount_workdir.configure(ctx)
        mount = ctx._mounts[-1]
        self.assertEqual(mount.mode, "ro")  # type: ignore[union-attr]
        self.assertEqual(mount.destination, Path.cwd().resolve())  # type: ignore[union-attr]

    def test_workdir_default_is_writable(self) -> None:
        ctx = make_context()
        with patch.dict(os.environ, {"CWD_IS_READONLY": "0"}, clear=False):
            mount_workdir.configure(ctx)
        mount = ctx._mounts[-1]
        self.assertEqual(mount.mode, "rw")  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
