"""Page templates: a page's name, properties and body, written in the Obsidian Web Clipper's template format and
rendered with Knap, the Clipper's own template engine.

A template is a JSON file. Three of its keys count here: `noteNameFormat`, `properties` (each `{name, value, type}`)
and `noteContentFormat`. The extension's other keys are ignored, so one exported from it still loads. Its variables
are the native JSON's own fields, plus `tool` (what the tool works out) and `noteName` (the page's final name).

Knap runs once for all the records, as `knap batch`, on files only: npm's Windows launcher cuts an argument at its
first line break. The compiled template puts each part after a separator that `render` takes out of the data, so a
value can hold anything, `{{...}}` included, without spilling into the next part.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

TYPES = ("text", "multitext", "number", "checkbox", "date", "datetime")
PART, VALUE = "\x1e", "\x1f"  # a part is PART, its number, VALUE, its text
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # all but tab and line feed
_LIST_COMMA = re.compile(r",(?![^\[]*\]\])")        # a comma outside [[...]], as the extension splits
_CODE = re.compile(r"\{\{(.*?)\}\}|\{%(.*?)%\}", re.DOTALL)
_STRING = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'")
_FILTER = re.compile(r"\|\s*\w+(?:\s*:\s*(?:\([^)]*\)|[^\s|?)]+))?")
_NAME = re.compile(r"(?<![\w.])[A-Za-z_]\w*(?:\.\w+|\[\d+\])*")
_LOCAL = re.compile(r"^\s*-?\s*(?:set\s+(\w+)\s*=|for\s+(\w+)\s+in\b)")
_KEYWORDS = {"if", "elseif", "else", "endif", "for", "in", "endfor", "set", "and", "or", "not", "contains", "true",
             "false", "null", "loop"}
_OURS = {"tool", "noteName"}


class TemplateError(Exception):
    """A template that can't be read or rendered; the message says why."""


@dataclass(frozen=True)
class Property:
    name: str
    value: str
    type: str


@dataclass(frozen=True)
class Template:
    name_format: str
    properties: tuple[Property, ...]
    content: str


@dataclass(frozen=True)
class Rendered:
    name: str
    props: list[tuple[str, object]]
    body: str


def load_template(path: Path) -> Template:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise TemplateError(f"{path}: {exc}") from None
    if not isinstance(data, dict):
        raise TemplateError(f"{path}: not a template: it must be a JSON object")
    name, rows, content = data.get("noteNameFormat"), data.get("properties"), data.get("noteContentFormat", "")
    if not isinstance(name, str) or not name.strip():
        raise TemplateError(f"{path}: noteNameFormat is missing")
    if not isinstance(rows, list) or not isinstance(content, str):
        raise TemplateError(f"{path}: properties must be a list, and noteContentFormat text")
    properties: list[Property] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
            raise TemplateError(f"{path}: a property has no name: {row!r}")
        prop = Property(row["name"].strip(), str(row.get("value") or ""), row.get("type") or "text")
        if prop.type not in TYPES:
            raise TemplateError(f"{path}: property {prop.name}: unknown type {prop.type!r} ({', '.join(TYPES)})")
        if any(p.name == prop.name for p in properties):
            raise TemplateError(f"{path}: property {prop.name} is there twice")
        properties.append(prop)
    return Template(name, tuple(properties), content)


def _strings(value, change):
    """A JSON value with `change` applied to every string in it."""
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [_strings(v, change) for v in value]
    return {k: _strings(v, change) for k, v in value.items()} if isinstance(value, dict) else value


def tidy(value, entities: bool = True):
    """Native JSON as the pages read it: every string trimmed, line breaks as \\n, other control characters gone, and
    HTML entities decoded unless `entities` is off, for a platform that gives plain text. A scan does this once, so
    the page's title, text and properties all agree. The JSON on disk isn't touched."""
    def change(text: str) -> str:
        text = (html.unescape(text) if entities else text).replace("\r\n", "\n").replace("\r", "\n")
        return _CONTROL.sub("", text).strip()
    return _strings(value, change)


def _renderable(text: str) -> str:
    """`text` without the part separators, and with half a surrogate pair, which UTF-8 can't hold, as `?`."""
    return text.replace(PART, "").replace(VALUE, "").encode("utf-8", "replace").decode("utf-8")


def typed(text: str, type: str) -> object:
    """A rendered value as its property type, by the extension's rules. Empty: None, or [] for multitext. A date that
    can't be read stays as text, so it isn't lost."""
    text = text.strip()
    if text == '""':  # what `|yaml:"flow"` gives for a missing value
        text = ""
    if type == "multitext":
        if text.startswith("["):
            try:
                return [str(v) for v in json.loads(text) if str(v).strip()]
            except ValueError:
                pass  # a wikilink, not a JSON list
        return [part.strip() for part in _LIST_COMMA.split(text) if part.strip()]
    if type == "checkbox":
        return text.lower() in ("true", "1")
    if not text:
        return None
    try:
        if type == "number":
            number = float(text)
            return int(number) if number.is_integer() else number
        if type == "date":
            return date.fromisoformat(text)
        if type == "datetime":
            return datetime.fromisoformat(text)
    except ValueError:
        pass
    return text


def _resolves(path: str, item) -> bool:
    """`path` leads somewhere in `item`. A null on the way counts: what's below it can't be told."""
    for key in re.findall(r"[A-Za-z_0-9]+", path):
        if item is None:
            return True
        if isinstance(item, list):
            if not key.isdigit():
                return False
            item = item[int(key)] if int(key) < len(item) else None
        elif isinstance(item, dict) and key in item:
            item = item[key]
        else:
            return False
    return True


def unknown_fields(t: Template, natives: list[dict]) -> list[str]:
    """The native fields the template names that no item has, in the order it names them: most likely misspelled."""
    if not natives:
        return []
    names: list[str] = []
    local: set[str] = set()
    for text in (t.name_format, *(p.value for p in t.properties), t.content):
        for output, logic in _CODE.findall(text):
            code = _STRING.sub('""', output or logic)
            if m := _LOCAL.match(code):
                local.add(m.group(1) or m.group(2))
            names += [n for n in _NAME.findall(_FILTER.sub(" ", code)) if n not in names]
    skip = _KEYWORDS | _OURS | local
    return [n for n in names if re.split(r"[.\[]", n)[0] not in skip and not any(_resolves(n, x) for x in natives)]


def find_knap(configured: Path | None) -> Path:
    """The Knap program: the config's, else the one on PATH."""
    if configured is not None:
        if not configured.is_file():
            raise TemplateError(f"paths.knap: no file at {configured}")
        return configured
    found = shutil.which("knap")
    if found is None:
        raise TemplateError("Knap isn't installed: run `npm install -g knap` (it needs Node 20 or later), or set "
                            "[paths] knap")
    return Path(found)


def _compile(t: Template) -> str:
    parts = [t.name_format, *(p.value for p in t.properties), t.content]
    return "".join(f"{PART}{i}{VALUE}{text}\n" for i, text in enumerate(parts)) + PART


def _parse(text: str, t: Template) -> Rendered:
    parts = [part.partition(VALUE)[2] for part in text.split(PART)[1:-1]]
    if len(parts) != len(t.properties) + 2:
        raise TemplateError(f"Knap gave {len(parts)} parts, not {len(t.properties) + 2}")
    name, *values, body = parts
    return Rendered(name.strip(), [(p.name, typed(v, p.type)) for p, v in zip(t.properties, values)],
                    re.sub(r"\n{3,}", "\n\n", body).strip("\n"))


def render(t: Template, records: list[dict], knap: Path, work: Path) -> list[Rendered]:
    """Each record through the template, in order. `work` holds the run's files and is safe to delete."""
    if not records:
        return []
    out = work / "out"
    if out.exists():
        shutil.rmtree(out)
    work.mkdir(parents=True, exist_ok=True)
    template, data = work / "template.knap", work / "records.json"
    template.write_text(_compile(t), encoding="utf-8", newline="\n")
    data.write_text(json.dumps(_strings(records, _renderable), ensure_ascii=False), encoding="utf-8", newline="\n")
    try:
        done = subprocess.run([str(knap), "batch", str(template), "--data", str(data), "--output-dir", str(out)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as exc:
        raise TemplateError(f"Knap could not be started: {exc}") from None
    if done.returncode != 0:
        raise TemplateError(f"Knap: {done.stderr.strip() or done.stdout.strip() or f'exit {done.returncode}'}")
    return [_parse((out / f"{i}.md").read_text(encoding="utf-8"), t) for i in range(1, len(records) + 1)]
