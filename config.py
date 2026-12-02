import os
import json
import logging
import sys
import winreg
from logging.handlers import RotatingFileHandler

from i18n import get_system_language

APP_NAME = "IPWidget"
APP_VERSION = "0.7.2"
AUTHOR_NAME = "SkySmoker"
AUTHOR_URL = "https://t.me/SkySmoker"
GITHUB_REPO = "skysmoker/IPWidget"
GITHUB_URL = f"https://github.com/{GITHUB_REPO}"
GITHUB_API_LATEST = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"

BASE_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
LEGACY_CONFIG_PATH = os.path.join(BASE_DIR, "config.json")

APPDATA_DIR = os.path.join(os.getenv("APPDATA") or BASE_DIR, APP_NAME)
os.makedirs(APPDATA_DIR, exist_ok=True)
CONFIG_PATH = os.path.join(APPDATA_DIR, "config.json")

FLAGS_DIR = os.path.join(APPDATA_DIR, "flags")
LOG_PATH = os.path.join(APPDATA_DIR, "ipwidget.log")
ICON_PNG_PATH = os.path.join(RESOURCE_DIR, "app.png")
ICON_ICO_PATH = os.path.join(RESOURCE_DIR, "app.ico")


def _setup_logger() -> logging.Logger:
    """Файловый лог рядом с конфигом: нужен для разбора проблем пользователей."""
    log = logging.getLogger(APP_NAME)
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    try:
        handler = RotatingFileHandler(LOG_PATH, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
        log.addHandler(handler)
    except OSError:
        log.addHandler(logging.NullHandler())
    return log


logger = _setup_logger()

DEFAULT_APIS = [
    "https://ipwho.is/",
    "https://get.geojs.io/v1/ip/geo.json",
    "https://ipinfo.io/json",
    "https://api.country.is/"
]

DEFAULT_CONFIG = {
    "language": get_system_language(),
    "opacity": 0.88,
    "scale": 100,
    "position": "bottom-right",
    "custom_x": None,
    "custom_y": None,
    "interval": 15,
    "theme": "system",
    "notify_on_change": True,
    "always_on_top": True,
    "mask_ip": False,
    "pause_on_idle": True,
    "idle_timeout_sec": 300,
    "last_update_check": 0,
    "apis": DEFAULT_APIS.copy()
}


def load_config() -> dict:
    source_path = CONFIG_PATH if os.path.exists(CONFIG_PATH) else LEGACY_CONFIG_PATH
    if os.path.exists(source_path):
        try:
            with open(source_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                merged = {**DEFAULT_CONFIG, **data}
                if merged.get("language") not in ("ru", "en"):
                    merged["language"] = get_system_language()
                saved_apis = merged.get("apis", [])
                if not saved_apis or saved_apis[0].startswith("https://api.country.is"):
                    merged["apis"] = DEFAULT_APIS.copy()
                else:
                    # Убираем незащищённые HTTP-эндпоинты из старых конфигов.
                    updated = [u for u in saved_apis if not u.startswith("http://")]
                    if "https://get.geojs.io/v1/ip/geo.json" not in updated:
                        updated.insert(1, "https://get.geojs.io/v1/ip/geo.json")
                    merged["apis"] = updated or DEFAULT_APIS.copy()
                if source_path == LEGACY_CONFIG_PATH:
                    save_config(merged)
                return merged
        except Exception as exc:
            logger.warning("Не удалось прочитать конфиг %s: %s", source_path, exc)
            try:
                os.replace(source_path, source_path + ".broken")
            except OSError:
                pass
    return DEFAULT_CONFIG.copy()


def save_config(cfg: dict):
    """Пишет конфиг атомарно: сначала временный файл, затем замена."""
    try:
        os.makedirs(APPDATA_DIR, exist_ok=True)
        tmp_path = CONFIG_PATH + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=4, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, CONFIG_PATH)
    except OSError as exc:
        logger.warning("Не удалось сохранить настройки: %s", exc)


def is_windows_light_theme() -> bool:
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return bool(val)
    except Exception:
        return False


def get_autostart_enabled() -> bool:
    try:
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.QueryValueEx(key, APP_NAME)
            return True
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_autostart_enabled(enable: bool):
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enable:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}"'
                else:
                    script = os.path.abspath(sys.argv[0])
                    cmd = f'"{sys.executable}" "{script}"'
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
    except Exception:
        pass
