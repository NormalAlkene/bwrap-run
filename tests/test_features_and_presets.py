from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from bwrap_run import SecurityError, features, presets
from bwrap_run.ops import BindOp, DataBindOp, DevBindOp, SymlinkOp

from _helpers import make_context, make_dir, make_host, make_root, write_text


class FeaturesAndPresetsTests(unittest.TestCase):
    def test_system_and_home_local_order_independent(self) -> None:
        root = make_root(self)
        make_dir(root / ".local" / "bin")
        make_dir(root / ".local" / "lib")

        ctx = make_context(host=make_host(home=root, cwd=make_dir(root / "work")))
        # Apply HomeLocal BEFORE SystemDirs — still produces correct PATH order!
        ctx.use(features.system.HomeLocal(), features.system.SystemDirs())
        self.assertEqual(
            ctx.env.get("PATH"),
            "/sandbox/home/.local/bin:/usr/local/bin:/usr/bin:/bin",
        )

    def test_accounts_includes_root_user_and_nobody(self) -> None:
        ctx = make_context()
        ctx.use(features.system.Accounts())
        plan = ctx.build()
        data_ops = {op.destination: op.data.decode() for op in plan.ops if isinstance(op, DataBindOp)}
        passwd = data_ops[Path("/etc/passwd")]
        group = data_ops[Path("/etc/group")]
        self.assertIn("alice:", passwd)
        self.assertIn("root:x:0:0:", passwd)
        self.assertIn("nobody:x:65534:65534:", passwd)
        self.assertIn("nogroup:x:65534:", group)

    def test_workdir_auto_readonly_and_rejects_system_dir(self) -> None:
        root = make_root(self)
        work = make_dir(root / "proj")

        ctx_ro = make_context(
            host=make_host(home=root, cwd=work, environ={"CWD_IS_READONLY": "1"})
        )
        ctx_ro.use(features.system.Workdir())
        plan_ro = ctx_ro.build()
        self.assertEqual(plan_ro.chdir, work)
        bind_ro = [o for o in plan_ro.ops if getattr(o, "destination", None) == work][0]
        self.assertEqual(bind_ro.mode, "ro")  # type: ignore[union-attr]

        ctx_etc = make_context(host=make_host(home=root, cwd=Path("/etc/ssl")))
        with self.assertRaises(SecurityError):
            ctx_etc.use(features.system.Workdir())

    def test_proxy_features_include_all_proxy_and_no_example_com(self) -> None:
        ctx = make_context(
            host=make_host(environ={"http_proxy": "http://127.0.0.1:8080"})
        )
        ctx.use(features.net.ProxyFromHost())
        self.assertEqual(ctx.env.get("http_proxy"), "http://127.0.0.1:8080")
        self.assertNotIn("example.com", ctx.env.get("no_proxy") or "")

        ctx2 = make_context()
        ctx2.use(features.net.FixedProxy("socks5h://127.0.0.1:9870"))
        self.assertEqual(ctx2.env.get("ALL_PROXY"), "socks5h://127.0.0.1:9870")
        self.assertEqual(ctx2.env.get("all_proxy"), "socks5h://127.0.0.1:9870")

    def test_go_uses_go_build_default_and_does_not_pollute_goproxy(self) -> None:
        root = make_root(self)
        make_dir(root / "go" / "bin")
        ctx = make_context(host=make_host(home=root, cwd=make_dir(root / "proj")))
        with patch("shutil.which", return_value=None):
            ctx.use(features.toolchains.Go())
        self.assertEqual(ctx.env.get("GOCACHE"), "/sandbox/home/.cache/go-build")
        self.assertIsNone(ctx.env.get("GOPROXY"))
        self.assertIn("/sandbox/home/go/bin", ctx.env.get("PATH") or "")

    def test_rust_exposes_cargo_bin_and_defaults_ro(self) -> None:
        root = make_root(self)
        make_dir(root / ".cargo" / "bin")
        make_dir(root / ".cargo" / "registry")
        ctx = make_context(host=make_host(home=root, cwd=make_dir(root / "proj")))
        ctx.use(features.toolchains.Rust())
        plan = ctx.build()
        self.assertEqual(ctx.env.get("PATH"), "/sandbox/home/.cargo/bin")
        reg = [o for o in plan.ops if getattr(o, "destination", None) == Path("/sandbox/home/.cargo/registry")][0]
        self.assertEqual(reg.mode, "ro")  # type: ignore[union-attr]

    def test_lean_defaults_ro_and_adds_path(self) -> None:
        root = make_root(self)
        make_dir(root / ".elan" / "bin")
        ctx = make_context(host=make_host(home=root, cwd=make_dir(root / "proj")))
        ctx.use(features.toolchains.Lean())
        plan = ctx.build()
        elan = [o for o in plan.ops if getattr(o, "destination", None) == Path("/sandbox/home/.elan")][0]
        self.assertEqual(elan.mode, "ro")  # type: ignore[union-attr]
        self.assertEqual(ctx.env.get("PATH"), "/sandbox/home/.elan/bin")

    def test_node_skips_missing_npmrc_and_filters_secrets(self) -> None:
        root = make_root(self)
        ctx_empty = make_context(host=make_host(home=root, cwd=make_dir(root / "proj")))
        ctx_empty.use(features.toolchains.Node())
        plan_empty = ctx_empty.build()
        self.assertFalse(
            any(getattr(o, "destination", None) == Path("/sandbox/home/.npmrc") for o in plan_empty.ops)
        )

        write_text(
            root / ".npmrc",
            "registry=https://registry.npmjs.org/\n"
            "@scope:registry=https://registry.example.com/\n"
            "//registry.example.com/:_authToken=secret\n",
        )
        ctx = make_context(host=make_host(home=root, cwd=make_dir(root / "proj2")))
        ctx.use(features.toolchains.Node())
        plan = ctx.build()
        npmrc = [o for o in plan.ops if isinstance(o, DataBindOp) and o.destination == Path("/sandbox/home/.npmrc")][0]
        self.assertEqual(
            npmrc.data.decode(),
            "registry=https://registry.npmjs.org/\n@scope:registry=https://registry.example.com/\n",
        )

    def test_pip_uv_latex_fonts_gpu_kvm_agents_security(self) -> None:
        root = make_root(self)
        proj = make_dir(root / "proj")
        make_dir(proj / ".git")
        ctx = make_context(host=make_host(home=root, cwd=proj))
        ctx.use(
            features.toolchains.Pip(),
            features.toolchains.Uv(),
            features.toolchains.Latex(),
            features.desktop.Fonts(),
            features.devices.Gpu(),
            features.devices.Kvm(),
            features.agents.SharedAgents(),
            features.security.ReadOnlyPaths(".git"),
        )
        plan = ctx.build()
        self.assertTrue(any(isinstance(o, DevBindOp) and o.destination == Path("/dev/kvm") for o in plan.ops))
        self.assertTrue(any(isinstance(o, DevBindOp) and o.destination == Path("/dev/dri") for o in plan.ops))
        for sys_path in ("/sys/dev/char", "/sys/devices", "/sys/bus/pci", "/sys/class/drm", "/sys/module"):
            self.assertTrue(
                any(
                    isinstance(o, BindOp)
                    and o.destination == Path(sys_path)
                    and o.mode == "ro"
                    and o.optional
                    for o in plan.ops
                ),
                f"missing ro optional BindOp for {sys_path}",
            )
        self.assertEqual(ctx.env.get("TEXMFHOME"), "/sandbox/home/texmf")

    def test_wayland_and_x11(self) -> None:
        root = make_root(self)
        rt = make_dir(root / "run")
        write_text(rt / "wayland-0", "")
        xauth = write_text(root / ".Xauthority", "cookie")
        ctx = make_context(
            host=make_host(
                home=root,
                cwd=make_dir(root / "proj"),
                environ={
                    "XDG_RUNTIME_DIR": str(rt),
                    "WAYLAND_DISPLAY": "wayland-0",
                    "XAUTHORITY": str(xauth),
                },
            )
        )
        ctx.use(features.desktop.Wayland(), features.desktop.X11())
        self.assertEqual(ctx.env.get("WAYLAND_DISPLAY"), "wayland-0")

    def test_agent_base_preset_and_symlink_verb(self) -> None:
        root = make_root(self)
        proj = make_dir(root / "proj")
        ctx = make_context(host=make_host(home=root, cwd=proj))
        ctx.symlink("usr/bin", "/bin-link")
        ctx.use(presets.agent_base(proxy=features.net.FixedProxy("http://127.0.0.1:7890")))
        plan = ctx.build()
        self.assertTrue(plan.share_net)
        self.assertEqual(ctx.env.get("HTTP_PROXY"), "http://127.0.0.1:7890")
        self.assertTrue(any(isinstance(o, SymlinkOp) for o in plan.ops))


if __name__ == "__main__":
    unittest.main()
