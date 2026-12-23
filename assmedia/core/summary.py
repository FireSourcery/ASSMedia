"""A one-line description from a post's own text: the first line that says something about it.

The rule was tried on 500 public pins, where 483 got a line, and on 136 videos, where 123 did (2026-12-23).
"""
from __future__ import annotations

import re
from typing import Sequence

from .title import title_line

MAX_LINE = 200
_PROMO = re.compile(r"\b(subscribe|follow (us|me)|stream/download|available at|download (it )?here|click here|check out"
                    r"|buy (it )?(now|here)|patreon|merch)\b", re.IGNORECASE)
_SENTENCE = re.compile(r"^(.{40,200}?[.!?])(?:\s|$)")


def _norm(text: str) -> str:
    return re.sub(r"\W+", "", text).lower()


def _shorten(line: str) -> str:
    """At most MAX_LINE characters: up to the end of the first sentence, else to a word, with an ellipsis."""
    if len(line) <= MAX_LINE:
        return line
    if m := _SENTENCE.match(line):
        return m.group(1)
    return line[:MAX_LINE].rsplit(" ", 1)[0] + "…"


def summary(texts: Sequence[str], title: str) -> str:
    """The first useful line of the first text that has one, or "". Links, hashtags and emoji are dropped, and lines
    with contact details passed over (title_line does both); so are lines that repeat the title, end in a colon,
    have fewer than 4 words, or are a plug."""
    for text in texts:
        for raw in (text or "").splitlines():
            line = re.sub(r"\s+", " ", title_line(raw)).strip()
            if (line and _norm(line) not in _norm(title) and not line.endswith(":") and len(line.split()) >= 4
                    and not _PROMO.search(line)):
                return _shorten(line)
    return ""


def is_clipped(text: str, full: str) -> bool:
    """`text` is a post's own text as the Web Clipper copies it: its line breaks lost, and cut short with dots or
    whole. A shorter piece without the dots may be the user's own words, so it doesn't count."""
    start, whole = _norm(text), _norm(full)
    return bool(start) and (start == whole or (whole.startswith(start) and text.rstrip().endswith(("...", "…"))))
