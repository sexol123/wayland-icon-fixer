# Wayland Icon Fixer (KDE Plasma)

A lightweight PyQt6 utility for **KDE Plasma (Wayland)** that fixes generic Wayland / XWayland taskbar icons for Steam games (native Linux, Proton, or non-Steam shortcuts) and other applications.

## Why?

On KDE Plasma Wayland, games often show the generic Wayland/XWayland icon on the panel instead of their actual icon:
1. **Missing `StartupWMClass`:** Steam `.desktop` shortcuts in `~/.local/share/applications/` do not include `StartupWMClass` (e.g. `cs2` or `steam_app_<ID>`).
2. **Empty `app_id`:** Some native Wayland games (like *Euro Truck Simulator 2*) do not set `xdg_toplevel.app_id`, leaving `resourceClass` empty. In this case, `StartupWMClass` cannot match the window — a KWin Window Rule binding the window title to its `.desktop` file is required.

## Features

- **Pick Window by Click (Crosshair)** via `org.kde.KWin /KWin queryWindowInfo`.
- **Choose from Open Windows** via KWin Scripting (`org.kde.KWin /Scripting`), useful for fullscreen games.
- **Reads `SteamAppId` from `/proc/<pid>/environ`** for 100% accurate matching even when `app_id` is empty or the window title differs.
- **4 Fix Methods (with built-in explanations in the UI):**
  1. Write `StartupWMClass` to the `.desktop` file.
  2. Create a **KWin Window Rule** (`~/.config/kwinrulesrc` + `KWin.reconfigure()`) with **Exact** or **Substring** title matching.
  3. Create an `<app_id>.desktop` **Symlink** without modifying the original `.desktop` file.
  4. **Steam Launch Options Generator** (`SDL_VIDEO_WAYLAND_WMCLASS` / `SDL_VIDEODRIVER=x11`) with one-click copy.
- **Batch Steam Auto-fix:** Scans `~/.local/share/applications/*.desktop` and adds `StartupWMClass=steam_app_<ID>` to all Steam shortcuts missing it.
- **Optional System Tray, Autostart, `systemd --user` Service & Event-driven Background Auto-fix:** Configurable in **Settings** (`windowAdded` KWin hook + directory watcher + `--tray` CLI flag).
- **Multilingual UI (10 languages):** English, Українська, Русский, Deutsch, Français, Español, Português, Polski, 简体中文, 日本語 (auto-detected from system locale, switchable in the UI).

## Requirements

- KDE Plasma 6 (or Plasma 5) with KWin
- Python 3.10+
- `PyQt6` (with `QtDBus`, `QtWidgets`, `QtGui`, `QtCore`)

## Installation

```bash
chmod +x install.sh
./install.sh
```

This creates `~/.local/share/applications/wayland-icon-fixer.desktop` so you can launch **Wayland Icon Fixer** from the KDE Application Launcher or pin it to your panel.

## Usage

1. Launch the game that shows a generic Wayland/XWayland icon.
2. Open **Wayland Icon Fixer**.
3. Click **Pick Window by Click** and click the game window (or use **Choose from Open Windows**).
4. Verify the auto-selected `.desktop` entry and click **Write StartupWMClass** / **Create KWin Rule**.

---

## Краткая справка (RU)

Утилита для KDE Plasma (Wayland), которая чинит стандартный значок Wayland/XWayland у игр на панели задач:
- Определяет `resourceClass` и заголовок окна через DBus KWin (кликом или из списка открытых окон).
- Прописывает `StartupWMClass` в `.desktop`-файл, либо автоматически создаёт правило в `~/.config/kwinrulesrc` и перезагружает KWin, если игра не передаёт `app_id` (например, *Euro Truck Simulator 2*).
- Поддерживает пакетный автофикс Steam-ярлыков (`StartupWMClass=steam_app_<ID>`).
- Интерфейс доступен на английском и русском языках.
