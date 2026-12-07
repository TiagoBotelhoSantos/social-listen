---
name: social-listen
description: Collect what real people say on Reddit, TikTok and Instagram (posts, comments, video transcripts) into one JSONL file, without API keys, then analyze it. Use when the user wants opinions, complaints, language, pains or "the voice" of a group on a topic from social media, asks to search or read Reddit, TikTok or Instagram, says Claude "can't access" these sites, or pastes a link from them. Also reads any page that blocks normal fetchers.
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/social-listen" *)
---

# social-listen

One command collects; you analyze the file. Run the tool as:

```
"${CLAUDE_PLUGIN_ROOT}/scripts/social-listen" <command> ...
```

The first run installs itself (Python packages and a ~700 MB stealth browser, a few minutes). Tell the user that before the first run. `doctor` shows what is ready.

## What works (measured December 2026, no login)

| Platform | What comes back |
|---|---|
| Reddit | Real Reddit search, then each thread with all its comments (Arctic Shift archive; browser fallback). Past periods of a subreddit from the archive. |
| TikTok | Videos from a search or hashtag: caption, views, likes, shares, the spoken text (TikTok's subtitles, else local Whisper) and hundreds of comments per video. |
| Instagram | A profile's latest posts: caption, likes, comment count, and the spoken text of Reels (Whisper). Comments and hashtags need a one-time login (below). |

## Commands

- `topic "<term>" [--subreddits a,b] [--tiktok-tag x] [--instagram handle1,handle2] [--threads 10] [--videos 10] [--comments 200]` : everything about one topic in one file. Start here.
- `reddit "<term>" [--sub X] [--threads N]`
- `reddit-archive <subreddit> [--term word-in-title] [--after YYYY-MM-DD] [--before YYYY-MM-DD] [--limit N]` : history; default last 365 days.
- `reddit-thread <url> ...`
- `tiktok "<term>" [--tag] [--videos N] [--comments N]` or `tiktok --urls <url> ...`
- `instagram <handle> ... [--posts N]`, `instagram --urls <post-url> ...`, `instagram --tag <tag> --comments N` (logged in)
- `instagram-login` : opens a visible browser window; the USER logs in once, by hand, with a secondary account, and closes it. Never type credentials for them.
- `read <url>` : any page as markdown through the stealth browser (exit 3 = still blocked).
- Common flags: `--out file.jsonl` (appends), `--keep-authors` (default hashes usernames), `--no-whisper`.

Run long collections in the background; each video with Whisper takes 10 to 60 s, each Reddit thread a few seconds. Progress goes to stderr, the final line says how many records went where.

## Choosing terms

Search in the language of the people you want to hear: Portuguese terms for Brazilians ("menopausa", "calorão"), English for r/AskWomen. Good women-centred subreddits: AskWomen, TwoXChromosomes, AskWomenOver30, Menopause, and in Brazil 30mais, desabafos, brasil, AMABRASIL, relacionamentos. On TikTok try both the search (`tiktok "termo"`) and the hashtag (`--tag`). Instagram has no search logged out: ask the user for profiles, or find them in what TikTok and Reddit mention.

## The file

One JSON object per line, same fields on every platform: `platform` (reddit/tiktok/instagram), `type` (post/comment/video), `url`, `text`, `transcript` (videos), `thread_title`, `thread_url`, `parent_id`, `author` (hashed), `created` (ISO UTC), `score` (upvotes/likes), `replies`, `views`, `community` (subreddit, #tag, @profile), `via`, `extra`.

## Analyzing

Read the file with a short Python script, never by pasting it whole. Count by platform and community first, drop empty and bot texts (AutoModerator), then read a sample of the most-liked comments before coding themes. Report what people say with short quotes, the share of comments behind each theme and the n. Quote without usernames. Say what the sample cannot show: who did not post, platform bias, search ranking.

## Limits to tell the user

- Collecting this way is outside the platforms' terms of use. Fine for reading and research with anonymized quotes; do not republish people's posts or build a dataset for sale.
- Data about health, body or sexuality is sensitive personal data under GDPR and Brazil's LGPD: keep authors hashed and store the file privately.
- Reddit sometimes blocks a search ("blocked by network security"); the tool warms up and retries. Arctic Shift is a volunteer archive that times out when busy; the tool retries and narrows dates.
- Instagram reading with a logged-in account can get that account blocked. That is why the login is a secondary account and the user's own decision.
