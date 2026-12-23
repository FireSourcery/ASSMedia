"""The instance config, assmedia.toml: every path, account and program one setup needs.

Read before anything else, so this module imports only the standard library. Paths use forward slashes.
What the tool pulls goes under `raw`, what it keeps for itself under `state`, one folder per platform in each.
Folders inside the vault are relative to `vault`: [vault] for the post pages, the integration tables, and
[youtube-notes] for its notes.

The vault integrations, [wiki], [people] and [domains], are each on only when their table is there, so the post
pages alone need none of them. A key left out of a table takes the default in its dataclass below.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import parse_qs, urlparse

PLATFORMS = {"x": "X", "instagram": "Instagram", "pinterest": "Pinterest",
             "youtube": "YouTube"}  # command name -> folder name under raw and state
YOUTUBE_LISTS = ("playlists", "watch-later", "liked")  # an account's lists, by the names the config gives them
PATH_KEYS = ("raw", "state", "vault", "ffmpeg")
TABLES = ("paths", "gallery-dl", "vault", "wiki", "people", "domains", "youtube-notes", *PLATFORMS)


@dataclass(frozen=True)
class VaultFolders:
    """[vault]: where the post pages go inside the vault, relative to it."""
    sources: str = "wiki/sources"     # each platform's pages: <sources>/X, <sources>/Instagram


@dataclass(frozen=True)
class WikiSettings:
    """[wiki]: shared entity and concept pages, for the names that 2 or more posts link to."""
    entities: str = "wiki/entities"   # entity pages: people, organizations, tools, products, channels
    concepts: str = "wiki/concepts"   # concept pages
    lists: bool = True                # each page gets a "## X bookmarks" / "## Instagram saves" list of its posts
    aliases: bool = True              # creators' usernames become aliases of their pages


@dataclass(frozen=True)
class PeopleSettings:
    """[people]: people notes, matched by name and alias so no wiki page duplicates one. Never edited."""
    folder: str = "People"


@dataclass(frozen=True)
class DomainSettings:
    """[domains]: domain hubs, which a page's `domain` property links."""
    hubs: str = "Domains"             # the folder holding the hub notes
    folders: bool = True              # a page whose first domain has <vault>/<Domain>/wiki/ goes in that folder


@dataclass(frozen=True)
class YouTubeNotesSettings:
    """YouTube notes: notes that link a YouTube video, whose video the tool downloads and embeds."""
    notes: tuple[str, ...]            # vault-relative folders holding the notes
    pages: str | None                 # vault-relative folder each note moves to; None: notes stay where they are


@dataclass(frozen=True)
class XSettings:
    own_accounts: frozenset[str]  # the user's own X usernames, lowercase: never a creator person
    pages: str | None = None      # vault-relative folder of the pages; None: <[vault] sources>/X


@dataclass(frozen=True)
class InstagramSettings:
    saved_account: str | None     # whose Saved feed `update` downloads
    pages: str | None = None      # vault-relative folder of the pages; None: <[vault] sources>/Instagram


@dataclass(frozen=True)
class PinterestSettings:
    saved_account: str | None     # whose All Pins feed `download` reads
    boards: tuple[str, ...] = ()  # boards the feed leaves out, such as secret ones, by the name in their address
    pages: str | None = None      # vault-relative folder of the pages; None: <[vault] sources>/Pinterest
    template: str | None = None   # vault-relative page template; None: the one shipped with the tool


@dataclass(frozen=True)
class YouTubeSettings:
    """An account's saved videos. YouTube notes, which start from notes in the vault, are [youtube-notes]."""
    lists: tuple[str, ...]        # YOUTUBE_LISTS names or playlist URLs; "playlists" is every playlist but the other two
    folders: bool = False         # a new page goes in a subfolder named after its playlist
    pages: str | None = None      # vault-relative folder of the pages; None: <[vault] sources>/YouTube
    template: str | None = None   # vault-relative page template; None: the one shipped with the tool


@dataclass(frozen=True)
class Config:
    raw: Path                     # what the tool pulls: <raw>/<Platform>/items, threads, thumbs
    state: Path                   # what it keeps: <state>/<Platform>/_crawl, tagging, build
    vault: Path                   # the Obsidian vault the pages go into
    ffmpeg: Path                  # makes video thumbnails
    cookies: str                  # the browser gallery-dl reads the login cookies from
    x: XSettings | None           # None: no [x] section, so X isn't set up
    instagram: InstagramSettings | None
    folders: VaultFolders = VaultFolders()        # [vault]: the post pages' folder inside the vault
    wiki: WikiSettings | None = None              # None: no [wiki], so no entity or concept pages
    people: PeopleSettings | None = None          # None: no [people], so people notes aren't consulted
    domains: DomainSettings | None = None         # None: no [domains], so pages get no `domain` links
    youtube_notes: YouTubeNotesSettings | None = None  # None: no [youtube-notes] section
    pinterest: PinterestSettings | None = None    # None: no [pinterest] section
    youtube: YouTubeSettings | None = None        # None: no [youtube] section
    knap: Path | None = None                      # the Knap program; None: found on PATH

    def in_vault(self, folder: str) -> Path:
        """A vault-relative folder from the config, as a path."""
        return self.vault / folder


@dataclass(frozen=True)
class PlatformDirs:
    items: Path
    threads: Path
    thumbs: Path
    crawl: Path                   # download record, logs, failure and lookup lists
    tagging: Path                 # kept across batches: creator map (and X's declined names)
    build: Path                   # one batch's files; safe to delete


def dirs(cfg: Config, platform: str) -> PlatformDirs:
    folder = PLATFORMS[platform]
    raw, state = cfg.raw / folder, cfg.state / folder
    return PlatformDirs(items=raw / "items", threads=raw / "threads", thumbs=raw / "thumbs",
                        crawl=state / "_crawl", tagging=state / "tagging", build=state / "build")


def default_config_path() -> Path:
    """assmedia.toml in the project root, the folder above the assmedia package."""
    return Path(__file__).resolve().parents[2] / "assmedia.toml"


def _absolute(path: Path, key: str, value) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{path}: {key} is missing")
    p = Path(value)
    if not p.is_absolute():
        raise ValueError(f"{path}: {key} must be an absolute path, not {value!r}")
    return p


def _x(path: Path, section: dict) -> XSettings:
    own = section.get("own", [])
    if not isinstance(own, list) or not all(isinstance(a, str) for a in own):
        raise ValueError(f"{path}: x.own must be a list of usernames")
    return XSettings(own_accounts=frozenset(a.strip().lower() for a in own if a.strip()),
                     pages=_vault_key(path, "x", section, "pages"))


def _saved_account(path: Path, name: str, section: dict) -> str | None:
    saved = section.get("saved")
    if saved is not None and (not isinstance(saved, str) or not saved.strip()):
        raise ValueError(f"{path}: {name}.saved must be a username")
    return saved.strip() if saved else None


def _instagram(path: Path, section: dict) -> InstagramSettings:
    return InstagramSettings(saved_account=_saved_account(path, "instagram", section),
                             pages=_vault_key(path, "instagram", section, "pages"))


def _known_keys(path: Path, name: str, section: dict, known: tuple[str, ...]) -> None:
    unknown = sorted(set(section) - set(known))
    if unknown:
        raise ValueError(f"{path}: {name}.{unknown[0]} isn't a known key (known: {', '.join(sorted(known))})")


def _pinterest(path: Path, section: dict) -> PinterestSettings:
    _known_keys(path, "pinterest", section, ("saved", "boards", "pages", "template"))
    boards = section.get("boards", [])
    if not isinstance(boards, list) or not all(isinstance(b, str) and re.fullmatch(r"[^\s/?#]+", b.strip()) for b in boards):
        raise ValueError(f"{path}: pinterest.boards must be a list of board names as in their address, like "
                         '"travel-ideas" in pinterest.com/<you>/travel-ideas/')
    return PinterestSettings(saved_account=_saved_account(path, "pinterest", section),
                             boards=tuple(b.strip() for b in boards),
                             pages=_vault_key(path, "pinterest", section, "pages"),
                             template=_vault_key(path, "pinterest", section, "template"))


def _is_playlist(entry: str) -> bool:
    url = urlparse(entry)
    host = (url.hostname or "").lower()
    return (host == "youtube.com" or host.endswith(".youtube.com")) and bool(parse_qs(url.query).get("list"))


def _youtube(path: Path, section: dict) -> YouTubeSettings:
    _known_keys(path, "youtube", section, ("lists", "folders", "pages", "template"))
    folders = section.get("folders", False)
    if not isinstance(folders, bool):
        raise ValueError(f"{path}: youtube.folders must be true or false, not {folders!r}")
    lists = section.get("lists")
    if not isinstance(lists, list) or not lists:
        raise ValueError(f"{path}: youtube.lists must be a list of {', '.join(YOUTUBE_LISTS)} or playlist URLs")
    for entry in lists:
        if not isinstance(entry, str) or not (entry.strip() in YOUTUBE_LISTS or _is_playlist(entry.strip())):
            raise ValueError(f"{path}: youtube.lists: {entry!r} is neither {' nor '.join(YOUTUBE_LISTS)} nor a "
                             "playlist's URL")
    return YouTubeSettings(lists=tuple(e.strip() for e in lists), folders=folders,
                           pages=_vault_key(path, "youtube", section, "pages"),
                           template=_vault_key(path, "youtube", section, "template"))


def _vault_key(path: Path, name: str, section: dict, key: str) -> str | None:
    """An optional vault-relative key of one platform's section."""
    return _in_vault(path, f"{name}.{key}", section[key]) if key in section else None


def _in_vault(path: Path, key: str, value) -> str:
    """A folder inside the vault: relative, with forward slashes and no `..`. Returned without a trailing slash."""
    if not isinstance(value, str) or not value.strip().strip("/"):
        raise ValueError(f"{path}: {key} is missing")
    text = value.strip().rstrip("/")
    if "\\" in text:
        raise ValueError(f"{path}: {key} must use forward slashes, not {value!r}")
    if PureWindowsPath(text).drive or text.startswith("/"):
        raise ValueError(f"{path}: {key} must be a folder inside the vault, relative to it, not {value!r}")
    if ".." in PurePosixPath(text).parts:
        raise ValueError(f"{path}: {key} must stay inside the vault, without '..': {value!r}")
    return text


def _settings(path: Path, name: str, cls, section: dict):
    """One table as its dataclass: a str field is a folder inside the vault, a bool field a switch. Unknown keys
    are named, so a typo doesn't pass silently."""
    kinds = {f.name: type(f.default) for f in fields(cls)}
    _known_keys(path, name, section, tuple(kinds))
    values = {}
    for key, value in section.items():
        if kinds[key] is bool:
            if not isinstance(value, bool):
                raise ValueError(f"{path}: {name}.{key} must be true or false, not {value!r}")
            values[key] = value
        else:
            values[key] = _in_vault(path, f"{name}.{key}", value)
    return cls(**values)


def _optional(path: Path, data: dict, name: str, cls):
    """The table's settings, or None when the table is left out (the integration is off)."""
    return _settings(path, name, cls, data[name]) if name in data else None


def _youtube_notes(path: Path, section: dict) -> YouTubeNotesSettings:
    notes = section.get("notes")
    if notes is None:
        raise ValueError(f"{path}: youtube-notes.notes is missing (the folders holding the notes)")
    notes = [notes] if isinstance(notes, str) else notes
    if not isinstance(notes, list) or not notes:
        raise ValueError(f"{path}: youtube-notes.notes must be a folder or a list of folders")
    pages = section.get("pages")
    return YouTubeNotesSettings(notes=tuple(_in_vault(path, "youtube-notes.notes", n) for n in notes),
                                pages=None if pages is None else _in_vault(path, "youtube-notes.pages", pages))


def load_config(path: Path) -> Config:
    if not path.is_file():
        raise FileNotFoundError(f"no instance config at {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")  # -sig: a byte-order mark (PowerShell 5's UTF8) is fine
    except UnicodeDecodeError:
        raise ValueError(f"{path}: not UTF-8 text; save it as UTF-8 (PowerShell 5's `>` writes UTF-16)") from None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{path}: {exc} (paths use forward slashes, as in D:/Media/raw)") from None
    for table in TABLES:
        if not isinstance(data.get(table, {}), dict):
            raise ValueError(f"{path}: [{table}] must be a table")
    section = data.get("paths") or {}
    paths = {key: _absolute(path, f"paths.{key}", section.get(key)) for key in PATH_KEYS}
    if "knap" in section:
        paths["knap"] = _absolute(path, "paths.knap", section["knap"])
    cookies = (data.get("gallery-dl") or {}).get("cookies")
    if not isinstance(cookies, str) or not cookies.strip():
        raise ValueError(f"{path}: gallery-dl.cookies is missing (the browser you're signed in with)")
    return Config(cookies=cookies.strip(),
                  x=_x(path, data["x"]) if "x" in data else None,
                  instagram=_instagram(path, data["instagram"]) if "instagram" in data else None,
                  folders=_settings(path, "vault", VaultFolders, data.get("vault") or {}),
                  wiki=_optional(path, data, "wiki", WikiSettings),
                  people=_optional(path, data, "people", PeopleSettings),
                  domains=_optional(path, data, "domains", DomainSettings),
                  youtube_notes=_youtube_notes(path, data["youtube-notes"]) if "youtube-notes" in data else None,
                  pinterest=_pinterest(path, data["pinterest"]) if "pinterest" in data else None,
                  youtube=_youtube(path, data["youtube"]) if "youtube" in data else None,
                  **paths)


def problems(cfg: Config, platform: str | None = None) -> list[str]:
    """What's missing on disk for this config. `raw` and `state` may not exist yet: the tool makes them.
    For "youtube-notes" and "youtube", each notes folder must exist too: without it, a clipped video would get a second
    page."""
    found = []
    if not cfg.vault.is_dir():
        found.append(f"paths.vault: no folder at {cfg.vault}")
    if not cfg.ffmpeg.is_file():
        found.append(f"paths.ffmpeg: no file at {cfg.ffmpeg}")
    if platform in ("youtube-notes", "youtube") and cfg.youtube_notes is not None and cfg.vault.is_dir():
        found += [f"youtube-notes.notes: no folder at {cfg.in_vault(n)}" for n in cfg.youtube_notes.notes
                  if not cfg.in_vault(n).is_dir()]
    return found


def split_config_arg(argv: list[str]) -> tuple[Path | None, list[str]]:
    """Take `--config PATH` out of the command line; the rest goes to the commands."""
    if "--config" not in argv:
        return None, list(argv)
    i = argv.index("--config")
    if i + 1 >= len(argv):
        raise ValueError("--config needs a path")
    return Path(argv[i + 1]), argv[:i] + argv[i + 2:]
