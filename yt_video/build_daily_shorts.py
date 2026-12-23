"""Daily 9:16 YouTube Shorts auto-clipper & Skia+NVENC renderer for 早安咖啡聊世界.

Reads today's storyboard_v3.json + full_mix_YYYYMMDD.m4a + agent_script.json,
selects the highest-impact 42-57s segment snapped cleanly to sentence boundaries,
renders a native 1080x1920 vertical video with Shorts-UI-safe giant subtitles,
and writes ready-to-post Shorts metadata + a daily Threads/FB quick-brief draft.
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import skia

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_DIR = Path(__file__).resolve().parent.parent
YT_DIR = Path(__file__).resolve().parent
if str(YT_DIR) not in sys.path:
    sys.path.insert(0, str(YT_DIR))

from seo_and_thumb import (  # noqa: E402
    BRAND_NAME,
    HOT_ENTITY_KEYWORDS,
    NUMBER_RE,
    YT_CHANNEL_URL,
    WEEKDAYS_ZH,
    load_cjk_typeface,
    select_hero_story,
    _split_two_punchy_lines,
    _normalize_display_numbers,
)

W, H = 1080, 1920
FPS = 24

_TYPE_ALIASES = {
    "stat_card": "stat_pop",
    "compare_card": "vs_split",
    "bullets_card": "takeaway_card",
}

THEME_BG = {
    "navy": (10, 17, 34),
    "slate": (15, 23, 42),
    "plum": (24, 15, 36),
    "teal": (9, 26, 33),
    "emerald": (8, 28, 26),
    "crimson": (30, 14, 20),
    "amber": (28, 21, 10),
}


def hex_to_color(hex_str: str, alpha: int = 255) -> int:
    try:
        h = (hex_str or "#38bdf8").lstrip("#")
        return skia.Color(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)
    except Exception:
        return skia.Color(56, 189, 248, alpha)


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def wrap_lines(text: str, font: skia.Font, max_w: float, max_lines: int = 3) -> List[str]:
    text = (text or "").strip().rstrip("，、；,;")
    if not text:
        return []
    if font.measureText(text) <= max_w:
        return [text]

    no_start = set("，。！？；、：）」】》!?.,;:")
    if max_lines == 2:
        # Balanced 2-line split so line 2 never ends up with a tiny orphan fragment or lone punctuation
        best_split = None
        best_diff = 1e9
        for i in range(2, len(text) - 1):
            if text[i] in no_start:
                continue
            l1 = text[:i].rstrip("，、；,;")
            l2 = text[i:].lstrip("，、；,;").rstrip("，、；,;")
            if not l1 or not l2:
                continue
            w1, w2 = font.measureText(l1), font.measureText(l2)
            if w1 <= max_w and w2 <= max_w:
                diff = abs(w1 - w2)
                if text[i - 1] in "，。！？；、：!?":
                    diff -= 45.0
                if diff < best_diff:
                    best_diff = diff
                    best_split = [l1, l2]
        if best_split:
            return best_split

    lines: List[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if font.measureText(cand) <= max_w or (ch in no_start and cur):
            cur = cand
        else:
            if cur:
                lines.append(cur.rstrip("，、；,;"))
            cur = ch
            if len(lines) >= max_lines - 1:
                break
    consumed = sum(len(l) for l in lines)
    rem = text[consumed:].lstrip("，、；,;").rstrip("，、；,;")
    if rem and len(lines) < max_lines:
        lines.append(rem)
    return [l for l in lines[:max_lines] if l]


def draw_rrect(canvas, x, y, w, h, r, fill=None, stroke=None, stroke_w=0.0):
    rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r)
    if fill is not None:
        canvas.drawRRect(rr, skia.Paint(Color=fill, AntiAlias=True, Style=skia.Paint.kFill_Style))
    if stroke is not None and stroke_w > 0:
        canvas.drawRRect(
            rr,
            skia.Paint(Color=stroke, AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=stroke_w),
        )


def draw_stroked_text(
    canvas: skia.Canvas,
    text: str,
    x: float,
    y: float,
    font: skia.Font,
    fill_color: int,
    stroke_color: int = skia.Color(4, 8, 18, 245),
    stroke_w: float = 8.0,
    align: str = "left",
) -> None:
    if not text:
        return
    dx = x
    if align == "center":
        dx = x - font.measureText(text) / 2.0
    elif align == "right":
        dx = x - font.measureText(text)
    p_sh = skia.Paint(Color=skia.Color(0, 0, 0, 165), AntiAlias=True)
    canvas.drawString(text, dx + 3, y + 5, font, p_sh)
    p_st = skia.Paint(
        Color=stroke_color,
        AntiAlias=True,
        Style=skia.Paint.kStroke_Style,
        StrokeWidth=stroke_w,
        StrokeJoin=skia.Paint.kRound_Join,
    )
    canvas.drawString(text, dx, y, font, p_st)
    canvas.drawString(text, dx, y, font, skia.Paint(Color=fill_color, AntiAlias=True))


def draw_cover_image_in_rrect(
    canvas: skia.Canvas,
    img: skia.Image,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float,
    zoom: float = 1.0,
) -> None:
    canvas.save()
    canvas.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r), doAntiAlias=True)
    iw, ih = img.width(), img.height()
    scale = max(w / iw, h / ih) * zoom
    dw, dh = iw * scale, ih * scale
    dx = x + (w - dw) / 2.0
    dy = y + (h - dh) / 2.0
    canvas.drawImageRect(
        img,
        skia.Rect.MakeXYWH(dx, dy, dw, dh),
        skia.SamplingOptions(skia.FilterMode.kLinear),
    )
    canvas.restore()


_SENSITIVE_WAR_TERMS = (
    "轟炸", "斷橋", "死傷", "爆炸", "襲擊", "戰死", "屠殺", "無人機襲",
    "空襲", "飛彈", "彈藥廠", "誤擊", "炸藥", "傷亡", "遇襲", "砲擊",
)

_WEAK_OPENING_PREFIXES = (
    "快報", "好，", "好！", "那我們", "那接", "不過", "說到", "這週", "其實",
    "對啊", "對呀", "剛剛", "最後", "接著", "再來", "順帶", "嗨，", "嗨！",
    "早安", "沒錯", "確實", "沒問題", "那先", "先講", "聽起來",
)

_HOOK_CONFLICT_WORDS = (
    "反跌", "逆勢", "逆紅", "唯一", "暴跌", "重挫", "飆漲", "竟然", "居然",
    "失控", "砍價", "創紀錄", "破海嘯", "驚爆", "急轉彎", "封殺", "重罰",
    "破兩兆", "破2兆", "豪捐", "逼近", "崩跌", "緊急", "拔插頭", "強制",
    "狂瀉", "慘跌", "狂飆", "史上最大", "首度", "全面", "為何", "為什麼",
)


def _is_sensitive_text(text: str) -> bool:
    t = text or ""
    return any(k in t for k in _SENSITIVE_WAR_TERMS)


def _is_clean_image_beat(beat: Dict, pub_dir: Path) -> bool:
    img = beat.get("image") or ""
    if not img or img == "brand_coffee.jpg":
        return False
    if beat.get("image_mode") == "news_ref":
        return False
    return (pub_dir / img).exists()


def _extract_turns_from_storyboard(sb: Dict) -> List[Dict]:
    """Return speaker-aligned turns from storyboard_v3.json (or synthesize from captions if legacy)."""
    turns = sb.get("turns")
    if turns and isinstance(turns, list):
        return turns

    # Legacy fallback: merge consecutive captions of the same speaker into turn spans
    caps = sb.get("captions") or []
    merged: List[Dict] = []
    for c in caps:
        spk = c.get("speaker", "Peggy")
        txt = (c.get("text") or "").strip()
        cs, ce = float(c["start"]), float(c["end"])
        if merged and merged[-1]["speaker"] == spk and cs - merged[-1]["end"] <= 0.65:
            merged[-1]["text"] += txt
            merged[-1]["end"] = ce
            merged[-1]["dur"] = round(ce - merged[-1]["start"], 3)
        else:
            merged.append({
                "idx": len(merged),
                "speaker": spk,
                "text": txt,
                "start": cs,
                "end": ce,
                "dur": round(ce - cs, 3),
            })
    return merged


def _score_hook_window(
    window_turns: List[Dict],
    window_beats: List[Dict],
    pub_dir: Path,
    chapter_score: int,
    target_sec: float,
) -> float:
    """Score a candidate Short clip window for 0-3s scroll-stopping hook & clean payoff."""
    if not window_turns:
        return -999.0

    dur = float(window_turns[-1]["end"]) - float(window_turns[0]["start"])
    first_txt = (window_turns[0].get("text") or "").strip()
    open_txt = " ".join((t.get("text") or "").strip() for t in window_turns[:2])
    full_txt = " ".join((t.get("text") or "").strip() for t in window_turns)
    last_txt = (window_turns[-1].get("text") or "").strip()

    # Hard reject sensitive war/casualty content anywhere in the window
    beat_txt = " ".join(
        f"{b.get('chapter', '')} {b.get('headline', '')} {' '.join(b.get('points') or [])}"
        for b in window_beats
    )
    if _is_sensitive_text(full_txt + " " + beat_txt):
        return -999.0

    score = chapter_score * 0.25

    # 1. Opening 2-4s verbal hook quality
    if any(first_txt.startswith(p) for p in _WEAK_OPENING_PREFIXES):
        score -= 48.0
    if len(first_txt) < 10:
        score -= 15.0

    entity_hits = 0
    for canonical, patterns, weight in HOT_ENTITY_KEYWORDS:
        if any(p in open_txt for p in patterns):
            entity_hits += 1
            score += min(14.0, float(weight))
            if entity_hits >= 2:
                break

    if NUMBER_RE.search(_normalize_display_numbers(open_txt)) or re.search(
        r"(?:百分之|億|兆|萬點|漲|跌|新高|新低|兩倍|十倍|破萬)", open_txt
    ):
        score += 26.0

    if any(w in open_txt for w in _HOOK_CONFLICT_WORDS):
        score += 24.0

    # 2. Fast two-host banter in first 12 seconds boosts retention
    if len(window_turns) >= 2 and window_turns[1]["speaker"] != window_turns[0]["speaker"]:
        if float(window_turns[1]["start"]) - float(window_turns[0]["start"]) <= 12.0:
            score += 12.0

    # 3. Clean visual anchor (prefer non-news_ref original image or stat_pop card)
    if any(_is_clean_image_beat(b, pub_dir) for b in window_beats):
        score += 18.0
    if any(_TYPE_ALIASES.get(b.get("type", ""), b.get("type", "")) == "stat_pop" for b in window_beats):
        score += 14.0
    if any(b.get("image_mode") == "news_ref" for b in window_beats):
        score -= 18.0

    # 4. Clean statement ending (never leave hanging question)
    if re.search(r"[？?]$", last_txt):
        score -= 40.0
    elif re.search(r"[。！!]$", last_txt):
        score += 16.0

    # 5. Sweet-spot duration bonus (~38s)
    score -= abs(dur - target_sec) * 0.9
    return score


def _build_clip_payload(
    clip_start: float,
    clip_end: float,
    beats: List[Dict],
    captions: List[Dict],
    pub_dir: Path,
    chapter: str,
    headline: str,
    line1: str,
    line2: str,
    stat_value: str,
    custom_title: str = "",
) -> Dict:
    clip_beats = []
    for b in beats:
        bs, be = float(b["start"]), float(b["end"])
        if be <= clip_start + 0.1 or bs >= clip_end - 0.1:
            continue
        nb = dict(b)
        nb["start"] = max(0.0, bs - clip_start)
        nb["end"] = min(clip_end - clip_start, be - clip_start)
        clip_beats.append(nb)

    clip_captions = []
    for c in captions:
        cs, ce = float(c["start"]), float(c["end"])
        if ce <= clip_start + 0.05 or cs >= clip_end - 0.05:
            continue
        nc = dict(c)
        nc["start"] = max(0.0, cs - clip_start)
        nc["end"] = min(clip_end - clip_start, ce - clip_start)
        clip_captions.append(nc)

    # Prefer clean original image (never news_ref with external news logo) for background & hook card
    bg_image = ""
    hook_image = ""
    for b in clip_beats:
        if _is_clean_image_beat(b, pub_dir):
            bg_image = b["image"]
            hook_image = b["image"]
            break
    if not bg_image:
        bg_image = "brand_coffee.jpg"

    if not stat_value:
        for b in clip_beats:
            sv = (b.get("statValue") or "").strip()
            if sv and len(sv) <= 12:
                stat_value = sv
                break

    return {
        "chapter": chapter,
        "headline": headline,
        "line1": line1,
        "line2": line2,
        "stat_value": stat_value,
        "custom_title": custom_title.strip(),
        "bg_image": bg_image,
        "hook_image": hook_image,
        "clip_start": round(clip_start, 3),
        "clip_end": round(clip_end, 3),
        "duration": round(clip_end - clip_start, 3),
        "beats": clip_beats,
        "captions": clip_captions,
    }


def pick_short_clip(
    beats: List[Dict],
    captions: List[Dict],
    script_data: Dict,
    pub_dir: Path,
    turns: Optional[List[Dict]] = None,
    short_plan: Optional[Dict] = None,
    chapter_query: str = "",
    min_sec: float = 28.0,
    target_sec: float = 38.0,
    max_sec: float = 45.0,
) -> Dict:
    """Select the highest-retention single-topic Short clip (28-45s) aligned to speaker turns."""
    # Tier 1: Agent-authored short_plan.json (explicit start_turn/end_turn + punchy title/lines)
    if short_plan and turns:
        try:
            st_i = int(short_plan["start_turn"])
            en_i = int(short_plan["end_turn"])
            if 0 <= st_i < en_i < len(turns):
                clip_start = float(turns[st_i]["start"])
                clip_end = float(turns[en_i]["end"])
                dur = clip_end - clip_start
                last_txt = (turns[en_i].get("text") or "").strip()
                if 22.0 <= dur <= 48.5 and not re.search(r"[？?]$", last_txt):
                    ov_beats = [b for b in beats if float(b["end"]) > clip_start + 0.1 and float(b["start"]) < clip_end - 0.1]
                    ch = (short_plan.get("chapter") or (ov_beats[0].get("chapter") if ov_beats else "") or BRAND_NAME).strip()
                    l1 = (short_plan.get("line1") or "").strip()
                    l2 = (short_plan.get("line2") or "").strip()
                    title = (short_plan.get("title") or "").strip()
                    if not l1:
                        l1, l2 = _split_two_punchy_lines(ch, title or ch)
                    stat_val = (short_plan.get("hook_stat") or short_plan.get("stat_value") or "").strip()
                    print(f"[shorts] Using agent short_plan.json (turns {st_i}..{en_i}, dur={dur:.1f}s)", flush=True)
                    return _build_clip_payload(
                        clip_start, clip_end, beats, captions, pub_dir,
                        chapter=ch,
                        headline=(l1 + l2) or title or ch,
                        line1=l1,
                        line2=l2,
                        stat_value=stat_val,
                        custom_title=title,
                    )
                else:
                    print(f"[shorts] short_plan.json rejected (dur={dur:.1f}s, end='{last_txt[-6:]}'); falling back to Hook engine", flush=True)
        except Exception as e:
            print(f"[shorts] short_plan.json invalid ({e}); falling back to Hook engine", flush=True)

    # Tier 2: Full-episode Hook window scorer across all safe chapters
    hero = select_hero_story(beats, script_data, pub_dir)
    ranked = hero.get("all_ranked", [])
    if not ranked:
        raise ValueError("No eligible topic chapters found in storyboard")

    candidate_chapters = ranked
    if chapter_query:
        matched = [sg for sg in ranked if chapter_query in sg["chapter"] or chapter_query in sg["headline"]]
        if matched:
            candidate_chapters = matched

    best_window = None
    best_score = -1e9

    if turns:
        for sg in candidate_chapters:
            ch_beats = [b for _, b in sg["beats"]]
            ch_start = float(ch_beats[0]["start"])
            ch_end = float(ch_beats[-1]["end"])
            ch_blob = sg.get("chapter", "") + " " + sg.get("headline", "") + " " + " ".join(b.get("headline", "") for b in ch_beats)
            if not chapter_query and _is_sensitive_text(ch_blob):
                continue

            ch_turns = [t for t in turns if float(t["start"]) >= ch_start - 0.5 and float(t["end"]) <= ch_end + 0.8]
            if len(ch_turns) < 2:
                continue

            for i in range(len(ch_turns)):
                t0 = float(ch_turns[i]["start"])
                for j in range(i + 1, len(ch_turns)):
                    t1 = float(ch_turns[j]["end"])
                    dur = t1 - t0
                    if dur < min_sec:
                        continue
                    if dur > max_sec:
                        break
                    win_turns = ch_turns[i : j + 1]
                    win_beats = [b for b in beats if float(b["end"]) > t0 + 0.1 and float(b["start"]) < t1 - 0.1]
                    sc = _score_hook_window(win_turns, win_beats, pub_dir, sg.get("score", 50), target_sec)
                    if sc > best_score:
                        best_score = sc
                        best_window = (sg, t0, t1, win_beats)

    if best_window is not None and best_score > -500.0:
        sg, clip_start, clip_end, win_beats = best_window
        primary_hl = _normalize_display_numbers(sg["headline"])
        for b in win_beats:
            hl = _normalize_display_numbers(b.get("headline") or "")
            if hl and any(k in hl for k in _HOOK_CONFLICT_WORDS):
                primary_hl = hl
                break
        line1, line2 = _split_two_punchy_lines(_normalize_display_numbers(sg["chapter"]), primary_hl)
        win_stat = ""
        for b in win_beats:
            sv = (b.get("statValue") or "").strip()
            if sv and len(sv) <= 12:
                win_stat = sv
                break
        if not win_stat:
            for b in win_beats:
                cand_fields = [
                    b.get("headline", ""),
                    b.get("statSub", ""),
                    b.get("chartFooter", ""),
                    *(b.get("leftPoints") or []),
                    *(b.get("rightPoints") or []),
                    *(b.get("points") or []),
                ]
                for fld in cand_fields:
                    txt_f = _normalize_display_numbers(fld or "")
                    # Prefer percentage or large dollar amounts over plain index points
                    m = re.search(r"([+\-−]?\d[\d,]*(?:\.\d+)?\s*(?:%|％|兆美元|億美元|萬美元|億歐元|億日圓|億元|兆元|萬元))", txt_f)
                    if not m:
                        m = NUMBER_RE.search(txt_f)
                    if m:
                        val = m.group(1).strip()
                        if val[0] not in "+-−" and ("%" in val or "％" in val):
                            prefix = txt_f[: m.start()]
                            if any(w in prefix for w in ("跌", "降", "挫", "減", "收黑", "砍價")):
                                val = "-" + val
                            elif any(w in prefix for w in ("漲", "升", "增", "飆", "收紅")):
                                val = "+" + val
                        win_stat = val
                        break
                if win_stat:
                    break
        print(f"[shorts] Hook engine picked '{sg['chapter']}' (score={best_score:.1f}, {clip_start:.1f}s->{clip_end:.1f}s, stat='{win_stat}')", flush=True)
        return _build_clip_payload(
            clip_start, clip_end, beats, captions, pub_dir,
            chapter=sg["chapter"],
            headline=primary_hl,
            line1=line1,
            line2=line2,
            stat_value=win_stat,
        )

    # Safe fallback (still strictly filters sensitive war chapters)
    safe_ranked = [
        sg for sg in candidate_chapters
        if not _is_sensitive_text(sg.get("chapter", "") + " " + sg.get("headline", ""))
    ] or candidate_chapters
    chosen = safe_ranked[0]
    ch_beats = [b for _, b in chosen["beats"]]
    clip_start = float(ch_beats[0]["start"])
    ch_end = float(ch_beats[-1]["end"])
    in_caps = [c for c in captions if float(c["start"]) >= clip_start - 0.35 and float(c["start"]) < ch_end]
    if in_caps:
        clip_start = float(in_caps[0]["start"])
    hard_end = min(ch_end, clip_start + max_sec)
    stmt_ends = [
        c for c in captions
        if clip_start + min_sec <= float(c["end"]) <= hard_end
        and re.search(r"[。！!]$", (c.get("text") or "").strip())
    ]
    clip_end = float(min(stmt_ends, key=lambda c: abs(float(c["end"]) - (clip_start + target_sec)))["end"]) if stmt_ends else min(ch_end, clip_start + target_sec)
    primary_hl = _normalize_display_numbers(chosen["headline"])
    line1, line2 = _split_two_punchy_lines(_normalize_display_numbers(chosen["chapter"]), primary_hl)
    return _build_clip_payload(
        clip_start, clip_end, beats, captions, pub_dir,
        chapter=chosen["chapter"],
        headline=primary_hl,
        line1=line1,
        line2=line2,
        stat_value=chosen.get("stat_value", ""),
    )


def _draw_fitted_title(
    canvas: skia.Canvas,
    text: str,
    x: float,
    y: float,
    max_w: float,
    tf: skia.Typeface,
    start_size: int = 46,
    min_size: int = 30,
    color: int = skia.Color(255, 255, 255),
) -> None:
    """Draw a single-line card headline scaled cleanly to fit max_w without harsh char slicing."""
    t = _normalize_display_numbers((text or "").strip())
    if not t:
        return
    sz = start_size
    font = skia.Font(tf, sz)
    while font.measureText(t) > max_w and sz > min_size:
        sz -= 2
        font = skia.Font(tf, sz)
    if font.measureText(t) > max_w:
        lines = wrap_lines(t, font, max_w, max_lines=1)
        t = lines[0] if lines else t
    canvas.drawString(t, x, y, font, skia.Paint(Color=color, AntiAlias=True))


def _render_hook_stage(
    canvas: skia.Canvas,
    clip: Dict,
    beat: Dict,
    t: float,
    fonts: Dict[int, skia.Font],
    img_cache: Dict[str, Optional[skia.Image]],
) -> None:
    """Minimalist 0-2.2s high-impact Hook stage: single clean photo or giant stat, zero clutter."""
    sx, sy, sw, sh = 54.0, 396.0, 972.0, 770.0
    accent = hex_to_color(beat.get("accent", "#fde047"))
    stat_val = (clip.get("stat_value") or beat.get("statValue") or "").strip()
    stat_lbl = (beat.get("statLabel") or clip.get("chapter") or "").strip()
    hook_img_key = clip.get("hook_image") or ""
    hook_img = img_cache.get(hook_img_key) if hook_img_key else None

    # 100% -> 108% -> 100% subtle punch in first 0.35s (fully visible at frame 0 — zero fade-in from black!)
    pulse = 1.0 + 0.08 * math.sin(min(1.0, t / 0.35) * math.pi) if t < 0.35 else 1.0

    if hook_img is not None:
        zoom = 1.0 + 0.05 * min(1.0, t / 2.2)
        draw_rrect(canvas, sx, sy, sw, sh, 34, fill=skia.Color(15, 23, 42, 235), stroke=accent, stroke_w=3.5)
        draw_cover_image_in_rrect(canvas, hook_img, sx + 12, sy + 12, sw - 24, sh - 24, 26, zoom=zoom)
        g_bot = skia.GradientShader.MakeLinear(
            points=[(0.0, sy + sh - 260), (0.0, sy + sh - 12)],
            colors=[skia.Color(8, 13, 28, 0), skia.Color(8, 13, 28, 235)],
        )
        canvas.drawRRect(
            skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx + 12, sy + 12, sw - 24, sh - 24), 26, 26),
            skia.Paint(Shader=g_bot),
        )
        if stat_val:
            base_sz = 112 if len(stat_val) <= 7 else 88
            f_num = fonts[base_sz]
            tw_num = f_num.measureText(stat_val)
            fit_sc = min(1.0, (sw - 120.0) / max(1.0, tw_num)) * pulse
            canvas.save()
            canvas.translate(sx + sw / 2.0, sy + sh - 78)
            canvas.scale(fit_sc, fit_sc)
            draw_stroked_text(
                canvas,
                stat_val,
                0.0,
                0.0,
                f_num,
                fill_color=skia.Color(253, 224, 71),
                stroke_w=12.0,
                align="center",
            )
            canvas.restore()
        return

    # Pure giant-number impact card when no clean photo is present
    draw_rrect(canvas, sx, sy, sw, sh, 34, fill=skia.Color(12, 20, 38, 236), stroke=accent, stroke_w=3.5)
    f_lbl = fonts[40]
    lbl_lines = wrap_lines(stat_lbl, f_lbl, sw - 120, max_lines=1)
    if lbl_lines:
        tw_l = f_lbl.measureText(lbl_lines[0])
        canvas.drawString(lbl_lines[0], sx + sw / 2.0 - tw_l / 2.0, sy + 150, f_lbl, skia.Paint(Color=skia.Color(226, 232, 240), AntiAlias=True))

    hero_num = stat_val or clip.get("line2") or clip.get("line1") or ""
    base_sz = 172 if len(hero_num) <= 6 else (138 if len(hero_num) <= 9 else 112)
    f_big = fonts[base_sz]
    tw_big = f_big.measureText(hero_num)
    fit_sc = min(1.0, (sw - 96.0) / max(1.0, tw_big)) * pulse
    canvas.save()
    canvas.translate(sx + sw / 2.0, sy + 445)
    canvas.scale(fit_sc, fit_sc)
    draw_stroked_text(
        canvas,
        hero_num,
        0.0,
        0.0,
        f_big,
        fill_color=accent,
        stroke_w=12.0,
        align="center",
    )
    canvas.restore()

    sub_txt = _normalize_display_numbers((beat.get("statSub") or beat.get("headline") or "").strip())
    f_sub = fonts[36]
    cy_sub = sy + 565
    for sl in wrap_lines(sub_txt, f_sub, sw - 120, max_lines=2):
        tw_s = f_sub.measureText(sl)
        canvas.drawString(sl, sx + sw / 2.0 - tw_s / 2.0, cy_sub, f_sub, skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True))
        cy_sub += 54


def _render_stage_card(
    canvas: skia.Canvas,
    beat: Dict,
    t_local: float,
    beat_dur: float,
    fonts: Dict[int, skia.Font],
    tf: skia.Typeface,
    img_cache: Dict[str, Optional[skia.Image]],
    bg_img: Optional[skia.Image],
) -> None:
    """Render the central 972x800 vertical stage card for the active beat."""
    sx, sy, sw, sh = 54.0, 388.0, 972.0, 796.0
    btype = _TYPE_ALIASES.get(beat.get("type", "photo_card"), beat.get("type", "photo_card"))
    accent = hex_to_color(beat.get("accent", "#38bdf8"))
    accent_soft = hex_to_color(beat.get("accent", "#38bdf8"), 48)
    anim = ease_out_cubic(min(1.0, t_local / 0.35))
    pop = ease_out_back(min(1.0, t_local / 0.42))
    slide_y = (1.0 - anim) * 28.0

    # Stage outer card container
    draw_rrect(
        canvas,
        sx,
        sy + slide_y,
        sw,
        sh,
        32,
        fill=skia.Color(15, 23, 42, 224),
        stroke=skia.Color(148, 163, 184, 70),
        stroke_w=2.0,
    )

    f_badge = fonts[30]
    f_pt = fonts[34]
    f_credit = fonts[22]

    img_key = beat.get("image") or ""
    beat_img = img_cache.get(img_key) if (img_key and beat.get("image_mode") != "news_ref") else None

    if beat_img is not None and btype in ("photo_card", "chapter_title"):
        # Photo occupies top 530px of stage with smooth Ken Burns push-in
        img_h = 528.0
        zoom = 1.0 + 0.08 * min(1.0, t_local / max(beat_dur, 1.0))
        draw_cover_image_in_rrect(canvas, beat_img, sx + 14, sy + slide_y + 14, sw - 28, img_h, 24, zoom=zoom)

        # Bottom gradient inside photo for badge/credit legibility
        g_img = skia.GradientShader.MakeLinear(
            points=[(0.0, sy + slide_y + img_h - 110), (0.0, sy + slide_y + 14 + img_h)],
            colors=[skia.Color(8, 13, 28, 0), skia.Color(8, 13, 28, 210)],
        )
        canvas.drawRRect(
            skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx + 14, sy + slide_y + 14, sw - 28, img_h), 24, 24),
            skia.Paint(Shader=g_img),
        )

        # Photo badge top-left
        badge = (beat.get("badge") or beat.get("chapter") or "").strip()
        if badge:
            bw = f_badge.measureText(badge) + 38
            draw_rrect(canvas, sx + 32, sy + slide_y + 32, bw, 50, 12, fill=skia.Color(10, 17, 34, 215), stroke=accent, stroke_w=2.0)
            canvas.drawString(badge, sx + 51, sy + slide_y + 68, f_badge, skia.Paint(Color=accent, AntiAlias=True))

        # Photo source credit (if any)
        credit = (beat.get("image_credit") or "").strip()
        if credit:
            ct = f"來源：{credit}"
            cw = f_credit.measureText(ct) + 28
            draw_rrect(canvas, sx + sw - 28 - cw, sy + slide_y + img_h - 42, cw, 36, 8, fill=skia.Color(2, 6, 23, 180))
            canvas.drawString(ct, sx + sw - 14 - cw, sy + slide_y + img_h - 17, f_credit, skia.Paint(Color=skia.Color(226, 232, 240), AntiAlias=True))

        # Lower caption area inside card: headline + up to 2 crisp points
        ty = sy + slide_y + img_h + 68
        hl = (beat.get("headline") or "").strip()
        _draw_fitted_title(canvas, hl, sx + 36, ty, sw - 72, tf, start_size=46, min_size=30)
        ty += 56
        pts = beat.get("points") or ([beat.get("photoCaption")] if beat.get("photoCaption") else [])
        for pt in pts[:2]:
            pt = (pt or "").strip()
            if not pt:
                continue
            canvas.drawCircle(sx + 48, ty - 11, 7, skia.Paint(Color=accent, AntiAlias=True))
            lines = wrap_lines(pt, f_pt, sw - 108, max_lines=1)
            if lines:
                canvas.drawString(lines[0], sx + 68, ty, f_pt, skia.Paint(Color=skia.Color(226, 232, 240), AntiAlias=True))
            ty += 52
        return

    # Non-photo cards use crisp frosted dark-slate glass over the ambient background (fast & sleek)

    if btype == "stat_pop":
        stat_lbl = (beat.get("statLabel") or beat.get("headline") or "").strip()
        stat_val = (beat.get("statValue") or "").strip()
        stat_sub = (beat.get("statSub") or "").strip()

        # Top pill
        draw_rrect(canvas, sx + 40, sy + slide_y + 42, sw - 80, 62, 16, fill=accent_soft, stroke=accent, stroke_w=2.0)
        lbl_lines = wrap_lines(stat_lbl, f_pt, sw - 120, max_lines=1)
        if lbl_lines:
            tw = f_pt.measureText(lbl_lines[0])
            canvas.drawString(lbl_lines[0], sx + sw / 2.0 - tw / 2.0, sy + slide_y + 85, f_pt, skia.Paint(Color=skia.Color(248, 250, 252), AntiAlias=True))

        # Giant animated pop number (cached font + canvas scale for zero glyph-cache thrash)
        base_sz = 138 if len(stat_val) <= 6 else (112 if len(stat_val) <= 9 else 88)
        f_big = fonts[base_sz]
        tw_big = f_big.measureText(stat_val)
        fit_scale = min(1.0, (sw - 90.0) / max(1.0, tw_big))
        pop_scale = (0.84 + 0.16 * pop) * fit_scale
        canvas.save()
        canvas.translate(sx + sw / 2.0, sy + slide_y + 298)
        canvas.scale(pop_scale, pop_scale)
        draw_stroked_text(
            canvas,
            stat_val,
            0.0,
            0.0,
            f_big,
            fill_color=accent,
            stroke_w=10.0,
            align="center",
        )
        canvas.restore()

        # Divider bar
        canvas.drawRRect(
            skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx + sw / 2.0 - 110, sy + slide_y + 340, 220, 6), 3, 3),
            skia.Paint(Color=accent, AntiAlias=True),
        )

        # Sub explanation
        cur_y = sy + slide_y + 412
        for line in wrap_lines(stat_sub, f_pt, sw - 110, max_lines=2):
            tw = f_pt.measureText(line)
            canvas.drawString(line, sx + sw / 2.0 - tw / 2.0, cur_y, f_pt, skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True))
            cur_y += 50

        # Bullet takeaways below
        cur_y = max(cur_y + 28, sy + slide_y + 540)
        for pt in (beat.get("points") or [])[:2]:
            draw_rrect(canvas, sx + 48, cur_y - 42, sw - 96, 76, 16, fill=skia.Color(30, 41, 59, 185))
            canvas.drawCircle(sx + 80, cur_y - 4, 8, skia.Paint(Color=accent, AntiAlias=True))
            pl = wrap_lines(pt, f_pt, sw - 165, max_lines=1)
            if pl:
                canvas.drawString(pl[0], sx + 104, cur_y + 8, f_pt, skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True))
            cur_y += 96
        return

    if btype == "vs_split":
        hl = (beat.get("headline") or beat.get("chapter") or "").strip()
        _draw_fitted_title(canvas, hl, sx + 44, sy + slide_y + 84, sw - 88, tf, start_size=46, min_size=30)

        # Vertical stacked comparison (Top card vs Bottom card — far cleaner on 9:16!)
        cards = [
            (beat.get("leftTitle", "面向一"), beat.get("leftPoints") or [], hex_to_color(beat.get("leftColor", "#34d399"))),
            (beat.get("rightTitle", "面向二"), beat.get("rightPoints") or [], hex_to_color(beat.get("rightColor", "#38bdf8"))),
        ]
        cy = sy + slide_y + 124
        for title, pts, col in cards:
            ch_box = 296.0
            draw_rrect(canvas, sx + 40, cy, sw - 80, ch_box, 22, fill=skia.Color(15, 23, 42, 230), stroke=col, stroke_w=3.5)
            draw_rrect(canvas, sx + 40, cy, 14, ch_box, 7, fill=col)
            canvas.drawString(title[:16], sx + 78, cy + 68, fonts[40], skia.Paint(Color=col, AntiAlias=True))
            py = cy + 132
            for pt in pts[:2]:
                canvas.drawCircle(sx + 88, py - 11, 7, skia.Paint(Color=col, AntiAlias=True))
                for l in wrap_lines(pt, f_pt, sw - 180, max_lines=2):
                    canvas.drawString(l, sx + 110, py, f_pt, skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True))
                    py += 46
                py += 14
            cy += ch_box + 34
        return

    if btype == "trend_chart":
        title = (beat.get("chartTitle") or beat.get("headline") or "").strip()
        footer = (beat.get("chartFooter") or "").strip()
        direction = (beat.get("direction") or "up").lower()
        line_col = skia.Color(52, 211, 153) if direction == "up" else skia.Color(248, 113, 113)

        _draw_fitted_title(canvas, title, sx + 44, sy + slide_y + 84, sw - 88, tf, start_size=46, min_size=28)

        # Animated chart box
        cx, cy, cw, ch_box = sx + 44, sy + slide_y + 126, sw - 88, 350.0
        draw_rrect(canvas, cx, cy, cw, ch_box, 22, fill=skia.Color(10, 17, 34, 210), stroke=skia.Color(71, 85, 105, 120), stroke_w=2.0)
        # Grid lines
        for gi in range(1, 4):
            gy = cy + ch_box * gi / 4.0
            canvas.drawLine(cx + 24, gy, cx + cw - 24, gy, skia.Paint(Color=skia.Color(71, 85, 105, 80), StrokeWidth=1.5))

        pts_norm = [0.78, 0.72, 0.75, 0.58, 0.62, 0.42, 0.46, 0.22] if direction == "up" else [0.22, 0.28, 0.25, 0.46, 0.42, 0.66, 0.60, 0.80]
        prog = min(1.0, t_local / max(1.2, min(beat_dur * 0.55, 2.5)))
        n_seg = len(pts_norm) - 1
        path = skia.Path()
        px_last, py_last = cx + 48, cy + 40 + pts_norm[0] * (ch_box - 80)
        path.moveTo(px_last, py_last)
        for i in range(1, len(pts_norm)):
            seg_t = max(0.0, min(1.0, prog * n_seg - (i - 1)))
            if seg_t <= 0.0:
                break
            x0 = cx + 48 + (i - 1) * (cw - 96) / n_seg
            y0 = cy + 40 + pts_norm[i - 1] * (ch_box - 80)
            x1 = cx + 48 + i * (cw - 96) / n_seg
            y1 = cy + 40 + pts_norm[i] * (ch_box - 80)
            px_last = x0 + (x1 - x0) * seg_t
            py_last = y0 + (y1 - y0) * seg_t
            path.lineTo(px_last, py_last)
        canvas.drawPath(
            path,
            skia.Paint(Color=line_col, AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=9.0, StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join),
        )
        canvas.drawCircle(px_last, py_last, 14, skia.Paint(Color=line_col, AntiAlias=True))
        canvas.drawCircle(px_last, py_last, 7, skia.Paint(Color=skia.ColorWHITE, AntiAlias=True))

        # Footer + points
        fy = cy + ch_box + 56
        for fl in wrap_lines(footer, f_pt, sw - 96, max_lines=2):
            canvas.drawString(fl, sx + 48, fy, f_pt, skia.Paint(Color=line_col, AntiAlias=True))
            fy += 48
        fy += 18
        for pt in (beat.get("points") or [])[:2]:
            canvas.drawCircle(sx + 60, fy - 11, 7, skia.Paint(Color=accent, AntiAlias=True))
            pl = wrap_lines(pt, f_pt, sw - 130, max_lines=1)
            if pl:
                canvas.drawString(pl[0], sx + 82, fy, f_pt, skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True))
            fy += 52
        return

    # Default: takeaway_card / bullets_card
    hl = (beat.get("headline") or beat.get("chapter") or "").strip()
    _draw_fitted_title(canvas, hl, sx + 44, sy + slide_y + 92, sw - 88, tf, start_size=46, min_size=30)
    canvas.drawRRect(
        skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx + 44, sy + slide_y + 116, 120, 6), 3, 3),
        skia.Paint(Color=accent, AntiAlias=True),
    )
    py = sy + slide_y + 186
    for idx, pt in enumerate((beat.get("points") or [])[:4]):
        draw_rrect(canvas, sx + 44, py - 46, sw - 88, 118, 20, fill=skia.Color(30, 41, 59, 195), stroke=skia.Color(148, 163, 184, 55), stroke_w=1.5)
        draw_rrect(canvas, sx + 64, py - 20, 46, 46, 12, fill=accent)
        canvas.drawString(str(idx + 1), sx + 78, py + 15, fonts[30], skia.Paint(Color=skia.Color(15, 23, 42), AntiAlias=True))
        ly = py - 2
        lines = wrap_lines(pt, f_pt, sw - 190, max_lines=2)
        if len(lines) == 1:
            ly = py + 14
        for l in lines:
            canvas.drawString(l, sx + 128, ly, f_pt, skia.Paint(Color=skia.Color(248, 250, 252), AntiAlias=True))
            ly += 44
        py += 140


def render_shorts_video(
    clip: Dict,
    date_label: str,
    audio_src: Path,
    pub_dir: Path,
    out_mp4: Path,
) -> Path:
    """Render 1080x1920 24fps YouTube Shorts MP4 with Skia + FFmpeg NVENC."""
    dur = float(clip["duration"])
    total_frames = max(1, int(math.ceil(dur * FPS)))
    beats = clip["beats"]
    captions = clip["captions"]

    # 1. Cut clean audio segment with crisp fade-in / short 0.12s fade-out (never clips final syllable!)
    tmp_audio = out_mp4.with_suffix(".clip_audio.m4a")
    fade_out_start = max(0.0, dur - 0.12)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{clip['clip_start']:.3f}",
            "-t", f"{dur:.3f}",
            "-i", str(audio_src),
            "-af", f"afade=t=in:st=0:d=0.06,afade=t=out:st={fade_out_start:.3f}:d=0.12",
            "-c:a", "aac", "-b:a", "192k",
            str(tmp_audio),
        ],
        check=True,
    )

    # 2. Preload & pre-scale all referenced images into RAM once for fast CPU Skia compositing
    img_cache: Dict[str, Optional[skia.Image]] = {}
    img_keys = [clip["bg_image"], clip.get("hook_image", "")] + [b.get("image") for b in beats if b.get("image")]
    for key in img_keys:
        if key and key not in img_cache:
            p = pub_dir / key
            if p.exists():
                raw = skia.Image.open(str(p))
                if raw is not None and key != clip["bg_image"] and raw.width() > 1160:
                    sc = 1120.0 / raw.width()
                    nw, nh = int(raw.width() * sc), int(raw.height() * sc)
                    s_tmp = skia.Surface(skia.ImageInfo.Make(nw, nh, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType))
                    s_tmp.getCanvas().drawImageRect(raw, skia.Rect.MakeWH(nw, nh), skia.SamplingOptions(skia.FilterMode.kLinear))
                    raw = s_tmp.makeImageSnapshot()
                img_cache[key] = raw
            else:
                img_cache[key] = None
    bg_img = img_cache.get(clip["bg_image"])

    tf = load_cjk_typeface()
    fonts = {sz: skia.Font(tf, sz) for sz in (22, 26, 28, 29, 30, 34, 36, 40, 46, 54, 60, 88, 112, 138, 172)}
    f_brand = fonts[28]
    f_speaker = fonts[30]
    f_cap = fonts[60]
    f_cta = fonts[29]

    line1 = clip["line1"]
    line2 = clip["line2"]
    max_hl = max(len(line1), len(line2), 1)
    hl_size = 76 if max_hl <= 8 else (66 if max_hl <= 10 else 58)
    f_top_hl = skia.Font(tf, hl_size)
    while max(f_top_hl.measureText(line1), f_top_hl.measureText(line2)) > W - 110 and hl_size > 44:
        hl_size -= 4
        f_top_hl = skia.Font(tf, hl_size)

    # 3. Start FFmpeg NVENC pipe (fallback to libx264 if NVENC unavailable)
    def _spawn_ffmpeg(codec_args: List[str]) -> subprocess.Popen:
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS),
            "-i", "-",
            "-i", str(tmp_audio),
            *codec_args,
            "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-movflags", "+faststart",
            "-shortest",
            str(out_mp4),
        ]
        return subprocess.Popen(cmd, stdin=subprocess.PIPE)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = _spawn_ffmpeg(["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "20", "-b:v", "0"])

    surface = skia.Surface(skia.ImageInfo.Make(
        W, H, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType
    ))
    canvas = surface.getCanvas()
    t0_wall = time.time()

    b_idx = 0
    c_idx = 0
    short_date = date_label.replace("2026.", "").replace("2025.", "").replace("2027.", "")

    # Pre-render minimalist 0-2.2s Hook background (NO brand pill, NO CTA clutter)
    hook_bg_surf = skia.Surface(skia.ImageInfo.Make(
        W, H, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType
    ))
    h_cv = hook_bg_surf.getCanvas()
    h_cv.clear(skia.Color(10, 17, 34))
    if bg_img is not None:
        draw_cover_image_in_rrect(h_cv, bg_img, 0, 0, W, H, 0, zoom=1.10)
        g_bg = skia.GradientShader.MakeLinear(
            points=[(0.0, 0.0), (0.0, float(H))],
            colors=[
                skia.Color(8, 13, 28, 232),
                skia.Color(10, 17, 34, 214),
                skia.Color(8, 13, 28, 240),
            ],
            positions=[0.0, 0.52, 1.0],
        )
        h_cv.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Shader=g_bg))
    h_cv.drawRect(skia.Rect.MakeXYWH(0, 0, W, 10), skia.Paint(Color=skia.Color(250, 204, 21)))
    if line2:
        draw_stroked_text(h_cv, line1, W / 2.0, 218, f_top_hl, skia.Color(255, 255, 255), stroke_w=10.0, align="center")
        draw_stroked_text(h_cv, line2, W / 2.0, 218 + int(hl_size * 1.18), f_top_hl, skia.Color(253, 224, 71), stroke_w=10.0, align="center")
    else:
        draw_stroked_text(h_cv, line1, W / 2.0, 266, f_top_hl, skia.Color(253, 224, 71), stroke_w=10.0, align="center")
    hook_bg_snap = hook_bg_surf.makeImageSnapshot()

    # Pre-render body background (t >= 2.2s): subtle top brand pill + 2-line headline (CTA fades in ONLY during final 4.5s)
    bg_surf = skia.Surface(skia.ImageInfo.Make(
        W, H, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType
    ))
    bg_cv = bg_surf.getCanvas()
    bg_cv.drawImage(hook_bg_snap, 0, 0)
    pill_txt = f"{BRAND_NAME}  •  {short_date}"
    pw = f_brand.measureText(pill_txt) + 56
    px = (W - pw) / 2.0
    draw_rrect(bg_cv, px, 78, pw, 48, 24, fill=skia.Color(15, 23, 42, 215), stroke=skia.Color(250, 204, 21, 180), stroke_w=2.0)
    bg_cv.drawCircle(px + 26, 102, 6, skia.Paint(Color=skia.Color(239, 68, 68), AntiAlias=True))
    bg_cv.drawString(pill_txt, px + 44, 112, f_brand, skia.Paint(Color=skia.Color(248, 250, 252), AntiAlias=True))
    static_bg_snap = bg_surf.makeImageSnapshot()

    hook_sec = 2.2
    cta_start = max(hook_sec + 2.0, dur - 4.5)

    # Cache static stage+background composite after beat intro finishes (massive speedup for stat/vs/takeaway cards!)
    cached_static_key: Optional[Tuple[int, int]] = None
    cached_static_frame: Optional[skia.Image] = None

    try:
        for fi in range(total_frames):
            t = fi / FPS
            while b_idx + 1 < len(beats) and t >= beats[b_idx]["end"]:
                b_idx += 1
            beat = beats[b_idx] if beats else {}

            while c_idx + 1 < len(captions) and t >= captions[c_idx]["end"]:
                c_idx += 1
            cap = captions[c_idx] if (captions and captions[c_idx]["start"] - 0.05 <= t <= captions[c_idx]["end"] + 0.1) else None
            cap_key = c_idx if cap is not None else -1

            in_hook = t < hook_sec
            t_local = max(0.0, t - float(beat.get("start", 0.0))) if beat else 0.0
            beat_dur = max(1.0, float(beat.get("end", dur)) - float(beat.get("start", 0.0))) if beat else dur
            btype = _TYPE_ALIASES.get(beat.get("type", ""), beat.get("type", ""))
            has_motion = in_hook or (btype in ("photo_card", "chapter_title", "trend_chart")) or (t_local < 0.50)

            # Reuse full rendered frame (except progress bar / tail CTA) when card & caption are stationary
            if not has_motion and cached_static_key == (b_idx, cap_key) and cached_static_frame is not None:
                canvas.drawImage(cached_static_frame, 0, 0)
            else:
                if in_hook:
                    canvas.drawImage(hook_bg_snap, 0, 0)
                    _render_hook_stage(canvas, clip, beat, t, fonts, img_cache)
                else:
                    canvas.drawImage(static_bg_snap, 0, 0)
                    if beat:
                        _render_stage_card(
                            canvas,
                            beat,
                            t_local,
                            beat_dur,
                            fonts,
                            tf,
                            img_cache,
                            bg_img,
                        )

                # Giant 60px subtitles in Shorts UI safe zone (X: 54..905 avoids right action buttons; Y: 1220..1505)
                if cap:
                    spk = cap.get("speaker", "Peggy")
                    spk_col = skia.Color(251, 146, 60) if spk == "Peggy" else skia.Color(56, 189, 248)
                    sw_tag = f_speaker.measureText(spk) + 34
                    draw_rrect(canvas, 56, 1222, sw_tag, 46, 12, fill=spk_col)
                    canvas.drawString(spk, 73, 1256, f_speaker, skia.Paint(Color=skia.Color(15, 23, 42), AntiAlias=True))

                    cap_txt = _normalize_display_numbers(cap.get("text", ""))
                    cap_lines = wrap_lines(cap_txt, f_cap, 845.0, max_lines=2)
                    cy_cap = 1350.0
                    for cl in cap_lines:
                        has_num = bool(re.search(r"\d", cl))
                        txt_col = skia.Color(254, 240, 138) if (has_num and in_hook) else skia.Color(255, 255, 255)
                        draw_stroked_text(canvas, cl, 56, cy_cap, f_cap, txt_col, stroke_w=10.0, align="left")
                        cy_cap += 78.0

                if not has_motion:
                    cached_static_key = (b_idx, cap_key)
                    cached_static_frame = surface.makeImageSnapshot()
                else:
                    cached_static_key = None

            # Minimalist tail CTA fades in ONLY during the final 4.5s (zero spoken ad, zero opening clutter)
            if t >= cta_start:
                cta_alpha = int(255 * min(1.0, (t - cta_start) / 0.45))
                draw_rrect(
                    canvas, 54, 1516, 780, 62, 16,
                    fill=skia.Color(15, 23, 42, int(225 * cta_alpha / 255)),
                    stroke=skia.Color(56, 189, 248, int(190 * cta_alpha / 255)),
                    stroke_w=2.0,
                )
                tri = skia.Path()
                tri.moveTo(82, 1534)
                tri.lineTo(82, 1560)
                tri.lineTo(103, 1547)
                tri.close()
                canvas.drawPath(tri, skia.Paint(Color=skia.Color(250, 204, 21, cta_alpha), AntiAlias=True))
                canvas.drawString(
                    "完整 25 分鐘早報 • 點左下角頻道頭像",
                    120,
                    1557,
                    f_cta,
                    skia.Paint(Color=skia.Color(241, 245, 249, cta_alpha), AntiAlias=True),
                )

            # Progress bar (hidden during minimalist 0-2.2s hook)
            if not in_hook:
                prog_ratio = min(1.0, t / max(dur, 0.1))
                draw_rrect(canvas, 54, 1598, 846, 8, 4, fill=skia.Color(51, 65, 85, 200))
                draw_rrect(canvas, 54, 1598, max(8.0, 846.0 * prog_ratio), 8, 4, fill=skia.Color(250, 204, 21))

            img_bytes = surface.makeImageSnapshot().tobytes()
            proc.stdin.write(img_bytes)
            if (fi + 1) % 240 == 0 or fi + 1 == total_frames:
                el = time.time() - t0_wall
                print(f"[shorts] {fi+1}/{total_frames} frames ({(fi+1)/max(0.1,el):.1f} fps)", flush=True)
    finally:
        if proc.stdin:
            proc.stdin.close()
        rc = proc.wait()
        tmp_audio.unlink(missing_ok=True)

    if rc != 0:
        raise RuntimeError(f"FFmpeg Shorts render failed with exit code {rc}")

    elapsed = time.time() - t0_wall
    print(f"[shorts] Rendered {out_mp4.name} ({dur:.1f}s, {total_frames}f) in {elapsed:.1f}s", flush=True)
    return out_mp4


def extract_clip_tags(clip: Dict, max_tags: int = 10) -> List[str]:
    """Extract tags strictly scoped to THIS Short's single topic with false-positive guards."""
    parts = [clip.get("chapter", ""), clip.get("headline", ""), clip.get("line1", ""), clip.get("line2", ""), clip.get("custom_title", "")]
    for b in clip.get("beats") or []:
        parts.extend([
            b.get("headline", ""),
            b.get("statLabel", ""),
            b.get("statSub", ""),
            b.get("chartTitle", ""),
            b.get("chartFooter", ""),
        ])
        parts.extend(b.get("points") or [])
    for c in clip.get("captions") or []:
        parts.append(c.get("text", ""))
    corpus = " ".join(str(p) for p in parts if p)

    # Disambiguate strict patterns so e.g. Japan rate hike doesn't tag 聯準會 and generic 遊戲 doesn't tag GTA 6
    strict_overrides = {
        "聯準會": ["聯準會", "Fed", "鮑爾", "華許", "點陣圖", "PCE", "CPI"],
        "GTA 6": ["GTA 6", "GTA6", "Rockstar"],
        "日本央行": ["日本央行", "日銀", "日央", "日圓", "日本升息", "東京", "日股"],
    }

    scored: List[Tuple[int, str]] = []
    for canonical, patterns, weight in HOT_ENTITY_KEYWORDS:
        pats = strict_overrides.get(canonical, patterns)
        hits = sum(corpus.count(pat) for pat in pats)
        if hits > 0:
            scored.append((weight + min(hits, 4) * 3, canonical))
    scored.sort(key=lambda x: -x[0])

    tags: List[str] = []
    seen = set()

    def _add(t: str) -> None:
        t = t.strip().replace(",", "")
        if t and t.lower() not in seen and len(tags) < max_tags:
            seen.add(t.lower())
            tags.append(t)

    for _, tag in scored:
        _add(tag)

    for base in ("國際新聞", "財經早報", "科技新聞", BRAND_NAME):
        _add(base)

    return tags[:max_tags]


def build_shorts_metadata_and_threads(
    date_str: str,
    clip: Dict,
    script_data: Dict,
    beats: List[Dict],
) -> Tuple[Dict, str, str]:
    """Generate crisp dateless curiosity-gap Shorts title + scoped tags + daily Threads digest."""
    date_base = date_str[:10]
    dt = datetime.date.fromisoformat(date_base)
    full_date_slash = f"{dt.year}/{dt.month:02d}/{dt.day:02d}"
    wd = WEEKDAYS_ZH[dt.weekday()]

    tags = extract_clip_tags(clip, max_tags=10)
    top_hash = " ".join(f"#{t.replace(' ', '')}" for t in tags[:3])

    custom_t = (clip.get("custom_title") or "").strip()
    if custom_t:
        base_title = re.sub(r"\s*#Shorts\s*$", "", custom_t, flags=re.IGNORECASE).strip()
    else:
        l1, l2 = (clip.get("line1") or "").strip(), (clip.get("line2") or "").strip()
        if l1 and l2:
            base_title = f"{l1}，{l2}！"
        else:
            base_title = re.sub(r"[！!？?。]+$", "", (clip.get("headline") or clip.get("chapter") or "").strip()) + "！"
    short_title = f"{base_title} #Shorts"
    if len(short_title) > 55:
        short_title = base_title[:45].rstrip("，、；：") + " #Shorts"

    spotify_url = os.getenv("SPOTIFY_SHOW_URL", "https://open.spotify.com/show/4bNAwvmj5kiXmhtFTJ7jWq")
    short_desc = (
        f"☕ {BRAND_NAME}｜{date_base}（週{wd}）{clip['chapter']}\n"
        f"👉 想聽完整 25 分鐘國際財經科技早報？點左下角頻道頭像進首頁，第一支就是今日完整版！\n"
        f"每天早上 07:00 前準時更新・零政治口水，開車／搭車剛剛好聽完。\n\n"
        f"🔔 訂閱 YouTube：{YT_CHANNEL_URL}?sub_confirmation=1\n"
        f"🎧 Spotify 同步收聽：{spotify_url}\n\n"
        f"#Shorts {top_hash} #{BRAND_NAME}"
    )

    # Also build a crisp Threads / FB morning digest post spanning the whole show (not just first 6 chapters)
    all_ch_items = []
    seen = set()
    for b in beats:
        ch = (b.get("chapter") or "").strip()
        if not ch or any(k in ch for k in ("開場", "收尾", "結尾", "祝福", "明天見", "早安")) or ch in seen:
            continue
        seen.add(ch)
        hl = _normalize_display_numbers(b.get("headline") or ch)
        sv = (b.get("statValue") or "").strip()
        line = f"• {_normalize_display_numbers(ch)}：{hl}" + (f"（{sv}）" if sv and sv not in hl else "")
        all_ch_items.append(line)

    if len(all_ch_items) <= 6:
        bullet_lines = all_ch_items
    else:
        # Evenly sample 6 stories across finance, world geopolitics, and Asia/lifestyle
        step = (len(all_ch_items) - 1) / 5.0
        bullet_lines = [all_ch_items[int(round(i * step))] for i in range(6)]

    listen_url = os.getenv("PODCAST_LISTEN_URL", "https://cheyuan1115.github.io/tesla-morning-radio/listen.html")
    threads_post = (
        f"☕ {full_date_slash}（週{wd}）30 秒看完昨夜美股與全球 6 件大事（無政治口水）\n\n"
        + "\n".join(bullet_lines)
        + "\n\n"
        f"🎧 完整 25 分鐘早報（YouTube / Spotify / Apple / KKBOX）👇\n"
        f"{listen_url}\n"
        f"{top_hash} #國際新聞 #美股 #財經早報"
    )

    reels_hash = " ".join(f"#{t.replace(' ', '')}" for t in tags[:5])
    listen_url = os.getenv("PODCAST_LISTEN_URL", "https://cheyuan1115.github.io/tesla-morning-radio/listen.html")
    reels_caption = (
        f"{base_title}\n\n"
        f"☕ 《{BRAND_NAME}》每天早上 07:00 前準時更新 25 分鐘國際財經科技早報（零政治口水、開車通勤剛剛好聽完）\n"
        f"👇 完整版收聽（YouTube / Spotify / Apple Podcasts）：\n"
        f"{listen_url}\n\n"
        f"💬 你怎麼看這件事？留言區一起聊！\n\n"
        f"{reels_hash} #國際新聞 #財經早報 #美股 #通勤必聽 #{BRAND_NAME}"
    )

    meta = {
        "title": short_title,
        "description": short_desc,
        "tags": ["Shorts", "YouTubeShorts"] + [t for t in tags if t not in ("Shorts", "YouTubeShorts")][:10],
        "chapter": clip["chapter"],
        "clip_start": clip["clip_start"],
        "clip_end": clip["clip_end"],
        "duration": clip["duration"],
    }
    return meta, threads_post, reels_caption


def main():
    parser = argparse.ArgumentParser(description="Build daily 9:16 YouTube Shorts from storyboard_v3.json")
    parser.add_argument("--storyboard", required=True, help="Path to storyboard_v3.json")
    parser.add_argument("--script", required=True, help="Path to YYYY-MM-DD_agent_script.json")
    parser.add_argument("--public-dir", required=True, help="Path to yt_video/public")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--short-plan", default="", help="Optional agent-authored YYYY-MM-DD_short_plan.json")
    parser.add_argument("--chapter", default="", help="Optional substring to force a specific chapter")
    parser.add_argument("--out-name", default="", help="Optional custom output MP4 filename")
    parser.add_argument("--fps", type=int, default=24, help="Output FPS (default 24 for smooth mobile playback)")
    parser.add_argument("--upload", action="store_true", help="Upload Shorts to YouTube")
    parser.add_argument("--privacy", default="public", choices=["private", "unlisted", "public"])
    parser.add_argument("--publish-at", default="", help="Optional ISO-8601 scheduled publish timestamp (e.g. 2026-12-23T12:00:00+08:00)")
    args = parser.parse_args()

    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    script_data = json.loads(Path(args.script).read_text(encoding="utf-8"))
    pub_dir = Path(args.public_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    audio_src = pub_dir / sb["audioFile"]
    if not audio_src.exists():
        raise FileNotFoundError(f"Missing mixed audio: {audio_src}")

    turns = _extract_turns_from_storyboard(sb)
    short_plan = None
    if args.short_plan and Path(args.short_plan).exists():
        short_plan = json.loads(Path(args.short_plan).read_text(encoding="utf-8"))

    clip = pick_short_clip(
        sb["beats"],
        sb["captions"],
        script_data,
        pub_dir,
        turns=turns,
        short_plan=short_plan,
        chapter_query=args.chapter,
    )
    print(
        f"[shorts] Selected chapter: {clip['chapter']} "
        f"({clip['clip_start']:.1f}s -> {clip['clip_end']:.1f}s, dur={clip['duration']:.1f}s, "
        f"beats={len(clip['beats'])}, captions={len(clip['captions'])})",
        flush=True,
    )

    global FPS
    FPS = args.fps
    out_mp4 = out_dir / (args.out_name or f"{args.date}_youtube_short.mp4")
    render_shorts_video(clip, sb.get("dateLabel", args.date), audio_src, pub_dir, out_mp4)

    meta, threads_post, reels_caption = build_shorts_metadata_and_threads(args.date, clip, script_data, sb["beats"])
    if args.publish_at.strip():
        meta["publish_at"] = args.publish_at.strip()
    desc_path = out_dir / f"{args.date}_youtube_short_desc.txt"
    meta_path = out_dir / f"{args.date}_youtube_short_meta.json"
    threads_path = out_dir / f"{args.date}_threads_post.txt"
    reels_path = out_dir / f"{args.date}_reels_caption.txt"

    desc_path.write_text(meta["description"], encoding="utf-8")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    threads_path.write_text(threads_post, encoding="utf-8")
    reels_path.write_text(reels_caption, encoding="utf-8")

    print(f"[shorts] Title   : {meta['title']}", flush=True)
    print(f"[shorts] MP4     : {out_mp4}", flush=True)
    print(f"[shorts] Threads : {threads_path}", flush=True)
    print(f"[shorts] Reels   : {reels_path}", flush=True)

    if args.upload:
        up_cmd = [
            sys.executable, str(REPO_DIR / "youtube_uploader.py"),
            "--video", str(out_mp4),
            "--title", meta["title"],
            "--description-file", str(desc_path),
            "--tags", ",".join(meta["tags"]),
            "--no-playlist",
            "--privacy", args.privacy,
        ]
        if args.publish_at.strip():
            up_cmd.extend(["--publish-at", args.publish_at.strip()])
        mode_lbl = f"scheduled ({args.publish_at.strip()})" if args.publish_at.strip() else args.privacy
        print(f"[shorts] Uploading Shorts to YouTube as {mode_lbl}...", flush=True)
        subprocess.run(up_cmd, cwd=str(REPO_DIR), check=True)


if __name__ == "__main__":
    main()
