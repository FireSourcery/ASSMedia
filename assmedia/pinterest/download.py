"""`download`, which you run: new pins from your All Pins feed, then from the boards the config names, then what's
waiting.

The All Pins feed holds every public pin, with the day it was pinned. It leaves secret boards out, even for their
owner, so each of those is read by its own address. A board's feed gives plain pin ids only to someone signed in.
"""
from __future__ import annotations

import json
from pathlib import Path

from assmedia.core.config import Config, dirs
from assmedia.core.gallerydl import run_gallery_dl, write_conf
from assmedia.core.paths import page_index
from assmedia.core.savecli import save_paths

from .pins import scan

PINS_URL = "https://www.pinterest.com/{}/pins/"
BOARD_URL = "https://www.pinterest.com/{}/{}/"
TEMPLATE = Path(__file__).with_name("gallery-dl.conf")  # behaviour only; conf_values fills in the rest


def conf_values(cfg: Config) -> dict:
    """The paths and the browser Pinterest's gallery-dl config gets from the instance config, by key path. ffmpeg is
    for video pins, which come as streams."""
    d = dirs(cfg, "pinterest")
    return {
        ("extractor", "base-directory"): d.items.as_posix() + "/",
        ("extractor", "pinterest", "cookies"): [cfg.cookies],
        ("extractor", "pinterest", "archive"): (d.crawl / "gallery-dl-archive.sqlite3").as_posix(),
        ("downloader", "ytdl", "raw-options"): {"ffmpeg_location": cfg.ffmpeg.as_posix()},
        ("output", "logfile", "path"): (d.crawl / "gallery-dl.log").as_posix(),
        ("output", "errorfile"): (d.crawl / "failed-urls.txt").as_posix(),
    }


def download_args(conf: Path, account: str, full: bool) -> list[str]:
    """gallery-dl's arguments for the feed; without `full`, it stops after 5 files it already has."""
    return ["-c", str(conf), *([] if full else ["--abort", "5"]), PINS_URL.format(account)]


def board_args(conf: Path, account: str, board: str) -> list[str]:
    """gallery-dl's arguments for one board, always read whole: its sections come after its own pins, so a stop at
    files it already has would miss what's new in them. Those files aren't downloaded again."""
    return ["-c", str(conf), BOARD_URL.format(account, board)]


def _smaller_image(folder: Path) -> str | None:
    """The largest image below full size of a one-image pin that has none of its files, or None."""
    try:
        pin = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if pin.get("count") != 1 or pin.get("videos") or pin.get("story_pin_data") or len(list(folder.iterdir())) > 1:
        return None
    sizes = [size for name, size in (pin.get("images") or {}).items() if name != "orig" and size.get("url")]
    return max(sizes, key=lambda size: size.get("width") or 0)["url"] if sizes else None


def _fetch_smaller(items: Path, incomplete: list[str], run) -> int:
    """Pinterest refuses the full size of some images (2 of 75 pins tried on 2026-12-23) but still serves the next
    one down, 736 pixels wide. Without it, such a pin would never be complete."""
    fetched = 0
    for pin_id in incomplete:
        url = _smaller_image(items / pin_id)
        if url:
            run(["--config-ignore", "-D", str(items / pin_id), "-f", pin_id + "_01.{extension}", url])
            fetched += len(list((items / pin_id).glob(f"{pin_id}_01.*"))) > 0
    return fetched


def cmd_download(cfg: Config, *, full: bool, run=run_gallery_dl) -> int:
    """The download, then a summary. A failed file doesn't stop the summary; a missing gallery-dl does."""
    account = cfg.pinterest.saved_account if cfg.pinterest else None
    if not account:
        print("download: no account to download from; set [pinterest] saved in assmedia.toml", flush=True)
        return 2
    conf = write_conf(TEMPLATE, conf_values(cfg), dirs(cfg, "pinterest").crawl / "gallery-dl.conf")
    try:
        code = run(download_args(conf, account, full))
        print(f"download: exit {code}", flush=True)
        for board in cfg.pinterest.boards:
            code = run(board_args(conf, account, board))
            print(f"board {board}: exit {code}" + ("; check its name in [pinterest] boards" if code else ""), flush=True)
    except OSError as exc:
        print(f"download: gallery-dl could not be started: {exc}", flush=True)
        return 2
    saves, incomplete = scan(cfg)
    if smaller := _fetch_smaller(dirs(cfg, "pinterest").items, incomplete, run):
        print(f"full size refused, took a smaller one: {smaller}", flush=True)
        saves, incomplete = scan(cfg)
    have = page_index(save_paths(cfg, "pinterest").pages, "source_id", recursive=True)
    print(f"done: new {sum(s.id not in have for s in saves)}, incomplete {len(incomplete)}"
          + (f" ({', '.join(incomplete)})" if incomplete else ""), flush=True)
    return 0
