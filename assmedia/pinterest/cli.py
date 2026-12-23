"""Pinterest's commands: `download`, and the shared ones (core/savecli.py)."""
from pathlib import Path

from assmedia.core import savecli
from assmedia.core.config import Config
from assmedia.core.saves import Platform

from .download import cmd_download
from .pins import private, scan

PLATFORM = Platform(key="pinterest", template=Path(__file__).with_name("page.template.json"), scan=scan,
                    private=private)
DOWNLOAD = savecli.Command(
    "download", "download new pins (you run this: it uses your login)",
    run=lambda cfg, args: cmd_download(cfg, full=args.full),
    arguments=lambda parser: parser.add_argument("--full", action="store_true",
                                                 help="no stop after 5 files already downloaded"))


def main(argv: list[str], config: Config) -> int:
    return savecli.main(argv, config, PLATFORM, (DOWNLOAD,))
