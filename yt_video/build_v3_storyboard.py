import json
import math
import os
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

REPO_DIR = Path("/Users/ericchen/app/tesla-morning-radio")
YT_DIR = REPO_DIR / "yt_video"
SRC_DIR = YT_DIR / "src"
PUB_DIR = YT_DIR / "public"
OUT_DIR = REPO_DIR / "output"

# Load today's 2026-12-08 script + existing exact captions/duration from v2 storyboard
SCRIPT_PATH = OUT_DIR / "2026-12-08_agent_script.json"
V2_SB_PATH = Path("/Users/ericchen/.gemini/antigravity-cli/brain/4af93e0b-8e0b-4add-a60d-48bb7eed1b95/scratch/remotion_demo/src/storyboard.json")

FPS = 15  # 15fps motion graphics = silky smooth + 2.5x faster render!

TOPIC_RULES = [
    (["標普", "那斯達克", "道瓊", "科技股", "盤勢", "美股"], "美股科技股重挫", "trading.jpg", "#fb7185", "crimson", "華爾街交易室即時盤勢"),
    (["聯準會", "升息", "無就業", "失業率", "降息", "鮑爾"], "聯準會升息兩難", "wallstreet.jpg", "#fbbf24", "amber", "美國聯準會利率決策"),
    (["特斯拉", "Tesla", "SpaceX", "馬斯克", "合併", "星艦"], "Tesla × SpaceX 合併破局", "spacex.jpg", "#38bdf8", "navy", "SpaceX 太空發射與資本市場"),
    (["輝達", "Nvidia", "黃仁勳", "台灣出貨", "季報", "超微", "AMD", "晶片"], "輝達審查台灣出貨", "chip.jpg", "#34d399", "teal", "AI 晶片供應鏈與合規審查"),
    (["無人機", "外送", "七大城市", "沃爾瑪", "空中"], "全美無人機外送擴張", "drone.jpg", "#38bdf8", "slate", "美國商業無人機外送商轉"),
    (["荷姆茲", "伊朗", "無人艇", "美軍", "波斯灣"], "荷姆茲海峽無人艇危機", "ocean.jpg", "#fb7185", "crimson", "荷姆茲海峽海域情勢"),
    (["德國", "極右翼", "罷市", "奧迪", "Audi", "裁員"], "德國政經雙重震撼", "berlin.jpg", "#f59e0b", "amber", "德國政局與汽車產業轉型"),
    (["凱旋門", "TikTok", "白宮", "川普", "華府", "和解金"], "華府凱旋門與 TikTok 金流", "capitol.jpg", "#a78bfa", "plum", "華盛頓特區白宮與國會"),
    (["日本", "上市案", "兩步驟驗證", "遭駭", "IPO"], "日本最大上市案遭駭喊卡", "shinjuku.jpg", "#fb7185", "crimson", "東京金融市場與資安事件"),
    (["LINE", "AI", "代理人", "Meta", "通訊軟體"], "LINE 推出 AI 代理人", "office.jpg", "#34d399", "teal", "日本科技巨頭 AI 佈局"),
    (["馬航", "三七零", "印度洋", "搜尋", "深海"], "馬航 MH370 重啟搜尋", "ocean.jpg", "#38bdf8", "navy", "南印度洋深海搜救計畫"),
    (["澳洲", "社群禁令", "十六歲", "青少年", "週年"], "澳洲社群禁令週年成績單", "brooklyn.jpg", "#a78bfa", "plum", "全球青少年社群監管趨勢"),
    (["百貨", "保養品", "專櫃", "推銷", "體驗"], "百貨專櫃推銷術揭密", "sake.jpg", "#fbbf24", "amber", "消費心理與專櫃話術拆解"),
]

NUM_RE = re.compile(
    r"([+-]?\d+(?:\.\d+)?\s*(?:%|百分比|億美元|兆美元|萬人|千人|人|天|年|碼|歲|座|家|倍|成|億元|萬))"
    r"|([一二三四五六七八九十百千萬億]+(?:億|萬|成|碼|天|年|歲|座|大城市|步驟))"
)


def classify_topic(text: str, prev_topic):
    for kws, chapter, img, accent, theme, cap_label in TOPIC_RULES:
        if any(k in text for k in kws):
            return (chapter, img, accent, theme, cap_label)
    return prev_topic


def short_clauses(text: str, max_items: int = 3):
    raw = [p.strip() for p in re.split(r"[。！？；，、]", text) if len(p.strip()) >= 5]
    out = []
    for p in raw:
        clean = p.replace("其實", "").replace("就是說", "").strip()
        if len(clean) > 22:
            clean = clean[:21] + "…"
        if clean and clean not in out:
            out.append(clean)
        if len(out) >= max_items:
            break
    return out or [text[:20]]


def extract_stat(text: str):
    m = NUM_RE.search(text)
    if m:
        val = (m.group(1) or m.group(2) or "").strip()
        if len(val) <= 9:
            return val
    return None


def make_headline(text: str, chapter: str):
    """Fallback headline cleaner (used only when AI-authored editorial beats are not provided)."""
    # Always prefer clean topic chapter title over chopping casual conversational filler
    parts = [p.strip() for p in re.split(r"[。！？]", text) if len(p.strip()) >= 8]
    for p in parts:
        # Skip conversational filler / questions
        if any(p.startswith(w) for w in ["欸", "對啊", "沒錯", "真的", "可是", "不過", "其實", "你看", "我剛", "而且", "所以", "那你", "哈哈"]):
            continue
        if "？" in p or "?" in p:
            continue
        seg = p.split("，")[0].strip()
        if 7 <= len(seg) <= 18:
            return seg
    return chapter


def main():
    v2 = json.loads(V2_SB_PATH.read_text(encoding="utf-8"))
    captions = v2["captions"]
    total_dur = float(v2.get("durationSec") or v2.get("duration") or captions[-1]["end"])
    audio_file = v2["audioFile"]

    # Group captions into ~14-16 second beats (120-140 beats across 33 min!)
    TARGET_BEAT_SEC = 14.5
    raw_groups = []
    cur = []
    cur_start = captions[0]["start"]

    for c in captions:
        cur.append(c)
        if (c["end"] - cur_start) >= TARGET_BEAT_SEC:
            raw_groups.append((cur_start, c["end"], cur))
            cur = []
            cur_start = c["end"]
    if cur:
        raw_groups.append((cur_start, total_dur, cur))

    # Build diverse, high-contrast visual beats
    beats = []
    default_topic = ("早安開場", "wallstreet.jpg", "#38bdf8", "navy", "國際財經科技早報")
    cur_topic = default_topic
    seen_chapters = set()
    cycle_types = ["photo_card", "stat_pop", "takeaway_card", "vs_split", "trend_chart"]
    last_type = ""

    for idx, (st, en, caps) in enumerate(raw_groups):
        combined_text = " ".join(c["text"] for c in caps)
        new_topic = classify_topic(combined_text, cur_topic)
        chapter, img, accent, theme, photo_cap = new_topic
        is_new_chapter = (chapter != cur_topic[0]) and (chapter not in seen_chapters)
        cur_topic = new_topic

        clauses = short_clauses(combined_text, 3)
        headline = make_headline(combined_text, chapter)
        stat_val = extract_stat(combined_text)

        if idx == 0:
            btype = "chapter_title"
            seen_chapters.add(chapter)
            beat = {
                "start": round(st, 2),
                "end": round(en, 2),
                "type": "chapter_title",
                "chapter": "週二早安開場",
                "badge": "2026.12.08（二）",
                "headline": "早安咖啡聊世界",
                "sub": "美股重挫・Tesla 合併破局・輝達審查・LINE AI 代理人",
                "image": "wallstreet.jpg",
                "accent": "#38bdf8",
                "theme": "navy",
            }
        elif is_new_chapter:
            seen_chapters.add(chapter)
            btype = "chapter_title"
            beat = {
                "start": round(st, 2),
                "end": round(en, 2),
                "type": "chapter_title",
                "chapter": chapter,
                "badge": f"焦點新聞 • {chapter}",
                "headline": chapter,
                "sub": clauses[0] if clauses else headline,
                "image": img,
                "accent": accent,
                "theme": theme,
            }
        else:
            # Pick a fresh visual layout different from last_type
            if stat_val and last_type != "stat_pop":
                btype = "stat_pop"
            else:
                btype = cycle_types[idx % len(cycle_types)]
                if btype == last_type:
                    btype = cycle_types[(idx + 1) % len(cycle_types)]
                if btype == "stat_pop" and not stat_val:
                    btype = "photo_card" if last_type != "photo_card" else "takeaway_card"

            if btype == "photo_card":
                beat = {
                    "start": round(st, 2),
                    "end": round(en, 2),
                    "type": "photo_card",
                    "chapter": chapter,
                    "badge": chapter,
                    "headline": headline,
                    "points": clauses[:2] if len(clauses) >= 2 else [clauses[0], f"焦點追蹤：{chapter}"],
                    "image": img,
                    "photoCaption": photo_cap,
                    "accent": accent,
                    "theme": theme,
                }
            elif btype == "stat_pop":
                beat = {
                    "start": round(st, 2),
                    "end": round(en, 2),
                    "type": "stat_pop",
                    "chapter": chapter,
                    "statLabel": f"關鍵數據 • {chapter}",
                    "statValue": stat_val or "重點",
                    "statSub": clauses[0] if clauses else headline,
                    "headline": headline,
                    "points": clauses[1:3] if len(clauses) > 1 else [f"深入拆解：{chapter}"],
                    "accent": accent,
                    "theme": theme,
                }
            elif btype == "vs_split":
                peggy_pts = [c["text"][:20] + ("…" if len(c["text"]) > 20 else "") for c in caps if c["speaker"] == "Peggy"][:2]
                eric_pts = [c["text"][:20] + ("…" if len(c["text"]) > 20 else "") for c in caps if c["speaker"] == "Eric"][:2]
                if not peggy_pts:
                    peggy_pts = clauses[:1]
                if not eric_pts:
                    eric_pts = clauses[1:2] or clauses[:1]
                beat = {
                    "start": round(st, 2),
                    "end": round(en, 2),
                    "type": "vs_split",
                    "chapter": chapter,
                    "headline": f"{chapter}・雙向觀點拆解",
                    "leftTitle": "市場現象與提問",
                    "leftColor": "#38bdf8",
                    "leftPoints": peggy_pts,
                    "rightTitle": "背後邏輯與影響",
                    "rightColor": "#fb7185",
                    "rightPoints": eric_pts,
                    "accent": accent,
                    "theme": theme,
                }
            elif btype == "trend_chart":
                is_down = any(k in combined_text for k in ["跌", "重挫", "崩", "裁員", "破局", "駭", "虧", "危機", "禁令"])
                beat = {
                    "start": round(st, 2),
                    "end": round(en, 2),
                    "type": "trend_chart",
                    "chapter": chapter,
                    "chartTitle": f"{chapter}・趨勢觀察",
                    "chartFooter": clauses[0] if clauses else headline,
                    "direction": "down" if is_down else "up",
                    "headline": headline,
                    "points": clauses[:2],
                    "accent": "#fb7185" if is_down else "#34d399",
                    "theme": theme,
                }
            else:  # takeaway_card (clean structured summary, NO 本段金句)
                beat = {
                    "start": round(st, 2),
                    "end": round(en, 2),
                    "type": "takeaway_card",
                    "chapter": chapter,
                    "badge": "重點整理",
                    "headline": headline if headline != chapter else f"{chapter}・核心焦點",
                    "points": clauses[:3] if len(clauses) >= 2 else [clauses[0], f"延伸觀察：{chapter}"],
                    "accent": accent,
                    "theme": theme,
                }

        last_type = btype
        beats.append(beat)

    # Ensure last beat reaches exact end
    if beats:
        beats[-1]["end"] = round(total_dur + 0.5, 2)

    total_frames = int(math.ceil(total_dur * FPS))
    sb_v3 = {
        "brandName": "早安咖啡聊世界",
        "dateLabel": "2026.12.08 (二)",
        "audioFile": audio_file,
        "durationSec": round(total_dur, 2),
        "fps": FPS,
        "totalFrames": total_frames,
        "beats": beats,
        "captions": captions,
    }
    (SRC_DIR / "storyboard_v3.json").write_text(
        json.dumps(sb_v3, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    root_jsx = f"""import React from 'react';
import {{ Composition }} from 'remotion';
import {{ EpisodeVideoV3 }} from './EpisodeVideoV3';

export const RemotionRoot = () => {{
  return (
    <Composition
      id="EpisodeV3"
      component={{EpisodeVideoV3}}
      durationInFrames={{{total_frames}}}
      fps={{{FPS}}}
      width={{1920}}
      height={{1080}}
    />
  );
}};
"""
    (SRC_DIR / "Root.jsx").write_text(root_jsx, encoding="utf-8")

    # Generate updated 1280x720 thumbnail with 早安咖啡聊世界 branding
    bg = ImageOps.fit(Image.open(PUB_DIR / "spacex.jpg").convert("RGB"), (1280, 720), Image.LANCZOS)
    overlay = Image.new("RGBA", (1280, 720), (8, 13, 28, 195))
    img_t = Image.alpha_composite(bg.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img_t)

    font_candidates = [
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    font_path = next((p for p in font_candidates if os.path.exists(p)), font_candidates[0])
    f_badge = ImageFont.truetype(font_path, 32)
    f_sub = ImageFont.truetype(font_path, 48)
    f_main = ImageFont.truetype(font_path, 102)
    f_pill = ImageFont.truetype(font_path, 34)
    f_foot = ImageFont.truetype(font_path, 32)

    draw.rounded_rectangle([54, 46, 470, 106], radius=14, fill=(239, 68, 68))
    draw.text((80, 56), "ON AIR • 早安咖啡聊世界", fill=(255, 255, 255), font=f_badge)
    draw.text((990, 56), "2026.12.08 (二)", fill=(226, 232, 240), font=f_badge)

    draw.text((56, 200), "美股科技股重挫 × 聯準會升息兩難", fill=(251, 113, 133), font=f_sub)
    draw.text((56, 282), "Tesla", fill=(255, 255, 255), font=f_main)
    draw.text((346, 282), "合併破局", fill=(253, 224, 71), font=f_main)
    draw.text((776, 282), "崩跌！", fill=(255, 255, 255), font=f_main)

    pills = [
        ("輝達查台灣出貨", (56, 189, 248)),
        ("日本大 IPO 遭駭", (251, 113, 133)),
        ("LINE 推 AI 代理人", (52, 211, 153)),
    ]
    px = 56
    for label, col in pills:
        w = int(draw.textlength(label, font=f_pill)) + 52
        draw.rounded_rectangle([px, 444, px + w, 508], radius=16, fill=(15, 23, 42), outline=col, width=4)
        draw.text((px + 26, 456), label, fill=(255, 255, 255), font=f_pill)
        px += w + 20

    draw.text((56, 628), "Peggy × Eric 國際財經科技早報", fill=(203, 213, 225), font=f_foot)
    draw.text((740, 628), "33 分鐘高頻圖解 • 超大動態字幕", fill=(253, 224, 71), font=f_foot)

    thumb_out = OUT_DIR / "2026-12-08_youtube_thumb_v3.png"
    img_t.save(thumb_out)

    avg_beat = total_dur / max(1, len(beats))
    print(f"V3_STORYBOARD_READY: {len(beats)} beats (avg {avg_beat:.1f}s/beat), {len(captions)} captions, {total_dur/60:.2f} min ({total_frames} frames @ {FPS}fps)")
    print(f"THUMB_READY: {thumb_out}")


if __name__ == "__main__":
    main()
