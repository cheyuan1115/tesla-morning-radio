import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import skia

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_DIR = Path(__file__).resolve().parent.parent
YT_DIR = REPO_DIR / "yt_video"
SRC_DIR = YT_DIR / "src"
PUB_DIR = YT_DIR / "public"
OUT_DIR = REPO_DIR / "output"

W, H = 1920, 1080
FPS = 24

BG_THEMES = {
    "navy": (11, 17, 32),
    "slate": (15, 23, 42),
    "plum": (23, 15, 33),
    "teal": (9, 26, 31),
    "crimson": (26, 14, 20),
    "amber": (23, 19, 10),
}


def hex_to_color(hex_str: str, alpha: int = 255) -> int:
    h = hex_str.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return skia.Color(r, g, b, alpha)


def rgb_color(rgb, alpha: int = 255) -> int:
    return skia.Color(rgb[0], rgb[1], rgb[2], alpha)


# msjhbd.ttc has no glyph for 📍 (U+1F4CD) or ▸ (U+25B8): both rendered as tofu
# boxes on air. Checked 2026-12-10 with Font.unicharToGlyph -- • (U+2022),
# › (U+203A) and ● (U+25CF) are present. Verify any new symbol the same way.
def load_typeface():
    candidates = [
        r"C:\Windows\Fonts\msjhbd.ttc",
        r"C:\Windows\Fonts\msjh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
    ]
    for p in candidates:
        if os.path.exists(p):
            tf = skia.Typeface.MakeFromFile(p)
            if tf is not None:
                return tf
    return skia.Typeface("Microsoft JhengHei", skia.FontStyle.Bold())


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def wrap_lines(text: str, font: skia.Font, max_w: float, max_lines: int = 3):
    if not text:
        return []
    lines = []
    cur = ""
    for ch in text:
        cand = cur + ch
        if font.measureText(cand) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = ch
            if len(lines) >= max_lines - 1:
                # Put remainder on last line
                break
    # If we broke early, append remaining chars cleanly
    consumed = sum(len(l) for l in lines)
    rem = text[consumed:]
    if rem:
        if len(lines) < max_lines:
            lines.append(rem)
    return lines[:max_lines]


def draw_text_wrapped(canvas, text, x, y, font, paint, max_w, line_h, max_lines=3, align="left"):
    lines = wrap_lines(text, font, max_w, max_lines)
    cur_y = y
    for line in lines:
        if align == "center":
            tw = font.measureText(line)
            canvas.drawString(line, x - tw / 2.0, cur_y, font, paint)
        else:
            canvas.drawString(line, x, cur_y, font, paint)
        cur_y += line_h
    return cur_y


def draw_rrect(canvas, x, y, w, h, r, fill_color=None, stroke_color=None, stroke_w=0):
    rect = skia.Rect.MakeXYWH(x, y, w, h)
    rrect = skia.RRect.MakeRectXY(rect, r, r)
    if fill_color is not None:
        p = skia.Paint(Color=fill_color, AntiAlias=True, Style=skia.Paint.kFill_Style)
        canvas.drawRRect(rrect, p)
    if stroke_color is not None and stroke_w > 0:
        p = skia.Paint(Color=stroke_color, AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=stroke_w)
        canvas.drawRRect(rrect, p)


sys.path.insert(0, str(REPO_DIR))
from script_generator import _parse_cn_number  # noqa: E402

P_WHITE = skia.Paint(Color=skia.ColorWHITE, AntiAlias=True)
P_DARK = skia.Paint(Color=skia.Color(2, 6, 23), AntiAlias=True)
P_MUTED = skia.Paint(Color=skia.Color(203, 213, 225), AntiAlias=True)
P_LIGHT = skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True)

# Same layout, different name -- the fields already match one for one.
_TYPE_ALIASES = {
    "stat_card": "stat_pop",       # statLabel / statValue / statSub
    "compare_card": "vs_split",    # leftTitle / leftPoints / rightTitle / rightPoints
    "bullets_card": "takeaway_card",  # points
}


def draw_photo_credit(canvas, font, text, right_x, bottom_y):
    """Pin a source credit to the bottom-right of a photo frame.

    Drawn in canvas coordinates, never baked into the JPEG: draw_cover_image
    crops to cover and zooms about 9% over the beat, so anything inside the
    image drifts out of frame and the attribution disappears mid-shot.
    """
    if not text:
        return
    tw = font.measureText(text)
    pad_x, h = 18, 42
    x = right_x - tw - pad_x * 2 - 16
    y = bottom_y - h - 16
    p_bg = skia.Paint(Color=skia.ColorSetARGB(165, 2, 6, 23), AntiAlias=True,
                      Style=skia.Paint.kFill_Style)
    canvas.drawRRect(skia.RRect.MakeRectXY(
        skia.Rect.MakeXYWH(x, y, tw + pad_x * 2, h), 10, 10), p_bg)
    p_tx = skia.Paint(Color=skia.ColorSetARGB(232, 226, 232, 240), AntiAlias=True)
    canvas.drawString(text, x + pad_x, y + h - 14, font, p_tx)


def format_animated_stat(raw: str, lf: int, fps: int) -> str:
    if not raw:
        return ""
    m = re.match(r"^([+-]?)(\d[\d,]*(?:\.\d+)?)(.*)$", str(raw))
    if not m:
        return str(raw)
    sign, num_str, suffix = m.groups()
    has_comma = "," in num_str
    dm = re.search(r"\.(\d+)", num_str)
    dec = len(dm.group(1)) if dm else 0
    target = float(num_str.replace(",", ""))
    p = ease_out_cubic(lf / max(1.0, fps * 1.15))
    val = target * p
    fmt = f"{val:.{dec}f}" if dec > 0 else str(int(round(val)))
    if has_comma:
        parts = fmt.split(".")
        parts[0] = f"{int(parts[0]):,}"
        fmt = ".".join(parts)
    return f"{sign}{fmt}{suffix}"


def draw_cover_image(canvas, img: skia.Image, x, y, w, h, r, scale=1.0, pan_x=0.0, alpha=255):
    canvas.save()
    clip_rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r)
    canvas.clipRRect(clip_rr, doAntiAlias=True)
    iw, ih = img.width(), img.height()
    base_scale = max(w / iw, h / ih) * scale
    dw, dh = iw * base_scale, ih * base_scale
    dx = x + (w - dw) / 2.0 + pan_x
    dy = y + (h - dh) / 2.0
    p = skia.Paint(Alphaf=alpha / 255.0, AntiAlias=True)
    canvas.drawImageRect(
        img,
        skia.Rect.MakeXYWH(dx, dy, dw, dh),
        skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kNone),
        p,
    )
    canvas.restore()


# ---------------------------------------------------------------------------
# Speech cues. A card used to run every animation off its own entry frame, so
# all of it was over inside 1.3 s while the median beat is 23 s long -- 94% of
# a card's screen time was frozen. These helpers find the moment the voice
# actually reaches a figure or a bullet, so the motion lands on the word.
# Figures match by value, bullets by shared 2-grams. When a card does not
# match, every path below falls back to the old fixed timers, so a miss can
# only cost the effect, never the content.
# ---------------------------------------------------------------------------
_FIG_UNIT = {"億": 1e8, "萬": 1e4, "兆": 1e12}
# 萬/億/兆 must sit INSIDE the run: with them outside, 一萬四千 matched as 一
# plus a 萬 multiplier and came out 10,000, so a card reading 14,000 never
# found its word. Both readings are kept as candidates, because 三百五十四億
# may be printed as either 354 or 35,400,000,000.
_CN_FIG = re.compile(r"(百分之)?([零一二三四五六七八九十百千兩萬億兆點]{1,14})")
_AR_FIG = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(億|萬|兆)?")


def _bigrams(txt) -> set:
    t = re.sub(r"[^一-鿿A-Za-z0-9]", "", str(txt or ""))
    return {t[k:k + 2] for k in range(len(t) - 1)}


def _card_figs(txt) -> set:
    """Figures printed on a card. Small round integers are dropped: a card
    reading "$1" would otherwise match the first 一 anyone says."""
    out = set()
    for m in _AR_FIG.finditer(str(txt or "")):
        try:
            v = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        out.add(v)
        out.add(v * _FIG_UNIT.get(m.group(2) or "", 1))
    return {v for v in out if abs(v) >= 10 or v != int(v)}


def _cn_value(raw):
    try:
        return _parse_cn_number(raw)
    except Exception:
        return None


def _spoken_figs(txt) -> set:
    out = set()
    for m in _CN_FIG.finditer(str(txt or "")):
        raw = m.group(2).strip("點")
        if len(raw) < 2 and not m.group(1):
            continue
        v = _cn_value(raw)
        if v:
            out.add(v)
        if raw[-1:] in _FIG_UNIT:
            # 一點八九億 cannot be parsed whole (the fraction reader stops at 億),
            # and 三百五十四億 is often printed without its unit.
            b = _cn_value(raw[:-1])
            if b:
                out.add(b)
                out.add(b * _FIG_UNIT[raw[-1]])
    return out


def _fig_hit(card: set, spoken: set) -> bool:
    return any(abs(a - b) <= max(0.005 * abs(a), 1e-9) for a in card for b in spoken)


def attach_speech_cues(beats: list, captions: list, fps: int) -> None:
    """Annotate each beat with _stat_lf / _bar_lf / _pt_lf / _act, in frames."""
    hit = {"stat": 0, "bars": 0, "pts": 0}
    want = {"stat": 0, "bars": 0, "pts": 0}
    lead_fig = int(round(fps * 0.30))      # start the roll just before the word
    lead_pt = int(round(fps * 0.25))
    for b in beats:
        rng = [(k, c) for k, c in enumerate(captions)
               if c["start"] < b["end"] and c["end"] > b["start"]]
        if not rng:
            continue
        b0 = b["start"]
        spoken = {k: _spoken_figs(c["text"]) for k, c in rng}

        def _when(card_figs, _rng=rng, _spoken=spoken, _b0=b0):
            if not card_figs:
                return None
            for k, c in _rng:
                if _fig_hit(card_figs, _spoken[k]):
                    return max(0, int(round((c["start"] - _b0) * fps)) - lead_fig)
            return None

        if b.get("statValue"):
            want["stat"] += 1
            lf = _when(_card_figs(b.get("statValue")))
            if lf is not None:
                b["_stat_lf"] = lf
                hit["stat"] += 1

        bars = (b.get("bars") or [])[:5]
        if bars:
            want["bars"] += 1
            lfs = [_when(_card_figs(x.get("display") or x.get("value"))) for x in bars]
            # All or nothing: a chart where only some bars wait for the voice
            # reads as a glitch, not as timing.
            if all(x is not None for x in lfs):
                b["_bar_lf"] = lfs
                hit["bars"] += 1

        pts = b.get("points") or []
        if pts:
            want["pts"] += 1
            pbg = [_bigrams(x) for x in pts]
            first = [None] * len(pts)
            act, cur = {}, None
            for k, c in rng:
                cbg = _bigrams(c["text"])
                best, score = None, 1          # 2 shared 2-grams minimum
                for idx, g in enumerate(pbg):
                    sc = len(g & cbg)
                    if sc > score:
                        best, score = idx, sc
                if best is not None:
                    cur = best
                    if first[best] is None:
                        first[best] = max(0, int(round((c["start"] - b0) * fps)) - lead_pt)
                if cur is not None:
                    act[k] = cur
            if any(x is not None for x in first):
                b["_pt_lf"] = first
                b["_act"] = act
                hit["pts"] += 1
    print(f"[cue] 對到語音：大數字 {hit['stat']}/{want['stat']}、"
          f"長條圖 {hit['bars']}/{want['bars']}、條列 {hit['pts']}/{want['pts']}", flush=True)


def _point_start(beat, i, n, beat_dur, fps, frac) -> int:
    """Never later than the old fixed stagger -- a bad match must not hide text."""
    timer = int((i * frac / max(1, n)) * beat_dur * fps)
    cues = beat.get("_pt_lf")
    if cues and i < len(cues) and cues[i] is not None:
        return min(timer, cues[i])
    return timer


def _active_point(beat, n, lf, beat_dur, fps, frac, cap_i) -> int:
    """Exactly one bullet is lit. The old test lit several at once: it asked
    "is this the last one, or is the next one's timer still in the future",
    which is true for every bullet early in the card."""
    act = beat.get("_act")
    if act:
        v = act.get(cap_i)
        if v is not None:
            return min(v, n - 1)
    for i in range(n):
        if lf < int(((i + 1) * frac / max(1, n)) * beat_dur * fps):
            return i
    return n - 1


STAGE_CLIP = skia.Rect.MakeLTRB(0, 112, W, 866)
# Hand-off styles and how long each one runs. Measured on the 2026-12-10
# preview: a full-screen-width push over 0.34 s was the first thing tried and
# it was far too loud for a card that changes every 23 seconds.
TRANS_SEC = {"none": 0.0, "fade": 0.30, "wipe": 0.42, "slide": 0.30}


def draw_stage(canvas, beat, *, lf, beat_dur, beat_prog, fps, fonts, img_cache,
               ch_label, cap_i, alpha=1.0, dx=0.0, flat=False):
    """Draw one beat's card.

    alpha fades the whole card as one layer, dx shifts it sideways, and flat
    suppresses the 32 px vertical entry rise -- a card that rises AND travels
    arrives diagonally, which reads as a wobble.
    """
    accent_hex = beat.get("accent", "#38bdf8")
    accent = hex_to_color(accent_hex)
    accent_soft = hex_to_color(accent_hex, 42)
    p_accent = skia.Paint(Color=accent, AntiAlias=True)
    p_white, p_dark, p_muted, p_light = P_WHITE, P_DARK, P_MUTED, P_LIGHT
    pop = ease_out_back(lf / max(1.0, fps * 0.45))
    slide_y = 0.0 if flat else (1.0 - ease_out_cubic(lf / max(1.0, fps * 0.45))) * 32.0
    base = canvas.getSaveCount()
    canvas.save()
    if alpha < 0.999:
        canvas.saveLayerAlpha(STAGE_CLIP, int(round(255 * max(0.0, alpha))))
    if dx:
        canvas.translate(dx, 0)
    # Main Stage: top=124, left=56, right=1864 (w=1808), bottom=856 (h=732)
    # The beat builders emit two vocabularies for the same cards. Before this
    # map, stat_card / compare_card / bullets_card / bar_chart / hero_photo
    # all fell through to the takeaway branch, which reads only `points`:
    # on 2026-12-10 that left 10 of 29 cards as a badge and a headline on an
    # empty frame, and the bar chart's 223/354/387 億 were never drawn at all.
    btype = _TYPE_ALIASES.get(beat.get("type", "takeaway_card"), beat.get("type", "takeaway_card"))
    sx, sy, sw, sh = 56, 126, 1808, 722
    p_accent = skia.Paint(Color=accent, AntiAlias=True)

    if btype == "chapter_title":
        draw_rrect(canvas, sx, sy, sw, sh, 34, fill_color=skia.Color(15, 23, 42), stroke_color=accent, stroke_w=5)
        iname = beat.get("image")
        if iname in img_cache:
            draw_cover_image(canvas, img_cache[iname], sx + 4, sy + 4, sw - 8, sh - 8, 30, scale=1.0 + 0.08 * beat_prog, alpha=124)
            draw_photo_credit(canvas, fonts[28], beat.get("image_credit_text"),
                              sx + sw - 4, sy + sh - 4)
        badge = beat.get("badge") or ch_label
        bw = fonts[38].measureText(badge) + 64
        draw_rrect(canvas, W / 2 - bw / 2, sy + 180 + slide_y, bw, 62, 14, fill_color=accent)
        canvas.drawString(badge, W / 2 - bw / 2 + 32, sy + 224 + slide_y, fonts[38], p_dark)
        draw_text_wrapped(canvas, beat.get("headline", ""), W / 2, sy + 345 + slide_y, fonts[82], p_white, 1600, 96, 2, align="center")
        if beat.get("sub"):
            draw_text_wrapped(canvas, beat["sub"], W / 2, sy + 455 + slide_y, fonts[44], p_muted, 1560, 58, 2, align="center")

    elif btype == "photo_card":
        lw = 910
        rx = sx + lw + 36
        rw = sw - lw - 36
        draw_rrect(canvas, sx, sy, lw, sh, 30, fill_color=skia.Color(2, 6, 23), stroke_color=accent, stroke_w=5)
        iname = beat.get("image", "brand_coffee.jpg")
        if iname in img_cache:
            draw_cover_image(
                canvas, img_cache[iname], sx + 4, sy + 4, lw - 8, sh - 82, 26,
                scale=1.0 + 0.09 * beat_prog, pan_x=-18 + 36 * beat_prog,
            )
        if iname in img_cache:
            draw_photo_credit(canvas, fonts[28], beat.get("image_credit_text"),
                              sx + lw - 4, sy + sh - 78)
        draw_rrect(canvas, sx + 4, sy + sh - 78, lw - 8, 74, 0, fill_color=skia.Color(15, 23, 42))
        canvas.drawString(f"{beat.get('photoCaption') or ch_label}", sx + 26, sy + sh - 28, fonts[36], p_light)

        draw_rrect(canvas, rx, sy + slide_y, rw, sh, 30, fill_color=skia.Color(30, 41, 59), stroke_color=skia.Color(51, 65, 85), stroke_w=4)
        badge = beat.get("badge", "重點解析")
        bw = fonts[36].measureText(badge) + 44
        draw_rrect(canvas, rx + 40, sy + 46 + slide_y, bw, 54, 12, fill_color=accent_soft, stroke_color=accent, stroke_w=2)
        canvas.drawString(badge, rx + 62, sy + 85 + slide_y, fonts[36], p_accent)
        next_y = draw_text_wrapped(canvas, beat.get("headline", ""), rx + 40, sy + 174 + slide_y, fonts[56], p_white, rw - 80, 70, 2)
        pts = beat.get("points", [])
        py = max(next_y + 26, sy + 280 + slide_y)
        for i, pt in enumerate(pts):
            st_f = _point_start(beat, i, len(pts), beat_dur, fps, 0.45)
            if lf < st_f:
                continue
            age = lf - st_f
            ox = (1.0 - ease_out_cubic(age / max(1.0, fps * 0.35))) * 36.0
            active = (i == _active_point(beat, len(pts), lf, beat_dur, fps, 0.45, cap_i))
            box_c = skia.Color(23, 37, 84) if active else skia.Color(15, 23, 42)
            draw_rrect(canvas, rx + 40 + ox, py, rw - 80, 124, 14, fill_color=box_c)
            draw_rrect(canvas, rx + 40 + ox, py, 10, 124, 4, fill_color=accent)
            draw_text_wrapped(canvas, pt, rx + 68 + ox, py + 54, fonts[42], p_light, rw - 128, 52, 2)
            py += 146

    elif btype == "stat_pop":
        lw = 810
        rx = sx + lw + 38
        rw = sw - lw - 38
        cy = sy + 40
        ch_h = sh - 80
        sc = 0.88 + 0.12 * min(1.05, pop)
        canvas.save()
        canvas.translate(sx + lw / 2, cy + ch_h / 2)
        canvas.scale(sc, sc)
        canvas.translate(-(sx + lw / 2), -(cy + ch_h / 2))
        draw_rrect(canvas, sx, cy, lw, ch_h, 34, fill_color=skia.Color(30, 41, 59), stroke_color=accent, stroke_w=6)
        canvas.drawString(beat.get("statLabel", "關鍵數字"), sx + 48, cy + 120, fonts[40], p_accent)
        stat_txt = format_animated_stat(beat.get("statValue", ""), lf - int(beat.get("_stat_lf") or 0), fps)
        sf = fonts[108] if len(stat_txt) > 6 else fonts[138]
        canvas.drawString(stat_txt, sx + 48, cy + 290, sf, p_white)
        draw_text_wrapped(canvas, beat.get("statSub", ""), sx + 48, cy + 390, fonts[42], p_muted, lw - 96, 56, 3)
        canvas.restore()

        draw_rrect(canvas, rx, cy + slide_y, rw, ch_h, 34, fill_color=skia.Color(15, 23, 42), stroke_color=skia.Color(51, 65, 85), stroke_w=4)
        ny = draw_text_wrapped(canvas, beat.get("headline", ""), rx + 48, cy + 130 + slide_y, fonts[56], p_white, rw - 96, 72, 2)
        py = max(ny + 42, cy + 260 + slide_y)
        for pt in beat.get("points", []):
            canvas.drawString("•", rx + 48, py, fonts[42], p_accent)
            py = draw_text_wrapped(canvas, pt, rx + 88, py, fonts[42], p_light, rw - 136, 56, 2) + 28

    elif btype == "vs_split":
        draw_text_wrapped(canvas, beat.get("headline", ""), W / 2, sy + 72, fonts[60], p_white, 1700, 74, 1, align="center")
        cw = (sw - 40) / 2
        cy = sy + 124
        ch_h = sh - 144
        lc = hex_to_color(beat.get("leftColor", "#38bdf8"))
        rc = hex_to_color(beat.get("rightColor", "#fb7185"))
        draw_rrect(canvas, sx, cy + slide_y, cw, ch_h, 32, fill_color=skia.Color(30, 41, 59), stroke_color=lc, stroke_w=6)
        canvas.drawString(beat.get("leftTitle", ""), sx + 44, cy + 104 + slide_y, fonts[52], skia.Paint(Color=lc, AntiAlias=True))
        py = cy + 196 + slide_y
        for pt in beat.get("leftPoints", []):
            py = draw_text_wrapped(canvas, f"• {pt}", sx + 44, py, fonts[42], p_light, cw - 88, 56, 2) + 28

        rx = sx + cw + 40
        draw_rrect(canvas, rx, cy + slide_y * 1.3, cw, ch_h, 32, fill_color=skia.Color(30, 41, 59), stroke_color=rc, stroke_w=6)
        canvas.drawString(beat.get("rightTitle", ""), rx + 44, cy + 104 + slide_y * 1.3, fonts[52], skia.Paint(Color=rc, AntiAlias=True))
        py = cy + 196 + slide_y * 1.3
        for pt in beat.get("rightPoints", []):
            py = draw_text_wrapped(canvas, f"• {pt}", rx + 44, py, fonts[42], p_light, cw - 88, 56, 2) + 28

    elif btype == "trend_chart":
        lw = 940
        rx = sx + lw + 38
        rw = sw - lw - 38
        cy = sy + 40
        ch_h = sh - 80
        draw_rrect(canvas, sx, cy, lw, ch_h, 32, fill_color=skia.Color(30, 41, 59), stroke_color=accent, stroke_w=5)
        canvas.drawString(beat.get("chartTitle") or beat.get("headline", ""), sx + 44, cy + 84, fonts[44], p_accent)
        # Animated vector trend polyline
        pts_up = [(60, 460), (200, 410), (330, 425), (470, 310), (610, 270), (740, 195), (860, 155)]
        pts_dn = [(60, 165), (200, 200), (330, 185), (470, 295), (610, 275), (740, 405), (860, 465)]
        pts_line = pts_up if beat.get("direction") == "up" else pts_dn
        p_grid = skia.Paint(Color=skia.Color(51, 65, 85), StrokeWidth=3)
        for gy in [180, 315, 450]:
            canvas.drawLine(sx + 44, cy + gy, sx + lw - 44, cy + gy, p_grid)
        draw_frac = ease_out_cubic(lf / max(1.0, fps * 1.3))
        path = skia.Path()
        path.moveTo(sx + pts_line[0][0], cy + pts_line[0][1])
        seg_total = len(pts_line) - 1
        seg_prog = draw_frac * seg_total
        for i in range(seg_total):
            if seg_prog >= i + 1:
                path.lineTo(sx + pts_line[i + 1][0], cy + pts_line[i + 1][1])
            elif seg_prog > i:
                f = seg_prog - i
                nx = pts_line[i][0] + (pts_line[i + 1][0] - pts_line[i][0]) * f
                ny = pts_line[i][1] + (pts_line[i + 1][1] - pts_line[i][1]) * f
                path.lineTo(sx + nx, cy + ny)
                break
        p_tr = skia.Paint(Color=accent, AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=15, StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)
        canvas.drawPath(path, p_tr)
        if draw_frac > 0.92:
            canvas.drawCircle(sx + pts_line[-1][0], cy + pts_line[-1][1], 16, skia.Paint(Color=skia.Color(253, 224, 71), AntiAlias=True))
        canvas.drawString(beat.get("chartFooter", ""), sx + 44, cy + ch_h - 40, fonts[40], p_light)

        draw_rrect(canvas, rx, cy + slide_y, rw, ch_h, 32, fill_color=skia.Color(15, 23, 42), stroke_color=skia.Color(51, 65, 85), stroke_w=4)
        ny = draw_text_wrapped(canvas, beat.get("headline", ""), rx + 44, cy + 130 + slide_y, fonts[54], p_white, rw - 88, 70, 2)
        py = max(ny + 42, cy + 250 + slide_y)
        for pt in beat.get("points", []):
            py = draw_text_wrapped(canvas, f"• {pt}", rx + 44, py, fonts[42], p_light, rw - 88, 56, 2) + 28

    elif btype == "bar_chart":
        lw = 940
        rx = sx + lw + 38
        rw = sw - lw - 38
        cy = sy + 40
        ch_h = sh - 80
        draw_rrect(canvas, sx, cy, lw, ch_h, 32, fill_color=skia.Color(30, 41, 59), stroke_color=accent, stroke_w=5)
        canvas.drawString(beat.get("chartTitle") or beat.get("headline", ""), sx + 44, cy + 84, fonts[44], p_accent)
        bars = beat.get("bars", [])[:5]
        if bars:
            vals = [abs(float(b.get("value", 0) or 0)) for b in bars]
            vmax = max(vals + [1.0])
            track_x, track_w = sx + 300, lw - 360
            n = len(bars)
            # Reserve the footer strip, otherwise the last bar sits on top of it
            slot = (ch_h - 150 - 96) / n
            bar_h = min(74.0, slot * 0.58)
            grow = ease_out_cubic(lf / max(1.0, fps * 1.15))
            bar_lf = beat.get("_bar_lf")
            if bar_lf is not None and len(bar_lf) < n:
                bar_lf = None
            for i, bar in enumerate(bars):
                by = cy + 150 + slot * i + (slot - bar_h) / 2
                full_w = track_w * (vals[i] / vmax)
                # stagger: each bar starts after the one above it
                if bar_lf is None:
                    bgrow = ease_out_cubic(max(0.0, min(1.0, grow * n - i)))
                else:
                    bgrow = ease_out_cubic((lf - bar_lf[i]) / max(1.0, fps * 0.8))
                now_w = full_w * bgrow
                draw_rrect(canvas, track_x, by, track_w, bar_h, bar_h / 2, fill_color=skia.Color(15, 23, 42))
                if now_w > 3:
                    draw_rrect(canvas, track_x, by, now_w, bar_h, bar_h / 2,
                               fill_color=hex_to_color(bar.get("color") or accent_hex))
                canvas.drawString(str(bar.get("label", "")), sx + 44, by + bar_h * 0.72, fonts[40], p_light)
                if bgrow > 0.5:
                    disp = str(bar.get("display") or bar.get("value", ""))
                    dw = fonts[40].measureText(disp)
                    # Outside the bar when it fits, otherwise inside in dark
                    # ink -- white on a light bar end was unreadable.
                    if track_x + now_w + 18 + dw <= track_x + track_w:
                        canvas.drawString(disp, track_x + now_w + 18, by + bar_h * 0.72, fonts[40], p_white)
                    else:
                        canvas.drawString(disp, track_x + now_w - dw - 20, by + bar_h * 0.72, fonts[40], p_dark)
        pts_bc = beat.get("points", [])
        # The footer goes under the bars only when the right panel is busy
        # with bullets; otherwise it moves right and must not print twice.
        if pts_bc:
            canvas.drawString(beat.get("chartFooter", ""), sx + 44, cy + ch_h - 40, fonts[40], p_light)

        draw_rrect(canvas, rx, cy + slide_y, rw, ch_h, 32, fill_color=skia.Color(15, 23, 42), stroke_color=skia.Color(51, 65, 85), stroke_w=4)
        # The badge often carries its own figure ("AI 晶片飆升 245%"); without
        # it that number is spoken but never shown.
        bc_badge = beat.get("badge")
        hy = cy + 130 + slide_y
        if bc_badge:
            bbw = fonts[36].measureText(bc_badge) + 48
            draw_rrect(canvas, rx + 44, cy + 56 + slide_y, bbw, 56, 12, fill_color=accent)
            canvas.drawString(bc_badge, rx + 68, cy + 96 + slide_y, fonts[36], p_dark)
            hy = cy + 186 + slide_y
        ny = draw_text_wrapped(canvas, beat.get("headline", ""), rx + 44, hy, fonts[54], p_white, rw - 88, 70, 2)
        if pts_bc:
            py = max(ny + 42, cy + 250 + slide_y)
            for pt in pts_bc:
                py = draw_text_wrapped(canvas, f"• {pt}", rx + 44, py, fonts[42], p_light, rw - 88, 56, 2) + 28
        elif beat.get("chartFooter"):
            # Without bullets the right panel was an empty box; the footer
            # line reads better here than squeezed under the bars.
            draw_text_wrapped(canvas, beat["chartFooter"], rx + 44, max(ny + 90, cy + 300 + slide_y),
                              fonts[44], p_light, rw - 88, 60, 4)

    elif btype == "hero_photo":
        draw_rrect(canvas, sx, sy, sw, sh, 34, fill_color=skia.Color(2, 6, 23), stroke_color=accent, stroke_w=5)
        iname = beat.get("image")
        if iname in img_cache:
            draw_cover_image(canvas, img_cache[iname], sx + 4, sy + 4, sw - 8, sh - 8, 30,
                             scale=1.0 + 0.07 * beat_prog, pan_x=-14 + 28 * beat_prog)
            draw_photo_credit(canvas, fonts[28], beat.get("image_credit_text"), sx + sw - 4, sy + sh - 214)
        # Scrim, so the headline stays legible over a bright photo
        draw_rrect(canvas, sx + 4, sy + sh - 212, sw - 8, 208, 0,
                   fill_color=skia.ColorSetARGB(216, 2, 6, 23))
        badge = beat.get("badge") or ch_label
        bw = fonts[36].measureText(badge) + 48
        draw_rrect(canvas, sx + 48, sy + sh - 190 + slide_y, bw, 56, 12, fill_color=accent)
        canvas.drawString(badge, sx + 72, sy + sh - 150 + slide_y, fonts[36], p_dark)
        if beat.get("caption"):
            canvas.drawString(str(beat["caption"])[:44], sx + 48 + bw + 26, sy + sh - 150 + slide_y, fonts[36], p_light)
        draw_text_wrapped(canvas, beat.get("headline", ""), sx + 48, sy + sh - 78 + slide_y,
                          fonts[56], p_white, sw - 140, 66, 1)

    else:  # takeaway_card
        tx, tw = sx + 54, sw - 108
        draw_rrect(canvas, tx, sy + 20 + slide_y, tw, sh - 40, 36, fill_color=skia.Color(30, 41, 59), stroke_color=accent, stroke_w=6)
        badge = beat.get("badge") or ch_label
        bw = fonts[36].measureText(badge) + 48
        draw_rrect(canvas, tx + 52, sy + 64 + slide_y, bw, 56, 12, fill_color=accent)
        canvas.drawString(badge, tx + 76, sy + 104 + slide_y, fonts[36], p_dark)
        canvas.drawString(beat.get("headline", ""), tx + 52 + bw + 24, sy + 108 + slide_y, fonts[56], p_white)

        # The photo belongs here. Before this, takeaway_card drew no image at
        # all: on 2026-12-10 that was 14 of 29 cards, and 19 of the 26
        # generated photos never reached the screen. The empty half of the
        # card was what looked hollow -- a background animation was papering
        # over a hole the photo should fill.
        iname = beat.get("image")
        if iname in img_cache:
            ph_w, ph_pad = 700, 36
            ph_x = tx + tw - ph_pad - ph_w
            ph_y = sy + 168 + slide_y
            ph_h = (sh - 40) - 148 - ph_pad
            draw_cover_image(canvas, img_cache[iname], ph_x, ph_y, ph_w, ph_h, 20,
                             scale=1.0 + 0.06 * beat_prog, pan_x=-10 + 20 * beat_prog)
            draw_photo_credit(canvas, fonts[28], beat.get("image_credit_text"),
                              ph_x + ph_w, ph_y + ph_h)
            col_w = ph_x - (tx + 52) - 40
        else:
            col_w = tw - 104

        pts = beat.get("points", [])
        py = sy + 168 + slide_y
        for i, pt in enumerate(pts):
            st_f = _point_start(beat, i, len(pts), beat_dur, fps, 0.5)
            if lf < st_f:
                continue
            age = lf - st_f
            ox = (1.0 - ease_out_cubic(age / max(1.0, fps * 0.35))) * 36.0
            active = (i == _active_point(beat, len(pts), lf, beat_dur, fps, 0.5, cap_i))
            box_c = skia.Color(23, 37, 84) if active else skia.Color(15, 23, 42)
            draw_rrect(canvas, tx + 52 + ox, py, col_w, 134, 16, fill_color=box_c)
            draw_rrect(canvas, tx + 52 + ox, py, 10, 134, 4, fill_color=accent)
            # Centre the text in the fixed 134 px box. With the narrower
            # column more bullets wrap to two lines, and a fixed baseline
            # pushed the second line onto the box's bottom edge.
            n_lines = len(wrap_lines(pt, fonts[44], col_w - 56, 2))
            base_y = py + (134 - (n_lines - 1) * 56) / 2 + 9
            draw_text_wrapped(canvas, pt, tx + 86 + ox, base_y, fonts[44], p_light, col_w - 56, 56, 2)
            py += 156
    canvas.restoreToCount(base)



def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--storyboard", default=str(SRC_DIR / "storyboard_v3.json"))
    parser.add_argument("--out-mp4", default=str(OUT_DIR / "2026-12-08_youtube_nvenc_24fps.mp4"))
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--upload-title", default="")
    parser.add_argument("--description-file", default="")
    parser.add_argument("--thumbnail", default="")
    parser.add_argument("--privacy", default="public")
    parser.add_argument("--start-sec", type=float, default=0.0,
                        help="Skip the first N seconds (preview builds).")
    parser.add_argument("--transition", default="fade", choices=sorted(TRANS_SEC),
                        help="How one card hands over to the next.")
    parser.add_argument("--max-sec", type=float, default=0.0,
                        help="Render only the first N seconds (preview builds).")
    args = parser.parse_args()

    t0 = time.time()
    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    beats = sb["beats"]
    captions = sb["captions"]
    total_dur = float(sb["durationSec"])
    fps = args.fps
    # Preview window. Shifting the whole timeline is simpler than teaching the
    # frame loop an offset, and it keeps the speech cues on the same clock.
    if args.start_sec > 0:
        off = args.start_sec
        for _b in beats:
            _b["start"] -= off
            _b["end"] -= off
        for _c in captions:
            _c["start"] -= off
            _c["end"] -= off
        total_dur = max(1.0, total_dur - off)
    total_frames = int(math.ceil(total_dur * fps))
    if args.max_sec > 0:
        total_dur = min(total_dur, args.max_sec)
        total_frames = int(math.ceil(total_dur * fps))
    brand = sb.get("brandName", "早安咖啡聊世界")
    date_label = sb.get("dateLabel", "")
    audio_path = PUB_DIR / sb["audioFile"]

    tf = load_typeface()
    fonts = {sz: skia.Font(tf, sz) for sz in [28, 32, 34, 36, 38, 40, 42, 44, 48, 52, 54, 56, 58, 60, 64, 76, 82, 108, 138]}

    # Preload all referenced images into RAM once (zero disk I/O during render!)
    img_cache = {}
    for b in beats:
        iname = b.get("image")
        if iname and iname not in img_cache:
            p = PUB_DIR / iname
            if p.exists():
                img_cache[iname] = skia.Image.open(str(p))

    out_mp4 = Path(args.out_mp4).resolve()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Launch FFmpeg with RTX 4070 h264_nvenc hardware encoder receiving raw RGBA frames!
    ff_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgba",
        "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
        *(["-ss", str(args.start_sec)] if args.start_sec > 0 else []),
        "-i", str(audio_path),
        "-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "20", "-b:v", "0",
        "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-shortest",
        str(out_mp4),
    ]
    print(f"[skia-nvenc] Rendering {total_frames} frames ({total_dur/60:.2f} min @ {fps}fps) with RTX 4070 h264_nvenc...", flush=True)
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)

    # MUST be explicit RGBA. skia.Surface(W, H) uses Skia's native N32 layout,
    # which is BGRA on Windows, while FFmpeg above is told -pix_fmt rgba. From
    # 2026-12-08 (the renderer's first commit) to 2026-12-10 every frame went
    # out with R and B swapped: skin turned blue, the #38bdf8 accent rendered
    # amber, the #020617 background rendered brown, the red ON AIR badge blue.
    # It looked like a deliberate palette, so nobody caught it. If you change
    # the surface or the pix_fmt, re-check a known pixel (see tools below).
    trans = args.transition
    attach_speech_cues(beats, captions, fps)

    surface = skia.Surface(skia.ImageInfo.Make(
        W, H, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType))
    canvas = surface.getCanvas()

    p_white, p_dark, p_muted, p_light = P_WHITE, P_DARK, P_MUTED, P_LIGHT

    b_idx = 0
    c_idx = 0
    n_beats = len(beats)
    n_caps = len(captions)

    for frame in range(total_frames):
        now = frame / fps
        while b_idx + 1 < n_beats and now >= beats[b_idx]["end"]:
            b_idx += 1
        while c_idx + 1 < n_caps and now >= captions[c_idx]["end"]:
            c_idx += 1

        beat = beats[b_idx]
        cap = captions[c_idx]

        lf = max(0, int(round((now - beat["start"]) * fps)))
        beat_dur = max(1.0, beat["end"] - beat["start"])
        beat_prog = min(1.0, max(0.0, (now - beat["start"]) / beat_dur))

        accent_hex = beat.get("accent", "#38bdf8")
        accent = hex_to_color(accent_hex)
        p_accent = skia.Paint(Color=accent, AntiAlias=True)
        bg_rgb = BG_THEMES.get(beat.get("theme", "slate"), (15, 23, 42))

        canvas.clear(rgb_color(bg_rgb))

        # Drifting geometric background accents + top beat progress line
        p_orb = skia.Paint(Color=hex_to_color(accent_hex, 36), AntiAlias=True)
        canvas.drawCircle(1760 + math.sin(now * 0.55) * 42, 140 + math.cos(now * 0.4) * 28, 240, p_orb)
        canvas.drawCircle(140 + math.cos(now * 0.45) * 38, 860 + math.sin(now * 0.5) * 30, 190, p_orb)
        p_line_bg = skia.Paint(Color=skia.Color(51, 65, 85), StrokeWidth=2)
        canvas.drawLine(0, 106, W, 106, p_line_bg)
        p_line_fg = skia.Paint(Color=accent, StrokeWidth=4)
        canvas.drawLine(0, 106, W * beat_prog, 106, p_line_fg)

        # Top HUD
        draw_rrect(canvas, 52, 28, 148, 52, 10, fill_color=skia.Color(239, 68, 68), stroke_color=skia.Color(2, 6, 23), stroke_w=3)
        canvas.drawString("ON AIR", 72, 66, fonts[32], p_white)
        canvas.drawString(f"{brand}  •  {date_label}", 220, 66, fonts[36], p_light)

        ch_label = beat.get("chapter", "國際財經早報")
        ch_w = fonts[34].measureText(ch_label) + 54
        draw_rrect(canvas, W - 52 - ch_w, 26, ch_w, 56, 28, fill_color=skia.Color(30, 41, 59), stroke_color=accent, stroke_w=3)
        canvas.drawString(ch_label, W - 52 - ch_w + 27, 65, fonts[34], p_light)

        # Main Stage. The hand-off between beats is deliberately small: a card
        # changes every 23 s on average, so anything with real travel in it
        # becomes the thing you watch instead of the content.
        st_args = dict(fps=fps, fonts=fonts, img_cache=img_cache, cap_i=c_idx)
        trans_f = max(1, int(round(fps * TRANS_SEC[trans])))
        if trans == "none" or b_idx == 0 or lf >= trans_f:
            draw_stage(canvas, beat, lf=lf, beat_dur=beat_dur, beat_prog=beat_prog,
                       ch_label=ch_label, **st_args)
        else:
            k = ease_out_cubic(lf / trans_f)
            prev = beats[b_idx - 1]
            prev_args = dict(lf=int(round((beat["start"] - prev["start"]) * fps)),
                             beat_dur=max(1.0, prev["end"] - prev["start"]), beat_prog=1.0,
                             ch_label=prev.get("chapter", ch_label))
            canvas.save()
            canvas.clipRect(STAGE_CLIP)
            if trans == "fade":
                # Nothing travels; the new card still rises 32 px on its own
                # clock, which is where what little motion there is comes from.
                draw_stage(canvas, prev, alpha=1.0 - k, flat=True, **prev_args, **st_args)
                draw_stage(canvas, beat, lf=lf, beat_dur=beat_dur, beat_prog=beat_prog,
                           ch_label=ch_label, alpha=k, **st_args)
            elif trans == "wipe":
                # The old card is uncovered rather than pushed: an accent edge
                # sweeps across and the new card is already behind it.
                draw_stage(canvas, prev, alpha=1.0, flat=True, **prev_args, **st_args)
                edge = STAGE_CLIP.left() + k * STAGE_CLIP.width()
                canvas.save()
                canvas.clipRect(skia.Rect.MakeLTRB(STAGE_CLIP.left(), STAGE_CLIP.top(),
                                                   edge, STAGE_CLIP.bottom()))
                draw_stage(canvas, beat, lf=lf, beat_dur=beat_dur, beat_prog=beat_prog,
                           ch_label=ch_label, flat=True, **st_args)
                canvas.restore()
                if 0.02 < k < 0.98:
                    canvas.drawRect(skia.Rect.MakeXYWH(edge - 3, STAGE_CLIP.top(), 6,
                                                       STAGE_CLIP.height()), p_accent)
            else:  # "slide": the same hand-off, but 160 px instead of a screen width
                draw_stage(canvas, prev, alpha=1.0 - k, dx=-k * 160.0, flat=True,
                           **prev_args, **st_args)
                draw_stage(canvas, beat, lf=lf, beat_dur=beat_dur, beat_prog=beat_prog,
                           ch_label=ch_label, alpha=k, dx=(1.0 - k) * 160.0, flat=True,
                           **st_args)
            canvas.restore()

        # Extra-large Mobile-First Subtitle Bar + Living Audio Equalizer
        sp_color = skia.Color(244, 114, 182) if cap["speaker"] == "Peggy" else skia.Color(56, 189, 248)
        draw_rrect(canvas, 52, 876, W - 104, 166, 26, fill_color=skia.Color(2, 6, 23), stroke_color=sp_color, stroke_w=5)
        draw_rrect(canvas, 84, 922, 164, 72, 14, fill_color=sp_color)
        canvas.drawString(cap["speaker"], 114, 971, fonts[38], p_dark)

        # Equalizer bars
        p_eq = skia.Paint(Color=sp_color, AntiAlias=True)
        for bi in range(5):
            bh = 12 + abs(math.sin(now * 9.5 + bi * 1.4)) * 36
            draw_rrect(canvas, 272 + bi * 13, 958 - bh / 2, 7, bh, 4, fill_color=sp_color)

        cap_txt = cap["text"]
        sfont = fonts[64] if len(cap_txt) <= 15 else (fonts[58] if len(cap_txt) <= 20 else fonts[52])
        draw_text_wrapped(canvas, cap_txt, 360, 978, sfont, p_white, W - 440, 68, 2)

        # Bottom episode progress bar
        p_pb_bg = skia.Paint(Color=skia.Color(30, 41, 59))
        canvas.drawRect(skia.Rect.MakeXYWH(0, H - 8, W, 8), p_pb_bg)
        canvas.drawRect(skia.Rect.MakeXYWH(0, H - 8, W * (frame / max(1, total_frames)), 8), p_accent)

        img = surface.makeImageSnapshot()
        proc.stdin.write(img.tobytes())

        if (frame + 1) % 2400 == 0 or frame + 1 == total_frames:
            el = time.time() - t0
            fps_real = (frame + 1) / max(0.1, el)
            eta = (total_frames - (frame + 1)) / max(0.1, fps_real)
            print(f"[skia-nvenc] {frame+1}/{total_frames} ({(frame+1)*100/total_frames:.1f}%) | {fps_real:.1f} fps | elapsed {el:.0f}s | ETA {eta:.0f}s", flush=True)

    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FFmpeg h264_nvenc exited with code {rc}")

    total_sec = time.time() - t0
    mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"[skia-nvenc] DONE: {out_mp4} ({mb:.1f} MB) in {total_sec:.1f}s ({total_sec/60:.2f} min)!", flush=True)

    if args.upload_title:
        up_cmd = [
            sys.executable, str(REPO_DIR / "youtube_uploader.py"),
            "--video", str(out_mp4),
            "--title", args.upload_title,
            "--privacy", args.privacy,
        ]
        if args.description_file:
            up_cmd += ["--description-file", args.description_file]
        if args.thumbnail:
            up_cmd += ["--thumbnail", args.thumbnail]
        subprocess.run(up_cmd, cwd=str(REPO_DIR), check=True)


if __name__ == "__main__":
    main()
