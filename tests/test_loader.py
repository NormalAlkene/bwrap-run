from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

from bwrap_run.errors import ProfileError
from bwrap_run.fragments import env_userinfo as packaged_env_userinfo
from bwrap_run.loader import (
    default_profile_roots,
    list_profiles,
    load_profile,
    resolve_profile,
    resolve_profile_path,
)

from _helpers import EXAMPLES_ROOT, make_context, make_root, write_text


class LoaderTests(unittest.TestCase):
    def test_resolve_package_and_precedence(self) -> None:
        first = make_root(self)
        second = make_root(self)
        write_text(first / "hello" / "__init__.py", "def configure(ctx):\n    pass\n")
        write_text(second / "hello.py", "def configure(ctx):\n    pass\n")

        resolved = resolve_profile("hello", [first, second])
        self.assertEqual(resolved.entry, first / "hello" / "__init__.py")
        self.assertEqual(resolved.package_dir, first / "hello")
        self.assertEqual(resolved.root, first)

    def test_resolve_single_file(self) -> None:
        root = make_root(self)
        write_text(root / "hello.py", "def configure(ctx):\n    pass\n")
        resolved = resolve_profile("hello", [root])
        self.assertEqual(resolved.entry, root / "hello.py")
        self.assertIsNone(resolved.package_dir)

    def test_resolve_missing_profile(self) -> None:
        root = make_root(self)
        with self.assertRaises(ProfileError):
            resolve_profile("hello", [root])

    def test_resolve_invalid_name(self) -> None:
        root = make_root(self)
        for name in ("Hello", "hello-world", "1hello", ""):
            with self.subTest(name=name):
                with self.assertRaises(ProfileError):
                    resolve_profile(name, [root])

    def test_resolve_directory_without_init(self) -> None:
        root = make_root(self)
        (root / "hello").mkdir()
        with self.assertRaises(ProfileError):
            resolve_profile("hello", [root])

    def test_resolve_ambiguous_profile(self) -> None:
        root = make_root(self)
        write_text(root / "hello" / "__init__.py", "def configure(ctx):\n    pass\n")
        write_text(root / "hello.py", "def configure(ctx):\n    pass\n")
        with self.assertRaises(ProfileError):
            resolve_profile("hello", [root])

    def test_load_package_and_relative_import(self) -> None:
        root = make_root(self)
        package = root / "hello"
        write_text(
            package / "__init__.py",
            "from .fragments import helper\n\n"
            "def configure(ctx):\n"
            "    helper.apply(ctx)\n",
        )
        write_text(package / "fragments" / "__init__.py", "")
        write_text(
            package / "fragments" / "helper.py",
            "def apply(ctx):\n"
            "    ctx.env.set('FROM_FRAGMENT', 'yes')\n",
        )

        resolved = resolve_profile("hello", [root])
        module = load_profile(resolved)
        self.assertEqual(Path(module.__file__), package / "__init__.py")
        self.assertIn(module.__name__, sys.modules)
        self.assertFalse((package / "__pycache__").exists())

        ctx = make_context()
        module.configure(ctx)
        self.assertEqual(ctx.env.get("FROM_FRAGMENT"), "yes")

    def test_dataclass_forward_reference(self) -> None:
        root = make_root(self)
        write_text(
            root / "hello" / "__init__.py",
            "from dataclasses import dataclass\n\n"
            "@dataclass\n"
            "class Node:\n"
            "    value: int = 1\n"
            "    next: 'Node | None' = None\n\n"
            "def configure(ctx):\n"
            "    ctx.env.set('NODE_VALUE', str(Node().value))\n",
        )
        module = load_profile(resolve_profile("hello", [root]))
        ctx = make_context()
        module.configure(ctx)
        self.assertEqual(ctx.env.get("NODE_VALUE"), "1")

    def test_missing_configure(self) -> None:
        root = make_root(self)
        write_text(root / "hello" / "__init__.py", "VALUE = 1\n")
        module_or_error = None
        with self.assertRaises(ProfileError):
            module_or_error = load_profile(resolve_profile("hello", [root]))
        self.assertIsNone(module_or_error)

    def test_duplicate_load(self) -> None:
        root = make_root(self)
        write_text(root / "hello" / "__init__.py", "def configure(ctx):\n    pass\n")
        resolved = resolve_profile("hello", [root])
        load_profile(resolved)
        with self.assertRaises(ProfileError):
            load_profile(resolved)

    def test_explicit_package_path(self) -> None:
        root = make_root(self)
        package = root / "hello"
        write_text(package / "__init__.py", "def configure(ctx):\n    pass\n")
        resolved = resolve_profile_path(package)
        self.assertEqual(resolved.entry, package / "__init__.py")
        module = load_profile(resolved)
        self.assertTrue(callable(module.configure))

    def test_explicit_file_path(self) -> None:
        root = make_root(self)
        profile = root / "hello.py"
        write_text(profile, "def configure(ctx):\n    pass\n")
        resolved = resolve_profile_path(profile)
        self.assertEqual(resolved.entry, profile)
        load_profile(resolved)

    def test_trust_rejects_group_writable_root(self) -> None:
        root = make_root(self)
        write_text(root / "hello" / "__init__.py", "def configure(ctx):\n    pass\n")
        self.addCleanup(os.chmod, root, 0o700)
        os.chmod(root, 0o777)
        resolved = resolve_profile("hello", [root])
        with self.assertRaises(ProfileError):
            load_profile(resolved)

    def test_trust_rejects_group_writable_submodule(self) -> None:
        root = make_root(self)
        package = root / "hello"
        write_text(package / "__init__.py", "from . import helper\n")
        helper = package / "helper.py"
        write_text(helper, "VALUE = 1\n")
        self.addCleanup(os.chmod, helper, 0o644)
        os.chmod(helper, 0o666)
        resolved = resolve_profile("hello", [root])
        with self.assertRaises(ProfileError):
            load_profile(resolved)

    def test_list_profiles(self) -> None:
        first = make_root(self)
        second = make_root(self)
        write_text(first / "alpha" / "__init__.py", "def configure(ctx):\n    pass\n")
        write_text(second / "alpha.py", "def configure(ctx):\n    pass\n")
        write_text(second / "beta.py", "def configure(ctx):\n    pass\n")

        listings = list_profiles([first, second])
        alphas = [listing for listing in listings if listing.name == "alpha"]
        betas = [listing for listing in listings if listing.name == "beta"]
        self.assertEqual(len(alphas), 2)
        self.assertFalse(alphas[0].shadowed)
        self.assertTrue(alphas[1].shadowed)
        self.assertEqual(len(betas), 1)
        self.assertFalse(betas[0].shadowed)

    def test_example_omp_profile_resolves(self) -> None:
        resolved = resolve_profile("omp", [EXAMPLES_ROOT])
        self.assertEqual(resolved.package_dir, EXAMPLES_ROOT / "omp")
        self.assertTrue((resolved.package_dir / "sandbox-agent-prompt.md").is_file())

    def test_symlinked_fragment_outside_root(self) -> None:
        root = make_root(self)
        package = root / "hello"
        write_text(
            package / "__init__.py",
            "from . import env_userinfo\n\n"
            "def configure(ctx):\n"
            "    env_userinfo.configure(ctx)\n",
        )
        target = Path(packaged_env_userinfo.__file__).resolve()
        (package / "env_userinfo.py").symlink_to(target)

        module = load_profile(resolve_profile("hello", [root]))
        ctx = make_context()
        module.configure(ctx)
        self.assertIsNotNone(ctx.env.get("USER"))
        self.assertIsNotNone(ctx.env.get("LOGNAME"))

    def test_symlink_to_group_writable_target_is_rejected(self) -> None:
        root = make_root(self)
        package = root / "hello"
        write_text(
            package / "__init__.py",
            "from . import linked\n",
        )
        target = package / "target.py"
        write_text(target, "VALUE = 1\n")
        self.addCleanup(os.chmod, target, 0o644)
        os.chmod(target, 0o666)
        link = package / "linked.py"
        link.symlink_to(target)

        with self.assertRaises(ProfileError):
            load_profile(resolve_profile("hello", [root]))

    def test_symlinked_directory_is_rejected(self) -> None:
        root = make_root(self)
        package = root / "hello"
        write_text(package / "__init__.py", "def configure(ctx):\n    pass\n")
        external = root / "external"
        external.mkdir()
        (package / "linked-dir").symlink_to(external, target_is_directory=True)

        with self.assertRaises(ProfileError):
            load_profile(resolve_profile("hello", [root]))

    def test_default_roots_honors_xdg(self) -> None:
        root = make_root(self)
        old = os.environ.get("XDG_CONFIG_HOME")
        try:
            os.environ["XDG_CONFIG_HOME"] = str(root)
            roots = default_profile_roots([])
        finally:
            if old is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = old
        self.assertEqual(roots[0], root / "bwrap-run" / "profiles")
        self.assertEqual(roots[1], Path("/usr/share/bwrap-run/profiles"))
        self.assertEqual(len(roots), 2)


if __name__ == "__main__":
    unittest.main()
