#!/usr/bin/env python3
"""
Структуризатор · конфиг доступа к Polza.

Секреты НЕ хардкодим — читаем из окружения / structurizer/.env.
Если POLZA_API_KEY пуст — падаем с понятной ошибкой, а не молча.
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    _HAS_DOTENV = True
except ImportError:                       # без python-dotenv полагаемся на os.environ
    _HAS_DOTENV = False

# deck-service .env lives at services/deck/.env (one level up from structurizer/).
_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
_loaded = False


def load_env():
    """Подтянуть structurizer/.env (один раз). Без файла — берём из окружения сессии."""
    global _loaded
    if _loaded:
        return
    if _HAS_DOTENV and _ENV_PATH.is_file():
        load_dotenv(_ENV_PATH)
    _loaded = True


def get_api_key():
    load_env()
    key = (os.environ.get("POLZA_API_KEY") or "").strip()
    if not key:
        raise RuntimeError(
            "POLZA_API_KEY не задан. Впиши ключ в structurizer/.env "
            "(строка POLZA_API_KEY=...) либо выставь переменную окружения POLZA_API_KEY."
        )
    return key


def get_model():
    """ID модели из POLZA_MODEL или None (тогда выбираем через GET /models)."""
    load_env()
    return (os.environ.get("POLZA_MODEL") or "").strip() or None


def get_base_url():
    """base_url Polza из POLZA_BASE_URL или None (тогда — значение из «Реализация» промта)."""
    load_env()
    return (os.environ.get("POLZA_BASE_URL") or "").strip() or None


if __name__ == "__main__":
    try:
        k = get_api_key()
        print(f"POLZA_API_KEY: задан (len={len(k)}); model={get_model()}; base_url={get_base_url()}")
    except RuntimeError as e:
        print("ОШИБКА:", e)
