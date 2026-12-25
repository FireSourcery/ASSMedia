"""Migrate X and Instagram pages from their first properties to the ones every platform's pages share.

    py -I <project>\\scripts\\migrate_frontmatter.py [--config <toml>] <x|instagram> [--dry-run] [--only <id or page name>]

A utility on its own: no assmedia.py command runs it. It reads assmedia.toml for the platform's pages folder and
`state`, and takes the pages there, subfolders included, that still name their platform in `source` and their post in
`tweet_id` or `shortcode`. So it can run again after new pages are built, and pages already migrated are left alone.

A property that only changes place keeps its lines as they were written, and the text under the properties isn't
touched. Each page as it was is kept under <state>/<Platform>/migrate-backup/<day>/.
"""
import argparse
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from assmedia.core import yamlfm  # noqa: E402
from assmedia.core.config import (PLATFORMS, Config, default_config_path, load_config, problems,  # noqa: E402
                                  split_config_arg)
from assmedia.core.paths import source_folder  # noqa: E402

ID_PROPERTY = {"X": "tweet_id", "Instagram": "shortcode"}  # `source` -> the property that held the post's id
REPLACED = {"source", "thumbnail", *ID_PROPERTY.values()}  # source_platform, cover and source_id hold their values
ORDER = ("type", "source_platform", "source_id", "source_url", "title", "source_author", "source_author_name",
         "published", "saved", "media", "files", "lists", "hashtags", "pinned", "cover", "description", "people",
         "subjects", "themes", "domain", "tagged", "online", "created", "tags", "created_by")  # as in page.template.json


def _old_id(meta: dict) -> str | None:
    """The post's id, when the page still has the first properties; else None."""
    if meta.get("source_platform"):
        return None
    source = meta.get("source")
    post_id = meta.get(ID_PROPERTY.get(source, "")) if isinstance(source, str) else None
    return str(post_id) if post_id else None


def _title(body: str, author: str, post_id: str) -> str | None:
    """The page's heading without the ` (<author>)` its name ends in, or the id a name already taken got after it."""
    heading = next((line[2:].strip() for line in body.splitlines() if line.startswith("# ")), None)
    if heading is None:
        return None
    named = re.fullmatch(rf"(.+) \({re.escape(author)}\)(?: - {re.escape(post_id)})?", heading)
    return named.group(1) if named else heading


def migrated(text: str) -> str | None:
    """The page with the shared properties, or None when it isn't one to migrate. What a page says itself wins."""
    meta, body = yamlfm.split(text)
    post_id = _old_id(meta)
    if post_id is None:
        return None
    new = {"source_platform": meta["source"], "source_id": post_id, "lists": [], "pinned": False,
           "title": _title(body, str(meta.get("source_author") or ""), post_id), "cover": meta.get("thumbnail")}
    own = yamlfm.prop_rows(text)
    if "created" in own:  # a page was only built once it was tagged
        own.setdefault("tagged", [own["created"][0].replace("created", "tagged", 1)])
    rows: list[str] = []
    for key in ORDER:
        if key in new and meta.get(key) in (None, "", []):
            rows += yamlfm.dump([(key, new[key])]).splitlines()[1:-1]
        else:
            rows += own.get(key, [])
    for key, lines in own.items():
        if key not in ORDER and key not in REPLACED:
            rows += lines
    return yamlfm.replace_props(text, rows)


def migrate(pages: Path, backup: Path, today: date, *, dry_run: bool, only: str | None, out=print) -> dict[str, int]:
    """Migrate the pages in a folder, or the one `only` names by its post's id or its name. `other` counts the notes
    left alone: pages already migrated, and notes that aren't posts."""
    counts = {"migrated": 0, "other": 0, "unreadable": 0}
    for path in sorted(pages.rglob("*.md")):
        old = path.read_bytes()
        text = old.decode("utf-8")
        post_id = _old_id(yamlfm.split(text)[0])
        if only not in (None, path.stem, post_id):
            continue
        if post_id is None:
            counts["other"] += 1
            continue
        if bad := yamlfm.unreadable_lines(text, whole=True):
            counts["unreadable"] += 1
            out(f"{path.stem}: skipped, because a property can't be read safely: {' / '.join(b.strip() for b in bad)}")
            continue
        new = migrated(text)
        counts["migrated"] += 1
        if not dry_run:
            kept = backup / today.isoformat() / path.relative_to(pages)
            if not kept.exists():
                kept.parent.mkdir(parents=True, exist_ok=True)
                kept.write_bytes(old)
            path.write_bytes(new.encode("utf-8"))
        elif only is not None:
            out("\n".join(row for rows in yamlfm.prop_rows(new).values() for row in rows))
    return counts


def main(argv: list[str], config: Config) -> int:
    ap = argparse.ArgumentParser(prog="migrate_frontmatter", description="Give X and Instagram pages the shared properties.")
    ap.add_argument("platform", choices=[name.lower() for name in ID_PROPERTY])
    ap.add_argument("--dry-run", action="store_true", help="count the pages, or show the one --only names; write nothing")
    ap.add_argument("--only", metavar="ID_OR_NAME", help="one page, by its post's id or its name")
    args = ap.parse_args(argv)
    pages = config.in_vault(source_folder(config, args.platform))
    if not pages.is_dir():
        print(f"migrate_frontmatter: no folder at {pages}", file=sys.stderr)
        return 2
    backup = config.state / PLATFORMS[args.platform] / "migrate-backup"
    counts = migrate(pages, backup, date.today(), dry_run=args.dry_run, only=args.only)
    print(("dry run: " if args.dry_run else "") + ", ".join(f"{name} {n}" for name, n in counts.items()))
    return 0


def run(argv: list[str]) -> int:
    try:
        path, rest = split_config_arg(argv)
        path = path or default_config_path()
        config = load_config(path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"migrate_frontmatter: {exc}", file=sys.stderr)
        return 2
    found = problems(config)
    for line in found:
        print(f"migrate_frontmatter: {line}", file=sys.stderr)
    return 2 if found else main(rest, config)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # titles with emoji on a cp1252 console
    sys.exit(run(sys.argv[1:]))
