import json
import os
import sys
from pathlib import Path
from typing import Any

def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent

DATA_DIR = app_dir() / "data"
CONFIG_FILE = DATA_DIR / "config.json"

DEFAULTS: dict[str, Any] = {
    "api_key_encrypted": "",
    "api_base_url": "https://api.openai.com/v1",
    "api_model": "gpt-4o",
    "system_prompt": "You are an expert programmer. Solve any task, problem or question step by step. Always provide complete working code. Answer in the same language the user writes in.",
    "last_opened_files": [],
    "font_size": 12,
    "theme": "dark",
}


def load_config() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                stored = json.load(f)
            merged = {**DEFAULTS, **stored}
            return merged
        except Exception:
            pass
    return dict(DEFAULTS)


def save_config(cfg: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def encrypt_key(plain: str) -> str:
    try:
        import win32crypt
        blob = win32crypt.CryptProtectData(
            plain.encode("utf-8"), "api_key", None, None, None, 0
        )
        import base64
        return base64.b64encode(blob).decode("ascii")
    except Exception:
        import base64
        return "b64:" + base64.b64encode(plain.encode("utf-8")).decode("ascii")


def decrypt_key(encrypted: str) -> str:
    if not encrypted:
        return ""
    try:
        if encrypted.startswith("b64:"):
            import base64
            return base64.b64decode(encrypted[4:]).decode("utf-8")
        import base64, win32crypt
        blob = base64.b64decode(encrypted)
        _, data = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
        return data.decode("utf-8")
    except Exception:
        return ""
