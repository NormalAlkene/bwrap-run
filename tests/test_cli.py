from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from bwrap_run.cli import main

from _helpers import EXAMPLES_ROOT, make_root, write_text


class CliTests(unittest.TestCase):
    def _profile(self) -> tuple:
        root = make_root(self)
        package = root / "hello"
        write_text(
            package / "__init__.py",
            "from bwrap_run.api import Context\n\n"
            "def configure(ctx: Context) -> None:\n"
            "    ctx.env.set('HELLO', '1')\n"
            "    ctx.env.set('PATH', '/usr/local/bin:/usr/bin:/bin')\n"
            "    ctx.env.prepend('PATH', '/custom/bin', sep=':')\n"
            "    ctx.bind_data(b'payload\\n', '/etc/payload')\n",
        )
        return root, package

    def test_print_args(self) -> None:
        root, _ = self._profile()
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(
                [
                    "--profiles",
                    str(root),
                    "--profile",
                    "hello",
                    "--home",
                    "tmpfs",
                    "--sandbox-home-path",
                    "/sandbox/home",
                    "--print-args",
                    "--",
                    "/usr/bin/true",
                ]
            )
        self.assertEqual(code, 0)
        argv = json.loads(output.getvalue())
        self.assertEqual(argv[0], "bwrap")
        self.assertIn("--clearenv", argv)
        self.assertIn("HELLO", argv)
        self.assertIn("/etc/payload", argv)
        setenv = {
            argv[index + 1]: argv[index + 2]
            for index, value in enumerate(argv)
            if value == "--setenv"
        }
        self.assertTrue(setenv["PATH"].startswith("/custom/bin:"))
        self.assertIn("/usr/bin", setenv["PATH"])
        self.assertEqual(argv[-2:], ["--", "/usr/bin/true"])

    def test_print_args_with_profile_path(self) -> None:
        _, package = self._profile()
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(
                [
                    "--profile-path",
                    str(package),
                    "--home",
                    "tmpfs",
                    "--sandbox-home-path",
                    "/sandbox/home",
                    "--print-args",
                    "--",
                    "/usr/bin/true",
                ]
            )
        self.assertEqual(code, 0)
        argv = json.loads(output.getvalue())
        self.assertEqual(argv[-2:], ["--", "/usr/bin/true"])

    def test_list_profiles(self) -> None:
        root, package = self._profile()
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["--profiles", str(root), "--list-profiles"])
        self.assertEqual(code, 0)
        text = output.getvalue()
        self.assertIn("hello", text)
        self.assertIn(str(package), text)

    def test_example_omp_print_args(self) -> None:
        root = make_root(self)
        (root / ".bun").mkdir()
        (root / ".omp").mkdir()

        output = io.StringIO()
        with patch.dict(os.environ, {"HOME": str(root)}, clear=False):
            with redirect_stdout(output):
                code = main(
                    [
                        "--profiles",
                        str(EXAMPLES_ROOT),
                        "--profile",
                        "omp",
                        "--home",
                        "tmpfs",
                        "--sandbox-home-path",
                        "/sandbox/home",
                        "--print-args",
                        "--",
                        "/usr/bin/true",
                    ]
                )

        self.assertEqual(code, 0)
        argv = json.loads(output.getvalue())
        self.assertIn("--share-net", argv)
        self.assertIn(str(root / ".bun"), argv)
        self.assertIn(str(root / ".omp"), argv)
        self.assertIn("/sandbox/home/.bun", argv)
        self.assertIn("/sandbox/home/.omp", argv)
        self.assertIn("/sandbox/home/.npmrc", argv)
        self.assertIn("/etc/passwd", argv)
        self.assertIn("/etc/group", argv)
        self.assertIn("--ro-bind-data", argv)

        setenv = {
            argv[index + 1]: argv[index + 2]
            for index, value in enumerate(argv)
            if value == "--setenv"
        }
        self.assertEqual(setenv["HOME"], "/sandbox/home")
        self.assertTrue(
            setenv["PATH"].startswith("/sandbox/home/.bun/bin:")
        )

    def test_home_options_are_required(self) -> None:
        _, package = self._profile()
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(["--profile-path", str(package), "--", "/usr/bin/true"])
        self.assertEqual(caught.exception.code, 2)

    def test_tmpfs_rejects_host_home_path(self) -> None:
        _, package = self._profile()
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(
                    [
                        "--profile-path",
                        str(package),
                        "--home",
                        "tmpfs",
                        "--sandbox-home-path",
                        "/sandbox/home",
                        "--host-home-path",
                        "/tmp",
                        "--",
                        "/usr/bin/true",
                    ]
                )
        self.assertEqual(caught.exception.code, 2)

    def test_missing_profile(self) -> None:
        root = make_root(self)
        error = io.StringIO()
        with redirect_stderr(error):
            code = main(
                [
                    "--profiles",
                    str(root),
                    "--profile",
                    "missing",
                    "--",
                    "/usr/bin/true",
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("not found", error.getvalue())

    def test_invalid_combination(self) -> None:
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(["--list-profiles", "--profile", "hello"])
        self.assertEqual(caught.exception.code, 2)

    def test_missing_command(self) -> None:
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                main(["--profiles", str(make_root(self)), "--profile", "hello"])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
