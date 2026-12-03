import concurrent.futures
import datetime
import re
from html import unescape
from typing import Dict, List

import feedparser
import requests

from config import RSS_FEEDS, TAIWAN_POLITICS_BLOCKLIST

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}


def _clean_html(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:450]


def _is_blocked_taiwan_politics(title: str, summary: str) -> bool:
    combined = f"{title} {summary}"
    for kw in TAIWAN_POLITICS_BLOCKLIST:
        if kw.lower() in combined.lower():
            return True
    return False


def _fetch_single_feed(category: str, source_name: str, url: str, limit: int = 8) -> List[Dict]:
    items = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries[:limit]:
            title = _clean_html(entry.get("title", ""))
            summary = _clean_html(entry.get("summary", "") or entry.get("description", ""))
            link = entry.get("link", "")
            published = entry.get("published", "") or entry.get("updated", "")

            if not title:
                continue
            if category == "taiwan_industry" and _is_blocked_taiwan_politics(title, summary):
                continue

            items.append({
                "category": category,
                "source": source_name,
                "title": title,
                "summary": summary,
                "link": link,
                "published": published,
            })
    except Exception as e:
        print(f"[warn] Failed to fetch {source_name} ({url}): {e}")
    return items


def fetch_all_news(max_per_category: int = 12) -> Dict[str, List[Dict]]:
    """Fetch RSS feeds in parallel and return categorized news items."""
    results: Dict[str, List[Dict]] = {cat: [] for cat in RSS_FEEDS}
    tasks = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        for category, feeds in RSS_FEEDS.items():
            for source_name, url in feeds:
                tasks.append(executor.submit(_fetch_single_feed, category, source_name, url))

        for future in concurrent.futures.as_completed(tasks):
            for item in future.result():
                results[item["category"]].append(item)

    # Deduplicate by normalized title and cap per category
    for cat in results:
        seen = set()
        deduped = []
        for item in results[cat]:
            key = item["title"].lower()[:50]
            if key not in seen:
                seen.add(key)
                deduped.append(item)
        results[cat] = deduped[:max_per_category]

    total = sum(len(v) for v in results.values())
    print(f"[news] Fetched {total} news items across {len(results)} categories.")
    return results


def format_news_digest(news_by_cat: Dict[str, List[Dict]]) -> str:
    """Format fetched news into a readable digest string for Gemini."""
    lines = []
    for cat, items in news_by_cat.items():
        lines.append(f"=== {cat.upper()} ===")
        for i, item in enumerate(items, 1):
            lines.append(f"{i}. [{item['source']}] {item['title']}")
            if item["summary"]:
                lines.append(f"   摘要: {item['summary']}")
        lines.append("")
    return "\n".join(lines)
