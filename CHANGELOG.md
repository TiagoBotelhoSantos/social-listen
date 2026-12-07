# Changelog

## 0.1.0 (2026-12-07)

First public release.

- Reddit: real Reddit search through the Camoufox stealth browser, every comment still online from the Arctic Shift archive (browser fallback), subreddit history by date window.
- TikTok: videos from search and hashtag pages with caption, views, likes, shares, transcript (TikTok subtitles or local Whisper) and comments through the page's own signed API.
- Instagram: logged-out profile posts with caption, likes, comment count and Reel transcripts; one-time manual login for comments and hashtags (experimental).
- `topic` command that writes all three platforms into one JSONL file with the same fields; usernames pseudonymized by default with a per-install salted hash.
- `read` command for any page that blocks ordinary fetchers.
- Claude Code plugin with a skill that collects and analyzes from a plain-language question.
