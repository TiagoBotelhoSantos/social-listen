<p align="center">
  <img src="assets/banner.svg" alt="social-listen: what people really say on Reddit, TikTok and Instagram, collected and analyzed by Claude Code. No API keys." width="100%">
</p>

<p align="center">
  <a href="https://github.com/TiagoBotelhoSantos/social-listen/actions/workflows/ci.yml"><img src="https://github.com/TiagoBotelhoSantos/social-listen/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-D97757.svg" alt="Claude Code plugin">
  <img src="https://img.shields.io/badge/API%20keys-none-success.svg" alt="No API keys">
  <a href="README.pt-BR.md"><img src="https://img.shields.io/badge/README-Portugu%C3%AAs%20%28Brasil%29-009C3B.svg" alt="README em português"></a>
</p>

<p align="center">
  <b>Ask Claude what people think. Get real posts, their comments and what is said in the videos, as a dataset you can check.</b>
</p>

---

Reddit's API now needs an approval that new apps rarely get, Instagram hides comments from logged-out visitors, and TikTok's Research API is open only to approved academics in a few regions. So when you ask an AI *"what are women saying about perimenopause?"*, it answers from blog posts and press releases instead of from the people themselves.

**social-listen** gives Claude Code back the conversation: Reddit threads with their comments, TikTok videos with their comments and transcripts, Instagram posts and Reels. It runs on your own computer, needs no account or API key for Reddit and TikTok, costs nothing, and saves everything as one JSONL file so every conclusion can be traced back to what someone actually wrote.

<p align="center">
  <img src="assets/demo.png" alt="Claude Code answering a question about perimenopause brain fog with counts and quotes collected by social-listen" width="92%">
</p>

## Quick start

**You need** [Claude Code](https://claude.com/claude-code), [uv](https://docs.astral.sh/uv/) (it also installs Python) and about 1 GB of disk. Tested on macOS; Linux should work.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then, in Claude Code:

```
/plugin marketplace add TiagoBotelhoSantos/social-listen
/plugin install social-listen@social-listen
```

Restart Claude Code and ask in plain language:

> What are women saying about perimenopause brain fog on Reddit and TikTok?

The first time, Claude installs the rest (Python packages and the Camoufox browser, about 700 MB, a few minutes) and tells you when it is ready. Data is saved to `social-listen-data/` in the folder where you started Claude Code.

**Optional: transcripts for videos without subtitles** (Instagram Reels and some TikToks), made on your machine with whisper.cpp. The model is a 1.6 GB download.

```bash
brew install ffmpeg whisper-cpp            # Linux: apt install ffmpeg, and build whisper.cpp from its README
mkdir -p ~/.social-listen/models
curl -L -o ~/.social-listen/models/ggml-large-v3-turbo.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
```

## What you can ask

| You ask Claude | What happens |
|---|---|
| *What do new mothers complain about on Reddit regarding going back to work?* | Searches Reddit, reads the comments of the top threads, groups the complaints with counts and quotes |
| *How are people reacting to [product] on TikTok?* | Reads the videos from the search and their comments, separates praise from complaints, quotes the transcripts |
| *Compare what r/AskWomen and r/AskMen say about dating apps this year* | Pulls each subreddit's history from the archive and compares themes side by side |
| *Read the last 12 posts of @brand on Instagram and summarize what the Reels say* | Reads captions, likes and comment counts, transcribes the Reels |
| *Build me a dataset of Brazilian TikTok comments about #menopausa* | Writes a JSONL file with one comment per line, usernames replaced by codes |

## What you get

Measured in December 2026 from a home connection, without logging in to anything:

| Platform | Discovery | Per item | Depth |
|---|---|---|---|
| **Reddit** | Reddit's own search, or a subreddit's history by date | Post, every comment still online, with score, date and reply tree | 53 of 53 comments of a thread in a test (the browser alone saw 48) |
| **TikTok** | Search or hashtag page | Caption, views, likes, shares, saves, duration, transcript, comments with likes | 321 comments read from one video |
| **Instagram** | Profile (logged out); hashtag (logged in) | Caption, likes, comment count, Reel transcript; comments when logged in (`--comments N`) | Latest 12 posts of a profile logged out |

Every record has the same fields, whatever the platform (illustrative example):

```json
{
  "platform": "tiktok",
  "type": "comment",
  "url": "https://www.tiktok.com/@example/video/7000000000000000001?comment=7000000000000000002",
  "text": "Nobody warned me it would feel like this",
  "thread_title": "Things nobody tells you about perimenopause",
  "thread_url": "https://www.tiktok.com/@example/video/7000000000000000001",
  "parent_id": "7000000000000000001",
  "author": "anon-3f9a1c0b7e",
  "created": "2026-05-14T18:02:11+00:00",
  "score": 274,
  "replies": 12,
  "views": null,
  "community": "#perimenopause",
  "via": "browser"
}
```

Every record also has `id`, `lang`, `transcript` (filled for videos), `extra` (shares, saves, duration) and `collected_at`.

**Usernames are pseudonymized by default.** The `author` field and any `@handle` inside a URL become a hash salted with a secret kept on your machine, so the same person gets the same code within your data (you can count distinct people) but the code cannot be reversed by hashing a list of usernames. Deleted accounts become `null`; bots such as AutoModerator keep their name. Not changed: the text (posts can mention names) and `community`, which holds the subreddit, hashtag or Instagram profile you asked for. Pass `--keep-authors` to keep usernames.

## How it works

```mermaid
flowchart LR
  Q["Your question<br/>in Claude Code"] --> S["social-listen skill"]
  S --> R["Reddit search<br/>(stealth browser)"] --> A["Arctic Shift archive<br/>comment trees"]
  S --> T["TikTok search and hashtag<br/>(stealth browser)"] --> TC["Page's own comment API<br/>+ subtitles"]
  S --> I["Instagram profile<br/>(stealth browser)"] --> Y["yt-dlp<br/>post data and Reels"]
  TC -. no subtitles .-> W["whisper.cpp<br/>on your machine"]
  Y --> W
  A --> F[("one JSONL file")]
  TC --> F
  Y --> F
  W --> F
  F --> C["Claude reads it,<br/>counts, quotes, concludes"]
```

- **[Camoufox](https://camoufox.com)** is a Firefox build made to avoid bot detection. Reddit's search blocks ordinary automated browsers; Camoufox gets through after opening a subreddit first.
- **[Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift)** is a public Reddit archive. It returns a thread's whole comment tree and any period of a subreddit's history.
- **TikTok's** comment button is covered by a pop-up in automated browsers, so the tool asks for the comments the way the page itself does, from inside the page.
- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** and **[whisper.cpp](https://github.com/ggml-org/whisper.cpp)** turn videos into text on your machine. No transcription service is used.

**What leaves your machine:** visits to Reddit, TikTok, Instagram and any page you `read` (as a browser would make); subreddit names, title keywords, dates and thread IDs to Arctic Shift; a public-IP lookup Camoufox uses to match the browser's time zone to your connection; and, on the first run only, downloads from PyPI, GitHub (the browser) and Hugging Face (the optional Whisper model). Collected data is written only to your disk.

## Commands

Claude runs these for you. To run them yourself, clone the repo and call `./scripts/social-listen` (or put `scripts/` on your `PATH`):

```bash
social-listen topic "perimenopause" --subreddits Menopause,AskWomen --tiktok-tag perimenopause --instagram some.profile
social-listen reddit "brain fog" --sub Perimenopause --threads 20
social-listen reddit-archive AskWomen --term dating --after 2026-01-01 --limit 300
social-listen reddit-thread https://www.reddit.com/r/Perimenopause/comments/1nw2kpy/
social-listen tiktok "perimenopause" --tag --videos 20 --comments 300 --locale en-US
social-listen tiktok --urls https://www.tiktok.com/@user/video/123
social-listen instagram natgeo nasa --posts 12
social-listen instagram --tag perimenopause --comments 100   # after instagram-login
social-listen instagram-login                  # one-time, by hand, secondary account
social-listen read https://example.com/page    # any page as markdown via the stealth browser
social-listen doctor                           # what is installed
```

Every collecting command takes `--out file.jsonl` (appends; default `./social-listen-data/<date>-<name>.jsonl`, a folder that ignores itself in git) and `--keep-authors`. `topic`, `tiktok` and `instagram` also take `--no-whisper`; `topic` and `tiktok` take `--locale` (default `en-US`, use `pt-BR` for Brazil). `social-listen <command> --help` lists everything.

### Instagram comments and hashtags

Instagram shows comments and hashtag pages only to logged-in accounts. Run `social-listen instagram-login`: a browser window opens, you log in by hand and close it. The session stays on your machine in `~/.social-listen/instagram-profile`, readable only by your user. Then add `--comments N` to `instagram` (it is 0 by default).

Use a **secondary account**. Automated reading can get an account blocked. This path is marked experimental: Instagram changes it often.

### Without Claude Code

The CLI works on its own, and any agent that can run shell commands (Codex, Cursor, Gemini CLI) can use it:

```bash
git clone https://github.com/TiagoBotelhoSantos/social-listen
social-listen/scripts/social-listen doctor     # first run installs, then lists what is ready
```

## Compared with the alternatives

| | Official APIs | Paid scraping APIs | social-listen |
|---|---|---|---|
| Reddit | Approval required since late 2025, rarely granted | Yes, per call | Yes, free |
| TikTok comments | Research API: approved academics in a few regions | Yes, per call | Yes, free |
| Instagram comments | Only your own account's posts | Yes, per call | With a secondary account |
| Video transcripts | No | Sometimes, extra cost | Yes, local |
| Where collected data goes | Platform | Vendor's servers | Your disk only |
| Scale | High | High | Research scale: hundreds to a few thousand items per run |

If you need millions of records a day or a service-level agreement, use a paid provider. If you want to understand what people say about something, this is enough and costs nothing.

## Responsible use

This tool reads public pages with a browser built to avoid bot detection. Automated collection is against the terms of use of Reddit, TikTok and Instagram, and the platforms can block your network or account. You are responsible for how you use it. Use it for reading, research and analysis:

- Keep usernames pseudonymized (the default). Quote without usernames, and paraphrase when a quote could be searched back to its author.
- Health, body, sexuality and similar topics are sensitive personal data under the GDPR and Brazil's LGPD. Store files privately and delete them when the project ends.
- Do not republish people's posts as a dataset, sell collected data, or use it to identify, profile or contact individuals.
- Keep volumes modest: research scale, not bulk harvesting. The tool loads pages at a person's pace and pauses between comment pages.
- If you are an academic researcher, check whether your project qualifies for the official programs ([Meta Content Library](https://transparency.meta.com/researchtools/meta-content-library), [TikTok Research API](https://developers.tiktok.com/products/research-api), [Reddit for Researchers](https://support.reddithelp.com/hc/articles/49381918834964-Reddit-for-Researchers-Program)) and follow your ethics board.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `blocked by network security` on Reddit | The tool warms up and retries by itself. If it persists, you are on a network Reddit distrusts (VPN, cloud server, some offices); try a home connection. |
| `arctic-shift ... Timeout. Maybe slow down a bit` | The archive is busy. The tool retries 3 times, then falls back to the browser (threads) or skips and reports the date window (history). For history runs lower `--window-days`, e.g. 7. |
| TikTok returns 0 videos | Try the hashtag (`--tag`) as well as the search, or another term. TikTok login is not supported. |
| Transcripts are empty | Run `social-listen doctor`; install ffmpeg, whisper.cpp and the model as in [Quick start](#quick-start). |
| Instagram says it needs a login | Expected for comments and hashtags. See [Instagram comments and hashtags](#instagram-comments-and-hashtags). |
| Anything else | Open an issue with the command and the stderr: [platform broke](https://github.com/TiagoBotelhoSantos/social-listen/issues/new?template=platform-broke.yml). |

## Limitations

- **Tested on macOS** (Apple Silicon). Linux should work but is not tested yet; Windows is not supported (the launcher is a bash script; WSL may work).
- Platforms change their pages. Expect occasional breakage; the docstring at the top of each module records what was measured and when, which makes fixes quick.
- Comments that were deleted or removed are not collected. When Reddit's archive is unavailable, the browser fallback reads about 90% of a thread.
- Camoufox is beta software with weekly releases. The version is pinned and updated after testing.
- Search results are what each platform chooses to show. They are not a random sample of what people think, and people who do not post are not there.

## Contributing

Fixes for broken platforms are the most welcome contribution. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, the live smoke check and the release steps.

## Acknowledgements

Built on [Camoufox](https://github.com/daijro/camoufox), [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [whisper.cpp](https://github.com/ggml-org/whisper.cpp) and [Playwright](https://playwright.dev). Arctic Shift is run by a volunteer: if you use it heavily, consider supporting it.

## License

[MIT](LICENSE). Not affiliated with, endorsed by or sponsored by Reddit, TikTok, Meta, Instagram or Anthropic. Names of platforms are used only to describe what the tool reads.
