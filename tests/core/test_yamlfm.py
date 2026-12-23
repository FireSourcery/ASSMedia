import unittest
from datetime import date

from assmedia.core.yamlfm import add_aliases, dump, prop_rows, replace_props, set_props, split, unreadable_lines


class DumpTests(unittest.TestCase):
    def test_dump_quotes_hashtags(self):
        self.assertIn('  - "#A"', dump([("hashtags", ["#A"])]))

    def test_dump_types(self):
        lines = dump([("published", date(2026, 11, 6)), ("online", True),
                      ("saved_rank", None), ("themes", []), ("files", 2)]).splitlines()
        self.assertIn("published: 2026-11-06", lines)
        self.assertIn("online: true", lines)
        self.assertIn("saved_rank:", lines)
        self.assertIn("themes: []", lines)
        self.assertIn("files: 2", lines)
        self.assertIn("ratio: 1.5", dump([("ratio", 1.5)]))

    def test_dump_frame(self):
        text = dump([("a", "b")])
        self.assertTrue(text.startswith("---\n"))
        self.assertTrue(text.endswith("\n---\n"))

    def test_dump_keeps_unicode(self):
        self.assertIn('t: "Sandra 🌸"', dump([("t", "Sandra 🌸")]))


class SplitTests(unittest.TestCase):
    def test_round_trip(self):
        props = [("type", "source"), ("published", date(2026, 11, 6)), ("online", True),
                 ("people", ["[[A]]", "[[B]]"]), ("themes", []), ("saved_rank", None),
                 ("note", 'He said "hi"\nnext')]
        meta, body = split(dump(props) + "body")
        self.assertEqual(meta, {"type": "source", "published": "2026-11-06", "online": True,
                                "people": ["[[A]]", "[[B]]"], "themes": [], "saved_rank": None,
                                "note": 'He said "hi"\nnext'})
        self.assertEqual(body, "body")

    def test_parse_obsidian_block_list(self):
        meta, _ = split('---\npeople:\n  - "[[Lauren Chen]]"\n  - Miss Fortune\n---\n')
        self.assertEqual(meta["people"], ["[[Lauren Chen]]", "Miss Fortune"])

    def test_parse_single_quoted(self):
        meta, _ = split("---\nname: 'it''s'\n---\n")
        self.assertEqual(meta["name"], "it's")

    def test_parse_flow_list(self):
        meta, _ = split('---\naliases: [a, "b c"]\n---\n')
        self.assertEqual(meta["aliases"], ["a", "b c"])

    def test_unquoted_link_value_stays_text(self):
        meta, _ = split("---\nraw: [[X]]\n---\n")
        self.assertEqual(meta["raw"], "[[X]]")

    def test_windows_newlines(self):
        meta, body = split("---\r\na: x\r\n---\r\nbody")
        self.assertEqual(meta, {"a": "x"})
        self.assertEqual(body, "body")

    def test_parse_zero_indent_list(self):
        meta, _ = split('---\npeople:\n- "[[A]]"\n- B\nnext: x\n---\n')
        self.assertEqual(meta, {"people": ["[[A]]", "B"], "next": "x"})

    def test_parse_bom(self):
        meta, body = split('﻿---\na: x\n---\nbody')
        self.assertEqual((meta, body), ({"a": "x"}, "body"))

    def test_no_frontmatter(self):
        self.assertEqual(split("hello"), ({}, "hello"))


class SetPropsTests(unittest.TestCase):
    def test_touches_only_its_keys(self):
        text = '---\r\na: 1\r\nlists:\r\n  - "x"\r\nb: \'q\'\r\n---\r\nbody\r\n'
        self.assertEqual(set_props(text, {"lists": ["x", "y"], "new": None}),
                         '---\r\na: 1\r\nlists:\r\n  - "x"\r\n  - "y"\r\nb: \'q\'\r\nnew:\r\n---\r\nbody\r\n')

    def test_flow_lists_empty_lists_and_dates(self):
        text = "---\nd: [a, b]\ntagged:\ne:\n- 1\n---\nd: not a property\n"
        self.assertEqual(set_props(text, {"d": [], "tagged": date(2026, 12, 23), "e": True}),
                         "---\nd: []\ntagged: 2026-12-23\ne: true\n---\nd: not a property\n")

    def test_a_byte_order_mark_stays_first(self):
        self.assertEqual(set_props("\ufeff---\na: 1\n---\n", {"a": 2}), "\ufeff---\na: 2\n---\n")

    def test_nothing_to_set_changes_nothing(self):
        self.assertEqual(set_props("---\na: 1\n---\n", {}), "---\na: 1\n---\n")

    def test_a_note_without_properties_gets_them(self):
        self.assertEqual(set_props("text\n", {"a": "b"}), '---\na: "b"\n---\ntext\n')


class UnreadableTests(unittest.TestCase):
    def test_what_split_would_lose_is_named(self):
        self.assertEqual(unreadable_lines("---\na: 1\nb:\n  c: 2\n---\n"), ["  c: 2"])
        for row in ("b: {c: 2}", "b: |", "b: >-", "b: 1 # note", "b: *anchor"):
            self.assertEqual(unreadable_lines(f"---\n{row}\n---\n"), [row])
        self.assertEqual(unreadable_lines("---\na: 1\n  - x\n---\n"), ["  - x"])

    def test_ordinary_properties_are_readable(self):
        text = "---\n# a comment\na: 'x # y'\nb: \"[[A]]\"\nc:\n  - \"#t\"\nd: [x, y]\ne:\n\nf: https://a.b/#c\n---\nz: {\n"
        self.assertEqual(unreadable_lines(text), [])
        self.assertEqual(unreadable_lines("no properties"), [])


class UnsafeTests(unittest.TestCase):
    def test_comments(self):
        between = "---\na: 1\n# note\nb: 2\n---\n"
        self.assertEqual(unreadable_lines(between), [])                       # safe while single properties change
        self.assertEqual(unreadable_lines(between, whole=True), ["# note"])   # lost if the whole block is rewritten
        self.assertEqual(unreadable_lines("---\nl:\n  - 1\n  # note\n  - 2\n---\n"), ["  # note"])

    def test_a_value_on_the_next_line(self):
        self.assertEqual(unreadable_lines("---\ndescription:\n  my own words\n---\n"), ["  my own words"])

    def test_items_after_a_blank_line_belong_to_the_list(self):
        text = "---\nl:\n  - 1\n\n  - 2\n\nb: 3\n---\n"
        self.assertEqual(prop_rows(text)["l"], ["l:", "  - 1", "", "  - 2"])
        self.assertEqual(set_props(text, {"l": ["1", "2", "3"]}), '---\nl:\n  - "1"\n  - "2"\n  - "3"\n\nb: 3\n---\n')


class RowTests(unittest.TestCase):
    TEXT = "\ufeff---\r\na: 'x # y'\r\n\r\n# note\r\nl:\r\n  - 1\r\n  - 2\r\nd: 2017-02-12\r\n---\r\nbody\r\n---\r\n"

    def test_prop_rows_are_the_lines_as_written(self):
        self.assertEqual(prop_rows(self.TEXT), {"a": ["a: 'x # y'"], "l": ["l:", "  - 1", "  - 2"], "d": ["d: 2017-02-12"]})
        self.assertEqual(prop_rows("no properties"), {})

    def test_replace_props_keeps_the_body_and_the_line_endings(self):
        self.assertEqual(replace_props(self.TEXT, ["b: 1", "c:"]), "\ufeff---\r\nb: 1\r\nc:\r\n---\r\nbody\r\n---\r\n")


class MixedLineEndingTests(unittest.TestCase):
    """A note whose body was pasted from Windows into an LF note, or the reverse: each line keeps its own ending."""
    LF = "---\na: 1\nl: []\n---\nbody\r\nmore\n"
    CRLF = "---\r\na: 1\r\nl: []\r\n---\r\nbody\nmore\r\n"

    def test_set_props(self):
        self.assertEqual(set_props(self.LF, {"l": ["x"], "b": 2}), '---\na: 1\nl:\n  - "x"\nb: 2\n---\nbody\r\nmore\n')
        self.assertEqual(set_props(self.CRLF, {"l": ["x"], "b": 2}),
                         '---\r\na: 1\r\nl:\r\n  - "x"\r\nb: 2\r\n---\r\nbody\nmore\r\n')

    def test_rows_and_replace(self):
        for text in (self.LF, self.CRLF):
            self.assertEqual(prop_rows(text), {"a": ["a: 1"], "l": ["l: []"]})
        self.assertEqual(replace_props(self.LF, ["b: 2"]), "---\nb: 2\n---\nbody\r\nmore\n")
        self.assertEqual(replace_props(self.CRLF, ["b: 2"]), "---\r\nb: 2\r\n---\r\nbody\nmore\r\n")

    def test_a_frontmatter_that_mixes_them_comes_out_even(self):
        self.assertEqual(replace_props("---\r\na: 1\n---\nbody\n", ["b: 2"]), "---\r\nb: 2\r\n---\r\nbody\n")
        self.assertEqual(replace_props("---\r\na: 1\n---", ["b: 2"]), "---\r\nb: 2\r\n---")


if __name__ == "__main__":
    unittest.main()


class AddAliasesTests(unittest.TestCase):
    NOTE = ('---\ntype: "person"\naliases:\n  - "Elon"\nurl: "u"\n---\n'
            "# Body\naliases:\n  - not frontmatter\n")

    def test_add_aliases_block_list(self):
        out = add_aliases(self.NOTE, ["elonmusk"])
        self.assertEqual(split(out)[0]["aliases"], ["Elon", "elonmusk"])
        self.assertEqual(out.replace('  - "elonmusk"\n', "", 1), self.NOTE)

    def test_add_aliases_flow_list(self):
        note = '---\ntype: person\naliases: [Elon, "E M"]\nurl: u\n---\nbody\n'
        out = add_aliases(note, ["elonmusk"])
        meta = split(out)[0]
        self.assertEqual(meta["aliases"], ["Elon", "E M", "elonmusk"])
        self.assertTrue(out.startswith("---\ntype: person\n"))
        self.assertTrue(out.endswith("url: u\n---\nbody\n"))

    def test_add_aliases_empty_list(self):
        out = add_aliases("---\ntype: person\naliases: []\n---\nbody\n", ["a"])
        self.assertEqual(split(out)[0], {"type": "person", "aliases": ["a"]})
        self.assertTrue(out.endswith("---\nbody\n"))

    def test_add_aliases_missing_key(self):
        out = add_aliases("---\ntype: person\n---\nbody\n", ["a"])
        self.assertEqual(split(out)[0], {"type": "person", "aliases": ["a"]})
        self.assertTrue(out.endswith("---\nbody\n"))

    def test_add_aliases_no_duplicates_case_insensitive(self):
        self.assertEqual(add_aliases(self.NOTE, ["elon", "ELON"]), self.NOTE)

    def test_add_aliases_preserves_body(self):
        out = add_aliases(self.NOTE, ["x1"])
        self.assertTrue(out.endswith("# Body\naliases:\n  - not frontmatter\n"))

    def test_add_aliases_without_frontmatter_unchanged(self):
        self.assertEqual(add_aliases("# No properties\n", ["a"]), "# No properties\n")
