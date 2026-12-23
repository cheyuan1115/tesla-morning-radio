import datetime
import email.utils
import json
import os
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from config import (
    BASE_DIR,
    MAX_EPISODES_IN_FEED,
    OUTPUT_DIR,
    PODCAST_AUTHOR,
    PODCAST_BASE_URL,
    PODCAST_CATEGORY,
    PODCAST_COVER_URL,
    PODCAST_DESCRIPTION,
    PODCAST_EMAIL,
    PODCAST_LANGUAGE,
    PODCAST_SUBTITLE,
    PODCAST_TITLE,
)

ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"
ATOM_NS = "http://www.w3.org/2005/Atom"
PODCAST_NS = "https://podcastindex.org/namespace/1.0"
PODCAST_GUID_NS = uuid.UUID("ead4c236-bf58-58c6-a2c6-a6b28d128cb6")


def _wrap_op3_url(audio_url: str) -> str:
    """Wrap MP3 enclosure URL with free open-source OP3 analytics prefix (https://op3.dev)."""
    enabled = os.environ.get("PODCAST_OP3_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")
    if not enabled or "op3.dev/e/" in audio_url:
        return audio_url
    stripped = audio_url.replace("https://", "", 1).replace("http://", "", 1)
    return f"https://op3.dev/e/{stripped}"


def compute_podcast_guid(feed_url: str) -> str:
    """Podcasting 2.0 standard UUIDv5 show GUID derived from canonical feed URL without scheme/trailing slash."""
    norm = feed_url.strip().replace("https://", "", 1).replace("http://", "", 1).rstrip("/")
    return str(uuid.uuid5(PODCAST_GUID_NS, norm))


def ensure_cover_image(output_dir: Path = OUTPUT_DIR) -> Path:
    """Copy custom web/cover.jpg if available, else generate a clean 1400x1400 fallback."""
    cover_path = output_dir / "cover.jpg"
    custom_cover = BASE_DIR / "web" / "cover.jpg"
    if custom_cover.exists():
        shutil.copy2(custom_cover, cover_path)
        return cover_path
    if cover_path.exists():
        return cover_path

    # Clean dark-navy gradient square generated via ffmpeg (zero extra dependencies)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi",
            "-i", "color=c=#0f172a:s=1400x1400:d=1",
            "-vf",
            "drawbox=x=120:y=120:w=1160:h=1160:color=#38bdf8@0.25:t=8,"
            "drawbox=x=180:y=660:w=1040:h=8:color=#38bdf8@0.8:t=fill",
            "-frames:v", "1",
            str(cover_path),
        ],
        check=True,
    )
    return cover_path


def _format_duration(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def build_rss_feed(output_dir: Path = OUTPUT_DIR) -> Path:
    """Scan output_dir for episode metadata JSONs + MP3s and write Spotify-compliant feed.xml."""
    ensure_cover_image(output_dir)

    ET.register_namespace("itunes", ITUNES_NS)
    ET.register_namespace("atom", ATOM_NS)
    ET.register_namespace("podcast", PODCAST_NS)

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")

    feed_self_url = f"{PODCAST_BASE_URL}/feed.xml"
    ET.SubElement(channel, "title").text = PODCAST_TITLE
    ET.SubElement(channel, "link").text = f"{PODCAST_BASE_URL}/listen.html"
    ET.SubElement(channel, "language").text = PODCAST_LANGUAGE
    ET.SubElement(channel, "copyright").text = f"© {datetime.date.today().year} 早安咖啡聊世界"
    ET.SubElement(channel, "description").text = PODCAST_DESCRIPTION
    ET.SubElement(channel, f"{{{ITUNES_NS}}}subtitle").text = PODCAST_SUBTITLE
    ET.SubElement(channel, f"{{{ITUNES_NS}}}author").text = PODCAST_AUTHOR
    ET.SubElement(channel, f"{{{ITUNES_NS}}}type").text = "episodic"
    ET.SubElement(channel, f"{{{ITUNES_NS}}}explicit").text = "false"
    ET.SubElement(channel, f"{{{ITUNES_NS}}}image", {"href": PODCAST_COVER_URL})
    ET.SubElement(channel, f"{{{PODCAST_NS}}}guid").text = compute_podcast_guid(feed_self_url)
    support_url = os.environ.get("SUPPORT_URL", "https://buymeacoffee.com/EricChen1115").strip()
    if support_url:
        ET.SubElement(channel, f"{{{PODCAST_NS}}}funding", {"url": support_url}).text = "☕ 請 Peggy & Eric 喝杯早安咖啡"

    owner = ET.SubElement(channel, f"{{{ITUNES_NS}}}owner")
    ET.SubElement(owner, f"{{{ITUNES_NS}}}name").text = PODCAST_AUTHOR
    ET.SubElement(owner, f"{{{ITUNES_NS}}}email").text = PODCAST_EMAIL

    # Primary & secondary Apple Podcasts / KKBOX categories for higher discovery
    cat_news = ET.SubElement(channel, f"{{{ITUNES_NS}}}category", {"text": PODCAST_CATEGORY})
    if PODCAST_CATEGORY == "News":
        ET.SubElement(cat_news, f"{{{ITUNES_NS}}}category", {"text": "Daily News"})
    cat_biz = ET.SubElement(channel, f"{{{ITUNES_NS}}}category", {"text": "Business"})
    ET.SubElement(cat_biz, f"{{{ITUNES_NS}}}category", {"text": "Investing"})
    ET.SubElement(
        channel,
        f"{{{ATOM_NS}}}link",
        {
            "href": feed_self_url,
            "rel": "self",
            "type": "application/rss+xml",
        },
    )

    meta_files = sorted(output_dir.glob("*_meta.json"), reverse=True)[:MAX_EPISODES_IN_FEED]
    for meta_file in meta_files:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        mp3_name = meta["mp3_filename"]
        mp3_path = output_dir / mp3_name
        if not mp3_path.exists():
            continue

        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = f"[{meta['date']}] {meta['episode_title']}"
        ET.SubElement(item, "description").text = meta.get("episode_summary", PODCAST_DESCRIPTION)
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = meta.get("guid", mp3_name)

        pub_dt = datetime.datetime.fromisoformat(meta["published_iso"])
        ET.SubElement(item, "pubDate").text = email.utils.format_datetime(pub_dt)
        ver_tag = pub_dt.strftime("%Y%m%d%H%M")
        enclosure_url = _wrap_op3_url(f"{PODCAST_BASE_URL}/{mp3_name}?v={ver_tag}")

        ET.SubElement(
            item,
            "enclosure",
            {
                "url": enclosure_url,
                "length": str(mp3_path.stat().st_size),
                "type": "audio/mpeg",
            },
        )
        ET.SubElement(item, f"{{{ITUNES_NS}}}duration").text = _format_duration(
            meta.get("duration_seconds", 0)
        )
        ET.SubElement(item, f"{{{ITUNES_NS}}}episodeType").text = "full"
        ET.SubElement(item, f"{{{ITUNES_NS}}}explicit").text = "false"

    feed_path = output_dir / "feed.xml"
    tree = ET.ElementTree(rss)
    ET.indent(tree, space="  ")
    tree.write(feed_path, encoding="utf-8", xml_declaration=True)
    print(f"[rss] Updated {feed_path} with {len(meta_files)} episode(s).")
    return feed_path
