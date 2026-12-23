"""An account's videos as saves: the ones its lists have recorded (download.py), with their metadata and, once it's
there, the video. A video that already has a clipped note gets no page of its own."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from assmedia.core.config import Config
from assmedia.core.paths import source_folder
from assmedia.core.saves import Platform, Save
from assmedia.core.template import tidy

from .download import WATCH_URL, lists_dir, read_info, read_lists
from .notes import place_player, video_notes
from .video import dirs, media_file, player


def save_of(cfg: Config, vid: str, lists: tuple[str, ...], first_seen: date) -> Save | None:
    """One downloaded video, or None when its metadata isn't there."""
    items = dirs(cfg).items
    info = read_info(items, vid)
    if info is None:
        return None
    info = tidy(info, entities=False)  # YouTube gives plain text: an &amp; in it was typed
    media, picture = media_file(items / vid, vid), items / vid / f"{vid}.jpg"
    folder = lists[0] if lists and cfg.youtube is not None and cfg.youtube.folders else ""
    return Save(id=vid, folder=folder, native={**info, "id": vid}, title=info.get("title") or "",
                text=info.get("description") or "", files=(media,) if media else (),
                lists=tuple(tidy(list(lists), entities=False)),
                first_seen=first_seen, picture=picture if picture.is_file() else None,
                embed=f"![]({WATCH_URL.format(vid)})", kind="video")


def scan(cfg: Config) -> tuple[list[Save], list[str]]:
    """Every video the account's lists have recorded, first seen first, and the ids of those without metadata."""
    saves, incomplete = [], []
    for vid, (lists, first_seen) in read_lists(lists_dir(cfg)).items():
        save = save_of(cfg, vid, lists, first_seen)
        if save is None:
            incomplete.append(vid)
        else:
            saves.append(save)
    saves.sort(key=lambda s: s.first_seen)  # a stable sort: within a day, the list's own order
    return saves, incomplete


def clipped_notes(cfg: Config) -> list[tuple[Path, dict, str | None, str]]:
    """The clipped notes, as notes.video_notes gives them. The account's own pages don't count, even when their folder
    is inside a notes folder."""
    if cfg.youtube_notes is None:
        return []
    pages = cfg.in_vault(source_folder(cfg, "youtube"))
    return [note for note in video_notes([cfg.in_vault(f) for f in cfg.youtube_notes.notes])
            if not (note[1].get("source_platform") and pages in note[0].parents)]


def noted(cfg: Config) -> dict[str, Path]:
    """The videos that have a clipped note: video id -> the note, by its link or its id property."""
    return {vid: path for path, _, _, vid in clipped_notes(cfg)}


def extra_saves(cfg: Config) -> list[Save]:
    """The clipped notes' videos that are downloaded, so tagging reads the same text for a clipped video as for a
    saved one."""
    recorded = read_lists(lists_dir(cfg))
    found = (save_of(cfg, vid, *recorded.get(vid, ((), date.today()))) for vid in noted(cfg))
    return [save for save in found if save is not None]


def refresh(text: str, save: Save) -> str:
    """The page with its video's player first, once the video is there. Only a page that still has the YouTube embed
    is touched, so a page laid out another way stays as it is."""
    if not save.files or save.embed not in text:
        return text
    return place_player(text, save.id, player(save.files[0]))


PLATFORM = Platform(key="youtube", template=Path(__file__).with_name("page.template.json"), scan=scan, noted=noted,
                    refresh=refresh, extra_saves=extra_saves)
