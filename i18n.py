#!/usr/bin/env python3
"""Translate fixed GUI labels using English keys and explicit saved language choices.

Unknown locales and missing translations fall back to English. Participant names,
identifiers and message bodies are content and are never translated.
"""

from __future__ import annotations

import json
import os
from typing import Dict, Optional

# Languages the menu offers, in the order it offers them.
from i18n_names import LANGUAGES
DEFAULT_LANGUAGE = "en"

_language = DEFAULT_LANGUAGE
_overrides: Dict[str, str] = {}

# Persian is right-to-left; everything else is left-to-right.
RIGHT_TO_LEFT = {"fa"}


# ---------------------------------------------------------------------------
# Translation table
#
# Keys are the English originals.  Every language but English carries the
# same keys; ``tests/test_i18n.py`` compares the key sets so a forgotten
# string shows up as a test failure rather than as an English line in a
# Chinese window.
# ---------------------------------------------------------------------------
TABLE: Dict[str, Dict[str, str]] = {
    "en": {},
    "ru": {},
    "zh": {},
    "fa": {},
}

# Keep language catalogues separate from lookup and fallback behavior.
for _code, _module in (("ru", "i18n_ru"), ("zh", "i18n_zh"),
                       ("fa", "i18n_fa")):
    try:  # pragma: no cover - import guard only
        _mod = __import__(_module)
        TABLE[_code] = dict(getattr(_mod, _code.upper()))
    except Exception:  # noqa: BLE001
        pass
del _code, _module


def available() -> Dict[str, str]:
    """Language code -> name shown in the menu."""
    return dict(LANGUAGES)


def normalize(code: Optional[str]) -> str:
    """The closest supported code for ``code`` (``zh-CN`` -> ``zh``)."""
    text = str(code or "").strip().lower().replace("_", "-")
    if not text:
        return DEFAULT_LANGUAGE
    head = text.split("-", 1)[0]
    return head if head in LANGUAGES else DEFAULT_LANGUAGE


def language() -> str:
    """Return the active user-interface language code."""
    return _language


def is_rtl(code: Optional[str] = None) -> bool:
    """Report whether the active language uses right-to-left layout."""
    return normalize(code or _language) in RIGHT_TO_LEFT


def set_language(code: Optional[str]) -> str:
    """Switch the language; returns the code actually in use."""
    global _language
    _language = normalize(code)
    return _language


def load_overrides(path: str) -> int:
    """Merge a JSON file of ``{"en text": "local text"}`` on top of TABLE.

    Used to fix a wording without a release: the file is optional and a
    broken one is ignored.  Returns how many entries were loaded.
    """
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:  # noqa: BLE001
        return 0
    if not isinstance(data, dict):
        return 0
    count = 0
    for key, value in data.items():
        if isinstance(key, str) and isinstance(value, str):
            _overrides[key] = value
            count += 1
    return count


def overrides_path(config_path: Optional[str]) -> str:
    """``i18n.json`` next to the config file, if any."""
    folder = os.path.dirname(os.path.abspath(config_path or "config.json"))
    return os.path.join(folder, "i18n.json")


def has(text: str) -> bool:
    """True when the current language has its own text for ``text``."""
    if _language == "en":
        return True
    return text in (TABLE.get(_language) or {})


def tr(text: str, /, **fields) -> str:
    """Translate ``text``; ``fields`` go through :meth:`str.format`."""
    translated = text
    if _language != "en":
        table = TABLE.get(_language) or {}
        translated = _overrides.get(text) or table.get(text) or text
    if fields:
        try:
            return translated.format(**fields)
        except (KeyError, IndexError, TypeError, ValueError):
            # A table row with a broken field (``{peer[:4]}`` instead of
            # ``{peer}``) must never crash the caller: the English line is
            # complete by definition and is the safe answer.
            try:
                return text.format(**fields)
            except (KeyError, IndexError, TypeError, ValueError):
                return text
    return translated


def tr_n(count: int, singular: str, plural: str) -> str:
    """English has two forms; Chinese and Persian build plurals from one.

    The Russian plural form is chosen by the same rule the console used:
    1, 21, 31 -- singular; everything else -- plural.
    """
    if _language == "ru":
        n = abs(int(count)) % 100
        if 11 <= n <= 14:
            return tr(plural)
        return tr(singular) if n % 10 == 1 else tr(plural)
    if _language == "en":
        return tr(singular) if count == 1 else tr(plural)
    return tr(singular)

from public_bridge_text import TEXT as PUBLIC_BRIDGE_TEXT
for _code in ('ru', 'zh', 'fa'):
    TABLE[_code].update({key: value[('ru', 'zh', 'fa').index(_code)] for key, value in PUBLIC_BRIDGE_TEXT.items()})

from bridge_dashboard_text import TEXT as DASHBOARD_TEXT
for _code in ('ru', 'zh', 'fa'):
    TABLE[_code].update({key: value[('ru', 'zh', 'fa').index(_code)] for key, value in DASHBOARD_TEXT.items()})

from bridge_readiness_text import TEXT as READINESS_TEXT
for _code in ('ru', 'zh', 'fa'):
    TABLE[_code].update({key: value[('ru', 'zh', 'fa').index(_code)] for key, value in READINESS_TEXT.items()})
