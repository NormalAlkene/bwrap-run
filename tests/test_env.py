from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from bwrap_run.api import Env
from bwrap_run.errors import ConfigurationError


class EnvTests(unittest.TestCase):
    def test_set_and_duplicate(self) -> None:
        env = Env()
        env.set("FOO", "one")
        self.assertEqual(env.get("FOO"), "one")
        with self.assertRaises(ConfigurationError):
            env.set("FOO", "two")

    def test_default_and_override(self) -> None:
        env = Env()
        env.default("FOO", "one")
        env.default("FOO", "two")
        self.assertEqual(env.get("FOO"), "one")
        env.override("FOO", "three")
        self.assertEqual(env.get("FOO"), "three")

    def test_append_and_prepend(self) -> None:
        env = Env()
        env.set("PATH", "/a")
        env.append("PATH", "/b", sep=":")
        env.prepend("PATH", "/c", sep=":")
        self.assertEqual(env.get("PATH"), "/c:/a:/b")

    def test_append_and_prepend_treat_empty_as_absent(self) -> None:
        env = Env()
        env.set("EMPTY", "")
        env.append("EMPTY", "x", sep=":")
        self.assertEqual(env.get("EMPTY"), "x")

        env.override("EMPTY", "")
        env.prepend("EMPTY", "y", sep=":")
        self.assertEqual(env.get("EMPTY"), "y")

    def test_items_are_sorted(self) -> None:
        env = Env()
        env.set("ZED", "z")
        env.set("ALPHA", "a")
        self.assertEqual(env.items(), (("ALPHA", "a"), ("ZED", "z")))

    def test_pass_from_host(self) -> None:
        with patch.dict(os.environ, {"BWRAP_RUN_TEST_VALUE": "present"}, clear=False):
            env = Env()
            env.pass_from_host("BWRAP_RUN_TEST_VALUE", "BWRAP_RUN_TEST_MISSING")
            self.assertEqual(env.get("BWRAP_RUN_TEST_VALUE"), "present")
            self.assertIsNone(env.get("BWRAP_RUN_TEST_MISSING"))

    def test_pass_from_host_duplicate_is_error(self) -> None:
        with patch.dict(os.environ, {"BWRAP_RUN_TEST_VALUE": "present"}, clear=False):
            env = Env()
            env.set("BWRAP_RUN_TEST_VALUE", "already")
            with self.assertRaises(ConfigurationError):
                env.pass_from_host("BWRAP_RUN_TEST_VALUE")

    def test_invalid_names(self) -> None:
        env = Env()
        for name in ("", "1FOO", "FOO-BAR", "FOO BAR", "FOO=1"):
            with self.subTest(name=name):
                with self.assertRaises(ConfigurationError):
                    env.set(name, "value")

    def test_invalid_values_and_separator(self) -> None:
        env = Env()
        with self.assertRaises(ConfigurationError):
            env.set("FOO", 1)  # type: ignore[arg-type]
        with self.assertRaises(ConfigurationError):
            env.set("FOO", "a\x00b")
        with self.assertRaises(ConfigurationError):
            env.append("FOO", "x", sep=1)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
