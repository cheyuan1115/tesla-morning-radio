"""SEO metadata, dynamic tags, high-CTR v4 thumbnail, and hero-story selector
for 早安咖啡聊世界 (YouTube).

Design goals:
- Zero tofu boxes: use msjhbd.ttc / NotoSansTC and draw geometric accents with Skia.
- 100% photo-to-headline alignment: pick the strongest story that has BOTH a real
  generated/news image AND a punchy number/hook.
- Mobile-first CTR layout: asymmetric dark-left / bright-right gradient, 2-tone
  giant headline (white + yellow with dark outline & shadow), single punchy stat
  callout, and strict avoidance of YouTube's bottom-right timestamp overlay.
"""
from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import skia

BRAND_NAME = "早安咖啡聊世界"
YT_CHANNEL_HANDLE = "@orangestudiogo"
YT_CHANNEL_URL = f"https://www.youtube.com/{YT_CHANNEL_HANDLE}"
DEFAULT_RSS_URL = "https://cheyuan1115.github.io/tesla-morning-radio/feed.xml"
WEEKDAYS_ZH = ["一", "二", "三", "四", "五", "六", "日"]

# High-search-volume entities for dynamic YouTube tags & story scoring (Taiwan audience)
HOT_ENTITY_KEYWORDS: List[Tuple[str, List[str], int]] = [
    ("輝達", ["輝達", "NVIDIA", "NVDA", "黃仁勳"], 14),
    ("台積電", ["台積電", "TSMC", "2330"], 14),
    ("美股", ["美股", "道瓊", "標普", "那斯達克", "費半", "四巫日", "華爾街"], 10),
    ("台股", ["台股", "加權指數"], 10),
    ("美光", ["美光", "Micron", "記憶體", "HBM"], 12),
    ("特斯拉", ["特斯拉", "Tesla", "TSLA", "馬斯克", "SpaceX", "星艦", "星鏈"], 12),
    ("蘋果", ["蘋果", "Apple", "iPhone"], 10),
    ("微軟", ["微軟", "Microsoft"], 9),
    ("Google", ["Google", "谷歌", "Alphabet", "Gemini"], 10),
    ("OpenAI", ["OpenAI", "ChatGPT", "GPT", "Sam Altman"], 12),
    ("Anthropic", ["Anthropic", "Claude"], 11),
    ("DeepSeek", ["DeepSeek"], 12),
    ("AI人工智慧", ["AI", "人工智慧", "實體AI", "晶片", "半導體"], 8),
    ("聯準會", ["聯準會", "Fed", "鮑爾", "華許", "降息", "升息", "點陣圖", "通膨", "CPI"], 12),
    ("日本央行", ["日本央行", "日銀", "日央", "日圓", "日本升息", "日股"], 13),
    ("TikTok", ["TikTok", "抖音", "字節跳動"], 12),
    ("歐盟監管", ["歐盟", "反壟斷", "重罰"], 9),
    ("關稅貿易戰", ["關稅", "貿易戰", "出口管制", "出口黑名單", "封殺", "制裁"], 11),
    ("地緣政治", ["烏克蘭", "俄羅斯", "烏俄", "克里米亞", "中東", "伊朗", "荷姆茲", "以色列"], 9),
    ("GTA 6", ["GTA 6", "GTA6", "Rockstar", "遊戲"], 11),
    ("原油金價", ["原油", "油價", "黃金", "金價", "比特幣", "加密貨幣"], 10),
    ("消費財報", ["耐吉", "Nike", "亞馬遜", "Amazon", "Meta", "豐田", "Toyota", "7-Eleven", "Seven & i", "小七", "寶可夢", "東京", "房價", "豪宅"], 10),
]

BASE_TAGS = [
    "早安咖啡聊世界",
    "國際新聞",
    "美股",
    "財經早報",
    "科技新聞",
    "AI趨勢",
    "全球政經",
    "通勤Podcast",
    "台灣",
]

NUMBER_RE = re.compile(
    r"([+\-−]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|兆美元|億美元|萬美元|億歐元|億日圓|萬元|億元|兆元|萬點|點|倍|碼|年新高|年新低|家|國))"
)


def load_cjk_typeface() -> skia.Typeface:
    candidates = [
        r"C:\Windows\Fonts\msjhbd.ttc",
        r"C:\Windows\Fonts\NotoSansTC-VF.ttf",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\msjh.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            tf = skia.Typeface.MakeFromFile(p)
            if tf is not None:
                return tf
    return skia.Typeface("Microsoft JhengHei", skia.FontStyle.Bold())


def _is_intro_or_outro(chapter: str) -> bool:
    return any(k in chapter for k in ("開場", "收尾", "結尾", "片頭", "片尾"))


def _clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _normalize_display_numbers(text: str) -> str:
    """Convert occasional TTS-friendly Chinese numerals into crisp visual numerals for thumbnails/titles."""
    s = _clean_text(text)
    if not s:
        return s
    # e.g. 一點五趴 -> 1.5%
    cn_digit = {"零": "0", "一": "1", "二": "2", "兩": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}
    def _dec_repl(m):
        a = cn_digit.get(m.group(1), m.group(1))
        b = "".join(cn_digit.get(c, c) for c in m.group(2))
        return f"{a}.{b}%"
    s = re.sub(r"([零一二兩三四五六七八九])點([零一二三四五六七八九]+)[趴％%]", _dec_repl, s)
    replacements = [
        ("二十億", "20億"), ("三十億", "30億"), ("四十億", "40億"), ("五十億", "50億"),
        ("六十億", "60億"), ("十億", "10億"), ("六百點", "600點"), ("五百點", "500點"),
        ("四百點", "400點"), ("三百點", "300點"), ("兩百點", "200點"), ("一百點", "100點"),
        ("五萬", "5萬"), ("兩萬五", "2.5萬"), ("七千三", "7,300"),
        ("三十一年", "31年"), ("三十年", "30年"), ("二十年", "20年"), ("十年", "10年"),
        ("四十七家", "47家"), ("逾六%", "逾6%"), ("重挫逾6%", "重挫6.2%"),
    ]
    for old, new in replacements:
        s = s.replace(old, new)
    return s


def extract_dynamic_tags(script_data: Dict, beats: List[Dict], max_tags: int = 16) -> List[str]:
    """Extract high-search-volume entity tags from today's episode + core channel tags."""
    corpus_parts = [
        script_data.get("episode_title", ""),
        script_data.get("episode_summary", ""),
    ]
    for b in beats:
        corpus_parts.append(b.get("chapter", ""))
        corpus_parts.append(b.get("headline", ""))
        corpus_parts.append(b.get("statLabel", ""))
        corpus_parts.append(b.get("statSub", ""))
    corpus = " ".join(corpus_parts)

    scored: List[Tuple[int, str]] = []
    for canonical, patterns, weight in HOT_ENTITY_KEYWORDS:
        hits = sum(corpus.count(pat) for pat in patterns)
        if hits > 0:
            scored.append((weight + min(hits, 5) * 2, canonical))
            # Also add exact high-value proper nouns that appeared (e.g. NVIDIA, TikTok, GTA 6)
            for pat in patterns:
                if pat != canonical and pat in corpus and len(pat) >= 2:
                    if pat in ("NVIDIA", "TSMC", "TikTok", "OpenAI", "Anthropic", "DeepSeek", "GTA 6", "四巫日", "道瓊", "費半", "那斯達克", "日圓", "日本升息", "黃仁勳"):
                        scored.append((weight + 1, pat))

    scored.sort(key=lambda x: -x[0])

    tags: List[str] = []
    seen_lower = set()
    total_len = 0

    def _add(tag: str) -> bool:
        nonlocal total_len
        t = tag.strip().replace(",", "")
        if not t or t.lower() in seen_lower:
            return False
        if total_len + len(t) + 2 > 460:  # YouTube hard limit is 500 chars
            return False
        seen_lower.add(t.lower())
        tags.append(t)
        total_len += len(t) + 2
        return True

    for _, tag in scored:
        if len(tags) >= max_tags - 4:
            break
        _add(tag)

    for base in BASE_TAGS:
        if len(tags) >= max_tags:
            break
        _add(base)

    return tags


def _group_chapters(beats: List[Dict]) -> List[Dict]:
    """Group consecutive beats by chapter while preserving order."""
    groups: List[Dict] = []
    for i, b in enumerate(beats):
        ch = (b.get("chapter") or "").strip()
        if not ch or _is_intro_or_outro(ch):
            continue
        if not groups or groups[-1]["chapter"] != ch:
            groups.append({"chapter": ch, "beats": []})
        groups[-1]["beats"].append((i, b))
    return groups


def _extract_best_stat_from_beats(beat_pairs: List[Tuple[int, Dict]]) -> Tuple[str, str]:
    """Return (big_stat_value, short_stat_label) from a chapter's beats."""
    for _, b in beat_pairs:
        val = _clean_text(b.get("statValue", ""))
        if val and len(val) <= 12:
            sub = _clean_text(b.get("statLabel") or b.get("headline") or "")
            return val, sub[:16]

    # Fallback: extract strongest percentage or big amount from headline / points
    for _, b in beat_pairs:
        for field in (b.get("headline", ""), b.get("statSub", ""), b.get("chartFooter", "")):
            m = NUMBER_RE.search(field or "")
            if m:
                return m.group(1).strip(), _clean_text(b.get("headline", ""))[:16]
    return "", ""


_HUMAN_PROMPT_WORDS = (
    "trader", "traders", "people", "person", "engineer", "engineers", "worker", "workers",
    "executive", "crowd", "pedestrian", "shopper", "customer", "commuter", "woman", "man",
    "men", "women", "chef", "staff", "scientist", "researcher", "broker", "hand", "walking",
)


def _has_human_photo_prompt(beat: Dict) -> bool:
    if beat.get("image_style") == "watercolor":
        return False
    p = (beat.get("image_prompt") or "").lower()
    if "no people" in p:
        return False
    return any(w in p for w in _HUMAN_PROMPT_WORDS)


def _pick_aligned_beat_and_image(beat_pairs: List[Tuple[int, Dict]], pub_dir: Path) -> Tuple[Optional[str], str, str, str, str]:
    """Return (img, headline, stat_value, stat_label, accent) aligned to the SAME sub-story."""
    # Find indices inside beat_pairs that have a real non-generic image (prefer human-presence documentary photos for higher CTR)
    img_positions = []
    for pos, (_, b) in enumerate(beat_pairs):
        img = b.get("image") or ""
        if img and img != "brand_coffee.jpg" and (pub_dir / img).exists():
            is_human = 1 if _has_human_photo_prompt(b) else 0
            is_clean = 0 if b.get("image_mode") == "news_ref" else 1
            img_positions.append((is_human, is_clean, pos, img))

    img_positions.sort(key=lambda x: (-x[0], -x[1], x[2]))
    best_img = img_positions[0][3] if img_positions else None
    focus_slice = beat_pairs
    if img_positions:
        # Focus on the photo beat and its immediate neighbor (+/- 1) so photo + stat + headline match 100%
        p0 = img_positions[0][2]
        focus_slice = beat_pairs[max(0, p0 - 1) : min(len(beat_pairs), p0 + 2)]

    stat_val, stat_lbl = _extract_best_stat_from_beats(focus_slice)
    if not stat_val:
        stat_val, stat_lbl = _extract_best_stat_from_beats(beat_pairs)

    best_hl = ""
    best_accent = "#fde047"
    for _, b in focus_slice:
        hl = _normalize_display_numbers(b.get("headline", ""))
        if hl and len(hl) <= 16 and (b.get("statValue") or any(w in hl for w in ("重挫", "暴跌", "升息", "重罰", "封殺", "新高", "逼", "狂賣"))):
            best_hl = hl
            best_accent = b.get("accent") or best_accent
            break
    if not best_hl:
        for _, b in focus_slice:
            hl = _normalize_display_numbers(b.get("headline", ""))
            if hl and len(hl) <= 16:
                best_hl = hl
                best_accent = b.get("accent") or best_accent
                break

    return best_img, best_hl, stat_val, _normalize_display_numbers(stat_lbl), best_accent


def select_hero_story(beats: List[Dict], script_data: Dict, pub_dir: Path) -> Dict:
    """Choose the single highest-CTR hero story with matching image + punchy stat.

    Also returns 2 secondary highlight pills (from OTHER chapters) so the thumbnail
    has 1 unmistakable main hook + 2 crisp secondary hooks.
    """
    groups = _group_chapters(beats)
    if not groups:
        return {
            "chapter": BRAND_NAME,
            "kicker": "國際財經科技早報",
            "line1": "早安咖啡聊世界",
            "line2": "昨夜全球焦點",
            "stat_value": "",
            "stat_label": "",
            "image": "brand_coffee.jpg",
            "accent": "#38bdf8",
            "secondary": [],
        }

    scored_groups = []
    for idx, g in enumerate(groups):
        ch = g["chapter"]
        bp = g["beats"]
        img, aligned_hl, stat_val, stat_lbl, best_accent = _pick_aligned_beat_and_image(bp, pub_dir)
        best_headline = aligned_hl or _normalize_display_numbers(ch)

        text_blob = ch + " " + " ".join(
            f"{b.get('headline', '')} {b.get('statLabel', '')} {b.get('statSub', '')}"
            for _, b in bp
        )

        score = 0
        # Huge bonus if chapter has BOTH its own image AND a concrete number
        if img:
            score += 35
            if any(_has_human_photo_prompt(b) for _, b in bp):
                score += 10  # Human-presence thumbnails consistently earn higher CTR than empty buildings
        if stat_val:
            score += 25
            if "%" in stat_val or "％" in stat_val or "億" in stat_val or "兆" in stat_val:
                score += 10
            if stat_val.startswith("-"):  # Contrarian drop / crash grabs attention
                score += 8

        # Hot entity bonus
        for _, patterns, w in HOT_ENTITY_KEYWORDS:
            if any(p in text_blob for p in patterns):
                score += w

        # Slight preference for lead stories & high-emotion verbs
        if idx <= 2:
            score += 6
        if any(w in text_blob for w in ("重挫", "暴跌", "飆漲", "重罰", "新高", "封殺", "黑名單", "逼近", "狂賣", "升息")):
            score += 12

        scored_groups.append({
            "score": score,
            "idx": idx,
            "chapter": _normalize_display_numbers(ch),
            "headline": best_headline,
            "stat_value": stat_val,
            "stat_label": stat_lbl,
            "image": img,
            "accent": best_accent,
            "beats": bp,
        })

    scored_groups.sort(key=lambda x: -x["score"])
    hero = scored_groups[0]

    # Pick an image fallback if top story somehow lacked one
    hero_img = hero["image"]
    if not hero_img:
        for sg in scored_groups[1:]:
            if sg["image"]:
                hero_img = sg["image"]
                break
    if not hero_img:
        hero_img = "brand_coffee.jpg"

    # Split hero headline cleanly into 2 short punchy lines (<= 8 chars each)
    line1, line2 = _split_two_punchy_lines(hero["chapter"], hero["headline"])

    # Pick 2 diverse secondary chapters (different from hero)
    secondary: List[str] = []
    for sg in scored_groups[1:]:
        if sg["chapter"] == hero["chapter"]:
            continue
        label = sg["chapter"]
        if len(label) > 13:
            label = sg["headline"][:13]
        secondary.append(label)
        if len(secondary) >= 2:
            break

    # Kicker: short context line above giant headline
    kicker = hero["chapter"]
    if kicker == line1 + line2 or kicker in (line1, line2):
        # Use episode-level context instead of repeating headline
        kicker = "今日頭條焦點"
        for _, b in hero["beats"]:
            badge = _clean_text(b.get("badge", ""))
            if badge and badge != kicker and len(badge) <= 14:
                kicker = badge
                break

    return {
        "chapter": hero["chapter"],
        "kicker": kicker[:14],
        "line1": line1,
        "line2": line2,
        "stat_value": hero["stat_value"],
        "stat_label": hero["stat_label"],
        "image": hero_img,
        "accent": hero["accent"],
        "secondary": secondary,
        "all_ranked": scored_groups,
    }


_PROTECTED_TERMS = (
    "台積電", "輝達", "美光", "特斯拉", "馬斯克", "黃仁勳", "聯準會", "日本央行", "證交會",
    "申報", "延後", "季報", "財報", "半導體", "記憶體", "無人車",
    "那斯達克", "標普500", "費城半導體", "道瓊", "台股", "美股", "日圓", "晶片",
    "OpenAI", "Anthropic", "SpaceX", "Cybercab", "NVIDIA", "TSMC", "TikTok", "DeepSeek", "ADR", "GTA 6",
)


def _split_two_punchy_lines(chapter: str, headline: str) -> Tuple[str, str]:
    """Split a Chinese headline into two visually balanced high-impact lines without breaking proper nouns."""
    src = headline if (6 <= len(headline) <= 18) else chapter
    src = re.sub(r"[，。、；：！？]$", "", src.strip())

    # 1. Prefer natural punctuation separators (including middle dot ・ / ·)
    for sep in ("・", "·", "！", "？", "：", "，", "、", "｜", "／", " "):
        if sep in src:
            a, b = src.split(sep, 1)
            a, b = a.strip(), b.strip()
            if 2 <= len(a) <= 11 and 2 <= len(b) <= 11:
                return a, b

    if len(src) <= 8:
        return src, ""

    # 2. Smart semantic split points for Chinese news headlines
    split_triggers = (
        "為何", "竟然", "居然", "突然", "強制", "正式", "首度", "緊急", "豪捐", "砍價",
        "創", "逼", "重挫", "暴跌", "大漲", "逆紅", "收黑", "飆", "遭", "引爆", "重罰",
        "封殺", "致函", "聯手", "擬改", "守住", "衝上", "狂賣", "升息", "降息",
    )
    for trig in split_triggers:
        pos = src.find(trig)
        if 3 <= pos <= 10 and 2 <= len(src) - pos <= 10:
            return src[:pos], src[pos:]

    # 3. Balanced fallback that never splits ASCII tokens or protected proper nouns
    forbidden = set()
    for m in re.finditer(r"[A-Za-z0-9.+%\-]+", src):
        for k in range(m.start() + 1, m.end()):
            forbidden.add(k)
    for term in _PROTECTED_TERMS:
        start = 0
        while True:
            idx = src.find(term, start)
            if idx == -1:
                break
            for k in range(idx + 1, idx + len(term)):
                forbidden.add(k)
            start = idx + 1

    mid = (len(src) + 1) // 2
    candidates = [i for i in range(2, len(src) - 1) if i not in forbidden]
    if candidates:
        best = min(candidates, key=lambda i: abs(i - mid))
        return src[:best], src[best:]
    return src[:mid], src[mid:]


def _draw_stroked_text(
    canvas: skia.Canvas,
    text: str,
    x: float,
    y: float,
    font: skia.Font,
    fill_color: int,
    stroke_color: int = skia.Color(4, 8, 18, 245),
    stroke_w: float = 10.0,
) -> None:
    # Drop shadow
    p_shadow = skia.Paint(Color=skia.Color(0, 0, 0, 170), AntiAlias=True)
    canvas.drawString(text, x + 4, y + 6, font, p_shadow)
    # Dark outer stroke for razor-sharp mobile legibility
    p_stroke = skia.Paint(
        Color=stroke_color,
        AntiAlias=True,
        Style=skia.Paint.kStroke_Style,
        StrokeWidth=stroke_w,
        StrokeJoin=skia.Paint.kRound_Join,
    )
    canvas.drawString(text, x, y, font, p_stroke)
    # Fill
    p_fill = skia.Paint(Color=fill_color, AntiAlias=True)
    canvas.drawString(text, x, y, font, p_fill)


def build_thumbnail_v4(
    date_label: str,
    hero: Dict,
    pub_dir: Path,
    out_path: Path,
) -> Path:
    """Render a 1280x720 high-CTR magazine-style thumbnail with Skia.

    Key upgrades over v3:
    - Bright focal photo on the right, deep gradient readability on the left.
    - Single focal story (photo + headline + big stat all match 100%).
    - Giant 2-tone headline with dark outline + shadow (readable at 280px mobile width).
    - Bottom-right 310x105px kept completely clear for YouTube's duration badge.
    """
    W, H = 1280, 720
    surface = skia.Surface(W, H)
    canvas = surface.getCanvas()
    canvas.clear(skia.Color(8, 13, 28))

    # 1. Background hero image (cover-fit, shifted slightly right so subject shines)
    img_path = pub_dir / hero.get("image", "brand_coffee.jpg")
    if not img_path.exists():
        img_path = pub_dir / "brand_coffee.jpg"
    img = skia.Image.open(str(img_path))
    if img is not None:
        iw, ih = img.width(), img.height()
        scale = max(W / iw, H / ih) * 1.06
        dw, dh = iw * scale, ih * scale
        # Bias image right by +90px (clamped) so focal point sits in brighter right half
        dx = min(0.0, max(W - dw, (W - dw) / 2.0 + 95.0))
        dy = (H - dh) / 2.0
        canvas.drawImageRect(
            img,
            skia.Rect.MakeXYWH(dx, dy, dw, dh),
            skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear),
        )

    # 2. Asymmetric horizontal gradient: dark readable left -> vivid bright right
    grad_h = skia.GradientShader.MakeLinear(
        points=[(0.0, 0.0), (W, 0.0)],
        colors=[
            skia.Color(6, 11, 24, 245),
            skia.Color(8, 14, 30, 228),
            skia.Color(10, 17, 36, 155),
            skia.Color(10, 17, 36, 38),
        ],
        positions=[0.0, 0.44, 0.68, 1.0],
    )
    canvas.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Shader=grad_h))

    # Subtle bottom scrim for secondary news strip (keeps top-right bright)
    grad_b = skia.GradientShader.MakeLinear(
        points=[(0.0, H - 170.0), (0.0, float(H))],
        colors=[skia.Color(6, 11, 24, 0), skia.Color(6, 11, 24, 215)],
    )
    canvas.drawRect(skia.Rect.MakeXYWH(0, H - 170, W, 170), skia.Paint(Shader=grad_b))

    # Left vertical accent bar (editorial news signature)
    accent_bar_color = skia.Color(250, 204, 21)  # vivid gold
    canvas.drawRect(skia.Rect.MakeXYWH(0, 0, 16, H), skia.Paint(Color=accent_bar_color))

    tf = load_cjk_typeface()
    f_brand = skia.Font(tf, 28)
    f_kicker = skia.Font(tf, 40)
    f_stat_val = skia.Font(tf, 54)
    f_stat_lbl = skia.Font(tf, 28)
    f_sec = skia.Font(tf, 30)

    # 3. Top-left compact brand & date pill
    short_date = date_label.replace("2026.", "").replace("2025.", "").replace("2027.", "")
    pill_text = f"{BRAND_NAME}  •  {short_date}"
    tw_pill = f_brand.measureText(pill_text)
    pill_w = tw_pill + 62
    pill_rect = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(52, 42, pill_w, 54), 12, 12)
    canvas.drawRRect(pill_rect, skia.Paint(Color=skia.Color(15, 23, 42, 220), AntiAlias=True))
    canvas.drawRRect(
        pill_rect,
        skia.Paint(Color=skia.Color(250, 204, 21, 220), AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=2.5),
    )
    # Red live dot (drawn geometrically - zero tofu risk)
    canvas.drawCircle(78, 69, 7.5, skia.Paint(Color=skia.Color(239, 68, 68), AntiAlias=True))
    canvas.drawString(pill_text, 98, 79, f_brand, skia.Paint(Color=skia.Color(248, 250, 252), AntiAlias=True))

    # 4. Kicker (context subtitle)
    kicker = hero.get("kicker") or "今日頭條焦點"
    _draw_stroked_text(
        canvas,
        kicker,
        54,
        168,
        f_kicker,
        fill_color=skia.Color(56, 189, 248),
        stroke_w=6.0,
    )

    # 5. Giant 2-tone headline (white line 1, vivid yellow line 2)
    line1 = hero.get("line1", "")
    line2 = hero.get("line2", "")
    max_len = max(len(line1), len(line2), 1)
    hl_size = 104 if max_len <= 7 else (92 if max_len <= 9 else 80)
    f_hl = skia.Font(tf, hl_size)
    # Ensure width fits within left 840px cleanly
    while max(f_hl.measureText(line1), f_hl.measureText(line2)) > 840 and hl_size > 62:
        hl_size -= 4
        f_hl = skia.Font(tf, hl_size)

    y1 = 278
    _draw_stroked_text(canvas, line1, 52, y1, f_hl, fill_color=skia.Color(255, 255, 255), stroke_w=12.0)
    y_after_hl = y1 + 32
    if line2:
        y2 = y1 + int(hl_size * 1.14)
        _draw_stroked_text(canvas, line2, 52, y2, f_hl, fill_color=skia.Color(253, 224, 71), stroke_w=12.0)
        y_after_hl = y2 + 34

    # 6. Single punchy stat callout badge (if available)
    stat_val = (hero.get("stat_value") or "").strip()
    stat_lbl = (hero.get("stat_label") or "").strip()
    if stat_val:
        is_neg = stat_val.startswith("-") or stat_val.startswith("−")
        badge_bg = skia.Color(220, 38, 38, 240) if is_neg else skia.Color(250, 204, 21, 245)
        badge_fg = skia.Color(255, 255, 255) if is_neg else skia.Color(15, 23, 42)

        vw = f_stat_val.measureText(stat_val)
        box_w = vw + 48
        box_h = 84
        by = min(y_after_hl + 10, 485)
        b_rrect = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(52, by, box_w, box_h), 16, 16)
        canvas.drawRRect(b_rrect, skia.Paint(Color=badge_bg, AntiAlias=True))
        canvas.drawString(stat_val, 76, by + 60, f_stat_val, skia.Paint(Color=badge_fg, AntiAlias=True))

        # Concise caption beside stat badge (only if it doesn't repeat headline)
        if stat_lbl and stat_lbl not in (line1 + line2) and len(stat_lbl) <= 16:
            lbl_x = 52 + box_w + 22
            if lbl_x + f_stat_lbl.measureText(stat_lbl) < 920:
                _draw_stroked_text(
                    canvas,
                    stat_lbl,
                    lbl_x,
                    by + 53,
                    f_stat_lbl,
                    fill_color=skia.Color(241, 245, 249),
                    stroke_w=5.0,
                )

    # 7. Bottom-left secondary highlights bar (STRICTLY ends before X=940 to avoid YT duration overlay!)
    sec_items = hero.get("secondary") or []
    if sec_items:
        sec_text = "  •  ".join(sec_items[:2])
        while f_sec.measureText(sec_text) > 840 and len(sec_text) > 10:
            sec_text = sec_text[:-1]
        # Accent chevron bar
        canvas.drawRRect(
            skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(52, H - 72, 8, 34), 4, 4),
            skia.Paint(Color=skia.Color(56, 189, 248), AntiAlias=True),
        )
        _draw_stroked_text(
            canvas,
            sec_text,
            74,
            H - 44,
            f_sec,
            fill_color=skia.Color(226, 232, 240),
            stroke_w=5.0,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    surface.makeImageSnapshot().save(str(out_path), skia.kPNG)
    return out_path


def _build_engagement_question(hero: Dict, script_data: Dict) -> str:
    """Generate a natural daily pinned/description question to drive comments."""
    ch = hero.get("chapter", "")
    blob = ch + " " + script_data.get("episode_summary", "")
    if any(k in blob for k in ("日本央行", "日本升息", "日央", "日圓")):
        return "日本升息創近年新高，你覺得接下來日圓會一路升值，還是去日本旅遊／換匯可以再等等？歡迎在留言區分享你的看法！"
    if any(k in blob for k in ("美光", "輝達", "台積電", "AI", "晶片")):
        return "今天科技與半導體族群波動很大，你對接下來 AI 與記憶體供應鏈怎麼看？歡迎在留言區聊聊！"
    if any(k in blob for k in ("聯準會", "Fed", "降息", "點陣圖", "通膨")):
        return "聯準會政策風向牽動全球股市，你覺得今年利率會怎麼走？歡迎留言分享你的觀察！"
    if any(k in blob for k in ("關稅", "封殺", "黑名單", "貿易戰")):
        return "新一輪科技與貿易管制升溫，你覺得對台灣供應鏈是轉單利多還是風險？留言告訴我們你的想法！"
    return f"今天聊到的「{ch}」跟幾則國際焦點，哪一則最讓你意外？歡迎在留言區跟 Peggy 和 Eric 一起討論！"


def build_seo_metadata(
    date_str: str,
    script_data: Dict,
    final_beats: List[Dict],
    chapters: List[str],
    hero: Dict,
) -> Dict:
    """Build CTR-optimized YouTube title, description, tags, and pinned comment draft."""
    date_base = date_str[:10]
    is_special = len(date_str) > 10
    dt = datetime.date.fromisoformat(date_base)
    full_date_dot = f"{dt.year}.{dt.month:02d}.{dt.day:02d}"
    wd = WEEKDAYS_ZH[dt.weekday()]

    ep_title = _normalize_display_numbers(script_data.get("episode_title", ""))
    suffix = f"｜{full_date_dot} {BRAND_NAME}"
    # Keep YouTube title crisp (<= 78 chars ideal so mobile/desktop never cut off awkwardly)
    if is_special:
        yt_title = f"{ep_title[:56]}｜{full_date_dot} {BRAND_NAME} 特別報導"
    else:
        if ep_title and len(ep_title) + len(suffix) <= 78:
            yt_title = f"{ep_title}{suffix}"
        else:
            # Synthesize a crisp, cross-segment CTR title (Lead finance/tech + 1 lifestyle/Asia mass-appeal story + top runners-up)
            all_ranked = hero.get("all_ranked") or []
            total_ch = max(1, len(all_ranked))
            parts: List[str] = []
            hero_hook = _normalize_display_numbers((hero.get("line1", "") + hero.get("line2", "")).strip())
            if hero_hook:
                parts.append(hero_hook)

            def _try_add(cand: str) -> bool:
                c = _normalize_display_numbers((cand or "").strip())
                if not c or any(c[:4] in p or p[:4] in c for p in parts):
                    return False
                if sum(len(p) for p in parts) + len(c) + len(suffix) + 6 > 78:
                    return False
                parts.append(c)
                return True

            # Guarantee at least 1 strong TSMC / NVIDIA / SpaceX hook if present in episode
            for sg in all_ranked[1:]:
                ch_c = sg["chapter"]
                if any(k in ch_c for k in ("台積電", "輝達", "星艦", "SpaceX", "特斯拉", "美光")):
                    if _try_add(ch_c):
                        break

            # Guarantee 1 mass-appeal Asia / lifestyle / consumer story from back half of episode (broadens CTR beyond pure traders)
            back_half = [sg for sg in all_ranked[1:] if sg.get("idx", 0) >= int(total_ch * 0.5)]
            for sg in back_half:
                if _try_add(sg["chapter"]):
                    break

            # Fill remaining space up to 4 stories from highest-ranked diverse chapters
            for sg in all_ranked[1:]:
                if len(parts) >= 4:
                    break
                _try_add(sg["chapter"])

            if parts:
                lead = parts[0] + "！" + "、".join(parts[1:]) if len(parts) > 1 else parts[0]
                yt_title = f"{lead}{suffix}"
            else:
                yt_title = f"{date_base} 國際財經科技早報{suffix}"

    if len(yt_title) > 95:
        yt_title = yt_title[:95]

    tags = extract_dynamic_tags(script_data, final_beats, max_tags=16)

    # Top 3 hashtags shown above YouTube video title
    top_hashtags = [f"#{t.replace(' ', '')}" for t in tags[:2]] + [f"#{BRAND_NAME}"]
    question = _build_engagement_question(hero, script_data)

    spotify_url = os.getenv("SPOTIFY_SHOW_URL", "").strip()
    apple_url = os.getenv("APPLE_PODCAST_URL", "").strip()
    listen_url = os.getenv("PODCAST_LISTEN_URL", "https://cheyuan1115.github.io/tesla-morning-radio/listen.html").strip()
    support_url = os.getenv("SUPPORT_URL", "https://buymeacoffee.com/EricChen1115").strip()
    rss_url = os.getenv("PODCAST_RSS_URL", "").strip() or DEFAULT_RSS_URL

    listen_lines = [
        f"🔔 訂閱 YouTube（每天早上 7 點前準時上片）：{YT_CHANNEL_URL}?sub_confirmation=1",
    ]
    if spotify_url:
        listen_lines.append(f"🎧 Spotify 同步收聽：{spotify_url}")
    if apple_url:
        listen_lines.append(f"🎙️ Apple Podcasts 收聽：{apple_url}")
    if listen_url:
        listen_lines.append(f"🌐 全平台收聽／網頁播放器：{listen_url}")
    if support_url:
        listen_lines.append(f"☕ 請我們喝杯早安咖啡（支持節目持續免費更新）：{support_url}")
    if not spotify_url and not apple_url:
        listen_lines.append(f"🎧 Podcast 通勤純聽版（Spotify / Apple Podcasts 搜尋《{BRAND_NAME}》）")
        listen_lines.append(f"📡 Podcast RSS：{rss_url}")

    header_tag = "特別報導" if is_special else f"{date_base}（週{wd}）國際財經科技早報"
    desc_text = (
        f"☕ {BRAND_NAME}｜{header_tag}\n"
        "每天早上 7 點前準時更新！25 分鐘雙人輕鬆對談，陪你通勤掌握昨夜美股、全球政經與 AI 科技焦點（零政治口水）。\n\n"
        f"💬 今日互動話題：{question}\n\n"
        f"📝 本集摘要：\n{script_data.get('episode_summary', '')}\n\n"
        "📌 本集章節時間軸：\n"
        + "\n".join(chapters)
        + "\n\n"
        + "\n".join(listen_lines)
        + "\n\n"
        + " ".join(top_hashtags)
    )

    return {
        "title": yt_title,
        "description": desc_text,
        "tags": tags,
        "pinned_comment": f"💬 {question}\n\n（如果喜歡這種每天早上無政治口水的國際財經科技早報，歡迎按讚＋訂閱，明天早上 7 點前見！）",
    }


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Generate v4 high-CTR thumbnail & SEO metadata from storyboard_v3.json")
    parser.add_argument("--storyboard", required=True, help="Path to storyboard_v3.json")
    parser.add_argument("--script", required=True, help="Path to YYYY-MM-DD_agent_script.json")
    parser.add_argument("--public-dir", required=True, help="Path to yt_video/public directory")
    parser.add_argument("--date", required=True, help="Date string YYYY-MM-DD")
    parser.add_argument("--out-thumb", required=True, help="Output PNG path")
    parser.add_argument("--out-seo-json", default="", help="Optional output JSON path for title/desc/tags")
    args = parser.parse_args()

    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    script_data = json.loads(Path(args.script).read_text(encoding="utf-8"))
    pub_dir = Path(args.public_dir)
    beats = sb.get("beats", [])

    # Build chapters list
    seen_ch = []
    chapters = []
    for b in beats:
        ch = b.get("chapter", "")
        if ch and ch not in seen_ch:
            seen_ch.append(ch)
            t = int(round(float(b.get("start", 0))))
            m, s = divmod(t, 60)
            ts = "00:00" if not chapters else f"{m:02d}:{s:02d}"
            chapters.append(f"{ts} {ch}")

    hero = select_hero_story(beats, script_data, pub_dir)
    build_thumbnail_v4(sb.get("dateLabel", args.date), hero, pub_dir, Path(args.out_thumb))
    seo = build_seo_metadata(args.date, script_data, beats, chapters, hero)

    if args.out_seo_json:
        Path(args.out_seo_json).write_text(
            json.dumps({"hero": {k: v for k, v in hero.items() if k != "all_ranked"}, "seo": seo}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(f"[seo_thumb] Hero chapter : {hero['chapter']} (img={hero['image']}, stat={hero['stat_value']})")
    print(f"[seo_thumb] Thumbnail    : {args.out_thumb}")
    print(f"[seo_thumb] Title        : {seo['title']}")
    print(f"[seo_thumb] Tags ({len(seo['tags'])})   : {', '.join(seo['tags'])}")


if __name__ == "__main__":
    main()
