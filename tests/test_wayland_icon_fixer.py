import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt6 import QtWidgets  # noqa: E402

import wayland_icon_fixer as wif  # noqa: E402


PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


class TestDesktopParsingAndUpdating(unittest.TestCase):
    def test_parse_steam_desktop_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Euro Truck Simulator 2.desktop"
            p.write_text(
                "[Desktop Entry]\n"
                "Name=Euro Truck Simulator 2\n"
                "Exec=steam steam://rungameid/227300\n"
                "Icon=steam_icon_227300\n"
                "Type=Application\n"
                "Categories=Game;\n",
                encoding="utf-8",
            )
            parsed = wif.parse_desktop_file(p)
            self.assertEqual(parsed["name"], "Euro Truck Simulator 2")
            self.assertEqual(parsed["stem"], "Euro Truck Simulator 2")
            self.assertTrue(parsed["is_steam_or_game"])
            self.assertEqual(parsed["steam_app_id"], "227300")
            self.assertEqual(parsed["startup_wm_class"], "")

    def test_parse_non_game_desktop_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "org.kde.konsole.desktop"
            p.write_text(
                "[Desktop Entry]\n"
                "Name=Konsole\n"
                "Exec=konsole\n"
                "Icon=utilities-terminal\n"
                "Categories=System;TerminalEmulator;\n",
                encoding="utf-8",
            )
            parsed = wif.parse_desktop_file(p)
            self.assertFalse(parsed["is_steam_or_game"])
            self.assertEqual(parsed["steam_app_id"], "")

    def test_update_startup_wm_class_preserves_other_sections(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "Counter-Strike 2.desktop"
            p.write_text(
                "[Desktop Entry]\n"
                "Name=Counter-Strike 2\n"
                "Exec=steam steam://rungameid/730\n\n"
                "[Desktop Action BigPicture]\n"
                "Name=Big Picture\n",
                encoding="utf-8",
            )
            wif.update_startup_wm_class(p, "cs2")
            content = p.read_text(encoding="utf-8")
            self.assertIn("StartupWMClass=cs2\n", content)
            self.assertIn("[Desktop Action BigPicture]", content)

            wif.update_startup_wm_class(p, "steam_app_730")
            updated = p.read_text(encoding="utf-8")
            self.assertEqual(updated.count("StartupWMClass="), 1)
            self.assertIn("StartupWMClass=steam_app_730", updated)

    def test_update_startup_wm_class_missing_section_raises(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "broken.desktop"
            p.write_text("Name=Broken\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                wif.update_startup_wm_class(p, "broken")

    def test_batch_fix_steam_desktop_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "Game1.desktop").write_text(
                "[Desktop Entry]\nName=Game1\nExec=steam steam://rungameid/227300\n",
                encoding="utf-8",
            )
            (d / "Game2.desktop").write_text(
                "[Desktop Entry]\nName=Game2\nIcon=steam_icon_730\nStartupWMClass=cs2\n",
                encoding="utf-8",
            )
            (d / "Editor.desktop").write_text(
                "[Desktop Entry]\nName=Editor\nExec=kate\n",
                encoding="utf-8",
            )
            count = wif.batch_fix_steam_desktop_files(d)
            self.assertEqual(count, 1)
            self.assertIn("StartupWMClass=steam_app_227300", (d / "Game1.desktop").read_text(encoding="utf-8"))
            self.assertIn("StartupWMClass=cs2", (d / "Game2.desktop").read_text(encoding="utf-8"))
            self.assertNotIn("StartupWMClass=", (d / "Editor.desktop").read_text(encoding="utf-8"))


class TestKWinRulesAndSymlinks(unittest.TestCase):
    def test_add_or_update_kwin_rule_exact_and_substring(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "kwinrulesrc"
            rp.write_text(
                "[General]\ncount=1\nrules=existing-rule\n\n"
                "[existing-rule]\nDescription=User Rule\nwmclass=firefox\n\n",
                encoding="utf-8",
            )
            wif.add_or_update_kwin_rule("Euro Truck Simulator 2", "Euro Truck Simulator 2", rp, title_match=1)
            txt = rp.read_text(encoding="utf-8")
            self.assertIn("count=2", txt)
            self.assertIn("titlematch=1", txt)
            self.assertIn("desktopfile=Euro Truck Simulator 2", txt)
            self.assertIn("[existing-rule]", txt)

            # Updating existing rule should keep count=2 and update titlematch=2
            wif.add_or_update_kwin_rule("Euro Truck Simulator 2", "Euro Truck Simulator 2", rp, title_match=2)
            txt2 = rp.read_text(encoding="utf-8")
            self.assertIn("count=2", txt2)
            self.assertIn("titlematch=2", txt2)

    def test_create_app_id_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            target = d / "Counter-Strike 2.desktop"
            target.write_text("[Desktop Entry]\nName=Counter-Strike 2\n", encoding="utf-8")

            link = wif.create_app_id_symlink(target, "cs2.desktop", d)
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.name, "cs2.desktop")
            self.assertEqual(link.resolve(), target.resolve())

            # Idempotent re-run
            link2 = wif.create_app_id_symlink(target, "cs2", d)
            self.assertEqual(link2, link)

            # Non-symlink conflict raises FileExistsError
            (d / "regular.desktop").write_text("x", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                wif.create_app_id_symlink(target, "regular", d)

            # Invalid app_id raises ValueError
            with self.assertRaises(ValueError):
                wif.create_app_id_symlink(target, "../bad", d)


class TestMatchingAndProc(unittest.TestCase):
    def test_read_steam_app_id_from_pid_invalid(self) -> None:
        self.assertEqual(wif.read_steam_app_id_from_pid(0), "")
        self.assertEqual(wif.read_steam_app_id_from_pid(-5), "")
        self.assertEqual(wif.read_steam_app_id_from_pid(999_999_999), "")

    def test_read_steam_app_id_from_mocked_proc(self) -> None:
        fake_env = b"PATH=/usr/bin\x00SteamAppId=227300\x00HOME=/home/user\x00"
        with mock.patch.object(Path, "read_bytes", return_value=fake_env):
            self.assertEqual(wif.read_steam_app_id_from_pid(12345), "227300")

    def test_find_confident_game_match(self) -> None:
        entries = [
            {
                "name": "Euro Truck Simulator 2",
                "stem": "Euro Truck Simulator 2",
                "is_steam_or_game": True,
                "steam_app_id": "227300",
            },
            {
                "name": "Firefox",
                "stem": "firefox",
                "is_steam_or_game": False,
                "steam_app_id": "",
            },
        ]
        self.assertEqual(
            wif.find_confident_game_match(entries, "Unrelated Title", "", steam_app_id="227300")["stem"],
            "Euro Truck Simulator 2",
        )
        self.assertEqual(
            wif.find_confident_game_match(entries, "Some Window", "steam_app_227300")["stem"],
            "Euro Truck Simulator 2",
        )
        self.assertEqual(
            wif.find_confident_game_match(entries, "Euro Truck Simulator 2", "")["stem"],
            "Euro Truck Simulator 2",
        )
        self.assertIsNone(wif.find_confident_game_match(entries, "Firefox", ""))
        self.assertIsNone(wif.find_confident_game_match(entries, "Totally Different App", ""))


class TestAutostartAndI18n(unittest.TestCase):
    def test_autostart_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "autostart" / "wayland-icon-fixer.desktop"
            self.assertFalse(wif.is_autostart_enabled(f))
            wif.set_autostart_enabled(True, f)
            self.assertTrue(wif.is_autostart_enabled(f))
            self.assertIn("--tray", f.read_text(encoding="utf-8"))
            wif.set_autostart_enabled(False, f)
            self.assertFalse(wif.is_autostart_enabled(f))

    def test_all_languages_key_and_placeholder_parity(self) -> None:
        en_keys = set(wif.STRINGS["en"].keys())
        self.assertEqual(len(wif.LANGUAGES), 10)
        for code, _label in wif.LANGUAGES:
            self.assertIn(code, wif.STRINGS)
            self.assertEqual(set(wif.STRINGS[code].keys()), en_keys, f"Key mismatch in {code}")
            for key in en_keys:
                en_ph = set(PLACEHOLDER_RE.findall(wif.STRINGS["en"][key]))
                tr_ph = set(PLACEHOLDER_RE.findall(wif.STRINGS[code][key]))
                self.assertEqual(tr_ph, en_ph, f"Placeholder mismatch in {code}.{key}")


class TestMainWindowSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_mainwindow_instantiation_and_method_switching(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            win = wif.MainWindow()
            try:
                for idx in range(win.method_combo.count()):
                    win.method_combo.setCurrentIndex(idx)
                for idx in range(win.lang_combo.count()):
                    win.lang_combo.setCurrentIndex(idx)
                win._apply_detected_window("Euro Truck Simulator 2", "", "", pid=0)
                self.assertEqual(win.method_combo.currentData(), "kwin")
                win._apply_detected_window("Counter-Strike 2", "cs2", "", pid=0)
                self.assertEqual(win.method_combo.currentData(), "desktop")
                self.assertIsNotNone(td)
            finally:
                win._stop_kwin_event_watcher()
                win.close()


if __name__ == "__main__":
    unittest.main()
