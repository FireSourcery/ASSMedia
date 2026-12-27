# Anti Social Social Media

Your X bookmarks, Instagram saves, Pinterest pins and saved YouTube videos, downloaded to your own disk and filed as pages in your Obsidian vault: the posts you kept, without the feed.  

- **Design:** [Design.md](Vault/Tools/ASSMedia/Design.md): why it works this way, [the tool](Vault/Tools/ASSMedia/Design.md#tool-layout), [its downloads](Vault/Tools/ASSMedia/Design.md#media-downloads), and [what a page holds](Vault/Tools/ASSMedia/Design.md#the-pages)
- **Tagging rules:** [Tagging.md](Tagging.md)
- **A new machine or another user:** [Setup](#setup)

Every command is `py -I <project>\assmedia.py <platform> <command>`, with `x`, `instagram`, `pinterest` or `youtube` as the platform, except [YouTube notes](#youtube-notes-you-run-this), which has its own script. `<project>` is this folder. `--config <path>` before the platform picks a config other than `assmedia.toml` beside `assmedia.py`. Below, `<raw>`, `<state>` and `<vault>` are the `[paths]` from that config, and `<Platform>` is `X`, `Instagram`, `Pinterest` or `YouTube`.

## What it does

ASSMedia downloads the posts you've saved, X bookmarks, Instagram saves, Pinterest pins and the videos in your YouTube lists, into a folder you choose, and gives each post a page in your Obsidian vault. On that page you can play its videos, see its images, read its full text and open the original. Each page links the people, subjects and themes its text names, so you can find a post again by what was in it, not only by who posted it.

You run the downloads, with your own browser login ([Update](#1-update-you-run-this)). Claude reads each post's text and tags it ([Process](#2-process-claude-runs-these)). On X and Instagram the tags come first and the pages are made from them; on Pinterest and YouTube a script makes the pages and the tags are filled in after.

![](demo.png)
### On your disk

The media and gallery-dl's JSON go under the folder you set as `[paths] raw` in `assmedia.toml`, one folder per platform:

```
<raw>\
  X\
    items\<tweet_id>\         one folder per tweet: <tweet_id>.json and its media, <tweet_id>_01.jpg, <tweet_id>_02.mp4 ...
    threads\                  the JSON of the tweets around a bookmark, from its thread lookup
    thumbs\<tweet_id>.jpg     each bookmark page's thumbnail
  Instagram\
    items\<shortcode>\        one folder per save: <shortcode>.json and its media, <shortcode>_01.jpg ...
    thumbs\<shortcode>.jpg    each save page's thumbnail
  Pinterest\
    items\<pin_id>\           one folder per pin: <pin_id>.json and its media, <pin_id>_01.jpg ...
    thumbs\<pin_id>.jpg       each pin page's cover, and <pin_id>.banner.jpg for a video pin's banner
  YouTube\
    items\<video_id>\         one folder per video: <video_id>.info.json, its thumbnail <video_id>.jpg, <video_id>.mp4
    lists\<list_id>.json      which videos each of your lists holds, and the day each was first seen there
    thumbs\<video_id>.jpg     each video page's cover
```

- **The media** is what the platform serves: X's original-size images and best video, Instagram's 720p video, and Pinterest's original-size images. Pinterest refuses the original of a few images; those come 736 pixels wide.
- **The JSON** is all of gallery-dl's metadata for the post, kept whole, so a field that isn't on the page now can still be used later.
- **Nothing is edited or removed** once it's downloaded. Unsaving a post on the platform doesn't delete its files or its page.
- **What the tool keeps for itself,** its download records, logs, creator maps and batch files, goes under `[paths] state` ([Tool layout](Vault/Tools/ASSMedia/Design.md#tool-layout)).

Neither folder is tracked by git.

### In your vault

Each post gets one page, in `<vault>\wiki\sources\X\` or `<vault>\wiki\sources\Instagram\` (the folders `[vault]` sets, [Setup](#setup)), named `<title> (<author>)`. From top to bottom, a page holds:
1. **Properties:** who posted it and when, when you saved it, its link, its media kind, the people, subjects and themes it's about as `[[links]]`, a one-sentence description, and a thumbnail for the gallery view.
2. **The media, inline:** each video as a player and each image in place, straight from `<raw>`.
3. **The text, word for word:** a bookmark's tweet with its thread and the tweet it quotes, or a save's caption.

### The schemas

**What each property holds, and the gallery-dl field it comes from,** is in each platform's schema. 
- [X](assmedia/x/Schema.md)
- [Instagram](assmedia/instagram/Schema.md)
- [Pinterest](assmedia/pinterest/Schema.md) and [YouTube](assmedia/youtube/Schema.md) hold the native fields only. What each property holds is in the platform's page template ([Page templates](#page-templates))

### The pages

How titles are chosen, and how the text and media are laid out, is in [The pages](Vault/Tools/ASSMedia/Design.md#the-pages).
- **Shared pages,** with `[wiki]` on: a person, subject or theme that 2 or more posts link to can get a page of its own, shared by every platform. With `[wiki] lists` on, it shows every post that links to it as a gallery of cards ([Tags, entities, concepts, domains](Vault/Tools/ASSMedia/Design.md#tags-entities-concepts-domains)). This and the other vault integrations are optional ([Setup](#setup)).
- **An index per platform:** an Obsidian Base, `Bases\X Bookmarks.base` or `Bases\Instagram Saves.base`. The tool doesn't create these two files; [The Bases](Vault/Tools/ASSMedia/Design.md#the-bases) lists their views.
- **Descriptions:** each new shared page gets its one-line sentence as a `description` property, which the vault's Bases list.

**Pages are written once.** Later edits on the platform aren't picked up, and a page that exists is skipped, so your own edits stay.

**Media links are `file:///` links** into `<raw>`, so the media plays on a computer that can reach that folder. If `<raw>` moves, rewrite the links. `--dry-run` only counts them:

```
py -I <project>\assmedia.py relink <vault>\wiki\sources <old raw> <new raw> [--dry-run]
```

## 1. Update (you run this)

You must be signed in to the platform in the browser named in `[gallery-dl] cookies`. Only you run `update`, because it uses that login.

Before it downloads, `update` writes the platform's gallery-dl config, with the paths and the browser filled in from `assmedia.toml`, to `<state>\<Platform>\_crawl\gallery-dl.conf`.

### X

```
py -I <project>\assmedia.py x update
```

It runs four steps in a row, and prints a line after each:
1. **Download new bookmarks** (gallery-dl, the config's `bookmark` block).
   - **How it stops:** gallery-dl reads Bookmarks newest first, and stops after 5 media files in a row that `<state>\X\_crawl\gallery-dl-archive.sqlite3` already has. Don't delete that file; it's what keeps updates incremental.
   - **Text-only bookmarks:** they have no files, so they never count toward the stop. They're picked up on the way.
   - **Rare early stop:** a run could stop early if 5 new bookmarks in a row all have media that was downloaded before, for example as a quoted tweet.
2. **Queue the thread lookups** (`pending`). Two kinds of tweet need a lookup, and their URLs are appended to `<state>\X\_crawl\threads-pending.txt`:
   - bookmarks that are replies, or that have replies
   - X Articles, bookmarked or quoted, because the Bookmarks feed carries only an article's title and cover. The lookup brings its text and the images inside it.

   Each URL comes after two option lines, keyed to the author's numeric id: `-post-filter` stops the lookup at the first reply by someone else, and `-file-filter` downloads only that author's media.
3. **Run the lookups** (gallery-dl, the config's `tweet` block). It's skipped when nothing is queued.
   - **What it saves:** JSON for every tweet in the thread goes to `<raw>\X\threads\`. Only the bookmark author's media is downloaded.
   - **Resuming:** `-I` comments out each stop line and URL once it's done, so the run can be stopped and resumed. X rate-limits these lookups, and gallery-dl waits on its own.
   - **Log and failures:** `<state>\X\_crawl\threads.log` and `threads-failed.txt`.
4. **Report:** `done: new N, ready N, still waiting N, failed lookups N`.

**Notes:**
- **When a lookup counts as done:** only once its own URL has run, meaning gallery-dl commented it out in some `threads-*.txt` list, and it isn't in `threads-failed.txt`. A thread file written by another bookmark's lookup doesn't count.
- **Claude doesn't run `pending` while `update` is running.** gallery-dl rewrites the list file after each lookup, and anything `pending` added in the meantime would be lost. The next `pending` adds it again.
- **Checking what's waiting:** Claude can run `assmedia.py x pending` at any time. It prints `new`, `ready`, `waiting_lookup`, `added_to_list` and `incomplete`, and queues any lookup that's missing.

**Failed lookups:**
- Read the reason in `<state>\X\_crawl\threads.log`.
- If the tweet was deleted or is protected, add its id to `<state>\X\_crawl\threads-skip.txt`, one per line. The bookmark is then built from its own JSON.
- If it was a rate-limit or login error, retry it. Rename the failed list first, because gallery-dl keeps its error file open and couldn't update a list it's also writing to. The `threads-retry-*.txt` name counts as a lookup list:

  ```
  Move-Item "<state>\X\_crawl\threads-failed.txt" "<state>\X\_crawl\threads-retry-1.txt"
  py -I <project>\assmedia.py x update --lookups "<state>\X\_crawl\threads-retry-1.txt"
  ```

  Use the next number for each later retry. New failures go to a fresh `threads-failed.txt`.

### Instagram

```
py -I <project>\assmedia.py instagram update
```

It runs two steps in a row, and prints a line after each:
1. **Download new saves** from the Saved feed of the account in `[instagram] saved`.
   - **How it stops:** gallery-dl reads Saved newest first, and stops after 5 media files in a row that `<state>\Instagram\_crawl\gallery-dl-archive.sqlite3` already has. Don't delete that file; it's what keeps updates incremental.
2. **Report:** `done: new N, incomplete N`, naming the incomplete folders. What makes a folder incomplete is in [Design.md](Vault/Tools/ASSMedia/Design.md#media-downloads), "Media downloads"; the next update usually finishes it.

**Notes:**
- **Without `[instagram] saved`,** `update` refuses and says so.
- **Checking what's waiting:** Claude can run `assmedia.py instagram pending` at any time. It prints `N pending, N incomplete`.

### Pinterest

```
py -I <project>\assmedia.py pinterest download
```

1. **Downloads new pins** from the All Pins feed of the account in `[pinterest] saved`: every public board, newest first, until 5 files in a row are ones it already has. `--full` reads the whole feed.
2. **Reads the boards in `[pinterest] boards`,** each one whole. The feed leaves secret boards out, so name each one you want. A line per board gives its exit code; anything but 0 usually means the name is wrong.
3. **Takes the next size down** for an image Pinterest refuses at full size, and says how many.
4. **Reports:** `done: new N, incomplete N`, naming the incomplete pins. The next download usually finishes them.

### YouTube

```
py -I <project>\assmedia.py youtube download [--metadata | --media]
```

| Pass | What it does |
|---|---|
| 1. Metadata | Reads each list in `[youtube] lists`, then the details and thumbnail of every video in them it doesn't have yet |
| 2. Media | Downloads those videos, at the [resolution the rule gives](#youtube-notes-you-run-this) |

- **`playlists`** in `[youtube] lists` stands for every playlist on your account's Playlists page, your own and those you saved from others, so a new one is picked up by itself. Watch Later and Liked have names of their own, and are left out unless you list them.
- **`--metadata` alone** is quick, and all that the pages need. **`--media`** then downloads the videos already listed.
- **Mind the disk:** 136 videos took 24.6 GB, so 1,000 would take about 180 GB.
- **Stopping is safe.** The next run goes on from there. yt-dlp waits between videos, so that YouTube doesn't block the account.
- **What gets no video:** private and deleted videos, which are counted, and streams that are live or still to come, which wait for a later run.
- **A list taken out of the config** stops downloading. Its videos keep their pages.
- **The last line:** `done: new N, private or deleted N, no metadata N, downloaded N, failed N`.

### X and Instagram

- **The first full run:** `update --full` leaves out the stop after 5 known files.
- **Exit codes:** each gallery-dl pass prints its exit code. A non-zero code (one failed file is enough) doesn't stop the later steps or the summary.

## 2. Process (Claude runs these)

On X and Instagram the steps are these, in batches of up to about 150. Pinterest and YouTube have [their own](#pinterest-and-youtube).

```
py -I -X utf8 <project>\assmedia.py <platform> vocab
py -I <project>\assmedia.py <platform> export <name> --limit 150
```

- **`vocab`** prints the names already in use: wiki pages and their aliases, the names save and bookmark pages link to, the hubs, and the platform's creator map. It covers every platform.
- **`export`** writes `<state>\<Platform>\build\export\<name>.json`, the next posts without a page.

Claude reads the export and writes `<state>\<Platform>\build\tags\<name>.json`, with the fields and rules in [Tagging.md](Tagging.md). Then:

```
py -I <project>\assmedia.py <platform> build <state>\<Platform>\build\tags\<name>.json
py -I <project>\assmedia.py <platform> concepts-plan <name>
```

**What `build` does:**
- writes each page once, and makes the thumbnails; pages that exist are skipped
- saves the creator mappings to `<state>\<Platform>\tagging\creator-people.json`; a username already mapped keeps its first name

**`concepts-plan` and `concepts-apply` need `[wiki]`;** without it they stop, and a batch ends at `build`. What each step does with `[wiki] lists` and `aliases`, `[people]` and `[domains]` off is in [Setup](#setup).

**What `concepts-plan` writes** to `<state>\<Platform>\build\concepts\<name>.plan.json`. Instagram saves and X bookmarks count together:
- **`new`:** names linked often enough to get a page (the threshold is in Design.md, "Tags, entities, concepts, domains"), each with `fields`, `suggested_kind` and its linking pages. Each entry in `saves` has its `collection`, `Instagram` or `X`, its `description` and its `caption`.
- **`conflicts`:** names that clash with an existing vault note. Those get no page; retag the posts or tell the user.
- **`needs_embed`, `needs_embed_detail`:** existing pages that get `## Instagram saves` or `## X bookmarks` appended.

Claude writes `<state>\<Platform>\build\concepts\<name>.json`, as `{name: {...}}`. Each entry has:
- **`kind`:** `person` | `organization` | `tool` | `product` | `channel` | `concept`
- **`sentence`:** one line, no contact details
- **`aliases`:** optional
- **`domain`:** optional; the default is the union of the linking pages' domains
- **`url`:** optional; the default is the creator's profile, on the platform whose creator map names them
- **`sources`:** a list of page names, or `{"page", "quote"}` objects

Then:

```
py -I <project>\assmedia.py <platform> concepts-apply <state>\<Platform>\build\concepts\<name>.json
```

**What `concepts-apply` does:**
- creates the pages, each with its sentence as a one-line `description`
- appends the missing `## Instagram saves` or `## X bookmarks` lists to existing pages
- adds creators' usernames, from every platform's creator map, to the aliases of existing wiki pages; `People/` notes are never touched

**The files in `build\`** are used only within their batch. Nothing reads them afterwards, so the folder is safe to delete. A later fix goes on the page, not into a build file.

### X

- **`export` runs the mechanical pass first** ([Tagging.md](Tagging.md), "The mechanical pass"). It settles what has an exact answer: creators already mapped, accounts with no person in earlier bookmarks, a quote or reused media that isn't there, and bookmarks with no words to tag. It also suggests the known names each bookmark's text writes out.
  - **What it writes:** each bookmark in the export gets a `prefill` block, and `build\tags\<name>.json` is written as a starter with the settled fields filled in, unless that file exists already.
  - **What it prints:** `nothing to tag N, no words N, creators settled N, names suggested N`.

  Claude fills in the fields each bookmark's `prefill.to_tag` lists.
- **Three creator roles** in each tags entry: `creator_person`, `quoted_person` and `source_person`.
- **`build`** also reports `not_ready` for bookmarks still waiting for a thread lookup.
- **Declined names:**
  - **In the plan:** it has a **`declined`** list, the names an earlier batch chose not to give a page (`<state>\X\tagging\declined-names.json`). One comes back into `new` only when its link count has grown.
  - **On apply:** `concepts-apply` records every name in the plan's `new` list that the concepts file left out.
  - **Seeding:** `seed-declined` fills the file once from earlier batches. It refuses when the file exists.

### Instagram

- **`export`** puts the oldest downloads first.
- **Older page layouts:** `assmedia.py instagram update-media [--dry-run]` brings pages from earlier versions of the tool to the current body. It replaces only the tool's own lines between the title and the caption, and skips pages with other text there.
- **The emoji names table:** after upgrading the `emoji` package, rebuild `assmedia\core\emoji_names.json` with `py <project>\assmedia\core\make_emoji_names.py`. Use plain `py`, not `py -I`, so it can see the package.

### Pinterest and YouTube

The pages come first, from a script, and the tags after:

```
py -I <project>\assmedia.py <platform> pages [--dry-run] [--limit N]
py -I <project>\assmedia.py <platform> tag-export <name> --limit 150
py -I <project>\assmedia.py <platform> tag-apply <state>\<Platform>\build\tags\<name>.json
```

| Command | What it does |
|---|---|
| `pages` | Writes a page for each download that has none, from the [page template](#page-templates). `--dry-run` shows the names and the first page, and writes nothing |
| `tag-export` | Writes `<state>\<Platform>\build\export\<name>.json`: the pages whose `tagged` is empty, earliest saved first |
| `tag-apply` | Puts Claude's tags file onto those pages and dates them in `tagged`. It prints a message for each entry it rejects |
| `pending` | Prints how many downloads have no page, and which are incomplete |
| `vocab`, `concepts-plan`, `concepts-apply` | As on X and Instagram, every platform counted together |

- **What a rerun changes on a page:** `pages` adds a board or playlist the post has joined since to `lists`, and a video's player once the video is there. A list name you delete by hand comes back while the post is still in that list.
- **A YouTube page may come before its video.** It then shows the YouTube embed, and the next `pages` after the video has arrived puts the player above it.
- **A video you have clipped already** gets no second page. `pages` counts it under `noted`.
- **Private pins stay out of `tag-export`,** so their text doesn't go to Claude: every pin not known to be on a public board. It says how many it left out, and `--private` includes them.
- **What `tag-apply` changes:** only empty properties, and a `description` that is still the script's own line. What you set by hand stays.
- **A pin's page goes in a subfolder named after its board,** public or secret. A pin with no board goes in the pages folder itself, and a page written before stays where it is.
- **A page may move** into a subfolder of its pages folder and still count as its post's page. Outside that folder it isn't found, and the post gets a new one.
- **A page with a property the tool can't read safely,** such as a nested one, is named and left as it is.
- **A misspelled field in the template** stops `pages`, which names it. `--allow-unknown` goes on anyway.

## Page Templates

A platform's page template says what its pages are named and hold. It's a JSON file in the Obsidian Web Clipper's template format, so the Clipper's [variables](https://help.obsidian.md/web-clipper/templates), [filters](https://help.obsidian.md/web-clipper/filters) and [logic](https://help.obsidian.md/web-clipper/logic) are its documentation too.

| Key | Sets |
|---|---|
| `noteNameFormat` | the page's name |
| `properties` | its properties, in order, each a `name`, a `value` and a `type` (`text`, `multitext`, `number`, `checkbox`, `date` or `datetime`) |
| `noteContentFormat` | its body |

**To change it,** copy `assmedia\<platform>\page.template.json` into your vault, edit the copy, and name it in the config: `template = "<path in the vault>"`. It applies to pages written from then on.

**The variables** are the platform's own fields, by the names in its schema (`{{board.name}}`), plus:

| Variable | Holds |
|---|---|
| `tool.media` | `photo`, `video`, `carousel` or `text` |
| `tool.lists` | the board, or the playlists the video is in |
| `tool.first_seen`, `tool.today` | the day it was first downloaded or listed; today |
| `tool.cover`, `tool.banner` | `file:///` links to its pictures |
| `tool.media_lines` | a player per video and an inline image per photo |
| `tool.text` | its text, escaped, in a quote block |
| `tool.summary` | the first useful line of its text |
| `noteName` | the page's final name |

- **`source_id` must be there,** as text: it's how a page is found again.
- **A list needs `|yaml:"flow"`,** as in `{{tool.lists|yaml:"flow"}}`. Without it, a single item that holds a comma is split in two.
- **Put a space before a `{% if %}`, not after it.** Knap drops the spaces that follow a tag.
- **Dates come out in your local time,** so a pin saved late in the evening keeps that day.

## 3. Retry failures (you run this)

Rename the failed list first, because gallery-dl keeps its error file open and couldn't update a list it's also writing to. Use the next number for each later retry. New failures go to a fresh `failed-urls.txt`.

```
Move-Item "<state>\<Platform>\_crawl\failed-urls.txt" "<state>\<Platform>\_crawl\retry-urls-1.txt"
py -m gallery_dl -c "<state>\<Platform>\_crawl\gallery-dl.conf" -I "<state>\<Platform>\_crawl\retry-urls-1.txt"
```

The config here is the filled-in copy that the last `update` wrote.
- **When a post is gone:** if the error explicitly says a post no longer exists and it already has a page, set that page's `online` to `false` by hand.
- **Rate-limit and login errors** never count as gone.
- **Removing a post** from Bookmarks or Saved doesn't delete its page.

### X

The download pass's failure list only ever holds the Bookmarks URL, because gallery-dl records the URL it was given. So a retry re-reads the feed, without the stop after 5 known files.

**Listing another account's bookmarks** (metadata only, no media): `assmedia\x\gallery-dl-list.conf` holds that setup without its paths or browser.
1. Copy it, and add `base-directory` (for example `<raw>/X/_list/`), the twitter `cookies`, and `output.logfile.path`, as in the filled-in `gallery-dl.conf`.
2. Run `py -m gallery_dl -c <your copy> https://x.com/i/bookmarks`.

## YouTube notes (you run this)

Notes you already have, each linking one YouTube video, such as the Web Clipper's captures: the script downloads each video and embeds it in its note. It's a script of its own, `youtube_notes.py`, and reads the same `assmedia.toml`, its `[youtube-notes]` section saying which notes ([Setup](#setup)).

```
py -I <project>\youtube_notes.py --dry-run
py -I <project>\youtube_notes.py
```

**The notes come first:** you made them, and the script only adds the video. The videos in your account's lists are the other feature, `assmedia.py youtube`, where the tool makes the pages itself ([Design.md](Vault/Tools/ASSMedia/Design.md#youtube)).

It takes every note in each `[youtube-notes] notes` folder, or in any of its subfolders, whose `source_url` or `source` is a single YouTube video. Hidden folders such as `.trash` are left out, and a note two overlapping folders both hold is taken once. The run names each note by its path in the vault. For each one, it:
1. **Downloads it** with yt-dlp into `<raw>\YouTube\items\<video_id>\`, as `<video_id>.mp4` and `<video_id>.info.json`.
   - **Resolution, by a rule:**

     | The video | Resolution |
     | --- | --- |
     | Long music: YouTube category `Music` (or the note's `kind: music`), 20 minutes or more | up to 1080p |
     | Everything else, such as short cinematics | native, up to 4K (2160p) |

     A dry run prints each video's category, length and the resolution it gets. `--max-height <N>` replaces the rule for a run, with one cap for every video. The numbers are constants at the top of `assmedia\youtube\video.py`.
   - **Codec:** the best stream at that resolution, preferring AV1, then VP9, then H.264, merged with YouTube's AAC audio into mp4.
   - **The JSON** is yt-dlp's metadata with the stream URLs taken out, because they expire within hours and carry your IP address. Title, channel, description and chapters stay.
2. **Embeds a player** first in the note, right after the properties and before its YouTube embed, so the local copy plays first. It's a `<video>` tag with a `file:///` link, like the X and Instagram pages, so `relink` covers it too.
   - **A player an earlier version put under the embed** moves to the top, its link unchanged. It's recognized by the exact tag the script writes.
   - **A player you made yourself** for the same video, with any other tag, stays where it is, and the note gets no second one.
3. **Adds `type: source` and `source_id`** to the properties, where missing. A note from an earlier version keeps its `video_id` instead.
4. **Moves the note** into `[youtube-notes] pages`, keeping its file name, if that key is set. A note from a subfolder lands directly in `pages`, and a note anywhere under `pages` already stays put. Without the key, every note stays where it is, subfolder and all.

The pages' index can be a Base that finds them by `source_id` and `video_id`; the script doesn't create one. Its gallery can load each card's picture from YouTube (`i.ytimg.com`), because the script makes no local thumbnails.

**Options and reruns:**
- **`--dry-run`** prints the format yt-dlp would pick, with its size in bytes and length in seconds, and changes nothing. It still asks YouTube for each video's details.
- **`--only <video_id or note name>`** handles one note.
- **`--cookies`** signs in with the browser in `[gallery-dl] cookies`, for age-restricted or members-only videos.
- **Safe to rerun:**
  - A video already in `items\` isn't downloaded again.
  - A note that already plays its video, and has both properties, isn't written again. A player whose link `relink` moved still counts.
  - A page already in the `pages` folder is never overwritten. Its note stays where it is.
  - A failed download leaves the note as it was.
- **A video saved by hand** beside a note, under the same name, is reported and left alone.
- **Writing the note:** the script edits the file directly, keeping its line endings. A move writes the new file and removes the old one, outside Obsidian, so wikilinks still resolve by name but a link written with the old folder's path doesn't follow.
- **Before it runs,** each `notes` folder must exist; a missing one stops the script with one `youtube_notes:` line naming it.
- **yt-dlp** runs as `py -m yt_dlp`, a separate process without `-I`, so it can sit in your user site-packages. Without a JavaScript runtime ([Deno](https://github.com/yt-dlp/yt-dlp/wiki/EJS)), it warns that YouTube may withhold some formats.

### Converting clipped notes

`convert` gives clipped notes the same properties as the pages made from your account's lists, so one Base and one tag stage serve both:

```
py -I <project>\assmedia.py youtube convert --dry-run
py -I <project>\assmedia.py youtube convert [--only <video id or note name>]
```

| Clipped note | Becomes |
|---|---|
| `source` | `source_url` |
| `video_id` | `source_id` |
| `author` | `source_author_name`, as plain text |
| `image_local`, else `image` | `cover` and `banner`, unless the video's thumbnail is downloaded |
| `created` | `created` and `saved` |
| `description` | the first useful line of the video's own text, when the note only holds the Clipper's cut copy of it |

- **What the note says itself wins** over the video's details, and any other property stays as it was written. The body isn't touched.
- **The note as it was** is kept under `<state>\YouTube\convert-backup\<day>\`.
- **A note that already has the new properties** gets only the ones it lacks. So a Web Clipper template can write as many of them as a web page can tell, and `convert` adds the rest.
- **A note with two sets of properties** is made whole first. Versions before 2026-12-23 could put `type`, `video_id` and the player above the properties a note already had, when its text ended its lines differently.
- **Skipped and named:** a note with a property the tool can't read safely, such as a nested one or a comment; one that names a video but holds no link to it; one you edited while it ran; and one whose video already has an account page.
- **It needs `[youtube]`** in the config, for the page template it shares.

**Is above 1080p worth it?** Measured on 2026-11-15 on one 4K music mix, with VMAF against YouTube's 4K VP9 stream:
- On a 1080p screen, 1440p scored about 95 and the best 1080p stream about 88, a visible step: fine text stays sharp at 1440p and smears at 1080p.
- 4K added about 1 point over 1440p on a 1080p screen, and about 2 on a 4K screen, for twice the size.
- YouTube's HLS and DASH listings of one resolution are the same encode.
- So the rule keeps 4K for short cinematics, where detail is the point, and caps long music mixes, whose picture is background: that one mix is 14.2 GiB at 4K and 1.7 GiB at 1080p.

## Migrating X and Instagram pages

`scripts\migrate_frontmatter.py` gives X and Instagram pages the properties Pinterest and YouTube pages have. It's a utility on its own: no `assmedia.py` command runs it, and `build` still writes the first properties, so run it again after a batch.

```
py -I <project>\scripts\migrate_frontmatter.py <x|instagram> --dry-run
py -I <project>\scripts\migrate_frontmatter.py <x|instagram> [--only <post id or page name>]
```

| First property | Becomes |
|---|---|
| `source` | `source_platform` |
| `tweet_id`, `shortcode` | `source_id` |
| `thumbnail` | `cover` |
| the page's heading, without its author | `title` |
| `created` | `created` and `tagged`, because a page was only built once it was tagged |

- **Also added:** an empty `lists`, and `pinned: false`. There's no `banner`.
- **Every other property** keeps its lines as they were written. The body isn't touched.
- **The page as it was** is kept under `<state>\<Platform>\migrate-backup\<day>\`.
- **Skipped and named:** a page with a property the tool can't read safely, such as a comment.
- **`--dry-run`** counts the pages. With `--only`, it prints that page's new properties.
- **After a large run,** Obsidian can miss some of the changes while it's open. Restart it if its Bases still show old properties.
- **X's and Instagram's own commands know a migrated page** by its `source_id`, so its post isn't taken for a new one. The lists `[wiki] lists` embeds still show `thumbnail`, so a migrated page's card there has no picture.

## Setup

Once per machine or user. Why the tool and the instance are kept apart is in [Design.md](Vault/Tools/ASSMedia/Design.md#tool-and-instance).

1. **Install Python 3.11 or later** (3.14 is the tested version), **gallery-dl** (`py -m pip install gallery-dl`; 1.32.19 is the tested version) and **ffmpeg**, for video thumbnails. For YouTube and Pinterest's video pins, also **yt-dlp** (`py -m pip install yt-dlp`; 2026.10.26 is the tested version). For Pinterest and YouTube pages, also **Knap** (`npm install -g knap`; 0.6.0 is the tested version, and it needs Node 20 or later), which renders the page templates. The tool itself uses only Python's standard library. It starts gallery-dl as a separate process, so gallery-dl can sit in your user site-packages.
2. **Copy `assmedia.example.toml` to `assmedia.toml`,** beside `assmedia.py`, and fill it in:
   - **`[paths]`, all required:**
     - `raw`: where pulled data goes, as `<raw>\<Platform>\items`, `threads` and `thumbs` ([On your disk](#on-your-disk))
     - `state`: where the tool keeps its records, as `<state>\<Platform>\_crawl`, `tagging` and `build`
     - `vault`: the Obsidian vault the pages go into
     - `ffmpeg`: the ffmpeg program
     - `knap`, optional: the Knap program (`knap.cmd` on Windows), when it isn't on your PATH

     Every path is absolute, written with forward slashes (`D:/Media/raw`). `raw` and `state` are made on the first run, while `vault` and `ffmpeg` must exist.
   - **`[gallery-dl] cookies`,** required: the browser you're signed in with (`firefox`, `chrome`, `edge` and so on).
   - **`[vault] sources`,** optional: the folder each platform's post pages go in, as `<sources>\X\` and `<sources>\Instagram\`. The default is `wiki/sources`.
   - **The vault integrations,** each optional and separate. A feature is on only when its table is in the config, so delete a table to turn its feature off. With none of them, the tool writes the post pages and nothing else. A key left out takes the default shown, so an empty table works too:

     | Table | Key | Default | What it does |
     | --- | --- | --- | --- |
     | **`[wiki]`** | | | Shared entity and concept pages, for names 2 or more posts link to. `concepts-plan` and `concepts-apply` need it |
     | | `entities` | `wiki/entities` | the folder of entity pages: people, organizations, tools, products, channels |
     | | `concepts` | `wiki/concepts` | the folder of concept pages |
     | | `lists` | `true` | each page gets a `## Instagram saves` and `## X bookmarks` list of its posts, as an embedded Base. Turn it off if your vault lists them another way |
     | | `aliases` | `true` | creators' usernames become aliases of their pages |
     | **`[people]`** | `folder` | `People` | People notes, matched by name and alias so no wiki page duplicates one. They're never edited. Without it, a name that matches a people note is still never given a page: it's reported as a clash, like any note in the vault |
     | **`[domains]`** | `hubs` | `Domains` | The folder of domain hubs, which each page's `domain` property links. A hub may be named `Motor.md` or `Motor.domain.md`, and tagged either way. The folder's own note (`Domains.md`) and notes whose `type` isn't `domain` aren't hubs. Without it, pages get no domains |
     | | `folders` | `true` | a page whose first domain has a folder `<vault>\<Domain>\wiki\` goes in its `entities\` or `concepts\` |

     The docs write these folders by their defaults: `wiki/sources/X` means `<sources>/X`.
   - **`[x]`,** one section per platform you use. Leave one out, and its commands say the platform isn't set up.
     - `own`: your own X usernames, without `@`, never tagged as a creator. It can be left out.
   - **`[instagram]`:**
     - `saved`: whose Saved feed `update` downloads. Without it, `update` refuses.
   - **`[pinterest]`:**
     - `saved`: whose pins `download` reads. Without it, `download` refuses.
     - `boards`, optional: your secret boards to download too, each by the name in its address, such as `travel-ideas` in `pinterest.com/<you>/travel-ideas/`.
     - `template`, optional: your own page template in the vault ([Page templates](#page-templates)).
   - **`[youtube]`:**
     - `lists`, required: `playlists` (every playlist but the next two), `watch-later`, `liked`, or the URL of a playlist.
     - `folders`, optional, `false` by default: a new page goes in a subfolder of the pages folder named after its playlist. A video in several goes in one of them, and its `lists` names them all.
     - `template`, optional, as for Pinterest.
   - **`pages`,** optional in every platform's section: the folder its pages go in, instead of `<sources>\<Platform>\`. Changing it doesn't move the pages you have: move the folder in Obsidian, then change the setting.
   - **`[youtube-notes]`,** only for `youtube_notes.py` ([YouTube notes](#youtube-notes-you-run-this)). Without it, the script says it isn't set up.
     - `notes`, required: the folders holding the notes, relative to `vault`. One folder, or a list.
     - `pages`, optional: the folder each note moves into once its video is in. Without it, notes stay where they are.
   - **Folders inside the vault** (`[vault]`, the integrations, `[youtube-notes]`) are relative, with forward slashes and no `..`.
   - **Errors:** a missing key, a relative path in `[paths]`, an absolute one inside the vault, an unknown key in `[vault]` or an integration table, a switch that isn't `true` or `false`, a missing vault or ffmpeg, or a platform with no section each stop the command with one `assmedia:` line naming the problem.
   - **Encoding:** the file is UTF-8. PowerShell 5's `>` writes UTF-16, which the tool names as the problem.
3. **First download:** `assmedia.py <platform> update --full` (`download --full` on Pinterest, `download` on YouTube), then process in batches as in section 2, "Process".

## Tests

```
py -I -m unittest discover -s <project>\tests -t <project>
```

The tests use temporary folders. The ones in `tests\instance\` check your own `assmedia.toml` and files, for example that the filled-in gallery-dl configs write only under `raw` and `state`. They're skipped when there's no `assmedia.toml`, so a fresh clone passes.

## License

Public domain, under [the Unlicense](LICENSE). One file is the exception: `assmedia\core\emoji_names.json` lists emoji names from [Unicode CLDR](https://cldr.unicode.org/), by way of the `emoji` package, and those names stay under the [Unicode License](https://www.unicode.org/license.txt).
