"""The commands every templated platform shares: pages, pending, tag-export, tag-apply, vocab, concepts-plan and
concepts-apply. A platform adds its own, such as `download`, as `Command`s."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

from .concepts import WIKI_COMMANDS, cmd_concepts_apply, cmd_concepts_plan, cmd_vocab, wiki_missing
from .config import Config, dirs
from .paths import Paths, collections, page_index, vault_layout
from .saves import Platform, cmd_pages
from .tagging import cmd_tag_apply, cmd_tag_export, waiting_for_tags
from .template import Template, TemplateError, find_knap, load_template, unknown_fields


@dataclass(frozen=True)
class Command:
    """One command of a platform's own."""
    name: str
    help: str
    run: Callable[[Config, argparse.Namespace], int]
    arguments: Callable[[argparse.ArgumentParser], None] = lambda parser: None


def save_paths(cfg: Config, key: str) -> Paths:
    """Every path of one platform from the instance config: items and thumbnails under raw, the rest under state."""
    d = dirs(cfg, key)
    return Paths(**vault_layout(cfg, key), items=d.items, thumbs_dir=d.thumbs, tagging=d.tagging, build=d.build,
                 ffmpeg=cfg.ffmpeg, thumb_mode="external", items_url=d.items.as_uri(), thumbs_url=d.thumbs.as_uri(),
                 collections=collections(cfg))


def platform_template(cfg: Config, platform: Platform) -> Template:
    """The vault's own template when the platform's section names one, else the one shipped with the tool."""
    own = getattr(cfg, platform.key).template
    return load_template(cfg.in_vault(own) if own else platform.template)


def _parser(platform: Platform, extra: tuple[Command, ...]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=f"assmedia.py {platform.key}")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in extra:
        command.arguments(sub.add_parser(command.name, help=command.help))
    pages = sub.add_parser("pages", help="write a page for each download that has none")
    pages.add_argument("--limit", type=int, help="at most this many new pages")
    pages.add_argument("--dry-run", action="store_true", help="show the names and one page; write nothing")
    pages.add_argument("--allow-unknown", action="store_true",
                       help="go on when the template names a field no download has")
    sub.add_parser("pending", help="count what's downloaded and has no page")
    export = sub.add_parser("tag-export", help="write out the next pages that wait for tags")
    export.add_argument("name")
    export.add_argument("--limit", type=int, default=150)
    export.add_argument("--private", action="store_true", help="include the pages from private boards")
    sub.add_parser("tag-apply", help="put a tags file onto its pages").add_argument("tags_file", type=Path)
    sub.add_parser("vocab", help="the names already in use, as JSON")
    sub.add_parser("concepts-plan").add_argument("name")
    sub.add_parser("concepts-apply").add_argument("file", type=Path)
    return parser


def _fail(message: object) -> int:
    print(f"assmedia: {message}", file=sys.stderr)
    return 2


def _pages(cfg: Config, platform: Platform, p: Paths, args: argparse.Namespace) -> int:
    template, knap = platform_template(cfg, platform), find_knap(cfg.knap)
    saves, incomplete = platform.scan(cfg)
    unknown = unknown_fields(template, [s.native for s in saves])
    if unknown and not args.allow_unknown:
        return _fail(f"the template names fields no download has: {', '.join(unknown)}. Check their spelling, or "
                     "run again with --allow-unknown")
    counts = cmd_pages(p, saves, template, knap, date.today(), noted=platform.noted(cfg), refresh=platform.refresh,
                       limit=args.limit, dry_run=args.dry_run)
    print(("dry run: " if args.dry_run else "") + ", ".join(f"{k} {v}" for k, v in counts.items())
          + f", incomplete {len(incomplete)}" + (f": {', '.join(incomplete)}" if incomplete else ""))
    return 0


def _pending(cfg: Config, platform: Platform, p: Paths) -> int:
    saves, incomplete = platform.scan(cfg)
    have = set(page_index(p.pages, "source_id", recursive=True)) | set(platform.noted(cfg))
    print(f"{sum(s.id not in have for s in saves)} without a page, {len(incomplete)} incomplete: "
          f"{', '.join(incomplete) or '-'}")
    return 0


def _tag(cfg: Config, platform: Platform, p: Paths, args: argparse.Namespace) -> int:
    saves = {s.id: s for s in (*platform.extra_saves(cfg), *platform.scan(cfg)[0])}
    if args.command == "tag-export":
        hidden = set() if args.private else platform.private(cfg)
        out = cmd_tag_export(p, saves, args.name, args.limit, hidden)
        print(f"exported {len(json.loads(out.read_text(encoding='utf-8')))} pages to {out}")
        if left := sum(str(meta["source_id"]) in hidden for _, meta in waiting_for_tags(p)):
            print(f"{left} private page{'s' if left > 1 else ''} left out; --private includes them")
        return 0
    try:
        counts, messages = cmd_tag_apply(p, saves, args.tags_file, date.today())
    except (OSError, ValueError) as exc:
        return _fail(exc)
    for message in messages:
        print("  " + message)
    print(", ".join(f"{k} {v}" for k, v in counts.items()))
    return 1 if counts["rejected"] else 0


def main(argv: list[str], config: Config, platform: Platform, extra_commands: tuple[Command, ...] = ()) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = _parser(platform, extra_commands).parse_args(argv)
    for command in extra_commands:
        if args.command == command.name:
            return command.run(config, args)
    p = save_paths(config, platform.key)
    if args.command in WIKI_COMMANDS and (why := wiki_missing(p)):
        return _fail(why)
    if args.command == "pages":
        try:
            return _pages(config, platform, p, args)
        except TemplateError as exc:
            return _fail(exc)
    if args.command == "pending":
        return _pending(config, platform, p)
    if args.command in ("tag-export", "tag-apply"):
        return _tag(config, platform, p, args)
    if args.command == "vocab":
        print(json.dumps(cmd_vocab(p), ensure_ascii=False, indent=1))
    elif args.command == "concepts-plan":
        plan_file = cmd_concepts_plan(p, args.name)
        plan = json.loads(plan_file.read_text(encoding="utf-8"))
        print(f"{len(plan['new'])} new pages, {len(plan['needs_embed'])} need the embed: {plan_file}")
    elif args.command == "concepts-apply":
        counts = cmd_concepts_apply(p, args.file, date.today())
        print(", ".join(f"{k} {v}" for k, v in counts.items()))
    return 0
