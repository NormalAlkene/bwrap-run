from __future__ import annotations

import unittest
from pathlib import Path

from bwrap_run.errors import ConfigurationError

from _helpers import make_context


class ContextTests(unittest.TestCase):
    def test_home_paths_are_read_only_methods(self) -> None:
        ctx = make_context()
        self.assertEqual(ctx.sandbox_home_path(), Path("/sandbox/home"))
        self.assertIsNone(ctx.host_bind_home_path())
        self.assertEqual(ctx.host_real_home_path(), Path("/host/home"))
        self.assertEqual(ctx.env.get("HOME"), "/sandbox/home")

    def test_bind_records_mount(self) -> None:
        ctx = make_context()
        ctx.bind("ro", "/host/a", "/sandbox/a", optional=True)
        self.assertEqual(len(ctx._mounts), 1)
        mount = ctx._mounts[0]
        self.assertEqual(mount.mode, "ro")  # type: ignore[union-attr]
        self.assertEqual(str(mount.source), "/host/a")  # type: ignore[union-attr]
        self.assertEqual(str(mount.destination), "/sandbox/a")  # type: ignore[union-attr]
        self.assertTrue(mount.optional)  # type: ignore[union-attr]

    def test_bind_requires_absolute_paths(self) -> None:
        ctx = make_context()
        with self.assertRaises(ConfigurationError):
            ctx.bind("ro", "relative", "/sandbox")
        with self.assertRaises(ConfigurationError):
            ctx.bind("ro", "/host", "relative")

    def test_bind_rejects_invalid_mode(self) -> None:
        ctx = make_context()
        with self.assertRaises(ConfigurationError):
            ctx.bind("readonly", "/host", "/sandbox")  # type: ignore[arg-type]

    def test_duplicate_destination_is_error(self) -> None:
        ctx = make_context()
        ctx.bind("ro", "/host/a", "/sandbox/a")
        with self.assertRaises(ConfigurationError):
            ctx.bind_data(b"data", "/sandbox/a")

    def test_bind_data_accepts_bytes_like(self) -> None:
        ctx = make_context()
        ctx.bind_data(bytearray(b"abc"), "/sandbox/abc", mode="rw")
        mount = ctx._mounts[0]
        self.assertEqual(mount.data, b"abc")  # type: ignore[union-attr]
        self.assertEqual(mount.mode, "rw")  # type: ignore[union-attr]

    def test_bind_data_rejects_text(self) -> None:
        ctx = make_context()
        with self.assertRaises(ConfigurationError):
            ctx.bind_data("text", "/sandbox/text")  # type: ignore[arg-type]

    def test_raw_arguments_are_strings(self) -> None:
        ctx = make_context()
        ctx.bwrap("--share-net", "--hostname", "demo")
        self.assertEqual(tuple(ctx._extra_args), ("--share-net", "--hostname", "demo"))
        with self.assertRaises(ConfigurationError):
            ctx.bwrap("--x", 1)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
