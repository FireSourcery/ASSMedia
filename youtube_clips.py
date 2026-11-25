"""YouTube clippings: download each clipped video with yt-dlp and move its clipping to wiki/sources/YouTube/.

    py -I <project>\\youtube_clips.py [--config <toml>] [--dry-run] [--only <id or note name>] [--max-height N]
                                     [--cookies]

Reads the same assmedia.toml as assmedia.py: [paths] vault, raw, state and ffmpeg, and [gallery-dl] cookies for
--cookies. README.md, "YouTube clippings", has what it does to each clipping.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from assmedia.core.config import default_config_path, load_config, split_config_arg  # noqa: E402
from assmedia.youtube.clips import main  # noqa: E402


def run(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # titles with emoji on a cp1252 console
    try:
        path, rest = split_config_arg(argv)
        cfg = load_config(path or default_config_path())
    except (FileNotFoundError, ValueError) as exc:
        print(f"youtube_clips: {exc}", file=sys.stderr)
        return 2
    if not cfg.vault.is_dir():
        print(f"youtube_clips: paths.vault: no folder at {cfg.vault}", file=sys.stderr)
        return 2
    return main(rest, config=cfg)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
