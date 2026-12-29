# Changelog

## v2.0.0

### Highlights
- **Refactored modular architecture** (`autozip/models.py`, `discovery.py`, `backends.py`, `engine.py`, `settings.py`, `ui/`) with backwards-compatible `autozip/core.py` facade.
- **Black + Neon-Green UI redesign** (`#050706` carbon black background, `#00FF7F` neon-green accent, dark Windows 11 DWM titlebar, crisp flat controls, readable status colors, centered empty-state overlay).
- **Native-first extraction acceleration**: automatically detects and routes archives through `7-Zip`, `WinRAR (UnRAR)`, or built-in Windows `bsdtar (libarchive)` — so `RAR` and `7Z` extract out-of-the-box on Windows 11 with automatic Python fallbacks.
- **Faster batch scanning & scheduling**: iterative `os.scandir()` directory discovery run asynchronously in the background, LPT scheduling (largest archives first) in parallel mode, and 256 KB buffer streaming for Python ZIP extraction.
- **Native Windows Drag & Drop** via zero-dependency `ctypes` `WM_DROPFILES` hook.
- **Live cancellation**: stop active Python extractions and immediately terminate external archiver subprocesses (`7z`/`UnRAR`/`bsdtar`) with cleanup of empty/partial folders.
- **Better usability**:
  - `.tar.zst` / `.tzst` support.
  - Separate subfolder per archive OR flat extraction into a single destination folder.
  - Persistent preferences (last destination, mode, worker count, recursive scan, window geometry).
  - Live throughput readout (MB/s, elapsed time, completed size).
  - Double-click finished rows to open extracted folder; double-click failed rows for full error details.
  - Auto-suggests `<common_parent>\autoZip_output` when destination is empty.
- **Security & reliability**:
  - Zip Slip (`path traversal`) protection across ZIP, TAR, and 7Z extractors.
  - Legacy CP866 / non-UTF-8 Cyrillic ZIP filename decoding.
  - Deadlock-free subprocess pipe handling.
  - Untracked IDE files (`.idea/`).

## v1.0.0

- First public release of `autoZip` with batch extraction for `ZIP`, `7Z`, `RAR`, and `TAR` variants, sequential/parallel modes, and a `tkinter` desktop interface.
