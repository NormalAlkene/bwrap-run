from __future__ import annotations

import os
import stat
import unittest
from pathlib import Path

from bwrap_run.errors import ConfigurationError
from bwrap_run.runner import BASE_ARGS, build_launch, close_data_fds

from _helpers import make_context


def _setenv_pairs(argv: tuple[str, ...]) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for index, value in enumerate(argv):
        if value == "--setenv":
            pairs[argv[index + 1]] = argv[index + 2]
    return pairs


class RunnerTests(unittest.TestCase):
    def test_engine_adds_invariants_and_home(self) -> None:
        launch = build_launch(
            make_context(), ["/usr/bin/true"], cwd=Path("/tmp")
        )
        argv = launch.argv
        self.assertEqual(argv[0], "bwrap")
        self.assertEqual(argv[1 : 1 + len(BASE_ARGS)], BASE_ARGS)
        home_index = 1 + len(BASE_ARGS)
        self.assertEqual(
            argv[home_index : home_index + 2],
            ("--tmpfs", "/sandbox/home"),
        )
        self.assertNotIn("--bind", argv)
        self.assertNotIn("--ro-bind", argv)
        self.assertNotIn("--proc", argv)
        self.assertNotIn("--dev", argv)
        self.assertEqual(
            argv[-4:],
            ("--chdir", str(Path("/tmp")), "--", "/usr/bin/true"),
        )
        self.assertEqual(_setenv_pairs(argv), {"HOME": "/sandbox/home"})
        self.assertEqual(launch.data_fds, ())

    def test_bind_home(self) -> None:
        ctx = make_context(host_bind_home="/host/home")
        launch = build_launch(ctx, ["/usr/bin/true"], cwd=Path("/tmp"))
        argv = launch.argv
        home_index = 1 + len(BASE_ARGS)
        self.assertEqual(
            argv[home_index : home_index + 3],
            ("--bind", "/host/home", "/sandbox/home"),
        )

    def test_profile_environment_is_used(self) -> None:
        ctx = make_context()
        ctx.env.set("EXTRA", "value")
        launch = build_launch(ctx, ["/usr/bin/true"], cwd=Path("/tmp"))
        env = _setenv_pairs(launch.argv)
        self.assertEqual(env, {"HOME": "/sandbox/home", "EXTRA": "value"})

    def test_profile_mount_flags(self) -> None:
        ctx = make_context()
        ctx.bind("ro", "/host/ro", "/sandbox/ro")
        ctx.bind("rw", "/host/rw", "/sandbox/rw", optional=True)
        ctx.bind_data(b"payload", "/sandbox/data", mode="rw")
        launch = build_launch(ctx, ["/usr/bin/true"], cwd=Path("/tmp"))
        argv = list(launch.argv)
        self.assertEqual(
            argv[argv.index("--ro-bind") : argv.index("--ro-bind") + 3],
            ["--ro-bind", "/host/ro", "/sandbox/ro"],
        )
        self.assertEqual(
            argv[argv.index("--bind-try") : argv.index("--bind-try") + 3],
            ["--bind-try", "/host/rw", "/sandbox/rw"],
        )
        self.assertEqual(len(launch.data_fds), 1)
        fd = launch.data_fds[0]
        try:
            self.assertTrue(stat.S_ISREG(os.fstat(fd).st_mode))
            self.assertEqual(os.pread(fd, 100, 0), b"payload")
            data_index = argv.index("--bind-data")
            self.assertEqual(argv[data_index + 1], str(fd))
            self.assertEqual(argv[data_index + 2], "/sandbox/data")
        finally:
            close_data_fds(launch)

    def test_raw_args_precede_profile_mounts(self) -> None:
        ctx = make_context()
        ctx.bwrap("--share-net")
        ctx.bind("ro", "/host", "/sandbox")
        launch = build_launch(ctx, ["/usr/bin/true"], cwd=Path("/tmp"))
        argv = list(launch.argv)
        self.assertLess(argv.index("--share-net"), argv.index("--ro-bind"))

    def test_empty_command_is_rejected(self) -> None:
        with self.assertRaises(ConfigurationError):
            build_launch(make_context(), [], cwd=Path("/tmp"))

    def test_cwd_root_is_the_profiles_choice(self) -> None:
        launch = build_launch(
            make_context(), ["/usr/bin/true"], cwd=Path("/")
        )
        self.assertEqual(
            launch.argv[-4:],
            ("--chdir", str(Path("/")), "--", "/usr/bin/true"),
        )

    def test_data_fds_are_closed(self) -> None:
        ctx = make_context()
        ctx.bind_data(b"x", "/sandbox/x")
        launch = build_launch(ctx, ["/usr/bin/true"], cwd=Path("/tmp"))
        fd = launch.data_fds[0]
        close_data_fds(launch)
        with self.assertRaises(OSError):
            os.fstat(fd)


if __name__ == "__main__":
    unittest.main()
