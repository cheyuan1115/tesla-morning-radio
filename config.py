import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

OUTPUT_DIR = BASE_DIR / "output"
ASSETS_DIR = BASE_DIR / "assets"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

# API Keys
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")

# Models
SCRIPT_MODEL = os.environ.get("SCRIPT_MODEL", "gemini-2.5-flash")
TTS_MODEL = os.environ.get("TTS_MODEL", "gemini-2.5-flash-preview-tts")

# Host voices (Gemini Prebuilt Voices)
# Kore: warm, articulate female voice; Puck: natural, upbeat male voice
HOST_A_NAME = "小安"
HOST_B_NAME = "阿凱"
HOST_A_VOICE = os.environ.get("HOST_A_VOICE", "Kore")
HOST_B_VOICE = os.environ.get("HOST_B_VOICE", "Puck")

# Podcast Metadata (for Spotify for Creators / RSS)
PODCAST_TITLE = os.environ.get("PODCAST_TITLE", "早安國際財經科技｜晨間對談")
PODCAST_SUBTITLE = "每天早上 30 分鐘，陪你開車掌握國際政治、美股財經、科技 AI 與台灣產業脈動"
PODCAST_DESCRIPTION = (
    "專為通勤打造的每日晨間雙人對談廣播。涵蓋美股盤後與總經焦點、國際地緣政治、"
    "科技與 AI 前沿動態，以及台灣半導體與供應鏈產業新聞（不含台灣政治口水）。"
)
PODCAST_AUTHOR = os.environ.get("PODCAST_AUTHOR", "晨間新聞實驗室")
PODCAST_EMAIL = os.environ.get("PODCAST_EMAIL", "podcast@example.com")
PODCAST_LANGUAGE = "zh-tw"
PODCAST_CATEGORY = "News"
PODCAST_BASE_URL = os.environ.get("PODCAST_BASE_URL", "https://example.com/podcast").rstrip("/")
PODCAST_COVER_URL = os.environ.get("PODCAST_COVER_URL", f"{PODCAST_BASE_URL}/cover.jpg")
MAX_EPISODES_IN_FEED = 14

# Curated RSS Feeds by Category
RSS_FEEDS = {
    "us_markets": [
        ("CNBC Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
        ("CNBC Top News", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114"),
        ("CNBC Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
        ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ],
    "world_politics": [
        ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("NPR World", "https://feeds.npr.org/1004/rss.xml"),
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ],
    "tech_ai": [
        ("TechCrunch", "https://techcrunch.com/feed/"),
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
    ],
    "taiwan_industry": [
        ("TechNews 科技新報", "https://technews.tw/feed/"),
        ("INSIDE 硬塞的網路趨勢觀察", "https://www.inside.com.tw/feed"),
        ("iThome", "https://www.ithome.com.tw/rss"),
    ],
}

# Keywords to exclude from Taiwan news (strictly no Taiwan domestic politics)
TAIWAN_POLITICS_BLOCKLIST = [
    "立法院", "藍白", "民進黨", "國民黨", "民眾黨", "立委", "罷免",
    "政黨", "選舉", "議員", "縣市長", "市長", "行政院會", "在野黨",
    "執政黨", "朝野", "總統府", "黨團", "黨主席", "民調", "政治獻金",
    "DPP", "KMT", "TPP", "Legislative Yuan", "recall vote",
]
