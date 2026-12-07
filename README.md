<p align="center">
  <img src="assets/banner.svg" alt="social-listen: what people really say on 20+ social networks, forums, review sites and the web, for any AI agent. No API keys." width="100%">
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

Reddit's API now needs an approval that new apps rarely get, X charges for search, Instagram and Facebook hide most of what people write from logged-out visitors, and TikTok's Research API is open only to approved academics in a few regions. So when you ask an AI *"what are women saying about perimenopause?"*, it answers from blog posts and press releases instead of from the people themselves.

**social-listen** gives your AI agent back the conversation, from **22 sources** in one command. It ships as a Claude Code plugin, and the same command line works with any agent that can run shell commands, such as Codex, Cursor or Gemini CLI ([how](#without-claude-code)), or on its own:

| Social and video | Communities and Q&A | Reviews and complaints | Web |
|---|---|---|---|
| Reddit · TikTok · YouTube · X · Instagram · Threads · Facebook Pages · Bluesky · Mastodon · Telegram · Kwai | Lemmy · Hacker News · Stack Exchange · any forum (Discourse, phpBB, XenForo, vBulletin, Invision, Flarum, Mumsnet) | Google Play · App Store · Trustpilot · Reclame Aqui | Web search with article text and blog comments · News (Google News and Bing News) · RSS, blogs and podcasts |

It runs on your own computer, needs **no account and no API key** for any of them, costs nothing, transcribes videos and podcasts locally, and saves everything as one JSONL file with the same fields everywhere, so every conclusion can be traced back to what someone actually wrote.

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

> What are women saying about perimenopause brain fog? Look everywhere.

The first time, Claude installs the rest (Python packages and the Camoufox browser, about 700 MB, a few minutes) and tells you when it is ready. A question that reads every source takes 10 to 40 minutes; name a few sources ("on Reddit and YouTube") for an answer in a few minutes. Data is saved to `social-listen-data/` in the folder where you started Claude Code.

**Optional: transcripts for videos without subtitles and for podcasts** (Instagram Reels, Kwai, some TikToks and YouTube videos), made on your machine with whisper.cpp. The model is a 1.6 GB download.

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
| *What do users hate about [app]? Check the store reviews and Reclame Aqui* | Reads Google Play and App Store reviews with developer replies, and the complaints with the company's answers |
| *What is X saying about the launch, and what do developers say on Hacker News?* | Finds posts on X through web search, reads them with their visible replies, and the HN threads with full comment trees |
| *Summarize what YouTube creators and their audiences say about creatine for women* | Reads the videos' transcripts and their comments with replies |
| *Compare what r/AskWomen and r/AskMen say about dating apps this year* | Pulls each subreddit's history from the archive and compares themes side by side |
| *Read the last 12 posts of @brand on Instagram and summarize what the Reels say* | Reads captions, likes and comment counts, transcribes the Reels |
| *Build me a dataset of what Brazilians say about #menopausa, everywhere* | Runs `topic` in Portuguese over every source and writes one JSONL file, usernames replaced by codes |

## What you get

Measured on 7 December 2026 from a home connection, without logging in to anything. Counts are from single live runs, to show depth, not limits.

| Source | Discovery | Per item | Measured |
|---|---|---|---|
| **Reddit** | Reddit's own search, or a subreddit's history by date | Post, every comment still online, with score, date and reply tree | 53 of 53 comments of a thread |
| **TikTok** | Search or hashtag page | Caption, views, likes, shares, transcript, comments with likes | 321 comments from one video |
| **YouTube** | Search, channel, Shorts | Title, description, views, likes, full transcript (captions or Whisper), comments with replies | 3 videos: 300 comments, transcripts up to 11k words |
| **X** | Web search for posts, a profile's timeline, post URLs | Post, likes, reposts, quotes, views, the author's thread, visible replies | 252 posts found for one term; about 3 replies per post without a login |
| **Instagram** | Web search for posts, a profile's latest posts | Caption, likes, Reel transcript, top-level comments | 187 of 311 comments of a post (replies need a login) |
| **Threads** | Web search, profile | Post with the replies the page ships | 8 of 8 replies on small threads, 20 to 49 on big ones |
| **Facebook** | Public Pages (by name or web search) | Latest posts with their first comments | 11 posts and 105 comments from one Page |
| **Bluesky** | Full search (top or latest, by language) | Post with reply tree, likes, reposts, quotes | 727 records for one term, 448 of them replies |
| **Mastodon** | Hashtag timelines on 11 instances | Post with its replies | 150 posts and 71 replies |
| **Lemmy** | Search on 6 instances | Post with every comment | 60 posts and 938 comments |
| **Telegram** | Public channels found by keyword (Lyzem index, then web search) | Matching posts with views and reactions; comments where enabled | 60 posts and 65 comments in Portuguese; 10 posts in English |
| **Kwai** | The site's own search | Caption, likes, views, comment count, spoken text | 150 videos for one term; comments need a login |
| **Hacker News** | Algolia search | Story with the full comment tree | 3 stories, 600 comments |
| **Stack Exchange** | Any of its 180 sites | Question, answers and comments | 36 records from two sites |
| **Forums** | Web search for threads, or inside given forums; board pages are followed to their threads | Every post of a thread, across pages | "perimenopause": 6 threads, 115 replies; Discourse, Flarum, phpBB, XenForo, Invision and Mumsnet read live |
| **App stores** | App name, package or store URL | Review, stars, date, helpful votes, developer reply | 300 reviews per store for one app |
| **Trustpilot** | Company domain | Review, stars, date | 60 reviews of one company |
| **Reclame Aqui** | Company name | Complaint, the company's reply, the customer's rating | 20 complaints with 21 replies |
| **Web** | DuckDuckGo, Startpage, Google (fallback chain), by language, site or date; people's own accounts first | Article text, author, date, and the blog's comments | "perimenopause": 5 personal stories in 6 pages, instead of clinic pages; `--all-pages` keeps everything |
| **News** | Google News and Bing News | Full article text | 16 articles |
| **RSS, blogs, podcasts** | Any feed or site URL (feed autodiscovery), or a whole site by sitemap | Full text; podcast episodes transcribed | A 20-minute episode: 1,930 words |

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

Every record also has `id`, `lang` (two letters: from the source, or detected from the text when the detector is sure, marked `extra.lang_detected`; very short texts stay `null`), `transcript` (filled for videos and podcasts), `extra` (shares, saves, duration, helpful votes), `query` (the term or account it was collected for), `run` and `collected_at`. `platform` is the source's command name, except `forum`, `googleplay`, `appstore` and `trustpilot`; `type` is `post`, `comment`, `video`, `article` or `review`; `score` is upvotes, likes or stars. `created` is ISO-8601 in UTC, or just the day (`2026-11-08`) when the source shows no time; dates written for people ("Yesterday 16:33", "há 2 dias") are converted, and the original is kept in `extra.created_as_shown`.

**One file, many runs.** `--out` appends, and an item the file already has (same platform, type and id) is not written again, so a rerun only adds what is new. Each run is logged next to the file, in `<file>.runs.json`: the command, the tool version, the options, how many records each source gave or why it failed, and what was left out. That log is what a methods section needs, and it shows which sources came back thin. To cover synonyms or spellings, run each term into the same file: overlaps are kept once, and each record's `query` says which term found it.

**Usernames are pseudonymized by default.** The `author` field, any username inside a URL or an id (`@handle`, Bluesky handles and DIDs, Mastodon and X profile paths), `@mentions` and `u/names` inside the text, and channel names in `extra` become a hash salted with a secret kept on your machine, so the same person gets the same code within your data (you can count distinct people) but the code cannot be reversed by hashing a list of usernames. A mention of what you searched for stays readable (`@nubank` in a search for Nubank). Deleted accounts become `null`; bots such as AutoModerator keep their name. E-mail addresses are removed from all text, and CPFs and phone numbers from complaints and reviews. Not changed: names people write without an @, and `community`, which holds the subreddit, hashtag, profile, forum, app or company you asked for. A link with a pseudonymized username in it no longer opens; pass `--keep-authors` to keep usernames and working links, or `--drop-authors` to keep no author at all.

## How it works

```mermaid
flowchart LR
  Q["Your question<br/>in Claude Code"] --> S["social-listen skill"]
  S --> B["Stealth browser<br/>Reddit, TikTok, X, Instagram,<br/>Threads, Facebook, Kwai, forums"]
  S --> P["Public endpoints<br/>Bluesky, Mastodon, Lemmy, Telegram,<br/>HN, Stack Exchange, stores, Reclame Aqui"]
  S --> V["yt-dlp<br/>YouTube, Instagram Reels"]
  S --> WEB["Web and news search<br/>RSS, blogs, podcasts"]
  B --> F[("one JSONL file")]
  P --> F
  V --> W["whisper.cpp<br/>on your machine"] --> F
  WEB --> F
  F --> C["Claude reads it,<br/>counts, quotes, concludes"]
```

- **[Camoufox](https://camoufox.com)** is a Firefox build made to avoid bot detection. It reads sites that block ordinary automated browsers, and asks for data the way each page itself does (TikTok comments, X conversations, Instagram's logged-out comment query).
- **Public endpoints** that need no key: Bluesky's AppView, Mastodon and Lemmy APIs, Telegram's channel preview, the Algolia Hacker News API, the Stack Exchange API, the stores' review feeds, and Reclame Aqui's own site API.
- **[Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift)** is a public Reddit archive. It returns a thread's whole comment tree and any period of a subreddit's history.
- **Web search without keys** goes through DuckDuckGo first and falls back to Startpage and Google in the browser. It is also how X, Instagram, Threads, Facebook and forum threads are found without a login.
- **[trafilatura](https://github.com/adbar/trafilatura)** extracts the text and comments of any article; **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** and **[whisper.cpp](https://github.com/ggml-org/whisper.cpp)** turn videos and podcasts into text on your machine. No transcription service is used.

**What leaves your machine:** visits to the sites you collect from and any page you `read` (as a browser would make); your search terms to the search engines and sources you choose; subreddit names, title keywords, dates and thread IDs to Arctic Shift; a public-IP lookup Camoufox uses to match the browser's time zone to your connection; and, on the first run only, downloads from PyPI, GitHub (the browser) and Hugging Face (the optional Whisper model). Collected data is written only to your disk.

## Commands

Claude runs these for you. To run them yourself, clone the repo and call `./scripts/social-listen` (or put `scripts/` on your `PATH`):

```bash
social-listen topic "perimenopause"                       # every source, one file
social-listen topic "menopausa" --lang pt --locale pt-BR  # in Portuguese
social-listen topic "perimenopause" --platforms reddit,youtube,x,forums --limit 20
social-listen reddit "brain fog" --sub Perimenopause --threads 20
social-listen reddit-archive AskWomen --term dating --after 2026-01-01 --limit 300
social-listen tiktok "perimenopause" --tag --videos 20 --comments 300
social-listen youtube "perimenopause brain fog" --limit 5 --comments 300
social-listen youtube --account @somechannel --shorts
social-listen x "claude code" --limit 30
social-listen x --account NASA
social-listen instagram --search "menopausa" --posts 10 --comments 100
social-listen threads "perimenopause"
social-listen facebook --account natgeo
social-listen bluesky "perimenopause" --sort latest --limit 200
social-listen mastodon "menopause" --instances mastodon.social,bolha.us
social-listen lemmy "menopause"
social-listen telegram "menopausa"
social-listen kwai "menopausa"
social-listen hackernews "claude code"
social-listen stackexchange "menopause" --sites health,parenting
social-listen forums "perimenopause brain fog"
social-listen forums "uv lock" --forums https://discuss.python.org
social-listen reviews "nubank" --country br --lang pt
social-listen reviews --account amazon.com                # Trustpilot
social-listen reclameaqui "nubank"
social-listen web "perimenopause brain fog" --since m
social-listen topic "apple vision pro" --after 2026-11-01 --exclude "fruit,recipe"
social-listen web --account https://someblog.com          # a whole blog
social-listen news "menopausa" --lang pt
social-listen feeds https://someblog.com https://feeds.npr.org/510289/podcast.xml
social-listen read https://example.com/page               # any page as markdown via the stealth browser
social-listen export social-listen-data/*.jsonl          # CSV copies for spreadsheets
social-listen doctor                                      # what is installed
```

Every source command takes a search term, `--urls <url> ...` for specific items, and (where it exists) `--account <name>`, plus `--limit`, `--comments` and `--lang` (Reddit, TikTok and Instagram have their own shapes, shown above; `--limit` works on them too).

Every collecting command also takes:

| Option | What it does |
|---|---|
| `--out file.jsonl` | The file to append to. Default `./social-listen-data/<date>-<time>-<command>-<term>.jsonl`, in a folder that ignores itself in git. Checked before collecting starts. |
| `--after` / `--before YYYY-MM-DD` | Only items dated in that range, comments by their own date; undated items are kept and counted. Web and news searches also ask the engine for the matching window. |
| `--exclude "word,word"` | Leaves out items whose text or thread title has one of these words, with the rest of that thread: for names that mean several things. |
| `--keep-authors` / `--drop-authors` | Real usernames, or no author at all, instead of pseudonyms. |

Video sources take `--no-whisper`. A command that collects nothing exits with status 1 and says why on stderr. `social-listen export <file.jsonl>` writes a CSV copy (UTF-8, opens in Excel and Google Sheets). `social-listen <command> --help` lists everything.

### Optional login (X and Instagram)

Everything above works logged out. Two sites hide part of the conversation from logged-out visitors: X shows about 3 replies per post and has no logged-out search, and Instagram shows top-level comments but not their replies, nor hashtag pages. If you need those, run `social-listen login x` or `social-listen login instagram`: a browser window opens, you log in by hand and close it. The session stays on your machine in `~/.social-listen/`, readable only by your user, and the same commands then read the full replies (and, for X, its own search).

Use a **secondary account**: automated reading can get an account blocked. This path is experimental: it was built without a logged-in test run, and these sites change it often.

### Without Claude Code

The CLI works on its own, and any agent that can run shell commands (Codex, Cursor, Gemini CLI) can use it:

```bash
git clone https://github.com/TiagoBotelhoSantos/social-listen
social-listen/scripts/social-listen doctor     # first run installs, then lists what is ready
```

Point the agent at [`skills/social-listen/SKILL.md`](skills/social-listen/SKILL.md) (as a skill where the agent supports them, or from its `AGENTS.md` / `GEMINI.md`): it says which command to run for each question and how to analyze the file. The collection itself uses no AI; the analysis is done by whichever model reads the file.

## Compared with the alternatives

| | Official APIs | Paid scraping APIs | social-listen |
|---|---|---|---|
| Reddit | Approval required since late 2025, rarely granted | Yes, per call | Yes, free |
| TikTok comments | Research API: approved academics in a few regions | Yes, per call | Yes, free |
| X posts and search | Paid tiers | Yes, per call | Yes, free (replies partial without a login) |
| Instagram comments | Only your own account's posts | Yes, per call | Yes, top-level, free |
| YouTube comments and transcripts | Comments with a key and quota; no transcripts | Yes, per call | Yes, free, transcripts local |
| Forums, reviews, Reclame Aqui, news, blogs | Mostly none | Some | Yes, free |
| Video and podcast transcripts | No | Sometimes, extra cost | Yes, local |
| Where collected data goes | Platform | Vendor's servers | Your disk only |
| Scale | High | High | Research scale: hundreds to a few thousand items per run |

If you need millions of records a day or a service-level agreement, use a paid provider. If you want to understand what people say about something, this is enough and costs nothing.

## Responsible use

This tool reads public pages with a browser built to avoid bot detection. Automated collection is against the terms of use of most of these sites, and they can block your network or account. You are responsible for how you use it. Use it for reading, research and analysis:

- Keep usernames pseudonymized (the default). Quote without usernames, and paraphrase when a quote could be searched back to its author, above all from small communities and sensitive topics.
- Health, body, sexuality and similar topics are sensitive personal data under the GDPR and Brazil's LGPD. Store files privately and delete them when the project ends.
- Do not republish people's posts as a dataset, sell collected data, or use it to identify, profile or contact individuals.
- Keep volumes modest: research scale, not bulk harvesting. The tool loads pages at a person's pace and pauses between comment pages. It does not consult robots.txt, which is written for crawlers that follow links across a site; it reads the pages a search or a person pointed to.
- If you are an academic researcher, check whether your project qualifies for the official programs ([Meta Content Library](https://transparency.meta.com/researchtools/meta-content-library), [TikTok Research API](https://developers.tiktok.com/products/research-api), [Reddit for Researchers](https://support.reddithelp.com/hc/articles/49381918834964-Reddit-for-Researchers-Program)) and follow your ethics board.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `blocked by network security` on Reddit | The tool warms up and retries by itself. If it persists, you are on a network Reddit distrusts (VPN, cloud server, some offices); try a home connection. |
| `arctic-shift ... Timeout. Maybe slow down a bit` | The archive is busy. The tool retries 3 times, then falls back to the browser (threads) or skips and reports the date window (history). For history runs lower `--window-days`, e.g. 7. |
| TikTok returns 0 videos | Try the hashtag (`--tag`) as well as the search, or another term. TikTok login is not supported. |
| X, Instagram, Threads, Facebook or forums find nothing | They are found through web search, and search engines throttle after many queries in a row. Wait a few minutes, or pass `--urls` / `--account` directly. |
| YouTube asks to "sign in to confirm you're not a bot" | Not seen in testing. If it happens, add `--cookies-from-browser firefox` (your browser's YouTube session), or wait. |
| Transcripts are empty | Run `social-listen doctor`; install ffmpeg, whisper.cpp and the model as in [Quick start](#quick-start). |
| Fewer replies than the post shows on X or Instagram | Expected without a login. See [Optional login](#optional-login-x-and-instagram). |
| Anything else | Open an issue with the command and the stderr: [platform broke](https://github.com/TiagoBotelhoSantos/social-listen/issues/new?template=platform-broke.yml). |

## Limitations

- **Tested on macOS** (Apple Silicon). Linux should work but is not tested yet; Windows is not supported (the launcher is a bash script; WSL may work).
- Platforms change their pages. Expect occasional breakage; the docstring at the top of each module records what was measured and when, which makes fixes quick.
- Comments that were deleted or removed are not collected. When Reddit's archive is unavailable, the browser fallback reads about 90% of a thread.
- Without a login: X gives about 3 replies per post, Instagram no comment replies, Facebook only public Pages with their first comments, Kwai no comments. Facebook groups and Instagram stories are out of reach.
- Discovery through web search finds what search engines index, which skews to older and popular posts on X, Instagram, Threads and Facebook.
- Camoufox is beta software with weekly releases. The version is pinned and updated after testing.
- Search results are what each platform chooses to show. They are not a random sample of what people think, and people who do not post are not there.

## Contributing

Fixes for broken platforms are the most welcome contribution. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, the live smoke check and the release steps.

## Acknowledgements

Built on [Camoufox](https://github.com/daijro/camoufox), [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [Playwright](https://playwright.dev), [trafilatura](https://github.com/adbar/trafilatura), [feedparser](https://github.com/kurtmckee/feedparser), [curl_cffi](https://github.com/lexiforest/curl_cffi), [google-play-scraper](https://github.com/JoMingyu/google-play-scraper), and the public APIs of Bluesky, Mastodon, Lemmy, Hacker News (Algolia) and Stack Exchange. Arctic Shift is run by a volunteer: if you use it heavily, consider supporting it.

## License

[MIT](LICENSE). Not affiliated with, endorsed by or sponsored by any of the sites it reads (including Reddit, TikTok, Google, YouTube, X, Meta, Instagram, Threads, Facebook, Bluesky, Telegram, Kwai, Apple, Trustpilot or Reclame Aqui) or by Anthropic. Names of platforms are used only to describe what the tool reads.
