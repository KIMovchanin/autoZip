"""autoZip application package."""

from __future__ import annotations

APP_NAME = "autoZip"
__version__ = "2.0.0"


def run_app() -> None:
    """Launch the autoZip desktop interface."""
    from .ui import run_app as _run_app

    _run_app()


__all__ = ["APP_NAME", "__version__", "run_app"]
