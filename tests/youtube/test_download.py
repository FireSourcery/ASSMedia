"""youtube.download: an account's lists, first every video's metadata, then the videos."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from assmedia.core.config import YouTubeSettings
from assmedia.youtube import download, video
from tests.core.fixtures import config_with

A, B, C, D = "AAAAAAAAAAA", "-BBBBBBBBBB", "CCCCCCCCCCC", "DDDDDDDDDDD"
DAY1, DAY5 = date(2026, 12, 1), date(2026, 12, 5)
MIX = "https://www.youtube.com/playlist?list=PLmix"


def listing(title: str, *ids: str, **titles: str) -> dict:
    """What `yt-dlp --flat-playlist -J` prints for a playlist; `titles` renames single videos."""
    return {"title": title, "webpage_url": f"https://y/{title}",
            "entries": [{"id": i, "title": titles.get(i.strip("-"), "A video")} for i in ids]}


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.lists = {":ytwatchlater": listing("Watch later", A, B), ":ytfav": listing("Liked videos", B, C)}
        self.configured = ("watch-later", "liked")
        self.infos: dict[str, dict | None] = {}  # None: yt-dlp can't read that video
        self.calls: list[list[str]] = []
        self.probes: list[list[str]] = []
        self.failing_media: set[str] = set()

    @property
    def cfg(self):
        return config_with(raw=self.root / "raw", state=self.root / "state", vault=self.root / "vault",
                           youtube=YouTubeSettings(self.configured))

    @property
    def items(self) -> Path:
        return self.root / "raw" / "YouTube" / "items"

    def probe(self, cmd, cwd):
        self.probes.append(cmd)
        found = self.lists.get(cmd[-1])
        return (0, found if isinstance(found, str) else json.dumps(found)) if found else (1, "")

    def run_ytdlp(self, cmd, cwd):
        self.calls.append(cmd)
        if "-a" in cmd:
            for url in Path(cmd[cmd.index("-a") + 1]).read_text(encoding="utf-8").split():
                vid = url.rsplit("=", 1)[1]
                info = self.infos.get(vid, {"duration": 60, "categories": ["Comedy"], "live_status": "not_live"})
                if info is not None:
                    folder = self.items / vid
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / f"{vid}.info.json").write_text(json.dumps({"id": vid, "formats": ["x"], **info}), encoding="utf-8")
            return 1
        vid = cmd[-1].rsplit("=", 1)[1]
        if vid in self.failing_media:
            return 1
        (self.items / vid / f"{vid}.mp4").write_bytes(b"video")
        return 0

    def download(self, *, metadata=True, media=True, today=DAY1):
        self.calls, self.probes, self.lines = [], [], []
        return download.cmd_download(self.cfg, metadata=metadata, media=media, today=today, run=self.run_ytdlp,
                                     probe=self.probe, out=self.lines.append)

    def asked(self) -> list[str]:
        """The videos whose metadata the last download asked for."""
        batch = next((c[c.index("-a") + 1] for c in self.calls if "-a" in c), None)
        return [u.rsplit("=", 1)[1] for u in Path(batch).read_text(encoding="utf-8").split()] if batch else []

    def info(self, vid: str) -> dict:
        return json.loads((self.items / vid / f"{vid}.info.json").read_text(encoding="utf-8"))


class RecordTests(Case):
    def recorded(self) -> dict:
        return download.read_lists(download.lists_dir(self.cfg))

    def record(self, key, found, day):
        return download.record_list(download.lists_dir(self.cfg), key, found, day)

    def test_first_seen_is_kept(self):
        self.record("WL", listing("Watch later", A), DAY1)
        self.assertEqual(self.record("WL", listing("Watch later", A, C), DAY5), 0)
        self.assertEqual(self.recorded(), {A: (("Watch later",), DAY1), C: (("Watch later",), DAY5)})

    def test_two_lists(self):
        self.record("WL", listing("Watch later", A), DAY5)
        self.record("LL", listing("Liked videos", A), DAY1)
        self.assertEqual(self.recorded(), {A: (("Liked videos", "Watch later"), DAY1)})
        self.assertEqual(download.read_lists(download.lists_dir(self.cfg), only=["WL", "none"]), {A: (("Watch later",), DAY5)})

    def test_a_video_that_left_the_list_stays_recorded(self):
        self.record("WL", listing("Watch later", A), DAY1)
        self.record("WL", listing("Watch later", C), DAY5)
        self.assertEqual(sorted(self.recorded()), sorted([A, C]))

    def test_private_and_deleted_are_skipped(self):
        found = listing("Watch later", A, C, D, AAAAAAAAAAA="[Private video]", CCCCCCCCCCC="[Deleted video]")
        found["entries"] += [None, {"id": B, "title": None, "duration": None}]  # how YouTube lists one, 2026-12-23
        self.assertEqual(self.record("WL", found, DAY1), 3)
        self.assertEqual(list(self.recorded()), [D])

    def test_nothing_recorded(self):
        self.assertEqual(self.recorded(), {})


class DownloadTests(Case):
    def test_both_passes(self):
        self.assertEqual(self.download(), 0)
        self.assertEqual(self.asked(), [A, B, C])
        self.assertNotIn("formats", self.info(A))
        self.assertEqual(sorted(p.name for p in self.items.glob("*/*.mp4")), sorted(f"{v}.mp4" for v in (A, B, C)))
        self.assertEqual(self.lines[-1], "done: new 3, private or deleted 0, no metadata 0, downloaded 3, failed 0")
        self.assertTrue(all("firefox" in cmd for cmd in self.calls + self.probes))

    def test_the_metadata_command(self):
        self.download(media=False)
        cmd, = self.calls
        for flag in ("--skip-download", "--write-info-json", "--write-thumbnail"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("-t") + 1], "sleep")
        self.assertEqual(cmd[cmd.index("-P") + 1], str(self.items))

    def test_a_second_run_asks_only_for_new_videos(self):
        self.download()
        self.lists[":ytfav"] = listing("Liked videos", B, C, D)
        self.download(today=DAY5)
        self.assertEqual(self.asked(), [D])
        self.assertEqual(self.lines[-1], "done: new 1, private or deleted 0, no metadata 0, downloaded 1, failed 0")
        self.download()
        self.assertEqual(self.calls, [])

    def test_media_pass_uses_the_metadata_it_has(self):
        self.infos[A] = {"duration": 7200, "categories": ["Music"], "live_status": "not_live", "title": "kept"}
        self.download(media=False)
        self.download(metadata=False)
        self.assertEqual(self.probes, [])  # no list read, no video probed
        cmd = next(c for c in self.calls if c[-1].endswith(A))
        self.assertIn("[height<=1080]", cmd[cmd.index("-f") + 1])
        self.assertNotIn("--write-info-json", cmd)
        self.assertEqual(cmd[cmd.index("-t") + 1], "sleep")
        self.assertEqual(self.info(A)["title"], "kept")

    def test_a_run_closed_halfway_leaves_no_stream_urls(self):
        self.download(media=False)
        path = self.items / A / f"{A}.info.json"
        path.write_text(json.dumps({"id": A, "live_status": "not_live", "formats": [{"url": "https://signed"}]}), encoding="utf-8")
        self.download(metadata=False)
        self.assertNotIn("signed", path.read_text(encoding="utf-8"))

    def test_one_pass_only(self):
        self.download(media=False)
        self.assertEqual((len(self.calls), list(self.items.glob("*/*.mp4"))), (1, []))

    def test_a_failed_list_changes_nothing(self):
        self.download()
        folder = download.lists_dir(self.cfg)
        before = (folder / "WL.json").read_bytes()
        del self.lists[":ytwatchlater"]
        self.lists[":ytfav"] = listing("Liked videos", D)
        self.assertEqual(self.download(today=DAY5), 1)
        self.assertEqual((folder / "WL.json").read_bytes(), before)
        self.assertEqual(self.asked(), [D])
        self.assertTrue(any("watch-later" in line and "couldn't be read" in line for line in self.lines))

    def test_a_list_taken_out_of_the_config_is_left_alone(self):
        self.download(media=False)
        self.configured = ("watch-later",)
        self.download(metadata=False)
        self.assertEqual(sorted(p.stem for p in self.items.glob("*/*.mp4")), sorted([A, B]))

    def test_a_playlist_url(self):
        self.configured = (MIX,)
        self.lists[MIX] = listing("My mix", A)
        self.download(media=False)
        self.assertTrue((download.lists_dir(self.cfg) / "PLmix.json").is_file())

    FEED = "https://www.youtube.com/feed/playlists"

    def account(self, **playlists: tuple[str, ...]) -> None:
        """The account's playlists page, by playlist id, each with its videos."""
        self.lists[self.FEED] = {"entries": [{"id": key, "title": key.lower()} for key in playlists]}
        for key, ids in playlists.items():
            self.lists[f"https://www.youtube.com/playlist?list={key}"] = listing(key.lower(), *ids)

    def test_every_playlist_but_the_two_with_names_of_their_own(self):
        self.configured = ("playlists",)
        self.account(PLone=(A,), LL=(B,), WL=(B,), PLtwo=(C, D))
        self.assertEqual(self.download(media=False), 0)
        self.assertEqual(sorted(p.stem for p in download.lists_dir(self.cfg).glob("*.json")), ["PLone", "PLtwo"])
        self.assertEqual(self.asked(), [A, C, D])

    def test_a_playlist_added_later_is_picked_up_and_a_removed_one_stops(self):
        self.configured = ("playlists",)
        self.account(PLone=(A,), PLtwo=(C,))
        self.download(media=False)
        del self.lists["https://www.youtube.com/playlist?list=PLone"]
        self.account(PLtwo=(C,), PLnew=(D,))
        self.assertEqual(self.download(), 0)
        self.assertEqual(sorted(p.stem for p in self.items.glob("*/*.mp4")), sorted([C, D]))

    def test_media_alone_uses_the_playlists_read_last(self):
        self.configured = ("playlists", "watch-later")
        self.account(PLone=(C,))
        self.download(media=False)
        self.download(metadata=False)
        self.assertEqual(self.probes, [])
        self.assertEqual(sorted(p.stem for p in self.items.glob("*/*.mp4")), sorted([A, B, C]))
        self.assertIn("3 videos to download", self.lines)

    def test_a_playlists_page_that_cannot_be_read(self):
        self.configured = ("playlists", "watch-later")
        self.account(PLone=(C,))
        self.download(media=False)
        for reply in (None, "null"):
            del self.lists[self.FEED]
            self.lists[self.FEED] = reply
            self.assertEqual(self.download(media=False), 1)
            self.assertTrue(any(line.startswith("playlists") and "couldn't be read" in line for line in self.lines), self.lines)
            self.assertIn("https://www.youtube.com/playlist?list=PLone", [p[-1] for p in self.probes])  # the ones known already

    def test_failures_are_counted_and_the_rest_goes_on(self):
        self.infos[A] = None
        self.failing_media = {B}
        self.assertEqual(self.download(), 1)
        self.assertEqual(self.lines[-1], "done: new 2, private or deleted 0, no metadata 1, downloaded 1, failed 1")

    def test_a_live_stream_waits(self):
        self.infos[A] = {"live_status": "is_upcoming"}
        self.assertEqual(self.download(), 0)
        self.assertFalse((self.items / A / f"{A}.mp4").exists())
        self.infos[A] = {"live_status": "was_live", "duration": 5, "categories": []}
        self.download()
        self.assertEqual(self.asked(), [A])  # its details are read again until it's over
        self.assertTrue((self.items / A / f"{A}.mp4").exists())


class FetchDefaultsTests(unittest.TestCase):
    def test_notes_still_get_todays_command(self):
        clip = video.Video(video_id=A, url="https://youtu.be/" + A)
        cmd = video.ytdlp_command("py", clip, Path("D:/i"), Path("D:/ff.exe"), 1080, "firefox")
        self.assertEqual(cmd, ["py", "-m", "yt_dlp", "--no-playlist", "--ffmpeg-location", str(Path("D:/ff.exe")), "-f",
                               video.format_spec(1080), "--merge-output-format", "mp4", "--cookies-from-browser", "firefox",
                               "--newline", "--write-info-json", "--no-write-playlist-metafiles", "-P", str(Path("D:/i")),
                               "-o", "%(id)s.%(ext)s", "--", clip.url])


if __name__ == "__main__":
    unittest.main()
