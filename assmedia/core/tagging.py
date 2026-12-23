"""The tag stage: pages that exist and wait for tags (their `tagged` is empty) go out to Claude, and the tags come back
onto them. Only empty properties are filled, so whatever the user set by hand stays. A page is found by `source_id`,
in the platform's folder or, for YouTube, among the converted clipped notes.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .collection import Collection, collections_of
from .concepts import _as_list, notes_of
from .creators import clean, load_creators, people_links, resolve_creator, save_creators
from .paths import Paths, build_index
from .saves import Save
from .summary import is_clipped
from .tags import Tags, hub_names, load_tags
from .yamlfm import set_props, split, unreadable_lines


def _notes(p: Paths) -> list[tuple[Path, dict]]:
    """This platform's notes that carry a `source_id`, with their properties."""
    own = next((c for c in collections_of(p) if c.pages == p.pages), None)
    return [(md, meta) for md, meta in notes_of(own) if meta.get("source_id")] if isinstance(own, Collection) else []


def waiting_for_tags(p: Paths) -> list[tuple[Path, dict]]:
    """This platform's pages with no `tagged` date."""
    return [(md, meta) for md, meta in _notes(p) if not meta.get("tagged")]


def cmd_tag_export(p: Paths, saves: dict[str, Save], name: str, limit: int, leave_out: set[str] = frozenset()) -> Path:
    """The next `limit` pages with no `tagged` date, earliest saved first, as what a tagger may read of each. The ids
    in `leave_out` stay untagged."""
    waiting = [(md, meta) for md, meta in waiting_for_tags(p) if str(meta["source_id"]) not in leave_out]
    waiting.sort(key=lambda item: (str(item[1].get("saved") or ""), item[0].stem))
    rows = []
    for md, meta in waiting[:limit]:
        save = saves.get(str(meta["source_id"]))
        row = {"id": str(meta["source_id"]), "page": md.stem, "title": meta.get("title") or md.stem,
               "author": meta.get("source_author") or "", "author_name": meta.get("source_author_name") or "",
               "text": save.text if save else meta.get("description") or "", "lists": _as_list(meta.get("lists")),
               "hashtags": _as_list(meta.get("hashtags")), "media": meta.get("media") or "",
               "description": meta.get("description") or ""}
        if save and save.page_text:
            row["page_text"] = save.page_text
        rows.append(row)
    out = p.build / "export" / f"{name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return out


def _values(meta: dict, save: Save | None, tags: Tags, today: date) -> dict[str, object]:
    """The properties these tags give the page: each empty one there's a tag for. A description also takes the place
    of the script's own line, or of the Web Clipper's cut copy of the text, while the page still has it."""
    links = {"people": people_links(tags), **{name: [f"[[{n}]]" for n in getattr(tags, name)]
                                              for name in ("subjects", "themes", "domain")}}
    values: dict[str, object] = {name: new for name, new in links.items() if new and not meta.get(name)}
    current = meta.get("description") or ""
    if tags.description and (not current or (save is not None and (current == save.summary
                                                                  or is_clipped(current, save.text)))):
        values["description"] = tags.description
    return {**values, "tagged": today}


def cmd_tag_apply(p: Paths, saves: dict[str, Save], tags_file: Path, today: date) -> tuple[dict[str, int], list[str]]:
    """Fill in the tags of each page in `tags_file` and date it as tagged. A page with a name that can't be used is
    left as it was. Returns the counts, and a message per problem."""
    all_tags = load_tags(tags_file)
    titled = [post_id for post_id, tags in all_tags.items() if tags.title]
    if titled:
        raise ValueError(f"{titled[0]}: title isn't used here: the script has named the page")
    pages = {str(meta["source_id"]): (md, meta) for md, meta in _notes(p)}
    index, hubs, creators = build_index(p), hub_names(p.domains), load_creators(p)
    known = dict(creators)
    counts = {"tagged": 0, "skipped": 0, "rejected": 0, "nothing_to_tag": 0}
    messages: list[str] = []
    for post_id, tags in all_tags.items():
        if post_id not in pages:
            counts["rejected"] += 1
            messages.append(f"{post_id}: no page has this source_id")
            continue
        md = pages[post_id][0]
        exact = md.read_bytes().decode("utf-8")  # as it is on disk now, line endings included
        meta = split(exact)[0]
        if bad := unreadable_lines(exact):
            counts["rejected"] += 1
            messages.append(f"{post_id}: {md.stem}: a property can't be read safely: {bad[0].strip()}")
            continue
        if meta.get("tagged"):
            counts["skipped"] += 1
            continue
        username = str(meta.get("source_author") or "")
        if tags.creator_person and not username:
            messages.append(f"{post_id}: the page has no source_author, so creator {tags.creator_person!r} was left out")
            tags.creator_person = None
        tags = resolve_creator(post_id, username, tags, creators, messages)
        try:
            tags = clean(tags, index, hubs)
        except ValueError as exc:
            counts["rejected"] += 1
            messages.append(f"{post_id}: {exc}")
            continue
        md.write_bytes(set_props(exact, _values(meta, saves.get(post_id), tags, today)).encode("utf-8"))
        counts["tagged"] += 1
        counts["nothing_to_tag"] += not (tags.description or tags.creator_person or tags.people or tags.subjects
                                         or tags.themes or tags.domain)
        for name in tags.people + tags.subjects + tags.themes + [tags.creator_person or ""]:
            if name:
                index.setdefault(name.lower(), name)
        if tags.creator_person:
            creators.setdefault(username, tags.creator_person)
    if creators != known:
        save_creators(p, creators)
    return counts, messages
