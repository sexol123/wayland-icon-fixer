#!/usr/bin/env python3
"""
Wayland Icon Fixer for KDE Plasma.
Fixes generic Wayland / XWayland taskbar icons in KDE Plasma by:
1. Detecting a running window's resourceClass / caption via KWin DBus.
2. Adding StartupWMClass to .desktop files in ~/.local/share/applications/.
3. Creating a KWin Window Rule (desktopfile) when a window emits an empty app_id.
4. Batch-fixing Steam Proton .desktop files (StartupWMClass=steam_app_<ID>).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from difflib import SequenceMatcher
from pathlib import Path

from PyQt6 import QtCore, QtDBus, QtGui, QtWidgets


LOCAL_APPS_DIR = Path.home() / ".local" / "share" / "applications"
KWIN_RULES_PATH = Path.home() / ".config" / "kwinrulesrc"
AUTOSTART_FILE = Path.home() / ".config" / "autostart" / "wayland-icon-fixer.desktop"
SYSTEMD_SERVICE_FILE = Path.home() / ".config" / "systemd" / "user" / "wayland-icon-fixer.service"
DBUS_IFACE = "com.local.WaylandIconFixer"
DBUS_PATH = "/WindowReceiver"

STEAM_EXEC_RE = re.compile(r"steam://rungameid/(\d+)", re.IGNORECASE)
STEAM_ICON_RE = re.compile(r"steam_icon_(\d+)", re.IGNORECASE)

LANGUAGES = [
    ("en", "English"),
    ("uk", "Українська"),
    ("ru", "Русский"),
    ("de", "Deutsch"),
    ("fr", "Français"),
    ("es", "Español"),
    ("pt", "Português"),
    ("pl", "Polski"),
    ("zh", "简体中文"),
    ("ja", "日本語"),
]

STRINGS = {
    "en": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "Language:",
        "step1_title": "1. Detect Window Identity (app_id / WM_CLASS)",
        "pick_click": "Pick Window by Click (Crosshair)",
        "pick_list": "Choose from Open Windows",
        "caption_label": "Window Title:",
        "caption_ph": "e.g. Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "e.g. cs2 or steam_app_227300",
        "win_hint": "Click a button above to read the running game's window properties.",
        "win_pick_prompt": "Click on the game window using the crosshair cursor...",
        "win_pick_err": "Selection cancelled or error: {err}",
        "win_parse_err": "Failed to parse KWin response.",
        "win_info_class": "Window: \"{caption}\" | Class (resourceClass): {rc}",
        "win_info_empty": (
            "Window: \"{caption}\" | Class (resourceClass): (empty — app does not set app_id). "
            "Automatically switched to \"KWin Window Rule by Title\"."
        ),
        "win_info_df": " | Current .desktop: {df}",
        "mode_desktop": "Write StartupWMClass to .desktop",
        "mode_kwin": "KWin Rule by Window Title (for empty app_id)",
        "step2_title": "2. Select .desktop Shortcut (~/.local/share/applications)",
        "search_ph": "Search by name or filename...",
        "games_only": "Games / Steam only",
        "reload": "Refresh",
        "batch_steam": "Auto-fix Steam (.desktop)",
        "batch_title": "Steam Batch Auto-fix",
        "batch_done": "Updated {count} Steam .desktop file(s) with StartupWMClass=steam_app_<ID>.",
        "batch_none": "No Steam .desktop files needed updating (all already have StartupWMClass or no AppID found).",
        "apply_desktop": "Write StartupWMClass",
        "apply_kwin": "Create KWin Rule",
        "dbus_err_title": "DBus Error",
        "dbus_kwin_err": "Could not connect to org.kde.KWin /KWin.\nMake sure you are running KDE Plasma (KWin).",
        "dbus_script_err": "org.kde.KWin /Scripting interface is unavailable.",
        "kwin_err_title": "KWin Error",
        "windows_title": "Windows",
        "windows_empty": "No normal open windows found.",
        "windows_dialog_title": "Select Game Window",
        "untitled": "(untitled)",
        "empty": "(empty)",
        "current_df": "(current: {df})",
        "write_err_title": "Write Error",
        "done_title": "Done",
        "status_kwin": "Done: KWin rule for \"{title}\" -> {stem}",
        "msg_kwin": (
            "KWin rule saved to {path}:\n"
            "Title \"{title}\" -> {stem}.desktop\n\n"
            "KWin reloaded rules — the panel icon should update immediately."
        ),
        "status_desktop": "Done: StartupWMClass={wm} written to {file}",
        "msg_desktop": (
            "Added StartupWMClass={wm} to:\n{path}\n\n"
            "Restart the game (or wait a few seconds) for KDE to refresh the icon."
        ),
        "tray_show": "Open Window",
        "tray_bg_autofix": "Background Auto-fix",
        "tray_run_now": "Run Auto-fix Now",
        "tray_quit": "Quit",
        "settings_btn": "Settings",
        "settings_title": "Settings",
        "opt_enable_tray": "Enable system tray icon",
        "opt_minimize_tray": "Minimize to tray on close",
        "opt_bg_autofix": "Background auto-fix (Steam & running games)",
        "opt_autostart": "Start in tray on login",
        "tray_msg_steam": "Auto-fixed {count} Steam .desktop file(s).",
        "tray_msg_window": "Auto-fixed icon for \"{caption}\" -> {stem}.",
        "method_label": "Fix Method:",
        "mode_symlink": "Create <app_id>.desktop Symlink",
        "mode_steam_env": "Steam Launch Options (SDL / XWayland)",
        "match_exact": "Exact title",
        "match_substring": "Contains substring",
        "copy_btn": "Copy",
        "copied_status": "Copied to clipboard: {cmd}",
        "apply_symlink": "Create Symlink",
        "status_symlink": "Done: symlink {link} -> {target}",
        "msg_symlink": "Created symlink:\n{link} -> {target}\n\nRestart the game for KDE to pick it up.",
        "hint_mode_desktop": "How it works: writes StartupWMClass=<class> into the .desktop file. Best for games with a non-empty class (CS2, Proton).",
        "hint_mode_kwin": "How it works: creates a rule in ~/.config/kwinrulesrc binding the window title to the .desktop file and reloads KWin immediately. Best when app_id is empty (ETS2).",
        "hint_mode_symlink": "How it works: creates a <app_id>.desktop symlink pointing to the game's .desktop file. Native Wayland matching without editing the original file.",
        "hint_mode_steam_env": "How it works: paste this into Steam -> Properties -> Launch Options. Forces SDL2/3 to expose a Wayland app_id or run via XWayland.",
        "opt_systemd": "Install as systemd --user service",
        "hint_enable_tray": "Shows an icon in the KDE system tray for quick access.",
        "hint_minimize_tray": "Hides the window to the tray instead of quitting when closed.",
        "hint_bg_autofix": "Listens to KWin windowAdded events, reads SteamAppId from /proc, and auto-fixes new Steam .desktop files.",
        "hint_autostart": "Creates ~/.config/autostart/wayland-icon-fixer.desktop with --tray.",
        "hint_systemd": "Manages ~/.config/systemd/user/wayland-icon-fixer.service via systemctl --user.",
    },
    "uk": {
        "app_title": "Wayland Icon Fixer — Фікс іконок KDE",
        "lang_label": "Мова:",
        "step1_title": "1. Визначити клас вікна (app_id / WM_CLASS)",
        "pick_click": "Вибрати вікно кліком (перехрестя)",
        "pick_list": "Вибрати з відкритих вікон",
        "caption_label": "Заголовок вікна:",
        "caption_ph": "Наприклад: Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "Наприклад: cs2 або steam_app_227300",
        "win_hint": "Натисни кнопку вище, щоб зчитати параметри запущеної гри.",
        "win_pick_prompt": "Клікни по вікну гри курсором-перехрестям...",
        "win_pick_err": "Вибір скасовано або помилка: {err}",
        "win_parse_err": "Не вдалося розібрати відповідь KWin.",
        "win_info_class": "Вікно: «{caption}» | Клас (resourceClass): {rc}",
        "win_info_empty": (
            "Вікно: «{caption}» | Клас (resourceClass): (порожньо — гра не задає app_id). "
            "Автоматично вибрано режим «Правило KWin за заголовком»."
        ),
        "win_info_df": " | Поточний .desktop: {df}",
        "mode_desktop": "Прописати StartupWMClass у .desktop",
        "mode_kwin": "Правило KWin за заголовком (якщо клас порожній)",
        "step2_title": "2. Вибрати .desktop-файл ярлика (~/.local/share/applications)",
        "search_ph": "Пошук за назвою або файлом...",
        "games_only": "Лише ігри / Steam",
        "reload": "Оновити",
        "batch_steam": "Автофікс Steam (.desktop)",
        "batch_title": "Пакетний фікс Steam",
        "batch_done": "Оновлено ярликів Steam: {count} (додано StartupWMClass=steam_app_<ID>).",
        "batch_none": "Немає що оновлювати: у всіх Steam-ярликів вже є StartupWMClass або не знайдено AppID.",
        "apply_desktop": "Прописати StartupWMClass",
        "apply_kwin": "Створити правило KWin",
        "dbus_err_title": "Помилка DBus",
        "dbus_kwin_err": "Не вдалося підключитися до org.kde.KWin /KWin.\nПереконайся, що використовується KDE Plasma (KWin).",
        "dbus_script_err": "Інтерфейс org.kde.KWin /Scripting недоступний.",
        "kwin_err_title": "Помилка KWin",
        "windows_title": "Вікна",
        "windows_empty": "Відкритих вікон не знайдено.",
        "windows_dialog_title": "Вибери вікно гри",
        "untitled": "(без заголовка)",
        "empty": "(порожньо)",
        "current_df": "(зараз: {df})",
        "write_err_title": "Помилка запису",
        "done_title": "Готово",
        "status_kwin": "Готово: правило KWin для «{title}» -> {stem}",
        "msg_kwin": (
            "Правило KWin збережено у {path}:\n"
            "Заголовок «{title}» -> {stem}.desktop\n\n"
            "KWin перезавантажив правила — іконка на панелі має оновитися одразу."
        ),
        "status_desktop": "Готово: StartupWMClass={wm} записано у {file}",
        "msg_desktop": (
            "Рядок StartupWMClass={wm} додано до:\n{path}\n\n"
            "Перезапусти гру (або зачекай кілька секунд), щоб KDE оновив іконку."
        ),
        "tray_show": "Відкрити вікно",
        "tray_bg_autofix": "Автовиправлення у фоні",
        "tray_run_now": "Запустити автовиправлення зараз",
        "tray_quit": "Вихід",
        "settings_btn": "Налаштування",
        "settings_title": "Налаштування",
        "opt_enable_tray": "Показувати іконку в системному треї",
        "opt_minimize_tray": "Згортати в трей при закритті",
        "opt_bg_autofix": "Автовиправлення у фоні (Steam та запущені ігри)",
        "opt_autostart": "Запускати в треї при вході",
        "tray_msg_steam": "Автоматично оновлено ярликів Steam: {count}.",
        "tray_msg_window": "Автоматично виправлено іконку для «{caption}» -> {stem}.",
        "method_label": "Спосіб:",
        "mode_symlink": "Створити симлінк <app_id>.desktop",
        "mode_steam_env": "Параметри запуску Steam (SDL / XWayland)",
        "match_exact": "Точний збіг",
        "match_substring": "Містить підрядок",
        "copy_btn": "Копіювати",
        "copied_status": "Скопійовано: {cmd}",
        "apply_symlink": "Створити симлінк",
        "status_symlink": "Готово: симлінк {link} -> {target}",
        "msg_symlink": "Створено симлінк:\n{link} -> {target}\n\nПерезапусти гру, щоб KDE підхопив іконку.",
        "hint_mode_desktop": "Як працює: дописує StartupWMClass=<клас> у .desktop-файл. Підходить для більшості ігор із непорожнім класом (CS2, Proton).",
        "hint_mode_kwin": "Як працює: створює правило в ~/.config/kwinrulesrc за заголовком вікна та миттєво перезавантажує KWin. Ідеально для порожнього app_id (ETS2).",
        "hint_mode_symlink": "Як працює: створює символічне посилання <app_id>.desktop на ярлик гри. Нативний спосіб Wayland без зміни оригіналу.",
        "hint_mode_steam_env": "Як працює: встав у Steam -> Властивості -> Параметри запуску. Змушує SDL2/3 передати app_id або запуститися через XWayland.",
        "opt_systemd": "Встановити як сервіс systemd --user",
        "hint_enable_tray": "Показує значок у системному треї KDE для швидкого доступу.",
        "hint_minimize_tray": "Ховає вікно в трей замість виходу при натисканні хрестика.",
        "hint_bg_autofix": "Слухає подію KWin windowAdded, читає SteamAppId з /proc і автоматично фіксить нові ярлики Steam.",
        "hint_autostart": "Створює ~/.config/autostart/wayland-icon-fixer.desktop із прапорцем --tray.",
        "hint_systemd": "Керує ~/.config/systemd/user/wayland-icon-fixer.service через systemctl --user.",
    },
    "ru": {
        "app_title": "Wayland Icon Fixer — Фикс иконок KDE",
        "lang_label": "Язык:",
        "step1_title": "1. Определить класс окна (app_id / WM_CLASS)",
        "pick_click": "Выбрать окно кликом (перекрестие)",
        "pick_list": "Выбрать из открытых окон",
        "caption_label": "Заголовок окна:",
        "caption_ph": "Например: Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "Например: cs2 или steam_app_227300",
        "win_hint": "Нажми кнопку выше, чтобы считать параметры запущенной игры.",
        "win_pick_prompt": "Кликни по окну игры курсором-перекрестием...",
        "win_pick_err": "Выбор отменён или ошибка: {err}",
        "win_parse_err": "Не удалось разобрать ответ KWin.",
        "win_info_class": "Окно: «{caption}» | Класс (resourceClass): {rc}",
        "win_info_empty": (
            "Окно: «{caption}» | Класс (resourceClass): (пусто — игра не задаёт app_id). "
            "Автоматически выбран режим «Правило KWin по заголовку»."
        ),
        "win_info_df": " | Текущий .desktop: {df}",
        "mode_desktop": "Прописать StartupWMClass в .desktop",
        "mode_kwin": "Правило KWin по заголовку (если класс пустой)",
        "step2_title": "2. Выбрать .desktop-файл ярлыка (~/.local/share/applications)",
        "search_ph": "Поиск по названию или файлу...",
        "games_only": "Только игры / Steam",
        "reload": "Обновить",
        "batch_steam": "Автофикс Steam (.desktop)",
        "batch_title": "Пакетный фикс Steam",
        "batch_done": "Обновлено ярлыков Steam: {count} (добавлен StartupWMClass=steam_app_<ID>).",
        "batch_none": "Нечего обновлять: у всех Steam-ярлыков уже есть StartupWMClass или не найден AppID.",
        "apply_desktop": "Прописать StartupWMClass",
        "apply_kwin": "Создать правило KWin",
        "dbus_err_title": "Ошибка DBus",
        "dbus_kwin_err": "Не удалось подключиться к org.kde.KWin /KWin.\nУбедись, что используется KDE Plasma (KWin).",
        "dbus_script_err": "Интерфейс org.kde.KWin /Scripting недоступен.",
        "kwin_err_title": "Ошибка KWin",
        "windows_title": "Окна",
        "windows_empty": "Открытые окна не найдены.",
        "windows_dialog_title": "Выбери окно игры",
        "untitled": "(без заголовка)",
        "empty": "(пусто)",
        "current_df": "(сейчас: {df})",
        "write_err_title": "Ошибка записи",
        "done_title": "Готово",
        "status_kwin": "Готово: правило KWin для «{title}» -> {stem}",
        "msg_kwin": (
            "Правило KWin создано в {path}:\n"
            "Заголовок «{title}» -> {stem}.desktop\n\n"
            "KWin перезагрузил правила — иконка на панели должна обновиться сразу."
        ),
        "status_desktop": "Готово: StartupWMClass={wm} записан в {file}",
        "msg_desktop": (
            "Строка StartupWMClass={wm} добавлена в:\n{path}\n\n"
            "Перезапусти игру (или подожди пару секунд), чтобы KDE обновил иконку."
        ),
        "tray_show": "Открыть окно",
        "tray_bg_autofix": "Автоисправление в фоне",
        "tray_run_now": "Запустить автоисправление сейчас",
        "tray_quit": "Выход",
        "settings_btn": "Настройки",
        "settings_title": "Настройки",
        "opt_enable_tray": "Показывать иконку в системном трее",
        "opt_minimize_tray": "Сворачивать в трей при закрытии",
        "opt_bg_autofix": "Автоисправление в фоне (Steam и запущенные игры)",
        "opt_autostart": "Запускать в трее при входе",
        "tray_msg_steam": "Автоматически обновлено ярлыков Steam: {count}.",
        "tray_msg_window": "Автоматически исправлена иконка для «{caption}» -> {stem}.",
        "method_label": "Способ:",
        "mode_symlink": "Создать симлинк <app_id>.desktop",
        "mode_steam_env": "Параметры запуска Steam (SDL / XWayland)",
        "match_exact": "Точное совпадение",
        "match_substring": "Содержит подстроку",
        "copy_btn": "Копировать",
        "copied_status": "Скопировано: {cmd}",
        "apply_symlink": "Создать симлинк",
        "status_symlink": "Готово: симлинк {link} -> {target}",
        "msg_symlink": "Создан симлинк:\n{link} -> {target}\n\nПерезапусти игру, чтобы KDE подхватил иконку.",
        "hint_mode_desktop": "Как работает: дописывает StartupWMClass=<класс> в .desktop-файл. Подходит для большинства игр с непустым классом (CS2, Proton).",
        "hint_mode_kwin": "Как работает: создаёт правило в ~/.config/kwinrulesrc по заголовку окна и сразу перезагружает KWin. Идеально при пустом app_id (ETS2).",
        "hint_mode_symlink": "Как работает: создаёт символическую ссылку <app_id>.desktop на ярлык игры. Нативный способ Wayland без правки оригинала.",
        "hint_mode_steam_env": "Как работает: вставь в Steam -> Свойства -> Параметры запуска. Заставляет SDL2/3 отдать app_id или запуститься через XWayland.",
        "opt_systemd": "Установить как сервис systemd --user",
        "hint_enable_tray": "Показывает значок в системном трее KDE для быстрого доступа.",
        "hint_minimize_tray": "Прячет окно в трей вместо выхода при нажатии на крестик.",
        "hint_bg_autofix": "Слушает событие KWin windowAdded, читает SteamAppId из /proc и автоматически фиксит новые ярлыки Steam.",
        "hint_autostart": "Создаёт ~/.config/autostart/wayland-icon-fixer.desktop с флагом --tray.",
        "hint_systemd": "Управляет ~/.config/systemd/user/wayland-icon-fixer.service через systemctl --user.",
    },
    "de": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "Sprache:",
        "step1_title": "1. Fensterkennung ermitteln (app_id / WM_CLASS)",
        "pick_click": "Fenster per Klick wählen (Fadenkreuz)",
        "pick_list": "Aus offenen Fenstern wählen",
        "caption_label": "Fenstertitel:",
        "caption_ph": "z. B. Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "z. B. cs2 oder steam_app_227300",
        "win_hint": "Klicke oben auf eine Schaltfläche, um die Eigenschaften des Spiels auszulesen.",
        "win_pick_prompt": "Klicke mit dem Fadenkreuz auf das Spielfenster...",
        "win_pick_err": "Auswahl abgebrochen oder Fehler: {err}",
        "win_parse_err": "KWin-Antwort konnte nicht verarbeitet werden.",
        "win_info_class": "Fenster: „{caption}“ | Klasse (resourceClass): {rc}",
        "win_info_empty": (
            "Fenster: „{caption}“ | Klasse (resourceClass): (leer — App setzt keine app_id). "
            "Automatisch auf „KWin-Regel nach Fenstertitel“ umgestellt."
        ),
        "win_info_df": " | Aktuelle .desktop: {df}",
        "mode_desktop": "StartupWMClass in .desktop schreiben",
        "mode_kwin": "KWin-Regel nach Fenstertitel (bei leerer app_id)",
        "step2_title": "2. .desktop-Verknüpfung wählen (~/.local/share/applications)",
        "search_ph": "Nach Name oder Dateiname suchen...",
        "games_only": "Nur Spiele / Steam",
        "reload": "Aktualisieren",
        "batch_steam": "Steam-Auto-Fix (.desktop)",
        "batch_title": "Steam-Stapelkorrektur",
        "batch_done": "{count} Steam-.desktop-Datei(en) mit StartupWMClass=steam_app_<ID> aktualisiert.",
        "batch_none": "Keine Aktualisierung nötig (alle Steam-Dateien haben bereits StartupWMClass oder keine AppID).",
        "apply_desktop": "StartupWMClass schreiben",
        "apply_kwin": "KWin-Regel erstellen",
        "dbus_err_title": "DBus-Fehler",
        "dbus_kwin_err": "Verbindung zu org.kde.KWin /KWin fehlgeschlagen.\nStelle sicher, dass KDE Plasma (KWin) läuft.",
        "dbus_script_err": "org.kde.KWin /Scripting-Schnittstelle nicht verfügbar.",
        "kwin_err_title": "KWin-Fehler",
        "windows_title": "Fenster",
        "windows_empty": "Keine offenen Fenster gefunden.",
        "windows_dialog_title": "Spielfenster auswählen",
        "untitled": "(ohne Titel)",
        "empty": "(leer)",
        "current_df": "(aktuell: {df})",
        "write_err_title": "Schreibfehler",
        "done_title": "Fertig",
        "status_kwin": "Fertig: KWin-Regel für „{title}“ -> {stem}",
        "msg_kwin": (
            "KWin-Regel gespeichert in {path}:\n"
            "Titel „{title}“ -> {stem}.desktop\n\n"
            "KWin hat die Regeln neu geladen — das Symbol sollte sich sofort aktualisieren."
        ),
        "status_desktop": "Fertig: StartupWMClass={wm} in {file} geschrieben",
        "msg_desktop": (
            "StartupWMClass={wm} hinzugefügt zu:\n{path}\n\n"
            "Starte das Spiel neu (oder warte kurz), damit KDE das Symbol aktualisiert."
        ),
        "tray_show": "Fenster öffnen",
        "tray_bg_autofix": "Hintergrund-Auto-Fix",
        "tray_run_now": "Auto-Fix jetzt ausführen",
        "tray_quit": "Beenden",
        "settings_btn": "Einstellungen",
        "settings_title": "Einstellungen",
        "opt_enable_tray": "Symbol im System-Tray anzeigen",
        "opt_minimize_tray": "Beim Schließen in den Tray minimieren",
        "opt_bg_autofix": "Hintergrund-Auto-Fix (Steam & laufende Spiele)",
        "opt_autostart": "Beim Anmelden im Tray starten",
        "tray_msg_steam": "{count} Steam-.desktop-Datei(en) automatisch korrigiert.",
        "tray_msg_window": "Symbol für „{caption}“ automatisch korrigiert -> {stem}.",
        "method_label": "Methode:",
        "mode_symlink": "Symlink <app_id>.desktop erstellen",
        "mode_steam_env": "Steam-Startoptionen (SDL / XWayland)",
        "match_exact": "Exakter Titel",
        "match_substring": "Enthält Text",
        "copy_btn": "Kopieren",
        "copied_status": "Kopiert: {cmd}",
        "apply_symlink": "Symlink erstellen",
        "status_symlink": "Fertig: Symlink {link} -> {target}",
        "msg_symlink": "Symlink erstellt:\n{link} -> {target}\n\nSpiel neu starten, damit KDE das Symbol lädt.",
        "hint_mode_desktop": "Funktionsweise: Schreibt StartupWMClass=<Klasse> in die .desktop-Datei. Ideal für Spiele mit vorhandener Klasse (CS2, Proton).",
        "hint_mode_kwin": "Funktionsweise: Erstellt eine Regel in ~/.config/kwinrulesrc nach Fenstertitel und lädt KWin sofort neu. Ideal bei leerer app_id (ETS2).",
        "hint_mode_symlink": "Funktionsweise: Erstellt einen <app_id>.desktop-Symlink auf die Spielverknüpfung, ohne das Original zu ändern.",
        "hint_mode_steam_env": "Funktionsweise: In Steam -> Eigenschaften -> Startoptionen einfügen. Zwingt SDL2/3 zu einer app_id oder XWayland.",
        "opt_systemd": "Als systemd --user-Dienst installieren",
        "hint_enable_tray": "Zeigt ein Symbol im KDE-System-Tray für schnellen Zugriff.",
        "hint_minimize_tray": "Minimiert das Fenster beim Schließen in den Tray statt es zu beenden.",
        "hint_bg_autofix": "Reagiert auf KWin windowAdded, liest SteamAppId aus /proc und korrigiert neue Steam-.desktop-Dateien.",
        "hint_autostart": "Erstellt ~/.config/autostart/wayland-icon-fixer.desktop mit --tray.",
        "hint_systemd": "Verwaltet ~/.config/systemd/user/wayland-icon-fixer.service über systemctl --user.",
    },
    "fr": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "Langue :",
        "step1_title": "1. Détecter l'identité de la fenêtre (app_id / WM_CLASS)",
        "pick_click": "Sélectionner par clic (viseur)",
        "pick_list": "Choisir parmi les fenêtres ouvertes",
        "caption_label": "Titre de la fenêtre :",
        "caption_ph": "ex. Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass :",
        "wmclass_ph": "ex. cs2 ou steam_app_227300",
        "win_hint": "Cliquez sur un bouton ci-dessus pour lire les propriétés du jeu.",
        "win_pick_prompt": "Cliquez sur la fenêtre du jeu avec le viseur...",
        "win_pick_err": "Sélection annulée ou erreur : {err}",
        "win_parse_err": "Impossible d'analyser la réponse de KWin.",
        "win_info_class": "Fenêtre : « {caption} » | Classe (resourceClass) : {rc}",
        "win_info_empty": (
            "Fenêtre : « {caption} » | Classe (resourceClass) : (vide — l'application ne définit pas d'app_id). "
            "Passage automatique à « Règle KWin par titre »."
        ),
        "win_info_df": " | .desktop actuel : {df}",
        "mode_desktop": "Écrire StartupWMClass dans .desktop",
        "mode_kwin": "Règle KWin par titre (si app_id vide)",
        "step2_title": "2. Sélectionner le raccourci .desktop (~/.local/share/applications)",
        "search_ph": "Rechercher par nom ou fichier...",
        "games_only": "Jeux / Steam uniquement",
        "reload": "Actualiser",
        "batch_steam": "Auto-fix Steam (.desktop)",
        "batch_title": "Correction groupée Steam",
        "batch_done": "{count} fichier(s) .desktop Steam mis à jour avec StartupWMClass=steam_app_<ID>.",
        "batch_none": "Aucun fichier Steam à mettre à jour.",
        "apply_desktop": "Écrire StartupWMClass",
        "apply_kwin": "Créer une règle KWin",
        "dbus_err_title": "Erreur DBus",
        "dbus_kwin_err": "Impossible de se connecter à org.kde.KWin /KWin.\nVérifiez que KDE Plasma (KWin) est actif.",
        "dbus_script_err": "L'interface org.kde.KWin /Scripting est indisponible.",
        "kwin_err_title": "Erreur KWin",
        "windows_title": "Fenêtres",
        "windows_empty": "Aucune fenêtre ouverte trouvée.",
        "windows_dialog_title": "Sélectionner la fenêtre du jeu",
        "untitled": "(sans titre)",
        "empty": "(vide)",
        "current_df": "(actuel : {df})",
        "write_err_title": "Erreur d'écriture",
        "done_title": "Terminé",
        "status_kwin": "Terminé : règle KWin pour « {title} » -> {stem}",
        "msg_kwin": (
            "Règle KWin enregistrée dans {path} :\n"
            "Titre « {title} » -> {stem}.desktop\n\n"
            "KWin a rechargé les règles — l'icône devrait se mettre à jour immédiatement."
        ),
        "status_desktop": "Terminé : StartupWMClass={wm} écrit dans {file}",
        "msg_desktop": (
            "StartupWMClass={wm} ajouté à :\n{path}\n\n"
            "Redémarrez le jeu pour que KDE actualise l'icône."
        ),
        "tray_show": "Ouvrir la fenêtre",
        "tray_bg_autofix": "Correction auto en arrière-plan",
        "tray_run_now": "Exécuter la correction maintenant",
        "tray_quit": "Quitter",
        "settings_btn": "Paramètres",
        "settings_title": "Paramètres",
        "opt_enable_tray": "Afficher l'icône dans la zone de notification",
        "opt_minimize_tray": "Réduire dans la zone de notification à la fermeture",
        "opt_bg_autofix": "Correction auto en arrière-plan (Steam et jeux)",
        "opt_autostart": "Démarrer dans le tray à la connexion",
        "tray_msg_steam": "{count} fichier(s) .desktop Steam corrigé(s) automatiquement.",
        "tray_msg_window": "Icône corrigée automatiquement pour « {caption} » -> {stem}.",
        "method_label": "Méthode :",
        "mode_symlink": "Créer un lien symbolique <app_id>.desktop",
        "mode_steam_env": "Options de lancement Steam (SDL / XWayland)",
        "match_exact": "Titre exact",
        "match_substring": "Contient",
        "copy_btn": "Copier",
        "copied_status": "Copié : {cmd}",
        "apply_symlink": "Créer le lien",
        "status_symlink": "Terminé : lien {link} -> {target}",
        "msg_symlink": "Lien créé :\n{link} -> {target}\n\nRedémarrez le jeu pour actualiser l'icône.",
        "hint_mode_desktop": "Fonctionnement : écrit StartupWMClass=<classe> dans le fichier .desktop. Idéal pour CS2 et Proton.",
        "hint_mode_kwin": "Fonctionnement : crée une règle dans ~/.config/kwinrulesrc par titre et recharge KWin immédiatement. Idéal si app_id est vide (ETS2).",
        "hint_mode_symlink": "Fonctionnement : crée un lien <app_id>.desktop vers le raccourci du jeu sans modifier l'original.",
        "hint_mode_steam_env": "Fonctionnement : collez dans Steam -> Propriétés -> Options de lancement pour forcer SDL app_id ou XWayland.",
        "opt_systemd": "Installer en tant que service systemd --user",
        "hint_enable_tray": "Affiche une icône dans la zone de notification KDE.",
        "hint_minimize_tray": "Réduit la fenêtre dans le tray à la fermeture au lieu de quitter.",
        "hint_bg_autofix": "Écoute windowAdded de KWin, lit SteamAppId dans /proc et corrige les nouveaux fichiers Steam.",
        "hint_autostart": "Crée ~/.config/autostart/wayland-icon-fixer.desktop avec --tray.",
        "hint_systemd": "Gère ~/.config/systemd/user/wayland-icon-fixer.service via systemctl --user.",
    },
    "es": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "Idioma:",
        "step1_title": "1. Detectar identidad de ventana (app_id / WM_CLASS)",
        "pick_click": "Elegir ventana haciendo clic",
        "pick_list": "Elegir de ventanas abiertas",
        "caption_label": "Título:",
        "caption_ph": "ej. Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "ej. cs2 o steam_app_227300",
        "win_hint": "Pulsa un botón arriba para leer las propiedades del juego en ejecución.",
        "win_pick_prompt": "Haz clic en la ventana del juego con el cursor...",
        "win_pick_err": "Selección cancelada o error: {err}",
        "win_parse_err": "No se pudo analizar la respuesta de KWin.",
        "win_info_class": "Ventana: «{caption}» | Clase (resourceClass): {rc}",
        "win_info_empty": (
            "Ventana: «{caption}» | Clase (resourceClass): (vacío — la app no define app_id). "
            "Cambiado automáticamente a «Regla KWin por título»."
        ),
        "win_info_df": " | .desktop actual: {df}",
        "mode_desktop": "Escribir StartupWMClass en .desktop",
        "mode_kwin": "Regla KWin por título (si app_id está vacío)",
        "step2_title": "2. Seleccionar acceso .desktop (~/.local/share/applications)",
        "search_ph": "Buscar por nombre o archivo...",
        "games_only": "Solo juegos / Steam",
        "reload": "Actualizar",
        "batch_steam": "Auto-fix Steam (.desktop)",
        "batch_title": "Corrección masiva de Steam",
        "batch_done": "Se actualizaron {count} archivo(s) .desktop de Steam con StartupWMClass=steam_app_<ID>.",
        "batch_none": "No fue necesario actualizar ningún archivo de Steam.",
        "apply_desktop": "Escribir StartupWMClass",
        "apply_kwin": "Crear regla KWin",
        "dbus_err_title": "Error DBus",
        "dbus_kwin_err": "No se pudo conectar a org.kde.KWin /KWin.\nAsegúrate de usar KDE Plasma (KWin).",
        "dbus_script_err": "La interfaz org.kde.KWin /Scripting no está disponible.",
        "kwin_err_title": "Error de KWin",
        "windows_title": "Ventanas",
        "windows_empty": "No se encontraron ventanas abiertas.",
        "windows_dialog_title": "Seleccionar ventana del juego",
        "untitled": "(sin título)",
        "empty": "(vacío)",
        "current_df": "(actual: {df})",
        "write_err_title": "Error de escritura",
        "done_title": "Listo",
        "status_kwin": "Listo: regla KWin para «{title}» -> {stem}",
        "msg_kwin": (
            "Regla KWin guardada en {path}:\n"
            "Título «{title}» -> {stem}.desktop\n\n"
            "KWin recargó las reglas — el icono del panel debería actualizarse al instante."
        ),
        "status_desktop": "Listo: StartupWMClass={wm} escrito en {file}",
        "msg_desktop": (
            "Se añadió StartupWMClass={wm} a:\n{path}\n\n"
            "Reinicia el juego para que KDE actualice el icono."
        ),
        "tray_show": "Abrir ventana",
        "tray_bg_autofix": "Autocorrección en segundo plano",
        "tray_run_now": "Ejecutar autocorrección ahora",
        "tray_quit": "Salir",
        "settings_btn": "Ajustes",
        "settings_title": "Ajustes",
        "opt_enable_tray": "Mostrar icono en la bandeja del sistema",
        "opt_minimize_tray": "Minimizar a la bandeja al cerrar",
        "opt_bg_autofix": "Autocorrección en segundo plano (Steam y juegos)",
        "opt_autostart": "Iniciar en bandeja al iniciar sesión",
        "tray_msg_steam": "Se corrigieron automáticamente {count} archivo(s) .desktop de Steam.",
        "tray_msg_window": "Icono corregido automáticamente para «{caption}» -> {stem}.",
        "method_label": "Método:",
        "mode_symlink": "Crear enlace simbólico <app_id>.desktop",
        "mode_steam_env": "Parámetros de Steam (SDL / XWayland)",
        "match_exact": "Título exacto",
        "match_substring": "Contiene texto",
        "copy_btn": "Copiar",
        "copied_status": "Copiado: {cmd}",
        "apply_symlink": "Crear enlace",
        "status_symlink": "Listo: enlace {link} -> {target}",
        "msg_symlink": "Enlace creado:\n{link} -> {target}\n\nReinicia el juego para actualizar el icono.",
        "hint_mode_desktop": "Cómo funciona: escribe StartupWMClass=<clase> en el .desktop. Ideal para CS2 y juegos de Proton.",
        "hint_mode_kwin": "Cómo funciona: crea una regla en ~/.config/kwinrulesrc por título y recarga KWin al instante. Ideal si app_id está vacío (ETS2).",
        "hint_mode_symlink": "Cómo funciona: crea un enlace <app_id>.desktop hacia el acceso del juego sin modificar el original.",
        "hint_mode_steam_env": "Cómo funciona: pégalo en Steam -> Propiedades -> Parámetros de lanzamiento para forzar app_id de SDL o XWayland.",
        "opt_systemd": "Instalar como servicio systemd --user",
        "hint_enable_tray": "Muestra un icono en la bandeja del sistema KDE.",
        "hint_minimize_tray": "Oculta la ventana en la bandeja al cerrar en lugar de salir.",
        "hint_bg_autofix": "Escucha windowAdded de KWin, lee SteamAppId de /proc y corrige nuevos accesos de Steam.",
        "hint_autostart": "Crea ~/.config/autostart/wayland-icon-fixer.desktop con --tray.",
        "hint_systemd": "Gestiona ~/.config/systemd/user/wayland-icon-fixer.service con systemctl --user.",
    },
    "pt": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "Idioma:",
        "step1_title": "1. Detectar identidade da janela (app_id / WM_CLASS)",
        "pick_click": "Selecionar janela por clique",
        "pick_list": "Escolher das janelas abertas",
        "caption_label": "Título:",
        "caption_ph": "ex. Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "ex. cs2 ou steam_app_227300",
        "win_hint": "Clique num botão acima para ler as propriedades da janela do jogo.",
        "win_pick_prompt": "Clique na janela do jogo com a mira...",
        "win_pick_err": "Seleção cancelada ou erro: {err}",
        "win_parse_err": "Falha ao analisar a resposta do KWin.",
        "win_info_class": "Janela: «{caption}» | Classe (resourceClass): {rc}",
        "win_info_empty": (
            "Janela: «{caption}» | Classe (resourceClass): (vazio — o app não define app_id). "
            "Alterado automaticamente para «Regra KWin por título»."
        ),
        "win_info_df": " | .desktop atual: {df}",
        "mode_desktop": "Gravar StartupWMClass no .desktop",
        "mode_kwin": "Regra KWin por título (para app_id vazio)",
        "step2_title": "2. Selecionar atalho .desktop (~/.local/share/applications)",
        "search_ph": "Pesquisar por nome ou arquivo...",
        "games_only": "Apenas jogos / Steam",
        "reload": "Atualizar",
        "batch_steam": "Auto-fix Steam (.desktop)",
        "batch_title": "Correção em lote Steam",
        "batch_done": "{count} arquivo(s) .desktop do Steam atualizados com StartupWMClass=steam_app_<ID>.",
        "batch_none": "Nenhum arquivo do Steam precisou de atualização.",
        "apply_desktop": "Gravar StartupWMClass",
        "apply_kwin": "Criar regra KWin",
        "dbus_err_title": "Erro DBus",
        "dbus_kwin_err": "Não foi possível conectar a org.kde.KWin /KWin.\nCertifique-se de usar KDE Plasma (KWin).",
        "dbus_script_err": "Interface org.kde.KWin /Scripting indisponível.",
        "kwin_err_title": "Erro do KWin",
        "windows_title": "Janelas",
        "windows_empty": "Nenhuma janela aberta encontrada.",
        "windows_dialog_title": "Selecionar janela do jogo",
        "untitled": "(sem título)",
        "empty": "(vazio)",
        "current_df": "(atual: {df})",
        "write_err_title": "Erro de gravação",
        "done_title": "Concluído",
        "status_kwin": "Concluído: regra KWin para «{title}» -> {stem}",
        "msg_kwin": (
            "Regra KWin salva em {path}:\n"
            "Título «{title}» -> {stem}.desktop\n\n"
            "O KWin recarregou as regras — o ícone deve atualizar imediatamente."
        ),
        "status_desktop": "Concluído: StartupWMClass={wm} gravado em {file}",
        "msg_desktop": (
            "StartupWMClass={wm} adicionado em:\n{path}\n\n"
            "Reinicie o jogo para o KDE atualizar o ícone."
        ),
        "tray_show": "Abrir janela",
        "tray_bg_autofix": "Correção automática em segundo plano",
        "tray_run_now": "Executar correção agora",
        "tray_quit": "Sair",
        "settings_btn": "Configurações",
        "settings_title": "Configurações",
        "opt_enable_tray": "Mostrar ícone na bandeja do sistema",
        "opt_minimize_tray": "Minimizar para a bandeja ao fechar",
        "opt_bg_autofix": "Correção automática em segundo plano (Steam e jogos)",
        "opt_autostart": "Iniciar na bandeja ao entrar",
        "tray_msg_steam": "{count} arquivo(s) .desktop do Steam corrigidos automaticamente.",
        "tray_msg_window": "Ícone corrigido automaticamente para «{caption}» -> {stem}.",
        "method_label": "Método:",
        "mode_symlink": "Criar link simbólico <app_id>.desktop",
        "mode_steam_env": "Opções de inicialização Steam (SDL / XWayland)",
        "match_exact": "Título exato",
        "match_substring": "Contém texto",
        "copy_btn": "Copiar",
        "copied_status": "Copiado: {cmd}",
        "apply_symlink": "Criar link",
        "status_symlink": "Concluído: link {link} -> {target}",
        "msg_symlink": "Link criado:\n{link} -> {target}\n\nReinicie o jogo para o KDE atualizar o ícone.",
        "hint_mode_desktop": "Como funciona: grava StartupWMClass=<classe> no .desktop. Ideal para CS2 e jogos Proton.",
        "hint_mode_kwin": "Como funciona: cria uma regra em ~/.config/kwinrulesrc por título e recarrega o KWin na hora. Ideal para app_id vazio (ETS2).",
        "hint_mode_symlink": "Como funciona: cria um link <app_id>.desktop apontando para o atalho do jogo sem editar o original.",
        "hint_mode_steam_env": "Como funciona: cole em Steam -> Propriedades -> Opções de inicialização para forçar app_id do SDL ou XWayland.",
        "opt_systemd": "Instalar como serviço systemd --user",
        "hint_enable_tray": "Mostra um ícone na bandeja do sistema KDE.",
        "hint_minimize_tray": "Oculta a janela na bandeja ao fechar em vez de sair.",
        "hint_bg_autofix": "Ouve windowAdded do KWin, lê SteamAppId de /proc e corrige novos atalhos do Steam.",
        "hint_autostart": "Cria ~/.config/autostart/wayland-icon-fixer.desktop com --tray.",
        "hint_systemd": "Gerencia ~/.config/systemd/user/wayland-icon-fixer.service via systemctl --user.",
    },
    "pl": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "Język:",
        "step1_title": "1. Wykryj identyfikator okna (app_id / WM_CLASS)",
        "pick_click": "Wskaż okno kliknięciem (celownik)",
        "pick_list": "Wybierz z otwartych okien",
        "caption_label": "Tytuł okna:",
        "caption_ph": "np. Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "np. cs2 lub steam_app_227300",
        "win_hint": "Kliknij przycisk powyżej, aby odczytać właściwości uruchomionej gry.",
        "win_pick_prompt": "Kliknij okno gry celownikiem...",
        "win_pick_err": "Anulowano wybór lub błąd: {err}",
        "win_parse_err": "Nie udało się przetworzyć odpowiedzi KWin.",
        "win_info_class": "Okno: „{caption}” | Klasa (resourceClass): {rc}",
        "win_info_empty": (
            "Okno: „{caption}” | Klasa (resourceClass): (puste — aplikacja nie ustawia app_id). "
            "Automatycznie wybrano tryb „Reguła KWin wg tytułu”."
        ),
        "win_info_df": " | Bieżący .desktop: {df}",
        "mode_desktop": "Zapisz StartupWMClass w .desktop",
        "mode_kwin": "Reguła KWin wg tytułu (dla pustego app_id)",
        "step2_title": "2. Wybierz skrót .desktop (~/.local/share/applications)",
        "search_ph": "Szukaj po nazwie lub pliku...",
        "games_only": "Tylko gry / Steam",
        "reload": "Odśwież",
        "batch_steam": "Auto-fix Steam (.desktop)",
        "batch_title": "Masowa naprawa Steam",
        "batch_done": "Zaktualizowano plików .desktop Steam: {count} (dodano StartupWMClass=steam_app_<ID>).",
        "batch_none": "Brak plików Steam wymagających aktualizacji.",
        "apply_desktop": "Zapisz StartupWMClass",
        "apply_kwin": "Utwórz regułę KWin",
        "dbus_err_title": "Błąd DBus",
        "dbus_kwin_err": "Nie można połączyć z org.kde.KWin /KWin.\nUpewnij się, że używasz KDE Plasma (KWin).",
        "dbus_script_err": "Interfejs org.kde.KWin /Scripting jest niedostępny.",
        "kwin_err_title": "Błąd KWin",
        "windows_title": "Okna",
        "windows_empty": "Nie znaleziono otwartych okien.",
        "windows_dialog_title": "Wybierz okno gry",
        "untitled": "(bez tytułu)",
        "empty": "(puste)",
        "current_df": "(obecnie: {df})",
        "write_err_title": "Błąd zapisu",
        "done_title": "Gotowe",
        "status_kwin": "Gotowe: reguła KWin dla „{title}” -> {stem}",
        "msg_kwin": (
            "Reguła KWin zapisana w {path}:\n"
            "Tytuł „{title}” -> {stem}.desktop\n\n"
            "KWin przeładował reguły — ikona na panelu powinna odświeżyć się od razu."
        ),
        "status_desktop": "Gotowe: StartupWMClass={wm} zapisano w {file}",
        "msg_desktop": (
            "Dodano StartupWMClass={wm} do:\n{path}\n\n"
            "Uruchom ponownie grę, aby KDE odświeżyło ikonę."
        ),
        "tray_show": "Otwórz okno",
        "tray_bg_autofix": "Automatyczna naprawa w tle",
        "tray_run_now": "Uruchom naprawę teraz",
        "tray_quit": "Zakończ",
        "settings_btn": "Ustawienia",
        "settings_title": "Ustawienia",
        "opt_enable_tray": "Pokaż ikonę w zasobniku systemowym",
        "opt_minimize_tray": "Minimalizuj do zasobnika przy zamknięciu",
        "opt_bg_autofix": "Automatyczna naprawa w tle (Steam i uruchomione gry)",
        "opt_autostart": "Uruchamiaj w zasobniku po zalogowaniu",
        "tray_msg_steam": "Automatycznie naprawiono plików .desktop Steam: {count}.",
        "tray_msg_window": "Automatycznie naprawiono ikonę dla „{caption}” -> {stem}.",
        "method_label": "Metoda:",
        "mode_symlink": "Utwórz dowiązanie <app_id>.desktop",
        "mode_steam_env": "Opcje uruchamiania Steam (SDL / XWayland)",
        "match_exact": "Dokładny tytuł",
        "match_substring": "Zawiera tekst",
        "copy_btn": "Kopiuj",
        "copied_status": "Skopiowano: {cmd}",
        "apply_symlink": "Utwórz dowiązanie",
        "status_symlink": "Gotowe: dowiązanie {link} -> {target}",
        "msg_symlink": "Utworzono dowiązanie:\n{link} -> {target}\n\nUruchom grę ponownie, aby KDE odświeżyło ikonę.",
        "hint_mode_desktop": "Jak działa: zapisuje StartupWMClass=<klasa> w pliku .desktop. Najlepsze dla CS2 i Proton.",
        "hint_mode_kwin": "Jak działa: tworzy regułę w ~/.config/kwinrulesrc wg tytułu i od razu przeładowuje KWin. Idealne dla pustego app_id (ETS2).",
        "hint_mode_symlink": "Jak działa: tworzy dowiązanie <app_id>.desktop do skrótu gry bez edycji oryginału.",
        "hint_mode_steam_env": "Jak działa: wklej w Steam -> Właściwości -> Opcje uruchamiania, aby wymusić app_id SDL lub XWayland.",
        "opt_systemd": "Zainstaluj jako usługę systemd --user",
        "hint_enable_tray": "Pokazuje ikonę w zasobniku systemowym KDE.",
        "hint_minimize_tray": "Chowa okno do zasobnika przy zamknięciu zamiast zamykać aplikację.",
        "hint_bg_autofix": "Nasłuchuje windowAdded w KWin, czyta SteamAppId z /proc i naprawia nowe skróty Steam.",
        "hint_autostart": "Tworzy ~/.config/autostart/wayland-icon-fixer.desktop z --tray.",
        "hint_systemd": "Zarządza ~/.config/systemd/user/wayland-icon-fixer.service przez systemctl --user.",
    },
    "zh": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "语言:",
        "step1_title": "1. 检测窗口标识 (app_id / WM_CLASS)",
        "pick_click": "点击选择窗口 (十字准星)",
        "pick_list": "从已打开的窗口中选择",
        "caption_label": "窗口标题:",
        "caption_ph": "例如: Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "例如: cs2 或 steam_app_227300",
        "win_hint": "点击上方按钮以读取正在运行的游戏窗口属性。",
        "win_pick_prompt": "请使用十字准星点击游戏窗口...",
        "win_pick_err": "已取消选择或出错: {err}",
        "win_parse_err": "无法解析 KWin 返回的数据。",
        "win_info_class": "窗口: “{caption}” | 类 (resourceClass): {rc}",
        "win_info_empty": (
            "窗口: “{caption}” | 类 (resourceClass): (空 — 应用未设置 app_id)。"
            "已自动切换为“按标题创建 KWin 规则”。"
        ),
        "win_info_df": " | 当前 .desktop: {df}",
        "mode_desktop": "将 StartupWMClass 写入 .desktop",
        "mode_kwin": "按窗口标题创建 KWin 规则 (用于空 app_id)",
        "step2_title": "2. 选择 .desktop 快捷方式 (~/.local/share/applications)",
        "search_ph": "按名称或文件名搜索...",
        "games_only": "仅显示游戏 / Steam",
        "reload": "刷新",
        "batch_steam": "批量修复 Steam (.desktop)",
        "batch_title": "Steam 批量修复",
        "batch_done": "已更新 {count} 个 Steam .desktop 文件 (添加 StartupWMClass=steam_app_<ID>)。",
        "batch_none": "没有需要更新的 Steam .desktop 文件。",
        "apply_desktop": "写入 StartupWMClass",
        "apply_kwin": "创建 KWin 规则",
        "dbus_err_title": "DBus 错误",
        "dbus_kwin_err": "无法连接到 org.kde.KWin /KWin。\n请确保正在使用 KDE Plasma (KWin)。",
        "dbus_script_err": "org.kde.KWin /Scripting 接口不可用。",
        "kwin_err_title": "KWin 错误",
        "windows_title": "窗口",
        "windows_empty": "未找到常规打开的窗口。",
        "windows_dialog_title": "选择游戏窗口",
        "untitled": "(无标题)",
        "empty": "(空)",
        "current_df": "(当前: {df})",
        "write_err_title": "写入错误",
        "done_title": "完成",
        "status_kwin": "完成: 已为“{title}”创建 KWin 规则 -> {stem}",
        "msg_kwin": (
            "KWin 规则已保存至 {path}:\n"
            "标题 “{title}” -> {stem}.desktop\n\n"
            "KWin 已重新加载规则 — 任务栏图标应立即更新。"
        ),
        "status_desktop": "完成: 已将 StartupWMClass={wm} 写入 {file}",
        "msg_desktop": (
            "已将 StartupWMClass={wm} 添加到:\n{path}\n\n"
            "请重启游戏以便 KDE 刷新图标。"
        ),
        "tray_show": "打开窗口",
        "tray_bg_autofix": "后台自动修复",
        "tray_run_now": "立即运行自动修复",
        "tray_quit": "退出",
        "settings_btn": "设置",
        "settings_title": "设置",
        "opt_enable_tray": "在系统托盘中显示图标",
        "opt_minimize_tray": "关闭时最小化到托盘",
        "opt_bg_autofix": "后台自动修复 (Steam 与运行中的游戏)",
        "opt_autostart": "登录时在托盘中启动",
        "tray_msg_steam": "已自动修复 {count} 个 Steam .desktop 文件。",
        "tray_msg_window": "已为“{caption}”自动修复图标 -> {stem}。",
        "method_label": "修复方式:",
        "mode_symlink": "创建 <app_id>.desktop 符号链接",
        "mode_steam_env": "Steam 启动选项 (SDL / XWayland)",
        "match_exact": "精确匹配标题",
        "match_substring": "包含子字符串",
        "copy_btn": "复制",
        "copied_status": "已复制到剪贴板: {cmd}",
        "apply_symlink": "创建符号链接",
        "status_symlink": "完成: 符号链接 {link} -> {target}",
        "msg_symlink": "已创建符号链接:\n{link} -> {target}\n\n请重启游戏以便 KDE 刷新图标。",
        "hint_mode_desktop": "原理: 将 StartupWMClass=<类> 写入 .desktop 文件。适合大多数具有非空类的游戏 (CS2、Proton)。",
        "hint_mode_kwin": "原理: 在 ~/.config/kwinrulesrc 中按窗口标题创建规则并立即重载 KWin。适合空 app_id 的游戏 (ETS2)。",
        "hint_mode_symlink": "原理: 创建指向游戏 .desktop 的 <app_id>.desktop 符号链接，无需修改原文件。",
        "hint_mode_steam_env": "原理: 粘贴到 Steam -> 属性 -> 启动选项，强制 SDL2/3 暴露 Wayland app_id 或改用 XWayland。",
        "opt_systemd": "作为 systemd --user 服务安装",
        "hint_enable_tray": "在 KDE 系统托盘中显示图标以便快速访问。",
        "hint_minimize_tray": "关闭窗口时最小化到托盘而不是退出。",
        "hint_bg_autofix": "监听 KWin windowAdded 事件，从 /proc 读取 SteamAppId 并自动修复新 Steam 快捷方式。",
        "hint_autostart": "创建带 --tray 的 ~/.config/autostart/wayland-icon-fixer.desktop。",
        "hint_systemd": "通过 systemctl --user 管理 ~/.config/systemd/user/wayland-icon-fixer.service。",
    },
    "ja": {
        "app_title": "Wayland Icon Fixer — KDE Plasma",
        "lang_label": "言語:",
        "step1_title": "1. ウィンドウ識別子を取得 (app_id / WM_CLASS)",
        "pick_click": "クリックしてウィンドウを選択",
        "pick_list": "開いているウィンドウから選択",
        "caption_label": "タイトル:",
        "caption_ph": "例: Euro Truck Simulator 2",
        "wmclass_label": "StartupWMClass:",
        "wmclass_ph": "例: cs2 または steam_app_227300",
        "win_hint": "上のボタンを押して実行中のゲームウィンドウ情報を取得します。",
        "win_pick_prompt": "十字カーソルでゲームのウィンドウをクリックしてください...",
        "win_pick_err": "選択がキャンセルされたかエラーが発生しました: {err}",
        "win_parse_err": "KWin の応答を解析できませんでした。",
        "win_info_class": "ウィンドウ: 「{caption}」 | クラス (resourceClass): {rc}",
        "win_info_empty": (
            "ウィンドウ: 「{caption}」 | クラス (resourceClass): (空 — app_id 未設定)。"
            "「タイトルによる KWin ルール」に自動切り替えしました。"
        ),
        "win_info_df": " | 現在の .desktop: {df}",
        "mode_desktop": ".desktop に StartupWMClass を書き込む",
        "mode_kwin": "タイトルで KWin ルールを作成 (空の app_id 用)",
        "step2_title": "2. .desktop ショートカットを選択 (~/.local/share/applications)",
        "search_ph": "名前またはファイル名で検索...",
        "games_only": "ゲーム / Steam のみ",
        "reload": "更新",
        "batch_steam": "Steam 一括修正 (.desktop)",
        "batch_title": "Steam 一括自動修正",
        "batch_done": "{count} 件の Steam .desktop ファイルを更新しました (StartupWMClass=steam_app_<ID>)。",
        "batch_none": "更新が必要な Steam .desktop ファイルはありませんでした。",
        "apply_desktop": "StartupWMClass を書き込む",
        "apply_kwin": "KWin ルールを作成",
        "dbus_err_title": "DBus エラー",
        "dbus_kwin_err": "org.kde.KWin /KWin に接続できませんでした。\nKDE Plasma (KWin) を使用しているか確認してください。",
        "dbus_script_err": "org.kde.KWin /Scripting インターフェースが利用できません。",
        "kwin_err_title": "KWin エラー",
        "windows_title": "ウィンドウ",
        "windows_empty": "開いているウィンドウが見つかりませんでした。",
        "windows_dialog_title": "ゲームウィンドウを選択",
        "untitled": "(無題)",
        "empty": "(空)",
        "current_df": "(現在: {df})",
        "write_err_title": "書き込みエラー",
        "done_title": "完了",
        "status_kwin": "完了: 「{title}」の KWin ルール -> {stem}",
        "msg_kwin": (
            "KWin ルールを {path} に保存しました:\n"
            "タイトル 「{title}」 -> {stem}.desktop\n\n"
            "KWin がルールを再読み込みしました。パネルのアイコンがすぐに更新されます。"
        ),
        "status_desktop": "完了: StartupWMClass={wm} を {file} に書き込みました",
        "msg_desktop": (
            "StartupWMClass={wm} を追加しました:\n{path}\n\n"
            "アイコンを更新するにはゲームを再起動してください。"
        ),
        "tray_show": "ウィンドウを開く",
        "tray_bg_autofix": "バックグラウンド自動修正",
        "tray_run_now": "今すぐ自動修正を実行",
        "tray_quit": "終了",
        "settings_btn": "設定",
        "settings_title": "設定",
        "opt_enable_tray": "システムトレイにアイコンを表示",
        "opt_minimize_tray": "閉じるボタンでトレイに最小化",
        "opt_bg_autofix": "バックグラウンド自動修正 (Steam と実行中のゲーム)",
        "opt_autostart": "ログイン時にトレイで起動",
        "tray_msg_steam": "{count} 件の Steam .desktop ファイルを自動修正しました。",
        "tray_msg_window": "「{caption}」のアイコンを自動修正しました -> {stem}。",
        "method_label": "修正方法:",
        "mode_symlink": "<app_id>.desktop シンボリックリンク作成",
        "mode_steam_env": "Steam 起動オプション (SDL / XWayland)",
        "match_exact": "完全一致",
        "match_substring": "部分一致",
        "copy_btn": "コピー",
        "copied_status": "コピーしました: {cmd}",
        "apply_symlink": "リンクを作成",
        "status_symlink": "完了: リンク {link} -> {target}",
        "msg_symlink": "シンボリックリンクを作成しました:\n{link} -> {target}\n\nゲームを再起動すると KDE がアイコンを更新します。",
        "hint_mode_desktop": "仕組み: .desktop に StartupWMClass=<クラス> を書き込みます。CS2 や Proton ゲームに最適です。",
        "hint_mode_kwin": "仕組み: ~/.config/kwinrulesrc にタイトル一致ルールを作成し、即座に KWin を再読み込みします (空の app_id 向け)。",
        "hint_mode_symlink": "仕組み: 元のファイルを編集せず、<app_id>.desktop のシンボリックリンクを作成します。",
        "hint_mode_steam_env": "仕組み: Steam の起動オプションに貼り付けて、SDL の app_id 指定や XWayland 起動を強制します。",
        "opt_systemd": "systemd --user サービスとしてインストール",
        "hint_enable_tray": "KDE システムトレイにアイコンを表示します。",
        "hint_minimize_tray": "ウィンドウを閉じても終了せずトレイに格納します。",
        "hint_bg_autofix": "KWin の windowAdded イベントを監視し、/proc から SteamAppId を読み取って自動修正します。",
        "hint_autostart": "--tray 付きで ~/.config/autostart/wayland-icon-fixer.desktop を作成します。",
        "hint_systemd": "systemctl --user で ~/.config/systemd/user/wayland-icon-fixer.service を管理します。",
    },
}


def detect_default_language() -> str:
    """Return matching supported language code from system locale, defaulting to 'en'."""
    loc = QtCore.QLocale.system().name().lower()
    prefix = loc.split("_")[0].split("-")[0]
    return prefix if prefix in STRINGS else "en"


def parse_desktop_file(path: Path) -> dict:
    """Parse basic fields from the [Desktop Entry] section of a .desktop file."""
    data = {
        "path": path,
        "filename": path.name,
        "stem": path.stem,
        "name": path.stem,
        "exec": "",
        "icon": "",
        "startup_wm_class": "",
        "categories": "",
        "is_steam_or_game": False,
        "steam_app_id": "",
    }
    in_desktop_entry = False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return data

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_desktop_entry = line == "[Desktop Entry]"
            continue
        if not in_desktop_entry or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if key == "Name":
            data["name"] = val
        elif key == "Exec":
            data["exec"] = val
        elif key == "Icon":
            data["icon"] = val
        elif key == "StartupWMClass":
            data["startup_wm_class"] = val
        elif key == "Categories":
            data["categories"] = val

    exec_lower = data["exec"].lower()
    cats_lower = data["categories"].lower()
    if "steam" in exec_lower or "game" in cats_lower or "lutris" in exec_lower or "heroic" in exec_lower:
        data["is_steam_or_game"] = True

    m_exec = STEAM_EXEC_RE.search(data["exec"])
    m_icon = STEAM_ICON_RE.search(data["icon"])
    if m_exec:
        data["steam_app_id"] = m_exec.group(1)
    elif m_icon:
        data["steam_app_id"] = m_icon.group(1)

    return data


def update_startup_wm_class(path: Path, wm_class: str) -> None:
    """Safely add or update StartupWMClass in the [Desktop Entry] section."""
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines(keepends=True)

    new_lines = []
    in_desktop_entry = False
    updated = False
    found_desktop_entry = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_desktop_entry and not updated:
                if new_lines and not new_lines[-1].endswith("\n"):
                    new_lines[-1] += "\n"
                new_lines.append(f"StartupWMClass={wm_class}\n")
                updated = True
            in_desktop_entry = stripped == "[Desktop Entry]"
            if in_desktop_entry:
                found_desktop_entry = True
            new_lines.append(line)
            continue

        if in_desktop_entry and stripped.startswith("StartupWMClass="):
            if not updated:
                new_lines.append(f"StartupWMClass={wm_class}\n")
                updated = True
            continue

        new_lines.append(line)

    if found_desktop_entry and in_desktop_entry and not updated:
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines[-1] += "\n"
        new_lines.append(f"StartupWMClass={wm_class}\n")
        updated = True

    if not found_desktop_entry:
        raise ValueError(f"Missing [Desktop Entry] section in {path.name}.")

    path.write_text("".join(new_lines), encoding="utf-8")


def batch_fix_steam_desktop_files(apps_dir: Path = LOCAL_APPS_DIR) -> int:
    """Add StartupWMClass=steam_app_<ID> to Steam .desktop files that lack StartupWMClass."""
    if not apps_dir.is_dir():
        return 0
    updated_count = 0
    for path in sorted(apps_dir.glob("*.desktop")):
        entry = parse_desktop_file(path)
        app_id = entry["steam_app_id"]
        if app_id and not entry["startup_wm_class"]:
            update_startup_wm_class(path, f"steam_app_{app_id}")
            updated_count += 1
    return updated_count


def refresh_kde_cache(apps_dir: Path = LOCAL_APPS_DIR) -> None:
    """Refresh KDE desktop database / sycoca cache if tools are available."""
    for cmd in (["update-desktop-database", str(apps_dir)], ["kbuildsycoca6"], ["kbuildsycoca5"]):
        if shutil.which(cmd[0]):
            try:
                subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            except OSError:
                pass


def add_or_update_kwin_rule(
    window_title: str,
    desktop_stem: str,
    rules_path: Path = KWIN_RULES_PATH,
    title_match: int = 1,
) -> None:
    """Add or update a KWin window rule in ~/.config/kwinrulesrc to force desktopfile by title."""
    rules_path.parent.mkdir(parents=True, exist_ok=True)
    text = rules_path.read_text(encoding="utf-8", errors="replace") if rules_path.exists() else ""

    sections: dict[str, list[str]] = {}
    order: list[str] = []
    current_sec: str | None = None

    for raw_line in text.splitlines(keepends=True):
        stripped = raw_line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current_sec = stripped[1:-1]
            if current_sec not in sections:
                sections[current_sec] = []
                order.append(current_sec)
            continue
        if current_sec is not None:
            sections[current_sec].append(raw_line)

    existing_rules: list[str] = []
    for line in sections.get("General", []):
        s = line.strip()
        if s.startswith("rules="):
            val = s.split("=", 1)[1].strip()
            if val:
                existing_rules = [r.strip() for r in val.split(",") if r.strip()]
            break

    desc = f"Wayland Icon Fixer: {window_title}"

    target_sec = None
    for sec_id in existing_rules:
        for line in sections.get(sec_id, []):
            if line.strip() == f"Description={desc}":
                target_sec = sec_id
                break
        if target_sec:
            break

    if not target_sec:
        target_sec = str(uuid.uuid4())
        existing_rules.append(target_sec)
        order.append(target_sec)

    sections[target_sec] = [
        f"Description={desc}\n",
        f"desktopfile={desktop_stem}\n",
        "desktopfilerule=2\n",
        f"title={window_title}\n",
        f"titlematch={title_match}\n",
        "types=1\n",
    ]

    if "General" not in sections:
        order.insert(0, "General")
        sections["General"] = []

    gen_lines = [
        line for line in sections["General"]
        if not line.strip().startswith("count=") and not line.strip().startswith("rules=")
    ]
    gen_lines.append(f"count={len(existing_rules)}\n")
    gen_lines.append(f"rules={','.join(existing_rules)}\n")
    sections["General"] = gen_lines

    out_parts = []
    for sec_name in order:
        out_parts.append(f"[{sec_name}]\n")
        body = sections[sec_name]
        out_parts.extend(body)
        if body and not body[-1].endswith("\n"):
            out_parts.append("\n")
        out_parts.append("\n")

    rules_path.write_text("".join(out_parts), encoding="utf-8")


def resolve_qicon(icon_name: str) -> QtGui.QIcon:
    """Resolve a QIcon from an absolute path or icon theme name."""
    if icon_name:
        p = Path(icon_name)
        if p.is_file():
            return QtGui.QIcon(str(p))
        themed = QtGui.QIcon.fromTheme(icon_name)
        if not themed.isNull():
            return themed
    return QtGui.QIcon.fromTheme("application-x-executable")


def is_autostart_enabled(autostart_file: Path = AUTOSTART_FILE) -> bool:
    return autostart_file.is_file()


def set_autostart_enabled(enabled: bool, autostart_file: Path = AUTOSTART_FILE) -> None:
    if enabled:
        autostart_file.parent.mkdir(parents=True, exist_ok=True)
        script_path = Path(__file__).resolve()
        autostart_file.write_text(
            "[Desktop Entry]\n"
            "Name=Wayland Icon Fixer\n"
            "Comment=Fix generic Wayland icons in KDE Plasma\n"
            f"Exec=python3 \"{script_path}\" --tray\n"
            "Icon=preferences-desktop-icons\n"
            "Terminal=false\n"
            "Type=Application\n"
            "X-KDE-autostart-after=panel\n",
            encoding="utf-8",
        )
    elif autostart_file.exists():
        autostart_file.unlink()


def read_steam_app_id_from_pid(pid: int) -> str:
    """Read SteamAppId or SteamGameId from /proc/<pid>/environ if accessible."""
    if not pid or pid <= 0:
        return ""
    env_path = Path(f"/proc/{pid}/environ")
    try:
        raw = env_path.read_bytes()
    except OSError:
        return ""
    for item in raw.split(b"\x00"):
        if item.startswith(b"SteamAppId="):
            val = item.split(b"=", 1)[1].decode("utf-8", errors="ignore").strip()
            if val.isdigit() and val != "0":
                return val
        elif item.startswith(b"SteamGameId="):
            val = item.split(b"=", 1)[1].decode("utf-8", errors="ignore").strip()
            if val.isdigit() and val != "0":
                return val
    return ""


def create_app_id_symlink(
    target_desktop: Path,
    app_id: str,
    apps_dir: Path = LOCAL_APPS_DIR,
) -> Path:
    """Create a symlink <app_id>.desktop -> target_desktop in ~/.local/share/applications/."""
    clean_id = app_id.strip()
    if clean_id.endswith(".desktop"):
        clean_id = clean_id[:-8]
    if not clean_id or "/" in clean_id:
        raise ValueError(f"Invalid app_id: {app_id}")

    link_path = apps_dir / f"{clean_id}.desktop"
    if link_path.resolve() == target_desktop.resolve():
        return link_path
    if link_path.is_symlink():
        link_path.unlink()
    elif link_path.exists():
        raise FileExistsError(f"{link_path.name} already exists and is not a symlink.")
    link_path.symlink_to(target_desktop)
    return link_path


def is_systemd_service_enabled(service_file: Path = SYSTEMD_SERVICE_FILE) -> bool:
    return service_file.is_file()


def set_systemd_service_enabled(
    enabled: bool,
    service_file: Path = SYSTEMD_SERVICE_FILE,
) -> None:
    """Create/enable or disable/remove ~/.config/systemd/user/wayland-icon-fixer.service."""
    if enabled:
        service_file.parent.mkdir(parents=True, exist_ok=True)
        script_path = Path(__file__).resolve()
        service_file.write_text(
            "[Unit]\n"
            "Description=Wayland Icon Fixer for KDE Plasma\n"
            "After=graphical-session.target\n\n"
            "[Service]\n"
            "Type=simple\n"
            f"ExecStart=/usr/bin/python3 \"{script_path}\" --tray\n"
            "Restart=on-failure\n"
            "RestartSec=5\n\n"
            "[Install]\n"
            "WantedBy=graphical-session.target\n",
            encoding="utf-8",
        )
        if shutil.which("systemctl"):
            subprocess.run(
                ["systemctl", "--user", "daemon-reload"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            subprocess.run(
                ["systemctl", "--user", "enable", "--now", service_file.name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    else:
        if shutil.which("systemctl"):
            subprocess.run(
                ["systemctl", "--user", "disable", "--now", service_file.name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        if service_file.exists():
            service_file.unlink()
        if shutil.which("systemctl"):
            subprocess.run(
                ["systemctl", "--user", "daemon-reload"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


def find_confident_game_match(
    entries: list[dict],
    caption: str,
    res_class: str,
    steam_app_id: str = "",
) -> dict | None:
    """Return a high-confidence game .desktop entry match for background auto-fix."""
    if steam_app_id:
        for entry in entries:
            if entry["steam_app_id"] == steam_app_id:
                return entry

    cap_lower = caption.strip().lower()
    rc_lower = res_class.strip().lower()
    if not cap_lower and not rc_lower:
        return None

    best_entry = None
    best_score = 0.0

    for entry in entries:
        if not entry["is_steam_or_game"]:
            continue
        app_id = entry["steam_app_id"]
        if rc_lower and app_id and rc_lower == f"steam_app_{app_id}":
            return entry

        name_lower = entry["name"].strip().lower()
        if cap_lower and cap_lower == name_lower:
            return entry

        if cap_lower and name_lower:
            score = SequenceMatcher(None, cap_lower, name_lower).ratio()
            if score > best_score:
                best_score = score
                best_entry = entry

    return best_entry if best_score >= 0.78 else None


class WindowReceiver(QtCore.QObject):
    """DBus receiver for KWin scripting window list and windowAdded events."""

    windows_received = QtCore.pyqtSignal(list)
    window_added = QtCore.pyqtSignal(str)

    @QtCore.pyqtSlot(str)
    def receiveWindows(self, payload: str) -> None:
        try:
            data = json.loads(payload)
            if isinstance(data, list):
                self.windows_received.emit(data)
        except json.JSONDecodeError:
            pass

    @QtCore.pyqtSlot(str)
    def onWindowAdded(self, payload: str) -> None:
        self.window_added.emit(payload)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, start_in_tray: bool = False) -> None:
        super().__init__()
        self.settings = QtCore.QSettings("WaylandIconFixer", "WaylandIconFixer")
        saved_lang = str(self.settings.value("language", "") or "")
        self.lang = saved_lang if saved_lang in STRINGS else detect_default_language()
        self.resize(780, 620)

        self.enable_tray = start_in_tray or self.settings.value("enable_tray", False, type=bool)
        self.minimize_to_tray = self.settings.value("minimize_to_tray", False, type=bool)
        self.bg_autofix = self.settings.value("bg_autofix", False, type=bool)

        self.bus = QtDBus.QDBusConnection.sessionBus()
        self.dbus_service_name = f"com.local.WaylandIconFixer.p{os.getpid()}"
        self.receiver = WindowReceiver()
        self.receiver.windows_received.connect(self._on_windows_list_received)
        self.receiver.window_added.connect(self._on_kwin_window_added)
        self.bus.registerService(self.dbus_service_name)
        self.bus.registerObject(
            DBUS_PATH,
            DBUS_IFACE,
            self.receiver,
            QtDBus.QDBusConnection.RegisterOption.ExportAllSlots,
        )

        self._desktop_entries: list[dict] = []
        self._pending_watcher: QtDBus.QDBusPendingCallWatcher | None = None
        self._silent_scan_pending = False
        self._auto_fixed_windows: set[tuple[str, str]] = set()
        self._force_quit = False
        self._event_script_name = f"wayland_icon_fixer_watch_{os.getpid()}"
        self._event_script_loaded = False

        self._build_ui()
        self._setup_tray()
        self._setup_background_watchers()
        self._retranslate_ui()
        self._load_desktop_files()

    def _t(self, key: str, **kwargs) -> str:
        text = STRINGS[self.lang].get(key, STRINGS["en"].get(key, key))
        return text.format(**kwargs) if kwargs else text

    def _build_ui(self) -> None:
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        # Top bar: Batch Steam fix + Settings + Language selector
        top_bar = QtWidgets.QHBoxLayout()
        self.batch_steam_btn = QtWidgets.QPushButton()
        self.batch_steam_btn.clicked.connect(self._run_batch_steam_fix)
        top_bar.addWidget(self.batch_steam_btn)

        self.settings_btn = QtWidgets.QPushButton()
        self.settings_btn.clicked.connect(self._open_settings_dialog)
        top_bar.addWidget(self.settings_btn)
        top_bar.addStretch(1)

        self.lang_label = QtWidgets.QLabel()
        self.lang_combo = QtWidgets.QComboBox()
        for code, label in LANGUAGES:
            self.lang_combo.addItem(label, code)
        idx = next((i for i, (code, _) in enumerate(LANGUAGES) if code == self.lang), 0)
        self.lang_combo.setCurrentIndex(idx)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        top_bar.addWidget(self.lang_label)
        top_bar.addWidget(self.lang_combo)
        layout.addLayout(top_bar)

        # Step 1: Window identification
        self.step1_group = QtWidgets.QGroupBox()
        step1_layout = QtWidgets.QVBoxLayout(self.step1_group)

        btn_row = QtWidgets.QHBoxLayout()
        self.pick_btn = QtWidgets.QPushButton()
        self.pick_btn.setMinimumHeight(36)
        self.pick_btn.clicked.connect(self._pick_window_by_click)

        self.list_wins_btn = QtWidgets.QPushButton()
        self.list_wins_btn.setMinimumHeight(36)
        self.list_wins_btn.clicked.connect(self._fetch_open_windows)

        btn_row.addWidget(self.pick_btn)
        btn_row.addWidget(self.list_wins_btn)
        step1_layout.addLayout(btn_row)

        form_row = QtWidgets.QHBoxLayout()
        self.caption_label = QtWidgets.QLabel()
        self.caption_edit = QtWidgets.QLineEdit()
        self.caption_edit.textChanged.connect(self._update_apply_state)
        form_row.addWidget(self.caption_label)
        form_row.addWidget(self.caption_edit, 1)

        self.wm_class_label = QtWidgets.QLabel()
        self.wm_class_edit = QtWidgets.QLineEdit()
        self.wm_class_edit.textChanged.connect(self._update_apply_state)
        form_row.addWidget(self.wm_class_label)
        form_row.addWidget(self.wm_class_edit, 1)
        step1_layout.addLayout(form_row)

        self.win_info_label = QtWidgets.QLabel()
        self.win_info_label.setWordWrap(True)
        self.win_info_label.setStyleSheet("color: palette(placeholderText);")
        step1_layout.addWidget(self.win_info_label)

        # Method selector + context options + dynamic hint
        method_row = QtWidgets.QHBoxLayout()
        self.method_label = QtWidgets.QLabel()
        self.method_combo = QtWidgets.QComboBox()
        self.method_combo.addItem("", "desktop")
        self.method_combo.addItem("", "kwin")
        self.method_combo.addItem("", "symlink")
        self.method_combo.addItem("", "steam_env")
        self.method_combo.currentIndexChanged.connect(self._on_method_changed)

        self.kwin_match_combo = QtWidgets.QComboBox()
        self.kwin_match_combo.addItem("", 1)
        self.kwin_match_combo.addItem("", 2)

        self.steam_env_combo = QtWidgets.QComboBox()
        self.steam_env_combo.addItem("SDL_VIDEO_WAYLAND_WMCLASS", "sdl_wayland")
        self.steam_env_combo.addItem("SDL_VIDEODRIVER=x11", "sdl_x11")
        self.steam_env_combo.currentIndexChanged.connect(self._update_steam_env_preview)

        method_row.addWidget(self.method_label)
        method_row.addWidget(self.method_combo, 1)
        method_row.addWidget(self.kwin_match_combo)
        method_row.addWidget(self.steam_env_combo)
        step1_layout.addLayout(method_row)

        # Steam launch options preview row (shown only in steam_env mode)
        self.steam_env_row_widget = QtWidgets.QWidget()
        steam_env_row = QtWidgets.QHBoxLayout(self.steam_env_row_widget)
        steam_env_row.setContentsMargins(0, 0, 0, 0)
        self.steam_env_preview = QtWidgets.QLineEdit()
        self.steam_env_preview.setReadOnly(True)
        self.steam_env_copy_btn = QtWidgets.QPushButton()
        self.steam_env_copy_btn.clicked.connect(self._copy_steam_env)
        steam_env_row.addWidget(self.steam_env_preview, 1)
        steam_env_row.addWidget(self.steam_env_copy_btn)
        step1_layout.addWidget(self.steam_env_row_widget)

        self.method_hint_label = QtWidgets.QLabel()
        self.method_hint_label.setWordWrap(True)
        self.method_hint_label.setStyleSheet(
            "padding: 6px 8px; border-radius: 4px; "
            "background-color: palette(alternateBase); color: palette(text);"
        )
        step1_layout.addWidget(self.method_hint_label)

        layout.addWidget(self.step1_group)

        # Step 2: Desktop file selection
        self.step2_group = QtWidgets.QGroupBox()
        step2_layout = QtWidgets.QVBoxLayout(self.step2_group)

        filter_row = QtWidgets.QHBoxLayout()
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.textChanged.connect(self._refresh_desktop_list)

        self.games_only_cb = QtWidgets.QCheckBox()
        self.games_only_cb.setChecked(True)
        self.games_only_cb.toggled.connect(self._refresh_desktop_list)

        self.reload_btn = QtWidgets.QPushButton()
        self.reload_btn.clicked.connect(self._load_desktop_files)

        filter_row.addWidget(self.search_edit, 1)
        filter_row.addWidget(self.games_only_cb)
        filter_row.addWidget(self.reload_btn)
        step2_layout.addLayout(filter_row)

        self.desktop_list = QtWidgets.QListWidget()
        self.desktop_list.setIconSize(QtCore.QSize(24, 24))
        self.desktop_list.currentItemChanged.connect(self._on_desktop_selection_changed)
        step2_layout.addWidget(self.desktop_list)

        layout.addWidget(self.step2_group, 1)

        # Bottom action bar
        bottom_row = QtWidgets.QHBoxLayout()
        self.status_label = QtWidgets.QLabel("")
        self.status_label.setWordWrap(True)

        self.apply_btn = QtWidgets.QPushButton()
        self.apply_btn.setMinimumHeight(40)
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self._apply_fix)

        bottom_row.addWidget(self.status_label, 1)
        bottom_row.addWidget(self.apply_btn)
        layout.addLayout(bottom_row)

    def _on_language_changed(self) -> None:
        self.lang = self.lang_combo.currentData()
        self.settings.setValue("language", self.lang)
        self._retranslate_ui()

    def _setup_tray(self) -> None:
        self.tray_icon = QtWidgets.QSystemTrayIcon(
            resolve_qicon("preferences-desktop-icons"), self
        )
        self.tray_menu = QtWidgets.QMenu()
        self.tray_show_act = self.tray_menu.addAction("")
        self.tray_show_act.triggered.connect(self._show_and_raise)

        self.tray_bg_act = self.tray_menu.addAction("")
        self.tray_bg_act.setCheckable(True)
        self.tray_bg_act.setChecked(self.bg_autofix)
        self.tray_bg_act.toggled.connect(self._set_bg_autofix)

        self.tray_run_act = self.tray_menu.addAction("")
        self.tray_run_act.triggered.connect(self._run_background_cycle_now)

        self.tray_menu.addSeparator()
        self.tray_quit_act = self.tray_menu.addAction("")
        self.tray_quit_act.triggered.connect(self._quit_app)

        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self._apply_tray_state()

    def _apply_tray_state(self) -> None:
        tray_available = QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()
        show_tray = self.enable_tray and tray_available
        if show_tray:
            self.tray_icon.show()
        else:
            self.tray_icon.hide()
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(not (show_tray and self.minimize_to_tray))

    def _setup_background_watchers(self) -> None:
        self.fs_watcher = QtCore.QFileSystemWatcher(self)
        if LOCAL_APPS_DIR.is_dir():
            self.fs_watcher.addPath(str(LOCAL_APPS_DIR))
        self.fs_watcher.directoryChanged.connect(self._on_apps_dir_changed)

        self.bg_timer = QtCore.QTimer(self)
        self.bg_timer.setInterval(30_000)
        self.bg_timer.timeout.connect(self._on_bg_timer)
        if self.bg_autofix:
            self.bg_timer.start()
            self._start_kwin_event_watcher()

    def _start_kwin_event_watcher(self) -> None:
        if self._event_script_loaded:
            return
        scripting = QtDBus.QDBusInterface(
            "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self.bus
        )
        if not scripting.isValid():
            return

        js_code = f"""
function handleWin(w) {{
    if (!w || !w.normalWindow) return;
    var data = {{
        caption: String(w.caption || ""),
        resourceClass: String(w.resourceClass || ""),
        desktopFileName: String(w.desktopFileName || ""),
        pid: Number(w.pid || 0)
    }};
    callDBus("{self.dbus_service_name}", "{DBUS_PATH}", "{DBUS_IFACE}", "onWindowAdded", JSON.stringify(data));
}}
if (workspace.windowAdded) {{
    workspace.windowAdded.connect(handleWin);
}} else if (workspace.clientAdded) {{
    workspace.clientAdded.connect(handleWin);
}}
"""
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tmp:
            tmp.write(js_code)
            tmp_path = tmp.name

        try:
            load_reply = scripting.call("loadScript", tmp_path, self._event_script_name)
            if load_reply.type() == QtDBus.QDBusMessage.MessageType.ErrorMessage:
                return
            script_id = load_reply.arguments()[0]
            for path in (f"/Scripting/Script{script_id}", f"/{script_id}"):
                script_obj = QtDBus.QDBusInterface(
                    "org.kde.KWin", path, "org.kde.kwin.Script", self.bus
                )
                if script_obj.isValid():
                    script_obj.call("run")
                    self._event_script_loaded = True
                    break
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    def _stop_kwin_event_watcher(self) -> None:
        if not self._event_script_loaded:
            return
        scripting = QtDBus.QDBusInterface(
            "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self.bus
        )
        if scripting.isValid():
            scripting.call("unloadScript", self._event_script_name)
        self._event_script_loaded = False

    def _on_kwin_window_added(self, payload: str) -> None:
        if not self.bg_autofix:
            return
        try:
            win_data = json.loads(payload)
        except json.JSONDecodeError:
            return
        if isinstance(win_data, dict):
            QtCore.QTimer.singleShot(800, lambda: self._process_windows_in_background([win_data]))

    def _on_tray_activated(self, reason: QtWidgets.QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
            QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible():
                self.hide()
            else:
                self._show_and_raise()

    def _show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_app(self) -> None:
        self._force_quit = True
        self._stop_kwin_event_watcher()
        self.tray_icon.hide()
        QtWidgets.QApplication.quit()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if (
            not self._force_quit
            and self.enable_tray
            and self.minimize_to_tray
            and self.tray_icon.isVisible()
        ):
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)

    def _set_bg_autofix(self, enabled: bool) -> None:
        self.bg_autofix = enabled
        self.settings.setValue("bg_autofix", enabled)
        if hasattr(self, "tray_bg_act") and self.tray_bg_act.isChecked() != enabled:
            self.tray_bg_act.setChecked(enabled)
        if enabled:
            self.bg_timer.start()
            self._start_kwin_event_watcher()
        else:
            self.bg_timer.stop()
            self._stop_kwin_event_watcher()

    def _open_settings_dialog(self) -> None:
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(self._t("settings_title"))
        dialog.setMinimumWidth(460)
        vbox = QtWidgets.QVBoxLayout(dialog)
        vbox.setSpacing(8)

        def add_option(cb: QtWidgets.QCheckBox, hint: str) -> None:
            vbox.addWidget(cb)
            lbl = QtWidgets.QLabel(hint)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: palette(placeholderText); margin-left: 22px; margin-bottom: 4px;")
            vbox.addWidget(lbl)

        enable_tray_cb = QtWidgets.QCheckBox(self._t("opt_enable_tray"))
        enable_tray_cb.setChecked(self.enable_tray)
        add_option(enable_tray_cb, self._t("hint_enable_tray"))

        minimize_cb = QtWidgets.QCheckBox(self._t("opt_minimize_tray"))
        minimize_cb.setChecked(self.minimize_to_tray)
        minimize_cb.setEnabled(enable_tray_cb.isChecked())
        enable_tray_cb.toggled.connect(minimize_cb.setEnabled)
        add_option(minimize_cb, self._t("hint_minimize_tray"))

        bg_cb = QtWidgets.QCheckBox(self._t("opt_bg_autofix"))
        bg_cb.setChecked(self.bg_autofix)
        add_option(bg_cb, self._t("hint_bg_autofix"))

        autostart_cb = QtWidgets.QCheckBox(self._t("opt_autostart"))
        autostart_cb.setChecked(is_autostart_enabled())
        add_option(autostart_cb, self._t("hint_autostart"))

        systemd_cb = QtWidgets.QCheckBox(self._t("opt_systemd"))
        systemd_cb.setChecked(is_systemd_service_enabled())
        add_option(systemd_cb, self._t("hint_systemd"))

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(dialog.accept)
        btns.rejected.connect(dialog.reject)
        vbox.addWidget(btns)

        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return

        self.enable_tray = enable_tray_cb.isChecked()
        self.minimize_to_tray = minimize_cb.isChecked()
        self.settings.setValue("enable_tray", self.enable_tray)
        self.settings.setValue("minimize_to_tray", self.minimize_to_tray)
        self._apply_tray_state()
        self._set_bg_autofix(bg_cb.isChecked())

        try:
            set_autostart_enabled(autostart_cb.isChecked())
            set_systemd_service_enabled(systemd_cb.isChecked())
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, self._t("write_err_title"), str(exc))

    def _on_apps_dir_changed(self) -> None:
        self._load_desktop_files()
        if self.bg_autofix:
            self._auto_fix_steam_silent()

    def _on_bg_timer(self) -> None:
        if not self.bg_autofix:
            return
        self._auto_fix_steam_silent()
        self._fetch_open_windows(silent=True)

    def _run_background_cycle_now(self) -> None:
        self._load_desktop_files()
        self._auto_fix_steam_silent()
        self._fetch_open_windows(silent=True)

    def _auto_fix_steam_silent(self) -> None:
        try:
            count = batch_fix_steam_desktop_files()
        except OSError:
            return
        if count > 0:
            refresh_kde_cache()
            self._load_desktop_files()
            if self.tray_icon.isVisible():
                self.tray_icon.showMessage(
                    "Wayland Icon Fixer",
                    self._t("tray_msg_steam", count=count),
                    QtWidgets.QSystemTrayIcon.MessageIcon.Information,
                    4000,
                )

    def _retranslate_ui(self) -> None:
        self.setWindowTitle(self._t("app_title"))
        self.lang_label.setText(self._t("lang_label"))
        self.batch_steam_btn.setText(self._t("batch_steam"))
        self.settings_btn.setText(self._t("settings_btn"))
        self.step1_group.setTitle(self._t("step1_title"))
        self.pick_btn.setText(self._t("pick_click"))
        self.list_wins_btn.setText(self._t("pick_list"))
        self.caption_label.setText(self._t("caption_label"))
        self.caption_edit.setPlaceholderText(self._t("caption_ph"))
        self.wm_class_label.setText(self._t("wmclass_label"))
        self.wm_class_edit.setPlaceholderText(self._t("wmclass_ph"))
        if not self.caption_edit.text().strip() and not self.wm_class_edit.text().strip():
            self.win_info_label.setText(self._t("win_hint"))
        self.method_label.setText(self._t("method_label"))
        self.method_combo.setItemText(0, self._t("mode_desktop"))
        self.method_combo.setItemText(1, self._t("mode_kwin"))
        self.method_combo.setItemText(2, self._t("mode_symlink"))
        self.method_combo.setItemText(3, self._t("mode_steam_env"))
        self.kwin_match_combo.setItemText(0, self._t("match_exact"))
        self.kwin_match_combo.setItemText(1, self._t("match_substring"))
        self.steam_env_copy_btn.setText(self._t("copy_btn"))
        self.step2_group.setTitle(self._t("step2_title"))
        self.search_edit.setPlaceholderText(self._t("search_ph"))
        self.games_only_cb.setText(self._t("games_only"))
        self.reload_btn.setText(self._t("reload"))
        if hasattr(self, "tray_icon"):
            self.tray_icon.setToolTip(self._t("app_title"))
            self.tray_show_act.setText(self._t("tray_show"))
            self.tray_bg_act.setText(self._t("tray_bg_autofix"))
            self.tray_run_act.setText(self._t("tray_run_now"))
            self.tray_quit_act.setText(self._t("tray_quit"))
        self._on_method_changed()

    def _on_method_changed(self) -> None:
        mode = self.method_combo.currentData()
        self.kwin_match_combo.setVisible(mode == "kwin")
        self.steam_env_combo.setVisible(mode == "steam_env")
        self.steam_env_row_widget.setVisible(mode == "steam_env")
        self.apply_btn.setVisible(mode != "steam_env")
        self.method_hint_label.setText(self._t(f"hint_mode_{mode}"))
        self._update_steam_env_preview()
        self._update_apply_state()

    def _on_desktop_selection_changed(self) -> None:
        self._update_steam_env_preview()
        self._update_apply_state()

    def _update_steam_env_preview(self) -> None:
        if self.method_combo.currentData() != "steam_env":
            return
        env_type = self.steam_env_combo.currentData()
        if env_type == "sdl_x11":
            self.steam_env_preview.setText("SDL_VIDEODRIVER=x11 %command%")
        else:
            item = self.desktop_list.currentItem()
            stem = item.data(QtCore.Qt.ItemDataRole.UserRole)["stem"] if item else "my_game"
            safe_stem = stem.replace(" ", "_")
            self.steam_env_preview.setText(f"SDL_VIDEO_WAYLAND_WMCLASS={safe_stem} %command%")

    def _copy_steam_env(self) -> None:
        text = self.steam_env_preview.text()
        if text:
            QtWidgets.QApplication.clipboard().setText(text)
            self.status_label.setText(self._t("copied_status", cmd=text))

    def _run_batch_steam_fix(self) -> None:
        try:
            count = batch_fix_steam_desktop_files()
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, self._t("write_err_title"), str(exc))
            return

        if count > 0:
            refresh_kde_cache()
            self._load_desktop_files()
            QtWidgets.QMessageBox.information(
                self, self._t("batch_title"), self._t("batch_done", count=count)
            )
        else:
            QtWidgets.QMessageBox.information(
                self, self._t("batch_title"), self._t("batch_none")
            )

    def _pick_window_by_click(self) -> None:
        iface = QtDBus.QDBusInterface("org.kde.KWin", "/KWin", "org.kde.KWin", self.bus)
        if not iface.isValid():
            QtWidgets.QMessageBox.warning(
                self, self._t("dbus_err_title"), self._t("dbus_kwin_err")
            )
            return

        self.win_info_label.setText(self._t("win_pick_prompt"))
        self.pick_btn.setEnabled(False)
        pending = iface.asyncCall("queryWindowInfo")
        self._pending_watcher = QtDBus.QDBusPendingCallWatcher(pending, self)
        self._pending_watcher.finished.connect(self._on_query_window_finished)

    def _on_query_window_finished(self, watcher: QtDBus.QDBusPendingCallWatcher) -> None:
        self.pick_btn.setEnabled(True)
        reply = QtDBus.QDBusPendingReply(watcher)
        if reply.isError():
            self.win_info_label.setText(self._t("win_pick_err", err=reply.error().message()))
            return

        args = reply.argumentAt(0)
        if not isinstance(args, dict):
            self.win_info_label.setText(self._t("win_parse_err"))
            return

        res_class = str(args.get("resourceClass", "") or "")
        caption = str(args.get("caption", "") or "")
        desktop_file = str(args.get("desktopFile", "") or "")
        pid = int(args.get("pid", 0) or 0)

        self._apply_detected_window(caption, res_class, desktop_file, pid)

    def _fetch_open_windows(self, silent: bool = False) -> None:
        scripting = QtDBus.QDBusInterface(
            "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self.bus
        )
        if not scripting.isValid():
            if not silent:
                QtWidgets.QMessageBox.warning(
                    self, self._t("dbus_err_title"), self._t("dbus_script_err")
                )
            return

        self._silent_scan_pending = silent

        script_name = f"wayland_icon_fixer_{uuid.uuid4().hex[:8]}"
        js_code = f"""
var wins = [];
var list = typeof workspace.windowList === "function" ? workspace.windowList() : workspace.clientList();
for (var i = 0; i < list.length; i++) {{
    var w = list[i];
    if (!w.normalWindow) continue;
    wins.push({{
        caption: String(w.caption || ""),
        resourceClass: String(w.resourceClass || ""),
        resourceName: String(w.resourceName || ""),
        desktopFileName: String(w.desktopFileName || ""),
        pid: Number(w.pid || 0)
    }});
}}
callDBus("{self.dbus_service_name}", "{DBUS_PATH}", "{DBUS_IFACE}", "receiveWindows", JSON.stringify(wins));
"""
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tmp:
            tmp.write(js_code)
            tmp_path = tmp.name

        try:
            load_reply = scripting.call("loadScript", tmp_path, script_name)
            if load_reply.type() == QtDBus.QDBusMessage.MessageType.ErrorMessage:
                if not silent:
                    QtWidgets.QMessageBox.warning(self, self._t("kwin_err_title"), load_reply.errorMessage())
                return
            script_id = load_reply.arguments()[0]

            for path in (f"/Scripting/Script{script_id}", f"/{script_id}"):
                script_obj = QtDBus.QDBusInterface(
                    "org.kde.KWin", path, "org.kde.kwin.Script", self.bus
                )
                if script_obj.isValid():
                    script_obj.call("run")
                    break

            scripting.call("unloadScript", script_name)
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    def _on_windows_list_received(self, windows: list) -> None:
        if self._silent_scan_pending:
            self._silent_scan_pending = False
            self._process_windows_in_background(windows)
            return

        if not windows:
            QtWidgets.QMessageBox.information(self, self._t("windows_title"), self._t("windows_empty"))
            return

        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(self._t("windows_dialog_title"))
        dialog.resize(540, 360)
        vbox = QtWidgets.QVBoxLayout(dialog)

        lw = QtWidgets.QListWidget()
        for w in windows:
            caption = w.get("caption", "") or self._t("untitled")
            rc = w.get("resourceClass", "") or self._t("empty")
            df = w.get("desktopFileName", "")
            label = f"{caption}  —  [{rc}]"
            if df:
                label += "  " + self._t("current_df", df=df)
            item = QtWidgets.QListWidgetItem(label)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, w)
            lw.addItem(item)

        lw.itemDoubleClicked.connect(dialog.accept)
        vbox.addWidget(lw)

        btns = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(dialog.accept)
        btns.rejected.connect(dialog.reject)
        vbox.addWidget(btns)

        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted and lw.currentItem():
            w = lw.currentItem().data(QtCore.Qt.ItemDataRole.UserRole)
            self._apply_detected_window(
                w.get("caption", ""),
                w.get("resourceClass", ""),
                w.get("desktopFileName", ""),
                int(w.get("pid", 0) or 0),
            )

    def _process_windows_in_background(self, windows: list) -> None:
        kwin_reconfigure_needed = False
        desktop_updated = False

        for w in windows:
            df = str(w.get("desktopFileName", "") or "").strip()
            if df:
                continue

            caption = str(w.get("caption", "") or "").strip()
            res_class = str(w.get("resourceClass", "") or "").strip()
            pid = int(w.get("pid", 0) or 0)
            key = (caption, res_class)
            if key in self._auto_fixed_windows:
                continue

            steam_app_id = read_steam_app_id_from_pid(pid)
            match = find_confident_game_match(
                self._desktop_entries, caption, res_class, steam_app_id=steam_app_id
            )
            if not match:
                continue

            self._auto_fixed_windows.add(key)
            if res_class:
                try:
                    update_startup_wm_class(match["path"], res_class)
                    desktop_updated = True
                except OSError:
                    continue
            elif caption:
                try:
                    add_or_update_kwin_rule(caption, match["stem"])
                    kwin_reconfigure_needed = True
                except OSError:
                    continue

            if self.tray_icon.isVisible():
                self.tray_icon.showMessage(
                    "Wayland Icon Fixer",
                    self._t("tray_msg_window", caption=caption or res_class, stem=match["stem"]),
                    QtWidgets.QSystemTrayIcon.MessageIcon.Information,
                    4000,
                )

        if desktop_updated:
            refresh_kde_cache()
            self._load_desktop_files()
        if kwin_reconfigure_needed:
            kwin_iface = QtDBus.QDBusInterface("org.kde.KWin", "/KWin", "org.kde.KWin", self.bus)
            if kwin_iface.isValid():
                kwin_iface.call("reconfigure")

    def _apply_detected_window(
        self, caption: str, res_class: str, desktop_file: str, pid: int = 0
    ) -> None:
        self.caption_edit.setText(caption)
        self.wm_class_edit.setText(res_class)
        steam_app_id = read_steam_app_id_from_pid(pid)

        if res_class:
            self.method_combo.setCurrentIndex(0)  # desktop
            info = self._t("win_info_class", caption=caption, rc=res_class)
        else:
            self.method_combo.setCurrentIndex(1)  # kwin
            info = self._t("win_info_empty", caption=caption)

        if steam_app_id:
            info += f" | SteamAppId: {steam_app_id}"
        if desktop_file:
            info += self._t("win_info_df", df=desktop_file)

        self.win_info_label.setText(info)
        self._auto_select_desktop_match(caption, res_class, steam_app_id)
        self._update_apply_state()

    def _load_desktop_files(self) -> None:
        self._desktop_entries.clear()
        if LOCAL_APPS_DIR.is_dir():
            for path in sorted(LOCAL_APPS_DIR.glob("*.desktop"), key=lambda p: p.name.lower()):
                self._desktop_entries.append(parse_desktop_file(path))
        self._refresh_desktop_list()

    def _refresh_desktop_list(self) -> None:
        query = self.search_edit.text().strip().lower()
        games_only = self.games_only_cb.isChecked()

        current_path = None
        if self.desktop_list.currentItem():
            current_path = self.desktop_list.currentItem().data(QtCore.Qt.ItemDataRole.UserRole)["path"]

        self.desktop_list.clear()
        for entry in self._desktop_entries:
            if games_only and not entry["is_steam_or_game"]:
                continue
            if query:
                haystack = f"{entry['name']} {entry['filename']} {entry['exec']}".lower()
                if query not in haystack:
                    continue

            wm_info = f"  [StartupWMClass={entry['startup_wm_class']}]" if entry["startup_wm_class"] else ""
            item = QtWidgets.QListWidgetItem(
                resolve_qicon(entry["icon"]),
                f"{entry['name']}  ({entry['filename']}){wm_info}",
            )
            item.setData(QtCore.Qt.ItemDataRole.UserRole, entry)
            self.desktop_list.addItem(item)
            if current_path and entry["path"] == current_path:
                self.desktop_list.setCurrentItem(item)

        self._update_apply_state()

    def _auto_select_desktop_match(
        self, caption: str, res_class: str, steam_app_id: str = ""
    ) -> None:
        if steam_app_id:
            for row in range(self.desktop_list.count()):
                entry = self.desktop_list.item(row).data(QtCore.Qt.ItemDataRole.UserRole)
                if entry["steam_app_id"] == steam_app_id:
                    self.desktop_list.setCurrentRow(row)
                    return

        if not caption and not res_class:
            return

        best_row = -1
        best_score = 0.0
        target = caption.lower()
        rc_lower = res_class.lower()

        for row in range(self.desktop_list.count()):
            entry = self.desktop_list.item(row).data(QtCore.Qt.ItemDataRole.UserRole)
            name_lower = entry["name"].lower()
            score = SequenceMatcher(None, target, name_lower).ratio() if target else 0.0
            if rc_lower and (rc_lower in name_lower or rc_lower in entry["exec"].lower()):
                score += 0.35
            if score > best_score:
                best_score = score
                best_row = row

        if best_row >= 0 and best_score >= 0.35:
            self.desktop_list.setCurrentRow(best_row)

    def _update_apply_state(self) -> None:
        has_item = self.desktop_list.currentItem() is not None
        mode = self.method_combo.currentData()
        if mode == "kwin":
            has_target = bool(self.caption_edit.text().strip())
            self.apply_btn.setText(self._t("apply_kwin"))
        elif mode == "symlink":
            has_target = bool(self.wm_class_edit.text().strip())
            self.apply_btn.setText(self._t("apply_symlink"))
        else:
            has_target = bool(self.wm_class_edit.text().strip())
            self.apply_btn.setText(self._t("apply_desktop"))
        self.apply_btn.setEnabled(has_target and has_item)

    def _apply_fix(self) -> None:
        item = self.desktop_list.currentItem()
        if not item:
            return

        entry = item.data(QtCore.Qt.ItemDataRole.UserRole)
        path: Path = entry["path"]
        mode = self.method_combo.currentData()

        if mode == "kwin":
            title = self.caption_edit.text().strip()
            if not title:
                return
            title_match = int(self.kwin_match_combo.currentData() or 1)
            try:
                add_or_update_kwin_rule(title, entry["stem"], title_match=title_match)
            except Exception as exc:
                QtWidgets.QMessageBox.critical(self, self._t("write_err_title"), str(exc))
                return

            kwin_iface = QtDBus.QDBusInterface("org.kde.KWin", "/KWin", "org.kde.KWin", self.bus)
            if kwin_iface.isValid():
                kwin_iface.call("reconfigure")

            self.status_label.setText(self._t("status_kwin", title=title, stem=entry["stem"]))
            QtWidgets.QMessageBox.information(
                self,
                self._t("done_title"),
                self._t("msg_kwin", path=KWIN_RULES_PATH, title=title, stem=entry["stem"]),
            )
            return

        wm_class = self.wm_class_edit.text().strip()
        if not wm_class:
            return

        if mode == "symlink":
            try:
                link_path = create_app_id_symlink(path, wm_class)
            except Exception as exc:
                QtWidgets.QMessageBox.critical(self, self._t("write_err_title"), str(exc))
                return
            refresh_kde_cache()
            self.status_label.setText(self._t("status_symlink", link=link_path.name, target=path.name))
            QtWidgets.QMessageBox.information(
                self,
                self._t("done_title"),
                self._t("msg_symlink", link=link_path, target=path.name),
            )
            return

        try:
            update_startup_wm_class(path, wm_class)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, self._t("write_err_title"), str(exc))
            return

        refresh_kde_cache()
        self.status_label.setText(self._t("status_desktop", wm=wm_class, file=path.name))
        self._load_desktop_files()
        QtWidgets.QMessageBox.information(
            self,
            self._t("done_title"),
            self._t("msg_desktop", wm=wm_class, path=path),
        )


def main() -> int:
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Wayland Icon Fixer")
    start_in_tray = "--tray" in sys.argv or "--background" in sys.argv
    win = MainWindow(start_in_tray=start_in_tray)
    if not (start_in_tray and QtWidgets.QSystemTrayIcon.isSystemTrayAvailable()):
        win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
