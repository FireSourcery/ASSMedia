"""What every platform's pages share: their title limits and how a thumbnail is referenced."""
import re
from dataclasses import dataclass

from .tags import ILLEGAL_CHARS

MAX_TITLE = 80
MAX_TITLE_BYTES = 200  # Synology/SMB names are limited to 255 bytes; leave room for " - <id>.md"


@dataclass(frozen=True)
class ThumbRef:
    prop: str   # the page's `thumbnail` property
    embed: str  # the thumbnail as embedded in the page body


def _clean(text: str) -> str:
    """`text` without the characters a file name can't hold."""
    return re.sub(r"\s+", " ", "".join(" " if ch in ILLEGAL_CHARS else ch for ch in text)).strip(" .")


def safe_title(text: str, max_chars: int = MAX_TITLE, max_bytes: int = MAX_TITLE_BYTES) -> str:
    cleaned = _clean(text)
    if len(cleaned) > max_chars or len(cleaned.encode("utf-8")) > max_bytes:
        cut = cleaned[:max_chars]
        while len(cut.encode("utf-8")) > max_bytes:
            cut = cut[:-1]
        if " " in cut and cleaned[len(cut):len(cut) + 1] not in ("", " "):
            cut = cut[:cut.rfind(" ")]
        cleaned = cut.strip(" .")
    return cleaned


def fit_name(name: str, title: str, fallback: str) -> str:
    """A rendered page name as a file name. A long one is shortened in the part that is its `title`, so an author or
    a channel stays whole; `fallback` stands in for a name with no letter or digit."""
    full = _clean(name)
    if not any(ch.isalnum() for ch in full):
        return safe_title(fallback)
    part = _clean(title)
    if part and part in full and (len(full) > MAX_TITLE or len(full.encode("utf-8")) > MAX_TITLE_BYTES):
        before, _, after = full.partition(part)
        chars = MAX_TITLE - len(before + after)
        size = MAX_TITLE_BYTES - len((before + after).encode("utf-8"))
        if chars > 0 and size > 0 and (short := safe_title(part, chars, size)):
            return _clean(before + short + after)
    return safe_title(full)
