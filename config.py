import os
from pathlib import Path
from typing import Any, Dict

import yaml
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

OUTPUT_DIR = BASE_DIR / "output"
ASSETS_DIR = BASE_DIR / "assets"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

SETTINGS_PATH = BASE_DIR / "settings.yaml"


def load_settings() -> Dict[str, Any]:
    if SETTINGS_PATH.exists():
        return yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8")) or {}
    return {}


SETTINGS = load_settings()

# API Keys
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

# Models
SCRIPT_MODEL = os.environ.get("SCRIPT_MODEL", "gemini-2.5-flash")
TTS_MODEL = os.environ.get("TTS_MODEL", "gemini-2.5-flash-preview-tts")

# Episode target duration (minutes)
EPISODE_MINUTES = int(SETTINGS.get("episode_minutes", 30))

# Host voices & names
_hosts = SETTINGS.get("hosts", {})
HOST_A_NAME = os.environ.get("HOST_A_NAME") or _hosts.get("host_a", {}).get("name", "小安")
HOST_B_NAME = os.environ.get("HOST_B_NAME") or _hosts.get("host_b", {}).get("name", "阿凱")
HOST_A_VOICE = os.environ.get("HOST_A_VOICE") or _hosts.get("host_a", {}).get("voice", "Kore")
HOST_B_VOICE = os.environ.get("HOST_B_VOICE") or _hosts.get("host_b", {}).get("voice", "Puck")

# Editorial customization from settings.yaml
WATCHLIST = SETTINGS.get("watchlist", [])
EXTRA_TOPICS = SETTINGS.get("extra_topics", []) or []
EXCLUDE_TOPICS = SETTINGS.get("exclude_topics", []) or []
USER_BANNED_WORDS = SETTINGS.get("banned_words", []) or []
SEGMENTS_CONFIG = SETTINGS.get("segments", {})

# Podcast Metadata (for Spotify for Creators / RSS)
_pod = SETTINGS.get("podcast", {})
PODCAST_TITLE = os.environ.get("PODCAST_TITLE") or _pod.get("title", "早安國際財經科技｜晨間對談")
PODCAST_SUBTITLE = f"喝杯咖啡、聊世界｜每天 {EPISODE_MINUTES} 分鐘國際財經與地緣對談"
PODCAST_DESCRIPTION = _pod.get(
    "description",
    "像邊喝咖啡、邊聊世界一樣輕鬆有深度的每日國際新聞與財經對談頻道。兩位主持人以自然台灣口語一來一往，聚焦 Financial Times、WSJ、CNBC、NYT、BBC 與 Nikkei Asia 頭條，拆解全球財經市場、科技巨頭動態、國際地緣大局與亞洲供應鏈。",
)
PODCAST_AUTHOR = os.environ.get("PODCAST_AUTHOR") or _pod.get("author", "晨間新聞實驗室")
PODCAST_EMAIL = os.environ.get("PODCAST_EMAIL", "podcast@example.com")
PODCAST_LANGUAGE = "zh-tw"
PODCAST_CATEGORY = "News"
PODCAST_BASE_URL = os.environ.get("PODCAST_BASE_URL", "https://example.com/podcast").rstrip("/")
PODCAST_COVER_URL = os.environ.get("PODCAST_COVER_URL", f"{PODCAST_BASE_URL}/cover.jpg?v=2")
MAX_EPISODES_IN_FEED = 14

# Curated RSS Feeds by Category (loaded from settings.yaml)
_raw_feeds = SETTINGS.get("rss_feeds", {})
RSS_FEEDS = {
    cat: [(entry["name"], entry["url"]) for entry in entries]
    for cat, entries in _raw_feeds.items()
}

# Weekend edition: discuss essays and commentary instead of the news cycle.
#
# Every source here was probed for full-text fetchability on 2026-12-05, because
# the whole fact-checking design depends on having the actual text to quote from.
# The newspaper opinion pages people would reach for first are unusable: NYT
# Opinion and The Economist returned 0 bodies out of 3. Think tanks were worse --
# Brookings, PIIE, CSIS, VoxEU, Bruegel and the IMF blog all 403 or 404 at their
# advertised feeds, even over a 14-day window. What is left all returns full text.
#
# The counts are bodies fetched out of articles tried.
_DEFAULT_ESSAY_FEEDS = {
    "essay_finance": [
        {"name": "Project Syndicate", "url": "https://www.project-syndicate.org/rss"},          # 2/3
        {"name": "Foreign Affairs", "url": "https://www.foreignaffairs.com/rss.xml"},           # 2/2
        {"name": "Noahpinion", "url": "https://www.noahpinion.blog/feed"},                      # 2/2
        {"name": "Conversable Economist", "url": "https://conversableeconomist.com/feed/"},     # 2/2
        {"name": "Not Boring", "url": "https://www.notboring.co/feed"},                         # 3/3
        {"name": "Marginal Revolution", "url": "https://marginalrevolution.com/feed"},          # 2/4
    ],
    "essay_tech": [
        {"name": "Stratechery", "url": "https://stratechery.com/feed/"},                        # 3/3
        {"name": "MIT Technology Review", "url": "https://www.technologyreview.com/feed/"},     # 3/3
        {"name": "IEEE Spectrum", "url": "https://spectrum.ieee.org/feeds/feed.rss"},           # 2/2
        {"name": "Ars Technica", "url": "https://feeds.arstechnica.com/arstechnica/technology-lab"},  # 4/4
        {"name": "Rest of World", "url": "https://restofworld.org/feed/latest/"},               # 2/2
        {"name": "Construction Physics", "url": "https://www.construction-physics.com/feed"},   # 4/4
        {"name": "The Conversation", "url": "https://theconversation.com/us/articles.atom"},     # 3/3
    ],
}

_raw_essays = SETTINGS.get("essay_rss_feeds") or _DEFAULT_ESSAY_FEEDS
ESSAY_FEEDS = {
    cat: [(entry["name"], entry["url"]) for entry in entries]
    for cat, entries in _raw_essays.items()
}

# Saturday's lighter edition. Measured 2026-12-05 for full-text fetchability the
# same way the essay feeds were: Sprudge and Perfect Daily Grind (the two coffee
# titles one would reach for first) have no usable feed, Serious Eats and Hakai
# 404, Gastropod's own site serves no transcript body, and Taste Cooking returns
# a ~550-character teaser. What is left all returns real text.
_DEFAULT_LIGHT_FEEDS = {
    "light_coffee": [
        {"name": "Daily Coffee News", "url": "https://dailycoffeenews.com/feed/"},             # 5/5
        {"name": "Barista Magazine", "url": "https://baristamagazine.com/feed/"},              # 5/5
        {"name": "Eater", "url": "https://www.eater.com/rss/index.xml"},                       # 4/5
        {"name": "Atlas Obscura", "url": "https://www.atlasobscura.com/feeds/latest"},          # 4/5
    ],
    "light_curious": [
        {"name": "The Marginalian", "url": "https://www.themarginalian.org/feed/"},            # 5/5
        {"name": "Smithsonian Magazine", "url": "https://www.smithsonianmag.com/rss/latest_articles/"},  # 5/5
        {"name": "Psyche", "url": "https://psyche.co/feed"},                                   # 4/5
        {"name": "Nautilus", "url": "https://nautil.us/feed/"},                                # 4/5
        {"name": "JSTOR Daily", "url": "https://daily.jstor.org/feed/"},                       # 4/5
        {"name": "Aeon", "url": "https://aeon.co/feed.rss"},                                   # 3/5
        {"name": "Longreads", "url": "https://longreads.com/feed/"},                           # 4/5
    ],
}

_raw_light = SETTINGS.get("light_rss_feeds") or _DEFAULT_LIGHT_FEEDS
LIGHT_FEEDS = {
    cat: [(entry["name"], entry["url"]) for entry in entries]
    for cat, entries in _raw_light.items()
}

# An essay is argued over several thousand words, and a weekly column does not
# publish every 48 hours like a newswire.
ESSAY_BODY_CHARS = int(SETTINGS.get("essay_body_chars", 7000))
ESSAY_MAX_AGE_HOURS = int(SETTINGS.get("essay_max_age_hours", 240))

# Keywords to exclude from Taiwan news (strictly no Taiwan domestic politics)
TAIWAN_POLITICS_BLOCKLIST = [
    "立法院", "藍白", "民進黨", "國民黨", "民眾黨", "立委", "罷免",
    "政黨", "選舉", "議員", "縣市長", "市長", "行政院會", "在野黨",
    "執政黨", "朝野", "總統府", "黨團", "黨主席", "民調", "政治獻金",
    "DPP", "KMT", "TPP", "Legislative Yuan", "recall vote",
]
