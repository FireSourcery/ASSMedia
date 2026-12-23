"""core.page: a rendered name as a file name, cutting only the title."""
import unittest

from assmedia.core.page import fit_name

LONG = ("word " * 40).strip()


class FitNameTests(unittest.TestCase):
    def test_a_short_name_stays(self):
        self.assertEqual(fit_name("Night drive (nasa)", "Night drive", "Photo"), "Night drive (nasa)")

    def test_only_the_title_is_cut(self):
        after = fit_name(f"{LONG} (nasa)", LONG, "Photo")
        self.assertTrue(after.endswith("word (nasa)"), after)
        self.assertLessEqual(len(after), 80)
        self.assertGreater(len(after), 70)
        before = fit_name(f"NASA – {LONG}", LONG, "Video")
        self.assertTrue(before.startswith("NASA – word"), before)
        self.assertLessEqual(len(before), 80)

    def test_bytes_count_too(self):
        name = fit_name("猫" * 79 + " (a)", "猫" * 79, "Photo")
        self.assertTrue(name.endswith(" (a)"))
        self.assertLessEqual(len(name.encode("utf-8")), 200)

    def test_a_title_the_name_does_not_hold_cuts_the_end(self):
        self.assertLessEqual(len(fit_name(LONG, "something else", "Photo")), 80)

    def test_an_author_longer_than_the_limit(self):
        self.assertLessEqual(len(fit_name(f"T ({'a' * 100})", "T", "Photo")), 80)

    def test_illegal_characters(self):
        self.assertEqual(fit_name("What?! a/b", "What?! a/b", "Photo"), "What ! a b")

    def test_a_name_without_words_takes_the_fallback(self):
        for name in ("???", "", " – ", "★★★"):
            self.assertEqual(fit_name(name, name, "Photo"), "Photo")


if __name__ == "__main__":
    unittest.main()
