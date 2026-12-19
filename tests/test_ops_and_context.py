from __future__ import annotations

import unittest
from pathlib import Path

from bwrap_run import ConfigurationError, Context, Home, SecurityError
from bwrap_run.ops import BindOp, DevBindOp, DevOp, ExtraArgsOp, RemountRoOp, TmpfsOp

from _helpers import make_context, make_host, make_profile


class ContextAndOpsTests(unittest.TestCase):
    def test_topological_mount_order_and_remount_ro(self) -> None:
        ctx = make_context()
        # Intentionally register descendants before ancestors.
        ctx.dev_bind("/dev/nvidia0", optional=True)
        ctx.remount_ro("/host/home/projects/demo/.git")
        ctx.bind("/host/home/projects/demo", mode="rw")
        ctx.bind_data("hello\n", "/sandbox/home/.omp/agent/APPEND_SYSTEM.md")
        ctx.dev("/dev")
        ctx.extra_args("--hostname", "demo")

        plan = ctx.build()
        ops = plan.ops

        dev_idx = next(i for i, o in enumerate(ops) if isinstance(o, DevOp))
        nvidia_idx = next(i for i, o in enumerate(ops) if isinstance(o, DevBindOp))
        home_idx = next(
            i for i, o in enumerate(ops) if isinstance(o, TmpfsOp) and o.destination == Path("/sandbox/home")
        )
        prompt_idx = next(i for i, o in enumerate(ops) if o.owner == "profile" and hasattr(o, "data"))
        remount_idx = next(i for i, o in enumerate(ops) if isinstance(o, RemountRoOp))
        extra_idx = next(i for i, o in enumerate(ops) if isinstance(o, ExtraArgsOp))

        self.assertLess(dev_idx, nvidia_idx)
        self.assertLess(home_idx, prompt_idx)
        self.assertGreater(remount_idx, prompt_idx)
        self.assertGreater(extra_idx, remount_idx)

    def test_normalized_duplicate_destination_is_rejected(self) -> None:
        ctx = make_context()
        ctx.bind("/etc/hosts", "/etc/target")
        with self.assertRaises(ConfigurationError):
            ctx.bind_data("x", "/etc/../etc/target")

    def test_home_destination_is_reserved(self) -> None:
        ctx = make_context(home=Home.tmpfs("/sandbox/home"))
        with self.assertRaises(ConfigurationError):
            ctx.bind("/tmp/other", "/sandbox/home")

    def test_replace_allows_explicit_override(self) -> None:
        ctx = make_context()
        ctx.bind("/etc/hosts", "/etc/target", mode="ro")
        ctx.bind_data("override\n", "/etc/target", mode="ro", replace=True)
        plan = ctx.build()
        matches = [o for o in plan.ops if getattr(o, "destination", None) == Path("/etc/target")]
        self.assertEqual(len(matches), 1)

    def test_idempotent_and_conflicting_flags(self) -> None:
        ctx = make_context()
        ctx.share_net()
        ctx.share_net()  # idempotent
        with self.assertRaises(ConfigurationError):
            ctx.isolate_net()

        ctx.disable_userns()
        ctx.disable_userns()  # idempotent
        with self.assertRaises(ConfigurationError):
            ctx.allow_userns()

        ctx.hostname("box1")
        ctx.hostname("box1")
        with self.assertRaises(ConfigurationError):
            ctx.hostname("box2")

        ctx.chdir("/work")
        ctx.chdir("/work")
        with self.assertRaises(ConfigurationError):
            ctx.chdir("/other")

    def test_home_spec_validation_and_pinned_override(self) -> None:
        with self.assertRaises(ConfigurationError):
            Home.tmpfs("/")
        with self.assertRaises(ConfigurationError):
            Home.tmpfs("/usr/home")
        with self.assertRaises(ConfigurationError):
            Home.tmpfs("/sandbox/home", size=0)

        pinned = Home.tmpfs("/pinned/home", size=1024)
        ctx = Context(host=make_host(), profile=make_profile(), pinned_home=pinned)
        # First profile set_home yields silently to pinned CLI override.
        ctx.set_home(Home.bind("/profile/home"))
        self.assertEqual(ctx.home.sandbox_path, Path("/pinned/home"))
        self.assertEqual(ctx.env.get("HOME"), "/pinned/home")
        # Second profile set_home still fails.
        with self.assertRaises(ConfigurationError):
            ctx.set_home(Home.tmpfs("/another/home"))

    def test_bind_home_defaults_to_profile_default_home_dir(self) -> None:
        profile = make_profile(default_home_dir="/data/homes/demo")
        ctx = Context(host=make_host(), profile=profile)
        ctx.set_home(Home.bind("/home/alice"))
        plan = ctx.build()
        self.assertEqual(plan.home.host_path, Path("/data/homes/demo"))
        self.assertTrue(plan.create_default_home)
        self.assertIn(
            BindOp("rw", Path("/data/homes/demo"), Path("/home/alice"), False, "home"),
            plan.ops,
        )

    def test_path_guard_rules(self) -> None:
        host = make_host(home="/host/home")
        ctx = make_context(host=host)

        # forbid_all exact
        with self.assertRaises(SecurityError):
            ctx.bind(host.home, mode="ro")
        # subdirectory is allowed
        ctx.bind(host.home / "projects" / "app", mode="rw")

        # forbid_all subtree (credentials)
        with self.assertRaises(SecurityError):
            ctx.bind(host.home / ".ssh", mode="ro")

        # forbid_rw allows ro but blocks rw
        ctx.bind(host.config_dir, mode="ro")
        with self.assertRaises(SecurityError):
            ctx.bind(host.config_dir, "/sandbox/cfg", mode="rw")

        # explicit escape hatch works
        ctx.bind(host.config_dir, "/sandbox/cfg-unsafe", mode="rw", allow_unsafe=True)

        # dynamic forbid_path
        ctx.forbid_path("/host/secret", mode="all")
        with self.assertRaises(SecurityError):
            ctx.bind("/host/secret/file", mode="ro")


if __name__ == "__main__":
    unittest.main()
