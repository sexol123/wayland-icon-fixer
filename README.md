# Wayland Icon Fixer (KDE Plasma)

[![CI](https://github.com/sexol123/wayland-icon-fixer/actions/workflows/ci.yml/badge.svg)](https://github.com/sexol123/wayland-icon-fixer/actions/workflows/ci.yml)
[![Release Packages](https://github.com/sexol123/wayland-icon-fixer/actions/workflows/release-packages.yml/badge.svg)](https://github.com/sexol123/wayland-icon-fixer/actions/workflows/release-packages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A lightweight PyQt6 utility for **KDE Plasma (Wayland)** that fixes generic Wayland / XWayland taskbar icons for Steam games (native Linux, Proton, or non-Steam shortcuts) and other applications.

![Wayland Icon Fixer Screenshot](assets/screenshot.png)

## Why does this happen?

On KDE Plasma Wayland, games often show the generic Wayland or XWayland icon on the panel instead of their real icon:
1. **Missing `StartupWMClass`:** Steam `.desktop` shortcuts in `~/.local/share/applications/` usually omit `StartupWMClass` (e.g. `cs2` or `steam_app_<ID>`).
2. **Empty `app_id`:** Some native Wayland games (such as *Euro Truck Simulator 2*) do not set `xdg_toplevel.app_id`, leaving `resourceClass` empty. When `app_id` is empty, `StartupWMClass` cannot match the window — a **KWin Window Rule** binding the window title to its `.desktop` file is required.

## Features

- **Pick Window by Click (Crosshair)** via `org.kde.KWin /KWin queryWindowInfo`.
- **Choose from Open Windows** via KWin Scripting (`org.kde.KWin /Scripting`), ideal for fullscreen games.
- **Reads `SteamAppId` from `/proc/<pid>/environ`** for 100% accurate matching even when `app_id` is empty or the window title differs.
- **4 Fix Methods (with built-in explanations in the UI):**
  1. **Write `StartupWMClass`** into the `.desktop` file.
  2. **Create a KWin Window Rule** (`~/.config/kwinrulesrc` + `KWin.reconfigure()`) with **Exact** or **Substring** title matching — updates the panel icon immediately.
  3. **Create an `<app_id>.desktop` Symlink** without modifying the original `.desktop` file.
  4. **Steam Launch Options Generator** (`SDL_VIDEO_WAYLAND_WMCLASS` / `SDL_VIDEODRIVER=x11`) with one-click copy.
- **Batch Steam Auto-fix:** Scans `~/.local/share/applications/*.desktop` and adds `StartupWMClass=steam_app_<ID>` to all Steam shortcuts missing it.
- **Optional System Tray, Autostart, `systemd --user` Service & Event-driven Background Auto-fix:** Configurable in **Settings** (`windowAdded` KWin hook + directory watcher + `--tray` CLI flag).
- **Multilingual UI (10 languages):** English, Українська, Русский, Deutsch, Français, Español, Português, Polski, 简体中文, 日本語 (auto-detected from system locale, switchable in the UI).

## Installation

### Option 1: Pre-built Packages ([GitHub Releases](https://github.com/sexol123/wayland-icon-fixer/releases))

* **Debian / Ubuntu / Kubuntu (`.deb`):**
  ```bash
  sudo apt install ./wayland-icon-fixer_*.deb
  ```
* **Fedora / openSUSE / RHEL (`.rpm`):**
  ```bash
  # Optional: import the release GPG public key
  sudo rpm --import RPM-GPG-KEY-wayland-icon-fixer
  sudo dnf install ./wayland-icon-fixer-*.noarch.rpm
  ```
* **Arch Linux / EndeavourOS / Manjaro (`.pkg.tar.zst`):**
  ```bash
  sudo pacman -U ./wayland-icon-fixer-*.pkg.tar.zst
  ```

### Option 2: From Source

Requirements: **KDE Plasma 6** (or Plasma 5) with KWin, **Python 3.10+**, and **PyQt6**.

```bash
git clone https://github.com/sexol123/wayland-icon-fixer.git
cd wayland-icon-fixer
chmod +x install.sh
./install.sh
```

This creates `~/.local/share/applications/wayland-icon-fixer.desktop` so you can launch **Wayland Icon Fixer** from the KDE Application Launcher or pin it to your panel.

## Usage

1. Launch the game that shows a generic Wayland/XWayland icon.
2. Open **Wayland Icon Fixer** (or start minimized with `wayland-icon-fixer --tray`).
3. Click **Pick Window by Click** and click the game window (or use **Choose from Open Windows**).
4. Review the auto-selected `.desktop` entry and fix method, then click **Write StartupWMClass** / **Create KWin Rule** / **Create Symlink**.
5. *(Optional)* Open **Settings** to enable the system tray icon, minimize-to-tray, background `windowAdded` auto-fix, autostart, or the `systemd --user` service.

## Development & Tests

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
```

---

## Краткая справка (RU)

Утилита для **KDE Plasma (Wayland)**, которая чинит стандартный значок Wayland/XWayland у игр на панели задач:
- Определяет `resourceClass`, заголовок окна и `SteamAppId` (из `/proc/<pid>/environ`) через DBus KWin — кликом или из списка открытых окон.
- Поддерживает 4 способа исправления (с кратким пояснением прямо в интерфейсе): запись `StartupWMClass`, правило KWin в `~/.config/kwinrulesrc` (точное или по подстроке) с мгновенным `reconfigure`, создание симлинка `<app_id>.desktop` и генератор параметров запуска Steam (`SDL_VIDEO_WAYLAND_WMCLASS` / `SDL_VIDEODRIVER=x11`).
- Умеет пакетно фиксить Steam-ярлыки (`StartupWMClass=steam_app_<ID>`).
- Опционально (через **Настройки**): системный трей, автозапуск (`--tray`), сервис `systemd --user` и фоновое автоисправление по событию `windowAdded`.
- Доступна на 10 языках, включая русский, украинский и английский.
