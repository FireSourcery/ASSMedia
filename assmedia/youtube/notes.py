"""YouTube notes: each note that links a YouTube video gets the video downloaded and a player embedded.

    py -I <project>\\youtube_notes.py [--config <toml>] [--dry-run] [--only <id or note name>] [--max-height N]
                                     [--cookies]

The notes are the ones in each [youtube-notes] `notes` folder, or any of its subfolders except hidden ones, whose
`source_url` or `source` is a single YouTube video, such as the Web Clipper's captures. Each one gets, in this order:
  1. its video, downloaded by video.fetch into <raw>/YouTube/items/<video_id>/
  2. a player first in its body, right after the frontmatter and before its YouTube embed, linking that file as a
     file:/// URI, like the X and Instagram pages. A player an earlier version put under the embed moves up
  3. the properties `type: source` and `source_id`, where missing (`video_id`, its earlier name, counts)
  4. with [youtube-notes] `pages` set, a move into that folder, keeping its file name, unless it's anywhere in that
     folder already. Without it, the note stays where it is, subfolder and all
A failed download leaves the note as it was. A note already in the pages folder is never overwritten. A note that
already has its player and properties isn't written again.

The notes come first here: the user made them, and the tool only adds the video. An account's saved videos, where
the tool makes the pages itself, are a separate feature (saves.py); the two share video.py.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from assmedia.core import yamlfm
from assmedia.core.config import Config

from .video import (MAX_HEIGHT, MEDIA_EXTS, MUSIC_MAX_HEIGHT, Probe, Runner, Video, _capture, _print, _run, dirs,
                    fetch, player, video_id)


@dataclass(frozen=True)
class Note:
    path: Path            # the note, in one of the notes folders
    video: Video          # the video its `source` links
    title: str


def _notes_in(folder: Path) -> list[Path]:
    """Every note in `folder` and its subfolders, by path, leaving out hidden folders (.obsidian, .trash ...)."""
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*.md")
                  if not any(part.startswith(".") for part in p.relative_to(folder).parts[:-1]))


def video_notes(folders: list[Path]) -> list[tuple[Path, dict, str | None, str]]:
    """Every note in the folders and their subfolders that names a YouTube video, folder by folder, by path: its path,
    its properties, the link, and the video id. The link is None when only an id property names the video."""
    found, seen = [], set()
    for path in (path for folder in folders for path in _notes_in(folder)):
        if path in seen:
            continue
        seen.add(path)
        props = yamlfm.split(path.read_text(encoding="utf-8-sig"))[0]
        url = next((u for u in (props.get("source_url"), props.get("source")) if video_id(u)), None)
        vid = video_id(url) or props.get("source_id") or props.get("video_id")
        if vid:
            found.append((path, props, url, str(vid)))
    return found


def find_notes(folders: list[Path]) -> list[Note]:
    """Every note in the folders and their subfolders whose `source_url` or `source` is a YouTube video, folder by
    folder, by path. A note that two overlapping folders both hold is found once."""
    return [Note(path=path, title=str(props.get("title") or path.stem),
                 video=Video(video_id=vid, url=url.strip(),
                             music_kind=str(props.get("kind") or "").strip().lower() == "music"))
            for path, props, url, vid in video_notes(folders) if url]


def sibling_media(note: Path) -> Path | None:
    """A media file saved by hand beside the note, with the same name."""
    return next((p for ext in MEDIA_EXTS if (p := note.with_suffix(ext)).is_file()), None)


def _newline(text: str) -> str:
    """How the note's first line ends. Text pasted into the body may end its lines another way."""
    return "\r\n" if text.partition("\n")[0].endswith("\r") else "\n"


def _frontmatter_end(lines: list[str]) -> int | None:
    """Index of the closing `---` line, or None when the note has no frontmatter."""
    if not lines or lines[0].strip() != "---":
        return None
    return next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)


def has_player(text: str, vid: str) -> bool:
    """The note already plays this video's file, wherever the file sits (a relinked player counts)."""
    return re.search(rf'<(?:video|audio)\b[^>]*\bsrc="[^"]*/{re.escape(vid)}\.[A-Za-z0-9]+"', text) is not None


def _body_start(lines: list[str]) -> int:
    """Index of the body's first line: right after the frontmatter, or 0 when there's none."""
    end = _frontmatter_end(lines)
    return 0 if end is None else end + 1


def _insert_first(lines: list[str], line: str) -> list[str]:
    """`line` as the body's first paragraph, before the YouTube embed and everything else."""
    at = _body_start(lines)
    while at < len(lines) - 1 and not lines[at].strip():  # blank lines after the frontmatter collapse into one
        del lines[at]
    lines[at:at] = [line, ""] if at < len(lines) and lines[at].strip() else [line]
    return lines


def add_player(text: str, html: str) -> str:
    """Put `html` first in the note's body, as its own paragraph right after the frontmatter."""
    if html in text:
        return text
    nl = _newline(text)
    return nl.join(_insert_first(text.split(nl), html))


def _own_player(vid: str) -> re.Pattern:
    """A player line as this tool writes it (see video.player), wherever its file sits."""
    return re.compile(rf'<(video|audio) controls preload="metadata" src="[^"]*/{re.escape(vid)}\.[A-Za-z0-9]+">'
                      rf'</\1>')


def place_player(text: str, vid: str, html: str) -> str:
    """The note's player first in its body. The tool's own player line elsewhere, where an earlier version put it
    (under the YouTube embed), moves up with its link as it is. A player made some other way stays where it is,
    and the note gets no second one."""
    nl = _newline(text)
    lines = text.split(nl)
    start = _body_start(lines)
    own = _own_player(vid)
    at = next((i for i in range(start, len(lines)) if own.fullmatch(lines[i].strip())), None)
    if at is None:
        return text if has_player(text, vid) else add_player(text, html)
    first = next((i for i in range(start, len(lines)) if lines[i].strip()), None)
    if at == first:
        return text
    line = lines.pop(at).strip()
    if 0 < at <= len(lines) and not lines[at - 1].strip() and (at == len(lines) or not lines[at].strip()):
        del lines[at - 1]  # the blank line the player sat behind
    return nl.join(_insert_first(lines, line))


def add_properties(text: str, props: list[tuple[str, object]]) -> str:
    """Add each property the frontmatter doesn't have yet, before its closing `---`; existing values stay."""
    nl = _newline(text)
    lines = text.split(nl)
    end = _frontmatter_end(lines)
    present = yamlfm.split(text)[0]
    rows = [row for key, value in props if key not in present
            for row in yamlfm.dump([(key, value)]).splitlines()[1:-1]]
    if not rows:
        return text
    if end is None:
        return nl.join(["---", *rows, "---", *lines])
    lines[end:end] = rows
    return nl.join(lines)


def embedded(text: str, vid: str, media: Path) -> str:
    """The note's text with its properties and its player, each added only where missing. `video_id` is what earlier
    versions wrote for `source_id`, so a note that has it needs no other."""
    ids = [] if "video_id" in yamlfm.split(text)[0] else [("source_id", vid)]
    text = add_properties(text, [("type", "source"), *ids])
    return place_player(text, vid, player(media))


def _shown(path: Path, vault: Path) -> str:
    """The note as the run's output names it: its path in the vault, so notes in subfolders can be told apart."""
    try:
        return path.relative_to(vault).as_posix()
    except ValueError:
        return str(path)


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8-sig")


def _write(path: Path, text: str, mode: str = "w") -> None:
    with path.open(mode, encoding="utf-8", newline="") as fp:
        fp.write(text)


def process(cfg: Config, *, dry_run: bool = False, only: str | None = None, max_height: int | None = None,
            cookies: bool = False, python: str = sys.executable, run: Runner = _run, probe: Probe = _capture,
            out=_print) -> int:
    """Download and embed the video of every YouTube note; returns 0, or 1 if any note failed or was skipped."""
    settings = cfg.youtube_notes
    if settings is None:
        out("[youtube-notes] isn't set up in the config")
        return 2
    pages = cfg.in_vault(settings.pages) if settings.pages else None
    notes = [n for n in find_notes([cfg.in_vault(f) for f in settings.notes])
             if only in (None, n.video.video_id, n.path.stem)]
    if not notes:
        out("no YouTube notes to process" + (f" matching {only!r}" if only else ""))
        return 0
    d = dirs(cfg)
    browser = cfg.cookies if cookies else None
    counts = {"embedded": 0, "moved": 0, "up to date": 0, "would change": 0}
    failed = 0
    for note in notes:
        stays = pages is None or pages in note.path.parents  # a note anywhere under `pages` is filed already
        dest = None if stays else pages / note.path.name
        out(f"{_shown(note.path, cfg.vault)}  [{note.video.video_id}]")
        if (beside := sibling_media(note.path)) is not None:
            out(f"  note: {beside.name} sits beside the note; it's left where it is")
        if dest is not None and dest.exists():
            out(f"  skipped: {dest} already exists")
            failed += 1
            continue
        got = fetch(note.video, d, cfg.ffmpeg, dry_run=dry_run, max_height=max_height, cookies=browser,
                    python=python, run=run, probe=probe, out=out)
        if got.error:
            out(f"  failed: {got.error}; the note stays as it was")
            failed += 1
            continue
        text = _read(note.path)
        new = embedded(text, note.video.video_id, got.media) if got.media else None
        if dry_run:
            if dest is not None:
                out(f"  would move to {dest}")
            elif new == text:
                out("  up to date")
                counts["up to date"] += 1
                continue
            else:
                out("  would embed the player in place")
            counts["would change"] += 1
            continue
        if dest is not None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            _write(dest, new, mode="x")
            note.path.unlink()
            out(f"  moved: {got.media} -> {dest}")
            counts["moved"] += 1
        elif new != text:
            _write(note.path, new)
            out(f"  embedded: {got.media}")
            counts["embedded"] += 1
        else:
            out("  up to date")
            counts["up to date"] += 1
    done = (f"would change {counts['would change']}" if dry_run
            else f"embedded {counts['embedded']}, moved {counts['moved']}")
    out(f"done: {done}, up to date {counts['up to date']}, failed or skipped {failed}")
    return 1 if failed else 0


def main(argv: list[str], config: Config) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="youtube_notes.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="show what would happen; download and write nothing")
    parser.add_argument("--only", help="one note: its video id or its note name")
    parser.add_argument("--max-height", type=int,
                        help="cap every video at this height, e.g. 1440, in place of the rule: long music "
                             f"{MUSIC_MAX_HEIGHT}p, everything else native up to {MAX_HEIGHT}p")
    parser.add_argument("--cookies", action="store_true",
                        help="sign in with the browser in [gallery-dl] cookies (age-restricted or private videos)")
    args = parser.parse_args(argv)
    return process(config, dry_run=args.dry_run, only=args.only, max_height=args.max_height, cookies=args.cookies)
