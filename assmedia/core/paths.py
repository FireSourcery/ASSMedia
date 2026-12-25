"""The paths every platform's commands work from, the collections sharing the wiki, and the page indexes."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from . import fsread
from .collection import Collection, collections_of, instagram, page_id, pinterest, x, youtube
from .concepts import collect_all, concept_index, name_dirs, vault_notes
from .config import PLATFORMS, Config, dirs
from .tags import canonicalize, validate_name
from .yamlfm import split


@dataclass
class Paths:
    vault: Path
    wiki: Path
    items: Path
    pages: Path
    entities: Path | None         # None: no [wiki], so no entity or concept pages
    concepts: Path | None
    people: Path | None           # None: no [people]
    domains: Path | None          # None: no [domains], so pages get no `domain` links
    thumbs_dir: Path
    tagging: Path                 # kept across batches: creator-people.json
    build: Path                   # files used within one batch: export/, concepts/ (plans)
    ffmpeg: Path
    thumb_mode: str  # "external" or "vault"
    items_url: str   # items folder as a file:/// URI, no trailing slash: page media links
    thumbs_url: str  # thumbnails folder, the same way: page thumbnails
    collections: tuple = ()  # every collection sharing the wiki pages; empty = Instagram only
    lists: bool = True       # [wiki] lists: entity and concept pages get each collection's list of its posts
    aliases: bool = True     # [wiki] aliases: creators' usernames become aliases of their pages
    domain_folders: bool = True  # [domains] folders: a page goes in its first domain's <Domain>/wiki/


def source_folder(cfg: Config, platform: str) -> str:
    """A platform's pages folder, relative to the vault: its section's `pages`, else <[vault] sources>/<Platform>."""
    section = getattr(cfg, platform)
    return (section.pages if section else None) or f"{cfg.folders.sources}/{PLATFORMS[platform]}"


def vault_layout(cfg: Config, platform: str) -> dict:
    """The Paths fields that come from the vault: one platform's pages folder ([vault]) and the integrations
    ([wiki], [people], [domains]), each None or off when its table is left out."""
    wiki, people, domains = cfg.wiki, cfg.people, cfg.domains
    return dict(vault=cfg.vault, wiki=cfg.in_vault(cfg.folders.sources).parent,
                pages=cfg.in_vault(source_folder(cfg, platform)),
                entities=cfg.in_vault(wiki.entities) if wiki else None,
                concepts=cfg.in_vault(wiki.concepts) if wiki else None,
                people=cfg.in_vault(people.folder) if people else None,
                domains=cfg.in_vault(domains.hubs) if domains else None,
                lists=bool(wiki and wiki.lists), aliases=bool(wiki and wiki.aliases),
                domain_folders=bool(domains and domains.folders))


def collections(cfg: Config) -> tuple[Collection, ...]:
    """Every platform's source pages, which share the wiki's entity and concept pages: Instagram, then X, then
    Pinterest and YouTube. Instagram or X without a config section brings its pages alone, without its item JSON and
    creator map; Pinterest or YouTube without one isn't there."""
    ig, xd = dirs(cfg, "instagram"), dirs(cfg, "x")
    ig_folder, x_folder = source_folder(cfg, "instagram"), source_folder(cfg, "x")
    ig_data = (ig.items, ig.tagging) if cfg.instagram is not None else (None, None)
    x_data = (xd.items, xd.tagging) if cfg.x is not None else (None, None)
    found = [instagram(cfg.in_vault(ig_folder), *ig_data, folder=ig_folder),
             x(cfg.in_vault(x_folder), *x_data, folder=x_folder)]
    if cfg.pinterest is not None:
        d, folder = dirs(cfg, "pinterest"), source_folder(cfg, "pinterest")
        pages = cfg.in_vault(folder)
        found.append(replace(pinterest(pages, d.items, d.tagging, folder=folder), extra=(pages,)))  # its subfolders
    if cfg.youtube is not None:
        d, folder = dirs(cfg, "youtube"), source_folder(cfg, "youtube")
        clipped = cfg.youtube_notes.notes if cfg.youtube_notes else ()
        pages = cfg.in_vault(folder)
        found.append(youtube(pages, d.items, d.tagging, folder=folder,
                             extra=(pages, *(cfg.in_vault(n) for n in clipped))))
    return tuple(found)


def write_new(path: Path, text: str) -> None:
    """Create `path` with `text`; an existing file is never overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as fp:
        fp.write(text)


def page_index(pages: Path, id_property: str = "shortcode", recursive: bool = False) -> dict[str, Path]:
    """Post id (the page's `id_property`, or `source_id`) -> its page, in the subfolders too when `recursive`."""
    index = {}
    if pages.exists():
        mds = list(pages.rglob("*.md") if recursive else pages.glob("*.md"))
        for md, text in zip(mds, fsread.read_all(mds)):
            code = page_id(split(text)[0], id_property)
            if code:
                index[str(code)] = md
    return index


def clean_names(names: list[str], index: dict[str, str]) -> list[str]:
    seen, result = set(), []
    for name in names:
        validate_name(name)
        canonical = canonicalize(name, index)
        if canonical.lower() not in seen:
            seen.add(canonical.lower())
            result.append(canonical)
    return result


def taken_names(p: Paths) -> set[str]:
    """Lowercased note names a new page must not reuse: file names are unique across the vault (CLAUDE.md)."""
    taken = {md.stem.lower() for md in p.pages.glob("*.md")} if p.pages.exists() else set()
    return taken | set(vault_notes(p.vault))


def build_index(p: Paths) -> dict[str, str]:
    """Names to canonicalize against: earlier link spellings, overridden by existing pages and aliases."""
    linked = {name.lower(): name for name in collect_all(collections_of(p))}
    return {**linked, **concept_index(name_dirs(p))}
