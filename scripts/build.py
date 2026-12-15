#!/usr/bin/env python3
"""Generate site files from _template/mix.html + mixes.json.

Outputs:
  - mix-*.html (one page per mix)
  - the prerendered mix cards inside index.html's #mix-grid
  - the "Listen on" podcast platform links (index.html + every mix page) and
    the matching "sameAs" URLs in the PodcastSeries JSON-LD
  - the About section bio + links inside index.html
  - the footer "Connect" links (index.html + every mix page)
  - sitemap.xml
  - robots.txt
"""

import html
import json
import pathlib
import re
import urllib.parse

# Podcast platforms shown under "Listen on" on every page and emitted as
# "sameAs" in the PodcastSeries JSON-LD. Add a platform with one line:
# ("Label", "https://..."). Order here is display order. With an empty list
# the "Listen on" block and the JSON-LD "sameAs" are omitted entirely.
# Spotify was removed: Spotify rejects music-only (DJ mix) podcast shows.
PODCAST_LINKS: list[tuple[str, str]] = [
    # ("Apple Podcasts", "https://podcasts.apple.com/podcast/idXXXXXXXXXX"),
    # ("YouTube", "https://www.youtube.com/@waxhelsinki"),
]

# Home page "About" section: bio paragraph and the links shown under it.
# Links use the same ("Label", "https://...") shape and validation as
# PODCAST_LINKS. The bio is plain text (HTML-escaped on render).
ABOUT_BIO = (
    "Elmo Saukko is a Helsinki-based DJ whose groove-driven house and techno sets "
    "have lit up clubs like Ääniwalli and Kaiku, as well as Flow Festival "
    "afterparties. Known for his seamless flow and his ability to read the crowd, "
    "he brings warmth and energy to the underground dance floor. He has shared the "
    "decks with Raresh, Praslea, Mathias Tanzmann, Robert Dietz, DVS1 and Charles "
    "Webster, among others, and played in Stockholm, Tallinn, Berlin and Barcelona."
)
ABOUT_LINKS: list[tuple[str, str]] = [
    ("Listen on Mixcloud", "https://www.mixcloud.com/stelmo/"),
]

# Footer "Connect" links on the home page and every mix page, in display order.
# https:// links open in a new tab (target="_blank" rel="noopener noreferrer");
# mailto: links open in place.
CONNECT_LINKS: list[tuple[str, str]] = [
    ("Facebook", "https://www.facebook.com/waxhelsinki"),
    ("Bandcamp", "https://elmosaukko.bandcamp.com"),
    ("Resident Advisor", "https://ra.co/dj/elmo"),
    ("SoundCloud", "https://soundcloud.com/elmo"),
    ("Spotify", "https://open.spotify.com/playlist/1P2W1EB123Cu40eadH1QQc"),
    ("Mixcloud", "https://www.mixcloud.com/stelmo/"),
    ("EMAIL", "mailto:dekadem@gmail.com"),
]

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROOT_RESOLVED = ROOT.resolve()
TEMPLATE_PATH = ROOT / "_template" / "mix.html"
DATA_PATH = ROOT / "mixes.json"
INDEX_PATH = ROOT / "index.html"
SITEMAP_PATH = ROOT / "sitemap.xml"
ROBOTS_PATH = ROOT / "robots.txt"
CARDS_START_MARKER = "<!-- MIX-CARDS-START -->"
CARDS_END_MARKER = "<!-- MIX-CARDS-END -->"
PODCAST_LINKS_START_MARKER = "<!-- PODCAST-LINKS-START -->"
PODCAST_LINKS_END_MARKER = "<!-- PODCAST-LINKS-END -->"
ABOUT_START_MARKER = "<!-- ABOUT-START -->"
ABOUT_END_MARKER = "<!-- ABOUT-END -->"
CONNECT_LINKS_START_MARKER = "<!-- CONNECT-LINKS-START -->"
CONNECT_LINKS_END_MARKER = "<!-- CONNECT-LINKS-END -->"
JSON_LD_SCRIPT_RE = re.compile(
    r'(<script type="application/ld\+json">\n)(.*?)(\n\s*</script>)', re.DOTALL
)
TEMPLATE_PLACEHOLDER_RE = re.compile(r"\{\{(\w+)\}\}")
MIX_ID_RE = re.compile(r"^mix-\d+$")
HTTP_URL_RE = re.compile(r"^https?://", re.IGNORECASE)
SITE_ORIGIN = "https://waxhelsinki.pages.dev"
PODCAST_SERIES_ID = f"{SITE_ORIGIN}/#podcast"
DEFAULT_ART_SRC = "./cover.jpg"
DEFAULT_ART_WIDTH = "3000"
DEFAULT_ART_HEIGHT = "3000"
DEFAULT_ART_SRCSET = (
    "./cover-300x300.jpg 300w, "
    "./cover-800x800.jpg 800w, "
    "./cover-1600x1600.jpg 1600w, "
    "./cover-3000x3000.jpg 3000w"
)
DEFAULT_ART_SIZES = "(max-width: 520px) 100vw, min(920px, calc(100vw - 40px))"
# Must stay in sync with COVER_ART in app.js (grid card markup).
GRID_COVER_SRC = "./cover-1600x1600.jpg"
GRID_COVER_SIZES = (
    "(max-width: 480px) 100vw, (max-width: 820px) calc(50vw - 48px), "
    "(max-width: 1180px) calc(33.33vw - 48px), 360px"
)
# Characters left untouched by JavaScript's encodeURI().
ENCODE_URI_SAFE = ";,/?:@&=+$-_.!~*'()#"
ROBOTS_TXT = f"User-agent: *\nAllow: /\n\nSitemap: {SITE_ORIGIN}/sitemap.xml\n"


def infer_audio_type(audio_url: str) -> str:
    lowered = audio_url.lower()
    if lowered.endswith(".m4a"):
        return "audio/mp4"
    return "audio/mpeg"


def to_public_url(value: str) -> str:
    value = value.strip()
    if HTTP_URL_RE.match(value):
        return value
    if value.startswith("./"):
        value = value[2:]
    elif value.startswith("/"):
        value = value[1:]
    return f"{SITE_ORIGIN}/{value}"


def encode_uri(value: str) -> str:
    """Python equivalent of JavaScript's encodeURI()."""
    return urllib.parse.quote(value, safe=ENCODE_URI_SAFE)


def sanitize_url(value: str) -> str:
    """Mirror of sanitizeUrl() in app.js."""
    url = value.strip()
    if not url:
        return ""
    if HTTP_URL_RE.match(url):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return ""
        return encode_uri(url)
    if url.startswith("./") or url.startswith("/"):
        return encode_uri(url)
    return ""


def absolute_media_url(value: str) -> str:
    """Absolute, percent-encoded URL for structured data (keeps existing %XX escapes)."""
    return urllib.parse.quote(to_public_url(value), safe=ENCODE_URI_SAFE + "%[]")


def duration_to_iso8601(value: str) -> str | None:
    """Convert "h:mm:ss" / "m:ss" to an ISO 8601 duration (e.g. PT2H15M2S)."""
    parts = value.strip().split(":")
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        return None
    numbers = [int(part) for part in parts]
    if len(numbers) == 2:
        numbers.insert(0, 0)
    hours, minutes, seconds = numbers
    if seconds >= 60 or (len(parts) == 3 and minutes >= 60):
        return None
    total = hours * 3600 + minutes * 60 + seconds
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    result = "PT"
    if hours:
        result += f"{hours}H"
    if minutes:
        result += f"{minutes}M"
    if seconds or result == "PT":
        result += f"{seconds}S"
    return result


def json_ld_script_body(data) -> str:
    """Serialize JSON-LD so it cannot break out of a <script> element."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    return (
        text.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def validated_links(
    entries: list[tuple[str, str]], name: str, allow_mailto: bool = False
) -> list[tuple[str, str]]:
    """(label, url) entries, checked: non-empty label, absolute https URL
    (or mailto: when allow_mailto), no duplicates."""
    seen: set[str] = set()
    links: list[tuple[str, str]] = []
    for entry in entries:
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise ValueError(f"{name} entry must be a (label, url) tuple: {entry!r}")
        label, url = (str(part).strip() for part in entry)
        parsed = urllib.parse.urlsplit(url)
        if not label:
            raise ValueError(f"{name} entry has an empty label: {entry!r}")
        is_mailto = allow_mailto and parsed.scheme == "mailto" and bool(parsed.path)
        if not is_mailto and (parsed.scheme != "https" or not parsed.netloc):
            allowed = "an absolute https:// or mailto: URL" if allow_mailto else "an absolute https:// URL"
            raise ValueError(f"{name} URL must be {allowed}: {url!r}")
        if url in seen:
            raise ValueError(f"Duplicate {name} URL: {url!r}")
        seen.add(url)
        links.append((label, url))
    return links


def validated_podcast_links() -> list[tuple[str, str]]:
    return validated_links(PODCAST_LINKS, "PODCAST_LINKS")


def external_link_anchors(links: list[tuple[str, str]], indent: str) -> str:
    return "".join(
        f'\n{indent}<a class="feed-link" href="{html.escape(url)}" '
        f'target="_blank" rel="noopener noreferrer">{html.escape(label)}</a>'
        for label, url in links
    )


def podcast_links_html(indent: str) -> str:
    """The "Listen on" block (empty string when there are no platforms)."""
    links = validated_podcast_links()
    if not links:
        return ""
    anchors = external_link_anchors(links, indent + "    ")
    return (
        f'\n{indent}<div class="listen-on">'
        f'\n{indent}  <div class="label">Listen on</div>'
        f'\n{indent}  <div class="footer-links">{anchors}'
        f"\n{indent}  </div>"
        f"\n{indent}</div>"
    )


def about_html(indent: str) -> str:
    """The About section body: bio paragraph plus its links (if any)."""
    bio = ABOUT_BIO.strip()
    if not bio:
        raise ValueError("ABOUT_BIO must not be empty")
    body = f'\n{indent}<p class="about-bio">{html.escape(bio)}</p>'
    links = validated_links(ABOUT_LINKS, "ABOUT_LINKS")
    if links:
        body += (
            f'\n{indent}<div class="footer-links about-links">'
            f"{external_link_anchors(links, indent + '  ')}"
            f"\n{indent}</div>"
        )
    return body


def connect_links_html(indent: str) -> str:
    """Footer "Connect" anchors (one per line, each prefixed by a newline + indent)."""
    anchors = []
    for label, url in validated_links(CONNECT_LINKS, "CONNECT_LINKS", allow_mailto=True):
        attrs = "" if url.startswith("mailto:") else ' target="_blank" rel="noopener noreferrer"'
        anchors.append(
            f'\n{indent}<a class="feed-link" href="{html.escape(url)}"{attrs}>{html.escape(label)}</a>'
        )
    return "".join(anchors)


def podcast_same_as() -> list[str]:
    return [url for _, url in validated_podcast_links()]


def mix_canonical_url(mix_id: str) -> str:
    return f"{SITE_ORIGIN}/{mix_id}"


def mix_json_ld(mix: dict, mix_id: str, audio_type: str, image_url: str) -> str:
    canonical = mix_canonical_url(mix_id)
    data = {
        "@context": "https://schema.org",
        "@type": "MusicRecording",
        "@id": f"{canonical}#recording",
        "name": mix["title"],
        "description": mix["description"],
        "url": canonical,
        "image": image_url,
    }
    iso_duration = duration_to_iso8601(mix["duration"])
    if iso_duration:
        data["duration"] = iso_duration
    audio = {
        "@type": "AudioObject",
        "contentUrl": absolute_media_url(mix["audioUrl"]),
        "encodingFormat": audio_type,
    }
    if iso_duration:
        audio["duration"] = iso_duration
    data["audio"] = audio
    series = {
        "@type": "PodcastSeries",
        "@id": PODCAST_SERIES_ID,
        "name": "WAX HELSINKI",
        "url": f"{SITE_ORIGIN}/",
    }
    same_as = podcast_same_as()
    if same_as:
        series["sameAs"] = same_as
    data["isPartOf"] = series
    return json_ld_script_body(data)


def render_template(template: str, replacements: dict[str, str], raw_keys: set[str]) -> str:
    """Single-pass placeholder substitution so values are never re-expanded."""

    def substitute(match: re.Match) -> str:
        key = match.group(1)
        if key not in replacements:
            raise KeyError(f"Template placeholder '{{{{{key}}}}}' has no value")
        value = replacements[key]
        return value if key in raw_keys else html.escape(value)

    return TEMPLATE_PLACEHOLDER_RE.sub(substitute, template)


def mix_card_html(mix: dict, mix_id: str, fetch_priority: str) -> str:
    """Server-side twin of mixCardHtml() in app.js."""
    # Clean, root-relative URL: Cloudflare Pages 308-redirects /mix-NNN.html -> /mix-NNN.
    href = f"/{urllib.parse.quote(mix_id, safe='')}"
    title = html.escape(mix["title"])
    duration = html.escape(mix["duration"])
    description = html.escape(mix["description"])
    art_alt = html.escape(mix["artAlt"])
    fp = f' fetchpriority="{fetch_priority}"'
    if mix["artUrl"] == DEFAULT_ART_SRC:
        img = (
            f'<img src="{GRID_COVER_SRC}" srcset="{DEFAULT_ART_SRCSET}" '
            f'sizes="{GRID_COVER_SIZES}" alt="{art_alt}" width="1600" height="1600"{fp} />'
        )
    else:
        img = f'<img src="{html.escape(sanitize_url(mix["artUrl"]))}" alt="{art_alt}"{fp} />'
    return f"""
        <article class="mix-card">
          <a href="{href}" class="mix-card-link">
            <div class="mix-art">
              {img}
            </div>
          </a>
          <div class="mix-meta">
            <h3><a href="{href}" class="mix-card-link">{title}</a></h3>
            <span class="mix-duration">{duration}</span>
          </div>
          <p class="mix-desc">{description}</p>
          <button class="play-mix-btn" type="button" data-play-mix-id="{html.escape(mix_id)}" aria-label="Play {title}">
            ▶ Play
          </button>
          <a class="feed-link" href="{href}">Open mix page</a>
        </article>"""


def replace_between_markers(text: str, start_marker: str, end_marker: str, content: str, closing_indent: str) -> str:
    start = text.find(start_marker)
    end = text.find(end_marker)
    if start < 0 or end < 0 or end < start:
        raise ValueError(f"{INDEX_PATH.name} is missing {start_marker} / {end_marker} markers")
    if text.count(start_marker) != 1 or text.count(end_marker) != 1:
        raise ValueError(f"{INDEX_PATH.name} must contain exactly one {start_marker} / {end_marker} pair")
    return text[: start + len(start_marker)] + content + "\n" + closing_indent + text[end:]


def update_index_json_ld(index_html: str) -> str:
    """Set (or remove, if PODCAST_LINKS is empty) sameAs on the homepage PodcastSeries node."""
    matches = list(JSON_LD_SCRIPT_RE.finditer(index_html))
    if len(matches) != 1:
        raise ValueError(f"{INDEX_PATH.name} must contain exactly one JSON-LD <script>")
    match = matches[0]
    data = json.loads(match.group(2))
    nodes = data.get("@graph", [data]) if isinstance(data, dict) else []
    series = [n for n in nodes if isinstance(n, dict) and n.get("@id") == PODCAST_SERIES_ID]
    if len(series) != 1 or series[0].get("@type") != "PodcastSeries":
        raise ValueError(f"{INDEX_PATH.name} JSON-LD must contain one PodcastSeries node '{PODCAST_SERIES_ID}'")
    node = series[0]
    node.pop("sameAs", None)
    same_as = podcast_same_as()
    if same_as:
        node["sameAs"] = same_as
    return (
        index_html[: match.start()]
        + match.group(1)
        + json_ld_script_body(data)
        + match.group(3)
        + index_html[match.end():]
    )


def write_index(mixes: list[dict]) -> None:
    index_html = INDEX_PATH.read_text(encoding="utf-8")
    cards = "".join(
        mix_card_html(mix, mix["id"].strip(), "high" if i == 0 else "low")
        for i, mix in enumerate(mixes)
    )
    updated = replace_between_markers(index_html, CARDS_START_MARKER, CARDS_END_MARKER, cards, " " * 8)
    updated = replace_between_markers(
        updated,
        PODCAST_LINKS_START_MARKER,
        PODCAST_LINKS_END_MARKER,
        podcast_links_html(" " * 6),
        " " * 6,
    )
    updated = replace_between_markers(updated, ABOUT_START_MARKER, ABOUT_END_MARKER, about_html(" " * 6), " " * 6)
    updated = replace_between_markers(
        updated, CONNECT_LINKS_START_MARKER, CONNECT_LINKS_END_MARKER, connect_links_html(" " * 8), " " * 8
    )
    updated = update_index_json_ld(updated)
    INDEX_PATH.write_text(updated, encoding="utf-8")


def write_sitemap(mixes: list[dict]) -> None:
    urls = [f"{SITE_ORIGIN}/"] + [mix_canonical_url(mix["id"].strip()) for mix in mixes]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for url in urls:
        lines.append(f"  <url><loc>{html.escape(url, quote=False)}</loc></url>")
    lines.append("</urlset>")
    SITEMAP_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_robots() -> None:
    ROBOTS_PATH.write_text(ROBOTS_TXT, encoding="utf-8")


def normalize_dimension(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if not text.isdigit():
        return None
    if int(text) <= 0:
        return None
    return text


def probe_local_image_size(art_src: str) -> tuple[str, str] | None:
    # Keep the build dependency-free: if dimensions are not explicitly provided
    # in mixes.json, the caller falls back to DEFAULT_ART_WIDTH/HEIGHT.
    _ = art_src
    return None


def build():
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    mixes = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    output_dir = ROOT.resolve()

    required_keys = ("id", "title", "duration", "description", "audioUrl", "artUrl", "artAlt")
    expected_filenames: set[str] = set()
    for index, mix in enumerate(mixes):
        if not isinstance(mix, dict):
            raise ValueError(f"Mix at index {index} must be an object")
        for key in required_keys:
            if key not in mix:
                raise KeyError(f"Mix at index {index} is missing required key '{key}'")
            if not isinstance(mix[key], str) or not mix[key].strip():
                raise ValueError(f"Mix at index {index} has invalid value for '{key}'")

        mix_id = mix["id"].strip()
        if not MIX_ID_RE.fullmatch(mix_id):
            raise ValueError(f"Mix at index {index} has invalid id '{mix_id}'")
        if f"{mix_id}.html" in expected_filenames:
            raise ValueError(f"Duplicate mix id '{mix_id}' in {DATA_PATH.name}")
        expected_filenames.add(f"{mix_id}.html")

        audio_type = mix.get("audioType")
        if not isinstance(audio_type, str) or not audio_type.strip():
            audio_type = infer_audio_type(mix["audioUrl"])

        art_src = mix["artUrl"].strip()
        art_width = normalize_dimension(mix.get("artWidth"))
        art_height = normalize_dimension(mix.get("artHeight"))
        if not art_width or not art_height:
            probed = probe_local_image_size(art_src)
            if probed:
                art_width, art_height = probed
        if not art_width:
            art_width = DEFAULT_ART_WIDTH
        if not art_height:
            art_height = DEFAULT_ART_HEIGHT
        if art_src == DEFAULT_ART_SRC:
            art_srcset = DEFAULT_ART_SRCSET
            art_sizes = DEFAULT_ART_SIZES
        else:
            art_srcset = art_src
            art_sizes = "100vw"

        og_image = to_public_url(art_src)
        replacements = {
            "id": mix_id,
            "title": mix["title"],
            "duration": mix["duration"],
            "description": mix["description"],
            "artSrc": art_src,
            "artSrcset": art_srcset,
            "artSizes": art_sizes,
            "artAlt": mix["artAlt"],
            "artWidth": art_width,
            "artHeight": art_height,
            "canonicalUrl": mix_canonical_url(mix_id),
            "ogImage": og_image,
            "ogImageWidth": art_width,
            "ogImageHeight": art_height,
            "twitterImage": og_image,
            "audioUrl": mix["audioUrl"],
            "audioType": audio_type,
            "jsonLd": mix_json_ld(mix, mix_id, audio_type, absolute_media_url(art_src)),
            "podcastLinks": podcast_links_html(" " * 6),
            "connectLinks": connect_links_html(" " * 8),
        }
        rendered = render_template(template, replacements, raw_keys={"jsonLd", "podcastLinks", "connectLinks"})

        out_path = (output_dir / f"{mix_id}.html").resolve()
        if ROOT_RESOLVED not in out_path.parents:
            raise ValueError(f"Refusing to write outside project root for mix id '{mix_id}'")
        out_path.write_text(rendered, encoding="utf-8")

    for existing_mix_page in output_dir.glob("mix-*.html"):
        if existing_mix_page.name not in expected_filenames:
            existing_mix_page.unlink()

    write_index(mixes)
    write_sitemap(mixes)
    write_robots()

    print(f"Built {len(mixes)} mix pages from {TEMPLATE_PATH.name}")
    print(f"Prerendered {len(mixes)} mix cards into {INDEX_PATH.name}")
    print(f"Rendered {len(validated_podcast_links())} podcast platform link(s) (Listen on + JSON-LD sameAs)")
    print(f"Rendered About section into {INDEX_PATH.name} ({len(ABOUT_LINKS)} link(s))")
    print(f"Rendered {len(CONNECT_LINKS)} footer Connect link(s) into {INDEX_PATH.name} + mix pages")
    print(f"Wrote {SITEMAP_PATH.name} ({len(mixes) + 1} URLs) and {ROBOTS_PATH.name}")


if __name__ == "__main__":
    build()
