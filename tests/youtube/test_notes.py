import json
import tempfile
import unittest
from pathlib import Path

from assmedia.core.config import YouTubeNotesSettings
from assmedia.core.yamlfm import split
from assmedia.youtube import notes
from tests.core.fixtures import config_with

NOTE = """---
title: "Some talk"
source: "https://www.youtube.com/watch?v=T2QZpy07j4s"
author:
  - "[[Some Channel]]"
created: 2026-11-11
tags:
  - "clippings"
---
![](https://www.youtube.com/watch?v=T2QZpy07j4s)

The description.
"""


class NoteTextTests(unittest.TestCase):
    HTML = '<video controls preload="metadata" src="file:///D:/m/raw/YouTube/items/x/x.mp4"></video>'

    def test_player_goes_first_after_the_frontmatter(self):
        out = notes.add_player(NOTE, self.HTML)
        self.assertIn('  - "clippings"\n---\n' + self.HTML + "\n\n![](https://www.youtube.com/watch?v=T2QZpy07j4s)\n\n"
                      "The description.", out)

    def test_player_is_added_once(self):
        once = notes.add_player(NOTE, self.HTML)
        self.assertEqual(notes.add_player(once, self.HTML), once)

    def test_no_frontmatter_puts_player_at_the_top(self):
        self.assertEqual(notes.add_player("Body line.\n", self.HTML), self.HTML + "\n\nBody line.\n")

    def test_a_blank_line_after_the_frontmatter_stays_single(self):
        text = "---\ntitle: x\n---\n\nBody line.\n"
        self.assertEqual(notes.add_player(text, self.HTML), "---\ntitle: x\n---\n" + self.HTML + "\n\nBody line.\n")

    def test_crlf_is_kept(self):
        out = notes.add_player(NOTE.replace("\n", "\r\n"), self.HTML)
        self.assertNotIn("\n", out.replace("\r\n", ""))

    def test_properties_added_only_where_missing(self):
        out = notes.add_properties(NOTE.replace('title: "Some talk"', "type: note"),
                                   [("type", "source"), ("video_id", "T2QZpy07j4s")])
        props, body = split(out)
        self.assertEqual(props["type"], "note")
        self.assertEqual(props["video_id"], "T2QZpy07j4s")
        self.assertEqual(props["tags"], ["clippings"])
        self.assertTrue(body.startswith("![](https://www.youtube.com/watch?v=T2QZpy07j4s)"))

    def test_a_relinked_player_counts_as_there(self):
        text = notes.add_player(NOTE, '<video controls src="file:///E:/old/T2QZpy07j4s.mp4"></video>')
        self.assertTrue(notes.has_player(text, "T2QZpy07j4s"))
        self.assertFalse(notes.has_player(NOTE, "T2QZpy07j4s"))
        self.assertEqual(notes.embedded(text, "T2QZpy07j4s", Path("D:/new/T2QZpy07j4s.mp4")).count("<video"), 1)


class PlayerPlacementTests(unittest.TestCase):
    """embedded(): the player first in the body, and the tool's own player from an older layout moved up."""
    OLD = '<video controls preload="metadata" src="file:///E:/old/T2QZpy07j4s.mp4"></video>'
    MEDIA = Path("D:/new/T2QZpy07j4s.mp4")

    def under_the_embed(self, player: str) -> str:
        """The layout an earlier version wrote: the player under the YouTube embed."""
        return NOTE.replace("T2QZpy07j4s)\n\n", "T2QZpy07j4s)\n\n" + player + "\n\n")

    def test_an_older_player_moves_first_and_keeps_its_link(self):
        out = notes.embedded(self.under_the_embed(self.OLD), "T2QZpy07j4s", self.MEDIA)
        body = split(out)[1]
        self.assertEqual(body, self.OLD + "\n\n![](https://www.youtube.com/watch?v=T2QZpy07j4s)\n\nThe description.\n")

    def test_an_older_player_at_the_end_leaves_no_blank_lines(self):
        text = NOTE + "\n" + self.OLD + "\n"
        body = split(notes.embedded(text, "T2QZpy07j4s", self.MEDIA))[1]
        self.assertTrue(body.startswith(self.OLD + "\n\n![]"))
        self.assertTrue(body.endswith("The description.\n"))

    def test_a_player_already_first_is_left_alone(self):
        once = notes.embedded(NOTE, "T2QZpy07j4s", self.MEDIA)
        self.assertEqual(notes.embedded(once, "T2QZpy07j4s", self.MEDIA), once)

    def test_a_hand_made_player_stays_where_it_is(self):
        mine = '<video controls width="640" src="file:///E:/clips/T2QZpy07j4s.mp4"></video>'
        text = notes.add_properties(self.under_the_embed(mine), [("type", "source"), ("video_id", "T2QZpy07j4s")])
        self.assertEqual(notes.embedded(text, "T2QZpy07j4s", self.MEDIA), text)

    def test_crlf_note_keeps_crlf_when_the_player_moves(self):
        out = notes.embedded(self.under_the_embed(self.OLD).replace("\n", "\r\n"), "T2QZpy07j4s", self.MEDIA)
        self.assertNotIn("\n", out.replace("\r\n", ""))
        self.assertIn("---\r\n" + self.OLD + "\r\n\r\n![]", out)


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "vault" / "YouTube"
        self.folder.mkdir(parents=True)
        self.note = self.folder / "Some talk.md"
        self.note.write_text(NOTE, encoding="utf-8")
        (self.folder / "Article.md").write_text('---\nsource: "https://example.com/a"\n---\nx\n', encoding="utf-8")
        self.items = self.root / "raw" / "YouTube" / "items" / "T2QZpy07j4s"
        self.pages = self.root / "vault" / "wiki" / "sources" / "YouTube"
        self.calls, self.probes, self.lines = [], [], []
        self.meta = '201|["Nonprofits & Activism"]'

    def cfg(self, pages=None, folders=("YouTube",)):
        return config_with(raw=str(self.root / "raw"), state=str(self.root / "state"),
                           vault=str(self.root / "vault"), ffmpeg=str(self.root / "ffmpeg.exe"),
                           youtube_notes=YouTubeNotesSettings(notes=folders, pages=pages))

    def fake_probe(self, cmd, cwd):
        self.probes.append(cmd)
        return (0, self.meta + "\n") if self.meta else (1, "")

    def fake_ytdlp(self, code=0, make_file=True):
        def run(cmd, cwd):
            self.calls.append(cmd)
            if make_file and "--simulate" not in cmd:
                (self.items / "T2QZpy07j4s.mp4").write_bytes(b"video")
                (self.items / "T2QZpy07j4s.info.json").write_text(json.dumps({"id": "T2QZpy07j4s"}),
                                                                   encoding="utf-8")
            return code
        return run

    def process(self, cfg=None, **kw):
        kw.setdefault("run", self.fake_ytdlp())
        return notes.process(cfg or self.cfg(), python="py", out=self.lines.append, probe=self.fake_probe, **kw)

    def test_embeds_in_place_without_pages(self):
        self.assertEqual(self.process(), 0)
        props, body = split(self.note.read_text(encoding="utf-8"))
        self.assertEqual((props["type"], props["source_id"]), ("source", "T2QZpy07j4s"))
        self.assertNotIn("video_id", props)
        self.assertIn((self.items / "T2QZpy07j4s.mp4").as_uri(), body)
        self.assertFalse(self.pages.exists())
        self.assertEqual(self.lines[-1], "done: embedded 1, moved 0, up to date 0, failed or skipped 0")

    def test_second_run_writes_nothing(self):
        self.process()
        before = self.note.read_bytes()
        self.lines.clear()
        self.assertEqual(self.process(), 0)
        self.assertEqual(self.note.read_bytes(), before)
        self.assertIn("  up to date", self.lines)
        self.assertEqual(len(self.calls), 1)  # downloaded once

    def test_moves_to_pages_when_set(self):
        self.assertEqual(self.process(self.cfg(pages="wiki/sources/YouTube")), 0)
        page = self.pages / "Some talk.md"
        self.assertFalse(self.note.exists())
        self.assertTrue((self.folder / "Article.md").exists())
        self.assertIn((self.items / "T2QZpy07j4s.mp4").as_uri(), page.read_text(encoding="utf-8"))

    def test_a_note_already_in_pages_is_embedded_in_place(self):
        self.assertEqual(self.process(self.cfg(pages="YouTube")), 0)
        self.assertIn("<video", self.note.read_text(encoding="utf-8"))

    def test_existing_page_is_never_overwritten(self):
        self.pages.mkdir(parents=True)
        (self.pages / "Some talk.md").write_text("mine", encoding="utf-8")
        self.assertEqual(self.process(self.cfg(pages="wiki/sources/YouTube")), 1)
        self.assertEqual((self.pages / "Some talk.md").read_text(encoding="utf-8"), "mine")
        self.assertEqual(self.note.read_text(encoding="utf-8"), NOTE)
        self.assertEqual(self.calls, [])

    def test_crlf_note_keeps_crlf(self):
        self.note.write_bytes(NOTE.replace("\n", "\r\n").encode("utf-8"))
        self.process()
        data = self.note.read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_dry_run_changes_nothing(self):
        self.assertEqual(self.process(dry_run=True), 0)
        self.assertEqual(self.note.read_text(encoding="utf-8"), NOTE)
        self.assertFalse(self.items.exists())
        self.assertIn("--simulate", self.calls[0])
        self.assertIn("  would embed the player in place", self.lines)

    def test_failed_download_leaves_the_note(self):
        self.assertEqual(self.process(run=self.fake_ytdlp(code=1, make_file=False)), 1)
        self.assertEqual(self.note.read_text(encoding="utf-8"), NOTE)
        self.assertTrue(any(line.startswith("  failed: yt-dlp exited 1") for line in self.lines))

    def test_every_notes_folder_is_read(self):
        clippings = self.root / "vault" / "Clippings"
        clippings.mkdir()
        (clippings / "Other.md").write_text(NOTE.replace("T2QZpy07j4s", "Ien5g8N7NDY"), encoding="utf-8")
        self.process(dry_run=True, cfg=self.cfg(folders=("YouTube", "Clippings")))
        self.assertEqual(len(self.probes), 2)

    def test_subfolders_are_read_and_embedded_in_place(self):
        music = self.folder / "Music" / "Mixes"
        music.mkdir(parents=True)
        deep = music / "Deep.md"
        deep.write_text(NOTE.replace("T2QZpy07j4s", "Ien5g8N7NDY"), encoding="utf-8")
        hidden = self.folder / ".hidden"
        hidden.mkdir()
        (hidden / "Skip.md").write_text(NOTE.replace("T2QZpy07j4s", "AH7sKDsFWkg"), encoding="utf-8")
        self.process(dry_run=True)
        self.assertEqual(len(self.probes), 2)  # Some talk and Deep; nothing from the hidden folder
        self.assertIn("YouTube/Music/Mixes/Deep.md  [Ien5g8N7NDY]", self.lines)

    def test_overlapping_folders_find_a_note_once(self):
        self.process(dry_run=True, cfg=self.cfg(folders=("YouTube", "YouTube")))
        self.assertEqual(len(self.probes), 1)

    def test_a_note_anywhere_under_pages_stays(self):
        sub = self.pages / "Music"
        sub.mkdir(parents=True)
        inside = sub / "Inside.md"
        inside.write_text(NOTE, encoding="utf-8")
        self.note.unlink()
        self.assertEqual(self.process(self.cfg(pages="wiki/sources/YouTube", folders=("wiki/sources/YouTube",))), 0)
        self.assertTrue(inside.exists())
        self.assertIn("<video", inside.read_text(encoding="utf-8"))

    def test_only_filters_by_id_or_name(self):
        self.assertEqual(self.process(dry_run=True, only="nope"), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.process(dry_run=True, only="Some talk"), 0)
        self.assertEqual(len(self.calls), 1)

    def test_kind_music_note_counts_as_music(self):
        self.note.write_text(NOTE.replace("tags:", "kind: music\ntags:"), encoding="utf-8")
        self.meta = '3600|["Entertainment"]'
        self.process(dry_run=True)
        self.assertIn("[height<=1080]", self.calls[0][self.calls[0].index("-f") + 1])

    def test_hand_saved_video_beside_the_note_is_reported(self):
        (self.folder / "Some talk.mp4").write_bytes(b"x")
        self.process(dry_run=True)
        self.assertTrue(any("Some talk.mp4 sits beside" in line for line in self.lines))

    def test_not_set_up(self):
        cfg = config_with(vault=str(self.root / "vault"))
        self.assertEqual(notes.process(cfg, out=self.lines.append), 2)


class EntryTests(unittest.TestCase):
    def run_entry(self, extra: str) -> tuple[int, str]:
        import contextlib
        import io
        import youtube_notes
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "vault" / "YouTube").mkdir(parents=True)
            (root / "ffmpeg.exe").write_bytes(b"")
            toml = root / "assmedia.toml"
            base = root.as_posix()
            toml.write_text("\n".join([
                "[paths]", f'raw = "{base}/raw"', f'state = "{base}/state"', f'vault = "{base}/vault"',
                f'ffmpeg = "{base}/ffmpeg.exe"', "[gallery-dl]", 'cookies = "firefox"', extra]), encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = youtube_notes.run(["--config", str(toml), "--dry-run"])
            return code, err.getvalue()

    def test_needs_its_section(self):
        code, err = self.run_entry("")
        self.assertEqual(code, 2)
        self.assertIn("[youtube-notes] isn't set up", err)

    def test_missing_notes_folder_stops(self):
        code, err = self.run_entry('[youtube-notes]\nnotes = ["YouTube", "Nope"]\n')
        self.assertEqual(code, 2)
        self.assertIn("youtube-notes.notes: no folder at", err)

    def test_runs_with_no_notes(self):
        self.assertEqual(self.run_entry('[youtube-notes]\nnotes = "YouTube"\n'), (0, ""))


class MixedLineEndingTests(unittest.TestCase):
    def test_the_player_stays_below_the_properties(self):
        text = NOTE.replace("The description.\n", "The description.\r\nPasted from Windows.\r\n")
        out = notes.embedded(text, "T2QZpy07j4s", Path("D:/m/T2QZpy07j4s.mp4"))
        self.assertTrue(out.startswith("---\ntitle:"), out[:40])
        self.assertLess(out.index("\n---\n"), out.index("<video"))
        self.assertTrue(out.endswith("The description.\r\nPasted from Windows.\r\n"))


class ConvertedNoteTests(unittest.TestCase):
    """Notes in the save pages' frontmatter: `source_url` for the link and `source_id` for the video id."""

    def find(self, text: str) -> list[notes.Note]:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.md").write_text(text, encoding="utf-8")
            return notes.find_notes([Path(tmp)])

    def test_finds_a_note_by_source_url(self):
        url = "https://www.youtube.com/watch?v=T2QZpy07j4s"
        found, = self.find(f'---\nsource_platform: "YouTube"\nsource_url: "{url}"\n---\n')
        self.assertEqual((found.video.video_id, found.video.url), ("T2QZpy07j4s", url))

    def test_source_still_counts_beside_another_source_url(self):
        found, = self.find('---\nsource_url: "https://example.com"\nsource: "https://youtu.be/T2QZpy07j4s"\n---\n')
        self.assertEqual(found.video.url, "https://youtu.be/T2QZpy07j4s")

    def test_the_id_property_is_source_id_unless_there_is_one(self):
        media = Path("D:/m/T2QZpy07j4s.mp4")
        plain = notes.embedded(NOTE, "T2QZpy07j4s", media)
        self.assertEqual((split(plain)[0].get("source_id"), "video_id" in split(plain)[0]), ("T2QZpy07j4s", False))
        for key in ("video_id", "source_id"):
            done = notes.embedded(NOTE.replace("created:", f'type: "source"\n{key}: "T2QZpy07j4s"\ncreated:'), "T2QZpy07j4s", media)
            self.assertEqual(notes.embedded(done, "T2QZpy07j4s", media), done)
            self.assertEqual([k for k in split(done)[0] if k.endswith("_id")], [key])


if __name__ == "__main__":
    unittest.main()
