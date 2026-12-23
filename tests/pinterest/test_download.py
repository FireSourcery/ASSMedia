"""pinterest.download: the All Pins feed, then what's waiting."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from assmedia.core.config import PinterestSettings
from assmedia.core.gallerydl import fill
from assmedia.pinterest.download import TEMPLATE, cmd_download, conf_values, download_args
from tests.core.fixtures import config_with
from tests.pinterest.fixtures import make_pin


def strings(node) -> list[str]:
    if isinstance(node, dict):
        return [s for v in node.values() for s in strings(v)]
    return [s for v in node for s in strings(v)] if isinstance(node, list) else [node] if isinstance(node, str) else []


class ArgsTests(unittest.TestCase):
    def test_args(self):
        url = "https://www.pinterest.com/me/pins/"
        self.assertEqual(download_args(Path("c.conf"), "me", False), ["-c", "c.conf", "--abort", "5", url])
        self.assertEqual(download_args(Path("c.conf"), "me", True), ["-c", "c.conf", url])

    def test_conf_writes_only_under_raw_and_state(self):
        cfg = config_with(pinterest=PinterestSettings("me"))
        conf = fill(json.loads(TEMPLATE.read_text(encoding="utf-8")), conf_values(cfg))
        self.assertEqual(conf["downloader"]["ytdl"]["raw-options"]["ffmpeg_location"], "D:/tools/ffmpeg.exe")
        paths = [s for s in strings(conf) if s[1:3] == ":/" and s != "D:/tools/ffmpeg.exe"]
        self.assertGreaterEqual(len(paths), 4)
        for path in paths:
            self.assertTrue(path.startswith(("D:/m/raw/Pinterest/", "D:/m/state/Pinterest/")), path)
        self.assertEqual(conf["extractor"]["pinterest"]["cookies"], ["firefox"])


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def download(self, account="me", run=lambda args: 0, full=False, boards=()):
        cfg = config_with(raw=self.root / "raw", state=self.root / "state", vault=self.root / "vault",
                          pinterest=PinterestSettings(account, boards=boards))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cmd_download(cfg, full=full, run=run)
        return code, out.getvalue()

    def test_downloads_then_reports(self):
        calls = []

        def run(args):
            calls.append(args)
            make_pin(self.root / "raw" / "Pinterest" / "items", "1")
            make_pin(self.root / "raw" / "Pinterest" / "items", "2", count=3)
            return 4

        code, out = self.download(run=run)
        conf = self.root / "state" / "Pinterest" / "_crawl" / "gallery-dl.conf"
        self.assertEqual((code, calls), (0, [download_args(conf, "me", False)]))
        self.assertTrue(conf.is_file())
        self.assertIn("download: exit 4", out)
        self.assertIn("done: new 1, incomplete 1 (2)", out)

    IMAGES = {"136x136": {"url": "https://i/136.jpg", "width": 136}, "736x": {"url": "https://i/736.jpg", "width": 736},
              "474x": {"url": "https://i/474.jpg", "width": 474}, "orig": {"url": "https://i/orig.png", "width": 1000}}

    def test_a_refused_original_comes_in_the_next_size(self):
        items = self.root / "raw" / "Pinterest" / "items"
        calls = []

        def run(args):
            calls.append(args)
            if len(calls) == 1:
                make_pin(items, "1", [], count=1, images=self.IMAGES)                     # refused at full size
                make_pin(items, "2", ["2_01.jpg"], count=2, images=self.IMAGES)           # only partly there
                make_pin(items, "3", [], count=1, images=self.IMAGES, videos={"id": "v"})  # a video, not an image
            else:
                (items / "1" / "1_01.jpg").write_bytes(b"736")
            return 0

        code, out = self.download(run=run)
        self.assertEqual(calls[1:], [["--config-ignore", "-D", str(items / "1"), "-f", "1_01.{extension}", "https://i/736.jpg"]])
        self.assertIn("full size refused, took a smaller one: 1", out)
        self.assertIn("done: new 1, incomplete 2 (2, 3)", out)

    def test_named_boards_are_read_whole_after_the_feed(self):
        """A board's sections come after its own pins, so stopping at known pins would miss what's new in them."""
        calls = []
        code, out = self.download(run=lambda args: calls.append(args) or (4 if "gone" in args[-1] else 0), boards=("gone", "b-2"))
        conf = str(self.root / "state" / "Pinterest" / "_crawl" / "gallery-dl.conf")
        self.assertEqual(calls, [download_args(Path(conf), "me", False), ["-c", conf, "https://www.pinterest.com/me/gone/"],
                                 ["-c", conf, "https://www.pinterest.com/me/b-2/"]])
        self.assertEqual(code, 0)
        self.assertIn("board gone: exit 4; check its name in [pinterest] boards", out)
        self.assertIn("board b-2: exit 0\n", out)

    def test_full(self):
        calls = []
        self.download(run=lambda args: calls.append(args) or 0, full=True)
        self.assertNotIn("--abort", calls[0])

    def test_no_account_refuses(self):
        code, out = self.download(account=None, run=lambda args: self.fail("gallery-dl was started"))
        self.assertEqual(code, 2)
        self.assertIn("[pinterest] saved", out)

    def test_gallery_dl_missing(self):
        def run(args):
            raise FileNotFoundError("no python")
        self.assertEqual(self.download(run=run)[0], 2)


if __name__ == "__main__":
    unittest.main()
