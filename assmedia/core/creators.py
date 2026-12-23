"""A platform's creators: which username is which person (tagging/creator-people.json), and tags made ready for a page."""
from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

from .paths import clean_names
from .tags import Tags, canonical_domains, canonicalize, validate_name

if TYPE_CHECKING:
    from .paths import Paths


def load_creators(p: Paths) -> dict[str, str]:
    path = p.tagging / "creator-people.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_creators(p: Paths, mapping: dict[str, str]) -> None:
    path = p.tagging / "creator-people.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(mapping, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8", newline="\n")


def resolve_creator(post_id: str, username: str, tags: Tags, creators: dict[str, str], messages: list[str]) -> Tags:
    """Keep one name per creator username: an earlier mapping wins over a different new name."""
    if not tags.creator_person:
        return tags
    mapped = creators.get(username)
    if mapped and mapped.lower() != tags.creator_person.strip().lower():
        messages.append(f"{post_id}: creator {username} is already mapped to {mapped!r}; "
                        f"used that instead of {tags.creator_person!r}")
        return replace(tags, creator_person=mapped)
    return tags


def clean(tags: Tags, index: dict[str, str], hubs: dict[str, str] | None) -> Tags:
    """Every name checked and in the vault's spelling; ValueError for one that can't be a page name or a domain."""
    creator = None
    if tags.creator_person:
        validate_name(tags.creator_person)
        creator = canonicalize(tags.creator_person, index)
    return replace(tags, people=clean_names(tags.people, index), subjects=clean_names(tags.subjects, index),
                   themes=clean_names(tags.themes, index), creator_person=creator,
                   domain=canonical_domains(tags.domain, hubs))


def people_links(tags: Tags) -> list[str]:
    """The `people` property: the tagged people, then the creator unless already among them."""
    names = list(tags.people)
    if tags.creator_person and tags.creator_person.lower() not in {n.lower() for n in names}:
        names.append(tags.creator_person)
    return [f"[[{n}]]" for n in names]
