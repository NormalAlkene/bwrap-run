from __future__ import annotations

import os
import pwd
import unittest
from pathlib import Path
from unittest.mock import patch

from bwrap_run.fragments import accounts, node
from examples.omp import prompt

from _helpers import make_context, make_root


class NpmrcTests(unittest.TestCase):
    def test_registry_lines_are_kept_and_secrets_are_dropped(self) -> None:
        text = (
            "registry=https://registry.npmjs.org/\n"
            "@scope:registry=https://registry.example.com/\n"
            "//registry.example.com/:_authToken=secret\n"
            "registry=https://user:pass@example.com/\n"
            "prefix=/usr/local\n"
        )
        filtered = node._filtered_npmrc(text)
        self.assertEqual(
            filtered,
            "registry=https://registry.npmjs.org/\n"
            "@scope:registry=https://registry.example.com/\n",
        )

    def test_missing_npmrc_produces_empty_file(self) -> None:
        self.assertEqual(node._filtered_npmrc(""), "")


class AccountsTests(unittest.TestCase):
    def test_passwd_home_is_replaced(self) -> None:
        account = pwd.getpwuid(os.getuid())
        line = accounts._passwd_line(account, "/sandbox/home")
        fields = line.rstrip("\n").split(":")
        self.assertEqual(len(fields), 7)
        self.assertEqual(fields[0], account.pw_name)
        self.assertEqual(fields[2], str(account.pw_uid))
        self.assertEqual(fields[5], "/sandbox/home")


class PromptTests(unittest.TestCase):
    def test_prompt_is_existing_content_plus_asset(self) -> None:
        root = make_root(self)
        agent_dir = root / ".omp" / "agent"
        agent_dir.mkdir(parents=True)
        target = agent_dir / "APPEND_SYSTEM.md"
        target.write_text("old content\n", encoding="utf-8")

        ctx = make_context(host_real_home=str(root))
        with patch.dict(os.environ, {"HOME": str(root)}, clear=False):
            prompt.configure(ctx)

        self.assertEqual(len(ctx._mounts), 1)
        mount = ctx._mounts[0]
        asset = prompt.PROMPT_ASSET.read_text(encoding="utf-8")
        self.assertEqual(mount.data, ("old content\n" + "\n" + asset).encode())  # type: ignore[union-attr]
        self.assertEqual(
            Path(mount.destination),  # type: ignore[union-attr]
            Path("/sandbox/home/.omp/agent/APPEND_SYSTEM.md"),
        )


if __name__ == "__main__":
    unittest.main()
