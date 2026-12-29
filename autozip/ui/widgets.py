from __future__ import annotations

from collections.abc import Callable
import tkinter as tk

from .theme import COLORS, FONTS


class NeonButton(tk.Frame):
    """Crisp flat button with neon-green, secondary, danger, and ghost variants."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], None] | None = None,
        variant: str = "secondary",
        padx: int = 14,
        pady: int = 7,
        font: tuple | None = None,
        width: int | None = None,
        parent_bg: str | None = None,
    ) -> None:
        super().__init__(parent, bd=0, highlightthickness=1, cursor="hand2")
        self._command = command
        self._variant = variant
        self._enabled = True
        self._hovered = False
        self._pressed = False
        self._parent_bg = parent_bg or COLORS["bg_surface"]

        label_font = font or (FONTS["body_bold"] if variant in ("primary", "danger") else FONTS["small_bold"])
        self._label = tk.Label(
            self,
            text=text,
            font=label_font,
            padx=padx,
            pady=pady,
            bd=0,
            cursor="hand2",
        )
        if width is not None:
            self._label.configure(width=width)
        self._label.pack(fill="both", expand=True)

        for widget in (self, self._label):
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)
            widget.bind("<ButtonPress-1>", self._on_press)
            widget.bind("<ButtonRelease-1>", self._on_release)

        self._apply_colors()

    def _palette(self) -> tuple[str, str, str]:
        if not self._enabled:
            if self._variant == "ghost":
                return self._parent_bg, COLORS["text_muted"], self._parent_bg
            return COLORS["bg_elevated"], COLORS["text_muted"], COLORS["border"]

        if self._variant == "primary":
            if self._pressed:
                bg = COLORS["neon_pressed"]
            elif self._hovered:
                bg = COLORS["neon_hover"]
            else:
                bg = COLORS["neon"]
            return bg, COLORS["text_on_neon"], bg

        if self._variant == "danger":
            if self._pressed or self._hovered:
                return COLORS["danger_hover"], COLORS["danger"], COLORS["danger"]
            return COLORS["danger_bg"], COLORS["danger"], COLORS["danger_border"]

        if self._variant == "ghost":
            fg = COLORS["text_primary"] if self._hovered else COLORS["text_secondary"]
            bg = COLORS["bg_elevated"] if self._hovered else self._parent_bg
            return bg, fg, bg

        # secondary
        if self._pressed:
            return COLORS["neon_dim"], COLORS["neon"], COLORS["neon"]
        if self._hovered:
            return COLORS["bg_elevated_hover"], COLORS["neon"], COLORS["neon"]
        return COLORS["bg_elevated"], COLORS["text_primary"], COLORS["border"]

    def _apply_colors(self) -> None:
        bg, fg, border = self._palette()
        cursor = "hand2" if self._enabled else "arrow"
        self.configure(bg=bg, highlightbackground=border, highlightcolor=border, cursor=cursor)
        self._label.configure(bg=bg, fg=fg, cursor=cursor)

    def _on_enter(self, _event: tk.Event) -> None:
        self._hovered = True
        self._apply_colors()

    def _on_leave(self, _event: tk.Event) -> None:
        self._hovered = False
        self._pressed = False
        self._apply_colors()

    def _on_press(self, _event: tk.Event) -> None:
        if not self._enabled:
            return
        self._pressed = True
        self._apply_colors()

    def _on_release(self, event: tk.Event) -> None:
        was_pressed = self._pressed
        self._pressed = False
        self._apply_colors()
        if not self._enabled or not was_pressed:
            return
        if 0 <= event.x <= event.widget.winfo_width() and 0 <= event.y <= event.widget.winfo_height():
            if self._command is not None:
                self._command()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        if not enabled:
            self._hovered = False
            self._pressed = False
        self._apply_colors()

    def set_text(self, text: str) -> None:
        self._label.configure(text=text)

    def set_variant(self, variant: str) -> None:
        self._variant = variant
        self._apply_colors()


class SegmentedToggle(tk.Frame):
    """Dark pill switcher with neon-green active highlight."""

    def __init__(
        self,
        parent: tk.Misc,
        options: list[tuple[str, str]],
        initial: str,
        on_change: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            bg=COLORS["bg_root"],
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["border"],
            highlightthickness=1,
            padx=2,
            pady=2,
        )
        self._items = options
        self._value = initial
        self._enabled = True
        self._on_change = on_change
        self._segments: dict[str, tuple[tk.Frame, tk.Label, tk.Frame]] = {}

        for idx, (value, label_text) in enumerate(options):
            holder = tk.Frame(self, bg=COLORS["bg_root"], cursor="hand2")
            holder.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 2, 0))
            label = tk.Label(
                holder,
                text=label_text,
                font=FONTS["small_bold"],
                padx=14,
                pady=5,
                cursor="hand2",
            )
            label.pack(fill="both", expand=True)
            accent = tk.Frame(holder, height=2, bg=COLORS["bg_root"])
            accent.pack(fill="x", side="bottom")

            for widget in (holder, label, accent):
                widget.bind("<Button-1>", lambda _e, val=value: self._handle_click(val))

            self._segments[value] = (holder, label, accent)

        self._render()

    def _handle_click(self, value: str) -> None:
        if not self._enabled or value == self._value:
            return
        self.set(value, notify=True)

    def get(self) -> str:
        return self._value

    def set(self, value: str, notify: bool = True) -> None:
        if value not in self._segments:
            return
        changed = value != self._value
        self._value = value
        self._render()
        if notify and changed and self._on_change is not None:
            self._on_change(value)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self._render()

    def _render(self) -> None:
        cursor = "hand2" if self._enabled else "arrow"
        for value, (holder, label, accent) in self._segments.items():
            active = value == self._value
            if active:
                bg = COLORS["neon_dim"]
                fg = COLORS["neon"] if self._enabled else COLORS["text_secondary"]
                accent_color = COLORS["neon"] if self._enabled else COLORS["border_hover"]
            else:
                bg = COLORS["bg_root"]
                fg = COLORS["text_secondary"] if self._enabled else COLORS["text_muted"]
                accent_color = COLORS["bg_root"]

            holder.configure(bg=bg, cursor=cursor)
            label.configure(bg=bg, fg=fg, cursor=cursor)
            accent.configure(bg=accent_color)


class NeonProgressBar(tk.Canvas):
    """Minimal flat neon-green progress bar with state colors."""

    def __init__(self, parent: tk.Misc, height: int = 8) -> None:
        super().__init__(
            parent,
            height=height,
            bg=COLORS["bg_elevated"],
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["border"],
            bd=0,
        )
        self._fraction = 0.0
        self._state = "normal"
        self.bind("<Configure>", lambda _e: self._draw())

    def set_progress(self, fraction: float, state: str = "normal") -> None:
        self._fraction = max(0.0, min(1.0, fraction))
        self._state = state
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())

        if self._fraction <= 0.0:
            return

        color_map = {
            "normal": COLORS["neon"],
            "running": COLORS["neon"],
            "warning": COLORS["amber"],
            "error": COLORS["danger"],
        }
        fill = color_map.get(self._state, COLORS["neon"])
        bar_width = int(round(width * self._fraction))
        if bar_width > 0:
            self.create_rectangle(0, 0, bar_width, height, fill=fill, outline="")
