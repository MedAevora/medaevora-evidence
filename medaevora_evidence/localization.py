"""Resolve application-authored terminal messages from the shared catalogs."""

from functools import lru_cache
import json
import locale
from pathlib import Path

from .settings import env


@lru_cache(maxsize=2)
def catalog(language):
    directory = Path(__file__).parent / "v10" / "static" / "locales"
    return json.loads((directory / f"{language}.json").read_text(encoding="utf-8"))


def terminal_message(text):
    language = env("LOCALE") or locale.getlocale()[0] or "en-US"
    selected = "zh-CN" if language.lower().startswith("zh") else "en-US"
    return catalog(selected).get(text, text)
