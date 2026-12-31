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
DBUS_IFACE = "com.local.WaylandIconFixer"
DBUS_PATH = "/WindowReceiver"

STEAM_EXEC_RE = re.compile(r"steam://rungameid/(\d+)", re.IGNORECASE)
STEAM_ICON_RE = re.compile(r"steam_icon_(\d+)", re.IGNORECASE)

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
    },
}


def detect_default_language() -> str:
    """Return 'ru' for Russian system locales, otherwise 'en'."""
    loc = QtCore.QLocale.system().name().lower()
    return "ru" if loc.startswith("ru") else "en"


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
        "titlematch=1\n",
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


class WindowReceiver(QtCore.QObject):
    """DBus receiver for KWin scripting window list."""

    windows_received = QtCore.pyqtSignal(list)

    @QtCore.pyqtSlot(str)
    def receiveWindows(self, payload: str) -> None:
        try:
            data = json.loads(payload)
            if isinstance(data, list):
                self.windows_received.emit(data)
        except json.JSONDecodeError:
            pass


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.lang = detect_default_language()
        self.resize(780, 600)

        self.bus = QtDBus.QDBusConnection.sessionBus()
        self.dbus_service_name = f"com.local.WaylandIconFixer.p{os.getpid()}"
        self.receiver = WindowReceiver()
        self.receiver.windows_received.connect(self._on_windows_list_received)
        self.bus.registerService(self.dbus_service_name)
        self.bus.registerObject(
            DBUS_PATH,
            DBUS_IFACE,
            self.receiver,
            QtDBus.QDBusConnection.RegisterOption.ExportAllSlots,
        )

        self._desktop_entries: list[dict] = []
        self._pending_watcher: QtDBus.QDBusPendingCallWatcher | None = None

        self._build_ui()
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

        # Top bar: Language selector + Batch Steam fix
        top_bar = QtWidgets.QHBoxLayout()
        self.batch_steam_btn = QtWidgets.QPushButton()
        self.batch_steam_btn.clicked.connect(self._run_batch_steam_fix)
        top_bar.addWidget(self.batch_steam_btn)
        top_bar.addStretch(1)

        self.lang_label = QtWidgets.QLabel()
        self.lang_combo = QtWidgets.QComboBox()
        self.lang_combo.addItem("English", "en")
        self.lang_combo.addItem("Русский", "ru")
        self.lang_combo.setCurrentIndex(1 if self.lang == "ru" else 0)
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

        mode_row = QtWidgets.QHBoxLayout()
        self.mode_desktop_rb = QtWidgets.QRadioButton()
        self.mode_kwin_rb = QtWidgets.QRadioButton()
        self.mode_desktop_rb.setChecked(True)
        self.mode_desktop_rb.toggled.connect(self._update_apply_state)
        self.mode_kwin_rb.toggled.connect(self._update_apply_state)
        mode_row.addWidget(self.mode_desktop_rb)
        mode_row.addWidget(self.mode_kwin_rb)
        step1_layout.addLayout(mode_row)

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
        self.desktop_list.currentItemChanged.connect(self._update_apply_state)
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
        self._retranslate_ui()

    def _retranslate_ui(self) -> None:
        self.setWindowTitle(self._t("app_title"))
        self.lang_label.setText(self._t("lang_label"))
        self.batch_steam_btn.setText(self._t("batch_steam"))
        self.step1_group.setTitle(self._t("step1_title"))
        self.pick_btn.setText(self._t("pick_click"))
        self.list_wins_btn.setText(self._t("pick_list"))
        self.caption_label.setText(self._t("caption_label"))
        self.caption_edit.setPlaceholderText(self._t("caption_ph"))
        self.wm_class_label.setText(self._t("wmclass_label"))
        self.wm_class_edit.setPlaceholderText(self._t("wmclass_ph"))
        if not self.caption_edit.text().strip() and not self.wm_class_edit.text().strip():
            self.win_info_label.setText(self._t("win_hint"))
        self.mode_desktop_rb.setText(self._t("mode_desktop"))
        self.mode_kwin_rb.setText(self._t("mode_kwin"))
        self.step2_group.setTitle(self._t("step2_title"))
        self.search_edit.setPlaceholderText(self._t("search_ph"))
        self.games_only_cb.setText(self._t("games_only"))
        self.reload_btn.setText(self._t("reload"))
        self._update_apply_state()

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

        self._apply_detected_window(caption, res_class, desktop_file)

    def _fetch_open_windows(self) -> None:
        scripting = QtDBus.QDBusInterface(
            "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self.bus
        )
        if not scripting.isValid():
            QtWidgets.QMessageBox.warning(
                self, self._t("dbus_err_title"), self._t("dbus_script_err")
            )
            return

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
        desktopFileName: String(w.desktopFileName || "")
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
            )

    def _apply_detected_window(self, caption: str, res_class: str, desktop_file: str) -> None:
        self.caption_edit.setText(caption)
        self.wm_class_edit.setText(res_class)

        if res_class:
            self.mode_desktop_rb.setChecked(True)
            info = self._t("win_info_class", caption=caption, rc=res_class)
        else:
            self.mode_kwin_rb.setChecked(True)
            info = self._t("win_info_empty", caption=caption)

        if desktop_file:
            info += self._t("win_info_df", df=desktop_file)

        self.win_info_label.setText(info)
        self._auto_select_desktop_match(caption, res_class)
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

    def _auto_select_desktop_match(self, caption: str, res_class: str) -> None:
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
        if self.mode_kwin_rb.isChecked():
            has_target = bool(self.caption_edit.text().strip())
            self.apply_btn.setText(self._t("apply_kwin"))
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

        if self.mode_kwin_rb.isChecked():
            title = self.caption_edit.text().strip()
            if not title:
                return
            try:
                add_or_update_kwin_rule(title, entry["stem"])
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
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
