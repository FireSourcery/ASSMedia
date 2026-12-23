# Pinterest pins: native schema

What gallery-dl 1.32.19 gives for each pin in an account's All Pins feed (`https://www.pinterest.com/<user>/pins/`).

- **Read from:** 500 public pins, the newest 100 in the feeds of `pinterest`, `nasa`, `marthastewart`, `etsy` and `tastemade`, on 2026-12-23, without a login. A signed-in account may get more fields.
- **Filled** is how many of the 500 had a value. These are brand accounts, so a personal account's pins will have fewer titles and descriptions: in a search for "character design", 28 of 40 pins had no title.
- **Undocumented:** Pinterest publishes no description of these fields. A meaning marked "?" is a guess from the name.

## Fields That Describe the Pin

| Field | Type | Filled | Meaning |
|---|---|---|---|
| `id` | text | 500 | the pin's id, as in its link: `https://www.pinterest.com/pin/<id>/` |
| `title` | text | 458 | the pin's title |
| `grid_title` | text | 482 | the title shown under the pin in a grid; often filled when `title` is empty |
| `description` | text | 473 | the pin's text. May hold HTML entities such as `&trade;` |
| `grid_description` | text | 473 | the same text as `description`, before gallery-dl trims it |
| `alt_text` | text or null | 200 | a description of the image written by the person who pinned it |
| `auto_alt_text` | text or null | 393 | Pinterest's own guess at what the image shows |
| `seo_title` | text | 500 | a title padded with search keywords |
| `created_at` | text | 500 | when this pin was made, such as `Wed, 02 Dec 2026 03:16:20 +0000`. For a saved pin, this looks like the day it was saved |
| `link` | text or null | 486 | the web page the pin points to |
| `domain` | text | 500 | that page's site, or `Uploaded by user` |
| `link_domain` | object or null | 150 | the same site, as `{id}` |
| `utm_link` | text or null | 172 | `link` with tracking parameters |
| `is_repin` | true/false | 500 | the pin was saved from another pin |
| `is_video` | true/false | 500 | ? All 14 pins with `videos` have `false` here, so it doesn't tell which pins are videos |
| `privacy` | text | 500 | `public` on every pin sampled |
| `dominant_color` | text | 500 | the image's main color, such as `#b0b8d7` |
| `reaction_counts` | object | 295 | reactions, as counts by a numeric kind |
| `manual_interest_tags` | object or null | 5 | topics the pinner chose, as `{id: name}` |

## Nested Objects

### `board`: the board the pin is on
Filled on all 500.

| Field | Type | Meaning |
|---|---|---|
| `id`, `node_id` | text | the board's ids |
| `name` | text | the board's name |
| `url` | text | its path, such as `/pinterest/gifts-for-him-on-sale/` |
| `owner` | object | the account that owns it, with the fields of `pinner` |
| `privacy` | text | `public` on every board sampled |
| `is_collaborative`, `collaborated_by_me`, `followed_by_me` | true/false | whether it's shared, and your own relation to it |
| `image_thumbnail_url` | text | the board's picture |
| `layout`, `type` | text | Pinterest's own labels |

### `native_creator` and `pinner`: the accounts
- **`native_creator`** (453 filled) is the account that made the pin, when Pinterest names one. For a pin you made yourself from a web page, that is you, so the page names no author when it's the same account as `pinner`.
- **`pinner`** (500 filled) is the account whose feed it is. On your own feed, that is you.

Both have the same fields:

| Field | Type | Meaning |
|---|---|---|
| `username` | text | the account's name, as in its link |
| `full_name` | text | the display name |
| `id`, `node_id` | text | the account's ids |
| `image_small_url`, `image_large_url` | text | the profile picture |
| `verified_identity` | object | `{name, verified}`; missing on some accounts |
| `is_primary_website_verified`, `is_verified_merchant`, `is_ads_only_profile` | true/false | account status |
| `blocked_by_me`, `explicitly_followed_by_me` | true/false | your own relation to it |
| `ads_only_profile_site`, `type` | null, text | Pinterest's own labels |

`grid_attribution` (491) and `promoter` (2) are accounts too, with these fields.

### `rich_summary`: what Pinterest read from the linked page
Filled on 298.

| Field | Type | Filled | Meaning |
|---|---|---|---|
| `display_name` | text | 262 | the page's title |
| `display_description` | text | 247 | the page's description |
| `site_name` | text or null | 265 | the site's name |
| `url` | text or null | 238 | the page's address |
| `type_name` | text | 298 | the kind of page: `product` (130), `recipe` (79), `article` (53) or `classifier data` (36) |
| `products` | list | 130 | products on the page |
| `aggregate_rating` | object | 124 | its reviews |
| `display_cook_time` | number | 76 | a recipe's cooking time, in seconds by the look of its values (1500, 3300) |
| `favicon_link`, `favicon_images`, `apple_touch_icon_link`, `apple_touch_icon_images` | text, object | | the site's icons |
| `is_hard_404`, `is_soft_404` | true/false | 2, 10 | the linked page is gone |
| `actions`, `id`, `type` | | | Pinterest's own labels |

### The media objects

| Field | Type | Filled | Meaning |
|---|---|---|---|
| `images` | object | 500 | the image by size, each `{url, width, height}`; `orig` is the full size |
| `videos` | object or null | 14 | `{id, node_id, video_list}`, where `video_list` holds each format |
| `story_pin_data` | object or null | 98 | a pin built from pages, whose blocks hold images, video, sound or text |
| `story_pin_data_id` | text or null | 98 | that object's id |
| `carousel_data` | null | 0 | a pin with several images, in `carousel_slots`; none were sampled |
| `image_signature` | text | 500 | the image's id, which its address is built from |
| `image_crop` | object | 500 | `{min_y, max_y}` |
| `embed` | null | 0 | ? |

### `aggregated_pin_data`: totals over every copy of the pin
Filled on 500. `aggregated_stats.saves` is how often it has been saved; `did_it_data` counts the "tried it" posts; `pin_tags_chips` (94) holds product tags.

## Fields gallery-dl Adds

| Field | Type | Meaning |
|---|---|---|
| `count` | number | how many files the pin has; 1 on every pin sampled |
| `user` | text | the account in the feed's address |
| `category`, `subcategory` | text | `pinterest`, and the feed: `allpins` |

**Per file, not per pin.** gallery-dl gives these for each file, so a metadata file written once per pin doesn't hold them:

| Field | Filled | Meaning |
|---|---|---|
| `num`, `extension`, `filename`, `url`, `width`, `height` | 500 | the file's number, type, name, address and size |
| `duration`, `thumbnail` | 61 | on videos |
| `captions_urls` | 11 | caption files, on some videos |
| `media_id`, `story_id`, `block_id`, `page_id` | up to 98 | where a file sits in a pin built from pages |

The 500 files were 322 jpg, 99 png, 61 mp4 and 18 webp.

## Advertising, Shopping and Internal Fields
Present on the pins, with nothing in them that describes the pin itself.

- **Advertising:** `ad_match_reason`, `advertiser_id`, `campaign_id`, `call_to_action_text`, `has_been_boost_promoted`, `is_downstream_promotion`, `is_promoted`, `is_quick_promotable`, `is_quick_promotable_by_pinner`, `pin_promotion_id`, `promoted_is_lead_ad`, `promoted_is_removable`, `promoted_lead_form`, `insertion_id`, `sponsorship`, `grid_affiliate_disclosure`
- **Shopping:** `is_eligible_for_pdp`, `is_eligible_for_related_products`, `is_eligible_for_web_closeup`, `is_oos_product`, `is_stale_product`, `product_metadata`, `product_pin_data`, `shopping_flags`, `collection_pin`
- **Internal:** `access`, `attribution`, `creator_analytics`, `digital_media_source_type`, `done_by_me`, `link_utm_applicable_and_replaced`, `method`, `node_id`, `seo_noindex_reason`, `seo_url`, `should_open_in_stream`, `tracking_params`, `type`, `video_status`, `video_status_message`

## Other Feeds Differ
A single board's feed, read without a login on 2026-12-23, gave long encoded ids (`e1_…`) and no `created_at`, `seo_title` or `grid_description`. The All Pins feed is the one described here.
