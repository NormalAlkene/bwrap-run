from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from bwrap_run.cli import main
from bwrap_run.config import AppConfig
from bwrap_run.shim import list_shims, resolve_real_executable, sync_shims

from _helpers import EXAMPLES_ROOT, make_dir, make_root, write_text


class CliAndShimTests(unittest.TestCase):
    def _env(self, root: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = {
            "HOME": str(root),
            "XDG_CONFIG_HOME": str(root / ".config"),
            "XDG_DATA_HOME": str(root / ".local" / "share"),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        }
        if extra:
            env.update(extra)
        return env

    def test_example_omp_inspect_and_print_args(self) -> None:
        root = make_root(self)
        make_dir(root / ".bun" / "bin")
        make_dir(root / ".omp")
        make_dir(root / "work")

        with (
            patch.dict(os.environ, self._env(root), clear=True),
            patch("pathlib.Path.cwd", return_value=root / "work"),
        ):
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(
                    ["--profile-path", str(EXAMPLES_ROOT / "omp"), "--inspect", "--", "/usr/bin/true"]
                )
            self.assertEqual(code, 0)
            self.assertIn("=== bwrap-run inspect ===", out.getvalue())
            self.assertIn("/home/anonymous", out.getvalue())

            out2 = io.StringIO()
            with redirect_stdout(out2):
                code2 = main(
                    ["--profile-path", str(EXAMPLES_ROOT / "omp"), "--print-args", "--", "/usr/bin/true"]
                )
            self.assertEqual(code2, 0)
            argv = json.loads(out2.getvalue())
            self.assertIn("--disable-userns", argv)
            self.assertIn("--share-net", argv)

    def test_home_override_and_list_profiles(self) -> None:
        root = make_root(self)
        profiles = make_dir(root / "profiles")
        write_text(
            profiles / "demo.py",
            "from bwrap_run import Home\n"
            "def configure(ctx):\n"
            "    ctx.set_home(Home.tmpfs('/default/home'))\n",
        )
        with patch.dict(os.environ, self._env(root), clear=True):
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["--profiles", str(profiles), "--list-profiles"])
            self.assertEqual(code, 0)
            self.assertIn("demo", out.getvalue())

            out2 = io.StringIO()
            with redirect_stdout(out2):
                code2 = main(
                    [
                        "--profiles",
                        str(profiles),
                        "--profile",
                        "demo",
                        "--home",
                        "tmpfs",
                        "--sandbox-home-path",
                        "/custom/home",
                        "--print-args",
                        "--",
                        "/usr/bin/true",
                    ]
                )
            self.assertEqual(code2, 0)
            argv = json.loads(out2.getvalue())
            self.assertIn("/custom/home", argv)
            self.assertNotIn("/default/home", argv)

    def test_shim_sync_and_recursion_safe_resolution(self) -> None:
        root = make_root(self)
        shims_dir = make_dir(root / "shims")
        real_bin = make_dir(root / "real_bin")
        launcher = write_text(root / "bwrap-run", "#!/bin/sh\n", mode=0o755)
        real_tool = write_text(real_bin / "mytool", "#!/bin/sh\n", mode=0o755)

        cfg = AppConfig(shims={"mytool": "mytool", "oldtool": "old"}, forbid_all=(), forbid_rw=())
        res1 = sync_shims(cfg, shims_dir=shims_dir, target_executable=launcher)
        self.assertEqual(res1.created, ("mytool", "oldtool"))

        cfg2 = AppConfig(shims={"mytool": "mytool"}, forbid_all=(), forbid_rw=())
        res2 = sync_shims(cfg2, shims_dir=shims_dir, target_executable=launcher)
        self.assertEqual(res2.removed, ("oldtool",))
        self.assertEqual(res2.unchanged, ("mytool",))
        self.assertEqual([n for n, _ in list_shims(shims_dir)], ["mytool"])

        path_env = f"{shims_dir}{os.pathsep}{real_bin}"
        found = resolve_real_executable(
            "mytool",
            shims_dir=shims_dir,
            path_env=path_env,
            self_executable=shims_dir / "mytool",
        )
        self.assertEqual(found, real_tool)

    def test_implicit_argv0_shim_dispatch_passes_all_flags(self) -> None:
        root = make_root(self)
        cfg_dir = make_dir(root / ".config" / "bwrap-run")
        profiles_dir = make_dir(cfg_dir / "profiles")
        data_dir = make_dir(root / ".local" / "share" / "bwrap-run")
        shims_dir = make_dir(data_dir / "shims")
        real_bin = make_dir(root / "real_bin")
        real_tool = write_text(real_bin / "mytool", "#!/bin/sh\n", mode=0o755)

        write_text(cfg_dir / "apps.toml", '[shims]\nmytool = "myprof"\n')
        write_text(
            profiles_dir / "myprof.py",
            "from bwrap_run import Home\n"
            "def configure(ctx):\n"
            "    ctx.set_home(Home.tmpfs('/sandbox/home'))\n",
        )

        env = self._env(
            root,
            extra={
                "PATH": f"{shims_dir}{os.pathsep}{real_bin}",
                "BWRAP_RUN_PRINT_ARGS": "1",
            },
        )
        out = io.StringIO()
        with patch.dict(os.environ, env, clear=True), redirect_stdout(out):
            # Even --help and --version must pass straight through to mytool!
            code = main(["--help", "--version"], prog=str(shims_dir / "mytool"))
        self.assertEqual(code, 0)
        argv = json.loads(out.getvalue())
        self.assertEqual(argv[-4:], ["--", str(real_tool), "--help", "--version"])

    def test_builtin_minimal_and_minimal_network_profiles(self) -> None:
        root = make_root(self)
        work = make_dir(root / "work")

        with (
            patch.dict(os.environ, self._env(root), clear=True),
            patch("pathlib.Path.cwd", return_value=work),
        ):
            list_out = io.StringIO()
            with redirect_stdout(list_out):
                code = main(["--list-profiles"])
            self.assertEqual(code, 0)
            self.assertIn("minimal", list_out.getvalue())
            self.assertIn("minimal-network", list_out.getvalue())

            min_out = io.StringIO()
            with redirect_stdout(min_out):
                code_min = main(["--profile", "minimal", "--print-args", "--", "/usr/bin/true"])
            self.assertEqual(code_min, 0)
            min_argv = json.loads(min_out.getvalue())
            self.assertIn("--unshare-user", min_argv)
            self.assertIn("--disable-userns", min_argv)
            self.assertIn("/home/anonymous", min_argv)
            self.assertIn(str(work), min_argv)
            self.assertNotIn("--share-net", min_argv)
            self.assertNotIn("USER", min_argv)
            self.assertNotIn("LOGNAME", min_argv)

            net_out = io.StringIO()
            with redirect_stdout(net_out):
                code_net = main(
                    ["--profile", "minimal-network", "--print-args", "--", "/usr/bin/true"]
                )
            self.assertEqual(code_net, 0)
            net_argv = json.loads(net_out.getvalue())
            self.assertIn("--unshare-user", net_argv)
            self.assertIn("--disable-userns", net_argv)
            self.assertIn("--share-net", net_argv)
            self.assertIn("/home/anonymous", net_argv)
            self.assertIn(str(work), net_argv)
            self.assertNotIn("USER", net_argv)
            self.assertNotIn("LOGNAME", net_argv)


if __name__ == "__main__":
    unittest.main()
