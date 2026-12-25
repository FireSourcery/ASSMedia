"""scripts/migrate_frontmatter.py: X and Instagram pages from their first properties to the ones every platform shares."""
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from assmedia.core.yamlfm import split
from scripts.migrate_frontmatter import main, migrate, migrated
from tests.core.fixtures import config_with

TODAY = date(2026, 12, 24)
X_PAGE = """---
type: source
source: X
tweet_id: "2120898994368827422"
source_url: https://x.com/ann/status/2120898994368827422
source_author: ann
source_author_name: Ann B
published: 2026-11-12
saved: 2026-11-14
media: carousel
files: 5
people:
  - "[[Ann B]]"
subjects: []
themes:
  - "[[AI art]]"
hashtags:
  - AIart
domain: []
description: 'A phoenix: red and gold.'
online: true
thumbnail: file:///V:/Media/X/thumbs/2120898994368827422.jpg
created: 2026-11-14
tags:
  - source
  - x
created_by: claude
---

# Phoenix princess (ann)

![](file:///V:/Media/X/items/1/1_01.jpg)

> source: X
"""
X_MIGRATED = """---
type: source
source_platform: "X"
source_id: "2120898994368827422"
source_url: https://x.com/ann/status/2120898994368827422
title: "Phoenix princess"
source_author: ann
source_author_name: Ann B
published: 2026-11-12
saved: 2026-11-14
media: carousel
files: 5
lists: []
hashtags:
  - AIart
pinned: false
cover: "file:///V:/Media/X/thumbs/2120898994368827422.jpg"
description: 'A phoenix: red and gold.'
people:
  - "[[Ann B]]"
subjects: []
themes:
  - "[[AI art]]"
domain: []
tagged: 2026-11-14
online: true
created: 2026-11-14
tags:
  - source
  - x
created_by: claude
---

# Phoenix princess (ann)

![](file:///V:/Media/X/items/1/1_01.jpg)

> source: X
"""


class MigratedTests(unittest.TestCase):
    """One page's text."""

    def test_an_x_page_gets_the_shared_properties_and_keeps_its_other_lines_and_text(self):
        self.assertEqual(migrated(X_PAGE), X_MIGRATED)

    def test_an_instagram_page_takes_its_id_from_shortcode(self):
        page = X_PAGE.replace("source: X\ntweet_id: \"2120898994368827422\"", "source: Instagram\nshortcode: Cr3yZ7-MTwS")
        props = split(migrated(page))[0]
        self.assertEqual((props["source_platform"], props["source_id"]), ("Instagram", "Cr3yZ7-MTwS"))
        self.assertNotIn("shortcode", props)

    def test_no_banner_is_written(self):
        self.assertNotIn("banner", split(migrated(X_PAGE))[0])

    def test_a_page_already_migrated_is_not_one_to_migrate(self):
        self.assertIsNone(migrated(X_MIGRATED))

    def test_a_source_page_of_another_kind_is_not_one_to_migrate(self):
        self.assertIsNone(migrated('---\ntype: source\nsource: "[[raw/X.pdf]]"\n---\n\n# X\n'))
        self.assertIsNone(migrated("---\ntype: source\nsource: X\n---\n\n# No post id\n"))

    def test_the_id_after_a_taken_name_is_not_part_of_the_title(self):
        page = X_PAGE.replace("# Phoenix princess (ann)", "# Phoenix (red) (ann) - 2120898994368827422")
        self.assertEqual(split(migrated(page))[0]["title"], "Phoenix (red)")

    def test_a_heading_without_the_author_is_the_title_as_it_is(self):
        page = X_PAGE.replace("# Phoenix princess (ann)", "# My own heading")
        self.assertEqual(split(migrated(page))[0]["title"], "My own heading")

    def test_a_page_without_a_heading_gets_an_empty_title(self):
        self.assertIsNone(split(migrated(X_PAGE.replace("# Phoenix princess (ann)\n", "")))[0]["title"])

    def test_a_post_without_media_gets_an_empty_cover(self):
        page = X_PAGE.replace("thumbnail: file:///V:/Media/X/thumbs/2120898994368827422.jpg", "thumbnail:")
        self.assertIn("\ncover:\n", migrated(page))

    def test_what_i_added_to_a_page_is_kept(self):
        page = X_PAGE.replace("created_by: claude", "created_by: claude\npinned: true\nrating: 5")
        props = split(migrated(page))[0]
        self.assertEqual((props["pinned"], props["rating"]), (True, "5"))

    def test_windows_line_endings_stay(self):
        self.assertEqual(migrated(X_PAGE.replace("\n", "\r\n")), X_MIGRATED.replace("\n", "\r\n"))


class MigrateTests(unittest.TestCase):
    """A platform's folder of pages."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault, self.state = self.root / "vault", self.root / "state"
        self.pages = self.vault / "Media" / "X"
        self.pages.mkdir(parents=True)
        self.page = self.write("Phoenix princess (ann).md", X_PAGE)
        self.said: list[str] = []

    def write(self, name: str, text: str) -> Path:
        path = self.pages / name
        path.write_bytes(text.encode("utf-8"))
        return path

    def run_it(self, **options) -> dict[str, int]:
        backup = self.state / "X" / "migrate-backup"
        return migrate(self.pages, backup, TODAY, **{"dry_run": False, "only": None, "out": self.said.append, **options})

    def test_pages_are_rewritten_and_the_originals_kept(self):
        self.assertEqual(self.run_it()["migrated"], 1)
        self.assertEqual(self.page.read_text(encoding="utf-8"), X_MIGRATED)
        kept = self.state / "X" / "migrate-backup" / "2026-12-24" / self.page.name
        self.assertEqual(kept.read_text(encoding="utf-8"), X_PAGE)

    def test_a_dry_run_counts_and_writes_nothing(self):
        self.assertEqual(self.run_it(dry_run=True)["migrated"], 1)
        self.assertEqual(self.page.read_text(encoding="utf-8"), X_PAGE)
        self.assertFalse(self.state.exists())

    def test_a_second_run_changes_nothing_and_keeps_the_first_backup(self):
        self.run_it()
        self.assertEqual(self.run_it(), {"migrated": 0, "other": 1, "unreadable": 0})
        kept = self.state / "X" / "migrate-backup" / "2026-12-24" / self.page.name
        self.assertEqual(kept.read_text(encoding="utf-8"), X_PAGE)

    def test_a_page_whose_properties_cannot_be_read_safely_is_left_and_named(self):
        odd = X_PAGE.replace("online: true", "online: true  # still up")
        page = self.write("Odd (ann).md", odd)
        self.assertEqual(self.run_it(), {"migrated": 1, "other": 0, "unreadable": 1})
        self.assertEqual(page.read_text(encoding="utf-8"), odd)
        self.assertTrue(any("Odd (ann)" in line and "still up" in line for line in self.said), self.said)

    def test_only_takes_one_page_by_its_id_or_its_name(self):
        other = self.write("Other (ann).md", X_PAGE.replace("2120898994368827422", "7"))
        self.assertEqual(self.run_it(only="7")["migrated"], 1)
        self.assertEqual(self.page.read_text(encoding="utf-8"), X_PAGE)
        self.assertIn('source_id: "7"', other.read_text(encoding="utf-8"))
        self.assertEqual(self.run_it(only="Phoenix princess (ann)")["migrated"], 1)

    def test_a_dry_run_of_one_page_shows_its_new_properties(self):
        self.run_it(dry_run=True, only="2120898994368827422")
        self.assertIn('source_platform: "X"', "\n".join(self.said))


class MainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "vault"
        (self.vault / "wiki" / "sources" / "X").mkdir(parents=True)

    def call(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(argv), config=config_with(raw=self.root / "raw", state=self.root / "state", vault=self.vault))
        return code, out.getvalue(), err.getvalue()

    def test_it_reads_the_platforms_pages_folder_from_the_config(self):
        page = self.vault / "wiki" / "sources" / "X" / "Phoenix princess (ann).md"
        page.write_bytes(X_PAGE.encode("utf-8"))
        code, out, _ = self.call("x")
        self.assertEqual((code, page.read_text(encoding="utf-8")), (0, X_MIGRATED))
        self.assertIn("migrated 1", out)

    def test_a_missing_pages_folder_is_named(self):
        code, _, err = self.call("instagram")
        self.assertEqual(code, 2)
        self.assertIn("Instagram", err)


if __name__ == "__main__":
    unittest.main()
