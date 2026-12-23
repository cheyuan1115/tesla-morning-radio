"""Zero-cost Google SEO static episode pages + sitemap.xml + robots.txt builder
for 早安咖啡聊世界 (GitHub Pages).

Scans *_meta.json and *_script.md inside the gh-pages directory and generates:
- episodes/{YYYY-MM-DD}.html  (mobile-first readable transcript + OP3 audio player + JSON-LD PodcastEpisode)
- sitemap.xml                  (lists listen.html + all episode pages for Google Search indexing)
- robots.txt                   (advertises sitemap.xml to search crawlers)
"""
from __future__ import annotations

import datetime
import html
import json
import os
import re
from pathlib import Path
from typing import Dict, List

from config import PODCAST_AUTHOR, PODCAST_BASE_URL, PODCAST_COVER_URL, PODCAST_TITLE
from rss_builder import _format_duration, _wrap_op3_url

YOUTUBE_URL = "https://www.youtube.com/@orangestudiogo?sub_confirmation=1"
SPOTIFY_URL = os.environ.get("SPOTIFY_SHOW_URL", "https://open.spotify.com/show/4bNAwvmj5kiXmhtFTJ7jWq")
APPLE_URL = os.environ.get("APPLE_PODCAST_URL", "https://podcasts.apple.com/tw/podcast/id6850977836")
KKBOX_URL = "https://podcast.kkbox.com/tw/channel/-ru1cWUzZ9e7Je-MbG"
SUPPORT_URL = os.environ.get("SUPPORT_URL", "https://buymeacoffee.com/EricChen1115")


def _render_script_html(md_text: str) -> str:
    """Convert episode markdown transcript into clean, mobile-readable HTML dialogue blocks."""
    if not md_text.strip():
        return ""
    blocks: List[str] = []
    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("# "):
            continue
        if line.startswith("## "):
            heading = html.escape(line[3:].strip())
            blocks.append(f'<h2 class="sec-h">{heading}</h2>')
            continue
        if line.startswith("### "):
            heading = html.escape(line[4:].strip())
            blocks.append(f'<h3 class="sub-h">{heading}</h3>')
            continue
        if line.startswith("> ") or line.startswith("---") or line.startswith("- 模式：") or line.startswith("- 總字數："):
            continue
        # Match **Peggy**：... or **Eric**：... or **HostA**...
        m = re.match(r"^\*\*([^*]+)\*\*[：:\s]*(.+)$", line)
        if m:
            spk = m.group(1).strip()
            body = html.escape(m.group(2).strip())
            is_peggy = any(k in spk for k in ("Peggy", "HostA", "小安"))
            cls = "spk-a" if is_peggy else "spk-b"
            lbl = "Peggy" if is_peggy else ("Eric" if any(k in spk for k in ("Eric", "HostB", "阿凱")) else html.escape(spk))
            blocks.append(f'<p class="turn"><span class="spk {cls}">{lbl}</span>{body}</p>')
            continue
        # Clean plain paragraph
        clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        blocks.append(f'<p class="para">{html.escape(clean)}</p>')
    return "\n      ".join(blocks)


def _render_episode_page(
    ep: Dict,
    prev_ep: Dict | None,
    next_ep: Dict | None,
    transcript_html: str,
) -> str:
    slug = ep["_slug"]
    date_str = ep["date"]
    title = ep["episode_title"]
    summary = ep.get("episode_summary", "")
    dur_str = _format_duration(ep.get("duration_seconds", 0))
    pub_iso = ep.get("published_iso", f"{date_str[:10]}T06:00:00+08:00")
    ver_tag = datetime.datetime.fromisoformat(pub_iso).strftime("%Y%m%d%H%M")
    mp3_name = ep["mp3_filename"]
    audio_url = _wrap_op3_url(f"{PODCAST_BASE_URL}/{mp3_name}?v={ver_tag}")
    page_url = f"{PODCAST_BASE_URL}/episodes/{slug}.html"

    page_title = f"[{date_str}] {title}｜早安咖啡聊世界"
    meta_desc = (summary[:155].rstrip("，、； ") + "…") if len(summary) > 155 else summary

    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "PodcastEpisode",
            "name": f"[{date_str}] {title}",
            "datePublished": pub_iso,
            "description": summary,
            "url": page_url,
            "inLanguage": "zh-TW",
            "associatedMedia": {
                "@type": "MediaObject",
                "contentUrl": audio_url,
                "encodingFormat": "audio/mpeg",
            },
            "partOfSeries": {
                "@type": "PodcastSeries",
                "name": PODCAST_TITLE,
                "url": f"{PODCAST_BASE_URL}/listen.html",
            },
        },
        ensure_ascii=False,
    )

    nav_links = []
    if prev_ep:
        nav_links.append(
            f'<a class="nav-btn" href="{prev_ep["_slug"]}.html">← 上一集（{prev_ep["date"]}）</a>'
        )
    if next_ep:
        nav_links.append(
            f'<a class="nav-btn" href="{next_ep["_slug"]}.html">下一集（{next_ep["date"]}） →</a>'
        )
    nav_html = f'<div class="ep-nav">{"".join(nav_links)}</div>' if nav_links else ""

    transcript_section = ""
    if transcript_html:
        transcript_section = f"""
    <article class="card transcript">
      <div class="sec-tag">📝 完整雙人對談文字稿</div>
      {transcript_html}
    </article>"""

    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(page_title)}</title>
  <meta name="description" content="{html.escape(meta_desc)}" />
  <link rel="canonical" href="{html.escape(page_url)}" />
  <meta property="og:type" content="article" />
  <meta property="og:title" content="{html.escape(page_title)}" />
  <meta property="og:description" content="{html.escape(meta_desc)}" />
  <meta property="og:image" content="{html.escape(PODCAST_COVER_URL)}" />
  <meta property="og:url" content="{html.escape(page_url)}" />
  <script type="application/ld+json">{ld_json}</script>
  <style>
    :root {{
      --bg: #080d1c;
      --card: #11192e;
      --border: #243250;
      --text: #f8fafc;
      --muted: #94a3b8;
      --gold: #facc15;
      --sky: #38bdf8;
      --orange: #fb923c;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif;
      background: radial-gradient(circle at top, #172546 0%, var(--bg) 45%);
      color: var(--text);
      line-height: 1.75;
      padding: 24px 16px 64px;
    }}
    .wrap {{ max-width: 740px; margin: 0 auto; }}
    .crumb {{ font-size: 13px; margin-bottom: 16px; }}
    .crumb a {{ color: var(--sky); text-decoration: none; font-weight: 600; }}
    .date-pill {{
      display: inline-block; font-size: 12px; font-weight: 700;
      color: var(--gold); background: rgba(250, 204, 21, 0.12);
      border: 1px solid rgba(250, 204, 21, 0.35);
      padding: 4px 12px; border-radius: 999px; margin-bottom: 12px;
    }}
    h1 {{ margin: 0 0 14px; font-size: 24px; line-height: 1.45; }}
    .card {{
      background: var(--card); border: 1px solid var(--border);
      border-radius: 18px; padding: 20px; margin-bottom: 18px;
    }}
    .sec-tag {{
      font-size: 13px; font-weight: 700; color: var(--gold);
      margin-bottom: 12px; letter-spacing: 0.5px;
    }}
    audio {{ width: 100%; height: 44px; margin: 4px 0 14px; }}
    .cta-row {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .chip {{
      text-decoration: none; color: var(--text); font-size: 13px; font-weight: 700;
      padding: 8px 13px; border-radius: 10px; background: #1a2644; border: 1px solid var(--border);
    }}
    .chip:hover {{ border-color: var(--sky); }}
    .chip-gold {{
      background: rgba(250, 204, 21, 0.18); border-color: rgba(250, 204, 21, 0.65); color: var(--gold);
    }}
    .summary {{ margin: 0; font-size: 15px; color: #e2e8f0; }}
    .sec-h {{ font-size: 18px; color: var(--sky); margin: 26px 0 10px; border-left: 4px solid var(--gold); padding-left: 10px; }}
    .sub-h {{ font-size: 16px; color: var(--gold); margin: 18px 0 8px; }}
    .turn {{ margin: 0 0 12px; font-size: 15px; color: #e2e8f0; }}
    .spk {{
      display: inline-block; font-size: 12px; font-weight: 800;
      padding: 1px 8px; border-radius: 6px; margin-right: 8px; vertical-align: 1px;
    }}
    .spk-a {{ background: rgba(251, 146, 60, 0.22); color: var(--orange); }}
    .spk-b {{ background: rgba(56, 189, 248, 0.22); color: var(--sky); }}
    .para {{ margin: 0 0 12px; font-size: 15px; color: #cbd5e1; }}
    .ep-nav {{ display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin: 22px 0; }}
    .nav-btn {{
      text-decoration: none; color: var(--text); font-size: 14px; font-weight: 600;
      background: var(--card); border: 1px solid var(--border); padding: 10px 14px; border-radius: 12px;
    }}
    .nav-btn:hover {{ border-color: var(--sky); }}
    footer {{ text-align: center; font-size: 12px; color: var(--muted); margin-top: 28px; }}
    footer a {{ color: var(--sky); text-decoration: none; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="crumb"><a href="../listen.html">← 返回《早安咖啡聊世界》全部節目</a></div>
    <div class="date-pill">☕ {html.escape(date_str)} 國際財經科技早報 • {html.escape(dur_str)}</div>
    <h1>{html.escape(title)}</h1>

    <section class="card">
      <div class="sec-tag">🎧 線上收聽本集（Peggy × Eric 雙人輕鬆對談）</div>
      <audio controls preload="none" src="{html.escape(audio_url)}"></audio>
      <div class="cta-row">
        <a class="chip" href="{html.escape(YOUTUBE_URL)}" target="_blank" rel="noopener">▶️ YouTube 影音版</a>
        <a class="chip" href="{html.escape(SPOTIFY_URL)}" target="_blank" rel="noopener">🎧 Spotify</a>
        <a class="chip" href="{html.escape(APPLE_URL)}" target="_blank" rel="noopener">🟣 Apple Podcasts</a>
        <a class="chip" href="{html.escape(KKBOX_URL)}" target="_blank" rel="noopener">🔵 KKBOX</a>
        <a class="chip chip-gold" href="{html.escape(SUPPORT_URL)}" target="_blank" rel="noopener">☕ 請喝早安咖啡</a>
      </div>
    </section>

    <section class="card">
      <div class="sec-tag">📌 今日重點摘要</div>
      <p class="summary">{html.escape(summary)}</p>
    </section>{transcript_section}

    {nav_html}

    <footer>
      © {html.escape(date_str[:4])} 早安咖啡聊世界（{html.escape(PODCAST_AUTHOR)}）｜每天早上 07:00 前準時更新・零政治口水<br />
      商業合作／節目聯繫：<a href="mailto:orangestudiogo@gmail.com">orangestudiogo@gmail.com</a>
    </footer>
  </div>
</body>
</html>
"""


def build_seo_pages(site_dir: Path) -> int:
    """Generate episodes/*.html, sitemap.xml, and robots.txt inside the gh-pages directory."""
    meta_files = sorted(site_dir.glob("*_meta.json"), reverse=True)
    episodes: List[Dict] = []
    for mf in meta_files:
        try:
            meta = json.loads(mf.read_text(encoding="utf-8"))
            if meta.get("date") and meta.get("mp3_filename"):
                meta["_slug"] = mf.name[:-len("_meta.json")]
                episodes.append(meta)
        except Exception:
            continue

    episodes.sort(key=lambda e: e.get("published_iso", e["date"]), reverse=True)

    ep_dir = site_dir / "episodes"
    ep_dir.mkdir(parents=True, exist_ok=True)

    for idx, ep in enumerate(episodes):
        slug = ep["_slug"]
        prev_ep = episodes[idx + 1] if idx + 1 < len(episodes) else None
        next_ep = episodes[idx - 1] if idx > 0 else None
        md_path = site_dir / f"{slug}_script.md"
        md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
        t_html = _render_script_html(md_text)
        page_html = _render_episode_page(ep, prev_ep, next_ep, t_html)
        (ep_dir / f"{slug}.html").write_text(page_html, encoding="utf-8")

    # Build sitemap.xml
    today_iso = datetime.date.today().isoformat()
    url_entries = [
        f"  <url>\n    <loc>{PODCAST_BASE_URL}/listen.html</loc>\n    <lastmod>{today_iso}</lastmod>\n    <changefreq>daily</changefreq>\n    <priority>1.0</priority>\n  </url>"
    ]
    for ep in episodes:
        slug = ep["_slug"]
        lastmod = ep["date"][:10] if re.match(r"^\d{4}-\d{2}-\d{2}", ep["date"]) else today_iso
        url_entries.append(
            f"  <url>\n    <loc>{PODCAST_BASE_URL}/episodes/{slug}.html</loc>\n    <lastmod>{lastmod}</lastmod>\n    <changefreq>monthly</changefreq>\n    <priority>0.8</priority>\n  </url>"
        )
    sitemap_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(url_entries)
        + "\n</urlset>\n"
    )
    (site_dir / "sitemap.xml").write_text(sitemap_xml, encoding="utf-8")
    (site_dir / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {PODCAST_BASE_URL}/sitemap.xml\n",
        encoding="utf-8",
    )
    print(f"[seo-pages] Built {len(episodes)} episode SEO page(s) + sitemap.xml + robots.txt.", flush=True)
    return len(episodes)
