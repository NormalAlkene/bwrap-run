"""Basic user identity and login-shell environment."""

import os
import pwd

from bwrap_run.api import Context
from bwrap_run.errors import ConfigurationError


def configure(ctx: Context) -> None:
    try:
        account = pwd.getpwuid(os.getuid())
    except KeyError as exc:
        raise ConfigurationError(
            f"cannot find uid {os.getuid()} in the account database"
        ) from exc

    ctx.env.set("USER", account.pw_name)
    ctx.env.set("LOGNAME", account.pw_name)
    ctx.env.set("SHELL", account.pw_shell)
