from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from queue import Empty, Queue
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .. import APP_NAME, __version__
from ..backends import detect_backends
from ..discovery import (
    SUPPORTED_FORMATS_DISPLAY,
    build_extraction_jobs,
    collect_archive_entries,
    format_size,
)
from ..engine import ExtractionEngine
from ..models import AppSettings, ArchiveEntry, ExtractionJob, ExtractionResult
from ..settings import load_settings, save_settings
from .theme import COLORS, FONTS, apply_dark_titlebar, configure_ttk_styles, resource_path
from .widgets import NeonButton, NeonProgressBar, SegmentedToggle
from .win_dnd import WindowsFileDropTarget


def _plural_archives(count: int) -> str:
    n = abs(count) % 100
    n1 = n % 10
    if 11 <= n <= 19:
        return f"{count} архивов"
    if n1 == 1:
        return f"{count} архив"
    if 2 <= n1 <= 4:
        return f"{count} архива"
    return f"{count} архивов"


def _plural_files(count: int) -> str:
    n = abs(count) % 100
    n1 = n % 10
    if 11 <= n <= 19:
        return f"{count} файлов"
    if n1 == 1:
        return f"{count} файл"
    if 2 <= n1 <= 4:
        return f"{count} файла"
    return f"{count} файлов"


def _common_parent(paths: Iterable[Path]) -> Path | None:
    parents = [str(p.parent) for p in paths]
    if not parents:
        return None
    try:
        return Path(os.path.commonpath(parents))
    except ValueError:
        return next(iter(paths)).parent


class AutoZipApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} v{__version__}")
        self.configure(bg=COLORS["bg_root"])
        self.minsize(820, 560)

        self._settings = load_settings()
        if self._settings.window_geometry:
            try:
                self.geometry(self._settings.window_geometry)
            except tk.TclError:
                self.geometry("980x680")
        else:
            self.geometry("980x680")

        self._load_icon()
        configure_ttk_styles(self)

        self.capabilities = detect_backends()

        # Core state
        self._entries: list[ArchiveEntry] = []
        self._source_roots: list[Path] = []
        self._ignored_count: int = 0
        self._jobs: list[ExtractionJob] = []
        self._results_by_path: dict[str, ExtractionResult] = {}
        self._job_by_path: dict[str, ExtractionJob] = {}
        self._row_status: dict[str, str] = {}
        self._running = False
        self._scanning = False
        self._scan_generation = 0
        self._engine: ExtractionEngine | None = None
        self._event_queue: Queue[dict] = Queue()
        self._dest_debounce_id: str | None = None
        self._poll_after_id: str | None = None
        self._run_started_at = 0.0
        self._run_total_bytes = 0
        self._run_done_bytes = 0
        self._run_completed_count = 0
        self._run_failed_count = 0
        self._run_cancelled_count = 0
        self._last_dest_hint: str | None = None

        # Tk variables
        max_cpus = max(2, os.cpu_count() or 2)
        default_workers = min(max_cpus, max(2, self._settings.parallel_workers))
        self.destination_var = tk.StringVar(value=self._settings.destination)
        self.recursive_var = tk.BooleanVar(value=self._settings.recursive)
        self.separate_folders_var = tk.BooleanVar(value=self._settings.separate_folders)
        self.parallel_workers_var = tk.IntVar(value=default_workers)
        self.queue_summary_var = tk.StringVar(value="Очередь пуста")
        self.status_var = tk.StringVar(value="Готово к работе. Добавьте архивы или перетащите папку.")

        self._build_ui(max_cpus)
        self._update_mode_controls(self._settings.mode)
        self._refresh_empty_state()
        self._update_action_states()

        self._dnd = WindowsFileDropTarget(self, self._handle_dropped_paths)
        self.after(20, self._post_init)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _post_init(self) -> None:
        apply_dark_titlebar(self)
        self._dnd.attach()

    def _load_icon(self) -> None:
        icon_file = resource_path("autozip_icon.ico")
        if icon_file.is_file():
            try:
                self.iconbitmap(str(icon_file))
            except tk.TclError:
                pass

    def _build_ui(self, max_cpus: int) -> None:
        root_frame = tk.Frame(self, bg=COLORS["bg_root"], padx=20, pady=16)
        root_frame.pack(fill="both", expand=True)
        root_frame.columnconfigure(0, weight=1)
        root_frame.rowconfigure(2, weight=1)

        # ── 1. Header Bar ────────────────────────────────────────────────────
        header = tk.Frame(root_frame, bg=COLORS["bg_root"])
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.columnconfigure(0, weight=1)

        brand_row = tk.Frame(header, bg=COLORS["bg_root"])
        brand_row.grid(row=0, column=0, sticky="w")
        tk.Label(
            brand_row,
            text=APP_NAME,
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            font=FONTS["title"],
        ).pack(side="left")
        tk.Label(
            brand_row,
            text=f" v{__version__[:3]} ",
            bg=COLORS["neon_dim"],
            fg=COLORS["neon"],
            font=FONTS["badge"],
            padx=5,
            pady=2,
        ).pack(side="left", padx=(10, 0), pady=(4, 0))

        tk.Label(
            header,
            text="Быстрая пакетная распаковка архивов",
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["subtitle"],
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        accel_name = self.capabilities.native_accelerator_name
        has_native = accel_name != "Python"
        badge_fg = COLORS["neon"] if has_native else COLORS["amber"]
        badge_bg = COLORS["neon_dim"] if has_native else COLORS["amber_bg"]
        badge_border = COLORS["border_hover"] if has_native else COLORS["amber_border"]
        badge_frame = tk.Frame(
            header,
            bg=badge_bg,
            highlightbackground=badge_border,
            highlightthickness=1,
            padx=10,
            pady=5,
        )
        badge_frame.grid(row=0, column=1, rowspan=2, sticky="e")
        tk.Label(
            badge_frame,
            text=f"●  {accel_name}",
            bg=badge_bg,
            fg=badge_fg,
            font=FONTS["small_bold"],
        ).pack()

        # ── 2. Unified Controls Card ─────────────────────────────────────────
        controls_card = tk.Frame(
            root_frame,
            bg=COLORS["bg_surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        controls_card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        controls_card.columnconfigure(1, weight=1)

        # Row 1: Source
        tk.Label(
            controls_card,
            text="Источник",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small_bold"],
            width=14,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        source_row = tk.Frame(controls_card, bg=COLORS["bg_surface"])
        source_row.grid(row=0, column=1, sticky="ew")
        self.add_files_btn = NeonButton(
            source_row,
            text="+  Архивы",
            command=self._choose_archives,
            variant="secondary",
            padx=12,
            pady=6,
        )
        self.add_files_btn.pack(side="left")

        self.add_folder_btn = NeonButton(
            source_row,
            text="+  Папка",
            command=self._choose_folder,
            variant="secondary",
            padx=12,
            pady=6,
        )
        self.add_folder_btn.pack(side="left", padx=(8, 12))

        self.recursive_cb = ttk.Checkbutton(
            source_row,
            text="Подпапки",
            variable=self.recursive_var,
            style="Neon.TCheckbutton",
            command=self._on_recursive_toggled,
        )
        self.recursive_cb.pack(side="left")

        tk.Label(
            source_row,
            text="Перетащите файлы или папку в окно",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="right")

        # Divider
        tk.Frame(controls_card, height=1, bg=COLORS["border"]).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=11
        )

        # Row 2: Destination
        tk.Label(
            controls_card,
            text="Куда распаковать",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small_bold"],
            width=14,
            anchor="w",
        ).grid(row=2, column=0, sticky="w")

        dest_row = tk.Frame(controls_card, bg=COLORS["bg_surface"])
        dest_row.grid(row=2, column=1, sticky="ew")
        dest_row.columnconfigure(0, weight=1)

        self._dest_entry_wrap = tk.Frame(
            dest_row,
            bg=COLORS["bg_elevated"],
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["neon"],
            highlightthickness=1,
        )
        self._dest_entry_wrap.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.dest_entry = tk.Entry(
            self._dest_entry_wrap,
            textvariable=self.destination_var,
            bg=COLORS["bg_elevated"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["neon"],
            selectbackground=COLORS["bg_select"],
            selectforeground=COLORS["neon"],
            relief="flat",
            bd=0,
            font=FONTS["body"],
        )
        self.dest_entry.pack(fill="x", padx=10, pady=6)
        self.dest_entry.bind(
            "<FocusIn>",
            lambda _e: self._dest_entry_wrap.configure(highlightbackground=COLORS["neon"]),
        )
        self.dest_entry.bind(
            "<FocusOut>",
            lambda _e: self._dest_entry_wrap.configure(highlightbackground=COLORS["border"]),
        )
        self.dest_entry.bind("<KeyRelease>", self._on_destination_changed)

        self.browse_btn = NeonButton(
            dest_row,
            text="Обзор",
            command=self._choose_destination,
            variant="secondary",
            padx=14,
            pady=6,
        )
        self.browse_btn.grid(row=0, column=1, padx=(0, 12))

        self.separate_cb = ttk.Checkbutton(
            dest_row,
            text="Отдельная папка",
            variable=self.separate_folders_var,
            style="Neon.TCheckbutton",
            command=self._rebuild_jobs,
        )
        self.separate_cb.grid(row=0, column=2)

        # Divider
        tk.Frame(controls_card, height=1, bg=COLORS["border"]).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=11
        )

        # Row 3: Mode
        tk.Label(
            controls_card,
            text="Режим",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small_bold"],
            width=14,
            anchor="w",
        ).grid(row=4, column=0, sticky="w")

        mode_row = tk.Frame(controls_card, bg=COLORS["bg_surface"])
        mode_row.grid(row=4, column=1, sticky="ew")

        self.mode_toggle = SegmentedToggle(
            mode_row,
            options=[("sequential", "Поочерёдно"), ("parallel", "Параллельно")],
            initial=self._settings.mode,
            on_change=self._update_mode_controls,
        )
        self.mode_toggle.pack(side="left")

        self._parallel_panel = tk.Frame(mode_row, bg=COLORS["bg_surface"])
        tk.Label(
            self._parallel_panel,
            text="Потоков:",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(side="left", padx=(14, 6))

        self.workers_spin = ttk.Spinbox(
            self._parallel_panel,
            from_=2,
            to=max_cpus,
            textvariable=self.parallel_workers_var,
            width=4,
            style="Neon.TSpinbox",
        )
        self.workers_spin.pack(side="left")

        warn_pill = tk.Frame(
            self._parallel_panel,
            bg=COLORS["amber_bg"],
            highlightbackground=COLORS["amber_border"],
            highlightthickness=1,
            padx=9,
            pady=4,
        )
        warn_pill.pack(side="left", padx=(12, 0))
        tk.Label(
            warn_pill,
            text="⚠  Высокая нагрузка на CPU и диск",
            bg=COLORS["amber_bg"],
            fg=COLORS["amber"],
            font=FONTS["small"],
        ).pack()

        # ── 3. Task Queue Section ────────────────────────────────────────────
        queue_section = tk.Frame(root_frame, bg=COLORS["bg_root"])
        queue_section.grid(row=2, column=0, sticky="nsew")
        queue_section.columnconfigure(0, weight=1)
        queue_section.rowconfigure(1, weight=1)

        queue_header = tk.Frame(queue_section, bg=COLORS["bg_root"])
        queue_header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        queue_header.columnconfigure(0, weight=1)

        tk.Label(
            queue_header,
            textvariable=self.queue_summary_var,
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["small_bold"],
        ).grid(row=0, column=0, sticky="w")

        queue_actions = tk.Frame(queue_header, bg=COLORS["bg_root"])
        queue_actions.grid(row=0, column=1, sticky="e")

        self.remove_btn = NeonButton(
            queue_actions,
            text="Убрать выбранные",
            command=self._remove_selected_archives,
            variant="ghost",
            padx=8,
            pady=3,
            parent_bg=COLORS["bg_root"],
        )
        self.remove_btn.pack(side="left", padx=(0, 4))

        self.clear_btn = NeonButton(
            queue_actions,
            text="Очистить",
            command=self._clear_queue,
            variant="ghost",
            padx=8,
            pady=3,
            parent_bg=COLORS["bg_root"],
        )
        self.clear_btn.pack(side="left")

        table_card = tk.Frame(
            queue_section,
            bg=COLORS["bg_surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        table_card.grid(row=1, column=0, sticky="nsew")
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(0, weight=1)

        columns = ("archive", "type", "size", "status")
        self.tree = ttk.Treeview(
            table_card,
            columns=columns,
            show="headings",
            style="Neon.Treeview",
            selectmode="extended",
        )
        self.tree.heading("archive", text="Архив", anchor="w")
        self.tree.heading("type", text="Формат", anchor="center")
        self.tree.heading("size", text="Размер", anchor="e")
        self.tree.heading("status", text="Статус", anchor="w")

        self.tree.column("archive", width=440, minwidth=220, stretch=True)
        self.tree.column("type", width=95, minwidth=75, anchor="center", stretch=False)
        self.tree.column("size", width=110, minwidth=85, anchor="e", stretch=False)
        self.tree.column("status", width=220, minwidth=150, anchor="w", stretch=False)

        self.tree.tag_configure("odd", background=COLORS["bg_surface"], foreground=COLORS["text_primary"])
        self.tree.tag_configure("even", background=COLORS["bg_row_alt"], foreground=COLORS["text_primary"])
        self.tree.tag_configure("queued", foreground=COLORS["text_secondary"])
        self.tree.tag_configure("running", foreground=COLORS["cyan"])
        self.tree.tag_configure("done", foreground=COLORS["neon"])
        self.tree.tag_configure("error", foreground=COLORS["danger"])
        self.tree.tag_configure("cancelled", foreground=COLORS["amber"])

        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<Delete>", lambda _e: self._remove_selected_archives())
        self.tree.bind("<Control-a>", self._select_all_rows)
        self.tree.bind("<Double-1>", self._on_row_double_click)

        scrollbar = ttk.Scrollbar(
            table_card,
            orient="vertical",
            command=self.tree.yview,
            style="Neon.Vertical.TScrollbar",
        )
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)

        # Empty State Overlay
        self._empty_overlay = tk.Frame(table_card, bg=COLORS["bg_surface"])
        inner_empty = tk.Frame(self._empty_overlay, bg=COLORS["bg_surface"])
        inner_empty.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            inner_empty,
            text="[ ↓ ]",
            bg=COLORS["bg_surface"],
            fg=COLORS["neon"],
            font=("Consolas", 20, "bold"),
        ).pack(pady=(0, 8))
        tk.Label(
            inner_empty,
            text="Перетащите архивы или папку сюда",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_primary"],
            font=FONTS["empty_title"],
        ).pack()
        tk.Label(
            inner_empty,
            text="или нажмите «+ Архивы» / «+ Папка»",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_secondary"],
            font=FONTS["empty_sub"],
        ).pack(pady=(4, 14))
        tk.Label(
            inner_empty,
            text=SUPPORTED_FORMATS_DISPLAY,
            bg=COLORS["bg_elevated"],
            fg=COLORS["neon"],
            font=FONTS["mono"],
            padx=12,
            pady=5,
        ).pack()
        tk.Label(
            inner_empty,
            text="Обычные файлы в папке автоматически игнорируются",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(pady=(10, 0))

        # ── 4. Bottom Action & Progress Bar ──────────────────────────────────
        footer = tk.Frame(root_frame, bg=COLORS["bg_root"])
        footer.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        footer.columnconfigure(0, weight=1)

        progress_col = tk.Frame(footer, bg=COLORS["bg_root"])
        progress_col.grid(row=0, column=0, sticky="ew", padx=(0, 16))
        progress_col.columnconfigure(0, weight=1)

        self.progress_bar = NeonProgressBar(progress_col, height=8)
        self.progress_bar.grid(row=0, column=0, sticky="ew")

        tk.Label(
            progress_col,
            textvariable=self.status_var,
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", pady=(6, 0))

        btn_col = tk.Frame(footer, bg=COLORS["bg_root"])
        btn_col.grid(row=0, column=1, sticky="e")

        self.open_dest_btn = NeonButton(
            btn_col,
            text="Открыть папку",
            command=self._open_destination_folder,
            variant="secondary",
            padx=14,
            pady=9,
            parent_bg=COLORS["bg_root"],
        )
        self.open_dest_btn.pack(side="left", padx=(0, 10))

        self.primary_btn = NeonButton(
            btn_col,
            text="▶  Распаковать",
            command=self._on_primary_action,
            variant="primary",
            padx=22,
            pady=9,
            parent_bg=COLORS["bg_root"],
        )
        self.primary_btn.pack(side="left")

    # ── UI Helpers & State ───────────────────────────────────────────────────

    def _update_mode_controls(self, mode: str) -> None:
        if mode == "parallel":
            self._parallel_panel.pack(side="left")
        else:
            self._parallel_panel.pack_forget()

    def _refresh_empty_state(self) -> None:
        if self._entries:
            self._empty_overlay.place_forget()
        else:
            self._empty_overlay.place(relx=0, rely=0.0, relwidth=1.0, relheight=1.0)
            self._empty_overlay.lift()

    def _update_action_states(self) -> None:
        idle = not self._running
        has_items = bool(self._entries)
        dest_text = self.destination_var.get().strip()
        dest_exists = bool(dest_text and Path(dest_text).is_dir())

        self.add_files_btn.set_enabled(idle)
        self.add_folder_btn.set_enabled(idle)
        self.browse_btn.set_enabled(idle)
        self.remove_btn.set_enabled(idle and has_items)
        self.clear_btn.set_enabled(idle and has_items)
        self.mode_toggle.set_enabled(idle)
        self.dest_entry.configure(state="normal" if idle else "disabled")
        self.recursive_cb.configure(state="normal" if idle else "disabled")
        self.separate_cb.configure(state="normal" if idle else "disabled")
        self.workers_spin.configure(state="normal" if idle else "disabled")
        self.open_dest_btn.set_enabled(dest_exists)

        if self._running:
            self.primary_btn.set_text("■  Отмена")
            self.primary_btn.set_variant("danger")
            self.primary_btn.set_enabled(True)
        else:
            self.primary_btn.set_text("▶  Распаковать")
            self.primary_btn.set_variant("primary")
            self.primary_btn.set_enabled(has_items and not self._scanning)

    def _update_queue_summary(self) -> None:
        if not self._entries:
            if self._ignored_count > 0:
                self.queue_summary_var.set(
                    f"Очередь пуста · пропущено {_plural_files(self._ignored_count)}"
                )
            else:
                self.queue_summary_var.set("Очередь пуста")
            return

        total_bytes = sum(entry.size_bytes for entry in self._entries)
        parts = [f"Очередь · {_plural_archives(len(self._entries))}", format_size(total_bytes)]
        if self._ignored_count > 0:
            parts.append(f"пропущено {_plural_files(self._ignored_count)}")
        has_rar = any(entry.archive_type == ".rar" for entry in self._entries)
        if has_rar and self.capabilities.seven_zip is None and self.capabilities.unrar is None:
            if self.capabilities.bsdtar is not None:
                parts.append("RAR через Windows Native")
            else:
                parts.append("RAR требует 7-Zip/WinRAR")
        self.queue_summary_var.set(" · ".join(parts))

    # ── Source Selection & Async Scanning ────────────────────────────────────

    def _choose_archives(self) -> None:
        if self._running:
            return
        filetypes = [
            (
                "Архивы",
                "*.zip *.7z *.rar *.tar *.tar.gz *.tar.bz2 *.tar.xz *.tar.zst *.tgz *.tbz2 *.txz *.tzst",
            ),
            ("Все файлы", "*.*"),
        ]
        raw_paths = filedialog.askopenfilenames(title="Выберите архивы", filetypes=filetypes)
        if not raw_paths:
            return
        self._ingest_paths([Path(p) for p in raw_paths], replace=False)

    def _choose_folder(self) -> None:
        if self._running:
            return
        selected = filedialog.askdirectory(title="Выберите папку с архивами")
        if not selected:
            return
        self._ingest_paths([Path(selected)], replace=False)

    def _handle_dropped_paths(self, paths: list[Path]) -> None:
        if self._running or not paths:
            return
        self._ingest_paths(paths, replace=False)

    def _on_recursive_toggled(self) -> None:
        if self._running or not self._source_roots:
            return
        # Re-scan previously added directories asynchronously with new recursive setting.
        self._ingest_paths(list(self._source_roots), replace=True)

    def _ingest_paths(self, paths: list[Path], replace: bool) -> None:
        self._scan_generation += 1
        generation = self._scan_generation
        recursive = self.recursive_var.get()

        self._scanning = True
        self.status_var.set("Сканирование выбранных файлов и папок...")
        self._update_action_states()

        if replace:
            existing_file_entries = [
                entry for entry in self._entries if not self._is_under_any_root(entry.path, self._source_roots)
            ]
            target_roots = list(paths)
        else:
            existing_file_entries = list(self._entries)
            new_dirs = [p for p in paths if p.is_dir()]
            target_roots = list(dict.fromkeys(self._source_roots + new_dirs))

        def scan_worker() -> None:
            new_entries, ignored = collect_archive_entries(paths, recursive=recursive)
            self.after(
                0,
                self._on_scan_finished,
                generation,
                new_entries,
                ignored,
                existing_file_entries,
                target_roots,
                replace,
            )

        threading.Thread(target=scan_worker, daemon=True).start()

    @staticmethod
    def _is_under_any_root(path: Path, roots: list[Path]) -> bool:
        for root in roots:
            try:
                path.relative_to(root.resolve())
                return True
            except ValueError:
                continue
        return False

    def _on_scan_finished(
        self,
        generation: int,
        new_entries: list[ArchiveEntry],
        ignored: int,
        existing_entries: list[ArchiveEntry],
        target_roots: list[Path],
        replace: bool,
    ) -> None:
        if generation != self._scan_generation:
            return

        self._scanning = False
        self._source_roots = target_roots

        merged: dict[str, ArchiveEntry] = {}
        for entry in existing_entries + new_entries:
            merged[str(entry.path).lower()] = entry
        self._entries = sorted(merged.values(), key=lambda item: str(item.path).lower())

        if replace:
            self._ignored_count = ignored
        else:
            self._ignored_count += ignored

        self._results_by_path.clear()
        self._row_status.clear()

        # Auto-suggest destination once if field is empty
        if self._entries and not self.destination_var.get().strip():
            common = _common_parent(entry.path for entry in self._entries)
            if common is not None:
                suggested = str(common / "autoZip_output")
                self._last_dest_hint = suggested
                self.destination_var.set(suggested)

        self._rebuild_jobs()
        self._render_table()
        self._refresh_empty_state()
        self._update_queue_summary()

        if self._entries:
            msg = f"Готово к запуску: {_plural_archives(len(self._entries))}."
            if ignored > 0:
                msg += f" Пропущено неподходящих: {ignored}."
            self.status_var.set(msg)
        else:
            self.status_var.set("Подходящие архивы не найдены.")

        self.progress_bar.set_progress(0.0, "normal")
        self._update_action_states()

    # ── Destination & Jobs ───────────────────────────────────────────────────

    def _choose_destination(self) -> None:
        if self._running:
            return
        selected = filedialog.askdirectory(title="Куда распаковать архивы")
        if not selected:
            return
        self.destination_var.set(selected)
        self._rebuild_jobs()
        self._update_action_states()

    def _on_destination_changed(self, _event: tk.Event) -> None:
        if self._dest_debounce_id is not None:
            self.after_cancel(self._dest_debounce_id)
        self._dest_debounce_id = self.after(150, self._apply_destination_update)

    def _apply_destination_update(self) -> None:
        self._dest_debounce_id = None
        self._rebuild_jobs()
        self._update_action_states()

    def _rebuild_jobs(self) -> None:
        dest_text = self.destination_var.get().strip()
        dest_root = Path(dest_text) if dest_text else Path.cwd() / "autoZip_output"
        self._jobs = build_extraction_jobs(
            self._entries,
            dest_root,
            separate_folders=self.separate_folders_var.get(),
        )
        self._job_by_path = {str(job.archive_path): job for job in self._jobs}

    # ── Table Rendering & Interactions ───────────────────────────────────────

    def _render_table(self) -> None:
        for item_id in self.tree.get_children():
            self.tree.delete(item_id)

        for index, entry in enumerate(self._entries):
            key = str(entry.path)
            zebra = "even" if index % 2 == 0 else "odd"
            status_text = "Ожидает"
            state_tag = "queued"

            result = self._results_by_path.get(key)
            if result is not None:
                if result.success:
                    status_text = f"✓ {result.backend}" if result.backend else "✓ Готово"
                    state_tag = "done"
                elif result.cancelled:
                    status_text = "■ Отменено"
                    state_tag = "cancelled"
                else:
                    status_text = "✕ Ошибка"
                    state_tag = "error"

            self.tree.insert(
                "",
                "end",
                iid=key,
                values=(
                    entry.path.name,
                    entry.archive_type.lstrip(".").upper(),
                    format_size(entry.size_bytes),
                    status_text,
                ),
                tags=(zebra, state_tag),
            )
            self._row_status[key] = state_tag

    def _set_row_state(self, archive_path: Path, status_text: str, state_tag: str) -> None:
        item_id = str(archive_path)
        if not self.tree.exists(item_id):
            return
        values = list(self.tree.item(item_id, "values"))
        values[3] = status_text
        existing_tags = self.tree.item(item_id, "tags")
        zebra = "even" if "even" in existing_tags else "odd"
        self.tree.item(item_id, values=values, tags=(zebra, state_tag))
        self._row_status[item_id] = state_tag

    def _select_all_rows(self, _event: tk.Event) -> str:
        self.tree.selection_set(self.tree.get_children())
        return "break"

    def _remove_selected_archives(self) -> None:
        if self._running:
            return
        selected = set(self.tree.selection())
        if not selected:
            return
        self._entries = [entry for entry in self._entries if str(entry.path) not in selected]
        for key in selected:
            self._results_by_path.pop(key, None)
            self._row_status.pop(key, None)
        if not self._entries:
            self._source_roots.clear()
            self._ignored_count = 0
        self._rebuild_jobs()
        self._render_table()
        self._refresh_empty_state()
        self._update_queue_summary()
        self._update_action_states()
        self.status_var.set(f"Удалено из очереди: {len(selected)}.")

    def _clear_queue(self) -> None:
        if self._running:
            return
        self._entries.clear()
        self._source_roots.clear()
        self._ignored_count = 0
        self._jobs.clear()
        self._job_by_path.clear()
        self._results_by_path.clear()
        self._row_status.clear()
        self._render_table()
        self._refresh_empty_state()
        self._update_queue_summary()
        self.progress_bar.set_progress(0.0, "normal")
        self.status_var.set("Очередь очищена.")
        self._update_action_states()

    def _on_row_double_click(self, _event: tk.Event) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        item_id = selection[0]
        result = self._results_by_path.get(item_id)
        if result is not None:
            if result.success and result.output_dir.exists():
                self._open_in_explorer(result.output_dir)
                return
            if not result.success and not result.cancelled:
                messagebox.showerror(
                    "Ошибка распаковки",
                    f"Файл: {result.archive_path.name}\n\n{result.message}",
                )
                return

        job = self._job_by_path.get(item_id)
        if job is not None and job.output_dir.exists():
            self._open_in_explorer(job.output_dir)

    def _open_destination_folder(self) -> None:
        dest_text = self.destination_var.get().strip()
        if not dest_text:
            return
        dest_path = Path(dest_text)
        if dest_path.is_dir():
            self._open_in_explorer(dest_path)

    @staticmethod
    def _open_in_explorer(path: Path) -> None:
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(path))
        except OSError:
            pass

    # ── Extraction Execution & Cancellation ──────────────────────────────────

    def _on_primary_action(self) -> None:
        if self._running:
            self._cancel_extraction()
        else:
            self._start_extraction()

    def _cancel_extraction(self) -> None:
        if self._engine is not None:
            self.status_var.set("Отмена распаковки...")
            self.primary_btn.set_enabled(False)
            self._engine.cancel()

    def _start_extraction(self) -> None:
        if self._running or self._scanning:
            return
        if not self._entries:
            messagebox.showwarning("Нет архивов", "Добавьте хотя бы один архив или папку с архивами.")
            return

        dest_text = self.destination_var.get().strip()
        if not dest_text:
            messagebox.showerror(
                "Не указана папка назначения",
                "Выберите папку, в которую нужно распаковать архивы.",
            )
            return

        parallel = self.mode_toggle.get() == "parallel"
        try:
            workers = max(2, int(self.parallel_workers_var.get())) if parallel else 1
        except (tk.TclError, ValueError):
            workers = min(4, max(2, os.cpu_count() or 2))

        if parallel:
            proceed = messagebox.askokcancel(
                "Параллельная распаковка",
                f"Запустить параллельную распаковку в {workers} потоках?\n\n"
                "Это может сильно нагрузить процессор и диск.",
            )
            if not proceed:
                return

        self._rebuild_jobs()
        self._results_by_path.clear()
        self._render_table()
        self._save_current_settings()

        self._running = True
        self._engine = ExtractionEngine()
        self._run_started_at = time.perf_counter()
        self._run_total_bytes = sum(job.size_bytes for job in self._jobs)
        self._run_done_bytes = 0
        self._run_completed_count = 0
        self._run_failed_count = 0
        self._run_cancelled_count = 0

        self.progress_bar.set_progress(0.0, "running")
        self.status_var.set(f"Запуск · 0 / {len(self._jobs)}")
        self._update_action_states()

        jobs_snapshot = list(self._jobs)
        engine = self._engine

        def worker() -> None:
            try:
                results = engine.run(
                    jobs_snapshot,
                    parallel=parallel,
                    max_workers=workers,
                    progress_callback=lambda name, payload: self._event_queue.put(
                        {"event": name, "payload": payload}
                    ),
                )
                self._event_queue.put({"event": "completed", "payload": results})
            except Exception as exc:  # noqa: BLE001
                self._event_queue.put({"event": "fatal", "payload": str(exc)})

        threading.Thread(target=worker, daemon=True).start()
        self._poll_after_id = self.after(60, self._poll_events)

    def _poll_events(self) -> None:
        self._poll_after_id = None
        processed = False
        while True:
            try:
                event = self._event_queue.get_nowait()
            except Empty:
                break
            processed = True
            self._handle_event(event)

        if self._running or processed:
            self._poll_after_id = self.after(60, self._poll_events)

    def _handle_event(self, event: dict) -> None:
        event_name = event["event"]
        payload = event["payload"]

        if event_name == "started":
            job: ExtractionJob = payload
            self._set_row_state(job.archive_path, "⟳ В работе...", "running")
            return

        if event_name == "finished":
            result: ExtractionResult = payload
            key = str(result.archive_path)
            self._results_by_path[key] = result
            self._run_completed_count += 1
            self._run_done_bytes += result.size_bytes

            if result.success:
                label = f"✓ {result.backend}" if result.backend else "✓ Готово"
                self._set_row_state(result.archive_path, label, "done")
            elif result.cancelled:
                self._run_cancelled_count += 1
                self._set_row_state(result.archive_path, "■ Отменено", "cancelled")
            else:
                self._run_failed_count += 1
                self._set_row_state(result.archive_path, "✕ Ошибка", "error")

            total = max(1, len(self._jobs))
            fraction = self._run_completed_count / total
            bar_state = "warning" if self._run_failed_count or self._run_cancelled_count else "running"
            self.progress_bar.set_progress(fraction, bar_state)

            elapsed = max(0.01, time.perf_counter() - self._run_started_at)
            speed_mb = (self._run_done_bytes / (1024 * 1024)) / elapsed
            status = (
                f"В работе · {self._run_completed_count} / {len(self._jobs)} · "
                f"{format_size(self._run_done_bytes)} / {format_size(self._run_total_bytes)} · "
                f"{speed_mb:.1f} МБ/с · {elapsed:.1f}с"
            )
            self.status_var.set(status)
            return

        if event_name == "completed":
            results: list[ExtractionResult] = payload
            elapsed = time.perf_counter() - self._run_started_at
            self._running = False
            self._engine = None

            successful = sum(1 for r in results if r.success)
            cancelled = sum(1 for r in results if r.cancelled)
            failed = len(results) - successful - cancelled

            if failed > 0 and successful == 0:
                bar_state = "error"
            elif failed > 0 or cancelled > 0:
                bar_state = "warning"
            else:
                bar_state = "normal"

            self.progress_bar.set_progress(1.0 if results else 0.0, bar_state)
            self._update_action_states()

            parts = [f"Успешно: {successful}"]
            if failed:
                parts.append(f"ошибки: {failed}")
            if cancelled:
                parts.append(f"отменено: {cancelled}")
            parts.append(f"{elapsed:.2f}с")
            self.status_var.set("Завершено · " + " · ".join(parts))

            if failed:
                messagebox.showwarning(
                    "Завершено с ошибками",
                    f"Успешно: {successful}, с ошибками: {failed}, отменено: {cancelled}.\n\n"
                    "Дважды кликните по строке с ошибкой, чтобы увидеть подробности.",
                )
            elif cancelled:
                messagebox.showinfo(
                    "Отменено",
                    f"Распаковка остановлена. Успешно: {successful}, отменено: {cancelled}.",
                )
            else:
                messagebox.showinfo(
                    "Готово",
                    f"Все архивы успешно распакованы: {successful} за {elapsed:.2f}с.",
                )
            return

        if event_name == "fatal":
            self._running = False
            self._engine = None
            self.progress_bar.set_progress(1.0, "error")
            self._update_action_states()
            self.status_var.set("Распаковка прервана из-за внутренней ошибки.")
            messagebox.showerror("Ошибка", str(payload))

    # ── Persistence & Shutdown ───────────────────────────────────────────────

    def _save_current_settings(self) -> None:
        try:
            workers = max(2, int(self.parallel_workers_var.get()))
        except (tk.TclError, ValueError):
            workers = 4
        settings = AppSettings(
            destination=self.destination_var.get().strip(),
            mode=self.mode_toggle.get(),
            parallel_workers=workers,
            recursive=self.recursive_var.get(),
            separate_folders=self.separate_folders_var.get(),
            window_geometry=self.geometry(),
        )
        save_settings(settings)

    def _on_close(self) -> None:
        if self._running and self._engine is not None:
            confirm = messagebox.askyesno(
                "Идёт распаковка",
                "Распаковка ещё выполняется. Остановить и закрыть программу?",
            )
            if not confirm:
                return
            self._engine.cancel()
        self._save_current_settings()
        self._dnd.detach()
        self.destroy()
