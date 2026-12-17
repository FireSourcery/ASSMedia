"""assmedia.instagram.cli.paths: every Instagram path from the config."""
import re
import unittest
from pathlib import Path

from assmedia.core.config import DomainSettings, InstagramSettings, PeopleSettings, VaultFolders, WikiSettings
from assmedia.instagram.cli import paths
from tests.core.fixtures import config_with

PKG = Path(__file__).resolve().parents[2] / "assmedia" / "instagram"


class PathsTests(unittest.TestCase):
    CFG = config_with(raw="D:/r", state="D:/s", vault="D:/v", ffmpeg="D:/f.exe",
                      instagram=InstagramSettings(saved_account="me"))

    def test_paths_from_config(self):
        p = paths(self.CFG)
        self.assertEqual((p.items, p.thumbs_dir, p.tagging, p.build),
                         (Path("D:/r/Instagram/items"), Path("D:/r/Instagram/thumbs"), Path("D:/s/Instagram/tagging"),
                          Path("D:/s/Instagram/build")))
        self.assertEqual((p.items_url, p.thumbs_url), ("file:///D:/r/Instagram/items", "file:///D:/r/Instagram/thumbs"))
        self.assertEqual((p.vault, p.pages), (Path("D:/v"), Path("D:/v/wiki/sources/Instagram")))
        self.assertEqual(p.ffmpeg, Path("D:/f.exe"))
        self.assertEqual([c.name for c in p.collections], ["Instagram", "X"])
        self.assertEqual(p.collections[1].items, Path("D:/r/X/items"))  # X seen in full, from the one config

    def test_vault_folders_from_config(self):
        p = paths(config_with(vault="D:/v", folders=VaultFolders(sources="K/wiki/sources"),
                              wiki=WikiSettings(entities="K/wiki/entities", concepts="K/wiki/concepts"),
                              people=PeopleSettings(folder="Folk"), domains=DomainSettings(hubs="Meta/Domains")))
        self.assertEqual((p.pages, p.entities, p.concepts, p.people, p.domains),
                         (Path("D:/v/K/wiki/sources/Instagram"), Path("D:/v/K/wiki/entities"),
                          Path("D:/v/K/wiki/concepts"), Path("D:/v/Folk"), Path("D:/v/Meta/Domains")))

    def test_vault_thumb_mode(self):
        self.assertEqual(paths(self.CFG, "vault").thumbs_dir, Path("D:/v/raw/Instagram/_thumbs"))

    def test_no_instance_values_in_code(self):
        pattern = re.compile(r"V:[\\/]|firesourcery|firefox|Vault0", re.IGNORECASE)
        hits = [f"{path.name}:{n}" for path in sorted(PKG.glob("*.py"))
                for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if pattern.search(line)]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
