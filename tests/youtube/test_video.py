import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from assmedia.youtube import video
from tests.core.fixtures import config_with


class VideoIdTests(unittest.TestCase):
    def test_video_urls(self):
        for url in ("https://www.youtube.com/watch?v=T2QZpy07j4s",
                    "https://youtube.com/watch?v=T2QZpy07j4s&t=42s",
                    "https://m.youtube.com/watch?list=PL123&v=T2QZpy07j4s",
                    "https://youtu.be/T2QZpy07j4s?si=abc",
                    "https://www.youtube.com/shorts/T2QZpy07j4s",
                    "https://www.youtube.com/live/T2QZpy07j4s?feature=share",
                    " https://music.youtube.com/watch?v=T2QZpy07j4s "):
            self.assertEqual(video.video_id(url), "T2QZpy07j4s", url)

    def test_not_a_single_video(self):
        for url in ("https://www.youtube.com/playlist?list=PLdE7uo_7KBkf6X1lbOpL3tAWERvlYej2L",
                    "https://www.youtube.com/@SomeChannel", "https://www.youtube.com/watch?v=short",
                    "https://example.com/watch?v=T2QZpy07j4s", "", None, ["https://youtu.be/T2QZpy07j4s"]):
            self.assertIsNone(video.video_id(url), url)


def a_video(music_kind=False):
    return video.Video(video_id="T2QZpy07j4s", url="https://youtu.be/T2QZpy07j4s", music_kind=music_kind)


class HeightRuleTests(unittest.TestCase):
    def test_long_music_is_capped_at_1080(self):
        self.assertEqual(video.pick_height(a_video(), video.Meta(10196, ("Music",)))[0], 1080)

    def test_kind_music_counts_as_music(self):
        self.assertEqual(video.pick_height(a_video(music_kind=True), video.Meta(3600, ("Entertainment",)))[0], 1080)

    def test_short_music_and_anything_else_get_native_up_to_4k(self):
        for meta in (video.Meta(240, ("Music",)), video.Meta(10196, ("Education",)), video.Meta(201, ()),
                     video.Meta(None, ("Music",))):
            self.assertEqual(video.pick_height(a_video(), meta)[0], 2160, meta)

    def test_twenty_minutes_is_long(self):
        self.assertEqual(video.pick_height(a_video(), video.Meta(20 * 60, ("Music",)))[0], 1080)
        self.assertEqual(video.pick_height(a_video(), video.Meta(20 * 60 - 1, ("Music",)))[0], 2160)

    def test_max_height_overrides_the_rule(self):
        self.assertEqual(video.pick_height(a_video(), video.Meta(201, ()), 1440)[0], 1440)
        self.assertEqual(video.pick_height(a_video(), video.Meta(10196, ("Music",)), 1440)[0], 1440)

    def test_parse_meta(self):
        self.assertEqual(video.parse_meta('10196|["Music"]\n'), video.Meta(10196, ("Music",)))
        self.assertEqual(video.parse_meta('[youtube] x\n201|["Nonprofits & Activism"]'),
                         video.Meta(201, ("Nonprofits & Activism",)))
        self.assertEqual(video.parse_meta("NA|NA"), video.Meta(None, ()))
        self.assertIsNone(video.parse_meta(""))

    def test_meta_command_downloads_nothing(self):
        cmd = video.meta_command("py", a_video(), "firefox")
        self.assertIn("--simulate", cmd)
        self.assertEqual(cmd[cmd.index("--print") + 1], "%(duration)s|%(categories)j")
        self.assertEqual(cmd[cmd.index("--cookies-from-browser") + 1], "firefox")
        self.assertEqual(cmd[-1], "https://youtu.be/T2QZpy07j4s")


class CommandTests(unittest.TestCase):
    def test_video_download(self):
        cmd = video.ytdlp_command("py", a_video(), Path("D:/m/items/T2QZpy07j4s"), Path("D:/ff.exe"))
        self.assertEqual(cmd[:3], ["py", "-m", "yt_dlp"])
        self.assertEqual(cmd[cmd.index("-f") + 1], "bv*+ba[ext=m4a]/bv*+ba/b")
        self.assertIn("--merge-output-format", cmd)
        self.assertEqual(cmd[cmd.index("-P") + 1], str(Path("D:/m/items/T2QZpy07j4s")))
        self.assertEqual(cmd[cmd.index("-o") + 1], "%(id)s.%(ext)s")
        self.assertEqual(cmd[-2:], ["--", "https://youtu.be/T2QZpy07j4s"])
        self.assertNotIn("--cookies-from-browser", cmd)

    def test_height_cap_and_cookies(self):
        cmd = video.ytdlp_command("py", a_video(), Path("D:/i"), Path("D:/ff.exe"), 1080, "firefox")
        self.assertEqual(cmd[cmd.index("-f") + 1], "bv*[height<=1080]+ba[ext=m4a]/bv*[height<=1080]+ba/b[height<=1080]")
        self.assertEqual(cmd[cmd.index("--cookies-from-browser") + 1], "firefox")

    def test_probe_downloads_nothing(self):
        cmd = video.ytdlp_command("py", a_video(), Path("D:/i"), Path("D:/ff.exe"), probe=True)
        self.assertIn("--simulate", cmd)
        self.assertNotIn("--write-info-json", cmd)

    def test_scrub_drops_stream_urls(self):
        info = {"id": "x", "title": "t", "chapters": [{"title": "c"}],
                "formats": [{"url": "https://rr1.googlevideo.com/videoplayback?ip=1.2.3.4"}],
                "requested_formats": [{}], "url": "https://rr1.googlevideo.com/x", "automatic_captions": {}}
        out = video.scrub_info(info)
        self.assertEqual(out, {"id": "x", "title": "t", "chapters": [{"title": "c"}]})
        self.assertNotIn("googlevideo", json.dumps(out))

    def test_scrubbed_info_file_is_written_with_lf(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.info.json"
            path.write_bytes(b'{\r\n "id": "x",\r\n "url": "https://rr1.googlevideo.com/x"\r\n}\r\n')
            video.scrub_info_file(path)
            data = path.read_bytes()
            self.assertNotIn(b"\r", data)
            self.assertEqual(json.loads(data), {"id": "x"})

    def test_dirs_under_raw_and_state(self):
        d = video.dirs(config_with(raw="D:/r", state="D:/s"))
        self.assertEqual((d.items, d.crawl), (Path("D:/r/YouTube/items"), Path("D:/s/YouTube/_crawl")))


class PlayerTests(unittest.TestCase):
    def test_player_tag_follows_the_file(self):
        self.assertTrue(video.player(Path("D:/m/a.m4a")).startswith("<audio "))
        self.assertTrue(video.player(Path("D:/m/a.mp4")).startswith("<video "))
        self.assertIn('src="file:///D:/m/a.mp4"', video.player(Path("D:/m/a.mp4")))

    def test_player_keeps_a_mapped_drive_letter(self):
        unc = Path("//DiskStation/Vault/m/a.mp4")
        with mock.patch.object(Path, "resolve", lambda self, strict=False: unc):
            self.assertIn('src="file:///V:/m/a.mp4"', video.player(Path("V:/m/a.mp4")))


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.d = video.Dirs(items=root / "items", crawl=root / "crawl")
        self.item = self.d.items / "T2QZpy07j4s"
        self.calls, self.lines = [], []
        self.meta = '201|["Nonprofits & Activism"]'

    def probe(self, cmd, cwd):
        return (0, self.meta + "\n") if self.meta else (1, "")

    def ytdlp(self, code=0, make_file=True):
        def run(cmd, cwd):
            self.calls.append(cmd)
            if make_file and "--simulate" not in cmd:
                (self.item / "T2QZpy07j4s.mp4").write_bytes(b"video")
                (self.item / "T2QZpy07j4s.info.json").write_text(
                    json.dumps({"id": "T2QZpy07j4s", "formats": [{"url": "https://x.googlevideo.com/"}]}),
                    encoding="utf-8")
            return code
        return run

    def fetch(self, run, **kw):
        return video.fetch(a_video(), self.d, Path("D:/ff.exe"), python="py", run=run, probe=self.probe,
                           out=self.lines.append, **kw)

    def test_download_and_scrub(self):
        got = self.fetch(self.ytdlp())
        self.assertEqual((got.media, got.error), (self.item / "T2QZpy07j4s.mp4", None))
        info = json.loads((self.item / "T2QZpy07j4s.info.json").read_text(encoding="utf-8"))
        self.assertNotIn("formats", info)
        self.assertIn("[height<=2160]", self.calls[0][self.calls[0].index("-f") + 1])

    def test_downloaded_media_is_not_fetched_again(self):
        self.item.mkdir(parents=True)
        (self.item / "T2QZpy07j4s.mp4").write_bytes(b"video")
        got = self.fetch(self.ytdlp())
        self.assertEqual((got.media, self.calls), (self.item / "T2QZpy07j4s.mp4", []))

    def test_partial_download_does_not_count(self):
        self.item.mkdir(parents=True)
        (self.item / "T2QZpy07j4s.mp4.part").write_bytes(b"half")
        self.assertIsNone(video.media_file(self.item, "T2QZpy07j4s"))

    def test_dry_run_downloads_nothing(self):
        got = self.fetch(self.ytdlp(), dry_run=True)
        self.assertEqual((got.media, got.error), (None, None))
        self.assertIn("--simulate", self.calls[0])
        self.assertFalse(self.item.exists())

    def test_failures_name_the_reason(self):
        self.assertIn("exited 1", self.fetch(self.ytdlp(code=1, make_file=False)).error)
        self.meta = ""
        self.assertIn("couldn't read", self.fetch(self.ytdlp()).error)

    def test_long_music_is_capped(self):
        self.meta = '10196|["Music"]'
        self.fetch(self.ytdlp())
        self.assertIn("[height<=1080]", self.calls[0][self.calls[0].index("-f") + 1])
        self.assertTrue(any("music, 169 min: up to 1080p" in line for line in self.lines))


if __name__ == "__main__":
    unittest.main()
