"""A downloaded pin, as gallery-dl leaves it."""
import json
from pathlib import Path

PIN = {
    "id": "111", "title": "Night Lamp", "grid_title": "Night Lamp", "description": "A lamp that glows for hours. #lamp",
    "auto_alt_text": "a lamp on a table", "created_at": "Mon, 30 Nov 2026 12:00:00 +0000",
    "link": "https://shop.example/lamp", "count": 1, "board": {"name": "Gifts, for him", "url": "/me/gifts-for-him/", "privacy": "public"},
    "native_creator": {"username": "lampco", "full_name": "Lamp &amp; Co"},
    "pinner": {"username": "me", "full_name": "My Name"},
    "rich_summary": {"display_description": "The shop's own words about this lamp."},
}


def make_pin(items: Path, pin_id: str, files=None, blocks: dict[str, str] | None = None, **fields) -> Path:
    """<items>/<id>/<id>.json with its media (empty files) and, in `blocks`, its text files."""
    folder = items / pin_id
    folder.mkdir(parents=True)
    names = [f"{pin_id}_01.jpg"] if files is None else files
    count = len(names) + len(blocks or {})
    (folder / f"{pin_id}.json").write_text(json.dumps({**PIN, "id": pin_id, "count": count, **fields}), encoding="utf-8")
    for name in names:
        (folder / name).write_bytes(b"media")
    for name, text in (blocks or {}).items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder
