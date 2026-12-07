# Contributing

Thanks for helping. The most valuable contribution is keeping the collectors working: platforms change their pages often, and a fix that lands within days keeps everyone's research running.

## Set up

```bash
git clone https://github.com/TiagoBotelhoSantos/social-listen
cd social-listen/tool
uv sync                      # runtime + dev dependencies
uv run python -m camoufox fetch
uv run pytest -q             # offline tests
uv run ruff check . && uv run ruff format --check .
```

Run your working copy with `../scripts/social-listen <command>`. It uses its own environment in `~/.social-listen/venv`.

## Where things live

| Path | What |
|---|---|
| `skills/social-listen/SKILL.md` | What Claude reads: when to use the tool, which command, how to analyze |
| `scripts/social-listen` | Launcher: installs on first run, then runs the CLI |
| `tool/social_listen/cli.py` | Commands and options; `SOURCES` registers every source that has the common shape |
| `tool/social_listen/common.py` | Record schema, JSONL writer (pseudonyms, dates, duplicates, filters, run log), stealth browser |
| `tool/social_listen/<source>.py` | One module per source, each with `collect(w, query, limit, comments, **options)` and `collect_urls(w, urls, comments)`: `reddit`, `tiktok`, `youtube`, `x`, `instagram`, `threads`, `facebook`, `bluesky`, `mastodon`, `lemmy`, `telegram`, `kwai`, `hackernews`, `stackexchange`, `forums`, `reviews`, `reclameaqui`, `web`, `news`, `feeds` |
| `tool/social_listen/meta_public.py` | What Instagram, Threads and Facebook share: logged-out page data |
| `tool/social_listen/transcribe.py` | yt-dlp + ffmpeg + whisper.cpp |
| `tool/social_listen/read.py` | Any page as markdown through the browser |
| `tool/tests/` | Offline tests (no network) |

Each module's docstring records what was measured on the live platform and when. Update it when you learn something new: that history is how the next person knows why the code does what it does.

## When a platform breaks

1. Reproduce with a small run, for example `scripts/social-listen tiktok "test" --videos 1 --comments 20`, and keep the stderr.
2. Find what changed: open the page in the stealth browser (`scripts/social-listen read <url>`) or in a normal browser's dev tools.
3. Fix it in the module, add an offline test if the fix involves parsing, and update the module docstring with the date and what you measured.
4. Before the PR, run a live smoke check on every platform you touched:

```bash
scripts/social-listen reddit "menopause" --threads 2 --out /tmp/r.jsonl
scripts/social-listen tiktok "menopause" --tag --videos 2 --comments 40 --out /tmp/t.jsonl
scripts/social-listen instagram natgeo --posts 2 --out /tmp/i.jsonl
scripts/social-listen youtube "menopause" --limit 2 --comments 20 --out /tmp/y.jsonl   # same shape for every other source
```

Paste the final summary lines (record counts) in the PR description. CI cannot run these: datacenter IPs are blocked by the platforms.

## Releases

A release changes the version in **both** `.claude-plugin/plugin.json` and `tool/pyproject.toml` (CI checks they match), adds a `CHANGELOG.md` entry and tags `vX.Y.Z`. Claude Code only offers an update to users when the version string changes.

## Scope

In scope: reading public content for research and analysis, better coverage of the sources already here, more sources with the same record shape, better analysis guidance in the skill.

Out of scope: posting, liking, following or messaging; collecting private or login-only content beyond the one account the user logs in with; mass harvesting; anything aimed at identifying, tracking or contacting individuals.

## Code style

Python 3.11+, ruff for lint and format (line length 130). Comments explain why, not what. Keep dependencies few.
