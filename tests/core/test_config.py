"""assmedia.toml: every path, account and program one instance needs."""
import tempfile
import unittest
from pathlib import Path

from assmedia.core.config import (PLATFORMS, DomainSettings, PeopleSettings, VaultFolders, WikiSettings,
                                    default_config_path, dirs, load_config, problems, split_config_arg)

ROOT = Path(__file__).resolve().parents[2]
X_SECTION = '[x]\nown = ["Me", "other"]\n'
IG_SECTION = '[instagram]\nsaved = "me"\n'
SAMPLE = ('[paths]\nraw = "D:/m/raw"\nstate = "D:/m/state"\nvault = "D:/v"\nffmpeg = "D:/tools/ffmpeg.exe"\n\n'
          '[gallery-dl]\ncookies = "firefox"\n\n' + X_SECTION + "\n" + IG_SECTION)


class ConfigTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write(self, text: str, data: bytes | None = None) -> Path:
        path = self.tmp / "assmedia.toml"
        if data is not None:
            path.write_bytes(data)
        else:
            path.write_text(text, encoding="utf-8")
        return path


class LoadTests(ConfigTestCase):
    def test_reads_all_keys(self):
        cfg = load_config(self.write(SAMPLE))
        self.assertEqual((cfg.raw, cfg.state, cfg.vault, cfg.ffmpeg, cfg.cookies),
                         (Path("D:/m/raw"), Path("D:/m/state"), Path("D:/v"), Path("D:/tools/ffmpeg.exe"), "firefox"))
        self.assertEqual(cfg.x.own_accounts, frozenset({"me", "other"}))  # lowercased
        self.assertEqual(cfg.instagram.saved_account, "me")

    def test_platform_without_section(self):
        cfg = load_config(self.write(SAMPLE.replace(X_SECTION, "")))
        self.assertIsNone(cfg.x)
        self.assertIsNotNone(cfg.instagram)

    def test_platform_settings_optional(self):
        cfg = load_config(self.write(SAMPLE.replace(X_SECTION, "[x]\n").replace(IG_SECTION, "[instagram]\n")))
        self.assertEqual(cfg.x.own_accounts, frozenset())
        self.assertIsNone(cfg.instagram.saved_account)

    def test_missing_file(self):
        path = self.tmp / "nope.toml"
        with self.assertRaises(FileNotFoundError) as ctx:
            load_config(path)
        self.assertIn(str(path), str(ctx.exception))

    def test_bad_toml_names_file(self):
        path = self.write(SAMPLE.replace('raw = "D:/m/raw"', 'raw = "D:\\m\\raw"'))
        with self.assertRaises(ValueError) as ctx:
            load_config(path)
        self.assertIn(str(path), str(ctx.exception))

    def test_bom_is_accepted(self):
        path = self.write("", data=b"\xef\xbb\xbf" + SAMPLE.encode("utf-8"))
        self.assertEqual(load_config(path).raw, Path("D:/m/raw"))

    def test_utf16_names_file(self):
        with self.assertRaisesRegex(ValueError, "not UTF-8"):
            load_config(self.write("", data=SAMPLE.encode("utf-16")))

    def test_missing_or_relative_path(self):
        for key in ("raw", "state", "vault", "ffmpeg"):
            line = next(l for l in SAMPLE.splitlines() if l.startswith(f"{key} ="))
            with self.assertRaisesRegex(ValueError, rf"paths\.{key} is missing"):
                load_config(self.write(SAMPLE.replace(line + "\n", "")))
            with self.assertRaisesRegex(ValueError, rf"paths\.{key} must be an absolute path"):
                load_config(self.write(SAMPLE.replace(line, f'{key} = "relative/{key}"')))

    def test_cookies_required(self):
        with self.assertRaisesRegex(ValueError, r"gallery-dl\.cookies"):
            load_config(self.write(SAMPLE.replace('cookies = "firefox"', "")))

    def test_tables_must_be_tables(self):
        with self.assertRaisesRegex(ValueError, r"\[x\] must be a table"):
            load_config(self.write('x = "on"\n' + SAMPLE.replace(X_SECTION, "")))  # top level, before [paths]

    def test_own_must_be_a_list(self):
        with self.assertRaisesRegex(ValueError, r"x\.own"):
            load_config(self.write(SAMPLE.replace('own = ["Me", "other"]', 'own = "me"')))

    def test_saved_account_must_be_text(self):
        with self.assertRaisesRegex(ValueError, r"instagram\.saved"):
            load_config(self.write(SAMPLE.replace('saved = "me"', 'saved = ""')))


def table(name: str, **values) -> str:
    """A TOML table to append to SAMPLE; each value is a str, a bool or a list of str (strings as literals)."""
    def lit(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        return "[" + ", ".join(f"'{s}'" for s in v) + "]" if isinstance(v, list) else f"'{v}'"
    return f"\n[{name}]\n" + "".join(f"{k} = {lit(v)}\n" for k, v in values.items())


class VaultFolderTests(ConfigTestCase):
    def test_defaults_when_no_table(self):
        cfg = load_config(self.write(SAMPLE))
        self.assertEqual(cfg.folders, VaultFolders())
        self.assertEqual(cfg.in_vault(cfg.folders.sources), Path("D:/v/wiki/sources"))

    def test_table_sets_sources(self):
        cfg = load_config(self.write(SAMPLE + table("vault", sources="Knowledge/wiki/sources/")))
        self.assertEqual(cfg.folders.sources, "Knowledge/wiki/sources")  # the trailing slash goes

    def test_folder_must_sit_inside_the_vault(self):
        for value in ("D:/elsewhere", "/abs", "../up", "wiki/../../up", "wiki\\sources", ""):
            with self.assertRaisesRegex(ValueError, r"vault\.sources", msg=value):
                load_config(self.write(SAMPLE + table("vault", sources=value)))

    def test_unknown_key_is_named(self):
        with self.assertRaisesRegex(ValueError, r"vault\.source\b"):
            load_config(self.write(SAMPLE + table("vault", source="x")))
        with self.assertRaisesRegex(ValueError, r"vault\.entities\b"):  # moved to [wiki]
            load_config(self.write(SAMPLE + table("vault", entities="x")))


class IntegrationTests(ConfigTestCase):
    """[wiki], [people] and [domains]: each vault integration is on only when its table is there."""

    def test_all_off_without_tables(self):
        cfg = load_config(self.write(SAMPLE))
        self.assertEqual((cfg.wiki, cfg.people, cfg.domains), (None, None, None))

    def test_empty_tables_take_the_defaults(self):
        cfg = load_config(self.write(SAMPLE + "\n[wiki]\n[people]\n[domains]\n"))
        self.assertEqual(cfg.wiki, WikiSettings())
        self.assertEqual((cfg.wiki.entities, cfg.wiki.concepts, cfg.wiki.lists, cfg.wiki.aliases),
                         ("wiki/entities", "wiki/concepts", True, True))
        self.assertEqual(cfg.people, PeopleSettings(folder="People"))
        self.assertEqual(cfg.domains, DomainSettings(hubs="Domains", folders=True))

    def test_each_key_is_read(self):
        cfg = load_config(self.write(
            SAMPLE + table("wiki", entities="K/wiki/entities", concepts="K/wiki/concepts", lists=False, aliases=False)
            + table("people", folder="Folk") + table("domains", hubs="Meta/Domains", folders=False)))
        self.assertEqual(cfg.wiki, WikiSettings("K/wiki/entities", "K/wiki/concepts", False, False))
        self.assertEqual(cfg.people.folder, "Folk")
        self.assertEqual(cfg.domains, DomainSettings("Meta/Domains", False))

    def test_switches_must_be_true_or_false(self):
        with self.assertRaisesRegex(ValueError, r"wiki\.lists must be true or false"):
            load_config(self.write(SAMPLE + table("wiki", lists="no")))

    def test_folders_must_sit_inside_the_vault(self):
        with self.assertRaisesRegex(ValueError, r"people\.folder"):
            load_config(self.write(SAMPLE + table("people", folder="D:/People")))
        with self.assertRaisesRegex(ValueError, r"domains\.hubs"):
            load_config(self.write(SAMPLE + table("domains", hubs="../Domains")))

    def test_unknown_key_is_named(self):
        with self.assertRaisesRegex(ValueError, r"domains\.hub\b"):
            load_config(self.write(SAMPLE + table("domains", hub="Domains")))


class YouTubeNotesTests(ConfigTestCase):
    def test_not_set_up_without_table(self):
        self.assertIsNone(load_config(self.write(SAMPLE)).youtube_notes)

    def test_one_folder_or_a_list(self):
        one = load_config(self.write(SAMPLE + table("youtube-notes", notes="YouTube"))).youtube_notes
        self.assertEqual((one.notes, one.pages), (("YouTube",), None))
        two = load_config(self.write(SAMPLE + table("youtube-notes", notes=["Clippings", "YouTube"],
                                                    pages="wiki/sources/YouTube"))).youtube_notes
        self.assertEqual((two.notes, two.pages), (("Clippings", "YouTube"), "wiki/sources/YouTube"))

    def test_notes_required_and_inside_the_vault(self):
        with self.assertRaisesRegex(ValueError, r"youtube-notes\.notes is missing"):
            load_config(self.write(SAMPLE + table("youtube-notes", pages="x")))
        with self.assertRaisesRegex(ValueError, r"youtube-notes\.notes"):
            load_config(self.write(SAMPLE + table("youtube-notes", notes=["D:/YouTube"])))
        with self.assertRaisesRegex(ValueError, r"youtube-notes\.pages"):
            load_config(self.write(SAMPLE + table("youtube-notes", notes="a", pages="../b")))

    def test_missing_notes_folder_is_a_problem(self):
        vault = self.tmp / "vault"
        (vault / "YouTube").mkdir(parents=True)
        ffmpeg = self.tmp / "ffmpeg.exe"
        ffmpeg.write_bytes(b"")
        text = (SAMPLE.replace('vault = "D:/v"', f'vault = "{vault.as_posix()}"')
                .replace('ffmpeg = "D:/tools/ffmpeg.exe"', f'ffmpeg = "{ffmpeg.as_posix()}"'))
        ok = load_config(self.write(text + table("youtube-notes", notes="YouTube")))
        self.assertEqual(problems(ok, "youtube-notes"), [])
        bad = load_config(self.write(text + table("youtube-notes", notes=["YouTube", "Clippings"])))
        self.assertEqual(problems(bad, "youtube-notes"), [f"youtube-notes.notes: no folder at {vault / 'Clippings'}"])


class DirsTests(ConfigTestCase):
    def test_dirs_split_raw_and_state(self):
        d = dirs(load_config(self.write(SAMPLE)), "x")
        self.assertEqual((d.items, d.threads, d.thumbs),
                         (Path("D:/m/raw/X/items"), Path("D:/m/raw/X/threads"), Path("D:/m/raw/X/thumbs")))
        self.assertEqual((d.crawl, d.tagging, d.build),
                         (Path("D:/m/state/X/_crawl"), Path("D:/m/state/X/tagging"), Path("D:/m/state/X/build")))

    def test_platform_folders(self):
        self.assertEqual(PLATFORMS, {"x": "X", "instagram": "Instagram"})
        self.assertEqual(dirs(load_config(self.write(SAMPLE)), "instagram").items, Path("D:/m/raw/Instagram/items"))


class ProblemTests(ConfigTestCase):
    def real(self, **over) -> str:
        vault = self.tmp / "vault"
        vault.mkdir(exist_ok=True)
        ffmpeg = self.tmp / "ffmpeg.exe"
        ffmpeg.write_bytes(b"")
        values = {"vault": vault.as_posix(), "ffmpeg": ffmpeg.as_posix()} | over
        return (SAMPLE.replace('vault = "D:/v"', f'vault = "{values["vault"]}"')
                .replace('ffmpeg = "D:/tools/ffmpeg.exe"', f'ffmpeg = "{values["ffmpeg"]}"'))

    def test_raw_and_state_need_not_exist(self):
        self.assertEqual(problems(load_config(self.write(self.real()))), [])

    def test_missing_vault_and_ffmpeg(self):
        cfg = load_config(self.write(self.real(vault="D:/nowhere/vault", ffmpeg="D:/nowhere/ffmpeg.exe")))
        found = problems(cfg)
        self.assertEqual(len(found), 2)
        self.assertTrue(found[0].startswith("paths.vault") and found[1].startswith("paths.ffmpeg"))



class OtherTests(unittest.TestCase):
    def test_split_config_arg(self):
        self.assertEqual(split_config_arg(["--config", "a.toml", "x", "pending"]), (Path("a.toml"), ["x", "pending"]))
        self.assertEqual(split_config_arg(["x", "pending"]), (None, ["x", "pending"]))
        with self.assertRaises(ValueError):
            split_config_arg(["--config"])

    def test_default_config_path(self):
        self.assertEqual(default_config_path(), ROOT / "assmedia.toml")

    def test_example_holds_no_instance_values(self):
        text = (ROOT / "assmedia.example.toml").read_text(encoding="utf-8")
        for word in ("V:/", "C:/Users", "FireSourcery", "firesourcery", "Vault0"):
            self.assertNotIn(word, text)
        cfg = load_config(ROOT / "assmedia.example.toml")
        self.assertIsNotNone(cfg.x)
        self.assertIsNotNone(cfg.instagram)


if __name__ == "__main__":
    unittest.main()
