# autoZip v2.0.0

[ENG](#english) | [RUS](#russian)

## English

### Overview

`autoZip` is a fast, lightweight Windows desktop app for batch archive extraction, redesigned in **v2.0.0** with a clean **black & neon-green** interface, native C-speed extraction backends, Drag & Drop, cancellation, and modular architecture.

Key features:
- **Drag & Drop** files or folders directly from Windows Explorer (zero extra dependencies).
- **Automatic filtering**: selecting a folder keeps only supported archives and ignores regular files (`.txt`, `.jpg`, `.docx`, etc.).
- **Native-first acceleration**: uses `7-Zip`, `WinRAR (UnRAR)`, or built-in Windows `bsdtar (libarchive)` automatically with Python fallbacks.
- **Sequential & Parallel modes**: LPT scheduling (largest archives first) in parallel mode, with CPU/disk load warning and confirmation dialog.
- **Live progress & cancellation**: real-time throughput (MB/s), elapsed time, per-archive backend badge, and instant Cancel button.
- **Output flexibility**: extract each archive into a collision-safe subfolder or all directly into the destination folder.
- **Persistent settings**: remembers destination, mode, thread count, subfolder scan option, and window geometry.
- **Security & encoding**: Zip Slip path-traversal protection and legacy Cyrillic (`CP866`) ZIP filename decoding.

### Supported Formats

- `zip`
- `7z`
- `rar`
- `tar`
- `tar.gz` / `tgz`
- `tar.bz2` / `tbz2`
- `tar.xz` / `txz`
- `tar.zst` / `tzst`

### RAR & Acceleration Backends

`autoZip` automatically probes available native tools and displays the active accelerator in the top-right header badge:
1. `7-Zip` (`7z.exe` / `7zz.exe` in `PATH` or `Program Files`)
2. `WinRAR` (`UnRAR.exe` for `RAR` archives)
3. `Windows Native` (`C:\Windows\System32\tar.exe` / `bsdtar` with `libarchive` — built into Windows 11, supports `TAR`, `TAR.ZST`, `ZIP`, `7Z`, and unencrypted `RAR` out of the box!)
4. Python fallbacks (`zipfile`, `tarfile`, `py7zr`)

> **Tip:** For password-protected or advanced RAR5 archives, installing `7-Zip` or `WinRAR` is recommended.

### Project Structure

- [main.py](main.py): application entry point
- [autozip/models.py](autozip/models.py): dataclasses (`ArchiveEntry`, `ExtractionJob`, `ExtractionResult`, `BackendCapabilities`, `AppSettings`)
- [autozip/discovery.py](autozip/discovery.py): fast iterative `os.scandir()` archive discovery and job builder
- [autozip/backends.py](autozip/backends.py): native-first extractors, fallback routing, Zip Slip protection, Cyrillic ZIP decoding
- [autozip/engine.py](autozip/engine.py): `ExtractionEngine` with LPT parallel scheduling and live subprocess cancellation
- [autozip/settings.py](autozip/settings.py): atomic JSON user preferences storage (`%APPDATA%\AutoZip\settings.json`)
- [autozip/core.py](autozip/core.py): backwards-compatible facade
- [autozip/ui/](autozip/ui/): black & neon-green `tkinter` interface (`theme.py`, `widgets.py`, `win_dnd.py`, `app.py`)
- [tests/](tests/): unit tests for discovery, backends, engine, settings, and core compatibility
- [build_exe.ps1](build_exe.ps1): PyInstaller build script

### Requirements

- Windows 10 / 11
- Python `3.10+` (built & tested on Python `3.14.7`)
- Optional: `7-Zip` or `WinRAR` for fastest native multithreaded extraction & encrypted RARs

### Run From Source

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

### Run Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Build EXE

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\build_exe.ps1
```

Output: `dist\autoZip.exe`

---

## Russian

### Обзор

`autoZip` — быстрое и удобное desktop-приложение для пакетной распаковки архивов в Windows. В версии **v2.0.0** переработана архитектура, добавлено нативное ускорение распаковки, Drag & Drop, отмена задач и новый контрастный дизайн **чёрный + неоново-зелёный**.

Основные возможности:
- **Drag & Drop** файлов и папок прямо из проводника Windows (без лишних зависимостей).
- **Автофильтрация**: при выборе папки берутся только поддерживаемые архивы; обычные файлы (`.txt`, `.jpg`, `.docx` и т.д.) игнорируются.
- **Нативное ускорение**: автоматический выбор `7-Zip`, `WinRAR (UnRAR)` или встроенного в Windows `bsdtar (libarchive)` с автоматическим fallback на Python.
- **Поочерёдный и параллельный режимы**: в параллельном режиме сначала запускаются самые крупные архивы (LPT-планировщик), с предупреждением о нагрузке на CPU и диск.
- **Живой прогресс и отмена**: скорость (МБ/с), время, использованный движок для каждого архива и мгновенная кнопка «Отмена».
- **Гибкое назначение**: отдельная папка для каждого архива или распаковка всего содержимого в одну папку.
- **Сохранение настроек**: запоминаются папка назначения, режим, число потоков, поиск в подпапках и размер окна.
- **Безопасность и кодировки**: защита от Zip Slip (`path traversal`) и корректное декодирование кириллицы (`CP866`) в старых ZIP-архивах.

### Поддерживаемые форматы

- `zip`
- `7z`
- `rar`
- `tar`
- `tar.gz` / `tgz`
- `tar.bz2` / `tbz2`
- `tar.xz` / `txz`
- `tar.zst` / `tzst`

### Поддержка RAR и ускорители

При запуске `autoZip` определяет доступные движки и показывает активный ускоритель в правом верхнем углу:
1. `7-Zip` (`7z.exe` / `7zz.exe` в `PATH` или `Program Files`)
2. `WinRAR` (`UnRAR.exe` для `RAR`)
3. `Windows Native` (`C:\Windows\System32\tar.exe` / `bsdtar` — встроен в Windows 11 и работает «из коробки»)
4. Fallback на Python (`zipfile`, `tarfile`, `py7zr`)

> **Совет:** Для зашифрованных или сложных RAR5-архивов рекомендуется установить `7-Zip` или `WinRAR`.

### Структура проекта

- [main.py](main.py): точка входа
- [autozip/models.py](autozip/models.py): модели данных
- [autozip/discovery.py](autozip/discovery.py): быстрый поиск архивов через `os.scandir()`
- [autozip/backends.py](autozip/backends.py): движки распаковки, защита от Zip Slip и декодирование кириллицы
- [autozip/engine.py](autozip/engine.py): `ExtractionEngine` с LPT-планировщиком и отменой
- [autozip/settings.py](autozip/settings.py): сохранение настроек в `%APPDATA%\AutoZip\settings.json`
- [autozip/core.py](autozip/core.py): совместимый фасад
- [autozip/ui/](autozip/ui/): интерфейс в чёрно-неоновом стиле (`theme.py`, `widgets.py`, `win_dnd.py`, `app.py`)
- [tests/](tests/): модульные тесты
- [build_exe.ps1](build_exe.ps1): скрипт сборки `.exe`

### Запуск из исходников

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

### Запуск тестов

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Сборка EXE

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\build_exe.ps1
```

Готовый файл появится в `dist\autoZip.exe`.
