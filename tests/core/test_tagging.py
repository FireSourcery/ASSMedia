"""core.tagging: Claude's tags onto pages that exist already, filling only what is empty."""
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from assmedia.core.collection import youtube
from assmedia.core.saves import Save
from assmedia.core.tagging import cmd_tag_apply, cmd_tag_export
from assmedia.core.yamlfm import split
from tests.core.fixtures import make_paths

TODAY = date(2026, 12, 23)
PAGE = '''---
source_id: "{code}"
title: "Night Lamp"
source_author: "{author}"
source_author_name: "Lamp & Co"
media: "photo"
lists:
  - "Gifts"
hashtags: []
description: "{description}"
people: []
subjects: []
themes: []
domain: []
tagged:{tagged}
---
> the text

My own words.
'''
SCRIPT_LINE = "A lamp that glows for hours."


class TaggingCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        p = make_paths(self.root)
        self.clips = p.vault / "Clips"
        self.p = replace(p, collections=(youtube(p.pages, p.items, p.tagging, extra=(self.clips,)),))
        self.p.domains.mkdir(parents=True)
        (self.p.domains / "Coding.domain.md").write_text("", encoding="utf-8")
        self.saves = {}

    def page(self, code="v1", name=None, folder=None, *, edit=lambda text: text, **fields) -> Path:
        values = {"code": code, "author": "lampco", "description": SCRIPT_LINE, "tagged": "", **fields}
        path = (folder or self.p.pages) / f"{name or code}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(edit(PAGE.format(**values)).encode("utf-8"))
        self.saves[code] = Save(id=code, native={"auto_alt_text": "a guess"}, title="Night Lamp",
                                text=SCRIPT_LINE + "\nMore of it.", files=(), lists=("Gifts",), first_seen=TODAY)
        return path

    def apply(self, entries) -> tuple[dict, list[str]]:
        path = self.root / "tags.json"
        path.write_text(json.dumps(entries), encoding="utf-8")
        return cmd_tag_apply(self.p, self.saves, path, TODAY)

    @staticmethod
    def meta(path: Path) -> dict:
        return split(path.read_text(encoding="utf-8"))[0]


class ExportTests(TaggingCase):
    def export(self, limit=150) -> list[dict]:
        return json.loads(cmd_tag_export(self.p, self.saves, "b1", limit).read_text(encoding="utf-8"))

    def test_pages_with_tagged_empty(self):
        self.page("v1")
        self.page("v2", tagged=" 2026-12-01")
        self.page("v3", folder=self.clips / "Topic")
        unconverted = self.clips / "old.md"
        unconverted.write_text('---\nvideo_id: "v4"\n---\n', encoding="utf-8")
        rows = self.export()
        self.assertEqual(sorted(r["id"] for r in rows), ["v1", "v3"])
        row = next(r for r in rows if r["id"] == "v1")
        self.assertEqual(row, {"id": "v1", "page": "v1", "title": "Night Lamp", "author": "lampco",
                               "author_name": "Lamp & Co", "text": SCRIPT_LINE + "\nMore of it.", "lists": ["Gifts"],
                               "hashtags": [], "media": "photo", "description": SCRIPT_LINE})
        self.assertNotIn("a guess", json.dumps(rows))

    def test_a_note_without_a_download_gives_its_description(self):
        self.page("v1")
        self.saves.clear()
        self.assertEqual(self.export()[0]["text"], SCRIPT_LINE)

    def test_the_linked_pages_text(self):
        self.page("v1")
        self.saves["v1"] = replace(self.saves["v1"], page_text="What the shop says.")
        self.assertEqual(self.export()[0]["page_text"], "What the shop says.")

    def test_limit(self):
        for code in ("a", "b", "c"):
            self.page(code)
        self.assertEqual(len(self.export(limit=2)), 2)


class ApplyTests(TaggingCase):
    def test_fills_only_empty_properties(self):
        path = self.page(edit=lambda t: t.replace("subjects: []", 'subjects:\n  - "[[My Subject]]"'))
        counts, messages = self.apply({"v1": {"people": ["Ann Lee"], "subjects": ["Lamps"], "themes": ["Home decor"],
                                              "domain": ["coding"]}})
        meta = self.meta(path)
        self.assertEqual((meta["people"], meta["subjects"], meta["themes"], meta["domain"], meta["tagged"]),
                         (["[[Ann Lee]]"], ["[[My Subject]]"], ["[[Home decor]]"], ["[[Coding.domain]]"], "2026-12-23"))
        self.assertEqual((counts, messages), ({"tagged": 1, "skipped": 0, "rejected": 0, "nothing_to_tag": 0}, []))

    def test_replaces_only_the_scripts_description(self):
        mine, theirs, kept, empty = (self.page("v1"), self.page("v2", description="My own line."), self.page("v3"),
                                     self.page("v4", description=""))
        self.apply({"v1": {"description": "Better."}, "v2": {"description": "Better."}, "v3": {"subjects": ["Lamps"]},
                    "v4": {"description": "Better."}})
        self.assertEqual([self.meta(p)["description"] for p in (mine, theirs, kept, empty)],
                         ["Better.", "My own line.", SCRIPT_LINE, "Better."])

    def test_replaces_a_description_the_web_clipper_cut(self):
        cut, whole = self.page("v1", description="A lamp that glows for hou..."), self.page("v2", description="A lamp")
        self.apply({"v1": {"description": "Better."}, "v2": {"description": "Better."}})
        self.assertEqual([self.meta(p)["description"] for p in (cut, whole)], ["Better.", "A lamp"])

    def test_leaves_every_other_line(self):
        for ending in ("\n", "\r\n"):
            with self.subTest(ending=ending):
                path = self.page(edit=lambda t: "\ufeff" + t.replace("\n", ending))
                before = path.read_bytes().decode("utf-8").split(ending)
                self.apply({"v1": {"subjects": ["Lamps"]}})
                after = path.read_bytes().decode("utf-8").split(ending)
                self.assertEqual([row for row in before if row not in after], ["subjects: []", "tagged:"])
                self.assertEqual([row for row in after if row not in before],
                                 ["subjects:", '  - "[[Lamps]]"', "tagged: 2026-12-23"])

    def test_a_bad_name_leaves_the_page_untagged(self):
        path = self.page()
        before = path.read_bytes()
        for entry in ({"people": ["a/b"]}, {"domain": ["Cooking"]}):
            counts, messages = self.apply({"v1": entry})
            self.assertEqual((counts["rejected"], counts["tagged"], path.read_bytes()), (1, 0, before))
            self.assertTrue(messages[0].startswith("v1:"), messages)

    def test_a_property_that_cannot_be_read_safely_leaves_the_page_untagged(self):
        path = self.page(edit=lambda t: t.replace(f'description: "{SCRIPT_LINE}"', "description:\n  My own words, on their own line."))
        before = path.read_bytes()
        counts, messages = self.apply({"v1": {"description": "Better.", "subjects": ["Lamps"]}})
        self.assertEqual((counts["rejected"], path.read_bytes()), (1, before))
        self.assertIn("My own words", messages[0])

    def test_an_edit_made_meanwhile_is_kept(self):
        from unittest import mock
        path = self.page()

        def slow(p):
            path.write_text(path.read_text(encoding="utf-8").replace("subjects: []", 'subjects:\n  - "[[Mine]]"'), encoding="utf-8")
            return {}
        with mock.patch("assmedia.core.tagging.load_creators", slow):
            self.apply({"v1": {"subjects": ["Lamps"]}})
        self.assertEqual(self.meta(path)["subjects"], ["[[Mine]]"])

    def test_an_id_without_a_page(self):
        counts, messages = self.apply({"nope": {}})
        self.assertEqual(counts["rejected"], 1)
        self.assertIn("nope", messages[0])

    def test_a_title_in_the_tags_is_refused(self):
        path = self.page()
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "v1.*title"):
            self.apply({"v1": {"title": "A better name"}})
        self.assertEqual(path.read_bytes(), before)

    def test_empty_tags_still_mark_the_page(self):
        path = self.page()
        counts, _ = self.apply({"v1": {}})
        self.assertEqual((counts["nothing_to_tag"], self.meta(path)["tagged"]), (1, "2026-12-23"))
        self.assertEqual(self.apply({"v1": {"subjects": ["Lamps"]}})[0]["skipped"], 1)
        self.assertEqual(self.meta(path)["subjects"], [])

    def test_creators(self):
        first, second = self.page("v1"), self.page("v2")
        _, messages = self.apply({"v1": {"creator_person": "Ann Lee"}, "v2": {"creator_person": "Annie"}})
        self.assertEqual((self.meta(first)["people"], self.meta(second)["people"]), (["[[Ann Lee]]"], ["[[Ann Lee]]"]))
        self.assertEqual(json.loads((self.p.tagging / "creator-people.json").read_text(encoding="utf-8")), {"lampco": "Ann Lee"})
        self.assertIn("already mapped", messages[0])

    def test_a_creator_needs_an_account(self):
        path = self.page(author="")
        _, messages = self.apply({"v1": {"creator_person": "Ann Lee"}})
        self.assertEqual(self.meta(path)["people"], [])
        self.assertIn("no source_author", messages[0])
        self.assertFalse((self.p.tagging / "creator-people.json").exists())

    def test_names_take_the_vaults_spelling(self):
        self.p.concepts.mkdir(parents=True)
        (self.p.concepts / "Home Decor.md").write_text("", encoding="utf-8")
        path = self.page()
        self.apply({"v1": {"themes": ["home decor"]}})
        self.assertEqual(self.meta(path)["themes"], ["[[Home Decor]]"])


if __name__ == "__main__":
    unittest.main()
