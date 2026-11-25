import json
import tempfile
import unittest
from datetime import date
from unittest import mock
from pathlib import Path

from assmedia.core.yamlfm import split
from assmedia.youtube import clips
from tests.core.fixtures import config_with

CLIP = """---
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


class VideoIdTests(unittest.TestCase):
    def test_video_urls(self):
        for url in ("https://www.youtube.com/watch?v=T2QZpy07j4s",
                    "https://youtube.com/watch?v=T2QZpy07j4s&t=42s",
                    "https://m.youtube.com/watch?list=PL123&v=T2QZpy07j4s",
                    "https://youtu.be/T2QZpy07j4s?si=abc",
                    "https://www.youtube.com/shorts/T2QZpy07j4s",
                    "https://www.youtube.com/live/T2QZpy07j4s?feature=share",
                    " https://music.youtube.com/watch?v=T2QZpy07j4s "):
            self.assertEqual(clips.video_id(url), "T2QZpy07j4s", url)

    def test_not_a_single_video(self):
        for url in ("https://www.youtube.com/playlist?list=PLdE7uo_7KBkf6X1lbOpL3tAWERvlYej2L",
                    "https://www.youtube.com/@SomeChannel", "https://www.youtube.com/watch?v=short",
                    "https://example.com/watch?v=T2QZpy07j4s", "", None, ["https://youtu.be/T2QZpy07j4s"]):
            self.assertIsNone(clips.video_id(url), url)


class NoteTextTests(unittest.TestCase):
    HTML = '<video controls preload="metadata" src="file:///D:/m/raw/YouTube/items/x/x.mp4"></video>'

    def test_player_goes_under_the_embed(self):
        out = clips.add_player(CLIP, self.HTML)
        self.assertIn("![](https://www.youtube.com/watch?v=T2QZpy07j4s)\n\n" + self.HTML + "\n\nThe description.",
                      out)

    def test_player_is_added_once(self):
        once = clips.add_player(CLIP, self.HTML)
        self.assertEqual(clips.add_player(once, self.HTML), once)

    def test_no_embed_puts_player_at_top_of_body(self):
        text = "---\ntitle: x\n---\nBody line.\n"
        self.assertEqual(clips.add_player(text, self.HTML), "---\ntitle: x\n---\n\n" + self.HTML + "\n\nBody line.\n")

    def test_crlf_is_kept(self):
        out = clips.add_player(CLIP.replace("\n", "\r\n"), self.HTML)
        self.assertNotIn("\n", out.replace("\r\n", ""))

    def test_properties_added_only_where_missing(self):
        out = clips.add_properties(CLIP.replace('title: "Some talk"', "type: note"),
                                   [("type", "source"), ("video_id", "T2QZpy07j4s")])
        props, body = split(out)
        self.assertEqual(props["type"], "note")
        self.assertEqual(props["video_id"], "T2QZpy07j4s")
        self.assertEqual(props["tags"], ["clippings"])
        self.assertTrue(body.startswith("![](https://www.youtube.com/watch?v=T2QZpy07j4s)"))

    def test_player_tag_follows_the_file(self):
        self.assertTrue(clips.player(Path("D:/m/a.m4a")).startswith("<audio "))
        self.assertTrue(clips.player(Path("D:/m/a.mp4")).startswith("<video "))
        self.assertIn('src="file:///D:/m/a.mp4"', clips.player(Path("D:/m/a.mp4")))

    def test_player_keeps_a_mapped_drive_letter(self):
        unc = Path("//DiskStation/Vault/m/a.mp4")
        with mock.patch.object(Path, "resolve", lambda self, strict=False: unc):
            self.assertIn('src="file:///V:/m/a.mp4"', clips.player(Path("V:/m/a.mp4")))


def a_clip(music_kind=False):
    return clips.Clip(note=Path("D:/v/Clippings/a.md"), video_id="T2QZpy07j4s",
                      url="https://youtu.be/T2QZpy07j4s", title="a", music_kind=music_kind)


class HeightRuleTests(unittest.TestCase):
    def test_long_music_is_capped_at_1080(self):
        self.assertEqual(clips.pick_height(a_clip(), clips.Meta(10196, ("Music",)))[0], 1080)

    def test_kind_music_counts_as_music(self):
        self.assertEqual(clips.pick_height(a_clip(music_kind=True), clips.Meta(3600, ("Entertainment",)))[0], 1080)

    def test_short_music_and_anything_else_get_native_up_to_4k(self):
        for meta in (clips.Meta(240, ("Music",)), clips.Meta(10196, ("Education",)), clips.Meta(201, ()),
                     clips.Meta(None, ("Music",))):
            self.assertEqual(clips.pick_height(a_clip(), meta)[0], 2160, meta)

    def test_twenty_minutes_is_long(self):
        self.assertEqual(clips.pick_height(a_clip(), clips.Meta(20 * 60, ("Music",)))[0], 1080)
        self.assertEqual(clips.pick_height(a_clip(), clips.Meta(20 * 60 - 1, ("Music",)))[0], 2160)

    def test_max_height_overrides_the_rule(self):
        self.assertEqual(clips.pick_height(a_clip(), clips.Meta(201, ()), 1440)[0], 1440)
        self.assertEqual(clips.pick_height(a_clip(), clips.Meta(10196, ("Music",)), 1440)[0], 1440)

    def test_parse_meta(self):
        self.assertEqual(clips.parse_meta('10196|["Music"]\n'), clips.Meta(10196, ("Music",)))
        self.assertEqual(clips.parse_meta('[youtube] x\n201|["Nonprofits & Activism"]'),
                         clips.Meta(201, ("Nonprofits & Activism",)))
        self.assertEqual(clips.parse_meta("NA|NA"), clips.Meta(None, ()))
        self.assertIsNone(clips.parse_meta(""))

    def test_meta_command_downloads_nothing(self):
        cmd = clips.meta_command("py", a_clip(), "firefox")
        self.assertIn("--simulate", cmd)
        self.assertEqual(cmd[cmd.index("--print") + 1], "%(duration)s|%(categories)j")
        self.assertEqual(cmd[cmd.index("--cookies-from-browser") + 1], "firefox")
        self.assertEqual(cmd[-1], "https://youtu.be/T2QZpy07j4s")


class CommandTests(unittest.TestCase):
    def clip(self):
        return a_clip()

    def test_video_download(self):
        cmd = clips.ytdlp_command("py", self.clip(), Path("D:/m/items/T2QZpy07j4s"), Path("D:/ff.exe"))
        self.assertEqual(cmd[:3], ["py", "-m", "yt_dlp"])
        self.assertEqual(cmd[cmd.index("-f") + 1], "bv*+ba[ext=m4a]/bv*+ba/b")
        self.assertIn("--merge-output-format", cmd)
        self.assertEqual(cmd[cmd.index("-P") + 1], str(Path("D:/m/items/T2QZpy07j4s")))
        self.assertEqual(cmd[cmd.index("-o") + 1], "%(id)s.%(ext)s")
        self.assertEqual(cmd[-2:], ["--", "https://youtu.be/T2QZpy07j4s"])
        self.assertNotIn("--cookies-from-browser", cmd)

    def test_height_cap_and_cookies(self):
        cmd = clips.ytdlp_command("py", self.clip(), Path("D:/i"), Path("D:/ff.exe"), 1080, "firefox")
        self.assertEqual(cmd[cmd.index("-f") + 1], "bv*[height<=1080]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]")
        self.assertEqual(cmd[cmd.index("--cookies-from-browser") + 1], "firefox")

    def test_probe_downloads_nothing(self):
        cmd = clips.ytdlp_command("py", self.clip(), Path("D:/i"), Path("D:/ff.exe"), probe=True)
        self.assertIn("--simulate", cmd)
        self.assertNotIn("--write-info-json", cmd)

    def test_scrub_drops_stream_urls(self):
        info = {"id": "x", "title": "t", "chapters": [{"title": "c"}],
                "formats": [{"url": "https://rr1.googlevideo.com/videoplayback?ip=1.2.3.4"}],
                "requested_formats": [{}], "url": "https://rr1.googlevideo.com/x", "automatic_captions": {}}
        out = clips.scrub_info(info)
        self.assertEqual(out, {"id": "x", "title": "t", "chapters": [{"title": "c"}]})
        self.assertNotIn("googlevideo", json.dumps(out))

    def test_scrubbed_info_file_is_written_with_lf(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.info.json"
            path.write_bytes(b'{\r\n "id": "x",\r\n "url": "https://rr1.googlevideo.com/x"\r\n}\r\n')
            clips.scrub_info_file(path)
            data = path.read_bytes()
            self.assertNotIn(b"\r", data)
            self.assertEqual(json.loads(data), {"id": "x"})


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cfg = config_with(raw=str(root / "raw"), state=str(root / "state"), vault=str(root / "vault"),
                               ffmpeg=str(root / "ffmpeg.exe"))
        self.clippings = root / "vault" / "Clippings"
        self.clippings.mkdir(parents=True)
        (root / "vault" / "wiki").mkdir()
        (root / "vault" / "wiki" / "log.md").write_text("# Log\n- older line\n", encoding="utf-8")
        self.note = self.clippings / "Some talk.md"
        self.note.write_text(CLIP, encoding="utf-8")
        (self.clippings / "Article.md").write_text('---\nsource: "https://example.com/a"\n---\nx\n', encoding="utf-8")
        self.items = root / "raw" / "YouTube" / "items" / "T2QZpy07j4s"
        self.pages = root / "vault" / "wiki" / "sources" / "YouTube"
        self.calls, self.probes, self.lines = [], [], []
        self.meta = '201|["Nonprofits & Activism"]'

    def tearDown(self):
        self.tmp.cleanup()

    def fake_probe(self, cmd, cwd):
        self.probes.append(cmd)
        return (0, self.meta + "\n") if self.meta else (1, "")

    def format_of(self, cmd):
        return cmd[cmd.index("-f") + 1]

    def fake_ytdlp(self, code=0, make_file=True):
        def run(cmd, cwd):
            self.calls.append(cmd)
            if make_file and "--simulate" not in cmd:
                (self.items / "T2QZpy07j4s.mp4").write_bytes(b"video")
                (self.items / "T2QZpy07j4s.info.json").write_text(
                    json.dumps({"id": "T2QZpy07j4s", "formats": [{"url": "https://x.googlevideo.com/"}]}),
                    encoding="utf-8")
            return code
        return run

    def process(self, **kw):
        return clips.process(self.cfg, python="py", today=date(2026, 11, 15), out=self.lines.append,
                             probe=self.fake_probe, **kw)

    def test_download_embed_move(self):
        self.assertEqual(self.process(run=self.fake_ytdlp()), 0)
        page = self.pages / "Some talk.md"
        self.assertFalse(self.note.exists())
        self.assertTrue((self.clippings / "Article.md").exists())
        props, body = split(page.read_text(encoding="utf-8"))
        self.assertEqual((props["type"], props["video_id"]), ("source", "T2QZpy07j4s"))
        self.assertIn((self.items / "T2QZpy07j4s.mp4").as_uri(), body)
        info = json.loads((self.items / "T2QZpy07j4s.info.json").read_text(encoding="utf-8"))
        self.assertNotIn("formats", info)
        self.assertEqual((self.cfg.vault / "wiki" / "log.md").read_text(encoding="utf-8"),
                         "# Log\n- older line\n")  # the tool writes no log line
        self.assertEqual(len(self.calls), 1)

    def test_no_log_note_created(self):
        log = self.cfg.vault / "wiki" / "log.md"
        log.unlink()
        self.assertEqual(self.process(run=self.fake_ytdlp()), 0)
        self.assertTrue((self.pages / "Some talk.md").exists())
        self.assertFalse(log.exists())

    def test_dry_run_changes_nothing(self):
        self.assertEqual(self.process(dry_run=True, run=self.fake_ytdlp()), 0)
        self.assertTrue(self.note.exists())
        self.assertFalse(self.pages.exists())
        self.assertFalse(self.items.exists())
        self.assertIn("--simulate", self.calls[0])
        self.assertEqual((self.cfg.vault / "wiki" / "log.md").read_text(encoding="utf-8"), "# Log\n- older line\n")

    def test_failed_download_leaves_the_clipping(self):
        self.assertEqual(self.process(run=self.fake_ytdlp(code=1, make_file=False)), 1)
        self.assertTrue(self.note.exists())
        self.assertFalse(self.pages.exists())
        self.assertTrue(any("failed" in line for line in self.lines))

    def test_unreadable_video_leaves_the_clipping(self):
        self.meta = ""
        self.assertEqual(self.process(run=self.fake_ytdlp()), 1)
        self.assertTrue(self.note.exists())
        self.assertEqual(self.calls, [])

    def test_downloaded_media_is_not_fetched_again(self):
        self.items.mkdir(parents=True)
        (self.items / "T2QZpy07j4s.mp4").write_bytes(b"video")
        self.assertEqual(self.process(run=self.fake_ytdlp()), 0)
        self.assertEqual((self.calls, self.probes), ([], []))
        self.assertTrue((self.pages / "Some talk.md").exists())

    def test_short_video_downloads_up_to_4k(self):
        self.process(run=self.fake_ytdlp())
        self.assertIn("[height<=2160]", self.format_of(self.calls[0]))

    def test_long_music_video_downloads_up_to_1080p(self):
        self.meta = '10196|["Music"]'
        self.process(run=self.fake_ytdlp())
        self.assertIn("[height<=1080]", self.format_of(self.calls[0]))
        self.assertTrue(any("music, 169 min: up to 1080p" in line for line in self.lines))

    def test_partial_download_does_not_count(self):
        self.items.mkdir(parents=True)
        (self.items / "T2QZpy07j4s.mp4.part").write_bytes(b"half")
        self.assertIsNone(clips.media_file(self.items, "T2QZpy07j4s"))

    def test_existing_page_is_never_overwritten(self):
        self.pages.mkdir(parents=True)
        (self.pages / "Some talk.md").write_text("mine", encoding="utf-8")
        self.assertEqual(self.process(run=self.fake_ytdlp()), 1)
        self.assertEqual((self.pages / "Some talk.md").read_text(encoding="utf-8"), "mine")
        self.assertTrue(self.note.exists())
        self.assertEqual(self.calls, [])

    def test_only_filters_by_id_or_name(self):
        self.assertEqual(self.process(dry_run=True, only="nope", run=self.fake_ytdlp()), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.process(dry_run=True, only="Some talk", run=self.fake_ytdlp()), 0)
        self.assertEqual(len(self.calls), 1)

    def test_kind_music_note_counts_as_music(self):
        self.note.write_text(CLIP.replace("tags:", "kind: music\ntags:"), encoding="utf-8")
        self.meta = '3600|["Entertainment"]'
        self.process(dry_run=True, run=self.fake_ytdlp())
        self.assertIn("[height<=1080]", self.format_of(self.calls[0]))

    def test_hand_saved_video_beside_the_note_is_reported(self):
        (self.clippings / "Some talk.mp4").write_bytes(b"x")
        self.process(dry_run=True, run=self.fake_ytdlp())
        self.assertTrue(any("Some talk.mp4 sits beside" in line for line in self.lines))


if __name__ == "__main__":
    unittest.main()
