"""Downloaded pins: <items>/<id>/<id>.json plus <id>_NN.<ext> media, as gallery-dl.conf lays them out."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from urllib.parse import unquote

from assmedia.core import fsread
from assmedia.core.config import Config, dirs
from assmedia.core.saves import IMAGE_EXTS, VIDEO_EXTS, Save
from assmedia.core.template import tidy


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _is_public(pin: dict) -> bool:
    """On a board Pinterest says is public. Anything else, a pin with no word on it too, is taken for private."""
    return (pin.get("board") or {}).get("privacy") == "public"


def _save(folder: Path, names: list[str], pin: dict, blocks: list[str], own_folder: tuple[str, ...]) -> Save:
    """`own_folder`: the boards, by the name in their address, whose pages get a folder. A private board's always do."""
    files = tuple(folder / n for n in names if Path(n).suffix.lower() in IMAGE_EXTS + VIDEO_EXTS)
    board = _text((pin.get("board") or {}).get("name"))
    address = unquote(_text((pin.get("board") or {}).get("url"))).strip("/").rpartition("/")[2]
    apart = not _is_public(pin) or address in own_folder
    return Save(id=folder.name, folder=board if apart else "", native=pin, title=_text(pin.get("title")) or _text(pin.get("grid_title")),
                text="\n\n".join(t for t in (_text(pin.get("description")), *blocks) if t), files=files,
                lists=(board,) if board else (), first_seen=date.fromtimestamp(folder.stat().st_ctime),
                page_text=_text((pin.get("rich_summary") or {}).get("display_description")),
                picture=files[0] if files else None)


def scan(cfg: Config) -> tuple[list[Save], list[str]]:
    """Every downloaded pin, oldest download first, and the ids of incomplete ones: no readable JSON, a `.part` file,
    or fewer files than gallery-dl's `count`. A pin built from pages may hold text blocks, which join its text, and
    sound, which is left out; both count as files."""
    items = dirs(cfg, "pinterest").items
    folders = sorted(f for f in items.iterdir() if f.is_dir()) if items.is_dir() else []
    listed = fsread.list_files(folders)
    pins = fsread.read_texts([f / f"{f.name}.json" for f in folders])
    saves, incomplete = [], []
    for folder, names, text in zip(folders, listed, pins):
        try:
            if isinstance(names, Exception) or isinstance(text, Exception):
                raise ValueError("unreadable")
            pin = tidy(json.loads(text))
            if not isinstance(pin, dict):
                raise ValueError("not a pin")
            if pin.get("type", "pin") != "pin":
                continue  # a block Pinterest puts between a board's pins, such as "More ideas"
            media = [n for n in names if n != f"{folder.name}.json"]
            if any(n.endswith(".part") for n in media) or len(media) < int(pin.get("count") or 0):
                raise ValueError("files missing")
            blocks = tidy(fsread.read_all([folder / n for n in media if n.endswith(".txt")]))
        except (OSError, ValueError):
            incomplete.append(folder.name)
            continue
        saves.append(_save(folder, media, pin, blocks, cfg.pinterest.boards if cfg.pinterest else ()))
    saves.sort(key=lambda s: (s.first_seen, s.id))
    return saves, incomplete


def private(cfg: Config) -> set[str]:
    """The ids of downloaded pins not known to be on a public board, incomplete and unreadable ones too."""
    items = dirs(cfg, "pinterest").items
    ids = sorted(f.name for f in items.iterdir() if f.is_dir()) if items.is_dir() else []
    found = set()
    for pin_id, text in zip(ids, fsread.read_texts([items / i / f"{i}.json" for i in ids])):
        try:
            if isinstance(text, Exception) or not _is_public(json.loads(text)):
                found.add(pin_id)
        except (AttributeError, ValueError):
            found.add(pin_id)
    return found
