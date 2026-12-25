"""Collections of source pages that share the wiki's entity and concept pages: one per platform."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Collection:
    name: str           # "Instagram" | "X" | "Pinterest" | "YouTube"
    pages: Path         # folder of this collection's source pages
    folder: str         # vault-relative folder, for the Base filter in embedded lists
    heading: str        # heading of the embedded list on entity and concept pages
    view_name: str      # name of the embedded cards view
    id_property: str    # page property holding the post id
    items: Path | None  # holds <id>/<id>.json from gallery-dl; None when known only from the vault
    caption_field: str  # JSON field with the post's text
    creators: Path | None  # this platform's username -> person mapping; None when there's none to read
    profile_url: str    # format string for a creator's profile
    item_file: str = "{}.json"         # the item JSON's name, from the post id
    image_property: str = "thumbnail"  # the page property its cards show
    platform: str | None = None        # the pages' `source_platform`, which finds them; None: found by `folder`
    extra: tuple[Path, ...] = ()       # more folders holding this platform's notes, read with their subfolders


def page_id(meta: dict, id_property: str):
    """The id of a page's post: its platform's own property, or `source_id` once the page is migrated
    (scripts/migrate_frontmatter.py)."""
    return meta.get(id_property) or meta.get("source_id")


def instagram(pages: Path, items: Path | None = None, tagging: Path | None = None,
              folder: str = "wiki/sources/Instagram") -> Collection:
    """Instagram saves. Without `items` and `tagging` (no [instagram] section), known from the vault alone."""
    return Collection(name="Instagram", pages=pages, folder=folder,
                      heading="## Instagram saves", view_name="Saves", id_property="shortcode",
                      items=items, caption_field="description",
                      creators=tagging / "creator-people.json" if tagging else None,
                      profile_url="https://www.instagram.com/{}/")


def x(pages: Path, items: Path | None = None, tagging: Path | None = None,
      folder: str = "wiki/sources/X") -> Collection:
    """X bookmarks. Instagram's own runs pass only `pages`: they learn about X from the vault alone."""
    return Collection(name="X", pages=pages, folder=folder, heading="## X bookmarks",
                      view_name="Bookmarks", id_property="tweet_id", items=items, caption_field="content",
                      creators=tagging / "creator-people.json" if tagging else None,
                      profile_url="https://x.com/{}")


def pinterest(pages: Path, items: Path | None = None, tagging: Path | None = None,
              folder: str = "wiki/sources/Pinterest") -> Collection:
    """Pinterest pins, from an account's All Pins feed."""
    return Collection(name="Pinterest", pages=pages, folder=folder, heading="## Pinterest saves", view_name="Saves",
                      id_property="source_id", items=items, caption_field="description",
                      creators=tagging / "creator-people.json" if tagging else None,
                      profile_url="https://www.pinterest.com/{}/", image_property="cover", platform="Pinterest")


def youtube(pages: Path, items: Path | None = None, tagging: Path | None = None,
            folder: str = "wiki/sources/YouTube", extra: tuple[Path, ...] = ()) -> Collection:
    """An account's saved YouTube videos, and in `extra` the clipped notes converted to the same frontmatter."""
    return Collection(name="YouTube", pages=pages, folder=folder, heading="## YouTube saves", view_name="Saves",
                      id_property="source_id", items=items, caption_field="description",
                      creators=tagging / "creator-people.json" if tagging else None,
                      profile_url="https://www.youtube.com/{}", item_file="{}.info.json", image_property="cover",
                      platform="YouTube", extra=extra)


def collections_of(p) -> tuple[Collection, ...]:
    """The collections a Paths object carries; Instagram alone (from p.pages) when it carries none."""
    return tuple(getattr(p, "collections", ()) or ()) or (instagram(p.pages, p.items, p.tagging),)
