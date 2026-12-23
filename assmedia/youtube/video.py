"""Downloading one YouTube video with yt-dlp: what every YouTube feature shares.

YouTube notes (notes.py) and an account's saved videos (download.py) both use it. A video goes to <raw>/YouTube/items/<video_id>/ as <video_id>.mp4 and <video_id>.info.json, yt-dlp's metadata with
the expiring stream URLs taken out, so a video pulled by one feature is never downloaded again by another.
Resolution: the native upload's, up to 4K, except a long music video (YouTube category Music, or the caller says
it's music, and 20 minutes or more), which is capped at 1080p. yt-dlp runs as `<python> -m yt_dlp`, without -I,
because it's installed in the user site-packages, which -I hides.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

from assmedia.core.config import Config

FOLDER = "YouTube"
MEDIA_EXTS = (".mp4", ".m4a", ".webm", ".mkv", ".opus", ".mp3")
_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com",
          "www.youtube-nocookie.com"}
_PATH_ID = re.compile(r"^/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})(?:[/?]|$)")

# Format selection: the best video up to the height cap (none: the native upload's resolution), in yt-dlp's
# default codec order (AV1, then VP9, then H.264), merged with AAC audio into mp4.
VIDEO_FORMAT = "bv*{h}+ba[ext=m4a]/bv*{h}+ba/b{h}"

# A long music video, a mix or a playlist over a still or looping picture, is capped: its picture matters less
# than its size. Measured 2026-11-15 on a 2.8-hour 4K mix: 14.2 GiB at 4K, 1.7 GiB at 1080p.
MUSIC_CATEGORY = "Music"         # YouTube's category, from yt-dlp's `categories`
LONG_MUSIC_SECONDS = 20 * 60
MUSIC_MAX_HEIGHT = 1080
MAX_HEIGHT = 2160                # everything else: native up to 4K, so a rare 8K upload doesn't come down at 8K
META_PRINT = "%(duration)s|%(categories)j"
PACE = ("-t", "sleep")           # yt-dlp's own preset: waits between requests and before each download

# Keys of yt-dlp's info JSON that hold signed stream URLs (they expire within hours and carry the requesting
# IP address) or bulk that nothing reads. Everything else, title, channel, description and chapters, stays.
DROP_INFO_KEYS = ("formats", "requested_formats", "requested_downloads", "requested_subtitles", "subtitles",
                  "automatic_captions", "thumbnails", "heatmap", "http_headers", "url", "manifest_url",
                  "fragments", "fragment_base_url", "storyboards")


@dataclass(frozen=True)
class Video:
    video_id: str
    url: str              # the link as its source gave it
    music_kind: bool = False  # the source says it's music (a note's `kind: music`)


@dataclass(frozen=True)
class Meta:
    duration: int | None  # seconds
    categories: tuple[str, ...]


@dataclass(frozen=True)
class Dirs:
    items: Path           # <raw>/YouTube/items
    crawl: Path           # <state>/YouTube/_crawl: yt-dlp's working folder


def dirs(cfg: Config) -> Dirs:
    return Dirs(items=cfg.raw / FOLDER / "items", crawl=cfg.state / FOLDER / "_crawl")


def video_id(url: object) -> str | None:
    """The 11-character id of a single YouTube video, or None for anything else (channels, playlists, other sites)."""
    if not isinstance(url, str):
        return None
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    candidate = None
    if host in ("youtu.be", "www.youtu.be"):
        candidate = parsed.path.strip("/").split("/")[0]
    elif host in _HOSTS:
        if parsed.path in ("/watch", "/watch/"):
            candidate = (parse_qs(parsed.query).get("v") or [None])[0]
        elif m := _PATH_ID.match(parsed.path):
            candidate = m.group(1)
    return candidate if candidate and _ID.match(candidate) else None


def media_file(item_dir: Path, vid: str) -> Path | None:
    """The finished media file for `vid`, ignoring yt-dlp's partial and metadata files."""
    for ext in MEDIA_EXTS:
        path = item_dir / f"{vid}{ext}"
        if path.is_file() and path.stat().st_size > 0:
            return path
    return None


def meta_command(python: str, video: Video, cookies: str | None = None) -> list[str]:
    """Prints the video's length and YouTube categories, downloading nothing."""
    cmd = [python, "-m", "yt_dlp", "--no-playlist", "--simulate", "--no-warnings", "--print", META_PRINT]
    if cookies:
        cmd += ["--cookies-from-browser", cookies]
    return cmd + ["--", video.url]


def parse_meta(text: str) -> Meta | None:
    """meta_command's output line, or None if it printed nothing usable."""
    line = next((ln for ln in reversed(text.strip().splitlines()) if "|" in ln), None)
    if line is None:
        return None
    duration, _, categories = line.partition("|")
    try:
        cats = json.loads(categories)
    except ValueError:
        cats = []
    return Meta(duration=int(float(duration)) if duration.replace(".", "", 1).isdigit() else None,
                categories=tuple(str(c) for c in cats) if isinstance(cats, list) else ())


def pick_height(video: Video, meta: Meta | None, override: int | None = None) -> tuple[int | None, str]:
    """The height cap for one video (None: native) and why, for the run's output."""
    if override:
        return override, f"capped at {override}p by --max-height"
    music = video.music_kind or (meta is not None and MUSIC_CATEGORY in meta.categories)
    seconds = meta.duration if meta else None
    length = f"{seconds // 60} min" if seconds is not None else "unknown length"
    if music and seconds is not None and seconds >= LONG_MUSIC_SECONDS:
        return MUSIC_MAX_HEIGHT, f"music, {length}: up to {MUSIC_MAX_HEIGHT}p"
    return MAX_HEIGHT, f"{'music' if music else 'not music'}, {length}: native, up to {MAX_HEIGHT}p"


def format_spec(max_height: int | None) -> str:
    return VIDEO_FORMAT.format(h=f"[height<={max_height}]" if max_height else "")


def ytdlp_command(python: str, video: Video, item_dir: Path, ffmpeg: Path, max_height: int | None = None,
                  cookies: str | None = None, probe: bool = False, write_info: bool = True,
                  pace: bool = False) -> list[str]:
    """The yt-dlp command for one video. `probe` only prints what would be downloaded; `pace` waits before it, for
    runs of many videos."""
    cmd = [python, "-m", "yt_dlp", "--no-playlist", "--ffmpeg-location", str(ffmpeg),
           "-f", format_spec(max_height), "--merge-output-format", "mp4"]
    if cookies:
        cmd += ["--cookies-from-browser", cookies]
    if probe:
        cmd += ["--simulate", "--print",
                "%(format_id)s|%(resolution)s|%(vcodec)s|%(acodec)s|%(filesize,filesize_approx)s|%(duration)s"]
    else:
        cmd += ["--newline", *(["--write-info-json", "--no-write-playlist-metafiles"] if write_info else []),
                *(PACE if pace else []), "-P", str(item_dir), "-o", "%(id)s.%(ext)s"]
    return cmd + ["--", video.url]


def scrub_info(info: dict) -> dict:
    """yt-dlp's info JSON without the keys in DROP_INFO_KEYS."""
    return {k: v for k, v in info.items() if k not in DROP_INFO_KEYS}


def scrub_info_file(path: Path) -> None:
    if path.is_file():
        info = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(scrub_info(info), ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                        newline="\n")


def player(media: Path) -> str:
    """The HTML player a page embeds for a downloaded file, linked as a file:/// URI."""
    tag = "audio" if media.suffix.lower() in (".m4a", ".opus", ".mp3") else "video"
    # The path as the config spells it, never resolve()d: that turns a mapped drive (V:) into its UNC path
    # (file://Server/Share/...), which differs from the X and Instagram links and which relink wouldn't match.
    return f'<{tag} controls preload="metadata" src="{media.absolute().as_uri()}"></{tag}>'


Runner = Callable[[list[str], Path], int]                 # output straight to the console; returns the exit code
Probe = Callable[[list[str], Path], tuple[int, str]]      # returns the exit code and what it printed


def _run(cmd: list[str], cwd: Path) -> int:
    return subprocess.run(cmd, cwd=cwd).returncode


def _capture(cmd: list[str], cwd: Path) -> tuple[int, str]:
    done = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    return done.returncode, done.stdout


def _print(line: str) -> None:
    print(line, flush=True)  # before yt-dlp's own output, which goes straight to the console


@dataclass(frozen=True)
class Fetched:
    media: Path | None    # the finished file; None after a dry run or a failure
    error: str | None     # why it failed; None otherwise


def fetch(video: Video, d: Dirs, ffmpeg: Path, *, dry_run: bool = False, max_height: int | None = None,
          cookies: str | None = None, python: str = sys.executable, run: Runner = _run, probe: Probe = _capture,
          out=_print, meta: Meta | None = None, write_info: bool = True, pace: bool = False) -> Fetched:
    """Download one video into <items>/<video_id>/, unless it's there already. A dry run prints the format yt-dlp
    would pick, with its size, and downloads nothing. `cookies` is the browser to sign in with, or None. `meta` is
    the video's length and categories when they're known already, and `write_info=False` leaves its info JSON alone."""
    item_dir = d.items / video.video_id
    have = media_file(item_dir, video.video_id)
    if have:
        out(f"  already downloaded as {have.name}")
    else:
        d.crawl.mkdir(parents=True, exist_ok=True)
        if meta is None:
            code, text = probe(meta_command(python, video, cookies), d.crawl)
            meta = parse_meta(text) if code == 0 else None
            if meta is None:
                return Fetched(None, f"yt-dlp couldn't read the video (exit {code})")
        height, why = pick_height(video, meta, max_height)
        out(f"  {why}")
        if dry_run:
            out("  would download: format|resolution|vcodec|acodec|bytes|seconds =")
            run(ytdlp_command(python, video, item_dir, ffmpeg, height, cookies, probe=True), d.crawl)
            return Fetched(None, None)
        item_dir.mkdir(parents=True, exist_ok=True)
        code = run(ytdlp_command(python, video, item_dir, ffmpeg, height, cookies, write_info=write_info, pace=pace),
                   d.crawl)
        have = media_file(item_dir, video.video_id)
        if code != 0 or have is None:
            return Fetched(None, f"yt-dlp exited {code}")
    if not dry_run and write_info:
        scrub_info_file(item_dir / f"{video.video_id}.info.json")
    return Fetched(have, None)
