---
name: social-listen
description: Collect what real people say across the internet (Reddit, TikTok, YouTube, X, Instagram, Threads, Facebook, Bluesky, Mastodon, Lemmy, Telegram, Kwai, Hacker News, Stack Exchange, any forum, app store reviews, Trustpilot, Reclame Aqui, news, blogs, RSS, podcasts and any web page) into one JSONL file, without API keys, then analyze it. Use when the user wants opinions, complaints, language, pains or "the voice" of a group on a topic, social listening, reviews of an app or company, asks to search or read any of these sites, says Claude "can't access" them, or pastes a link from them.
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/social-listen" *)
---

# social-listen

One command collects; you analyze the file. Run the tool as:

```
"${CLAUDE_PLUGIN_ROOT}/scripts/social-listen" <command> ...
```

Run it as a Bash call of its own, with no pipes, `&&` or redirections around it: that exact form is pre-approved, so the user is not asked each time. Use `--out <file>` to choose the file, and analyze in a separate call.

The first run installs itself (Python packages and a ~700 MB stealth browser, a few minutes). Before the first collection, tell the user, run `doctor` in the background (it triggers the install) and wait for it to finish; then collect. `doctor` also shows what is ready.

## What comes back with no login (measured December 2026)

| Source | What comes back |
|---|---|
| Reddit | Real search, then each thread with every comment still online; a subreddit's past from the Arctic Shift archive. |
| TikTok | Search or hashtag: caption, counts, the spoken text and hundreds of comments per video. |
| YouTube | Search, a channel or Shorts: metadata, full transcript (captions, else local Whisper), comments with replies. |
| X | Keyword discovery through web search, a profile's posts, any post URL; about 3 replies per post (X hides the rest without a login; `login x` lifts it). |
| Instagram | Posts by keyword (web search), a profile's latest posts, Reels' spoken text, top-level comments (no replies). |
| Threads | Posts by keyword (web search) or profile, with the replies the page ships. |
| Facebook | Public Pages: latest posts with about 10 comments each. Groups and search need a login: not supported. |
| Bluesky, Mastodon, Lemmy | Full search (Mastodon: hashtags) with reply threads. |
| Telegram | Public channels found by keyword, their matching posts, comments where the channel has them. |
| Kwai | Search: caption, counts and spoken text. Comments are not served without a login. |
| Hacker News, Stack Exchange | Search with full comment trees / answers and comments. |
| Forums | Any forum: Discourse and Flarum through their JSON, phpBB, XenForo, vBulletin, Invision, Mumsnet through the page; threads found by web search or inside given forums. |
| Reviews | Google Play and App Store reviews with developer replies; Trustpilot by domain; Reclame Aqui complaints with the company's reply. |
| Web, news, feeds | Web search (DuckDuckGo, Startpage, Google) with each article's text and blog comments; Google News and Bing News; any RSS/Atom feed or site, podcasts transcribed. |

## Commands

- `topic "<term>" [--platforms all|a,b] [--limit 10] [--comments 200] [--lang pt] [--locale pt-BR] [--subreddits a,b] [--tiktok-tag x] [--instagram h1,h2]` : one topic across every source (default all of: reddit, tiktok, youtube, x, instagram, threads, facebook, bluesky, mastodon, lemmy, telegram, kwai, hackernews, forums, web, news) into one file. Start here; narrow `--platforms` when the user names sources or time matters.
- Every source has its own command with the same shape: `<source> "<term>" [--limit N] [--comments N] [--lang xx]`, `<source> --urls <url> ...`, and where it exists `<source> --account <name>`:
  - `youtube` (`--account` channel, `--shorts`), `x` (`--account` profile), `threads`, `bluesky` (`--account` profile), `facebook` (`--account` Page), `telegram` (`--account` channel, `--channels a,b`), `kwai` (`--account` profile), `mastodon` / `lemmy` (`--instances a,b`), `hackernews`, `stackexchange` (`--sites stackoverflow,health,parenting`), `forums` (`--forums https://forum.example.com,...`), `web` (people's own accounts and pages with comment sections by default; `--all-pages` keeps reference pages too; `--site domain`, `--since d|w|m|y`, `--account <site url>` crawls a whole site), `news` (`--since`), `feeds "<feed or site url> ..."`, `reviews "<app name>" [--country br] [--lang pt]` (`--account <domain>` reads Trustpilot), `reclameaqui "<company>"`.
- `reddit "<term>" [--sub X] [--threads N]`, `reddit-archive <subreddit> [--term w] [--after YYYY-MM-DD] [--before YYYY-MM-DD] [--limit N]`, `reddit-thread <url> ...`
- `tiktok "<term>" [--tag] [--videos N] [--comments N] [--locale pt-BR]` or `tiktok --urls <url> ...`
- `instagram --search "<term>" | <handle> ... | --urls <post-url> ... [--posts N] [--comments N]`
- `login x` / `login instagram` : optional. Opens a visible browser window; the USER logs in once, by hand, with a secondary account, and closes it. Never type credentials for them. Only suggest it when the user needs X's full replies and search, or Instagram hashtag pages and replies.
- `read <url>` : any page as markdown through the stealth browser (exit 3 = still blocked).
- Every collecting command: `--out file.jsonl` (appends; what the file already has is not written again, so rerunning only adds new items), `--after` / `--before YYYY-MM-DD` (only items dated in the range, comments by their own date; use them when the user asks about a period, "lately" or "this year"), `--exclude "w1,w2"` (drops items and their threads that contain these words: use it for ambiguous terms, e.g. a brand that is also a common word), `--keep-authors` (default pseudonymizes usernames) or `--drop-authors`. Video sources take `--no-whisper`. Default output: `./social-listen-data/`. Reddit, TikTok and Instagram also take `--limit`.
- `export <file.jsonl>` : a CSV copy next to it, for a user who wants a spreadsheet.
- Exit status 1 means nothing was collected; stderr says why.

Run long collections in the background. `topic` over every source takes 10 to 40 minutes; progress goes to stderr, the final line says how many records went where. One source that fails is logged and the others go on.

## Choosing terms and sources

Search in the language of the people you want to hear, with the matching `--lang` (and `--locale pt-BR` for TikTok): Brazilians in Portuguese, with Reclame Aqui, Kwai and Brazilian forums. Pick subreddits and forums where the group actually posts (for women's voices: AskWomen, TwoXChromosomes, Menopause, Mumsnet). For a product, an app or a company, add `reviews` and `reclameaqui`. For developers, `hackernews`, `stackexchange` and Discourse forums. Several searches with synonyms beat one big one.

## The file

One JSON object per line, same fields on every source: `platform`, `type` (post/comment/video/article/review), `url`, `text`, `transcript` (videos, podcasts), `thread_title`, `thread_url`, `parent_id`, `author` (pseudonym `anon-…`; deleted accounts null; bots keep their name; @mentions in text are pseudonymized too), `id`, `lang` (two letters, from the source or detected from the text; null for very short texts), `created` (ISO UTC, or `YYYY-MM-DD` when only the day is known), `score` (upvotes, likes or stars), `replies`, `views`, `community` (subreddit, #tag, @profile, forum, app, company, site), `via` (how it was read), `query` (what it was collected for), `run`, `collected_at`, `extra`.

Next to it, `<file>.runs.json` logs every run: command, version, options, records per source, errors, and what was left out (duplicates, outside the dates, excluded words). Read it before analyzing: it tells which sources failed or came back thin.

## Analyzing

Read the file with a short Python script, never by pasting it whole. Count by platform and community first, drop empty texts, bots and near-duplicates (the same text posted twice), then read a sample of the most-liked items per platform before coding themes. Report what people say with short quotes, the share behind each theme and the n per platform. Quote without usernames, and paraphrase instead of quoting word for word when the community is small or the topic sensitive: an exact quote can be searched back to its author. Say what the sample cannot show: who did not post, platform bias, search ranking, sources that came back thin (from the runs log).

## Limits to tell the user

- Automated collection is against most platforms' terms of use and the browser is built to avoid bot detection; the user is responsible for the use. Fine for reading and research with quotes without usernames; do not republish people's posts or build a dataset for sale.
- Data about health, body or sexuality is sensitive personal data under GDPR and Brazil's LGPD: keep usernames pseudonymized and store the file privately.
- Without a login some sources are partial by design of the site: X (about 3 replies per post), Instagram (no replies), Facebook (Pages only, about 10 comments per post), Kwai (no comments). Web search engines throttle after many queries in a row; the tool falls back to the next engine.
- Reading with a logged-in account can get that account blocked: that is why a login is optional, by hand, with a secondary account, and the user's own decision.
