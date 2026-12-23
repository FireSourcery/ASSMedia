"""core.saves and core.savecli: the pages stage every templated platform shares."""
import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest import mock

from assmedia.core import savecli
from assmedia.core.config import PinterestSettings
from assmedia.core.saves import Platform, Save, cmd_pages, media_kind, tool_values
from assmedia.core.template import Property, Rendered, Template, TemplateError
from assmedia.core.thumbs import ThumbError
from assmedia.core.yamlfm import split
from tests.core.fixtures import config_with, make_paths, write_note

TODAY = date(2026, 12, 23)
TEMPLATE = Template("{{title}}", (Property("source_id", "{{id}}", "text"), Property("title", "{{title}}", "text"),
                                  Property("lists", "{{tool.lists}}", "multitext"),
                                  Property("cover", "{{tool.cover}}", "text")), "# {{noteName}}\n\n{{tool.text}}")


def fake_render(t, records, knap, work):
    """What Knap gives for TEMPLATE, without Knap."""
    return [Rendered(r["title"], [("source_id", r["id"]), ("title", r["title"]), ("lists", r["tool"]["lists"]),
                                  ("cover", r["tool"]["cover"] or None)], f"# {r['noteName']}\n\n{r['tool']['text']}")
            for r in records]


def fake_thumb(source, out_path, ffmpeg, label, width=360):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"jpg")
    return out_path


class SavesCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.p = make_paths(self.root)
        for target, fake in (("assmedia.core.saves.render", fake_render), ("assmedia.core.saves.make_thumb_file", fake_thumb)):
            patch = mock.patch(target, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def save(self, code="111", title="Lamp", files=("_01.jpg",), **fields) -> Save:
        paths = tuple(self.p.items / code / f"{code}{f}" for f in files)
        values = dict(id=code, native={"id": code, "title": title}, title=title, text="some text", files=paths, lists=(),
                      first_seen=TODAY, picture=paths[0] if paths else None)
        return Save(**{**values, **fields})

    def pages(self, *saves, noted=None, **kwargs):
        self.lines = []
        return cmd_pages(self.p, list(saves), TEMPLATE, Path("knap"), TODAY, noted=noted or {}, out=self.lines.append, **kwargs)

    def names(self) -> list[str]:
        return sorted(md.name for md in self.p.pages.glob("*.md")) if self.p.pages.exists() else []


class ToolValueTests(SavesCase):
    def test_media_kind(self):
        self.assertEqual(media_kind(self.save()), "photo")
        self.assertEqual(media_kind(self.save(files=("_01.mp4",))), "video")
        self.assertEqual(media_kind(self.save(files=("_01.jpg", "_02.mp4"))), "carousel")
        self.assertEqual(media_kind(self.save(files=())), "text")
        self.assertEqual(media_kind(self.save(files=(), kind="video")), "video")

    def test_values_of_a_photo(self):
        got = tool_values(self.save(lists=("A", "B"), text="Line one of the text here.\n#tag"), self.p, TODAY)
        items, thumbs = self.p.items_url, self.p.thumbs_url
        self.assertEqual(got, {
            "media": "photo", "lists": ["A", "B"], "first_seen": "2026-12-23", "today": "2026-12-23",
            "cover": f"{thumbs}/111.jpg", "banner": f"{items}/111/111_01.jpg", "media_lines": f"![]({items}/111/111_01.jpg)",
            "text": "> Line one of the text here.\n> \\#tag", "summary": "Line one of the text here."})

    def test_values_of_a_video(self):
        got = tool_values(self.save(files=("_01.mp4",), embed="![](https://y.t/1)", text=""), self.p, TODAY)
        self.assertEqual(got["banner"], f"{self.p.thumbs_url}/111.banner.jpg")
        self.assertEqual(got["media_lines"], '<video controls preload="metadata" '
                         f'src="{self.p.items_url}/111/111_01.mp4"></video>\n\n![](https://y.t/1)')
        self.assertEqual((got["text"], got["summary"]), ("*(no text)*", ""))

    def test_no_picture(self):
        got = tool_values(self.save(files=()), self.p, TODAY)
        self.assertEqual((got["cover"], got["banner"], got["media_lines"]), ("", "", ""))


class PagesTests(SavesCase):
    def test_a_page_is_written_with_its_final_name(self):
        self.assertEqual(self.pages(self.save(title="What? A lamp"))["created"], 1)
        meta, body = split((self.p.pages / "What A lamp.md").read_text(encoding="utf-8"))
        self.assertEqual((meta["title"], meta["source_id"]), ("What? A lamp", "111"))
        self.assertEqual(body, "\n# What A lamp\n\n> some text\n")

    def test_same_name_twice_in_one_run(self):
        self.assertEqual(self.pages(self.save("111", "Lamp"), self.save("222", "lamp"))["created"], 2)
        self.assertEqual(self.names(), ["Lamp.md", "lamp - 222.md"])

    def test_a_name_taken_elsewhere_in_the_vault(self):
        write_note(self.p.vault / "Notes", "Lamp", {})
        self.pages(self.save())
        self.assertEqual(self.names(), ["Lamp - 111.md"])

    def test_a_second_run_writes_only_what_is_missing(self):
        saves = self.save("111", "One"), self.save("222", "Two")
        self.pages(*saves)
        kept = self.p.pages / "Two.md"
        kept.write_bytes(kept.read_bytes() + b"my own words\n")
        before = kept.read_bytes()
        (self.p.pages / "One.md").unlink()
        counts = self.pages(*saves)
        self.assertEqual((counts["created"], counts["skipped"], counts["updated"]), (1, 1, 0))
        self.assertEqual(kept.read_bytes(), before)

    def test_noted_ids_get_no_page(self):
        counts = self.pages(self.save(), noted={"111": Path("a note.md")})
        self.assertEqual((counts["created"], counts["noted"], self.names()), (0, 1, []))

    def test_joining_a_list_adds_only_its_name(self):
        self.pages(self.save(lists=("A",)))
        page = self.p.pages / "Lamp.md"
        text = page.read_text(encoding="utf-8").replace('title: "Lamp"', 'title: "My own title"').replace("\n", "\r\n")
        page.write_bytes(text.encode("utf-8"))
        counts = self.pages(self.save(lists=("A", "B")))
        self.assertEqual(counts["updated"], 1)
        self.assertEqual(page.read_bytes().decode("utf-8"), text.replace('  - "A"\r\n', '  - "A"\r\n  - "B"\r\n'))
        self.assertEqual(self.pages(self.save(lists=("B",)))["updated"], 0)  # leaving a list removes nothing

    def test_a_page_that_cannot_be_read_safely_is_named_and_left(self):
        page = write_note(self.p.pages, "Lamp", {"source_id": "111", "lists": ["A", "B"]})
        page.write_text(page.read_text(encoding="utf-8").replace('  - "A"\n', '  - "A"\n  # mine\n'), encoding="utf-8")
        before = page.read_bytes()
        self.assertEqual(self.pages(self.save(lists=("A", "B", "C")))["updated"], 0)
        self.assertEqual(page.read_bytes(), before)
        self.assertTrue(any("Lamp" in line and "# mine" in line for line in self.lines), self.lines)

    def test_a_byte_order_mark_stays_first(self):
        page = write_note(self.p.pages, "Lamp", {"source_id": "111", "lists": ["A"]})
        page.write_bytes(b"\xef\xbb\xbf" + page.read_bytes())
        top = lambda text, save: text.replace("---\n", "---\nPLAYER\n", 2) if text.startswith("---") else "PLAYER " + text
        self.pages(self.save(lists=("A", "B")), refresh=top)
        self.assertTrue(page.read_bytes().startswith(b"\xef\xbb\xbf---"), page.read_bytes()[:30])

    def test_a_page_moved_into_a_subfolder_is_still_its_page(self):
        write_note(self.p.pages / "Favorites", "Lamp", {"source_id": "111"})
        counts = self.pages(self.save())
        self.assertEqual((counts["created"], counts["skipped"]), (0, 1))

    def test_a_template_must_give_the_posts_id(self):
        def no_id(t, records, knap, work):
            return [Rendered(r["title"], [("title", r["title"])], "") for r in records]
        with mock.patch("assmedia.core.saves.render", no_id), self.assertRaisesRegex(TemplateError, "source_id"):
            self.pages(self.save())
        self.assertEqual(self.names(), [])

    def test_a_page_goes_in_its_lists_folder(self):
        self.pages(self.save("1", "One", folder="Best of: 2026/7"), self.save("2", "Two", folder="..."), self.save("3", "Three"))
        self.assertEqual(sorted(md.relative_to(self.p.pages).as_posix() for md in self.p.pages.rglob("*.md")),
                         ["Best of 2026 7/One.md", "Three.md", "Two.md"])
        self.assertEqual(self.pages(self.save("1", "One", folder="Renamed"))["skipped"], 1)

    def test_a_dry_run_names_the_folder(self):
        self.pages(self.save("1", "One", folder="Best"), dry_run=True)
        self.assertIn("  Best/One", self.lines)

    def test_a_page_without_lists_gets_none(self):
        write_note(self.p.pages, "Lamp", {"source_id": "111"})
        self.assertEqual(self.pages(self.save(lists=("A",)))["updated"], 0)

    def test_refresh_changes_an_existing_page(self):
        self.pages(self.save())
        add = lambda text, save: text if "PLAYER" in text else text + "PLAYER\n"
        self.assertEqual(self.pages(self.save(), refresh=add)["updated"], 1)
        self.assertEqual(self.pages(self.save(), refresh=add)["updated"], 0)

    def test_dry_run_writes_nothing(self):
        self.pages(self.save("111", "One", lists=("A",)))
        before = {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        counts = self.pages(self.save("111", "One", lists=("A", "B")), self.save("222", "Two"), dry_run=True)
        self.assertEqual((counts["created"], counts["updated"]), (1, 1))
        self.assertEqual({f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()}, before)
        self.assertIn("Two", "\n".join(self.lines))
        self.assertIn('source_id: "222"', "\n".join(self.lines))

    def test_limit(self):
        self.assertEqual(self.pages(self.save("1", "A"), self.save("2", "B"), self.save("3", "C"), limit=2)["created"], 2)

    def test_a_failed_thumbnail_still_gives_a_page(self):
        with mock.patch("assmedia.core.saves.make_thumb_file", side_effect=ThumbError("111: no thumbnail")):
            counts = self.pages(self.save())
        self.assertEqual((counts["created"], counts["thumb_failed"]), (1, 1))
        self.assertIsNone(split((self.p.pages / "Lamp.md").read_text(encoding="utf-8"))[0]["cover"])


class CommandTests(SavesCase):
    def setUp(self):
        super().setUp()
        (self.root / "vault").mkdir(exist_ok=True)
        self.knap = self.root / "knap.cmd"
        self.knap.write_bytes(b"")
        self.cfg = config_with(raw=self.root / "raw", state=self.root / "state", vault=self.root / "vault", knap=self.knap,
                               pinterest=PinterestSettings("me", pages="Pins"))
        self.template = self.write_template("{{title}}")
        self.platform = Platform("pinterest", self.template, lambda cfg: ([self.save()], ["999"]))

    def write_template(self, name_format: str, folder: Path | None = None) -> Path:
        path = (folder or self.root) / "template.json"
        path.write_text(json.dumps({"noteNameFormat": name_format, "properties": [], "noteContentFormat": ""}), encoding="utf-8")
        return path

    def run_cli(self, *argv, cfg=None) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = savecli.main(list(argv), cfg or self.cfg, self.platform)
        return code, out.getvalue()

    def test_pages(self):
        code, out = self.run_cli("pages")
        self.assertEqual(code, 0)
        self.assertIn("created 1", out)
        self.assertIn("999", out)
        self.assertTrue((self.root / "vault" / "Pins" / "Lamp.md").is_file())

    def test_pending(self):
        self.assertIn("1 without a page, 1 incomplete: 999", self.run_cli("pending")[1])
        self.run_cli("pages")
        self.assertIn("0 without a page, 1 incomplete: 999", self.run_cli("pending")[1])

    def test_unknown_template_field_stops(self):
        self.write_template("{{titel}}")
        code, out = self.run_cli("pages")
        self.assertEqual((code, (self.root / "vault" / "Pins").exists()), (2, False))
        self.assertIn("titel", out)
        self.assertEqual(self.run_cli("pages", "--allow-unknown")[0], 0)

    def test_the_vaults_own_template_wins(self):
        self.write_template("{{mine}}", self.root / "vault")
        cfg = replace(self.cfg, pinterest=PinterestSettings("me", template="template.json"))
        self.assertIn("mine", self.run_cli("pages", cfg=cfg)[1])

    def test_a_missing_knap_is_named(self):
        self.knap.unlink()
        code, out = self.run_cli("pages")
        self.assertEqual(code, 2)
        self.assertIn("knap", out)

    def test_tag_export_and_apply(self):
        self.run_cli("pages")
        clipped = replace(self.save("222", "Clipped"), text="From its own download.")
        write_note(self.root / "vault" / "Pins", "Clipped", {"source_id": "222"})
        self.platform = replace(self.platform, extra_saves=lambda cfg: [clipped])
        code, out = self.run_cli("tag-export", "b1", "--limit", "5")
        rows = json.loads((self.root / "state" / "Pinterest" / "build" / "export" / "b1.json").read_text(encoding="utf-8"))
        self.assertEqual((code, {r["id"]: r["text"] for r in rows}), (0, {"111": "some text", "222": "From its own download."}))
        self.assertIn("exported 2", out)
        tags = self.root / "tags.json"
        tags.write_text(json.dumps({"111": {"subjects": ["Lamps"]}, "999": {}}), encoding="utf-8")
        code, out = self.run_cli("tag-apply", str(tags))
        self.assertEqual(code, 1)  # one id was rejected
        self.assertIn("tagged 1, skipped 0, rejected 1", out)
        self.assertIn("999", out)

    def test_private_pages_are_left_out_of_the_export(self):
        self.run_cli("pages")
        write_note(self.root / "vault" / "Pins", "Open", {"source_id": "222"})
        self.platform = replace(self.platform, private=lambda cfg: {"111"})
        exported = self.root / "state" / "Pinterest" / "build" / "export" / "b1.json"
        code, out = self.run_cli("tag-export", "b1", "--limit", "1")
        self.assertEqual((code, [r["id"] for r in json.loads(exported.read_text(encoding="utf-8"))]), (0, ["222"]))
        self.assertIn("1 private page left out", out)
        self.run_cli("tag-export", "b1", "--private")
        self.assertEqual({r["id"] for r in json.loads(exported.read_text(encoding="utf-8"))}, {"111", "222"})

    def test_concept_commands_need_the_wiki(self):
        self.assertEqual(self.run_cli("concepts-plan", "a", cfg=replace(self.cfg, wiki=None))[0], 2)
        self.assertEqual(json.loads(self.run_cli("vocab")[1])["linked"], {})


if __name__ == "__main__":
    unittest.main()
