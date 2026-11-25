"""YouTube clippings: download each clipped video with yt-dlp, then move its clipping into the wiki.

    py -I <project>\\youtube_clips.py [--config <toml>] [--dry-run] [--only <id or note name>] [--max-height N]
                                     [--cookies]

A note in <vault>/Clippings/ whose `source` is a YouTube video gets, in this order:
  1. its video in <raw>/YouTube/items/<video_id>/: <video_id>.mp4 and <video_id>.info.json, yt-dlp's metadata
     with the expiring stream URLs taken out. Resolution: the native upload's, except a long music video
     (YouTube category Music, or the note's `kind: music`, and 20 minutes or more), which is capped at 1080p
  2. a player under the YouTube embed, pointing at that file as a file:/// URI, like the X and Instagram pages
  3. the properties `type: source` and `video_id`, where missing
  4. a move to <vault>/wiki/sources/YouTube/, keeping its file name
Then one line goes to <vault>/wiki/log.md. A failed download leaves the note where it was; a page that already
exists in wiki/sources/YouTube/ is never overwritten. yt-dlp runs as `<python> -m yt_dlp`, without -I, because
it's installed in the user site-packages, which -I hides.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse

from assmedia.core import yamlfm
from assmedia.core.config import Config

FOLDER = "YouTube"
MEDIA_EXTS = (".mp4", ".m4a", ".webm", ".mkv", ".opus", ".mp3")
_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com",
          "www.youtube-nocookie.com"}
_PATH_ID = re.compile(r"^/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})(?:[/?]|$)")
_EMBED = re.compile(r"^!\[[^\]]*\]\((https?://[^)\s]*(?:youtube\.com|youtu\.be)[^)\s]*)\)\s*$")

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

# Keys of yt-dlp's info JSON that hold signed stream URLs (they expire within hours and carry the requesting
# IP address) or bulk that nothing reads. Everything else, title, channel, description and chapters, stays.
DROP_INFO_KEYS = ("formats", "requested_formats", "requested_downloads", "requested_subtitles", "subtitles",
                  "automatic_captions", "thumbnails", "heatmap", "http_headers", "url", "manifest_url",
                  "fragments", "fragment_base_url", "storyboards")


@dataclass(frozen=True)
class Clip:
    note: Path            # the clipping, in Clippings/
    video_id: str
    url: str              # the clipping's `source`
    title: str
    music_kind: bool      # the note says `kind: music`


@dataclass(frozen=True)
class Meta:
    duration: int | None  # seconds
    categories: tuple[str, ...]


@dataclass(frozen=True)
class Dirs:
    clippings: Path
    items: Path           # <raw>/YouTube/items
    pages: Path           # <vault>/wiki/sources/YouTube
    crawl: Path           # <state>/YouTube/_crawl: yt-dlp's working folder
    log_md: Path


def dirs(cfg: Config) -> Dirs:
    return Dirs(clippings=cfg.vault / "Clippings", items=cfg.raw / FOLDER / "items",
                pages=cfg.vault / "wiki" / "sources" / FOLDER, crawl=cfg.state / FOLDER / "_crawl",
                log_md=cfg.vault / "wiki" / "log.md")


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


def find_clips(clippings: Path) -> list[Clip]:
    """Every note directly in Clippings/ whose `source` is a YouTube video, by file name."""
    found = []
    for note in sorted(clippings.glob("*.md")) if clippings.is_dir() else ():
        props = yamlfm.split(note.read_text(encoding="utf-8-sig"))[0]
        vid = video_id(props.get("source"))
        if vid:
            kind = str(props.get("kind") or "").strip().lower()
            found.append(Clip(note=note, video_id=vid, url=str(props["source"]).strip(),
                              title=str(props.get("title") or note.stem), music_kind=kind == "music"))
    return found


def media_file(item_dir: Path, vid: str) -> Path | None:
    """The finished media file for `vid`, ignoring yt-dlp's partial and metadata files."""
    for ext in MEDIA_EXTS:
        path = item_dir / f"{vid}{ext}"
        if path.is_file() and path.stat().st_size > 0:
            return path
    return None


def sibling_media(note: Path) -> Path | None:
    """A media file saved by hand beside the clipping, with the same name."""
    return next((p for ext in MEDIA_EXTS if (p := note.with_suffix(ext)).is_file()), None)


def meta_command(python: str, clip: Clip, cookies: str | None = None) -> list[str]:
    """Prints the video's length and YouTube categories, downloading nothing."""
    cmd = [python, "-m", "yt_dlp", "--no-playlist", "--simulate", "--no-warnings", "--print", META_PRINT]
    if cookies:
        cmd += ["--cookies-from-browser", cookies]
    return cmd + ["--", clip.url]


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


def pick_height(clip: Clip, meta: Meta | None, override: int | None = None) -> tuple[int | None, str]:
    """The height cap for one clip (None: native) and why, for the run's output."""
    if override:
        return override, f"capped at {override}p by --max-height"
    music = clip.music_kind or (meta is not None and MUSIC_CATEGORY in meta.categories)
    seconds = meta.duration if meta else None
    length = f"{seconds // 60} min" if seconds is not None else "unknown length"
    if music and seconds is not None and seconds >= LONG_MUSIC_SECONDS:
        return MUSIC_MAX_HEIGHT, f"music, {length}: up to {MUSIC_MAX_HEIGHT}p"
    return MAX_HEIGHT, f"{'music' if music else 'not music'}, {length}: native, up to {MAX_HEIGHT}p"


def format_spec(max_height: int | None) -> str:
    return VIDEO_FORMAT.format(h=f"[height<={max_height}]" if max_height else "")


def ytdlp_command(python: str, clip: Clip, item_dir: Path, ffmpeg: Path, max_height: int | None = None,
                  cookies: str | None = None, probe: bool = False) -> list[str]:
    """The yt-dlp command for one clip. `probe` only prints what would be downloaded."""
    cmd = [python, "-m", "yt_dlp", "--no-playlist", "--ffmpeg-location", str(ffmpeg),
           "-f", format_spec(max_height), "--merge-output-format", "mp4"]
    if cookies:
        cmd += ["--cookies-from-browser", cookies]
    if probe:
        cmd += ["--simulate", "--print",
                "%(format_id)s|%(resolution)s|%(vcodec)s|%(acodec)s|%(filesize,filesize_approx)s|%(duration)s"]
    else:
        cmd += ["--newline", "--write-info-json", "--no-write-playlist-metafiles",
                "-P", str(item_dir), "-o", "%(id)s.%(ext)s"]
    return cmd + ["--", clip.url]


def scrub_info(info: dict) -> dict:
    """yt-dlp's info JSON without the keys in DROP_INFO_KEYS."""
    return {k: v for k, v in info.items() if k not in DROP_INFO_KEYS}


def scrub_info_file(path: Path) -> None:
    if path.is_file():
        info = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(scrub_info(info), ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                        newline="\n")


def player(media: Path) -> str:
    tag = "audio" if media.suffix.lower() in (".m4a", ".opus", ".mp3") else "video"
    # The path as the config spells it, never resolve()d: that turns a mapped drive (V:) into its UNC path
    # (file://Server/Share/...), which differs from the X and Instagram links and which relink wouldn't match.
    return f'<{tag} controls preload="metadata" src="{media.absolute().as_uri()}"></{tag}>'


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _frontmatter_end(lines: list[str]) -> int | None:
    """Index of the closing `---` line, or None when the note has no frontmatter."""
    if not lines or lines[0].strip() != "---":
        return None
    return next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)


def add_player(text: str, html: str) -> str:
    """Put `html` on its own paragraph under the clipping's YouTube embed (or at the top of the body)."""
    if html in text:
        return text
    nl = _newline(text)
    lines = text.split(nl)
    at = next((i + 1 for i, line in enumerate(lines) if _EMBED.match(line)), None)
    if at is None:
        end = _frontmatter_end(lines)
        at = 0 if end is None else end + 1
    block = [html]
    if at > 0 and lines[at - 1].strip():
        block.insert(0, "")
    if at < len(lines) and lines[at].strip():
        block.append("")
    lines[at:at] = block
    return nl.join(lines)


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


def file_page(clip: Clip, media: Path, pages: Path) -> Path:
    """Write the clipping, with its player and properties, into `pages`, then remove it from Clippings/."""
    text = clip.note.read_bytes().decode("utf-8-sig")
    text = add_properties(text, [("type", "source"), ("video_id", clip.video_id)])
    text = add_player(text, player(media))
    dest = pages / clip.note.name
    pages.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf-8", newline="") as fp:
        fp.write(text)
    clip.note.unlink()
    return dest


def log_line(log_md: Path, pages: list[Path], today: date) -> None:
    if not pages:
        return
    links = ", ".join(f"[[{p.stem}]]" for p in pages)
    noun = "clipping" if len(pages) == 1 else "clippings"
    line = (f"- {today.isoformat()} — YouTube: {len(pages)} {noun} downloaded to raw/YouTube/items and moved to "
            f"wiki/sources/YouTube — {links}\n")
    old = log_md.read_text(encoding="utf-8") if log_md.exists() else ""
    with log_md.open("a", encoding="utf-8", newline="\n") as fp:
        fp.write(("" if not old or old.endswith("\n") else "\n") + line)


Runner = Callable[[list[str], Path], int]                 # output straight to the console; returns the exit code
Probe = Callable[[list[str], Path], tuple[int, str]]      # returns the exit code and what it printed


def _run(cmd: list[str], cwd: Path) -> int:
    return subprocess.run(cmd, cwd=cwd).returncode


def _capture(cmd: list[str], cwd: Path) -> tuple[int, str]:
    done = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    return done.returncode, done.stdout


def _print(line: str) -> None:
    print(line, flush=True)  # before yt-dlp's own output, which goes straight to the console


def process(cfg: Config, *, dry_run: bool = False, only: str | None = None, max_height: int | None = None,
            cookies: bool = False, python: str = sys.executable, run: Runner = _run, probe: Probe = _capture,
            today: date | None = None, out=_print) -> int:
    """Download and file every YouTube clipping; returns 0, or 1 if any clip failed."""
    d = dirs(cfg)
    clips = [c for c in find_clips(d.clippings) if only in (None, c.video_id, c.note.stem)]
    if not clips:
        out("no YouTube clippings to process" + (f" matching {only!r}" if only else ""))
        return 0
    d.crawl.mkdir(parents=True, exist_ok=True)
    filed, failed = [], 0
    for clip in clips:
        item_dir = d.items / clip.video_id
        have = media_file(item_dir, clip.video_id)
        dest = d.pages / clip.note.name
        out(f"{clip.note.name}  [{clip.video_id}]")
        if (beside := sibling_media(clip.note)) is not None:
            out(f"  note: {beside.name} sits beside the clipping; it's left where it is")
        if dest.exists():
            out(f"  skipped: {dest} already exists")
            failed += 1
            continue
        if have:
            out(f"  already downloaded as {have.name}")
        else:
            browser = cfg.cookies if cookies else None
            code, text = probe(meta_command(python, clip, browser), d.crawl)
            meta = parse_meta(text) if code == 0 else None
            if meta is None:
                out(f"  failed: yt-dlp couldn't read the video (exit {code}); the clipping stays in Clippings/")
                failed += 1
                continue
            height, why = pick_height(clip, meta, max_height)
            out(f"  {why}")
            if dry_run:
                out("  would download: format|resolution|vcodec|acodec|bytes|seconds =")
                run(ytdlp_command(python, clip, item_dir, cfg.ffmpeg, height, browser, probe=True), d.crawl)
            else:
                item_dir.mkdir(parents=True, exist_ok=True)
                code = run(ytdlp_command(python, clip, item_dir, cfg.ffmpeg, height, browser), d.crawl)
                have = media_file(item_dir, clip.video_id)
                if code != 0 or have is None:
                    out(f"  failed: yt-dlp exited {code}; the clipping stays in Clippings/")
                    failed += 1
                    continue
        if dry_run:
            out(f"  would move to {dest}")
            continue
        scrub_info_file(item_dir / f"{clip.video_id}.info.json")
        filed.append(file_page(clip, have, d.pages))
        out(f"  filed: {have} -> {filed[-1]}")
    if not dry_run:
        log_line(d.log_md, filed, today or date.today())
    out(f"done: {'would process' if dry_run else 'filed'} {len(clips) - failed if dry_run else len(filed)}, "
        f"failed or skipped {failed}")
    return 1 if failed else 0


def main(argv: list[str], config: Config) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="youtube_clips.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="show what would happen; download and move nothing")
    parser.add_argument("--only", help="one clipping: its video id or its note name")
    parser.add_argument("--max-height", type=int,
                        help="cap every video at this height, e.g. 1440, in place of the rule: long music "
                             f"{MUSIC_MAX_HEIGHT}p, everything else native up to {MAX_HEIGHT}p")
    parser.add_argument("--cookies", action="store_true",
                        help="sign in with the browser in [gallery-dl] cookies (age-restricted or private videos)")
    args = parser.parse_args(argv)
    return process(config, dry_run=args.dry_run, only=args.only, max_height=args.max_height, cookies=args.cookies)
