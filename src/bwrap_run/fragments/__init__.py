"""Reusable profile configuration fragments.

Most modules expose ``configure(ctx)``.  Profiles can import these modules
directly from ``bwrap_run.fragments``, or symlink individual ``.py`` files into a
profile directory and import them relatively.

``home.py`` is a helper: its ``path(ctx)`` function returns the sandbox HOME
path.  The modules use only the public ``bwrap_run.api`` types and the standard
library, so they can be loaded under either the original package name or a
profile-local module name.
"""
