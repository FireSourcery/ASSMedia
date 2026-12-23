"""core.template: page templates in the Web Clipper's format, rendered with Knap."""
import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from assmedia.core.template import (Property, Template, TemplateError, find_knap, load_template, render, tidy, typed,
                                    unknown_fields)
from tests.core.fixtures import knap_program

KNAP = knap_program()
VALID = {"schemaVersion": "0.1.0", "name": "T", "behavior": "create", "noteNameFormat": "{{title}}",
         "properties": [{"name": "a", "value": "{{x}}", "type": "text"}, {"name": "b", "value": "1"}],
         "noteContentFormat": "{{y}}", "triggers": [], "path": "Ignored"}


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


class LoadTests(TempCase):
    def load(self, data) -> Template:
        path = self.tmp / "t.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return load_template(path)

    def test_reads_the_clippers_format(self):
        self.assertEqual(self.load(VALID),
                         Template("{{title}}", (Property("a", "{{x}}", "text"), Property("b", "1", "text")), "{{y}}"))

    def test_problems_name_the_file_and_the_property(self):
        def props(*rows):
            return {**VALID, "properties": list(rows)}
        for data, message in (("{", "t.json"), ([], "t.json"), ({**VALID, "noteNameFormat": ""}, "noteNameFormat"),
                              ({k: v for k, v in VALID.items() if k != "properties"}, "properties"),
                              (props({"name": "a", "value": "", "type": "list"}), "a.*list"),
                              (props({"value": ""}), "name"),
                              (props({"name": "a", "value": ""}, {"name": "a", "value": ""}), "a.*twice")):
            with self.subTest(message=message), self.assertRaisesRegex(TemplateError, message):
                self.load(data)

    def test_missing_file(self):
        with self.assertRaisesRegex(TemplateError, "nope.json"):
            load_template(self.tmp / "nope.json")


class ValueTests(unittest.TestCase):
    def test_multitext(self):
        self.assertEqual(typed('["Gifts, for him"]', "multitext"), ["Gifts, for him"])
        self.assertEqual(typed("source, pinterest", "multitext"), ["source", "pinterest"])
        self.assertEqual(typed("[[A, B]], [[C]]", "multitext"), ["[[A, B]]", "[[C]]"])
        for empty in ('""', "", "[]", " , "):
            self.assertEqual(typed(empty, "multitext"), [])

    def test_date_and_datetime(self):
        self.assertEqual(typed("2026-11-30", "date"), date(2026, 11, 30))
        self.assertEqual(typed("2026-11-30T12:00:00", "datetime"), datetime(2026, 11, 30, 12))
        self.assertEqual(typed("last week", "date"), "last week")  # kept as written rather than lost

    def test_checkbox_and_number(self):
        self.assertIs(typed("false", "checkbox"), False)
        self.assertIs(typed("True", "checkbox"), True)
        self.assertIs(typed("1", "checkbox"), True)
        self.assertEqual((typed("628", "number"), typed("1.5", "number")), (628, 1.5))

    def test_empty_values(self):
        for kind in ("text", "date", "number", "datetime"):
            self.assertIsNone(typed("", kind))
            self.assertIsNone(typed('""', kind))

    def test_tidy(self):
        self.assertEqual(tidy({"a": [" Veja&trade; \x1e", 1, None], "b": "x\x1fy\n\tz\r\n"}),
                         {"a": ["Veja™", 1, None], "b": "xy\n\tz"})
        self.assertEqual(tidy({"a": " &lt;b&gt; "}, entities=False), {"a": "&lt;b&gt;"})


class FieldTests(unittest.TestCase):
    NATIVE = [{"title": "a", "board": {"name": None}, "by": None, "tags": ["x"]}]

    def unknown(self, *parts: str) -> list[str]:
        return unknown_fields(Template(parts[0], tuple(Property("p", v, "text") for v in parts[1:]), ""), self.NATIVE)

    def test_a_typo_is_named(self):
        self.assertEqual(self.unknown('{{titel ?? board.name|split:"x"|first}}'), ["titel"])
        self.assertEqual(self.unknown("{{board.nam}}"), ["board.nam"])

    def test_what_is_not_a_field(self):
        self.assertEqual(self.unknown('{{tool.text}} {{noteName}} {{"titel"}}', '{{title|date:("YYYY","MM")|slice:0,1}}',
                                      '{% if by.name and not title contains "x" %}{{by.name}}{% else %}y{% endif %}'), [])

    def test_names_the_template_sets_itself(self):
        self.assertEqual(self.unknown("{% set t = title|lower %}{{t}}{% for x in tags %}{{x}}{{loop.index}}{% endfor %}"), [])

    def test_no_items_no_verdict(self):
        self.assertEqual(unknown_fields(Template("{{titel}}", (), ""), []), [])


class KnapTests(TempCase):
    def test_find_knap(self):
        program = self.tmp / "knap.cmd"
        with self.assertRaisesRegex(TemplateError, "knap.cmd"):
            find_knap(program)
        program.write_bytes(b"")
        self.assertEqual(find_knap(program), program)

    @unittest.skipUnless(KNAP, "Knap isn't installed")
    def test_render_keeps_fields_apart(self):
        t = Template('{{title}} {% if by.name %}({{by.name}}){% endif %}',
                     (Property("lists", '{{tool.lists|yaml:"flow"}}', "multitext"), Property("d", "{{d}}", "text"),
                      Property("n", "{% if by.name %}7{% endif %}", "number")), "# {{noteName}}\n\n{{x}}")
        a, b = render(t, [
            {"title": "A", "by": {"name": "n"}, "tool": {"lists": ["p, q"]}, "d": "{{title}} {% if %}", "noteName": "N",
             "x": "l1\n\nl2"},
            {"title": "3 B", "by": None, "tool": {"lists": []}, "d": "", "noteName": "N", "x": ""}], KNAP,
            self.tmp / "work")
        self.assertEqual((a.name, a.props, a.body),
                         ("A (n)", [("lists", ["p, q"]), ("d", "{{title}} {% if %}"), ("n", 7)], "# N\n\nl1\n\nl2"))
        self.assertEqual((b.name, b.props, b.body), ("3 B", [("lists", []), ("d", None), ("n", None)], "# N"))

    @unittest.skipUnless(KNAP, "Knap isn't installed")
    def test_control_characters_and_broken_unicode_stay_in_their_field(self):
        t = Template("{{title}}", (Property("d", "{{tool.d}}", "text"), Property("e", "{{e}}", "text")), "{{tool.d}}")
        got, = render(t, [{"title": "a\x1eb\ud83d", "tool": {"d": "c\x1f\x1ed"}, "e": "f"}], KNAP, self.tmp / "work")
        self.assertEqual((got.name, got.props, got.body), ("ab?", [("d", "cd"), ("e", "f")], "cd"))

    @unittest.skipUnless(KNAP, "Knap isn't installed")
    def test_results_come_back_in_order_and_replace_an_earlier_run(self):
        t = Template("{{i}}", (), "")
        for count in (12, 3):
            got = render(t, [{"i": str(n)} for n in range(count)], KNAP, self.tmp / "work")
            self.assertEqual([r.name for r in got], [str(n) for n in range(count)])

    @unittest.skipUnless(KNAP, "Knap isn't installed")
    def test_render_error_names_the_filter(self):
        with self.assertRaisesRegex(TemplateError, "nofilter"):
            render(Template("{{title|nofilter}}", (), ""), [{"title": "a"}], KNAP, self.tmp / "work")

    def test_nothing_to_render_needs_no_knap(self):
        self.assertEqual(render(Template("{{a}}", (), ""), [], Path("no-such-knap"), self.tmp / "work"), [])


if __name__ == "__main__":
    unittest.main()
