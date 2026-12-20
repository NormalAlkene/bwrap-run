from __future__ import annotations

import os
import stat
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from bwrap_run.inspect_fmt import format_inspect
from bwrap_run.runner import materialize_argv

from _helpers import make_context


class RunnerAndInspectTests(unittest.TestCase):
    def test_preview_argv_is_pure_and_uses_memfd_placeholder(self) -> None:
        ctx = make_context()
        ctx.bind_data("secret payload\n", "/etc/payload")
        ctx.share_net()
        ctx.disable_userns()
        plan = ctx.build()

        argv = plan.preview_argv()
        self.assertEqual(argv[0], "bwrap")
        self.assertIn("--unshare-all", argv)
        self.assertIn("--share-net", argv)
        self.assertIn("--unshare-user", argv)
        self.assertIn("--disable-userns", argv)
        self.assertLess(argv.index("--unshare-user"), argv.index("--disable-userns"))
        self.assertIn("--assert-userns-disabled", argv)
        self.assertIn("<memfd:/etc/payload>", argv)

    def test_materialize_creates_readable_memfd_and_closes_on_exit(self) -> None:
        ctx = make_context()
        ctx.bind_data(b"hello", "/etc/hello")
        plan = ctx.build()

        with ExitStack() as stack:
            argv = materialize_argv(plan, stack)
            idx = argv.index("--ro-bind-data")
            fd = int(argv[idx + 1])
            self.assertTrue(stat.S_ISREG(os.fstat(fd).st_mode))
            self.assertEqual(os.pread(fd, 64, 0), b"hello")

        with self.assertRaises(OSError):
            os.fstat(fd)

    def test_materialize_closes_first_memfd_if_second_fails(self) -> None:
        ctx = make_context()
        ctx.bind_data(b"first", "/etc/a")
        ctx.bind_data(b"second", "/etc/b")
        plan = ctx.build()

        created_fds: list[int] = []
        real_memfd = os.memfd_create

        def flaky_memfd(name: str, flags: int = 0) -> int:
            if created_fds:
                raise OSError("boom")
            fd = real_memfd(name, flags)
            created_fds.append(fd)
            return fd

        with patch("os.memfd_create", side_effect=flaky_memfd):
            with self.assertRaises(OSError), ExitStack() as stack:
                materialize_argv(plan, stack)

        self.assertEqual(len(created_fds), 1)
        with self.assertRaises(OSError):
            os.fstat(created_fds[0])

    def test_inspect_redacts_secrets_by_default(self) -> None:
        ctx = make_context()
        ctx.env.set("GEMINI_API_KEY", "super-secret-value")
        ctx.env.set("TERM", "xterm-256color")
        ctx.bind_data("abc", "/etc/abc")
        plan = ctx.build()

        redacted = format_inspect(plan)
        self.assertIn("GEMINI_API_KEY", redacted)
        self.assertNotIn("super-secret-value", redacted)
        self.assertIn("<REDACTED>", redacted)
        self.assertIn("xterm-256color", redacted)
        self.assertIn("(3 bytes)", redacted)

        revealed = format_inspect(plan, show_secrets=True, show_data=True)
        self.assertIn("super-secret-value", revealed)
        self.assertIn("'abc'", revealed)


if __name__ == "__main__":
    unittest.main()
