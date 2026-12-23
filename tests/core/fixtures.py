"""Helpers shared by the core tests and the platforms' tests."""
import json
import shutil
from pathlib import Path

from assmedia.core.config import (Config, DomainSettings, InstagramSettings, PeopleSettings, PinterestSettings,
                                  VaultFolders, WikiSettings, XSettings, YouTubeNotesSettings, YouTubeSettings,
                                  default_config_path, load_config)

_UNSET = object()


def knap_program() -> Path | None:
    """Knap, for the tests that render for real: the instance config's, else the one on PATH, else None."""
    path = default_config_path()
    try:
        found = load_config(path).knap if path.is_file() else None
    except ValueError:
        found = None
    if found is None and (on_path := shutil.which("knap")):
        found = Path(on_path)
    return found if found is not None and found.is_file() else None


def config_with(raw="D:/m/raw", state="D:/m/state", vault="D:/v", ffmpeg="D:/tools/ffmpeg.exe",
                cookies="firefox", x=_UNSET, instagram=_UNSET, folders: VaultFolders | None = None,
                wiki=_UNSET, people=_UNSET, domains=_UNSET,
                youtube_notes: YouTubeNotesSettings | None = None, pinterest: PinterestSettings | None = None,
                youtube: YouTubeSettings | None = None, knap: Path | None = None) -> Config:
    """A Config with no file behind it: both platforms and every vault integration set up, with their defaults.
    Pass x=None, instagram=None, wiki=None, people=None or domains=None for no section. `folders` is the [vault]
    table (the default when left out), `youtube_notes` the [youtube-notes] one. `pinterest`, `youtube` and `knap` are
    left out unless given."""
    return Config(raw=Path(raw), state=Path(state), vault=Path(vault), ffmpeg=Path(ffmpeg), cookies=cookies,
                  x=XSettings(own_accounts=frozenset({"me"})) if x is _UNSET else x,
                  instagram=(InstagramSettings(saved_account="me")
                             if instagram is _UNSET else instagram),
                  folders=folders or VaultFolders(),
                  wiki=WikiSettings() if wiki is _UNSET else wiki,
                  people=PeopleSettings() if people is _UNSET else people,
                  domains=DomainSettings() if domains is _UNSET else domains,
                  youtube_notes=youtube_notes, pinterest=pinterest, youtube=youtube, knap=knap)


def write_note(folder: Path, name: str, props: dict, body: str = "") -> Path:
    """Write <folder>/<name>.md with simple frontmatter (lists as Obsidian-style block lists)."""
    lines = ["---"]
    for key, value in props.items():
        if isinstance(value, list):
            lines.append(f"{key}:" if value else f"{key}: []")
            lines.extend(f'  - "{item}"' for item in value)
        else:
            lines.append(f'{key}: "{value}"')
    lines.append("---")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.md"
    path.write_text("\n".join(lines) + "\n" + body, encoding="utf-8")
    return path


DEFAULT_POST = {
    "post_url": "https://www.instagram.com/p/{sc}/",
    "username": "someone",
    "fullname": "Some One",
    "post_date": "2026-11-06 20:02:52",
    "description": "a caption",
    "tags": ["#tag"],
}




def make_post_folder(root: Path, shortcode: str, files: list[str],
                     data: dict | None = None, drop: tuple[str, ...] = ()) -> Path:
    """Write <root>/<sc>/<sc>.json plus empty media files; `drop` removes default keys."""
    folder = root / shortcode
    folder.mkdir(parents=True, exist_ok=True)
    payload = {k: (v.format(sc=shortcode) if isinstance(v, str) else v)
               for k, v in DEFAULT_POST.items()}
    payload["post_shortcode"] = shortcode
    payload.update(data or {})
    for key in drop:
        payload.pop(key, None)
    (folder / f"{shortcode}.json").write_text(json.dumps(payload), encoding="utf-8")
    for name in files:
        (folder / name).write_bytes(b"")
    return folder


ITEMS_URL = "file:///D:/m/raw/Instagram/items"
THUMBS_URL = "file:///D:/m/raw/Instagram/thumbs"


def make_paths(root: Path, **overrides):
    """Paths for a temporary instance: the vault in root/vault, the instance folders in root."""
    from assmedia.core.paths import Paths
    vault = root / "vault"
    base = dict(vault=vault, wiki=vault / "wiki", items=root / "items", pages=vault / "pages",
                entities=vault / "entities", concepts=vault / "concepts", people=vault / "People",
                domains=vault / "Domains", thumbs_dir=root / "thumbs",
                tagging=root / "tagging", build=root / "build", ffmpeg=root / "no-ffmpeg.exe", thumb_mode="external",
                items_url=ITEMS_URL, thumbs_url=THUMBS_URL)
    return Paths(**{**base, **overrides})
