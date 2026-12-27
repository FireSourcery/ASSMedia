"""pinterest.pins: downloaded pins as saves."""
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from assmedia.core.config import PinterestSettings
from assmedia.pinterest.pins import private, scan
from tests.core.fixtures import config_with
from tests.pinterest.fixtures import make_pin


class ScanTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.cfg = config_with(raw=root / "raw", state=root / "state", vault=root / "vault",
                               pinterest=PinterestSettings("me"))
        self.items = root / "raw" / "Pinterest" / "items"

    def one(self):
        (save,), incomplete = scan(self.cfg)
        self.assertEqual(incomplete, [])
        return save

    def test_a_pin(self):
        folder = make_pin(self.items, "111", ["111_02.mp4", "111_01.jpg"])
        save = self.one()
        self.assertEqual((save.id, save.title, save.lists), ("111", "Night Lamp", ("Gifts, for him",)))
        self.assertEqual(save.files, (folder / "111_01.jpg", folder / "111_02.mp4"))
        self.assertEqual(save.picture, folder / "111_01.jpg")
        self.assertEqual(save.text, "A lamp that glows for hours. #lamp")
        self.assertEqual(save.page_text, "The shop's own words about this lamp.")
        self.assertEqual(save.native["link"], "https://shop.example/lamp")
        self.assertEqual(save.first_seen, date.fromtimestamp(folder.stat().st_ctime))

    def test_html_entities_are_decoded_everywhere(self):
        make_pin(self.items, "111", title="Tom &amp; Jerry", description="Tom &amp; Jerry&#39;s guide", board={"name": "Arts &amp; Crafts"})
        save = self.one()
        self.assertEqual((save.title, save.text, save.lists, save.native["description"]),
                         ("Tom & Jerry", "Tom & Jerry's guide", ("Arts & Crafts",), "Tom & Jerry's guide"))

    def test_missing_fields(self):
        make_pin(self.items, "111", title=" ", grid_title="Grid title", description=None, rich_summary=None, board=None)
        save = self.one()
        self.assertEqual((save.title, save.text, save.page_text, save.lists), ("Grid title", "", "", ()))

    def test_text_blocks_join_the_text_and_sound_is_left_out(self):
        make_pin(self.items, "111", ["111_01.jpg", "111_03.mp3"], {"111_02.txt": "Step one"})
        save = self.one()
        self.assertEqual([f.name for f in save.files], ["111_01.jpg"])
        self.assertEqual(save.text, "A lamp that glows for hours. #lamp\n\nStep one")

    def test_incomplete_pins(self):
        make_pin(self.items, "1", count=2)
        make_pin(self.items, "2", ["2_01.jpg", "2_02.mp4.part"], count=1)
        (self.items / "3").mkdir()
        make_pin(self.items, "4")
        (self.items / "4" / "4.json").write_text("{", encoding="utf-8")
        make_pin(self.items, "5")
        make_pin(self.items, "6")
        (self.items / "6" / "6.json").write_text("[]", encoding="utf-8")
        saves, incomplete = scan(self.cfg)
        self.assertEqual(([s.id for s in saves], incomplete), (["5"], ["1", "2", "3", "4", "6"]))

    def test_a_pin_with_no_files_is_complete(self):
        make_pin(self.items, "111", [])
        self.assertIsNone(self.one().picture)

    def test_blocks_that_are_not_pins(self):
        make_pin(self.items, "1", [], type="story")
        make_pin(self.items, "2", type="pin")
        saves, incomplete = scan(self.cfg)
        self.assertEqual(([s.id for s in saves], incomplete), (["2"], []))

    def test_every_board_gets_a_folder(self):
        """Public or secret, named in the config or not."""
        cfg = replace(self.cfg, pinterest=PinterestSettings("me", boards=("named-board",)))
        for pin_id, name, url, privacy in (("1", "Public", "/me/public/", "public"), ("2", "Named Board", "/me/named-board/", "public"),
                                           ("3", "My Secret", "/me/my-secret/", "secret"), ("4", "Unsure", None, None)):
            make_pin(self.items, pin_id, board={"name": name, "url": url, "privacy": privacy})
        make_pin(self.items, "5", board=None)
        self.assertEqual({s.id: s.folder for s in scan(cfg)[0]},
                         {"1": "Public", "2": "Named Board", "3": "My Secret", "4": "Unsure", "5": ""})

    def test_private_pins(self):
        """Anything not known to be public counts, a pin that's still incomplete too."""
        for pin_id, privacy in (("1", "public"), ("2", "secret"), ("3", None)):
            make_pin(self.items, pin_id, count=1 if pin_id != "2" else 5, board={"name": "B", "privacy": privacy})
        make_pin(self.items, "4", board=None)
        make_pin(self.items, "5")
        (self.items / "5" / "5.json").write_text("{", encoding="utf-8")
        self.assertEqual(private(self.cfg), {"2", "3", "4", "5"})

    def test_nothing_downloaded_yet(self):
        self.assertEqual(scan(self.cfg), ([], []))


if __name__ == "__main__":
    unittest.main()
