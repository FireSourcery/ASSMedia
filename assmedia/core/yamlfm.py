"""Minimal YAML frontmatter writer/reader for the notes this tool writes and Obsidian edits.

Writes: strings JSON-quoted, dates, numbers and bools plain, None as an empty value, lists as block lists.
Reads: that output, plus Obsidian property-editor output (block lists, single quotes, flow lists).
"""
import json
import re
from datetime import date

_KEY = re.compile(r"^([^\s:#-][^:]*):(?:\s+(.*)|)$")
_ITEM = re.compile(r"^\s*-(?:\s+(.*)|)$")
_FLOW_ITEM = re.compile(r"""\s*("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^,]+?)\s*(?:,|$)""")


def _scalar(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return json.dumps(str(value), ensure_ascii=False)


def dump(props: list[tuple[str, object]]) -> str:
    lines = ["---"]
    for key, value in props:
        if isinstance(value, (list, tuple)):
            if not value:
                lines.append(f"{key}: []")
            else:
                lines.append(f"{key}:")
                lines.extend(f"  - {_scalar(item)}" for item in value)
        else:
            text = _scalar(value)
            lines.append(f"{key}: {text}" if text else f"{key}:")
    lines.append("---")
    return "\n".join(lines) + "\n"


def _block(text: str) -> tuple[list[str], int | None, str]:
    """The text's lines, split at \\n so that each keeps its own \\r; the index of the frontmatter's closing `---`,
    or None when there's no frontmatter; and the \\r its lines end in, if any. The body's endings may differ."""
    lines = text.split("\n")
    cr = "\r" if lines[0].endswith("\r") else ""
    if lines[0].rstrip("\r") != "---":
        return lines, None, cr
    return lines, next((i for i in range(1, len(lines)) if lines[i].rstrip("\r") == "---"), None), cr


def _span(lines: list[str], at: int, end: int) -> int:
    """Index after the last line of the property that starts at `at`: its list items and indented lines, with any
    blank lines and comments between them."""
    last = at + 1
    for i in range(at + 1, end):
        row = lines[i].rstrip("\r")
        if not row.strip() or row.lstrip().startswith("#"):
            continue
        if not (_ITEM.match(row) or row[0].isspace()):
            break
        last = i + 1
    return last


def _key(line: str) -> str | None:
    m = _KEY.match(line.rstrip("\r"))
    return m.group(1).strip() if m else None


def prop_rows(text: str) -> dict[str, list[str]]:
    """Each property's own lines, exactly as written, without line endings."""
    lines, end, _ = _block(text.removeprefix("\ufeff"))
    return {key: [row.rstrip("\r") for row in lines[i:_span(lines, i, end)]] for i in range(1, end or 0)
            if (key := _key(lines[i])) is not None}


def replace_props(text: str, rows: list[str]) -> str:
    """The note with these lines as its whole frontmatter; its body and its line endings stay as they were."""
    if text.startswith("\ufeff"):
        return "\ufeff" + replace_props(text[1:], rows)
    lines, end, cr = _block(text)
    new = [row + cr for row in rows]
    if end is None:
        return "\n".join(["---" + cr, *new, "---" + cr, *lines])
    close = "---" + cr if end + 1 < len(lines) else "---"
    return "\n".join([lines[0], *new, close, *lines[end + 1:]])


def set_props(text: str, values: dict[str, object]) -> str:
    """Give the note these properties: one that's there is rewritten in its place, a missing one goes last. Every
    other line, and the note's line endings, stay as they were."""
    if not values:
        return text
    if text.startswith("\ufeff"):
        return "\ufeff" + set_props(text[1:], values)
    lines, end, cr = _block(text)
    if end is None:
        return replace_props(text, dump(list(values.items())).split("\n")[1:-2])
    for key, value in values.items():
        new = [row + cr for row in dump([(key, value)]).split("\n")[1:-2]]
        at = next((i for i in range(1, end) if _key(lines[i]) == key), end)
        last = _span(lines, at, end) if at < end else end
        lines[at:last] = new
        end += len(new) - (last - at)
    return "\n".join(lines)


_NOT_PLAIN = re.compile(r"""^(?:[{|>&*!]|[^"'\[].*\s#)""")  # nested, folded or anchored values, or a trailing comment


def unreadable_lines(text: str, whole: bool = False) -> list[str]:
    """The frontmatter lines `split` would lose or misread, so changing a property could lose what the user wrote.
    A comment counts when it's inside a property; with `whole`, when the whole block is to be rewritten, any does."""
    lines, end, _ = _block(text.replace("\r\n", "\n").removeprefix("\ufeff"))
    bad, in_list, property_end = [], False, 0
    for i, line in enumerate(lines[1:end] if end is not None else [], start=1):
        if line.lstrip().startswith("#"):
            if whole or i < property_end:
                bad.append(line)
            continue
        if not line.strip():
            continue
        if _key(line) is not None:
            property_end = _span(lines, i, end)
        if _ITEM.match(line):
            if not in_list:
                bad.append(line)
            continue
        m = _KEY.match(line)
        raw = (m.group(2) or "").strip() if m else ""
        if m is None or _NOT_PLAIN.match(raw):
            bad.append(line)
        in_list = m is not None and not raw
    return bad


def _parse_scalar(text: str):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        try:
            return json.loads(text)
        except ValueError:
            return text[1:-1]
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if text in ("true", "false"):
        return text == "true"
    return text


def _parse_value(raw: str):
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]") and not raw.startswith("[["):
        inner = raw[1:-1].strip()
        return [_parse_scalar(m.group(1)) for m in _FLOW_ITEM.finditer(inner) if m.group(1)] if inner else []
    return _parse_scalar(raw)


def add_aliases(text: str, names: list[str]) -> str:
    """Add missing names (case-insensitive) to the note's `aliases`; every other line stays as it was."""
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---", 3)
    while end != -1 and text[end + 4:end + 5] not in ("\n", ""):
        end = text.find("\n---", end + 4)
    if end == -1:
        return text
    current = split(text)[0].get("aliases")
    current = [str(a) for a in current] if isinstance(current, list) else ([str(current)] if current else [])
    seen = {a.lower() for a in current}
    missing = []
    for name in names:
        if name.strip() and name.lower() not in seen:
            seen.add(name.lower())
            missing.append(name)
    if not missing:
        return text
    rows = text[4:end].split("\n")
    at = next((i for i, row in enumerate(rows) if (m := _KEY.match(row)) and m.group(1).strip() == "aliases"),
              None)
    if at is None:
        rows += ["aliases:"] + [f"  - {_scalar(n)}" for n in missing]
    elif (rows[at].split(":", 1)[1].strip()):  # flow list or a single value: rewrite as a block list
        rows[at:at + 1] = ["aliases:"] + [f"  - {_scalar(n)}" for n in current + missing]
    else:
        last = at
        while last + 1 < len(rows) and _ITEM.match(rows[last + 1]):
            last += 1
        rows[last + 1:last + 1] = [f"  - {_scalar(n)}" for n in missing]
    return "---\n" + "\n".join(rows) + text[end:]


def split(text: str) -> tuple[dict[str, object], str]:
    """Return (frontmatter, body). Text without a leading '---' block has empty frontmatter."""
    norm = text.replace("\r\n", "\n").removeprefix("﻿")
    if not norm.startswith("---\n"):
        return {}, text
    end = norm.find("\n---", 3)
    while end != -1 and norm[end + 4:end + 5] not in ("\n", ""):
        end = norm.find("\n---", end + 4)
    if end == -1:
        return {}, text
    block, body = norm[4:end], norm[end + 5:]
    meta: dict[str, object] = {}
    key = None
    for line in block.split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = _ITEM.match(line)
        if item and key is not None and (meta[key] is None or isinstance(meta[key], list)):
            if meta[key] is None:
                meta[key] = []
            meta[key].append(_parse_scalar(item.group(1) or ""))
            continue
        kv = _KEY.match(line)
        if kv:
            key = kv.group(1).strip()
            raw = kv.group(2)
            meta[key] = None if raw is None or not raw.strip() else _parse_value(raw)
    return meta, body
