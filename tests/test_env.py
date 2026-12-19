from __future__ import annotations

import unittest

from bwrap_run import ConfigurationError, Env


class EnvTests(unittest.TestCase):
    def test_set_and_owner_conflict_message(self) -> None:
        env = Env()
        with env.as_owner("proxy_from_host"):
            env.set("HTTP_PROXY", "http://a:1")
        self.assertEqual(env.get("HTTP_PROXY"), "http://a:1")
        self.assertEqual(env.owner_of("HTTP_PROXY"), "proxy_from_host")

        with env.as_owner("fixed_proxy"), self.assertRaises(ConfigurationError) as caught:
            env.set("HTTP_PROXY", "http://b:2")
        msg = str(caught.exception)
        self.assertIn("proxy_from_host", msg)
        self.assertIn("fixed_proxy", msg)

    def test_default_override_unset(self) -> None:
        env = Env()
        env.default("FOO", "one")
        env.default("FOO", "two")
        self.assertEqual(env.get("FOO"), "one")

        env.override("FOO", "three")
        self.assertEqual(env.get("FOO"), "three")

        env.unset("FOO")
        self.assertIsNone(env.get("FOO"))
        self.assertIsNone(env.owner_of("FOO"))

    def test_prepend_and_append(self) -> None:
        env = Env()
        env.append("PATH", "/usr/bin:/bin", sep=":")
        env.prepend("PATH", "/local/bin", sep=":")
        self.assertEqual(env.get("PATH"), "/local/bin:/usr/bin:/bin")

        env.set("EMPTY", "")
        env.append("EMPTY", "x", sep=":")
        self.assertEqual(env.get("EMPTY"), "x")

        env.override("EMPTY", "")
        env.prepend("EMPTY", "y", sep=":")
        self.assertEqual(env.get("EMPTY"), "y")

    def test_pass_from_host_uses_injected_environ(self) -> None:
        env = Env(host_environ={"PRESENT": "yes"})
        env.pass_from_host("PRESENT", "MISSING")
        self.assertEqual(env.get("PRESENT"), "yes")
        self.assertIsNone(env.get("MISSING"))

    def test_items_are_sorted(self) -> None:
        env = Env()
        env.set("ZED", "z")
        env.set("ALPHA", "a")
        self.assertEqual(env.items(), (("ALPHA", "a"), ("ZED", "z")))

    def test_invalid_names_and_values(self) -> None:
        env = Env()
        for name in ("", "1FOO", "FOO-BAR", "FOO BAR", "FOO=1"):
            with self.subTest(name=name), self.assertRaises(ConfigurationError):
                env.set(name, "value")
        with self.assertRaises(ConfigurationError):
            env.set("FOO", "a\x00b")
        with self.assertRaises(ConfigurationError):
            env.append("FOO", "x", sep=1)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
