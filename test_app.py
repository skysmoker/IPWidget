import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Запускаем Qt в режиме без вывода окон на экран, если возможно
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QColor

import i18n
from config import DEFAULT_CONFIG, APP_VERSION
from network import iso2_to_iso3, normalize_city, _parse_response
from positioning import mask_ip_address
from updater import parse_version, sha256_file, verify_digest
from win_utils import acquire_single_instance_mutex
from hover_card import HoverCard
from settings_ui import SettingsDialog
from tray import WidgetTray
from main import IPWidget


class TestLocalization(unittest.TestCase):
    def test_ru_and_en_keys_match(self):
        """Проверяем, что наборы ключей в RU и EN полностью совпадают."""
        ru_keys = set(i18n.TRANSLATIONS["ru"].keys())
        en_keys = set(i18n.TRANSLATIONS["en"].keys())

        missing_in_en = ru_keys - en_keys
        missing_in_ru = en_keys - ru_keys

        self.assertEqual(missing_in_en, set(), f"В EN не хватает ключей: {missing_in_en}")
        self.assertEqual(missing_in_ru, set(), f"В RU не хватает ключей: {missing_in_ru}")

    def test_no_empty_translations(self):
        """Проверяем, что ни одна строка перевода не пустая."""
        for lang, entries in i18n.TRANSLATIONS.items():
            for key, val in entries.items():
                self.assertTrue(isinstance(val, str) and len(val.strip()) > 0, f"Пустой перевод: {lang}.{key}")

    def test_all_placeholders_format_cleanly(self):
        """Проверяем, что все шаблоны с {переменными} подставляются без KeyError."""
        sample_kwargs = {
            "ms": 42,
            "isp": "Test ISP",
            "iface": "Ethernet (192.168.1.2)",
            "ping": "42 ms",
            "tz": "Europe/Moscow",
            "app": "IPWidget",
            "loc": "RUS, Moscow",
            "ip": "1.2.3.4",
            "ver": "0.6.1",
            "new_ver": "0.7.0",
            "cur_ver": "0.6.1",
            "notes": "Bug fixes",
            "error": "Timeout",
            "dest": "C:\\IPWidget_latest.exe",
            "dir": "C:\\Apps\\IPWidget",
        }
        for lang in ("ru", "en"):
            i18n.set_language(lang)
            for key in i18n.TRANSLATIONS[lang]:
                result = i18n.t(key, **sample_kwargs)
                self.assertNotIn("{", result, f"Неподставленная переменная в {lang}.{key}: {result}")


class TestCoreLogic(unittest.TestCase):
    def test_ip_masking(self):
        """Проверяем маскировку IPv4 и IPv6."""
        self.assertEqual(mask_ip_address("192.168.10.55"), "192.168.•••.•••")
        self.assertEqual(mask_ip_address("2a00:1450:4001:81b::200e"), "2a00:1450:••••:••••")
        self.assertEqual(mask_ip_address(""), "")

    def test_country_and_city_helpers(self):
        """Проверяем конвертацию кодов стран и исправление названий городов."""
        self.assertEqual(iso2_to_iso3("ru"), "RUS")
        self.assertEqual(iso2_to_iso3("US"), "USA")
        self.assertEqual(iso2_to_iso3(""), "UNK")
        self.assertEqual(normalize_city("Krasnogvardeiskii"), "Saint Petersburg")

    def test_api_response_parsing(self):
        """Проверяем разбор ответов от разных IP-сервисов."""
        ipwho_sample = {
            "ip": "8.8.8.8",
            "country_code": "US",
            "city": "Mountain View",
            "connection": {"isp": "Google LLC"},
            "timezone": {"id": "America/Los_Angeles"},
        }
        self.assertEqual(
            _parse_response(ipwho_sample),
            ("8.8.8.8", "US", "Mountain View", "Google LLC", "America/Los_Angeles")
        )

        failed_sample = {"status": "fail", "message": "reserved range"}
        self.assertEqual(_parse_response(failed_sample), ("", "", "", "", ""))

    def test_version_comparison(self):
        """Проверяем сравнение версий для автообновления."""
        self.assertTrue(parse_version("v0.6.2") > parse_version("0.6.1"))
        self.assertTrue(parse_version("0.10.0") > parse_version("0.6.1"))
        self.assertFalse(parse_version("v0.6.1") > parse_version(APP_VERSION))

    def test_update_digest_verification(self):
        """Проверяем, что обновление принимается только с верной SHA-256."""
        with tempfile.TemporaryDirectory() as tmp:
            file_path = Path(tmp) / "update.exe"
            file_path.write_bytes(b"IPWidget test payload")
            digest = sha256_file(str(file_path))

            self.assertTrue(verify_digest(str(file_path), digest))
            self.assertTrue(verify_digest(str(file_path), f"sha256:{digest}"))
            self.assertFalse(verify_digest(str(file_path), "0" * 64))
            self.assertFalse(verify_digest(str(file_path), ""))


class TestSingleInstance(unittest.TestCase):
    def test_second_instance_is_detected(self):
        """Второй экземпляр должен получать отказ, а не запускаться рядом."""
        name = f"IPWidget_Test_{os.getpid()}"
        first = acquire_single_instance_mutex(name)
        self.assertIsNotNone(first)
        self.assertIsNone(acquire_single_instance_mutex(name))


class TestUIComponents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_ui_renders_in_both_languages(self):
        """Проверяем создание окна настроек, трея и карточки наведения на RU и EN."""
        for lang in ("ru", "en"):
            i18n.set_language(lang)
            cfg = DEFAULT_CONFIG.copy()
            cfg["language"] = lang

            card = HoverCard()
            card.update_content("Cloudflare", 25, "UTC", is_light=False, is_private=True, iface="Wi-Fi", ipv6="2606:4700::1111")
            self.assertIn("Cloudflare", card.isp_label.text())
            card.close()

            with patch("settings_ui.get_autostart_enabled", return_value=False):
                dlg = SettingsDialog(cfg)
                self.assertIn("IPWidget", dlg.windowTitle())
                dlg.close()

            tray = WidgetTray()
            tray.retranslate_ui(visible=True, has_ip=False)
            tray.update_status("1.1.1.1", "AUS, Sydney", "2606:4700::1111")
            tray.hide()

    def test_settings_preview_emits_live_values(self):
        """Слайдеры должны сразу сообщать предпросмотр, не дожидаясь сохранения."""
        i18n.set_language("en")
        cfg = DEFAULT_CONFIG.copy()
        with patch("settings_ui.get_autostart_enabled", return_value=False):
            dialog = SettingsDialog(cfg)
        received = []
        dialog.preview_changed.connect(received.append)

        dialog.op_slider.setValue(70)
        dialog.sc_slider.setValue(120)

        self.assertTrue(received)
        self.assertEqual(received[-1]["opacity"], 0.7)
        self.assertEqual(received[-1]["scale"], 120)
        dialog.close()

    def test_tray_masks_ip_when_privacy_enabled(self):
        """Приватный режим должен скрывать адрес и в подсказке трея."""
        i18n.set_language("en")
        tray = WidgetTray()
        tray.update_status("89.125.10.20", "FIN, Helsinki", "2a00:1450:4001::1", mask=True)

        self.assertIn("89.125.•••.•••", tray.status_action.text())
        self.assertIn("89.125.•••.•••", tray.tray.toolTip())
        tray.hide()

    def test_offline_glow_and_polling_backoff(self):
        """Проверяем красное свечение при обрыве связи и ступенчатый бэкофф опросов."""
        with patch.object(IPWidget, "fetch_ip"):
            widget = IPWidget()
            try:
                widget.cfg["interval"] = 5
                widget._reset_backoff_and_timer()

                # 1-я ошибка: красное свечение, штатный интервал 5 сек
                widget._on_ip_result(None)
                self.assertTrue(widget._last_fetch_failed)
                self.assertIn("rgba(239, 68, 68", widget.card.styleSheet())
                self.assertEqual(widget.card_shadow.color(), QColor(239, 68, 68, 135))
                self.assertEqual(widget.poll_timer.interval(), 5000)

                # 3-я ошибка подряд: бэкофф до 30 сек
                widget._on_ip_result(None)
                widget._on_ip_result(None)
                self.assertEqual(widget.poll_timer.interval(), 30000)

                # 6-я ошибка подряд: бэкофф до 60 сек
                for _ in range(3):
                    widget._on_ip_result(None)
                self.assertEqual(widget.poll_timer.interval(), 60000)

                # Возврат сети: сброс красного свечения и возврат 5 сек
                widget._on_ip_result({"ip": "1.1.1.1", "alpha3": "AUS", "city": "Sydney", "ping_ms": 42})
                self.assertFalse(widget._last_fetch_failed)
                self.assertNotIn("rgba(239, 68, 68", widget.card.styleSheet())
                self.assertEqual(widget.card_shadow.color(), QColor(0, 0, 0, 85))
                self.assertEqual(widget.poll_timer.interval(), 5000)
            finally:
                widget.session_watcher.cleanup()
                widget.hover_card.hide()
                widget.tray.hide()
                widget.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
