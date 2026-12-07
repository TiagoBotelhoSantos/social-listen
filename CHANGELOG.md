# Changelog

## 0.3.1 (2026-12-07)

- Web search puts people first: first-person phrasings in the query, reference and official sites left out, and only pages written in the first person or with a real comment section kept (`--all-pages` keeps everything).
- Forums: a board or front page found by search is followed to its threads instead of being read as one.
- Telegram: channels are also found through web search, so English and other languages Lyzem does not index work.
- Forums with an unfamiliar engine fall back to the article extractor.

## 0.3.0 (2026-12-07)

From three platforms to the whole public internet, still with no API keys and no login required.

- New sources: YouTube (search, channels, Shorts, transcripts, comments with replies), X (keyword discovery, profiles, posts with their visible replies; optional manual login for full replies and search), Threads, Facebook public Pages, Bluesky, Mastodon, Lemmy, Telegram public channels, Kwai, Hacker News, Stack Exchange, any forum (Discourse, Flarum, phpBB, XenForo, vBulletin, Invision, Mumsnet), Google Play and App Store reviews, Trustpilot, Reclame Aqui, web search with article text and blog comments, Google News and Bing News, RSS/Atom feeds and podcasts (transcribed).
- Instagram: comments and keyword search now work without a login.
- `topic` reads every source by default (`--platforms` narrows it, `--limit` and `--lang` apply to all); every source has its own command with `--urls` and, where it exists, `--account`.
- `login x` / `login instagram`: optional manual login in a visible window.

## 0.2.0 (2026-12-07)

First public release. (0.1.0 was a private preview; this version adds the changes below and the hardening from two independent reviews.)

- Reddit: real Reddit search through the Camoufox stealth browser, every comment still online from the Arctic Shift archive (browser fallback), subreddit history by date window.
- TikTok: videos from search and hashtag pages with caption, views, likes, shares, transcript (TikTok subtitles or local Whisper) and comments through the page's own signed API.
- Instagram: logged-out profile posts with caption, likes, comment count and Reel transcripts; one-time manual login for comments and hashtags (experimental).
- `topic` command that writes all three platforms into one JSONL file with the same fields; usernames pseudonymized by default with a per-install salted hash.
- `read` command for any page that blocks ordinary fetchers.
- Claude Code plugin with a skill that collects and analyzes from a plain-language question.
- `read` refuses local and private addresses; one failing platform or thread no longer ends a run; `--locale` for TikTok; output folder ignores itself in git.
