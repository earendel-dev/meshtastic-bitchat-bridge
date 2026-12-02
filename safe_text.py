"""Untrusted text: phone nicknames, radio and node names, message text.

Everything that comes from the radio or from a phone is written by whoever
owns that device, so a nickname can carry markup, a bidi override that makes
a line read backwards, zero-width characters that hide a second name, or
thousands of characters.  Such text is data, never markup and never a label
that can be mistaken for one:

* ``plain()`` removes control and format characters, collapses whitespace
  and limits the length;
* ``html()`` is the only form that may go into a rich-text widget: it runs
  ``plain()`` first and escapes ``& < > " '`` afterwards;
* ``style_safe()`` is for text that lands inside a stylesheet value.

The names shown by the window are cut to the same width in every language,
so a two-hundred-letter nickname cannot push the buttons off screen.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Optional

# Longest nickname or node name shown as one line.
NAME_LIMIT = 60
# Longest line of message-derived text kept anywhere in the UI or the log.
TEXT_LIMIT = 400

# Characters that hide content: control, format, surrogate, private, unset.
_HIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn"}
# Bidi overrides and isolates: they make one line read as another.  They
# are shown as "?" so the owner can see that something was hidden, while
# the harmless zero-width characters are dropped silently below.
_BIDI = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
            "\u200e\u200f\u061c\u206a\u206b\u206c\u206d\u206e\u206f")
_SPACES = re.compile(r"\s+")
_TAGS = re.compile(r"<[^>]*>")


def plain(text: Optional[object], limit: int = NAME_LIMIT) -> str:
    """Untrusted text as one safe, printable line.

    The result never contains a control character or a bidi override, never
    more than ``limit`` characters, and never a run of spaces.  Empty or
    unusable input becomes an empty string, so the caller keeps its own
    fallback ("Bitchat", a peer id).
    """
    if text is None:
        return ""
    raw = (bytes(text).decode("utf-8", "replace")
           if isinstance(text, (bytes, bytearray)) else str(text))
    out = []
    for char in raw:
        if char in _BIDI:
            out.append("?")
            continue
        category = unicodedata.category(char)
        if category in _HIDDEN_CATEGORIES:
            continue
        if char in "\n\r\t" or category in ("Zl", "Zp"):
            out.append(" ")
            continue
        out.append(char)
    line = _SPACES.sub(" ", "".join(out)).strip()
    if len(line) > limit:
        line = line[:max(1, limit - 1)].rstrip() + "…"
    return line


def html(text: Optional[object], limit: int = TEXT_LIMIT) -> str:
    """The same text, safe to put inside a rich-text widget."""
    line = plain(text, limit=limit)
    for char, entity in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"),
                         ('"', "&quot;"), ("'", "&#39;")):
        line = line.replace(char, entity)
    return line


def style_safe(text: Optional[object], limit: int = TEXT_LIMIT) -> str:
    """Text that lands inside a stylesheet value (``color: ...``)."""
    line = plain(text, limit=limit)
    return line.replace(";", ",").replace("{", "(").replace("}", ")")


def strip_markup(text: Optional[object]) -> str:
    """A name without anything that looks like a tag (for plain consoles)."""
    return plain(_TAGS.sub(" ", str(text or "")))


def names(items: Iterable[object], limit: int = NAME_LIMIT) -> list:
    """``plain`` applied to a list, with empty entries dropped."""
    out = []
    for item in items:
        line = plain(item, limit=limit)
        if line:
            out.append(line)
    return out
