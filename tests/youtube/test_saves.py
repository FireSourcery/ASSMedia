"""youtube.saves: an account's recorded videos as saves, and their pages."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from assmedia.core.config import YouTubeNotesSettings, YouTubeSettings
from assmedia.core.savecli import save_paths
from assmedia.core.saves import cmd_pages, tool_values
from assmedia.core.template import load_template, tidy, unknown_fields
from assmedia.youtube import cli
from assmedia.youtube.download import lists_dir, record_list
from assmedia.youtube.saves import PLATFORM, extra_saves, noted, refresh, scan
from tests.core.fixtures import config_with, knap_program, write_note
from tests.core.test_saves import fake_thumb

KNAP = knap_program()
A, B = "AAAAAAAAAAA", "-BBBBBBBBBB"
INFO = {"title": "Night Drive: Part 1", "channel": "Drive Co", "uploader_id": "@driveco", "upload_date": "20100304",
        "description": "FOLLOW US:\nhttps://x.y\nA long drive through the city at night. #drive", "tags": ["night, city", "cars"],
        "duration": 628, "duration_string": "10:28", "webpage_url": f"https://www.youtube.com/watch?v={A}",
        "categories": ["Autos & Vehicles"], "live_status": "not_live"}
EMBED = f"![](https://www.youtube.com/watch?v={A})"
PAGE = '''---
type: "source"
source_platform: "YouTube"
source_id: "AAAAAAAAAAA"
source_url: "https://www.youtube.com/watch?v=AAAAAAAAAAA"
title: "Night Drive: Part 1"
source_author: "@driveco"
source_author_name: "Drive Co"
published: 2010-03-04
saved: 2026-12-01
media: "video"
duration: "10:28"
lists:
  - "Liked videos"
  - "Watch later"
hashtags:
  - "night, city"
  - "cars"
pinned: false
cover: "{raw}/thumbs/AAAAAAAAAAA.jpg"
banner: "{raw}/items/AAAAAAAAAAA/AAAAAAAAAAA.jpg"
description: "A long drive through the city at night."
people: []
subjects: []
themes: []
domain: []
tagged:
online: true
created: 2026-12-23
tags:
  - "source"
  - "youtube"
created_by: "claude"
---

<video controls preload="metadata" src="{raw}/items/AAAAAAAAAAA/AAAAAAAAAAA.mp4"></video>

![](https://www.youtube.com/watch?v=AAAAAAAAAAA)

> FOLLOW US:
> https://x.y
> A long drive through the city at night. \\#drive
'''


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.cfg = config_with(raw=root / "raw", state=root / "state", vault=root / "vault", youtube=YouTubeSettings(("liked",)),
                               youtube_notes=YouTubeNotesSettings(notes=("Clips",), pages=None))
        self.vault, self.items = root / "vault", root / "raw" / "YouTube" / "items"
        self.vault.mkdir()

    def listed(self, key, title, *ids, day=date(2026, 12, 1)):
        record_list(lists_dir(self.cfg), key, {"title": title, "entries": [{"id": i, "title": "x"} for i in ids]}, day)

    def video(self, vid=A, *exts, **fields) -> Path:
        folder = self.items / vid
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{vid}.info.json").write_text(json.dumps({**INFO, "id": vid, **fields}), encoding="utf-8")
        for ext in exts:
            (folder / f"{vid}{ext}").write_bytes(b"x")
        return folder

    def clip(self, vid, name="Clip", folder="Clips/Topic", **props) -> Path:
        return write_note(self.vault / folder, name, {"source": f"https://www.youtube.com/watch?v={vid}", **props})


class ScanTests(Case):
    def test_scan_joins_lists_and_info(self):
        self.listed("WL", "Watch later", A, B, day=date(2026, 12, 5))
        self.listed("LL", "Liked videos", A)
        folder = self.video(A, ".jpg", ".mp4")
        (save,), incomplete = scan(self.cfg)
        self.assertEqual((save.id, save.lists, save.first_seen), (A, ("Liked videos", "Watch later"), date(2026, 12, 1)))
        self.assertEqual((save.files, save.picture, save.kind), ((folder / f"{A}.mp4",), folder / f"{A}.jpg", "video"))
        self.assertEqual((save.title, save.text, save.embed), (INFO["title"], INFO["description"], EMBED))
        self.assertEqual(incomplete, [B])

    def test_a_folder_named_after_the_playlist(self):
        from dataclasses import replace
        self.listed("PLbest", "Best of 2026", A)
        self.listed("WL", "Watch later", A, B)
        self.video(A)
        self.video(B)
        self.assertEqual({s.folder for s in scan(self.cfg)[0]}, {""})
        cfg = replace(self.cfg, youtube=YouTubeSettings(("playlists",), folders=True))
        self.assertEqual({s.id: s.folder for s in scan(cfg)[0]}, {A: "Best of 2026", B: "Watch later"})

    def test_no_thumbnail_and_no_video_yet(self):
        self.listed("LL", "Liked videos", A)
        self.video(A)
        (save,), _ = scan(self.cfg)
        self.assertEqual((save.files, save.picture), ((), None))

    def test_downloads_that_no_list_names_are_left_out(self):
        self.video(A)
        self.assertEqual(scan(self.cfg), ([], []))

    def test_a_sound_file_gets_an_audio_player(self):
        self.listed("LL", "Liked videos", A)
        self.video(A, ".m4a")
        (save,), _ = scan(self.cfg)
        lines = tool_values(save, save_paths(self.cfg, "youtube"), date(2026, 12, 23))["media_lines"]
        self.assertTrue(lines.startswith("<audio controls"), lines)


class NotedTests(Case):
    def test_clipped_videos(self):
        path = self.clip(B)
        self.assertEqual(noted(self.cfg), {B: path})

    def test_account_pages_inside_a_notes_folder_are_not_notes(self):
        from dataclasses import replace
        cfg = replace(self.cfg, youtube=YouTubeSettings(("liked",), pages="Clips/Saves"))
        self.clip(A, folder="Clips/Saves", source_platform="YouTube")
        clipped = self.clip(B, "Not converted", folder="Clips/Saves")
        self.assertEqual(noted(cfg), {B: clipped})

    def test_a_note_that_only_has_the_id(self):
        path = write_note(self.vault / "Clips", "Damaged", {"video_id": A})
        self.assertEqual(noted(self.cfg), {A: path})

    def test_without_youtube_notes(self):
        from dataclasses import replace
        self.assertEqual(noted(replace(self.cfg, youtube_notes=None)), {})

    def test_extra_saves_are_the_clipped_videos_with_a_download(self):
        self.clip(A, "One")
        self.clip(B, "Two")
        self.video(A)
        self.assertEqual([(s.id, s.text) for s in extra_saves(self.cfg)], [(A, INFO["description"])])


class RefreshTests(Case):
    def save(self):
        self.listed("LL", "Liked videos", A)
        return scan(self.cfg)[0][0]

    def test_adds_the_player_once_the_video_is_there(self):
        self.video(A)
        text = f"---\nsource_id: x\n---\n\n{EMBED}\n\n> text\n"
        self.assertEqual(refresh(text, self.save()), text)
        self.video(A, ".mp4")
        once = refresh(text, self.save())
        self.assertRegex(once, rf'(?s)^---\nsource_id: x\n---\n<video [^>]*/{A}\.mp4"></video>\n\n!\[\]\(')
        self.assertTrue(once.endswith(f"{EMBED}\n\n> text\n"))
        self.assertEqual(refresh(once, self.save()), once)

    def test_text_is_kept_as_youtube_gives_it(self):
        self.video(A, description="Use &lt;div&gt; \x1ehere")
        self.assertEqual(self.save().text, "Use &lt;div&gt; here")

    def test_a_page_without_the_embed_is_left_alone(self):
        self.video(A, ".mp4")
        self.assertEqual(refresh("---\na: 1\n---\nmy own layout\n", self.save()), "---\na: 1\n---\nmy own layout\n")


class TemplateTests(Case):
    def test_every_field_it_names_exists(self):
        self.assertEqual(unknown_fields(load_template(PLATFORM.template), [tidy({**INFO, "id": A})]), [])

    def build(self) -> tuple[dict, dict[str, str]]:
        p = save_paths(self.cfg, "youtube")
        with mock.patch("assmedia.core.saves.make_thumb_file", fake_thumb):
            counts = cmd_pages(p, scan(self.cfg)[0], load_template(PLATFORM.template), KNAP, date(2026, 12, 23),
                               noted=noted(self.cfg), refresh=refresh, out=lambda _: None)
        return counts, {md.stem: md.read_text(encoding="utf-8") for md in p.pages.glob("*.md")}

    @unittest.skipUnless(KNAP, "Knap isn't installed")
    def test_the_whole_page(self):
        self.listed("WL", "Watch later", A, day=date(2026, 12, 5))
        self.listed("LL", "Liked videos", A)
        self.video(A, ".jpg", ".mp4")
        self.assertEqual(self.build()[1], {"Drive Co - Night Drive Part 1": PAGE.format(raw=self.items.parent.as_uri())})

    @unittest.skipUnless(KNAP, "Knap isn't installed")
    def test_a_page_before_its_video_and_after(self):
        self.listed("LL", "Liked videos", A)
        self.video(A)
        text, = self.build()[1].values()
        self.assertIn(f"---\n\n{EMBED}\n", text)
        self.video(A, ".mp4")
        counts, pages = self.build()
        self.assertEqual((counts["created"], counts["updated"]), (0, 1))
        self.assertLess(pages["Drive Co - Night Drive Part 1"].index("<video"), pages["Drive Co - Night Drive Part 1"].index(EMBED))

    @unittest.skipUnless(KNAP, "Knap isn't installed")
    def test_a_clipped_video_gets_no_page(self):
        self.listed("LL", "Liked videos", A)
        self.video(A)
        self.clip(A)
        counts, pages = self.build()
        self.assertEqual((counts["noted"], counts["created"], pages), (1, 0, {}))


class CommandTests(Case):
    def test_download_passes(self):
        for argv, passes in (([], (True, True)), (["--metadata"], (True, False)), (["--media"], (False, True))):
            with mock.patch("assmedia.youtube.cli.cmd_download", return_value=0) as run:
                self.assertEqual(cli.main(["download", *argv], self.cfg), 0)
            self.assertEqual((run.call_args.kwargs["metadata"], run.call_args.kwargs["media"]), passes)

    def test_pending(self):
        self.listed("LL", "Liked videos", A, B)
        self.video(A)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.main(["pending"], self.cfg)
        self.assertIn(f"1 without a page, 1 incomplete: {B}", out.getvalue())


if __name__ == "__main__":
    unittest.main()
