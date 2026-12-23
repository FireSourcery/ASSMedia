"""The commands of an account's saved videos: `download`, the shared ones (core/savecli.py), and `convert`, which gives
clipped notes the same frontmatter. YouTube notes have a script of their own, youtube_notes.py."""
from __future__ import annotations

import argparse
import sys
from datetime import date

from assmedia.core import savecli
from assmedia.core.config import Config
from assmedia.core.template import TemplateError, find_knap

from .convert import cmd_convert
from .download import cmd_download
from .saves import PLATFORM


def _download_arguments(parser: argparse.ArgumentParser) -> None:
    only = parser.add_mutually_exclusive_group()
    only.add_argument("--metadata", action="store_true", help="only read the lists and the videos' details")
    only.add_argument("--media", action="store_true", help="only download the videos already listed")


DOWNLOAD = savecli.Command(
    "download", "read your lists, then download their videos (you run this: it uses your login)",
    run=lambda cfg, args: cmd_download(cfg, metadata=not args.media, media=not args.metadata, today=date.today()),
    arguments=_download_arguments)


def _convert(cfg: Config, args: argparse.Namespace) -> int:
    try:
        counts = cmd_convert(cfg, savecli.platform_template(cfg, PLATFORM), find_knap(cfg.knap), date.today(),
                             dry_run=args.dry_run, only=args.only)
    except TemplateError as exc:
        print(f"assmedia: {exc}", file=sys.stderr)
        return 2
    print(("dry run: " if args.dry_run else "") + ", ".join(f"{k} {v}" for k, v in counts.items()))
    return 1 if counts["unreadable"] or counts["changed"] else 0


def _convert_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dry-run", action="store_true", help="show each note's changes; write nothing")
    parser.add_argument("--only", help="one note: its video id or its note name")


CONVERT = savecli.Command("convert", "give clipped YouTube notes the frontmatter the pages have", run=_convert,
                          arguments=_convert_arguments)


def main(argv: list[str], config: Config) -> int:
    return savecli.main(argv, config, PLATFORM, (DOWNLOAD, CONVERT))
