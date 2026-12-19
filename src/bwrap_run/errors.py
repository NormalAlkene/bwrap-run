"""User-facing exception hierarchy."""

from __future__ import annotations


class BwrapRunError(Exception):
    """Base class for errors reported cleanly without a traceback."""


class ConfigurationError(BwrapRunError):
    """A profile or CLI invocation produced an invalid sandbox configuration."""


class SecurityError(ConfigurationError):
    """A sandbox configuration violated PathGuard or another security invariant."""


class ProfileError(BwrapRunError):
    """A profile or user feature could not be resolved, trusted, or loaded."""


class LaunchError(BwrapRunError):
    """The target executable or bwrap process could not be started."""
