"""`download`, which you run: the videos in your account's lists, in two passes.

  1. metadata: each list in [youtube] lists is read, then the details and the thumbnail of every video in it that has
     none yet. Fast, and enough for the pages.
  2. media: each of those videos, by video.py's resolution rule. Slow and large.

Which videos a list holds, and the day each was first seen there, is kept in <raw>/YouTube/lists/<list id>.json,
because YouTube doesn't say when a video was added. A video that leaves a list stays recorded. Only lists still in
the config get their videos downloaded.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from assmedia.core.config import Config

from .video import (DROP_INFO_KEYS, FOLDER, PACE, Meta, Probe, Runner, Video, _capture, _print, _run, dirs, fetch, media_file,
                    scrub_info_file, video_id)

PLAYLISTS = "playlists"                           # every playlist on the account's playlists page
LIST_URLS = {PLAYLISTS: "https://www.youtube.com/feed/playlists", "watch-later": ":ytwatchlater", "liked": ":ytfav"}
LIST_IDS = {"watch-later": "WL", "liked": "LL"}  # YouTube's own ids for the two
WATCH_URL = "https://www.youtube.com/watch?v={}"
PLAYLIST_URL = "https://www.youtube.com/playlist?list={}"
GONE = (None, "", "[Private video]", "[Deleted video]")  # the titles of videos that can't be watched; mostly none
LIVE = ("is_live", "is_upcoming")                # not over yet: downloading would record it, or wait for it


def lists_dir(cfg: Config) -> Path:
    return cfg.raw / FOLDER / "lists"


def list_id(entry: str) -> str:
    """The playlist id of one `lists` entry."""
    return LIST_IDS.get(entry) or parse_qs(urlparse(entry).query)["list"][0]


def record_list(folder: Path, key: str, listing: dict, today: date) -> int:
    """Add the videos in `listing`, yt-dlp's flat playlist, to the list's record; returns how many are private or
    deleted. A video recorded before keeps its day."""
    path = folder / f"{key}.json"
    videos = json.loads(path.read_text(encoding="utf-8"))["videos"] if path.is_file() else {}
    gone = 0
    for entry in listing.get("entries") or []:
        entry = entry or {}
        vid = video_id(WATCH_URL.format(entry.get("id")))
        if vid and entry.get("title") in GONE:
            gone += 1
        elif vid:
            videos.setdefault(vid, today.isoformat())
    record = {"id": key, "title": listing.get("title") or key, "url": listing.get("webpage_url"), "videos": videos}
    folder.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")  # replaced in one go, so a stopped run can't leave half a record
    part.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)
    return gone


def read_lists(folder: Path, only: list[str] | None = None) -> dict[str, tuple[tuple[str, ...], date]]:
    """Each recorded video: the titles of the lists it's in, and the first day it was seen in one. `only` limits it to
    those list ids, in that order."""
    found: dict[str, tuple[tuple[str, ...], date]] = {}
    paths = sorted(folder.glob("*.json")) if only is None else [folder / f"{key}.json" for key in only]
    for path in paths:
        if not path.is_file():
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        for vid, day in record["videos"].items():
            titles, first = found.get(vid, ((), date.max))
            found[vid] = (tuple(dict.fromkeys((*titles, record["title"]))), min(first, date.fromisoformat(day)))
    return found


def read_info(items: Path, vid: str) -> dict | None:
    """The video's metadata, or None when it hasn't been downloaded or can't be read."""
    try:
        info = json.loads((items / vid / f"{vid}.info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) else None


def list_command(python: str, entry: str, cookies: str | None) -> list[str]:
    """Prints a list's videos as JSON, without opening any of them."""
    return [python, "-m", "yt_dlp", "--flat-playlist", "-J", *(["--cookies-from-browser", cookies] if cookies else []),
            "--", LIST_URLS.get(entry, entry)]


def metadata_command(python: str, batch: Path, items: Path, ffmpeg: Path, cookies: str | None) -> list[str]:
    """Writes the info JSON and the thumbnail of every video in the batch file, and downloads none of them."""
    return [python, "-m", "yt_dlp", "--no-playlist", "--skip-download", "--write-info-json",
            "--no-write-playlist-metafiles", "--write-thumbnail", "--convert-thumbnails", "jpg", "--ffmpeg-location",
            str(ffmpeg), *PACE, *(["--cookies-from-browser", cookies] if cookies else []), "-P", str(items),
            "-o", "%(id)s/%(id)s.%(ext)s", "-a", str(batch)]


def _playlists_file(cfg: Config) -> Path:
    """The ids of the account's playlists, as its playlists page last gave them."""
    return dirs(cfg).crawl / "playlists.json"


def _account_playlists(cfg: Config) -> list[str]:
    path = _playlists_file(cfg)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def wanted_lists(cfg: Config) -> list[str]:
    """The ids of the lists the config asks for, in its order, `playlists` standing for each one read last."""
    ids = [key for entry in cfg.youtube.lists
           for key in (_account_playlists(cfg) if entry == PLAYLISTS else [list_id(entry)])]
    return list(dict.fromkeys(ids))


def _read_listing(python: str, entry: str, cookies: str | None, probe: Probe, crawl: Path) -> dict:
    code, text = probe(list_command(python, entry, cookies), crawl)
    listing = json.loads(text) if code == 0 else None
    if not isinstance(listing, dict):
        raise ValueError(f"exit {code}")
    return listing


def _read_all_lists(cfg: Config, python: str, probe: Probe, today: date, out) -> tuple[int, int]:
    """Read and record every configured list; returns how many failed, and how many videos are private or deleted.
    `playlists` is read as the page that names them, without Watch Later and Liked, which have names of their own."""
    crawl = dirs(cfg).crawl
    failed = gone = 0
    if PLAYLISTS in cfg.youtube.lists:
        try:
            page = _read_listing(python, PLAYLISTS, cfg.cookies, probe, crawl)
            ids = [str(e["id"]) for e in page.get("entries") or [] if e and e.get("id")]
            ids = [key for key in ids if key not in LIST_IDS.values() and re.fullmatch(r"[\w-]+", key)]
            _playlists_file(cfg).write_text(json.dumps(ids, indent=1) + "\n", encoding="utf-8", newline="\n")
            out(f"playlists: {len(ids)}")
        except ValueError as exc:
            out(f"playlists: the page couldn't be read ({exc}); going on with the ones known already")
            failed += 1
    names = {list_id(entry): entry for entry in cfg.youtube.lists if entry != PLAYLISTS}
    for key in wanted_lists(cfg):
        entry = names.get(key, PLAYLIST_URL.format(key))
        try:
            gone += record_list(lists_dir(cfg), key, _read_listing(python, entry, cfg.cookies, probe, crawl), today)
        except (ValueError, KeyError) as exc:
            out(f"{entry}: the list couldn't be read ({exc}); what was recorded before stays")
            failed += 1
    return failed, gone


def _scrub_leftovers(items: Path, videos: list[str]) -> None:
    """Take the signed stream URLs out of info files that an earlier run left whole, because its window was closed."""
    for vid in videos:
        if any(key in DROP_INFO_KEYS for key in read_info(items, vid) or {}):
            scrub_info_file(items / vid / f"{vid}.info.json")


def cmd_download(cfg: Config, *, metadata: bool, media: bool, today: date, python: str = sys.executable,
                 run: Runner = _run, probe: Probe = _capture, out=_print) -> int:
    """The passes asked for, then a summary; returns 1 when a list or a video failed."""
    d = dirs(cfg)
    d.crawl.mkdir(parents=True, exist_ok=True)
    lists_failed = gone = new = 0
    if metadata:
        lists_failed, gone = _read_all_lists(cfg, python, probe, today, out)
    _scrub_leftovers(d.items, list(read_lists(lists_dir(cfg))))
    videos = list(read_lists(lists_dir(cfg), wanted_lists(cfg)))
    if metadata:
        missing = [v for v in videos if (read_info(d.items, v) or {"live_status": LIVE[0]}).get("live_status") in LIVE]
        if missing:
            batch = d.crawl / "metadata.txt"
            batch.write_text("".join(WATCH_URL.format(v) + "\n" for v in missing), encoding="utf-8", newline="\n")
            d.items.mkdir(parents=True, exist_ok=True)
            out(f"reading the details of {len(missing)} videos")
            run(metadata_command(python, batch, d.items, cfg.ffmpeg, cfg.cookies), d.crawl)
            for vid in missing:
                scrub_info_file(d.items / vid / f"{vid}.info.json")
                new += read_info(d.items, vid) is not None
    downloaded = failed = unread = 0
    if media:
        out(f"{sum(media_file(d.items / v, v) is None for v in videos)} videos to download")
    for vid in videos:
        info = read_info(d.items, vid)
        if info is None:
            unread += 1
            continue
        if not media or info.get("live_status") in LIVE or media_file(d.items / vid, vid):
            continue
        out(f"{info.get('title') or vid}  [{vid}]")
        length = info.get("duration")
        got = fetch(Video(video_id=vid, url=WATCH_URL.format(vid)), d, cfg.ffmpeg, cookies=cfg.cookies, python=python,
                    run=run, probe=probe, out=out, write_info=False, pace=True,
                    meta=Meta(duration=int(length) if length else None, categories=tuple(info.get("categories") or ())))
        if got.error:
            out(f"  failed: {got.error}")
        downloaded += got.error is None
        failed += got.error is not None
    out(f"done: new {new}, private or deleted {gone}, no metadata {unread}, downloaded {downloaded}, failed {failed}")
    return 1 if lists_failed or failed else 0
