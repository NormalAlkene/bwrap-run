"""bwrap-run: a bubblewrap sandbox launcher driven by Python profiles."""

from __future__ import annotations

from . import features, presets
from .context import Context, Feature
from .env import Env
from .errors import (
    BwrapRunError,
    ConfigurationError,
    LaunchError,
    ProfileError,
    SecurityError,
)
from .guard import ForbidRule, PathGuard
from .home import Home, HomeSpec
from .host import HostEnv
from .plan import LaunchPlan, ProfileInfo

__version__ = "0.2.0"

__all__ = [
    "BwrapRunError",
    "ConfigurationError",
    "Context",
    "Env",
    "Feature",
    "ForbidRule",
    "Home",
    "HomeSpec",
    "HostEnv",
    "LaunchError",
    "LaunchPlan",
    "PathGuard",
    "ProfileError",
    "ProfileInfo",
    "SecurityError",
    "__version__",
    "features",
    "presets",
]
