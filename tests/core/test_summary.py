"""core.summary: one useful line from a post's own text."""
import unittest

from assmedia.core.summary import is_clipped, summary


class SummaryTests(unittest.TestCase):
    def test_links_are_dropped(self):
        self.assertEqual(summary(["http://www.solidworks.com This video is part one of a series"], "SolidWorks"),
                         "This video is part one of a series")

    def test_labels_plugs_and_the_title_are_passed_over(self):
        text = "FOLLOW US:\nhttps://x.y\nMy Title Goes Here Now\nToo short\nSubscribe for more videos like this\n" \
               "A real sentence about the thing."
        self.assertEqual(summary([text], "My title goes here now"), "A real sentence about the thing.")

    def test_the_next_text_is_used_when_the_first_gives_nothing(self):
        self.assertEqual(summary(["", "Text read from the linked page."], "T"), "Text read from the linked page.")
        self.assertEqual(summary(["One good line of text.", "Another good line of text."], "T"), "One good line of text.")

    def test_nothing_useful(self):
        self.assertEqual(summary(["Subscribe for more videos like this", ""], "T"), "")
        self.assertEqual(summary([], "T"), "")

    def test_contact_details_are_never_used(self):
        self.assertEqual(summary(["Write to me at someone@example.com for a quote"], "T"), "")

    def test_a_long_line_ends_at_a_sentence_or_a_word(self):
        sentence = "This sentence is long enough to stand on its own as a description."
        self.assertEqual(summary([sentence + " " + "more words " * 30], "T"), sentence)
        cut = summary(["words " * 60], "T")
        self.assertTrue(cut.endswith("words…"), cut)
        self.assertLessEqual(len(cut), 201)


class ClippedTests(unittest.TestCase):
    FULL = "Arduino code here: https://sfe.io/t470\n\nThis is a demonstration of a visualizer."

    def test_a_cut_copy_with_lost_line_breaks(self):
        for ending in ("...", "…"):
            self.assertTrue(is_clipped("Arduino code here: https://sfe.io/t470This is a demonst" + ending, self.FULL))
        self.assertTrue(is_clipped("Arduino code here: https://sfe.io/t470This is a demonstration of a visualizer.", self.FULL))

    def test_anything_else_is_the_users(self):
        for text in ("Arduino", "Watch this first...", "", "Arduino code here: and my note..."):
            self.assertFalse(is_clipped(text, self.FULL))


if __name__ == "__main__":
    unittest.main()
