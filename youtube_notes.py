"""YouTube notes: download the video each note links, and embed it in the note.

    py -I <project>\\youtube_notes.py [--config <toml>] [--dry-run] [--only <id or note name>] [--max-height N]
                                     [--cookies]

Reads the same assmedia.toml as assmedia.py: [paths] vault, raw, state and ffmpeg, [youtube-notes] for which
notes, and [gallery-dl] cookies for --cookies. README.md, "YouTube notes", has what it does to each note.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from assmedia.core.config import default_config_path, load_config, problems, split_config_arg  # noqa: E402
from assmedia.youtube.notes import main  # noqa: E402


def run(argv: list[str]) -> int:
    try:
        path, rest = split_config_arg(argv)
        path = path or default_config_path()
        cfg = load_config(path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"youtube_notes: {exc}", file=sys.stderr)
        return 2
    if cfg.youtube_notes is None:
        print(f"youtube_notes: [youtube-notes] isn't set up in {path}", file=sys.stderr)
        return 2
    found = problems(cfg, "youtube-notes")
    for line in found:
        print(f"youtube_notes: {line}", file=sys.stderr)
    return 2 if found else main(rest, config=cfg)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # titles with emoji on a cp1252 console
    sys.exit(run(sys.argv[1:]))
