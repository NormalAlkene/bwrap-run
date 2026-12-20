from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

from bwrap_run import ConfigurationError, ProfileError
from bwrap_run.config import load_app_config
from bwrap_run.loader import (
    BUILTIN_PROFILES_DIR,
    ProfileLoader,
    ProfileResolver,
    TrustPolicy,
    default_profile_roots,
)

from _helpers import make_context, make_dir, make_host, make_root, write_text


class LoaderAndConfigTests(unittest.TestCase):
    def test_resolve_precedence_and_errors(self) -> None:
        r1 = make_root(self)
        r2 = make_root(self)
        write_text(r1 / "alpha" / "__init__.py", "def configure(ctx):\n    pass\n")
        write_text(r2 / "alpha.py", "def configure(ctx):\n    pass\n")

        resolved = ProfileResolver.resolve("alpha", [r1, r2])
        self.assertEqual(resolved.entry, r1 / "alpha" / "__init__.py")

        with self.assertRaises(ProfileError):
            ProfileResolver.resolve("Bad-Name", [r1])
        with self.assertRaises(ProfileError):
            ProfileResolver.resolve("missing", [r1])

        make_dir(r1 / "noinit")
        with self.assertRaises(ProfileError):
            ProfileResolver.resolve("noinit", [r1])

        write_text(r1 / "alpha.py", "def configure(ctx):\n    pass\n")
        with self.assertRaises(ProfileError):
            ProfileResolver.resolve("alpha", [r1])

    def test_symlinked_profile_dir_is_rejected(self) -> None:
        root = make_root(self)
        real = make_dir(root / "real")
        write_text(real / "__init__.py", "def configure(ctx):\n    pass\n")
        link = root / "linked"
        link.symlink_to(real, target_is_directory=True)

        with self.assertRaises(ProfileError):
            ProfileResolver.resolve("linked", [root])
        with self.assertRaises(ProfileError):
            ProfileResolver.resolve_path(link)

    def test_trust_skips_pycache_and_git_and_rejects_world_writable(self) -> None:
        root = make_root(self)
        pkg = make_dir(root / "hello")
        write_text(pkg / "__init__.py", "def configure(ctx):\n    pass\n")
        # World-writable __pycache__ and .git must be ignored!
        cache_dir = make_dir(pkg / "__pycache__", mode=0o777)
        write_text(cache_dir / "x.pyc", "x", mode=0o666)
        git_dir = make_dir(pkg / ".git", mode=0o777)
        write_text(git_dir / "HEAD", "ref", mode=0o666)

        resolved = ProfileResolver.resolve("hello", [root])
        TrustPolicy.check_profile(resolved)

        bad = write_text(pkg / "bad.py", "X = 1\n", mode=0o666)
        with self.assertRaises(ProfileError):
            TrustPolicy.check_profile(resolved)
        os.chmod(bad, 0o644)

    def test_load_restores_dont_write_bytecode_and_cleans_on_failure(self) -> None:
        root = make_root(self)
        write_text(root / "broken.py", "raise RuntimeError('boom')\n")
        resolved = ProfileResolver.resolve("broken", [root])

        old_flag = sys.dont_write_bytecode
        before_modules = set(sys.modules.keys())
        with self.assertRaises(RuntimeError):
            ProfileLoader.load(resolved)
        self.assertEqual(sys.dont_write_bytecode, old_flag)
        self.assertEqual(set(sys.modules.keys()) - before_modules, set())

    def test_user_namespace_shared_feature_import(self) -> None:
        root = make_root(self)
        features_dir = make_dir(root / "features")
        write_text(
            features_dir / "custom_feat.py",
            "from dataclasses import dataclass\n\n"
            "@dataclass(frozen=True, slots=True)\n"
            "class CustomGreeting:\n"
            "    name: str = 'custom_greeting'\n"
            "    def apply(self, ctx):\n"
            "        ctx.env.set('GREETING', 'hi')\n",
        )
        profiles_dir = make_dir(root / "profiles")
        write_text(
            profiles_dir / "demo.py",
            "from bwrap_run.user.custom_feat import CustomGreeting\n\n"
            "def configure(ctx):\n"
            "    ctx.use(CustomGreeting())\n",
        )

        resolved = ProfileResolver.resolve("demo", [profiles_dir])
        module = ProfileLoader.load(resolved, feature_roots=[features_dir], allow_reload=True)
        ctx = make_context()
        module.configure(ctx)
        self.assertEqual(ctx.env.get("GREETING"), "hi")

    def test_apps_toml_parsing(self) -> None:
        root = make_root(self)
        toml_path = write_text(
            root / "apps.toml",
            "[shims]\n"
            'agy = "agy"\n'
            'python3 = "pydev"\n\n'
            "[security]\n"
            'forbid_all = ["~/.password-store"]\n'
            'forbid_rw = ["/opt/custom"]\n',
        )
        host = make_host(home=root, config_dir=root)
        cfg = load_app_config(host, path=toml_path)
        self.assertEqual(cfg.shims["python3"], "pydev")
        self.assertEqual(cfg.forbid_all, (root / ".password-store",))
        self.assertEqual(cfg.forbid_rw, (Path("/opt/custom"),))

    def test_hyphenated_profile_names_resolve_and_load(self) -> None:
        root = make_root(self)
        write_text(
            root / "minimal-network.py",
            "from bwrap_run import Home\n"
            "def configure(ctx):\n"
            "    ctx.set_home(Home.tmpfs('/home/anonymous'))\n",
        )
        resolved = ProfileResolver.resolve("minimal-network", [root])
        self.assertEqual(resolved.name, "minimal-network")
        module = ProfileLoader.load(resolved, allow_reload=True)
        self.assertTrue(callable(module.configure))

        with self.assertRaises(ProfileError):
            ProfileResolver.resolve("Bad-Name", [root])

    def test_builtin_profiles_root_and_user_shadowing(self) -> None:
        root = make_root(self)
        cfg_dir = make_dir(root / ".config" / "bwrap-run")
        host = make_host(home=root, config_dir=cfg_dir)

        roots = default_profile_roots(host)
        self.assertEqual(roots[-1], BUILTIN_PROFILES_DIR.resolve())

        listings = {item.name: item for item in ProfileResolver.list_profiles(roots)}
        self.assertIn("minimal", listings)
        self.assertIn("minimal-network", listings)
        self.assertFalse(listings["minimal"].shadowed)

        user_profiles = make_dir(cfg_dir / "profiles")
        write_text(
            user_profiles / "minimal.py",
            "from bwrap_run import Home\n"
            "def configure(ctx):\n"
            "    ctx.set_home(Home.tmpfs('/custom/minimal'))\n",
        )
        resolved = ProfileResolver.resolve("minimal", roots)
        self.assertEqual(resolved.root, user_profiles.resolve())

        bad = write_text(root / "bad.toml", "[shims\ninvalid")
        with self.assertRaises(ConfigurationError):
            load_app_config(host, path=bad)


if __name__ == "__main__":
    unittest.main()
