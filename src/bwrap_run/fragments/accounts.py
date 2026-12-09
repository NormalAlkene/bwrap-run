"""Account database entries for the sandbox user."""

import grp
import os
import pwd

from bwrap_run.api import Context
from bwrap_run.errors import ConfigurationError


def _passwd_line(account: pwd.struct_passwd, home_dir: str) -> str:
    return (
        f"{account.pw_name}:{account.pw_passwd}:{account.pw_uid}:"
        f"{account.pw_gid}:{account.pw_gecos}:{home_dir}:{account.pw_shell}\n"
    )


def _group_line(group: grp.struct_group) -> str:
    members = ",".join(group.gr_mem)
    return f"{group.gr_name}:{group.gr_passwd}:{group.gr_gid}:{members}\n"


def configure(ctx: Context) -> None:
    try:
        account = pwd.getpwuid(os.getuid())
    except KeyError as exc:
        raise ConfigurationError(
            f"cannot find uid {os.getuid()} in the account database"
        ) from exc
    try:
        group = grp.getgrgid(os.getgid())
    except KeyError as exc:
        raise ConfigurationError(
            f"cannot find gid {os.getgid()} in the account database"
        ) from exc

    home_dir = str(ctx.sandbox_home_path())
    passwd_text = _passwd_line(account, home_dir)
    group_text = _group_line(group)
    if group.gr_gid != 65534:
        group_text += "nogroup:x:65534:\n"

    ctx.bind_data(passwd_text.encode("utf-8"), "/etc/passwd", mode="ro")
    ctx.bind_data(group_text.encode("utf-8"), "/etc/group", mode="ro")
