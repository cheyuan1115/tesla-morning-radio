# -*- coding: utf-8 -*-
"""Check that the figures the hosts say out loud also reach the screen.

Measured on the 2026-12-10 special: 22 figures in the script, 16 on screen.
The six that never appeared included the lead story's whole numeric spine --
"暴增 97%，輾壓市場原本預估的三百三十一億" -- so the viewer heard the numbers
while the picture showed nothing. This module turns that into a gate.

The script writes numbers as Chinese numerals for TTS and the cards write them
as digits, so both sides are converted to values before comparing. Getting that
wrong is easy: a character class that includes 億 swallows the unit and turns
三百五十四億 into 3.54e10 while the card says 354, which reads as a miss.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from script_generator import _parse_cn_number  # noqa: E402

_CN = "零一二三四五六七八九十百千兩"          # units deliberately excluded
_UNIT = {"億": 1e8, "萬": 1e4, "兆": 1e12}
_CN_RE = re.compile(rf"(百分之)?([{_CN}點]{{1,12}})(億|萬|兆)?")
_AR_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(億|萬|兆)?")

# Years are spoken constantly and belong in prose, not on a stat card.
_YEAR_RE = re.compile(r"^(二零|20)[零一二三四五六七八九\d]{2}$")

# "一兩天", "十二月", "兩三個" are speech, not data. Without these filters the
# report fills with noise: 一兩 parses as 2 and 十二 as 12.
_COUNTER_AFTER = set("月日個些下次天點分秒歲樓號位名句字步件")
_APPROX_PAIRS = {"一兩", "兩三", "三四", "四五", "五六", "六七", "七八", "八九", "三五"}

# What each layout actually paints, read off render_fast_nvenc.py. Checking the
# whole beat JSON instead was wrong: on 2026-12-10 the bar chart's 223/354/387
# 億 sat in a `bars` array that no branch read, so the checker called them shown
# while the screen was blank. A field only counts if its layout draws it.
_LAYOUT_FIELDS = {
    "chapter_title": {"badge", "headline", "sub"},
    "photo_card": {"badge", "headline", "points", "photoCaption"},
    "stat_pop": {"headline", "points", "statLabel", "statSub", "statValue"},
    "vs_split": {"headline", "leftTitle", "leftPoints", "rightTitle", "rightPoints"},
    "trend_chart": {"chartTitle", "chartFooter", "headline", "points"},
    "bar_chart": {"badge", "chartTitle", "chartFooter", "headline", "points", "bars"},
    "hero_photo": {"badge", "caption", "headline"},
    "takeaway_card": {"badge", "headline", "points"},
}
# Must stay in step with _TYPE_ALIASES in render_fast_nvenc.py.
_TYPE_ALIASES = {
    "stat_card": "stat_pop",
    "compare_card": "vs_split",
    "bullets_card": "takeaway_card",
}
# Inside a list of dicts (bars), only these sub-fields are painted.
_SUB_FIELDS = {"label", "display", "value", "title", "text"}


def _script_figures(script_data: dict) -> dict:
    """{spoken text: {candidate values}} for every figure the hosts say."""
    out = {}
    for seg in script_data.get("segments", []):
        for turn in seg.get("dialogue", []):
            for m in _CN_RE.finditer(turn.get("text", "")):
                raw = m.group(2)
                if len(raw) < 2 and not m.group(1):
                    continue
                if _YEAR_RE.match(raw):
                    continue
                unitless = not (m.group(1) or m.group(3))
                if unitless and raw in _APPROX_PAIRS:
                    continue
                nxt = turn.get("text", "")[m.end():m.end() + 1]
                if unitless and nxt in _COUNTER_AFTER:
                    continue
                try:
                    base = _parse_cn_number(raw)
                except Exception:
                    continue
                if not base:
                    continue
                out.setdefault(m.group(0), {base, base * _UNIT.get(m.group(3) or "", 1)})
    return out


def _screen_values(beats: list) -> set:
    chunks = []
    for b in beats:
        btype = b.get("type", "takeaway_card")
        btype = _TYPE_ALIASES.get(btype, btype)
        fields = _LAYOUT_FIELDS.get(btype)
        if fields is None:
            # Unknown type falls through to the takeaway layout in the renderer.
            fields = _LAYOUT_FIELDS["takeaway_card"]
        for k in fields:
            v = b.get(k)
            if isinstance(v, (str, int, float)):
                chunks.append(str(v))
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, dict):
                        chunks += [str(y) for kk, y in x.items() if kk in _SUB_FIELDS]
                    elif isinstance(x, (str, int, float)):
                        chunks.append(str(x))
    vals = set()
    for m in _AR_RE.finditer(" ".join(chunks)):
        v = float(m.group(1).replace(",", ""))
        vals.add(v)
        vals.add(v * _UNIT.get(m.group(2) or "", 1))
    return vals


def _is_major(label: str, cands: set) -> bool:
    """A headline figure: a 億/兆-scale amount, or any percentage.

    Gating on the overall ratio was the wrong instrument -- missing 二十五 and
    missing 一千一百五十八億 are not the same failure. Only the figures a viewer
    would expect to see on a card block the build.
    """
    if label.startswith("百分之"):
        return True
    return any(v >= 1e8 for v in cands)


def check(script_data: dict, beats: list):
    """Returns (ok, ratio, missing_major). Prints a report either way."""
    figs = _script_figures(script_data)
    if not figs:
        return True, 1.0, []
    screen = _screen_values(beats)
    missing = [k for k, cands in figs.items() if not (cands & screen)]
    major = [k for k in missing if _is_major(k, figs[k])]
    ratio = 1.0 - len(missing) / len(figs)
    print(f"[data] 口說數據 {len(figs)} 個，上畫面 {len(figs) - len(missing)} 個"
          f"（{ratio * 100:.0f}%）", flush=True)
    for m in missing:
        tag = "關鍵" if m in major else "次要"
        print(f"[data]    [{tag}] 只在聲音裡：{m}", flush=True)
    return (not major), ratio, major
