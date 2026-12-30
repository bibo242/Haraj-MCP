# haraj-mcp 

[![M8ven Live Monitored](https://m8ven.ai/badge/mcp/bibo242-haraj-mcp-try47z)](https://m8ven.ai/mcp/bibo242-haraj-mcp-try47z)

A **Model Context Protocol (MCP) server** for [haraj.com.sa](https://haraj.com.sa) — the largest classified-ads marketplace in Saudi Arabia.

This server exposes tools to any MCP-aware agent (Claude Desktop, Cursor, opencode, Zed, etc.) so it can search and fetch marketplace listings in real time, no copy-paste of curl commands required.

**All tools mirror the real haraj.com.sa operations** captured from a live browser session (2026-08-17). No hallucinated filters — every argument matches what the live front end actually sends in its GraphQL calls.

```
Claude Desktop / Cursor / opencode
        │
        │  MCP (JSON-RPC over stdio)
        ▼
   ┌──────────────┐
   │  haraj-mcp   │ ── HTTPS ──▶  graphql.haraj.com.sa
   │  (Python)    │                + livestream.haraj.com.sa
   └──────────────┘
```

## Tools exposed

### Discovery
| Tool | Purpose |
|------|---------|
| `trending_keywords(range_in_days)` | Top trending search terms (default 7 days) |
| `search_suggest(prefix)` | Live search-box autocomplete (top 10) |
| `related_tags(tag)` | Cities-with-counts for a given tag |
| `live_streams(limit)` | Currently-open haraj live shopping streams |

### Feed / search
| Tool | Purpose |
|------|---------|
| `fetch_feed(tag, city?, cities?, page?, limit?)` | Tag-based feed (homepage + category pages) |
| `search(keyword, cities?, city?, tag?, tags?, during_date?, near?, price_min?, price_max?, ...)` | Keyword search. Prices are in SAR; a price filter leaves out posts without a price, and can make pages short (Haraj does not filter cars itself), so keep paging while `has_next_page` is true. `during_date` accepts `1days`/`3days`/`1week`/`1months`. `near` is a geohash `@lat,lon`. |
| `promoted_posts(tag)` | Promoted-post carousel for a tag |
| `sellers_list(tags, page?)` | Sellers per tag (real estate etc.) |

### Post detail
| Tool | Purpose |
|------|---------|
| `get_post_details(post_id)` | One post by id: description, price, seller, all images |
| `post_images(post_id, max_images?)` | The photos themselves, as pictures the agent can see |
| `similar_posts(post_id)` | Related listings grouped by tag and city, for comparing prices |
| `post_like_info(post_id)` | `{is_like, total, is_following}` |
| `comments(post_id)` | Comment list |
| `post_contact(post_id)` | `{contactText, contactMobile, shouldEnableWhatsApp}` |
| `locker_shipment_offer(post_id)` | `{offerId, isEligible, price}` (Locker shipping) |

### User
| Tool | Purpose |
|------|---------|
| `user(username?, user_id?, rating_summary_only?)` | Full profile (rating, followers, location history, badges) |
| `is_following_user(username)` | bool |
| `follow_user(username)` | Mutation: toggles follow |
| `user_mention_suggestions()` | For @-mentions |

### Account
| Tool | Purpose |
|------|---------|
| `notes(set_read?)` | Notifications (the bell icon) |
| `outgoing_buy_requests(page?)` | "Buy with confidence" escrow history |
| `is_following_tag(tag)` | bool |
| `check_auth()` | Is the saved login still valid? |

For `fetch_feed`, `promoted_posts`, and `search`, pass `full=True` to get the entire `Post` object instead of a compact summary. The compact summary has these keys:
```json
{
  "id": 185926519,
  "title": "...",
  "body": "first 200 characters of the description",
  "author_username": "...",
  "price_sar": 650.0,
  "price_display": "650 SAR",
  "url": "https://haraj.com.sa/...",
  "city": "الشرقيه",
  "geo_city": "الدمام",
  "post_date": 1785729404,
  "update_date": 1785997335,
  "has_image": true,
  "image_count": 3,
  "thumb_urls": [
    "https://mimg6cdn.haraj.com.sa/.../a.jpg",
    "https://mimg6cdn.haraj.com.sa/.../b.jpg",
    "https://mimg6cdn.haraj.com.sa/.../c.jpg"
  ],
  "tags": ["شاشات", "..."],
  "has_price": true
}
```

The compact result includes up to **3 image URLs** (`thumb_urls`). To look at the photos, call `post_images(post_id)`. All URLs are in `get_post_details(post_id)`; `image_count` tells you the total.

## Install

```bash
pipx install git+https://github.com/bibo242/Haraj-MCP
```

This puts the `haraj-mcp` command on your PATH. To work on the code instead, clone the repo and run `pip install -e .` in a virtual environment.

## Configure auth (optional)

Search, feeds, posts, comments and seller ratings work without a login. You only need one for `follow_user`, `is_following_user`, `is_following_tag`, `notes`, `outgoing_buy_requests`, `user_mention_suggestions`, `locker_shipment_offer` and `post_contact` (the seller's phone number).

```bash
haraj-mcp login
```

It asks for your Haraj phone number or username and your password. The password is sent to Haraj once and never saved. The tokens go to `~/.haraj-mcp.env`, readable only by you, and are renewed automatically when they expire. Delete that file to log out.

**Without typing your password here**, copy the token from your browser instead. It lasts about 10 days and is not renewed:

1. Open <https://haraj.com.sa> in Chrome and log in.
2. **F12** → **Network** tab → click any `graphql.haraj.com.sa` request.
3. In **Headers**, copy `authorization` (starts with `Bearer eyJ…`).
4. Save it as `HARAJ_JWT=...` in `~/.haraj-mcp.env`.

`check_auth` tells whether the login is still valid.

## Wire into your MCP client

**Claude Code**

```bash
claude mcp add haraj -- haraj-mcp
```

**Claude Desktop** (`claude_desktop_config.json`) and **Cursor** (`~/.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "haraj": { "command": "haraj-mcp" }
  }
}
```

**opencode** (`~/.config/opencode/opencode.json`)

```json
{
  "mcp": {
    "haraj": { "type": "local", "command": ["haraj-mcp"] }
  }
}
```

To keep the login in another file, set `HARAJ_MCP_ENV=/path/to/file` in the client's environment block (`env`, or `environment` in opencode), and also when you run `haraj-mcp login`. `HARAJ_JWT` can be set there directly too; it wins over any file.

## Example agent prompts

Once wired in, your agent can answer:

> "What's trending on haraj today?"

> "Fetch the latest 20 posts in `حراج السيارات` (the cars category)."

> "Search haraj for `RTX 4090` in the last week (`during_date=1week`)."

> "Is the seller of post_id=185354313 well rated?"

> "What shipping fee do I pay if I buy this post via Locker?"

> "What are people typing in the search box after `شاشة`?"

> "List all open live shopping streams right now."

## Run without an MCP client (debug)

```bash
python -c "import asyncio; from haraj_mcp import tools; print(asyncio.run(tools.trending_keywords()))"
```

## Tests

```bash
python tests/test_smoke.py
```

They run offline, against a fake Haraj. Add a test by writing a `test_` function in that file.

## Agent guide

For a per-tool "what is this used for" reference (and example agent workflows), see **[`docs/AGENT_GUIDE.md`](docs/AGENT_GUIDE.md)**. It explains:

- The tools organized by use case (discovery, feed/search, post detail, user, account)
- Common multi-step workflows (e.g. "find me a deal on an RTX 4090" → 5 chained tool calls)
- Pagination cheatsheet (which tools use which cursor)
- Privacy / safety notes (which tools return sensitive data like IBANs and mobile numbers)
- Conversation snippets showing the agent calling tools

Share `docs/AGENT_GUIDE.md` with the LLM client (or use it as a reference when writing system prompts).

## Project structure

```
haraj-mcp/
├── pyproject.toml
├── README.md
├── LICENSE
├── .env.example
├── src/haraj_mcp/
│   ├── __init__.py
│   ├── __main__.py        # entry point: `python -m haraj_mcp`
│   ├── server.py         # FastMCP setup, tool registrations
│   ├── tools.py          # the tool implementations
│   ├── auth.py           # where the login is kept and read
│   └── login.py          # `haraj-mcp login`
├── haraj/                # GraphQL client (captured from live haraj.com.sa)
│   ├── client.py
│   ├── models.py
│   ├── queries.py        # 20 exact-captured query strings
│   ├── constants.py
│   ├── auth.py
│   └── images.py
└── tests/test_smoke.py
```

## What changed in v0.2.0

v0.1.0 had 4 tools (`search_haraj`, `get_post`, `list_regions`, `check_auth`) that I had hallucinated from the live GraphQL schema — many of the supported filters were never used by the real site.

v0.2.0 replaces them with **21 tools** that mirror the actual operations haraj.com.sa uses. Captured from a real browser session on 2026-08-17 (219 requests, 173 GraphQL POSTs). The key fixes:

- `search` no longer has hallucinated filters (`carExtraInfo`, `priceRange`, `userLocation`, `notTag`, `authorUsername`); only the variables the live site actually sends (`search`, `cities`, `city`, `tag`, `tags`, `page`, `limit`, `onlyWithImage`, `onlyWithVideo`, `hideShowRooms`, `orderByPostId`, `duringDate`, `near`)
- `searchSuggest` preserves the live wire's typo `initalChars` (the server requires it)
- The `version` URL param bumped to `2026-08-11 22` (was `2026-08-03 15`)
- Added `sec-ch-ua-platform-version` header (sent on every live call)
- `ViewOptions` has `mustLoginToView` (only present on `posts` op)
- New `live_streams` tool for the non-GraphQL `livestream.haraj.com.sa` endpoint
- `get_post_details` now uses the proper `similarPosts(id:)` endpoint (not the ID-as-keyword hack)

## What changed in v0.3.0

Compact post results now include up to **3 image URLs** (`thumb_urls`) plus an `image_count` field. The agent can pass any of those URLs to its vision tool to view the post's photos. For posts with more than 3 images, the rest are available via `full=True` (entire Post object) or `get_post_details(post_id)`. The cap of 3 keeps the listing response small (a typical photo is 200-500 KB; 3 URLs ≈ 1-2 KB of metadata).

## What changed in v0.4.0

Every tool now declares all four MCP tool-annotation hints (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) as explicit booleans, so hosts can reason about and warn on tool behaviour (and OpenAI's directory accepts the server). Read-only tools are marked `readOnlyHint=true`; `notes` and `follow_user` are marked as mutating, and `check_auth` is marked local-only (`openWorldHint=false`). Added an MIT `LICENSE` file.

## What changed in v0.5.0

Every tool parameter now carries a human-readable description in its JSON schema (via `Annotated[..., Field(description=...)]`), taking schema description coverage from 0% to 100% across all 52 parameters. This raises the Glama TDQS score for tools that were previously penalized for bare parameter schemas.

## What changed in v0.6.0

New:

- no login needed for search, feeds, posts, comments and seller ratings
- `haraj-mcp login` for the account tools, renewed automatically
- `post_images` shows the agent a listing's photos
- `price_min` and `price_max` in `search`. v0.2.0 dropped this filter as unused by the site, but Haraj does support it for many searches
- results include the seller, the update time and the start of the description

Fixed:

- `get_post_details` returned similar posts and not the one asked for; those are now in `similar_posts`
- `page=1` repeated the first page in `search`, `fetch_feed`, `comments` and `sellers_list`
- `follow_user` could undo itself after a lost reply
- three region names returned nothing; the names that work are now listed for the agent
- network trouble is reported as a clear error

Check these if you call the tools yourself:

- `only_with_image` is now off by default
- `before_update_date` is gone from `fetch_feed`, because Haraj ignores it; use `page`

`post_images` and automatic renewal were inspired by [Harajium](https://github.com/mohdmot/Harajium).

## License

MIT — see [`LICENSE`](LICENSE).

