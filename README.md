# wax helsinki podcast

Live URLs:

- Site: `https://waxhelsinki.pages.dev`
- Feed: `https://waxhelsinki.pages.dev/feed.xml`

## Project structure

```text
mixes.json              Single source of truth for all mix data
index.html              Home page (content between MIX-CARDS, PODCAST-LINKS, ABOUT and CONNECT-LINKS markers is generated)
404.html                Not-found page (real 404 status on Cloudflare Pages)
styles.css              All CSS (shared by index + mix pages)
app.js                  Client logic (player, rendering, SPA routing)
_template/mix.html      Template for generated mix detail pages
scripts/
  build.py              Generates mix-*.html, index.html cards + podcast links + About section, footer Connect links, sitemap.xml, robots.txt
  publish_episode.py    Adds new mix to mixes.json + feed.xml
mix-*.html              Generated (do not edit directly)
sitemap.xml, robots.txt Generated (do not edit directly)
feed.xml                Podcast RSS feed
deploy.sh               Build + deploy to Cloudflare Pages
publish_episode.sh      Upload audio, update data, build, deploy
```

## URLs

Internal links always use clean, root-relative URLs (`/`, `/mix-028`). Cloudflare Pages serves `mix-028.html` at `/mix-028` and 308-redirects `/mix-028.html` -> `/mix-028` and `/index.html` -> `/`, so never link to the `.html` forms. `app.js` still accepts the legacy `.html` paths when parsing routes.

## Add a new episode (one command)

```bash
./publish_episode.sh <mp3-file> "<episode-title>" "<episode-description>"
```

Example:

```bash
./publish_episode.sh 3.mp3 "Mix 003" "Third wax helsinki mix."
```

What this does automatically:

1. Uploads the MP3 to R2 bucket `waxhelsinki-audio`
2. Adds a new entry to `mixes.json`
3. Adds a new episode item to `feed.xml`
4. Generates all `mix-*.html` pages, the home page mix cards, `sitemap.xml` and `robots.txt`
5. Deploys updated site/feed to Cloudflare Pages

## Local dev server

```bash
python3 scripts/build.py && npx wrangler@4.83.0 pages dev
```

This serves the site at `http://localhost:8788`. Edits to `app.js`, `styles.css`, and `index.html` are live on refresh.

The home page mix cards are server-rendered into `index.html` by `scripts/build.py` (so crawlers see every mix); `app.js` keeps them as-is when they match `mixes.json` and re-renders them otherwise. Re-run `python3 scripts/build.py` after changing `mixes.json` or `_template/mix.html` to regenerate `mix-*.html`, the home page cards, `sitemap.xml` and `robots.txt`.

## Podcast platform links ("Listen on")

The "Listen on" links (in the "Podcast feed" strip on the home page and every mix page) and the `sameAs` URLs of the `PodcastSeries` JSON-LD are all generated from one list, `PODCAST_LINKS` at the top of `scripts/build.py`:

```python
PODCAST_LINKS: list[tuple[str, str]] = [
    # ("Apple Podcasts", "https://podcasts.apple.com/podcast/idXXXXXXXXXX"),
    # ("YouTube", "https://www.youtube.com/@waxhelsinki"),
]
```

To add a platform, add (or uncomment) one `("Label", "https://...")` line, then run `python3 scripts/build.py` (or `./deploy.sh`). URLs must be absolute `https://` URLs; list order is display order. In `index.html` the block lives between `<!-- PODCAST-LINKS-START -->` / `<!-- PODCAST-LINKS-END -->` (generated, do not edit by hand); mix pages get it via the `{{podcastLinks}}` placeholder in `_template/mix.html`. With an empty list the block and `sameAs` are omitted.

The list is currently empty (no platform links are shown). Spotify was removed because it rejects music-only shows. This is unrelated to the Spotify playlist link in the "Connect" footer, which stays.

## Deploy (manual)

```bash
./deploy.sh
```

This runs `scripts/build.py` to regenerate mix pages, home page cards, sitemap and robots.txt, then deploys to Cloudflare Pages.

## Regenerate mix pages only

```bash
python3 scripts/build.py
```

Run this after editing `mixes.json` or `_template/mix.html`.

## Requirements

- Wrangler auth is already active (`npx wrangler@4.83.0 whoami`)
- R2 bucket exists and is public: `waxhelsinki-audio`
- `ffprobe`, `python3`, and `xmllint` installed
