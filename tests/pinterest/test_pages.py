"""A pin through the shipped template and Knap: the whole page."""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from assmedia.core.config import PinterestSettings
from assmedia.core.savecli import save_paths
from assmedia.core.saves import cmd_pages
from assmedia.core.template import load_template, tidy, unknown_fields
from assmedia.pinterest.cli import PLATFORM
from assmedia.pinterest.pins import scan
from tests.core.fixtures import config_with, knap_program
from tests.core.test_saves import fake_thumb
from tests.pinterest.fixtures import PIN, make_pin

KNAP = knap_program()
PAGE = '''---
type: "source"
source_platform: "Pinterest"
source_id: "111"
source_url: "https://www.pinterest.com/pin/111/"
title: "Night Lamp"
source_author: "lampco"
source_author_name: "Lamp & Co"
published:
saved: 2026-11-30
media: "photo"
lists:
  - "Gifts, for him"
link: "https://shop.example/lamp"
pinned: false
cover: "{raw}/thumbs/111.jpg"
banner: "{raw}/items/111/111_01.jpg"
description: "A lamp that glows for hours."
people: []
subjects: []
themes: []
domain: []
tagged:
online: true
created: 2026-12-23
tags:
  - "source"
  - "pinterest"
created_by: "claude"
---

# Night Lamp (lampco)

![]({raw}/items/111/111_01.jpg)

> A lamp that glows for hours. \\#lamp
'''


class ShippedTemplateTests(unittest.TestCase):
    def test_every_field_it_names_exists(self):
        self.assertEqual(unknown_fields(load_template(PLATFORM.template), [tidy(PIN)]), [])


@unittest.skipUnless(KNAP, "Knap isn't installed")
class PageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.cfg = config_with(raw=root / "raw", state=root / "state", vault=root / "vault", pinterest=PinterestSettings("me"))
        self.items = root / "raw" / "Pinterest" / "items"

    def build(self) -> dict[str, str]:
        p = save_paths(self.cfg, "pinterest")
        with mock.patch("assmedia.core.saves.make_thumb_file", fake_thumb):
            cmd_pages(p, scan(self.cfg)[0], load_template(PLATFORM.template), KNAP, date(2026, 12, 23), noted={}, out=lambda _: None)
        return {md.stem: md.read_text(encoding="utf-8") for md in p.pages.rglob("*.md")}

    def test_the_whole_page(self):
        make_pin(self.items, "111")
        self.assertEqual(self.build(), {"Night Lamp (lampco)": PAGE.format(raw=self.items.parent.as_uri())})

    def test_a_page_goes_in_its_boards_folder(self):
        make_pin(self.items, "111")
        make_pin(self.items, "222", title="Loose", board=None)
        self.build()
        pages = save_paths(self.cfg, "pinterest").pages
        self.assertEqual(sorted(md.relative_to(pages).as_posix() for md in pages.rglob("*.md")),
                         ["Gifts, for him/Night Lamp (lampco).md", "Loose (lampco).md"])

    def test_a_pin_of_my_own_names_no_author(self):
        """Pinterest gives the account itself as the creator of a pin it made from a web page."""
        me = {"username": "me", "full_name": "My Name"}
        make_pin(self.items, "1", title="Mine", native_creator=me, pinner=me)
        make_pin(self.items, "2", title="Hers", pinner=me)
        pages = self.build()
        self.assertEqual(sorted(pages), ["Hers (lampco)", "Mine"])
        self.assertIn("\nsource_author:\nsource_author_name:\n", pages["Mine"])
        self.assertIn('\nsource_author: "lampco"\nsource_author_name: "Lamp & Co"\n', pages["Hers (lampco)"])

    def test_names_fall_back_in_order(self):
        blank = dict(title="", grid_title="", native_creator=None)
        make_pin(self.items, "1", title="", grid_title="Grid", native_creator=None)
        make_pin(self.items, "2", **blank, description="First line\nSecond line")
        make_pin(self.items, "3", **blank, description="")
        make_pin(self.items, "4", **blank, description="", auto_alt_text=None)
        pages = self.build()
        self.assertEqual(sorted(pages), ["First line", "Gifts, for him", "Grid", "a lamp on a table"])
        self.assertIn('\ndescription: "The shop\'s own words about this lamp."\n', pages["a lamp on a table"])


if __name__ == "__main__":
    unittest.main()
