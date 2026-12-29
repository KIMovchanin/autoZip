from __future__ import annotations

from .app import AutoZipApp
from .theme import enable_dpi_awareness


def run_app() -> None:
    enable_dpi_awareness()
    app = AutoZipApp()
    app.mainloop()


__all__ = ["AutoZipApp", "run_app"]
