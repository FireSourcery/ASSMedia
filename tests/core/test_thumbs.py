"""core.thumbs: the cover's width, and a full-size frame for a video's banner."""
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock

from assmedia.core.thumbs import make_thumb_file


class WidthTests(unittest.TestCase):
    def run_with(self, **kwargs) -> list[str]:
        seen = []

        def fake(args, **_):
            seen.append(args)
            Path(args[-1]).write_bytes(b"jpg")
            return CompletedProcess(args, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp, mock.patch("assmedia.core.thumbs.subprocess.run", fake):
            make_thumb_file(Path("a.mp4"), Path(tmp) / "t.jpg", Path("ffmpeg"), "a", **kwargs)
        self.assertEqual(len(seen), 1)
        return seen[0]

    def test_the_default_is_a_360_pixel_thumbnail(self):
        self.assertIn("scale=360:-2", self.run_with())

    def test_no_width_keeps_the_frames_size(self):
        self.assertFalse([a for a in self.run_with(width=None) if "scale" in a or a == "-vf"])


if __name__ == "__main__":
    unittest.main()
