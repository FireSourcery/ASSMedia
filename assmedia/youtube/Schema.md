# YouTube videos: native schema

What yt-dlp gives for a video and for a playlist (versions 2026.10.26 and 2026.12.12).

- **Read from:** the 136 `info.json` files in `<raw>/YouTube/items/`, as this tool saves them, and the first 20 entries of one public playlist, read on 2026-12-23 without a login.
- **Filled** is how many of the 136 had a value.
- **Left out of the saved file:** the bulky and expiring fields that `DROP_INFO_KEYS` in [video.py](video.py) lists, such as `formats`, `thumbnails` and `automatic_captions`.
- yt-dlp documents most of these fields in its README, under "Output template".

## The Video (`<video_id>.info.json`)

### Fields That Describe the Video

| Field | Type | Filled | Meaning |
|---|---|---|---|
| `id`, `display_id` | text | 136 | the 11-character video id |
| `title`, `fulltitle` | text | 136 | the title |
| `description` | text | 136 | the uploader's full text, with its line breaks and links |
| `webpage_url` | text | 136 | the video's link |
| `channel` | text | 136 | the channel's display name |
| `channel_id`, `channel_url` | text | 136 | the channel's permanent id, and its link by that id |
| `uploader` | text | 136 | the uploader's display name; the same as `channel` on all 136 |
| `uploader_id`, `uploader_url` | text | 136 | the handle, such as `@solidworks`, and its link |
| `upload_date` | text | 136 | the day it was uploaded, as `YYYYMMDD` |
| `timestamp` | number | 136 | the same moment, as a Unix time |
| `duration` | number | 136 | length in seconds |
| `duration_string` | text | 136 | length as shown, such as `10:28` |
| `thumbnail` | text | 136 | the best thumbnail's address |
| `categories` | list of text | 136 | YouTube's category, such as `Music`. The resolution rule reads it |
| `tags` | list of text | 134 | the uploader's keywords, often search terms rather than topics |
| `chapters` | list | 52 | each `{start_time, end_time, title}` |
| `language` | text | 88 | the spoken language, such as `en` |
| `location` | text | 1 | a place the uploader set |
| `license` | text | 4 | set when it isn't YouTube's standard license |
| `media_type` | text | 136 | `video`, or `livestream` on 1 |

### Status and Counts

| Field | Type | Filled | Meaning |
|---|---|---|---|
| `availability` | text | 136 | who can see it: `public` (128), `needs_auth` (6) or `unlisted` (2) |
| `age_limit` | number | 136 | the minimum age; 0 for none |
| `live_status`, `is_live`, `was_live` | text, true/false | 136 | whether it is or was a live stream |
| `release_timestamp`, `release_date`, `release_year` | number, text, number | 1 | when a premiere or stream was released |
| `playable_in_embed` | true/false | 136 | whether other sites can embed it |
| `view_count`, `like_count`, `comment_count` | number | 136, 134, 130 | counts on the day it was downloaded |
| `channel_follower_count` | number | 136 | subscribers on that day |
| `channel_is_verified` | true/false | 35 | present only on some channels |

### The Downloaded File
These describe the format yt-dlp picked, not the video itself.

- **Picture:** `width`, `height`, `resolution`, `aspect_ratio`, `fps`, `dynamic_range`, `vcodec`, `vbr`
- **Sound:** `acodec`, `abr`, `asr`, `audio_channels`
- **File:** `ext`, `format`, `format_id`, `format_note`, `protocol`, `tbr`, `filesize_approx`, `filesize`
- **On 7 files only:** `audio_ext`, `video_ext`, `available_at`, `downloader_options`, `has_drm`, `language_preference`, `quality`, `source_preference`

### yt-dlp's Own Fields
`_type`, `_version`, `_format_sort_fields`, `epoch` (when the file was written, as a Unix time), `extractor`, `extractor_key`, `webpage_url_basename`, `webpage_url_domain`, and `start_time` (3 files, whose link named a starting point).

## The Playlist (`yt-dlp --flat-playlist -J`)

### The List Itself

| Field | Meaning |
|---|---|
| `id`, `title`, `description` | the playlist's id, name and text |
| `webpage_url`, `original_url` | its link, and the one that was asked for |
| `playlist_count` | how many videos it holds |
| `modified_date` | the day it last changed, as `YYYYMMDD` |
| `channel`, `channel_id`, `channel_url`, `uploader`, `uploader_id`, `uploader_url` | who made it |
| `availability`, `view_count`, `channel_follower_count`, `tags`, `thumbnails`, `release_year` | details of the list and its channel |
| `entries` | the videos (below) |

It also carries yt-dlp's own fields: `_type`, `_version`, `epoch`, `extractor`, `extractor_key`, `requested_entries`, `webpage_url_basename`, `webpage_url_domain` and `__files_to_move`.

### Each Entry

| Field | Filled, of 20 | Meaning |
|---|---|---|
| `id`, `url`, `title` | 20 | the video |
| `channel`, `channel_id`, `channel_url`, `uploader` | 20 | who uploaded it |
| `duration`, `view_count`, `thumbnails` | 20 | length in seconds, views, pictures |
| `uploader_id`, `uploader_url` | 2 | the handle and its link |
| `timestamp`, `live_status`, `availability`, `creators` | 0 | present but empty |
| `_type`, `ie_key`, `__x_forwarded_for_ip` | | yt-dlp's own fields |

- **No field says when a video was added to the list.**
- **An entry has no description, upload date or tags.** Those come only from the video's own metadata.
- **Watch Later and Liked** need a login, so their entries haven't been checked.
