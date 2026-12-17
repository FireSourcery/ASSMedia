"""Claude-written tags per save (<state>/<Platform>/build/tags/<name>.json), tag-name rules and domain hubs."""
import json
from dataclasses import dataclass, field, fields
from pathlib import Path

from .yamlfm import split

ILLEGAL_CHARS = set('\\/:*?"<>|#^[]')


@dataclass
class Tags:
    title: str = ""
    description: str = ""
    people: list[str] = field(default_factory=list)
    subjects: list[str] = field(default_factory=list)
    themes: list[str] = field(default_factory=list)
    creator_person: str | None = None
    domain: list[str] = field(default_factory=list)  # names of existing Domains/ hubs


_FIELDS = {f.name for f in fields(Tags)}
LIST_FIELDS = ("people", "subjects", "themes", "domain")
TEXT_FIELDS = ("title", "description", "creator_person")


def check_types(owner: str, entry: dict, list_fields, text_fields) -> None:
    """Raise ValueError unless list fields are lists of strings and text fields are strings or null."""
    for name in list_fields:
        value = entry.get(name)
        if value is not None and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            raise ValueError(f"{owner}: {name} must be a list of strings, got {value!r}")
    for name in text_fields:
        value = entry.get(name)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{owner}: {name} must be a string or null, got {value!r}")


def load_tags(path: Path) -> dict[str, Tags]:
    data = json.loads(path.read_text(encoding="utf-8"))
    result = {}
    for shortcode, entry in data.items():
        unknown = set(entry) - _FIELDS
        if unknown:
            raise ValueError(f"{shortcode}: unknown tag fields {sorted(unknown)}")
        check_types(shortcode, entry, LIST_FIELDS, TEXT_FIELDS)
        result[shortcode] = Tags(
            title=entry.get("title") or "",
            description=entry.get("description") or "",
            people=list(entry.get("people") or []),
            subjects=list(entry.get("subjects") or []),
            themes=list(entry.get("themes") or []),
            creator_person=entry.get("creator_person") or None,
            domain=list(entry.get("domain") or []),
        )
    return result


def validate_name(name: str) -> None:
    if not name.strip():
        raise ValueError("empty tag name")
    bad = sorted(set(name) & ILLEGAL_CHARS)
    if bad:
        raise ValueError(f"tag name {name!r} contains {' '.join(bad)}")


def canonicalize(name: str, index: dict[str, str]) -> str:
    name = name.strip()
    return index.get(name.lower(), name)


DOMAIN_SUFFIX = ".domain"  # a hub may be named Motor.domain.md: its domain is still Motor


def domain_name(hub: str) -> str:
    """The domain a hub note stands for: its name without a `.domain` suffix (Motor.domain -> Motor)."""
    return hub[:-len(DOMAIN_SUFFIX)] if hub.lower().endswith(DOMAIN_SUFFIX) else hub


def hub_names(domains_dir: Path | None) -> dict[str, str] | None:
    """Lowercased hub note name -> hub note name, from the hub folder's *.md. None when domains aren't set up.

    Two notes there aren't hubs: the folder note (Domains/Domains.md, the page that lists them) and any note whose
    `type` is set to something other than `domain`."""
    if domains_dir is None:
        return None
    if not domains_dir.exists():
        return {}
    hubs = {}
    for md in domains_dir.glob("*.md"):
        if md.stem.lower() == domains_dir.name.lower():
            continue
        kind = split(md.read_text(encoding="utf-8-sig"))[0].get("type")
        if kind and str(kind).strip().lower() != "domain":
            continue
        hubs[md.stem.lower()] = md.stem
    return hubs


def canonical_domains(names: list[str], hubs: dict[str, str] | None) -> list[str]:
    """Each tagged domain as its hub note's name; a domain may be written with or without `.domain`, as in `Motor`
    or `Motor.domain`. With domains not set up (hubs None), pages get no domains, so the result is empty."""
    if hubs is None:
        return []
    result = []
    for name in names:
        key = name.strip().lower()
        hub = hubs.get(key) or hubs.get(key + DOMAIN_SUFFIX)
        if hub is None:
            existing = ", ".join(sorted(domain_name(h) for h in hubs.values()))
            raise ValueError(f"unknown domain {name!r} (existing: {existing})")
        if hub not in result:
            result.append(hub)
    return result
