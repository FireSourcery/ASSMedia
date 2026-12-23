"""youtube.convert: clipped notes in the save pages' frontmatter."""
import json
import unittest
from datetime import date
from pathlib import Path

from assmedia.core.template import load_template
from assmedia.core.yamlfm import split
from assmedia.youtube.convert import cmd_convert
from assmedia.youtube.notes import find_notes
from assmedia.youtube.saves import PLATFORM
from tests.core.fixtures import knap_program, write_note
from tests.youtube.test_saves import A, B, INFO, Case

KNAP = knap_program()
TODAY = date(2026, 12, 23)
CLIP = '''---
title: "Night Drive"
author:
  - "[[Drive Company]]"
published: 2010-03-05
source: "https://www.youtube.com/watch?v=AAAAAAAAAAA&t=90"
image: "https://i.ytimg.com/vi/AAAAAAAAAAA/hqdefault.jpg?x=1"
image_local: "Clips/_resources/hqdefault.jpg"
description: "FOLLOW US:https://x.y A long drive through the city..."
created: 2017-02-12
tags:
  - "youtube"
  - "videos"
kind: 'road # trip'
related:
  - "[[Cars]]"
created_by: claude
type: "source"
video_id: "AAAAAAAAAAA"
---
<video controls preload="metadata" src="file:///X/AAAAAAAAAAA.mp4"></video>

![](https://www.youtube.com/watch?v=AAAAAAAAAAA)

## Transcript

**0:00** · hello there
'''
DONE = '''---
type: "source"
source_platform: "YouTube"
source_id: "AAAAAAAAAAA"
source_url: "https://www.youtube.com/watch?v=AAAAAAAAAAA&t=90"
title: "Night Drive"
source_author: "@driveco"
source_author_name: "Drive Company"
published: 2010-03-05
saved: 2017-02-12
media: "video"
duration: "10:28"
lists: []
hashtags:
  - "night, city"
  - "cars"
pinned: false
cover: "Clips/_resources/hqdefault.jpg"
banner: "Clips/_resources/hqdefault.jpg"
description: "A long drive through the city at night."
people: []
subjects: []
themes: []
domain: []
tagged:
online: true
created: 2017-02-12
tags:
  - "source"
  - "youtube"
  - "videos"
created_by: claude
kind: 'road # trip'
related:
  - "[[Cars]]"
---
'''


@unittest.skipUnless(KNAP, "Knap isn't installed")
class ConvertTests(Case):
    def note(self, text=CLIP, name="Clip", folder="Clips/Topic") -> Path:
        path = self.vault / folder / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def convert(self, **kwargs) -> dict[str, int]:
        self.lines = []
        return cmd_convert(self.cfg, load_template(PLATFORM.template), KNAP, TODAY, dry_run=kwargs.pop("dry_run", False),
                           only=kwargs.pop("only", None), out=self.lines.append)

    @staticmethod
    def meta(path: Path) -> dict:
        return split(path.read_text(encoding="utf-8"))[0]

    def test_convert_a_clipped_note(self):
        self.video(A)
        path = self.note()
        self.assertEqual(self.convert(), {"converted": 1, "already": 0, "duplicate": 0, "unreadable": 0, "changed": 0})
        self.assertEqual(path.read_bytes().decode("utf-8"), DONE + CLIP.split("\n---\n", 1)[1])

    def test_without_info_json(self):
        meta = self.meta(self.note()), self.convert(), self.meta(self.vault / "Clips" / "Topic" / "Clip.md")
        done = meta[2]
        self.assertEqual((done["source_author_name"], done["source_author"], done["duration"]), ("Drive Company", None, None))
        self.assertEqual(done["description"], "FOLLOW US:https://x.y A long drive through the city...")
        self.assertEqual((done["title"], done["published"]), ("Night Drive", "2010-03-05"))

    def test_a_description_of_my_own_stays(self):
        self.video(A)
        path = self.note(CLIP.replace("FOLLOW US:https://x.y A long drive through the city...", "Watch this before the trip."))
        self.convert()
        self.assertEqual(self.meta(path)["description"], "Watch this before the trip.")

    def test_a_downloaded_thumbnail_makes_the_cover(self):
        from unittest import mock
        from tests.core.test_saves import fake_thumb
        self.video(A, ".jpg")
        path = self.note()
        with mock.patch("assmedia.core.saves.make_thumb_file", fake_thumb):
            self.convert()
        raw = self.items.parent.as_uri()
        self.assertEqual((self.meta(path)["cover"], self.meta(path)["banner"]), (f"{raw}/thumbs/{A}.jpg", f"{raw}/items/{A}/{A}.jpg"))

    def test_the_web_picture_is_the_last_choice(self):
        path = self.note(CLIP.replace('image_local: "Clips/_resources/hqdefault.jpg"\n', ""))
        self.convert()
        self.assertEqual(self.meta(path)["cover"], "https://i.ytimg.com/vi/AAAAAAAAAAA/hqdefault.jpg?x=1")

    def test_a_note_of_mine_gets_no_created_by(self):
        path = self.note(CLIP.replace("created_by: claude\n", ""))
        self.convert()
        self.assertNotIn("created_by", self.meta(path))

    def test_domain_and_tags_i_set_stay(self):
        path = self.note(CLIP.replace("kind:", 'domain:\n  - "[[Coding.domain]]"\nkind:').replace('  - "videos"\n', '  - "lightsaber"\n'))
        self.convert()
        self.assertEqual((self.meta(path)["domain"], self.meta(path)["tags"]), (["[[Coding.domain]]"], ["source", "youtube", "lightsaber"]))

    def test_dead_link_is_offline(self):
        path = self.note(CLIP.replace('  - "videos"\n', '  - "dead-link"\n'))
        self.convert()
        self.assertIs(self.meta(path)["online"], False)

    def test_windows_line_endings_stay(self):
        self.video(A)
        path = self.note(CLIP.replace("\n", "\r\n"))
        self.convert()
        self.assertEqual(path.read_bytes().decode("utf-8"), (DONE + CLIP.split("\n---\n", 1)[1]).replace("\n", "\r\n"))

    def test_unreadable_frontmatter_is_skipped(self):
        path = self.note(CLIP.replace("kind:", "nested:\n  a: 1\nkind:"))
        before = path.read_bytes()
        self.assertEqual(self.convert()["unreadable"], 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(any("Clip.md" in line and "a: 1" in line for line in self.lines), self.lines)

    def test_a_video_with_an_account_page_is_reported(self):
        path = self.note()
        page = write_note(self.vault / "wiki/sources/YouTube", "Drive Co – Night Drive", {"source_id": A})
        before = path.read_bytes(), page.read_bytes()
        counts = self.convert()
        self.assertEqual((counts["duplicate"], counts["converted"]), (1, 0))
        self.assertEqual((path.read_bytes(), page.read_bytes()), before)
        self.assertTrue(any("Clip.md" in line and "Drive Co – Night Drive" in line for line in self.lines), self.lines)

    def test_twice_changes_nothing(self):
        path = self.note()
        self.convert()
        before = path.read_bytes()
        self.assertEqual(self.convert(), {"converted": 0, "already": 1, "duplicate": 0, "unreadable": 0, "changed": 0})
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual([n.path for n in find_notes([self.vault / "Clips"])], [path])

    def test_a_clipped_description_stays_when_the_video_gives_no_line(self):
        self.video(A, description="knock out punch")
        path = self.note(CLIP.replace("FOLLOW US:https://x.y A long drive through the city...", "knock out punch"))
        self.convert()
        self.assertEqual(self.meta(path)["description"], "knock out punch")

    def test_properties_i_set_already_win(self):
        mine = ('cover: "mine.png"\nbanner: "wide.png"\npinned: true\nonline: false\nlists:\n  - "Best of"\n'
                'hashtags: [a, b]\ntagged: 2026-01-02\n')
        self.video(A)
        path = self.note(CLIP.replace("kind:", mine + "kind:"))
        self.convert()
        text = path.read_text(encoding="utf-8")
        for line in ('cover: "mine.png"', 'banner: "wide.png"', "pinned: true", "online: false", '  - "Best of"',
                     "hashtags: [a, b]", "tagged: 2026-01-02"):
            self.assertIn(line + "\n", text)

    def test_tags_in_one_line(self):
        path = self.note(CLIP.replace('tags:\n  - "youtube"\n  - "videos"\n', "tags: music, videos\n"))
        self.convert()
        self.assertEqual(self.meta(path)["tags"], ["source", "youtube", "music", "videos"])

    def test_a_list_item_after_a_blank_line_stays(self):
        path = self.note(CLIP.replace('  - "[[Cars]]"\n', '  - "[[Cars]]"\n\n  - "[[Roads]]"\n'))
        self.convert()
        self.assertEqual(self.meta(path)["related"], ["[[Cars]]", "[[Roads]]"])

    def test_a_comment_in_the_properties_is_not_lost(self):
        path = self.note(CLIP.replace("kind:", "# my own remark\nkind:"))
        before = path.read_bytes()
        self.assertEqual(self.convert()["unreadable"], 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(any("my own remark" in line for line in self.lines))

    def test_a_note_edited_meanwhile_is_left_alone(self):
        from unittest import mock
        from assmedia.core.saves import render_saves
        path = self.note()

        def slow(*args, **kwargs):
            path.write_bytes(path.read_bytes() + b"typed while it ran\n")
            return render_saves(*args, **kwargs)
        with mock.patch("assmedia.youtube.convert.render_saves", slow):
            counts = self.convert()
        self.assertEqual((counts["changed"], counts["converted"]), (1, 0))
        self.assertEqual(path.read_bytes().decode("utf-8"), CLIP + "typed while it ran\n")

    def test_a_template_without_the_new_name_keeps_the_old_one(self):
        from dataclasses import replace
        t = load_template(PLATFORM.template)
        t = replace(t, properties=tuple(p for p in t.properties if p.name not in ("source_url", "source_author_name", "cover", "banner")))
        path = self.note()
        cmd_convert(self.cfg, t, KNAP, TODAY, dry_run=False, only=None, out=lambda _: None)
        meta = self.meta(path)
        self.assertEqual((meta["source"], meta["author"]), ("https://www.youtube.com/watch?v=AAAAAAAAAAA&t=90", ["[[Drive Company]]"]))
        self.assertIn("image_local", meta)
        self.assertNotIn("video_id", meta)

    PLAYER = '<video controls preload="metadata" src="file:///X/AAAAAAAAAAA.mp4"></video>'

    def test_a_second_set_of_properties_is_merged_back(self):
        """An earlier youtube_notes.py put its own properties and the player above the ones a note already had, when
        the note's text ended its lines differently."""
        self.video(A)
        first, body = CLIP.split("\n---\n", 1)
        first = first.replace('type: "source"\nvideo_id: "AAAAAAAAAAA"', "").rstrip("\n")
        body = body.split("\n\n", 1)[1]
        self.note(first + '\ntype: "source"\nvideo_id: "AAAAAAAAAAA"\n---\n' + self.PLAYER + "\n\n" + body, name="Whole")
        for cr, name in (("", "Damaged"), ("\r", "Damaged on Windows")):
            top = f'---{cr}\ntype: "source"{cr}\nvideo_id: "AAAAAAAAAAA"{cr}\n---{cr}\n{self.PLAYER}{cr}\n{cr}\n'
            path = self.note(top + first + "\n---\n" + body, name=name)
            before = path.read_bytes()
            self.convert(only=name)
            self.convert(only="Whole")
            whole = (self.vault / "Clips" / "Topic" / "Whole.md").read_bytes().decode("utf-8")
            self.assertEqual(path.read_bytes().decode("utf-8").replace("\r\n", "\n"), whole)
            kept = self.cfg.state / "YouTube" / "convert-backup" / "2026-12-23" / "Clips" / "Topic" / f"{name}.md"
            self.assertEqual(kept.read_bytes(), before)

    def test_a_rule_in_the_text_is_not_a_second_set_of_properties(self):
        path = self.note(f'---\ntype: "source"\nvideo_id: "{A}"\n---\n{self.PLAYER}\n\n---\nmy own text\n\n---\nmore\n')
        before = path.read_bytes()
        self.assertEqual(self.convert()["unreadable"], 1)
        self.assertEqual(path.read_bytes(), before)

    def test_a_note_whose_link_is_not_in_its_properties_is_named(self):
        path = self.note('---\ntype: "source"\nvideo_id: "AAAAAAAAAAA"\n---\n<video></video>\n\n' + CLIP)
        before = path.read_bytes()
        self.assertEqual(self.convert()["unreadable"], 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertTrue(any("Clip.md" in line and "no link" in line for line in self.lines), self.lines)

    def test_no_clip_date_is_made_up(self):
        for text in (CLIP.replace("created: 2017-02-12", "created:"), CLIP.replace("created: 2017-02-12\n", "")):
            path = self.note(text)
            self.convert()
            self.assertEqual((self.meta(path)["created"], self.meta(path)["saved"]), (None, None))
            path.unlink()

    def test_a_clip_made_with_the_new_template_gets_what_is_missing(self):
        self.video(A)
        clip = ('---\nsource_platform: "YouTube"\nsource_url: "https://www.youtube.com/watch?v=AAAAAAAAAAA"\n'
                'title: "Night Drive"\ndescription:\ncover: "https://i.ytimg.com/x.jpg"\ncreated: 2026-12-20\n---\nbody\n')
        path = self.note(clip)
        self.assertEqual(self.convert()["converted"], 1)
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith(clip.split("---\nbody")[0]), text)  # what's there stays, empty values included
        meta = self.meta(path)
        self.assertEqual((meta["source_id"], meta["duration"], str(meta["saved"]), meta["banner"]), (A, "10:28", "2026-12-20", None))
        self.assertNotIn("created_by", meta)
        self.assertEqual(self.convert()["already"], 1)

    def test_the_original_is_kept(self):
        self.note()
        self.convert()
        kept = self.cfg.state / "YouTube" / "convert-backup" / "2026-12-23" / "Clips" / "Topic" / "Clip.md"
        self.assertEqual(kept.read_bytes().decode("utf-8"), CLIP)

    def test_dry_run_writes_nothing(self):
        path = self.note()
        self.assertEqual(self.convert(dry_run=True)["converted"], 1)
        self.assertEqual(path.read_bytes().decode("utf-8"), CLIP)
        self.assertFalse((self.cfg.state / "YouTube" / "convert-backup").exists())
        shown = "\n".join(self.lines)
        self.assertIn('-video_id: "AAAAAAAAAAA"', shown)
        self.assertIn('+source_platform: "YouTube"', shown)

    def test_only(self):
        self.note()
        other = self.note(CLIP.replace(A, B), name="Other")
        self.assertEqual(self.convert(only="Other")["converted"], 1)
        self.assertEqual(self.convert(only=A)["converted"], 1)
        self.assertEqual(self.meta(other)["source_id"], B)

    def test_a_listed_video_keeps_its_lists(self):
        self.listed("WL", "Watch later", A)
        path = self.note()
        self.convert()
        self.assertEqual(self.meta(path)["lists"], ["Watch later"])


if __name__ == "__main__":
    unittest.main()
