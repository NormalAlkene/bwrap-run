"""User-facing exception types."""


class BwrapRunError(Exception):
    """Base class for errors that should be reported without a traceback."""


class ConfigurationError(BwrapRunError):
    """A profile produced an invalid sandbox configuration."""


class ProfileError(BwrapRunError):
    """A profile could not be resolved or loaded."""


class LaunchError(BwrapRunError):
    """The bwrap process could not be started."""
