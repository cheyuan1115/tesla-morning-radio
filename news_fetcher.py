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


def _clean_html(text: str, max_len: int = 450) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]


def _fetch_article_body(url: str, max_chars: int = 1100) -> str:
    """Best-effort lightweight paragraph extraction so Gemini has real details instead of 1-line teasers."""
    if not url:
        return ""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=6)
        if resp.status_code != 200 or "text/html" not in resp.headers.get("Content-Type", ""):
            return ""
        html = resp.text
        html = re.sub(r"<(script|style|noscript|nav|header|footer)[^>]*>.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
        paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", html, flags=re.DOTALL | re.IGNORECASE)
        cleaned = []
        total = 0
        for p in paragraphs:
            text = _clean_html(p, max_len=500)
            if len(text) < 35:
                continue
            cleaned.append(text)
            total += len(text)
            if total >= max_chars:
                break
        return " ".join(cleaned)[:max_chars]
    except Exception:
        return ""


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


def fetch_all_news(max_per_category: int = 20) -> Dict[str, List[Dict]]:
    """Fetch RSS feeds in parallel and round-robin interleave so every paper's #1-#3 front-page stories are always included."""
    feed_buckets: Dict[str, List[List[Dict]]] = {cat: [] for cat in RSS_FEEDS}
    future_meta = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as executor:
        for category, feeds in RSS_FEEDS.items():
            for idx, (source_name, url) in enumerate(feeds):
                fut = executor.submit(_fetch_single_feed, category, source_name, url, 8)
                future_meta[fut] = (category, idx)

        ordered_buckets: Dict[str, Dict[int, List[Dict]]] = {cat: {} for cat in RSS_FEEDS}
        for future in concurrent.futures.as_completed(future_meta):
            cat, idx = future_meta[future]
            ordered_buckets[cat][idx] = future.result()

    results: Dict[str, List[Dict]] = {cat: [] for cat in RSS_FEEDS}
    for cat in RSS_FEEDS:
        lists = [ordered_buckets[cat].get(i, []) for i in range(len(RSS_FEEDS[cat]))]
        seen = set()
        interleaved = []
        max_len = max((len(lst) for lst in lists), default=0)
        for rank in range(max_len):
            for lst in lists:
                if rank < len(lst):
                    item = lst[rank]
                    key = item["title"].lower()[:50]
                    if key not in seen:
                        seen.add(key)
                        interleaved.append(item)
                        if len(interleaved) >= max_per_category:
                            break
            if len(interleaved) >= max_per_category:
                break
        results[cat] = interleaved

    # Enrich top 4 articles per category (now guaranteed to include #1 from each major paper!)
    enrich_targets = []
    for cat, items in results.items():
        for item in items[:4]:
            enrich_targets.append(item)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        future_to_item = {
            executor.submit(_fetch_article_body, item["link"]): item
            for item in enrich_targets
        }
        enriched_count = 0
        for future in concurrent.futures.as_completed(future_to_item):
            item = future_to_item[future]
            body = future.result()
            if body and len(body) > len(item.get("summary", "")) + 60:
                item["body"] = body
                enriched_count += 1

    total = sum(len(v) for v in results.values())
    print(f"[news] Fetched {total} news items across {len(results)} categories ({enriched_count} enriched with article body).")
    return results


def fetch_us_market_status() -> Dict:
    """Query Yahoo Finance for SPY, QQQ, DIA, NVDA, TSLA, TSM to detect real US open/holiday status and 1-day verified closes."""
    symbols = [
        ("SPY", "S&P 500 ETF (SPY)"),
        ("QQQ", "Nasdaq 100 ETF (QQQ)"),
        ("DIA", "道瓊 ETF (DIA)"),
        ("NVDA", "NVIDIA"),
        ("TSLA", "Tesla"),
        ("TSM", "台積電 ADR (TSM)"),
    ]
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    quotes = []
    latest_close_utc = None

    for sym, label in symbols:
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"
            r = requests.get(url, headers=HEADERS, timeout=6)
            if r.status_code != 200:
                continue
            result = r.json()["chart"]["result"][0]
            meta = result["meta"]
            ts = meta.get("regularMarketTime")
            if ts and latest_close_utc is None:
                latest_close_utc = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
            closes = [c for c in result["indicators"]["quote"][0].get("close", []) if c is not None]
            if len(closes) >= 2:
                price, prev = closes[-1], closes[-2]
                pct = ((price - prev) / prev) * 100.0
                quotes.append(f"{label}: {price:,.2f} ({pct:+.2f}%)")
        except Exception:
            continue

    is_open_recently = False
    hours_since_close = None
    last_close_date = "未知"
    if latest_close_utc:
        hours_since_close = (now_utc - latest_close_utc).total_seconds() / 3600.0
        # US market closes at 20:00/21:00 UTC; within 18h means it traded in the last US session
        is_open_recently = hours_since_close <= 18.0
        last_close_date = latest_close_utc.strftime("%Y-%m-%d")

    status = {
        "is_open_recently": is_open_recently,
        "last_close_date_utc": last_close_date,
        "hours_since_close": round(hours_since_close, 1) if hours_since_close is not None else None,
        "quotes": quotes,
    }
    print(f"[market] US market open recently={is_open_recently} (last_close={last_close_date}, {status['hours_since_close']}h ago, {len(quotes)} quotes)")
    return status


def format_news_digest(news_by_cat: Dict[str, List[Dict]], market_status: Dict = None) -> str:
    """Format fetched news + verified US market status into a readable digest string for Gemini."""
    lines = []
    if market_status:
        lines.append("=== VERIFIED US MARKET STATUS ===")
        if market_status.get("is_open_recently"):
            lines.append(f"狀態：美股剛剛收盤（最近收盤日 UTC：{market_status['last_close_date_utc']}）")
            if market_status.get("quotes"):
                lines.append("最新官方收盤參考數據：" + " | ".join(market_status["quotes"]))
        else:
            lines.append(
                f"狀態：美股昨日休市（週末或美國國定假日；上次收盤為 UTC {market_status.get('last_close_date_utc')}，"
                f"距今已超過 {market_status.get('hours_since_close')} 小時）。"
                "【嚴格禁止】捏造昨夜美股收盤或把舊盤面當成昨晚！請將財經單元改為總經深度趨勢或本週財經前瞻（Week Ahead）。"
            )
        lines.append("")
    for cat, items in news_by_cat.items():
        lines.append(f"=== {cat.upper()} ===")
        for i, item in enumerate(items, 1):
            lines.append(f"{i}. [{item['source']}] {item['title']}")
            if item.get("body"):
                lines.append(f"   內文摘錄: {item['body']}")
            elif item.get("summary"):
                lines.append(f"   摘要: {item['summary']}")
        lines.append("")
    return "\n".join(lines)
