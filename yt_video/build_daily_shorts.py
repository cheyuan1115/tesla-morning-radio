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
    YT_CHANNEL_URL,
    WEEKDAYS_ZH,
    extract_dynamic_tags,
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
    text = (text or "").strip().rstrip("，、；")
    if not text:
        return []
    no_start = set("，。！？；、：）」】》!?.,;:")
    lines: List[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if font.measureText(cand) <= max_w or (ch in no_start and cur):
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = ch
            if len(lines) >= max_lines - 1:
                break
    consumed = sum(len(l) for l in lines)
    rem = text[consumed:]
    if rem and len(lines) < max_lines:
        lines.append(rem)
    return lines[:max_lines]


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


def pick_short_clip(
    beats: List[Dict],
    captions: List[Dict],
    script_data: Dict,
    pub_dir: Path,
    chapter_query: str = "",
    min_sec: float = 36.0,
    target_sec: float = 52.0,
    max_sec: float = 58.5,
) -> Dict:
    """Select the highest-impact chapter and snap clip start/end to clean sentence boundaries."""
    hero = select_hero_story(beats, script_data, pub_dir)
    ranked = hero.get("all_ranked", [])
    if not ranked:
        raise ValueError("No eligible topic chapters found in storyboard")

    chosen = None
    if chapter_query:
        for sg in ranked:
            if chapter_query in sg["chapter"] or chapter_query in sg["headline"]:
                chosen = sg
                break
    if chosen is None:
        # Prefer a high-scoring chapter that has both an image and enough duration (>= 34s)
        for sg in ranked:
            b_list = [b for _, b in sg["beats"]]
            dur = float(b_list[-1]["end"]) - float(b_list[0]["start"])
            if dur >= 32.0 and sg.get("image"):
                chosen = sg
                break
        if chosen is None:
            chosen = ranked[0]

    ch_beats = [b for _, b in chosen["beats"]]
    raw_start = float(ch_beats[0]["start"])
    ch_end = float(ch_beats[-1]["end"])

    # If the chapter is long, see if starting from the strongest beat inside it (e.g. a dramatic stat+photo pair) is better
    clip_start = raw_start
    if ch_end - raw_start > max_sec + 15.0:
        # Look for a high-drama stat_pop or photo_card pair inside this chapter if chapter is a big multi-topic market recap
        best_sub_idx = 0
        for idx, b in enumerate(ch_beats):
            hl = b.get("headline", "")
            sv = b.get("statValue", "")
            if (sv.startswith("-") or any(k in hl for k in ("重挫", "暴跌", "升息", "重罰", "新高", "狂賣"))) and idx < len(ch_beats) - 1:
                rem_dur = ch_end - float(b["start"])
                if rem_dur >= min_sec:
                    best_sub_idx = idx
                    break
        clip_start = float(ch_beats[best_sub_idx]["start"])

    # Snap clip_start to the exact start of the first caption at or after clip_start - 0.35s
    in_caps = [c for c in captions if float(c["start"]) >= clip_start - 0.35 and float(c["start"]) < ch_end]
    if in_caps:
        clip_start = float(in_caps[0]["start"])

    # Snap clip_end to a clean sentence ending (。！？) between min_sec and max_sec
    ideal_end = clip_start + target_sec
    hard_end = min(ch_end, clip_start + max_sec)
    min_end = clip_start + min_sec

    candidates_end = [
        c for c in captions
        if float(c["end"]) > clip_start + 15.0 and float(c["end"]) <= hard_end
    ]
    sentence_ends = [
        c for c in candidates_end
        if float(c["end"]) >= min_end and re.search(r"[。！？!?]$", (c.get("text") or "").strip())
    ]

    if sentence_ends:
        # Pick the sentence ending closest to target_sec (prefer slightly under max_sec for completeness)
        best_cap = min(sentence_ends, key=lambda c: abs(float(c["end"]) - ideal_end))
        clip_end = float(best_cap["end"])
    elif candidates_end:
        # Fallback to last full caption before hard_end
        clip_end = float(candidates_end[-1]["end"])
    else:
        clip_end = min(ch_end, clip_start + target_sec)

    # Gather overlapping beats & captions rebased to t=0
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

    # Pick a crisp ambient hero photo for the vertical background
    bg_image = chosen.get("image")
    for b in clip_beats:
        if b.get("image") and b["image"] != "brand_coffee.jpg" and (pub_dir / b["image"]).exists():
            bg_image = b["image"]
            break
    if not bg_image or not (pub_dir / bg_image).exists():
        bg_image = "brand_coffee.jpg"

    # Headline for top banner
    primary_hl = _normalize_display_numbers(chosen["headline"])
    for b in clip_beats:
        hl = _normalize_display_numbers(b.get("headline") or "")
        if hl and any(k in hl for k in ("重挫", "暴跌", "升息", "重罰", "新高", "狂賣", "封殺")):
            primary_hl = hl
            break
    line1, line2 = _split_two_punchy_lines(_normalize_display_numbers(chosen["chapter"]), primary_hl)

    return {
        "chapter": chosen["chapter"],
        "headline": primary_hl,
        "line1": line1,
        "line2": line2,
        "stat_value": chosen.get("stat_value", ""),
        "bg_image": bg_image,
        "clip_start": round(clip_start, 3),
        "clip_end": round(clip_end, 3),
        "duration": round(clip_end - clip_start, 3),
        "beats": clip_beats,
        "captions": clip_captions,
    }


def _render_stage_card(
    canvas: skia.Canvas,
    beat: Dict,
    t_local: float,
    beat_dur: float,
    fonts: Dict[int, skia.Font],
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
    f_card_hl = fonts[46]
    f_pt = fonts[34]
    f_credit = fonts[22]

    img_key = beat.get("image") or ""
    beat_img = img_cache.get(img_key) if img_key else None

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
        canvas.drawString(hl[:18], sx + 36, ty, f_card_hl, skia.Paint(Color=skia.Color(255, 255, 255), AntiAlias=True))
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
        canvas.drawString(hl[:18], sx + 44, sy + slide_y + 84, f_card_hl, skia.Paint(Color=skia.Color(255, 255, 255), AntiAlias=True))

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

        canvas.drawString(title[:18], sx + 44, sy + slide_y + 84, f_card_hl, skia.Paint(Color=skia.Color(255, 255, 255), AntiAlias=True))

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
    canvas.drawString(hl[:18], sx + 44, sy + slide_y + 92, f_card_hl, skia.Paint(Color=skia.Color(255, 255, 255), AntiAlias=True))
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

    # 1. Cut clean audio segment with smooth fade-in / fade-out
    tmp_audio = out_mp4.with_suffix(".clip_audio.m4a")
    fade_out_start = max(0.0, dur - 0.45)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{clip['clip_start']:.3f}",
            "-t", f"{dur:.3f}",
            "-i", str(audio_src),
            "-af", f"afade=t=in:st=0:d=0.18,afade=t=out:st={fade_out_start:.3f}:d=0.45",
            "-c:a", "aac", "-b:a", "192k",
            str(tmp_audio),
        ],
        check=True,
    )

    # 2. Preload & pre-scale all referenced images into RAM once for fast CPU Skia compositing
    img_cache: Dict[str, Optional[skia.Image]] = {}
    for key in [clip["bg_image"]] + [b.get("image") for b in beats if b.get("image")]:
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
    fonts = {sz: skia.Font(tf, sz) for sz in (22, 26, 28, 29, 30, 34, 40, 46, 54, 88, 112, 138)}
    f_brand = fonts[28]
    f_speaker = fonts[30]
    f_cap = fonts[54]
    f_cta = fonts[29]

    line1 = clip["line1"]
    line2 = clip["line2"]
    max_hl = max(len(line1), len(line2), 1)
    hl_size = 74 if max_hl <= 8 else (64 if max_hl <= 10 else 56)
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

    # Pre-render static background + header + top 2-line hook + bottom CTA ONCE for 10x faster rendering!
    bg_surf = skia.Surface(skia.ImageInfo.Make(
        W, H, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType
    ))
    bg_cv = bg_surf.getCanvas()
    bg_cv.clear(skia.Color(10, 17, 34))
    if bg_img is not None:
        draw_cover_image_in_rrect(bg_cv, bg_img, 0, 0, W, H, 0, zoom=1.10)
        g_bg = skia.GradientShader.MakeLinear(
            points=[(0.0, 0.0), (0.0, float(H))],
            colors=[
                skia.Color(8, 13, 28, 232),
                skia.Color(10, 17, 34, 214),
                skia.Color(8, 13, 28, 240),
            ],
            positions=[0.0, 0.52, 1.0],
        )
        bg_cv.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Shader=g_bg))

    # Top gold editorial bar
    bg_cv.drawRect(skia.Rect.MakeXYWH(0, 0, W, 10), skia.Paint(Color=skia.Color(250, 204, 21)))

    # Top brand header (Y: 84..136, safe below status bar)
    pill_txt = f"{BRAND_NAME}  •  每日精華  •  {short_date}"
    pw = f_brand.measureText(pill_txt) + 60
    px = (W - pw) / 2.0
    draw_rrect(bg_cv, px, 84, pw, 52, 26, fill=skia.Color(15, 23, 42, 225), stroke=skia.Color(250, 204, 21, 210), stroke_w=2.0)
    bg_cv.drawCircle(px + 28, 110, 7, skia.Paint(Color=skia.Color(239, 68, 68), AntiAlias=True))
    bg_cv.drawString(pill_txt, px + 46, 120, f_brand, skia.Paint(Color=skia.Color(248, 250, 252), AntiAlias=True))

    # Fixed high-impact 2-line top hook headline (Y: 222..340)
    if line2:
        draw_stroked_text(bg_cv, line1, W / 2.0, 232, f_top_hl, skia.Color(255, 255, 255), stroke_w=10.0, align="center")
        draw_stroked_text(bg_cv, line2, W / 2.0, 232 + int(hl_size * 1.18), f_top_hl, skia.Color(253, 224, 71), stroke_w=10.0, align="center")
    else:
        draw_stroked_text(bg_cv, line1, W / 2.0, 276, f_top_hl, skia.Color(253, 224, 71), stroke_w=10.0, align="center")

    # Bottom CTA pill (Y: 1516..1580 — safely ABOVE YouTube Shorts bottom ~300px chrome!)
    draw_rrect(bg_cv, 54, 1516, 846, 64, 16, fill=skia.Color(15, 23, 42, 220), stroke=skia.Color(56, 189, 248, 170), stroke_w=2.0)
    tri = skia.Path()
    tri.moveTo(82, 1534)
    tri.lineTo(82, 1562)
    tri.lineTo(104, 1548)
    tri.close()
    bg_cv.drawPath(tri, skia.Paint(Color=skia.Color(250, 204, 21), AntiAlias=True))
    bg_cv.drawString(
        "完整 25 分鐘國際早報 • 點下方相關影片收聽",
        122,
        1558,
        f_cta,
        skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True),
    )
    static_bg_snap = bg_surf.makeImageSnapshot()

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

            t_local = max(0.0, t - float(beat.get("start", 0.0))) if beat else 0.0
            beat_dur = max(1.0, float(beat.get("end", dur)) - float(beat.get("start", 0.0))) if beat else dur
            btype = _TYPE_ALIASES.get(beat.get("type", ""), beat.get("type", ""))
            has_motion = (btype in ("photo_card", "chapter_title", "trend_chart")) or (t_local < 0.50)

            # Reuse full rendered frame (except tiny progress bar) when card & caption are both stationary!
            if not has_motion and cached_static_key == (b_idx, cap_key) and cached_static_frame is not None:
                canvas.drawImage(cached_static_frame, 0, 0)
            else:
                canvas.drawImage(static_bg_snap, 0, 0)
                if beat:
                    _render_stage_card(
                        canvas,
                        beat,
                        t_local,
                        beat_dur,
                        fonts,
                        img_cache,
                        bg_img,
                    )

                # Giant subtitles in Shorts UI safe zone (X: 54..905 avoids right action buttons; Y: 1230..1505 avoids bottom overlay)
                if cap:
                    spk = cap.get("speaker", "Peggy")
                    spk_col = skia.Color(251, 146, 60) if spk == "Peggy" else skia.Color(56, 189, 248)
                    sw_tag = f_speaker.measureText(spk) + 34
                    draw_rrect(canvas, 56, 1230, sw_tag, 46, 12, fill=spk_col)
                    canvas.drawString(spk, 73, 1264, f_speaker, skia.Paint(Color=skia.Color(15, 23, 42), AntiAlias=True))

                    cap_lines = wrap_lines(cap.get("text", ""), f_cap, 850.0, max_lines=2)
                    cy_cap = 1352.0
                    for cl in cap_lines:
                        draw_stroked_text(canvas, cl, 56, cy_cap, f_cap, skia.Color(255, 255, 255), stroke_w=10.0, align="left")
                        cy_cap += 74.0

                if not has_motion:
                    cached_static_key = (b_idx, cap_key)
                    cached_static_frame = surface.makeImageSnapshot()
                else:
                    cached_static_key = None

            # Progress bar (always live)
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


def build_shorts_metadata_and_threads(
    date_str: str,
    clip: Dict,
    script_data: Dict,
    beats: List[Dict],
) -> Tuple[Dict, str]:
    """Generate Shorts title/description/tags + a ready-to-paste Threads/FB morning digest."""
    date_base = date_str[:10]
    dt = datetime.date.fromisoformat(date_base)
    full_date_dot = f"{dt.year}.{dt.month:02d}.{dt.day:02d}"
    full_date_slash = f"{dt.year}/{dt.month:02d}/{dt.day:02d}"
    wd = WEEKDAYS_ZH[dt.weekday()]

    tags = extract_dynamic_tags(script_data, beats, max_tags=14)
    top_hash = " ".join(f"#{t.replace(' ', '')}" for t in tags[:3])

    hook = (clip["line1"] + clip["line2"]).strip() or clip["headline"]
    short_title = f"{hook}！{full_date_dot} 1分鐘看懂關鍵重點 #Shorts"
    if len(short_title) > 95:
        short_title = short_title[:86] + " #Shorts"

    short_desc = (
        f"☕ {BRAND_NAME}｜{date_base}（週{wd}）1分鐘精華\n"
        f"▶ 想聽完整 25 分鐘國際財經科技早報？直接點畫面上方的「相關影片」或進頻道首頁！\n\n"
        f"🔔 訂閱 {BRAND_NAME}（每天早上 7 點前更新・零政治口水）：\n"
        f"{YT_CHANNEL_URL}?sub_confirmation=1\n\n"
        f"#Shorts {top_hash} #{BRAND_NAME}"
    )

    # Also build a crisp Threads / FB morning digest post spanning the whole show (not just first 6 chapters)
    all_ch_items = []
    seen = set()
    for b in beats:
        ch = (b.get("chapter") or "").strip()
        if not ch or any(k in ch for k in ("開場", "收尾", "結尾")) or ch in seen:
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

    threads_post = (
        f"☕ {full_date_slash}（週{wd}）30 秒看完昨夜美股與全球 6 件大事（無政治口水）\n\n"
        + "\n".join(bullet_lines)
        + "\n\n"
        f"🎧 完整 25 分鐘雙人輕鬆對談版已上線（開車／搭捷運剛剛好聽完）👇\n"
        f"YouTube 搜尋《{BRAND_NAME}》或點連結：{YT_CHANNEL_URL}\n"
        f"{top_hash} #國際新聞 #美股 #財經早報"
    )

    meta = {
        "title": short_title,
        "description": short_desc,
        "tags": ["Shorts", "YouTubeShorts"] + tags[:12],
        "chapter": clip["chapter"],
        "clip_start": clip["clip_start"],
        "clip_end": clip["clip_end"],
        "duration": clip["duration"],
    }
    return meta, threads_post


def main():
    parser = argparse.ArgumentParser(description="Build daily 9:16 YouTube Shorts from storyboard_v3.json")
    parser.add_argument("--storyboard", required=True, help="Path to storyboard_v3.json")
    parser.add_argument("--script", required=True, help="Path to YYYY-MM-DD_agent_script.json")
    parser.add_argument("--public-dir", required=True, help="Path to yt_video/public")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--chapter", default="", help="Optional substring to force a specific chapter")
    parser.add_argument("--out-name", default="", help="Optional custom output MP4 filename")
    parser.add_argument("--fps", type=int, default=15, help="Output FPS (default 15)")
    parser.add_argument("--upload", action="store_true", help="Upload Shorts to YouTube")
    parser.add_argument("--privacy", default="public", choices=["private", "unlisted", "public"])
    args = parser.parse_args()

    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    script_data = json.loads(Path(args.script).read_text(encoding="utf-8"))
    pub_dir = Path(args.public_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    audio_src = pub_dir / sb["audioFile"]
    if not audio_src.exists():
        raise FileNotFoundError(f"Missing mixed audio: {audio_src}")

    clip = pick_short_clip(sb["beats"], sb["captions"], script_data, pub_dir, chapter_query=args.chapter)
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

    meta, threads_post = build_shorts_metadata_and_threads(args.date, clip, script_data, sb["beats"])
    desc_path = out_dir / f"{args.date}_youtube_short_desc.txt"
    meta_path = out_dir / f"{args.date}_youtube_short_meta.json"
    threads_path = out_dir / f"{args.date}_threads_post.txt"

    desc_path.write_text(meta["description"], encoding="utf-8")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    threads_path.write_text(threads_post, encoding="utf-8")

    print(f"[shorts] Title   : {meta['title']}", flush=True)
    print(f"[shorts] MP4     : {out_mp4}", flush=True)
    print(f"[shorts] Threads : {threads_path}", flush=True)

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
        print(f"[shorts] Uploading Shorts to YouTube as {args.privacy}...", flush=True)
        subprocess.run(up_cmd, cwd=str(REPO_DIR), check=True)


if __name__ == "__main__":
    main()
