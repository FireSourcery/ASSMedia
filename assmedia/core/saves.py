"""The pages stage for the platforms whose pages come from a template: Pinterest and YouTube.

A platform scans its downloads into `Save` objects. `cmd_pages` gives each one that has no page its page, rendered
from the platform's template (template.py), before any tagging: tagging.py fills in the rest later. A page is written
once. A later run changes only two things on it: a list the post has joined since is added to `lists`, and the
platform's `refresh` may change its text, such as adding the player of a video that has arrived.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

from . import fsread
from .config import Config
from .escape import escape_caption, quote_block
from .page import fit_name, safe_title
from .paths import Paths, page_index, taken_names, write_new
from .summary import summary
from .template import Rendered, Template, TemplateError, render
from .thumbs import ThumbError, make_thumb_file
from .yamlfm import dump, set_props, split, unreadable_lines

VIDEO_EXTS = (".mp4", ".webm", ".mkv", ".mov", ".m4v")
AUDIO_EXTS = (".m4a", ".opus", ".mp3")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp")
NO_TEXT = "*(no text)*"
_NAME = "\x1d"  # stands for the page's name until it's known; a scan's `tidy` takes it out of the data
_KIND_WORD = {"photo": "Photo", "video": "Video", "carousel": "Images", "text": "Post"}


@dataclass(frozen=True)
class Save:
    id: str
    native: dict                 # the platform's JSON, tidied (template.tidy): the template's variables
    title: str                   # the native title, "" when there's none
    text: str                    # the post's own text
    files: tuple[Path, ...]      # its images and videos, in order
    lists: tuple[str, ...]       # the board or the playlists it's in
    first_seen: date
    page_text: str = ""          # the linked page's own description
    picture: Path | None = None  # what the cover and the banner are made from; None: no picture yet
    embed: str = ""              # a line after the media, such as the YouTube embed
    kind: str | None = None      # `media`, when the files don't tell
    folder: str = ""             # the subfolder its new page goes in, "" for none

    @property
    def summary(self) -> str:
        """The one-line description its page gets."""
        return summary((self.text, self.page_text), self.title)


@dataclass(frozen=True)
class Platform:
    key: str                                                      # "pinterest": its command and config section
    template: Path                                                # the template shipped with the tool
    scan: Callable[[Config], tuple[list[Save], list[str]]]        # its saves, and the ids of incomplete ones
    noted: Callable[[Config], dict[str, Path]] = lambda cfg: {}   # ids that have a clipped note already
    refresh: Callable[[str, Save], str] | None = None             # an existing page's text, brought up to date
    extra_saves: Callable[[Config], list[Save]] = lambda cfg: []  # downloads behind notes `scan` leaves out, for tagging
    private: Callable[[Config], set[str]] = lambda cfg: set()     # ids whose text goes to a tagger only when asked


def media_kind(save: Save) -> str:
    if save.kind:
        return save.kind
    if len(save.files) != 1:
        return "carousel" if save.files else "text"
    return "video" if save.files[0].suffix.lower() in VIDEO_EXTS else "photo"


def _media_lines(save: Save, p: Paths) -> str:
    """A player per video and an inline image per photo, then the save's embed."""
    lines = []
    for path in save.files:
        url = f"{p.items_url}/{save.id}/{path.name}"
        kind = path.suffix.lower()
        tag = "video" if kind in VIDEO_EXTS else "audio" if kind in AUDIO_EXTS else None
        lines.append(f'<{tag} controls preload="metadata" src="{url}"></{tag}>' if tag else f"![]({url})")
    return "\n\n".join(lines + ([save.embed] if save.embed else []))


def _pictures(save: Save, p: Paths, make: bool) -> tuple[str, str]:
    """The cover's and the banner's file:/// links; ThumbError when one can't be made. The cover is a 360-pixel
    thumbnail. The banner is the picture itself, or a full-size frame of a video."""
    if save.picture is None:
        return "", ""
    video = save.picture.suffix.lower() in VIDEO_EXTS
    if make:
        make_thumb_file(save.picture, p.thumbs_dir / f"{save.id}.jpg", p.ffmpeg, save.id)
        if video:
            make_thumb_file(save.picture, p.thumbs_dir / f"{save.id}.banner.jpg", p.ffmpeg, save.id, width=None)
    return (f"{p.thumbs_url}/{save.id}.jpg",
            f"{p.thumbs_url}/{save.id}.banner.jpg" if video else f"{p.items_url}/{save.id}/{save.picture.name}")


def tool_values(save: Save, p: Paths, today: date, pictures: tuple[str, str] | None = None) -> dict:
    """The template's `tool` variables. `pictures` are the cover and banner links; made here when left out."""
    cover, banner = _pictures(save, p, make=True) if pictures is None else pictures
    text = save.text.strip("\n")
    return {"media": media_kind(save), "lists": list(save.lists), "first_seen": save.first_seen.isoformat(),
            "today": today.isoformat(), "cover": cover, "banner": banner, "media_lines": _media_lines(save, p),
            "text": quote_block(escape_caption(text)) if text.strip() else NO_TEXT, "summary": save.summary}


def _named(rendered: Rendered, name: str) -> Rendered:
    """`rendered` with the page's name wherever the template asked for it."""
    def fill(value):
        if isinstance(value, str):
            return value.replace(_NAME, name)
        return [fill(v) for v in value] if isinstance(value, list) else value
    return Rendered(name, [(key, fill(value)) for key, value in rendered.props], fill(rendered.body))


def render_saves(saves: list[Save], p: Paths, t: Template, knap: Path, today: date, *, make_pictures: bool = True,
                 failed: Callable[[str], None] = lambda message: None) -> list[Rendered]:
    """Each save through the template, with the name still to be made unique. A thumbnail that can't be made leaves
    the cover and the banner empty and goes to `failed`."""
    records = []
    for save in saves:
        try:
            pictures = _pictures(save, p, make_pictures)
        except ThumbError as exc:
            failed(str(exc))
            pictures = ("", "")
        records.append({**save.native, "tool": tool_values(save, p, today, pictures), "noteName": _NAME})
    pages = render(t, records, knap, p.build / "pages")
    if any(dict(page.props).get("source_id") != save.id for save, page in zip(saves, pages)):
        raise TemplateError("the template must write the property source_id, as text, from the post's id: that's how "
                            "a page is found again")
    return pages


def _updated(text: str, save: Save, refresh) -> str:
    """An existing page's text with the lists it has joined since, and whatever `refresh` adds."""
    meta = split(text)[0]
    if "lists" in meta:
        have = meta["lists"] if isinstance(meta["lists"], list) else [meta["lists"]] if meta["lists"] else []
        joined = [name for name in save.lists if name not in have]
        if joined:
            text = set_props(text, {"lists": [*have, *joined]})
    return refresh(text, save) if refresh else text


def _update_pages(found: list[tuple[Path, Save]], refresh, dry_run: bool, out) -> int:
    changed = 0
    for (page, save), text in zip(found, fsread.read_all([page for page, _ in found])):
        text = text.removeprefix("\ufeff")
        if _updated(text, save, refresh) == text:
            continue
        exact = page.read_bytes().decode("utf-8")  # as it is on disk, line endings included
        if bad := unreadable_lines(exact):
            out(f"  {page.stem}: left as it is, because a property can't be read safely: {bad[0].strip()}")
            continue
        if not dry_run:
            mark = "\ufeff" if exact.startswith("\ufeff") else ""
            page.write_bytes((mark + _updated(exact.removeprefix(mark), save, refresh)).encode("utf-8"))
        changed += 1
    return changed


def cmd_pages(p: Paths, saves: list[Save], t: Template, knap: Path, today: date, *, noted: dict[str, Path],
              refresh: Callable[[str, Save], str] | None = None, limit: int | None = None, dry_run: bool = False,
              out: Callable[[str], None] = print) -> dict[str, int]:
    """A page for each save that has none, up to `limit`; existing pages are only brought up to date. A dry run
    prints every new page's name, and the first page in full."""
    index = page_index(p.pages, "source_id", recursive=True)
    existing = [(index[s.id], s) for s in saves if s.id in index]
    todo = [s for s in saves if s.id not in index and s.id not in noted][:limit]
    counts = {"created": 0, "skipped": len(existing), "updated": _update_pages(existing, refresh, dry_run, out),
              "noted": sum(s.id in noted and s.id not in index for s in saves), "thumb_failed": 0}

    def failed(message: str) -> None:
        counts["thumb_failed"] += 1
        out(f"  {message}")

    pages = render_saves(todo, p, t, knap, today, make_pictures=not dry_run, failed=failed)
    taken = taken_names(p) if todo else set()
    for save, page in zip(todo, pages):
        title = dict(page.props).get("title") or save.title
        name = fit_name(page.name.replace(_NAME, ""), str(title), _KIND_WORD[media_kind(save)])
        if name.lower() in taken:
            name = f"{name} - {save.id}"
        taken.add(name.lower())
        page = _named(page, name)
        folder = safe_title(save.folder)
        text = dump(page.props) + "\n" + page.body + "\n"
        if dry_run:
            out(f"  {folder}/{name}" if folder else f"  {name}")
            if not counts["created"]:
                out(text)
        else:
            write_new(p.pages / folder / f"{name}.md", text)
        counts["created"] += 1
    return counts
