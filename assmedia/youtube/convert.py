"""`convert`: clipped YouTube notes in the frontmatter the account's pages have, so one Base and one tag stage serve
both.

Each note goes through the YouTube page template, from its video's info JSON when that is downloaded, else from the
note's own properties. What the note says itself then wins, line for line as it was written. The body is never touched,
and the note as it was is kept under <state>/YouTube/convert-backup/<day>/.
"""
from __future__ import annotations

import difflib
from datetime import date
from pathlib import Path

from assmedia.core import yamlfm
from assmedia.core.concepts import _as_list, link_target
from assmedia.core.config import Config
from assmedia.core.paths import page_index
from assmedia.core.savecli import save_paths
from assmedia.core.saves import Save, render_saves
from assmedia.core.summary import is_clipped
from assmedia.core.template import Rendered, Template, tidy

from .download import WATCH_URL, lists_dir, read_lists
from .notes import Note, _shown, find_notes, video_notes
from .saves import noted, save_of
from .video import FOLDER

SUCCESSOR = {"source": "source_url", "video_id": "source_id", "author": "source_author_name", "image": "cover",
             "image_local": "cover"}  # a clipped note's property -> the one that takes its value over
WORKED_OUT = ("description", "tags")  # made from the note's value and the video's; any other value of the note's stays


def _author(meta: dict) -> str:
    """The clipped note's `author`, a list of links, as plain text."""
    return ", ".join(link_target(a) or str(a) for a in _as_list(meta.get("author")) if a)


def _tags(meta: dict) -> list[str]:
    """The note's tags, which Obsidian also takes as one line with commas."""
    value = meta.get("tags")
    return [t.strip() for t in value.split(",") if t.strip()] if isinstance(value, str) else [str(t) for t in _as_list(value)]


def _from_note(note: Note, meta: dict, lists: tuple[str, ...], first_seen: date) -> Save:
    """A save made from the note alone, in the native fields the template reads."""
    vid, title, text = note.video.video_id, str(meta.get("title") or note.path.stem), str(meta.get("description") or "")
    native = {"id": vid, "title": title, "channel": _author(meta), "description": text, "webpage_url": note.video.url,
              "upload_date": str(meta.get("published") or "").replace("-", "")}
    return Save(id=vid, native=tidy(native, entities=False), title=title, text=text, files=(), lists=lists, first_seen=first_seen,
                embed=f"![]({WATCH_URL.format(vid)})", kind="video")


def _values(note: Note, meta: dict, page: Rendered, save: Save, has_info: bool) -> dict[str, object]:
    """The template's properties for this note, with what the note itself says in their place."""
    values = dict(page.props)
    values["source_url"] = note.video.url
    if author := _author(meta):
        values["source_author_name"] = author
    try:
        values["created"] = values["saved"] = date.fromisoformat(str(meta.get("created") or "")[:10])
    except ValueError:
        values["created"] = values["saved"] = None  # no clip date: none is made up
    description = str(meta.get("description") or "")
    if description and not (has_info and save.summary and is_clipped(description, save.text)):
        values["description"] = description
    tags = _tags(meta)
    values["tags"] = list(dict.fromkeys([*_as_list(values.get("tags")), *tags]))
    if save.picture is None:
        values["cover"] = values["banner"] = meta.get("image_local") or meta.get("image") or None
    if "dead-link" in tags:
        values["online"] = False
    if "created_by" not in meta:
        values.pop("created_by", None)
    names = {key for key, _ in page.props}
    return {key: value for key, value in values.items() if key in names}


def _converted(text: str, meta: dict, values: dict[str, object]) -> str:
    """The note with a new frontmatter: the template's properties in order, then the note's others. A note that has
    the new properties already, such as a clip made with the new Web Clipper template, only gets the missing ones."""
    if meta.get("source_platform"):
        return yamlfm.set_props(text, {key: value for key, value in values.items() if key not in meta})
    own = yamlfm.prop_rows(text)
    rows = []
    for key, value in values.items():
        mine = key not in WORKED_OUT and meta.get(key) not in (None, "", [])
        rows += own[key] if mine else yamlfm.dump([(key, value)]).splitlines()[1:-1]
    for key, lines in own.items():
        if key not in values and SUCCESSOR.get(key) not in values:
            rows += lines
    return yamlfm.replace_props(text, rows)


def _write(cfg: Config, path: Path, old: bytes, new: str, today: date) -> None:
    backup = cfg.state / FOLDER / "convert-backup" / today.isoformat() / path.relative_to(cfg.vault)
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_bytes(old)
    path.write_bytes(new.encode("utf-8"))


def _diff(old: str, new: str) -> list[str]:
    """The frontmatter lines that change."""
    before, after = ([line for rows in yamlfm.prop_rows(text).values() for line in rows] for text in (old, new))
    return [line for line in difflib.unified_diff(before, after, lineterm="", n=0) if not line.startswith(("---", "+++", "@@"))]


def cmd_convert(cfg: Config, t: Template, knap: Path, today: date, *, dry_run: bool, only: str | None,
                out=print) -> dict[str, int]:
    """Convert every clipped note, or the one `only` names by its video id or its name. A dry run prints each note's
    changes and writes nothing."""
    p = save_paths(cfg, "youtube")
    counts = {"converted": 0, "already": 0, "duplicate": 0, "unreadable": 0, "changed": 0}
    folders = [cfg.in_vault(f) for f in cfg.youtube_notes.notes] if cfg.youtube_notes else []
    clipped = set(noted(cfg).values())
    account = {vid: page for vid, page in page_index(p.pages, "source_id", recursive=True).items() if page not in clipped}
    recorded = read_lists(lists_dir(cfg))
    for path, _, url, vid in video_notes(folders):
        if url is None and path in clipped and only in (None, vid, path.stem):
            counts["unreadable"] += 1
            out(f"{_shown(path, cfg.vault)}: skipped, because its properties name a video but hold no link to it. Look "
                "for a second set of properties in its text")
    todo: list[tuple[Note, dict, bytes, str, Save, bool]] = []
    for note in find_notes(folders):
        vid, name = note.video.video_id, _shown(note.path, cfg.vault)
        if note.path not in clipped or only not in (None, vid, note.path.stem):
            continue
        old = note.path.read_bytes()
        text = old.decode("utf-8")
        meta = yamlfm.split(text)[0]
        if vid in account:
            counts["duplicate"] += 1
            out(f"{name}: this video already has a page, {account[vid].stem}; both are left as they are")
        elif bad := yamlfm.unreadable_lines(text, whole=not meta.get("source_platform")):
            counts["unreadable"] += 1
            out(f"{name}: skipped, because a property can't be read safely: {' / '.join(line.strip() for line in bad)}")
        else:
            lists, first_seen = recorded.get(vid, ((), today))
            save = save_of(cfg, vid, lists, first_seen)
            todo.append((note, meta, old, text, save or _from_note(note, meta, lists, first_seen), save is not None))
    pages = render_saves([item[4] for item in todo], p, t, knap, today, make_pictures=not dry_run, failed=out)
    for (note, meta, old, text, save, has_info), page in zip(todo, pages):
        new = _converted(text, meta, _values(note, meta, page, save, has_info))
        if new == text:
            counts["already"] += 1
            continue
        if note.path.read_bytes() != old:
            counts["changed"] += 1
            out(f"{_shown(note.path, cfg.vault)}: left as it is, because it was edited while this ran. Run it again")
            continue
        out(_shown(note.path, cfg.vault))
        if dry_run:
            for line in _diff(text, new):
                out(f"  {line}")
        else:
            _write(cfg, note.path, old, new, today)
        counts["converted"] += 1
    return counts
