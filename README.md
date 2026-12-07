# social-listen

Read what people say on **Reddit, TikTok and Instagram** (posts, comments and the spoken text of videos) without API keys, as one JSONL file that Claude can analyze. Built for qualitative research: the voice of a group on a topic.

It's a Claude Code plugin (a skill plus a small CLI). You ask Claude something like *"what are Brazilian women saying about menopause on Reddit and TikTok?"* and it collects and analyzes the data.

## Install (Claude Code)

```
/plugin marketplace add TiagoBotelhoSantos/social-listen
/plugin install social-listen@social-listen
```

Requirements: macOS or Linux, [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`). The first run installs the rest by itself: Python packages and the Camoufox stealth browser (~700 MB, a few minutes).

Optional, for video transcripts when the platform has none (Instagram Reels, some TikToks):

```
brew install ffmpeg whisper-cpp
mkdir -p ~/.social-listen/models
curl -L -o ~/.social-listen/models/ggml-large-v3-turbo.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
```

Updates: `/plugin marketplace update social-listen`, then `/plugin update social-listen@social-listen`. Or turn on auto-update for this marketplace in `/plugin` → Marketplaces.

Without Claude Code: clone the repo and run `scripts/social-listen`.

## What it gets (measured December 2026, no login)

| Platform | How | What comes back |
|---|---|---|
| Reddit | Reddit's own search in a stealth browser; each thread from the [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift) archive (all comments), browser as fallback | Posts and every comment, with score, date and reply tree. Past periods of a subreddit. |
| TikTok | Search and hashtag pages in the stealth browser; comments through TikTok's own comment API called from inside the page | Caption, views, likes, shares, transcript (TikTok subtitles or local Whisper), hundreds of comments per video |
| Instagram | Profile pages in the stealth browser, post data from yt-dlp or the page, Reels transcribed by Whisper | Caption, likes, comment count, Reel transcript. **Comments and hashtags need a login** (`instagram-login`, a secondary account) |

## Commands

```
social-listen topic "menopausa" --subreddits 30mais,desabafos --tiktok-tag menopausa --instagram some.profile
social-listen reddit "menopause" --sub AskWomen --threads 20
social-listen reddit-archive TwoXChromosomes --term menopause --after 2025-01-01 --limit 300
social-listen tiktok "menopausa" --tag --videos 20 --comments 300
social-listen instagram natgeo --posts 12
social-listen instagram-login          # one time, by hand, secondary account
social-listen read <url>               # any page as markdown through the stealth browser
social-listen doctor                   # what is installed
```

Output goes to `./social-listen-data/<date>-<name>.jsonl` (or `--out`). Each line: `platform`, `type` (post/comment/video), `url`, `text`, `transcript`, `thread_title`, `thread_url`, `parent_id`, `author` (hashed unless `--keep-authors`), `created`, `score`, `replies`, `views`, `community`, `via`.

## Why these pieces

- **Reddit's API** no longer grants new apps (Responsible Builder Policy, Nov 2025) and its `.json`/RSS endpoints answer 403/404 logged out. Reddit's search in a normal headless browser is blocked; [Camoufox](https://camoufox.com) passes after visiting a subreddit first.
- **Arctic Shift** gives the whole comment tree (53 of 53 in a test where the browser saw 48) and history, but times out when busy; the tool retries and queries in date windows.
- **TikTok's** comment button is covered by a consent modal for automated browsers, but the page's own signed fetch works.
- **Instagram** gives logged-out visitors only the profile grid, captions and counts; everything else answers "Unauthorized logged out query".

## Responsible use

This reads public pages the way a visitor's browser does, which is outside the platforms' terms of use. Use it for reading and research: keep authors hashed (the default), quote without usernames, store files privately, and do not republish posts or sell datasets. Health, body and sexuality data is sensitive personal data under GDPR and LGPD. Logging in with an account to read automatically can get that account blocked: use a secondary one.

Camoufox is beta software with weekly releases; platforms change their pages. When something breaks, run `doctor`, then open an issue with the command and its stderr.

## License

MIT
