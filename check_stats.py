"""Free cross-platform analytics report: YouTube (long-form + Shorts) & OP3 Podcast stats."""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from config import PODCAST_BASE_URL
from rss_builder import compute_podcast_guid
from youtube_uploader import get_youtube_service

TW_TZ = timezone(timedelta(hours=8))


def fetch_youtube_recent(limit: int = 14) -> None:
    yt = get_youtube_service()
    ch = yt.channels().list(part="contentDetails,snippet,statistics", mine=True).execute()["items"][0]
    st_ch = ch["statistics"]
    print(f"=== YouTube: {ch['snippet']['title']} | Subs={st_ch.get('subscriberCount')} | TotalViews={st_ch.get('viewCount')} ===")

    uploads_id = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    res = yt.playlistItems().list(part="contentDetails", playlistId=uploads_id, maxResults=limit).execute()
    vids = [it["contentDetails"]["videoId"] for it in res.get("items", [])]
    items = yt.videos().list(part="snippet,contentDetails,statistics,status", id=",".join(vids)).execute().get("items", [])

    for it in items:
        sn, st, cd, stat = it["snippet"], it.get("statistics", {}), it.get("contentDetails", {}), it.get("status", {})
        if stat.get("privacyStatus") != "public":
            continue
        dt = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00")).astimezone(TW_TZ)
        dur = cd.get("duration", "")
        kind = "SHORT" if ("#Shorts" in sn.get("title", "") or ("M" not in dur and dur.startswith("PT"))) else "LONG "
        views = int(st.get("viewCount", 0))
        likes = int(st.get("likeCount", 0))
        like_pct = (likes / views * 100.0) if views else 0.0
        print(f"{kind} | {dt.strftime('%m-%d %H:%M')} | {dur:>8} | views={views:>4} | likes={likes:>2} ({like_pct:4.1f}%) | {it['id']} | {sn['title'][:46]}")


def fetch_op3_info() -> None:
    feed_url = f"{PODCAST_BASE_URL}/feed.xml"
    guid = compute_podcast_guid(feed_url)
    print(f"\n=== Podcast OP3 Cross-Platform Analytics (Free / IAB) ===")
    print(f"RSS Feed   : {feed_url}")
    print(f"Show GUID  : {guid}")
    print(f"OP3 Stats  : https://op3.dev/show/{guid}")
    try:
        req = urllib.request.Request(
            f"https://op3.dev/api/1/shows/{guid}",
            headers={"User-Agent": "TeslaMorningRadioStats/1.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
            print("OP3 Status :", data.get("title") or "Indexed", "| showUuid:", data.get("showUuid", ""))
    except Exception as e:
        print(f"OP3 Status : 等待首次透過 OP3 下載音檔後自動建立索引 ({e})")


if __name__ == "__main__":
    fetch_youtube_recent()
    fetch_op3_info()
