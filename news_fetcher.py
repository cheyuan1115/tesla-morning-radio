import concurrent.futures
import datetime
import re
from html import unescape
from typing import Dict, List

import feedparser
import requests

from config import (
    ESSAY_BODY_CHARS,
    ESSAY_FEEDS,
    ESSAY_MAX_AGE_HOURS,
    LIGHT_FEEDS,
    RSS_FEEDS,
    TAIWAN_POLITICS_BLOCKLIST,
)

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


def _fetch_article_body(url: str, max_chars: int = 1800) -> str:
    """Best-effort lightweight paragraph extraction so Gemini has real details instead of 1-line teasers."""
    if not url:
        return ""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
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


def _is_recent_entry(entry, max_age_hours: int = 48) -> bool:
    """Keep entries published within max_age_hours (or without parseable timestamp)."""
    tm = entry.get("published_parsed") or entry.get("updated_parsed")
    if not tm:
        return True
    try:
        pub_dt = datetime.datetime(*tm[:6], tzinfo=datetime.timezone.utc)
        age = datetime.datetime.now(datetime.timezone.utc) - pub_dt
        return age.total_seconds() <= max_age_hours * 3600
    except Exception:
        return True


def _fetch_single_feed(category: str, source_name: str, url: str, limit: int = 8,
                       max_age_hours: int = 48) -> List[Dict]:
    items = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries:
            if len(items) >= limit:
                break
            if not _is_recent_entry(entry, max_age_hours=max_age_hours):
                continue
            title = _clean_html(entry.get("title", ""))
            summary = _clean_html(entry.get("summary", "") or entry.get("description", ""))
            link = entry.get("link", "")
            published = entry.get("published", "") or entry.get("updated", "")

            if not title:
                continue
            if category in ("taiwan_industry", "asia_taiwan") and _is_blocked_taiwan_politics(title, summary):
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


def fetch_all_news(max_per_category: int = 30) -> Dict[str, List[Dict]]:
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

    # Enrich EVERY candidate, not just the top 6 per category. Measured 2026-12-05:
    # the old cap produced 11 bodies out of 60 headlines, while fetching all 60
    # yields 37. A story that arrives as a headline plus one teaser line is what
    # makes the brief pad the gaps from its own priors.
    enrich_targets = [item for items in results.values() for item in items]

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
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

    # Flag what we could not read, so downstream prompts can refuse to pad it.
    thin_by_source: Dict[str, int] = {}
    for items in results.values():
        for item in items:
            if not item.get("body"):
                item["thin"] = True
                thin_by_source[item["source"]] = thin_by_source.get(item["source"], 0) + 1

    total = sum(len(v) for v in results.values())
    thin_total = sum(thin_by_source.values())
    print(f"[news] Fetched {total} news items across {len(results)} categories ({enriched_count} with article body, {thin_total} headline-only).")
    if thin_by_source:
        worst = sorted(thin_by_source.items(), key=lambda kv: -kv[1])[:4]
        print("[news] Headline-only (likely paywalled): " + ", ".join(f"{k} x{v}" for k, v in worst))
    return results


# A link roundup, newsletter digest or podcast trailer is not an argument, so
# there is nothing for two people to disagree about for eight minutes.
_ROUNDUP_RE = re.compile(
    r"^(the download|weekly dose|sharp tech|links|link roundup|roundup|newsletter"
    r"|this week in|week in review|open thread|monthly|digest|podcast|interview:"
    r"|transcript|what we're reading|recommended reading)"
    r"|\bon video\b|\bpodcast\b|\bepisode \d|\bround-?up\b|\bdigest\b",
    re.IGNORECASE,
)


def _is_roundup(title: str) -> bool:
    return bool(_ROUNDUP_RE.search(title or ""))


def fetch_essays(per_source: int = 5, max_per_category: int = 12,
                 feeds: Dict = None, label: str = "essay",
                 min_body: int = 2500) -> Dict[str, List[Dict]]:
    """Fetch long-form commentary for the weekend edition.

    Two things differ from the newswire path. The window is ten days, not 48
    hours: probing on 2026-12-05 showed Construction Physics, Not Boring and
    Marginal Revolution returning nothing at all over 48 hours simply because a
    weekly column does not publish that often. And bodies are kept to
    ESSAY_BODY_CHARS rather than 1,800, because 1,800 characters of an essay is
    the part where the author is still setting up the question.
    """
    feeds = ESSAY_FEEDS if feeds is None else feeds
    buckets: Dict[str, Dict[int, List[Dict]]] = {cat: {} for cat in feeds}
    future_meta = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=14) as executor:
        for category, cat_feeds in feeds.items():
            for idx, (source_name, url) in enumerate(cat_feeds):
                fut = executor.submit(_fetch_single_feed, category, source_name, url,
                                      per_source, ESSAY_MAX_AGE_HOURS)
                future_meta[fut] = (category, idx)
        for future in concurrent.futures.as_completed(future_meta):
            cat, idx = future_meta[future]
            buckets[cat][idx] = future.result()

    results: Dict[str, List[Dict]] = {}
    for cat in feeds:
        lists = [buckets[cat].get(i, []) for i in range(len(feeds[cat]))]
        seen, picked = set(), []
        for rank in range(max((len(l) for l in lists), default=0)):
            for lst in lists:
                if rank < len(lst):
                    item = lst[rank]
                    key = item["title"].lower()[:50]
                    if key not in seen:
                        seen.add(key)
                        picked.append(item)
            if len(picked) >= max_per_category:
                break
        results[cat] = picked[:max_per_category]

    targets = [it for items in results.values() for it in items]
    with concurrent.futures.ThreadPoolExecutor(max_workers=14) as executor:
        futs = {executor.submit(_fetch_article_body, it["link"], ESSAY_BODY_CHARS): it
                for it in targets}
        for future in concurrent.futures.as_completed(futs):
            body = future.result()
            if body:
                futs[future]["body"] = body

    # An essay without its text is useless here: there is nothing to discuss and
    # nothing to quote, so drop it rather than let the brief invent a thesis.
    # 2,500 characters, not 1,200: Project Syndicate and Stratechery serve a free
    # preview that states the thesis but carries none of the argument, which is
    # exactly the thin material that makes the brief pad from its own priors.
    dropped = []
    for cat in results:
        keep = []
        for it in results[cat]:
            if _is_roundup(it["title"]):
                dropped.append(f"彙總 {it['source']}: {it['title'][:34]}")
            elif len(it.get("body", "")) < min_body:
                dropped.append(f"太短({len(it.get('body',''))}) {it['source']}: {it['title'][:34]}")
            else:
                keep.append(it)
        results[cat] = keep

    total = sum(len(v) for v in results.values())
    print(f"[{label}] Fetched {total} pieces with full text across {len(results)} categories "
          f"(dropped {len(dropped)} without readable text).")
    for cat, items in results.items():
        print(f"[{label}]   {cat}: " + "、".join(f"{i['source']}" for i in items[:6]))
    return results


def fetch_light(per_source: int = 5, max_per_category: int = 12) -> Dict[str, List[Dict]]:
    """Saturday's lighter edition: coffee, food, curiosities, popular science.

    min_body drops to 2,000 because the floor exists to catch a paywall teaser,
    not to demand a treatise -- Atlas Obscura writes a complete 2,300-character
    piece about one place, and at 2,500 that whole source would be thrown away.
    """
    return fetch_essays(per_source=per_source, max_per_category=max_per_category,
                        feeds=LIGHT_FEEDS, label="light", min_body=2000)


def format_light_digest(items_by_cat: Dict[str, List[Dict]]) -> str:
    return format_essay_digest(items_by_cat,
                               header="=== 週末輕鬆素材（咖啡、飲食、文化、科普）===")


def format_essay_digest(essays_by_cat: Dict[str, List[Dict]],
                        header: str = "=== 本週長文素材（社論／專欄／深度評論）===") -> str:
    lines = [header, ""]
    for cat, items in essays_by_cat.items():
        lines.append(f"=== {cat.upper()} ===")
        for i, item in enumerate(items, 1):
            lines.append(f"{i}. [{item['source']}] {item['title']}")
            if item.get("published"):
                lines.append(f"   發表：{item['published']}")
            lines.append(f"   連結：{item['link']}")
            lines.append(f"   全文摘錄（{len(item.get('body',''))} 字）：{item.get('body','')}")
            lines.append("")
        lines.append("")
    return "\n".join(lines)


def _easter_sunday(year: int) -> datetime.date:
    """Anonymous Gregorian algorithm for Easter Sunday (to compute NYSE Good Friday)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return datetime.date(year, month, day + 1)


def _observed(d: datetime.date) -> datetime.date:
    if d.weekday() == 5:  # Saturday -> Friday
        return d - datetime.timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> Monday
        return d + datetime.timedelta(days=1)
    return d


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> datetime.date:
    first = datetime.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + datetime.timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> datetime.date:
    nxt = datetime.date(year + (month // 12), (month % 12) + 1, 1)
    last = nxt - datetime.timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - datetime.timedelta(days=offset)


def _nyse_holidays(year: int) -> Dict[datetime.date, str]:
    easter = _easter_sunday(year)
    return {
        _observed(datetime.date(year, 1, 1)): "元旦（New Year's Day）",
        _nth_weekday(year, 1, 0, 3): "馬丁路德金恩紀念日（MLK Day）",
        _nth_weekday(year, 2, 0, 3): "總統日（Presidents' Day）",
        easter - datetime.timedelta(days=2): "耶穌受難日（Good Friday）",
        _last_weekday(year, 5, 0): "陣亡將士紀念日（Memorial Day）",
        _observed(datetime.date(year, 6, 19)): "六月節（Juneteenth）",
        _observed(datetime.date(year, 7, 4)): "美國獨立紀念日（Independence Day）",
        _nth_weekday(year, 9, 0, 1): "美國勞動節（Labor Day）",
        _nth_weekday(year, 11, 3, 4): "感恩節（Thanksgiving Day）",
        _observed(datetime.date(year, 12, 25)): "聖誕節（Christmas Day）",
    }


def fetch_us_market_status(taipei_date: datetime.date = None) -> Dict:
    """Deterministically check whether US stock market (NYSE/Nasdaq) traded in the US session right before this Taipei morning."""
    if taipei_date is None:
        taipei_tz = datetime.timezone(datetime.timedelta(hours=8))
        taipei_date = datetime.datetime.now(taipei_tz).date()

    # Taipei morning (e.g. Tue 05:07) corresponds to the US session on the previous calendar date (Mon)
    us_session_date = taipei_date - datetime.timedelta(days=1)
    holidays = _nyse_holidays(us_session_date.year)

    reason = ""
    if us_session_date.weekday() >= 5:
        is_open = False
        reason = "週末休市"
    elif us_session_date in holidays:
        is_open = False
        reason = f"美國國定假日休市（{holidays[us_session_date]}）"
    else:
        is_open = True
        reason = "正常開盤並已收盤"

    status = {
        "is_open_recently": is_open,
        "us_session_date": us_session_date.isoformat(),
        "reason": reason,
    }
    print(f"[market] Taipei {taipei_date} -> US session {us_session_date}: open={is_open} ({reason})")
    return status


def format_news_digest(news_by_cat: Dict[str, List[Dict]], market_status: Dict = None) -> str:
    """Format fetched news + verified US market status into a readable digest string for Gemini."""
    lines = []
    if market_status:
        lines.append("=== VERIFIED US MARKET STATUS ===")
        if market_status.get("is_open_recently"):
            lines.append(
                f"狀態：美股（美東日期 {market_status['us_session_date']}）{market_status['reason']}。"
                "請點出市場大方向與有感波動（如科技股承壓、債市或金價異動）及背後原因，避免枯燥逐條唸小數點後的收盤報價。"
            )
        else:
            lines.append(
                f"狀態：美股（美東日期 {market_status['us_session_date']}）**{market_status['reason']}**，昨夜沒有美股交易！"
                "【嚴格禁止】捏造昨夜美股收盤或把前幾個交易日的舊盤面當成昨晚！"
                "請將財經單元改為「本週財經大事前瞻（Week Ahead）與深度總經趨勢分析」。"
            )
        lines.append("")
    for cat, items in news_by_cat.items():
        lines.append(f"=== {cat.upper()} ===")
        for i, item in enumerate(items, 1):
            has_body = bool(item.get("body"))
            tag = "" if has_body else "  ⚠薄素材"
            lines.append(f"{i}. [{item['source']}]{tag} {item['title']}")
            if has_body:
                lines.append(f"   內文摘錄: {item['body']}")
            elif item.get("summary"):
                lines.append(f"   摘要（僅此一句，沒有內文）: {item['summary']}")
            else:
                lines.append("   （只有標題，沒有摘要也沒有內文）")
        lines.append("")
    return "\n".join(lines)
