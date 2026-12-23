"""assmedia.toml: every path, account and program one instance needs."""
import tempfile
import unittest
from pathlib import Path

from assmedia.core.config import (PLATFORMS, DomainSettings, PeopleSettings, VaultFolders, WikiSettings,
                                    default_config_path, dirs, load_config, problems, split_config_arg)
from assmedia.core.paths import source_folder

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
        self.assertEqual(problems(ok, "youtube"), [])
        bad = load_config(self.write(text + table("youtube-notes", notes=["YouTube", "Clippings"])))
        for platform in ("youtube-notes", "youtube"):  # without the folder, clipped videos would get second pages
            self.assertEqual(problems(bad, platform), [f"youtube-notes.notes: no folder at {vault / 'Clippings'}"])


class DirsTests(ConfigTestCase):
    def test_dirs_split_raw_and_state(self):
        d = dirs(load_config(self.write(SAMPLE)), "x")
        self.assertEqual((d.items, d.threads, d.thumbs),
                         (Path("D:/m/raw/X/items"), Path("D:/m/raw/X/threads"), Path("D:/m/raw/X/thumbs")))
        self.assertEqual((d.crawl, d.tagging, d.build),
                         (Path("D:/m/state/X/_crawl"), Path("D:/m/state/X/tagging"), Path("D:/m/state/X/build")))

    def test_platform_folders(self):
        self.assertEqual(PLATFORMS, {"x": "X", "instagram": "Instagram", "pinterest": "Pinterest",
                                     "youtube": "YouTube"})
        self.assertEqual(dirs(load_config(self.write(SAMPLE)), "instagram").items, Path("D:/m/raw/Instagram/items"))


class SavePlatformTests(ConfigTestCase):
    """[pinterest], [youtube], each platform's `pages` and `template`, and [paths] knap."""

    def load(self, extra: str, base: str = SAMPLE):
        return load_config(self.write(base + "\n" + extra))

    def refused(self, extra: str, message: str):
        with self.assertRaisesRegex(ValueError, message):
            self.load(extra)

    def test_left_out_means_not_set_up(self):
        cfg = self.load("")
        self.assertEqual((cfg.pinterest, cfg.youtube, cfg.knap), (None, None, None))

    def test_platform_pages_override_the_default(self):
        cfg = self.load('[pinterest]\nsaved = "me"\n',
                        SAMPLE.replace(IG_SECTION, IG_SECTION + 'pages = "Saves/IG"\n'))
        self.assertEqual(cfg.instagram.saved_account, "me")
        self.assertEqual(source_folder(cfg, "instagram"), "Saves/IG")
        self.assertEqual(source_folder(cfg, "pinterest"), "wiki/sources/Pinterest")
        self.assertEqual(source_folder(cfg, "x"), "wiki/sources/X")

    def test_pages_folder_works_without_the_platform_section(self):
        cfg = load_config(self.write(SAMPLE.replace(X_SECTION, "")))
        self.assertEqual(source_folder(cfg, "x"), "wiki/sources/X")

    def test_pinterest_keys(self):
        cfg = self.load('[pinterest]\nsaved = " me "\npages = "Pins/"\ntemplate = "T/pin.json"\n')
        self.assertEqual((cfg.pinterest.saved_account, cfg.pinterest.pages, cfg.pinterest.template),
                         ("me", "Pins", "T/pin.json"))
        self.assertIsNone(self.load("[pinterest]\n").pinterest.saved_account)

    def test_pinterest_boards(self):
        cfg = self.load('[pinterest]\nsaved = "me"\nboards = [" 2027-vision-board ", "more-ideas"]\n')
        self.assertEqual(cfg.pinterest.boards, ("2027-vision-board", "more-ideas"))
        self.assertEqual(self.load('[pinterest]\nsaved = "me"\n').pinterest.boards, ())
        for bad in ('"one"', '["me/one"]', '["2027 Vision Board"]', '[""]', "[1]"):
            self.refused(f"[pinterest]\nboards = {bad}\n", r"pinterest\.boards")

    def test_youtube_lists(self):
        url = "https://www.youtube.com/playlist?list=PL1"
        cfg = self.load(f'[youtube]\nlists = ["watch-later", "{url}"]\n')
        self.assertEqual(cfg.youtube.lists, ("watch-later", url))

    def test_every_playlist_and_a_folder_for_each(self):
        cfg = self.load('[youtube]\nlists = ["playlists", "watch-later"]\nfolders = true\n')
        self.assertEqual((cfg.youtube.lists, cfg.youtube.folders), (("playlists", "watch-later"), True))
        self.assertIs(self.load('[youtube]\nlists = ["playlists"]\n').youtube.folders, False)
        self.refused('[youtube]\nlists = ["playlists"]\nfolders = "yes"\n', r"youtube\.folders")

    def test_youtube_list_must_be_known_or_a_playlist(self):
        for bad in ('["history"]', '["https://www.youtube.com/watch?v=abc"]', '["https://x.y/?list=PL1"]', "[]", '"liked"'):
            self.refused(f"[youtube]\nlists = {bad}\n", r"youtube\.lists")
        self.refused("[youtube]\n", r"youtube\.lists")

    def test_folders_outside_the_vault_are_refused(self):
        self.refused('[pinterest]\npages = "../x"\n', r"pinterest\.pages")
        self.refused('[youtube]\nlists = ["liked"]\ntemplate = "D:/t.json"\n', r"youtube\.template")

    def test_a_misspelled_key_is_named(self):
        self.refused('[pinterest]\nsave = "me"\n', r"pinterest\.save isn't a known key")

    def test_youtube_and_youtube_notes_are_separate(self):
        cfg = self.load(table("youtube-notes", notes="YouTube"))
        self.assertIsNone(cfg.youtube)
        self.assertIsNotNone(cfg.youtube_notes)

    def test_knap_is_an_optional_absolute_path(self):
        line = 'ffmpeg = "D:/tools/ffmpeg.exe"\n'
        self.assertEqual(self.load("", SAMPLE.replace(line, line + 'knap = "D:/n/knap.cmd"\n')).knap, Path("D:/n/knap.cmd"))
        with self.assertRaisesRegex(ValueError, r"paths\.knap must be an absolute path"):
            self.load("", SAMPLE.replace(line, line + 'knap = "knap"\n'))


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
        self.assertIsNotNone(cfg.pinterest)
        self.assertIsNotNone(cfg.youtube)


if __name__ == "__main__":
    unittest.main()
