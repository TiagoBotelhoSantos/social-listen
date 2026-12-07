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

Run it as a Bash call of its own, with no pipes, `&&` or redirections around it: that exact form is pre-approved, so the user is not asked each time. Use `--out <file>` to choose the file, and analyze in a separate call.

The first run installs itself (Python packages and a ~700 MB stealth browser, a few minutes). Before the first collection, tell the user, run `doctor` in the background (it triggers the install) and wait for it to finish; then collect. `doctor` also shows what is ready.

## What works (measured December 2026, no login)

| Platform | What comes back |
|---|---|
| Reddit | Real Reddit search, then each thread with every comment still online (Arctic Shift archive; browser fallback reads ~90%). Past periods of a subreddit from the archive. |
| TikTok | Videos from a search or hashtag: caption, views, likes, shares, the spoken text (TikTok's subtitles, else local Whisper) and hundreds of comments per video. |
| Instagram | A profile's latest posts: caption, likes, comment count, and the spoken text of Reels (Whisper). Comments and hashtags need a one-time login (below). |

## Commands

- `topic "<term>" [--subreddits a,b] [--tiktok-tag x] [--instagram handle1,handle2] [--threads 10] [--videos 10] [--comments 200] [--locale pt-BR]` : everything about one topic in one file. Start here.
- `reddit "<term>" [--sub X] [--threads N]`
- `reddit-archive <subreddit> [--term word-in-title] [--after YYYY-MM-DD] [--before YYYY-MM-DD] [--limit N] [--window-days 30]` : history; default last 365 days.
- `reddit-thread <url> ...`
- `tiktok "<term>" [--tag] [--videos N] [--comments N] [--locale pt-BR]` or `tiktok --urls <url> ...`
- `instagram <handle> ... [--posts N] [--comments N]`, `instagram --urls <post-url> ...`, `instagram --tag <tag> --comments N` (comments and tags need the login; `--comments` is 0 by default)
- `instagram-login` : opens a visible browser window; the USER logs in once, by hand, with a secondary account, and closes it. Never type credentials for them.
- `read <url>` : any page as markdown through the stealth browser (exit 3 = still blocked).
- Every collecting command: `--out file.jsonl` (appends), `--keep-authors` (default pseudonymizes usernames). `topic`, `tiktok`, `instagram` also take `--no-whisper`. Default output: `./social-listen-data/`.

Run long collections in the background; each video with Whisper takes 10 to 60 s, each Reddit thread a few seconds. Progress goes to stderr, the final line says how many records went where.

## Choosing terms

Search in the language of the people you want to hear, and pass the matching `--locale` for TikTok (e.g. Portuguese terms and `--locale pt-BR` for Brazilians). Pick subreddits where the group you want to hear actually posts (for women's voices, for example: AskWomen, TwoXChromosomes, AskWomenOver30; topic subreddits such as Menopause; country subreddits such as brasil or desabafos). On TikTok try both the search (`tiktok "termo"`) and the hashtag (`--tag`). Instagram has no search logged out: ask the user for profiles, or find them in what TikTok and Reddit mention.

## The file

One JSON object per line, same fields on every platform: `platform` (reddit/tiktok/instagram), `type` (post/comment/video), `url`, `text`, `transcript` (videos), `thread_title`, `thread_url`, `parent_id`, `author` (pseudonym `anon-…`; deleted accounts null; bots keep their name), `id`, `lang`, `created` (ISO UTC), `score` (upvotes/likes), `replies`, `views`, `community` (subreddit, #tag, @profile), `via`, `extra`.

## Analyzing

Read the file with a short Python script, never by pasting it whole. Count by platform and community first, drop empty texts and bots (`author` AutoModerator), then read a sample of the most-liked comments before coding themes. Report what people say with short quotes, the share of comments behind each theme and the n. Quote without usernames. Say what the sample cannot show: who did not post, platform bias, search ranking.

## Limits to tell the user

- Automated collection is against the platforms' terms of use and the browser is built to avoid bot detection; the user is responsible for the use. Fine for reading and research with quotes without usernames; do not republish people's posts or build a dataset for sale.
- Data about health, body or sexuality is sensitive personal data under GDPR and Brazil's LGPD: keep usernames pseudonymized and store the file privately.
- Reddit sometimes blocks a search ("blocked by network security"); the tool warms up and retries. Arctic Shift is a volunteer archive that times out when busy; the tool retries 3 times, then falls back to the browser for threads, or skips the date window for history (lower `--window-days`).
- Instagram reading with a logged-in account can get that account blocked. That is why the login is a secondary account and the user's own decision.
