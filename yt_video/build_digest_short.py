"""Daily 32-38s 'Top 3 News Digest (Zero Spoken CTA)' 9:16 YouTube Shorts generator
for 早安咖啡聊世界.

Data-driven format backed by YouTube Studio retention analytics (53-56.5% stayed-to-watch,
35-37s average view duration):
- 0-3.5s : Punchy 3-story visual hook with biggest numbers
- 3.5-36s: Rapid 3-beat digest (焦點 1/3 -> 2/3 -> 3/3) with Peggy & Eric native
           Qwen3-TTS voices + clean watermark-free photos & big numbers
- Tail   : Zero spoken ad CTA (ends cleanly on story 3 so completion rate hits 90-100%+);
           minimalist silent visual strip fades in only during the final 4.5s.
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
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import skia

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_DIR = Path(__file__).resolve().parent.parent
YT_DIR = Path(__file__).resolve().parent
for p in (str(REPO_DIR), str(YT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from seo_and_thumb import (  # noqa: E402
    BRAND_NAME,
    HOT_ENTITY_KEYWORDS,
    YT_CHANNEL_URL,
    WEEKDAYS_ZH,
    load_cjk_typeface,
    select_hero_story,
    _normalize_display_numbers,
)
from build_daily_shorts import (  # noqa: E402
    W,
    H,
    hex_to_color,
    ease_out_cubic,
    ease_out_back,
    wrap_lines,
    draw_rrect,
    draw_stroked_text,
    draw_cover_image_in_rrect,
    _draw_fitted_title,
    _is_sensitive_text,
    build_shorts_metadata_and_threads,
)


def split_caption_chunks(text: str, max_chars: int = 24) -> List[str]:
    """Split spoken text into balanced 1.5-2 line mobile subtitle phrases."""
    raw = [p.strip() for p in re.split(r"(?<=[。！？；，、])", text) if p.strip()]
    chunks: List[str] = []
    buf = ""
    for p in raw:
        if len(buf) + len(p) <= max_chars:
            buf += p
        else:
            if buf:
                chunks.append(buf.strip().rstrip("，、；"))
            if len(p) <= max_chars:
                buf = p
            else:
                for i in range(0, len(p), max_chars):
                    chunks.append(p[i : i + max_chars].strip().rstrip("，、；"))
                buf = ""
    if buf.strip():
        chunks.append(buf.strip().rstrip("，、；"))
    chunks = [c for c in chunks if c] or [text]
    # Merge awkward tiny stubs (<= 6 chars): leading stub merges forward, trailing stub merges backward
    if len(chunks) >= 2 and len(chunks[0]) <= 6 and len(chunks[0]) + len(chunks[1]) <= max_chars + 6:
        chunks = [f"{chunks[0]}，{chunks[1]}"] + chunks[2:]
    merged: List[str] = []
    for c in chunks:
        if merged and len(c) <= 6 and len(merged[-1]) + len(c) <= max_chars + 4:
            merged[-1] = f"{merged[-1]}，{c}"
        else:
            merged.append(c)
    return merged


def extract_digest_tags(plan: Dict, max_tags: int = 12) -> List[str]:
    """Extract tags & hashtags STRICTLY from the Short's own 3 stories & turns (never off-topic long-form stories)."""
    corpus_parts = [
        plan.get("youtube_title", ""),
        plan.get("top_line1", ""),
    ]
    for st in plan.get("stories") or []:
        corpus_parts.append(st.get("chapter", ""))
        corpus_parts.append(st.get("headline", ""))
        corpus_parts.append(st.get("stat_value", ""))
        corpus_parts.extend(st.get("points") or [])
    for t in plan.get("turns") or []:
        if t.get("act") != "cta":
            corpus_parts.append(t.get("caption_text", ""))
            corpus_parts.append(t.get("tts_text", ""))
    corpus = " ".join(corpus_parts)

    tags: List[str] = []
    seen_lower = set()

    def _add(tag: str) -> None:
        t = (tag or "").strip().lstrip("#").replace(",", "")
        if not t or t.lower() in seen_lower or len(tags) >= max_tags:
            return
        seen_lower.add(t.lower())
        tags.append(t)

    # 1. Honor explicit Short-specific hashtags/tags from digest_plan.json first
    for custom in (plan.get("hashtags") or []) + (plan.get("tags") or []):
        _add(custom)

    # 2. Match high-search entities strictly present in THIS Short's corpus (with false-positive guards)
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
            for pat in pats:
                if pat != canonical and pat in corpus and len(pat) >= 2:
                    if pat in ("NVIDIA", "TSMC", "TikTok", "OpenAI", "Anthropic", "DeepSeek", "GTA 6", "四巫日", "道瓊", "費半", "那斯達克", "日圓", "日本升息", "黃仁勳"):
                        scored.append((weight + 2, pat))
    scored.sort(key=lambda x: -x[0])
    for _, t in scored:
        _add(t)

    # 3. Pad with clean evergreen channel/category tags only after Short-matched entities
    for fallback in ("國際新聞", "財經早報", "科技新聞", "AI人工智慧", BRAND_NAME):
        _add(fallback)

    return tags


def build_digest_title(plan: Dict, full_date_dot: str = "") -> str:
    """Build a punchy dateless entity-rich Shorts title (<= 38 chars) with #Shorts suffix."""
    custom = (plan.get("youtube_title") or "").strip()
    if custom:
        base = re.sub(r"\s*#Shorts\s*$", "", custom, flags=re.IGNORECASE).strip()
        # Strip legacy boilerplate / date suffixes if accidentally provided
        base = re.sub(r"[｜|]\s*20\d{2}\.\d{2}\.\d{2}.*$", "", base).strip()
        base = base[:38].rstrip("，、｜| ")
        return f"{base} #Shorts"

    parts = []
    for st in (plan.get("stories") or [])[:2]:
        hl = (st.get("headline") or "").strip()
        ch = (st.get("chapter") or "").strip()
        pick = hl if (hl and len(hl) <= 16) else ch
        if pick:
            parts.append(pick)
    base = "、".join(parts) or BRAND_NAME
    return f"{base[:36].rstrip('，、 ')}！ #Shorts"


def pick_top3_diverse_stories(beats: List[Dict], script_data: Dict, pub_dir: Path) -> List[Dict]:
    """Pick 3 distinct, clean-photo-backed, non-war high-interest stories spanning the episode."""
    hero = select_hero_story(beats, script_data, pub_dir)
    ranked = hero.get("all_ranked", [])
    chosen: List[Dict] = []
    used_chapters = set()

    # First pass: prefer chapters with clean watermark-free ai_gen image & no war/casualty imagery
    for sg in ranked:
        ch = sg["chapter"]
        if ch in used_chapters:
            continue
        ch_blob = ch + " " + sg.get("headline", "") + " " + " ".join(b.get("headline", "") for _, b in sg["beats"])
        if _is_sensitive_text(ch_blob):
            continue
        story_img = ""
        for _, b in sg["beats"]:
            cand = b.get("image") or ""
            if (
                cand
                and cand != "brand_coffee.jpg"
                and not b.get("image_credit")
                and b.get("image_mode") != "news_ref"
                and (pub_dir / cand).exists()
            ):
                story_img = cand
                break
        if not story_img:
            continue
        # Gather concise bullet summary from beats in this chapter
        pts = []
        for _, b in sg["beats"]:
            for k in ("statSub", "photoCaption"):
                v = (b.get(k) or "").strip()
                if v and v not in pts:
                    pts.append(_normalize_display_numbers(v))
            for pt in (b.get("points") or []):
                pt = _normalize_display_numbers(pt)
                if pt and pt not in pts:
                    pts.append(pt)
        chosen.append({
            "chapter": ch,
            "headline": _normalize_display_numbers(sg["headline"]),
            "stat_value": sg.get("stat_value", ""),
            "stat_label": sg.get("stat_label", ""),
            "image": story_img,
            "accent": sg.get("accent") or "#38bdf8",
            "points": pts[:3],
        })
        used_chapters.add(ch)
        if len(chosen) >= 3:
            break

    # Safe fallback if fewer than 3 chapters had clean ai_gen images (still excludes sensitive war topics)
    if len(chosen) < 3:
        for sg in ranked:
            if sg["chapter"] in used_chapters:
                continue
            ch_blob = sg["chapter"] + " " + sg.get("headline", "")
            if _is_sensitive_text(ch_blob):
                continue
            chosen.append({
                "chapter": sg["chapter"],
                "headline": _normalize_display_numbers(sg["headline"]),
                "stat_value": sg.get("stat_value", ""),
                "stat_label": sg.get("stat_label", ""),
                "image": "brand_coffee.jpg",
                "accent": sg.get("accent") or "#38bdf8",
                "points": [],
            })
            used_chapters.add(sg["chapter"])
            if len(chosen) >= 3:
                break

    return chosen[:3]


def auto_build_digest_plan(date_str: str, stories: List[Dict]) -> Dict:
    """Create a tight 4-turn 32-38s script plan (Hook + 3 Stories, ZERO spoken CTA) for 90%+ completion."""
    dt = datetime.date.fromisoformat(date_str[:10])
    zh_month = dt.month
    zh_day = dt.day

    s1 = stories[0] if len(stories) > 0 else {"chapter": "全球財經焦點", "headline": "美股最新動向", "points": [], "image": "brand_coffee.jpg", "stat_value": "", "accent": "#38bdf8"}
    s2 = stories[1] if len(stories) > 1 else s1
    s3 = stories[2] if len(stories) > 2 else s1

    def _brief_sentence(st: Dict) -> str:
        pts = st.get("points") or []
        detail = (pts[0] if pts else st["headline"]).strip()
        if len(detail) > 22:
            # Never slice inside an ASCII word like AI/ADR
            cut = 22
            while cut < len(detail) and detail[cut].isascii() and detail[cut].isalnum():
                cut += 1
            detail = detail[:cut].rstrip("，、；： ")
        return f"{st['chapter']}，{detail}。"

    turns = [
        {
            "act": "hook",
            "speaker": "HostA",
            "tts_text": f"{zh_month}月{zh_day}號全球三大焦點，三十秒看懂！",
            "caption_text": f"{zh_month}/{zh_day} 全球 3 大焦點，30 秒看懂！",
            "story_idx": 0,
        },
        {
            "act": "story",
            "story_idx": 0,
            "speaker": "HostB",
            "tts_text": f"第一件，{_brief_sentence(s1)}",
            "caption_text": f"第一件，{_brief_sentence(s1)}",
        },
        {
            "act": "story",
            "story_idx": 1,
            "speaker": "HostA",
            "tts_text": f"第二件，{_brief_sentence(s2)}",
            "caption_text": f"第二件，{_brief_sentence(s2)}",
        },
        {
            "act": "story",
            "story_idx": 2,
            "speaker": "HostB",
            "tts_text": f"第三件，{_brief_sentence(s3)}",
            "caption_text": f"第三件，{_brief_sentence(s3)}",
        },
    ]

    return {
        "date": date_str[:10],
        "top_line1": f"{dt.month}/{dt.day} 全球3大焦點",
        "top_line2": "30秒看懂國際重點",
        "stories": stories,
        "turns": turns,
    }


def synthesize_digest_turns(plan: Dict, work_dir: Path, ref_repo_dir: Path) -> Tuple[Path, List[Dict], float]:
    """Synthesize Peggy & Eric voices using the exact same FasterQwen3TTS setup as the main show."""
    import soundfile as sf
    import torch
    from opencc import OpenCC
    from faster_qwen3_tts import FasterQwen3TTS

    # Reuse exact voice settings & pronunciation rules from run_win_couple_episode
    from tw_pronunciation import apply_tw_pronunciation
    from run_win_couple_episode import (
        MODEL_ID,
        WIFE_REF_TEXT,
        HUSBAND_REF_TEXT,
        SPEECH_ATEMPO,
        WIFE_PITCH,
        WIFE_WARM_EQ,
        HUSBAND_PITCH,
        HUSBAND_ATEMPO,
        split_full_sentences,
        crossfade_concat,
        synthesize_sentence_guarded,
    )

    work_dir.mkdir(parents=True, exist_ok=True)
    wife_ref_wav = ref_repo_dir / "assets" / "refs" / "wife_ref_clean.wav"
    husband_ref_wav = ref_repo_dir / "assets" / "refs" / "husband_ref_clean.wav"
    if not wife_ref_wav.exists():
        wife_ref_wav = REPO_DIR / "assets" / "refs" / "wife_ref_clean.wav"
    if not husband_ref_wav.exists():
        husband_ref_wav = REPO_DIR / "assets" / "refs" / "husband_ref_clean.wav"

    cc = OpenCC("t2s")
    wife_ref_text = cc.convert(WIFE_REF_TEXT)
    husband_ref_text = cc.convert(HUSBAND_REF_TEXT)

    # Strictly drop any legacy spoken CTA turns so completion rate stays 90%+
    active_turns = [t for t in plan["turns"] if t.get("act") != "cta"]
    if not active_turns:
        active_turns = list(plan["turns"])

    print(f"[digest-tts] Loading {MODEL_ID} on CUDA bf16 for {len(active_turns)} ad-free short turns...", flush=True)
    model = FasterQwen3TTS.from_pretrained(
        MODEL_ID,
        device="cuda",
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )

    pause_sec = 0.12
    pause_wav = work_dir / "_pause.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", str(pause_sec), "-c:a", "pcm_s16le", str(pause_wav)],
        check=True,
    )

    timed_turns: List[Dict] = []
    concat_lines: List[str] = []
    cur_t = 0.0

    for idx, turn in enumerate(active_turns, 1):
        speaker = turn["speaker"]
        tts_text = turn["tts_text"]
        ref_wav = str(wife_ref_wav if speaker == "HostA" else husband_ref_wav)
        ref_txt = wife_ref_text if speaker == "HostA" else husband_ref_text
        temp = 0.60 if speaker == "HostA" else 0.72
        top_p = 0.82 if speaker == "HostA" else 0.85

        sents = split_full_sentences(tts_text, min_chars=20)
        parts_audio = []
        sr = 24000
        for s in sents:
            fixed = cc.convert(apply_tw_pronunciation(s))
            audio_part, sr = synthesize_sentence_guarded(model, fixed, ref_wav, ref_txt, temp, top_p)
            if audio_part is not None:
                parts_audio.append(audio_part)

        audio = crossfade_concat(parts_audio, sr=sr, fade_ms=20)
        raw_wav = work_dir / f"short_turn_{idx:02d}_raw.wav"
        norm_wav = work_dir / f"short_turn_{idx:02d}.wav"
        sf.write(str(raw_wav), audio, sr)

        af_chain = []
        if speaker == "HostA":
            af_chain.append(f"asetrate={sr}*{WIFE_PITCH:.4f},aresample={sr},atempo={SPEECH_ATEMPO / WIFE_PITCH:.6f}")
            if WIFE_WARM_EQ:
                af_chain.append(WIFE_WARM_EQ)
        else:
            af_chain.append(f"asetrate={sr}*{HUSBAND_PITCH:.4f},aresample={sr},atempo={HUSBAND_ATEMPO / HUSBAND_PITCH:.6f},volume=1.5dB")
        af_chain.append("loudnorm=I=-16:TP=-1.5:LRA=11")

        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-af", ",".join(af_chain), "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(norm_wav)],
            check=True,
        )
        raw_wav.unlink(missing_ok=True)

        dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(norm_wav)],
                text=True,
            ).strip()
        )
        print(f"  [digest-tts] Turn {idx}/{len(active_turns)} ({'Peggy' if speaker == 'HostA' else 'Eric'}): {dur:.2f}s", flush=True)

        timed_turns.append({
            **turn,
            "speaker_name": "Peggy" if speaker == "HostA" else "Eric",
            "start": round(cur_t, 3),
            "end": round(cur_t + dur + pause_sec, 3),
            "dur": dur,
        })
        concat_lines.append(f"file '{norm_wav.name}'")
        concat_lines.append(f"file '{pause_wav.name}'")
        cur_t += dur + pause_sec

    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    (work_dir / "concat.txt").write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    voice_wav = work_dir / "digest_voice.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(work_dir / "concat.txt"), "-c", "copy", str(voice_wav)],
        check=True,
    )

    # Mix warm Lo-Fi Rhodes BGM + subtle section chime transitions
    with wave.open(str(voice_wav), "rb") as wf:
        sr = wf.getframerate()
        voice = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    n_samples = len(voice)

    chords = [
        [261.63, 329.63, 392.00, 493.88],
        [220.00, 261.63, 329.63, 392.00],
        [174.61, 220.00, 261.63, 329.63],
        [196.00, 246.94, 293.66, 392.00],
    ]
    bar_s = 3.2
    loop_n = int(bar_s * len(chords) * sr)
    loop_bgm = np.zeros(loop_n, dtype=np.float32)
    for ci, ch in enumerate(chords):
        s0, s1 = int(ci * bar_s * sr), int((ci + 1) * bar_s * sr)
        lt = np.arange(s1 - s0, dtype=np.float32) / sr
        env = np.minimum(1.0, lt / 0.12) * np.exp(-lt * 0.5)
        sig = np.zeros_like(lt)
        for hz in ch:
            sig += 0.75 * np.sin(2 * np.pi * hz * lt) + 0.18 * np.sin(2 * np.pi * (hz * 2.0) * lt) * np.exp(-lt * 1.8)
        loop_bgm[s0:s1] = (sig / len(ch)) * env
    bgm = np.tile(loop_bgm, int(math.ceil(n_samples / loop_n)))[:n_samples]

    sfx = np.zeros(n_samples, dtype=np.float32)
    prev_act_key = None
    for tt in timed_turns:
        act_key = (tt["act"], tt.get("story_idx", -1))
        if prev_act_key is not None and act_key != prev_act_key:
            ct = float(tt["start"])
            s0 = max(0, int((ct - 0.08) * sr))
            dur_s = 0.28
            s1 = min(n_samples, s0 + int(dur_s * sr))
            if s0 < s1:
                lt = np.arange(s1 - s0, dtype=np.float32) / sr
                sfx[s0:s1] += 0.055 * np.sin(2 * np.pi * 784.0 * lt) * np.exp(-lt * 10.0)
        prev_act_key = act_key

    voice_env = np.convolve(np.abs(voice), np.ones(4410, dtype=np.float32) / 4410.0, mode="same")
    duck = np.clip(1.0 - voice_env * 2.4, 0.48, 1.0)
    mix = np.clip(voice + bgm * 0.068 * duck + sfx, -0.98, 0.98)

    mix_wav = work_dir / "digest_mix.wav"
    with wave.open(str(mix_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((mix * 32767.0).astype(np.int16).tobytes())

    mix_m4a = work_dir / "digest_mix.m4a"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mix_wav), "-c:a", "aac", "-b:a", "192k", str(mix_m4a)],
        check=True,
    )
    return mix_m4a, timed_turns, cur_t


def _draw_top_step_pills(canvas: skia.Canvas, active_idx: int, is_cta: bool, fonts: Dict[int, skia.Font]) -> None:
    """Draw clean 3-step indicator pills: 焦點 1 / 焦點 2 / 焦點 3 (no ad tab)."""
    labels = ["焦點 1", "焦點 2", "焦點 3"]
    pill_w = 296.0
    gap = 24.0
    total_w = pill_w * 3 + gap * 2
    x0 = (W - total_w) / 2.0
    y0 = 326.0
    for i, lbl in enumerate(labels):
        active = (not is_cta) and (i == active_idx)
        passed = (active_idx >= 0 and i < active_idx) or is_cta
        if active:
            fill = skia.Color(250, 204, 21, 245)
            stroke = fill
            txt_col = skia.Color(15, 23, 42)
        elif passed:
            fill = skia.Color(30, 41, 59, 215)
            stroke = skia.Color(250, 204, 21, 140)
            txt_col = skia.Color(226, 232, 240)
        else:
            fill = skia.Color(15, 23, 42, 180)
            stroke = skia.Color(100, 116, 139, 120)
            txt_col = skia.Color(148, 163, 184)
        px = x0 + i * (pill_w + gap)
        draw_rrect(canvas, px, y0, pill_w, 46, 23, fill=fill, stroke=stroke, stroke_w=2.0)
        tw = fonts[26].measureText(lbl)
        canvas.drawString(lbl, px + (pill_w - tw) / 2.0, y0 + 32, fonts[26], skia.Paint(Color=txt_col, AntiAlias=True))


def _render_hook_stage(canvas: skia.Canvas, stories: List[Dict], t_local: float, fonts: Dict[int, skia.Font], img_cache: Dict[str, Optional[skia.Image]]) -> None:
    """Render 3-story preview mosaic card for the opening 4-second hook."""
    sx, sy, sw, sh = 54.0, 396.0, 972.0, 796.0
    anim = ease_out_cubic(min(1.0, t_local / 0.35))
    dy = (1.0 - anim) * 26.0
    draw_rrect(canvas, sx, sy + dy, sw, sh, 32, fill=skia.Color(15, 23, 42, 232), stroke=skia.Color(250, 204, 21, 140), stroke_w=2.5)

    # 3 stacked horizontal teaser rows (photo thumb on left + big story headline on right)
    row_h = 226.0
    gap = 26.0
    ry = sy + dy + 32.0
    colors = [skia.Color(56, 189, 248), skia.Color(250, 204, 21), skia.Color(248, 113, 113)]
    for idx, st in enumerate(stories[:3]):
        col = colors[idx % 3]
        draw_rrect(canvas, sx + 28, ry, sw - 56, row_h, 22, fill=skia.Color(22, 33, 56, 235), stroke=col, stroke_w=2.5)
        img = img_cache.get(st.get("image", ""))
        if img is not None:
            draw_cover_image_in_rrect(canvas, img, sx + 42, ry + 14, 290, row_h - 28, 16, zoom=1.04)
        # Number badge
        draw_rrect(canvas, sx + 356, ry + 26, 98, 42, 12, fill=col)
        canvas.drawString(f"焦點 {idx+1}", sx + 370, ry + 57, fonts[26], skia.Paint(Color=skia.Color(15, 23, 42), AntiAlias=True))

        # Chapter + headline
        tx = sx + 356
        lines = wrap_lines(st["chapter"], fonts[42], sw - 410, max_lines=2)
        ty = ry + 122
        for l in lines:
            canvas.drawString(l, tx, ty, fonts[42], skia.Paint(Color=skia.Color(255, 255, 255), AntiAlias=True))
            ty += 52
        if st.get("stat_value"):
            canvas.drawString(st["stat_value"], sx + 472, ry + 58, fonts[34], skia.Paint(Color=col, AntiAlias=True))
        ry += row_h + gap


def _render_story_stage(canvas: skia.Canvas, story: Dict, idx: int, t_local: float, dur: float, fonts: Dict[int, skia.Font], tf: skia.Typeface, img_cache: Dict[str, Optional[skia.Image]]) -> None:
    """Render full-bleed photo + key number badge + 2 concise takeaways for Story 1/2/3."""
    sx, sy, sw, sh = 54.0, 396.0, 972.0, 796.0
    anim = ease_out_cubic(min(1.0, t_local / 0.30))
    dy = (1.0 - anim) * 24.0
    accent = hex_to_color(story.get("accent", "#38bdf8"))

    draw_rrect(canvas, sx, sy + dy, sw, sh, 32, fill=skia.Color(15, 23, 42, 234), stroke=accent, stroke_w=3.0)

    img = img_cache.get(story.get("image", ""))
    img_h = 505.0
    if img is not None:
        zoom = 1.0 + 0.06 * min(1.0, t_local / max(dur, 1.0))
        draw_cover_image_in_rrect(canvas, img, sx + 14, sy + dy + 14, sw - 28, img_h, 24, zoom=zoom)
        g_img = skia.GradientShader.MakeLinear(
            points=[(0.0, sy + dy + img_h - 120), (0.0, sy + dy + 14 + img_h)],
            colors=[skia.Color(8, 13, 28, 0), skia.Color(8, 13, 28, 225)],
        )
        canvas.drawRRect(
            skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx + 14, sy + dy + 14, sw - 28, img_h), 24, 24),
            skia.Paint(Shader=g_img),
        )

    # Top-left tag: 焦點 1/3
    tag = f"今日焦點 {idx + 1} / 3"
    tw = fonts[30].measureText(tag) + 40
    draw_rrect(canvas, sx + 32, sy + dy + 32, tw, 52, 14, fill=skia.Color(10, 17, 34, 225), stroke=accent, stroke_w=2.5)
    canvas.drawString(tag, sx + 52, sy + dy + 69, fonts[30], skia.Paint(Color=accent, AntiAlias=True))

    # Big stat badge overlaid on bottom-left of photo if present
    sv = (story.get("stat_value") or "").strip()
    if sv:
        sw_stat = fonts[46].measureText(sv) + 46
        draw_rrect(canvas, sx + 32, sy + dy + img_h - 82, sw_stat, 70, 16, fill=skia.Color(250, 204, 21, 245))
        canvas.drawString(sv, sx + 55, sy + dy + img_h - 30, fonts[46], skia.Paint(Color=skia.Color(15, 23, 42), AntiAlias=True))

    # Story title + bullets below photo (auto-fitted, never harshly truncated)
    ty = sy + dy + img_h + 72
    _draw_fitted_title(canvas, story["chapter"], sx + 36, ty, sw - 72, tf, start_size=46, min_size=30)
    ty += 58
    pts = story.get("points") or [story["headline"]]
    for pt in pts[:2]:
        canvas.drawCircle(sx + 48, ty - 11, 7, skia.Paint(Color=accent, AntiAlias=True))
        lines = wrap_lines(pt, fonts[34], sw - 108, max_lines=1)
        if lines:
            canvas.drawString(lines[0], sx + 68, ty, fonts[34], skia.Paint(Color=skia.Color(226, 232, 240), AntiAlias=True))
        ty += 52


def _render_cta_stage(canvas: skia.Canvas, t_local: float, fonts: Dict[int, skia.Font], brand_img: Optional[skia.Image]) -> None:
    """Dedicated high-conversion channel promotion card for the final 9-10 seconds."""
    sx, sy, sw, sh = 54.0, 396.0, 972.0, 796.0
    pop = ease_out_back(min(1.0, t_local / 0.42))
    anim = ease_out_cubic(min(1.0, t_local / 0.30))
    dy = (1.0 - anim) * 24.0

    # Deep navy + vivid gold-bordered hero card
    draw_rrect(canvas, sx, sy + dy, sw, sh, 34, fill=skia.Color(12, 20, 40, 242), stroke=skia.Color(250, 204, 21, 235), stroke_w=4.0)

    # Top coffee brand banner inside CTA card
    if brand_img is not None:
        draw_cover_image_in_rrect(canvas, brand_img, sx + 16, sy + dy + 16, sw - 32, 240, 24, zoom=1.05)
        g = skia.GradientShader.MakeLinear(
            points=[(0.0, sy + dy + 16), (0.0, sy + dy + 256)],
            colors=[skia.Color(8, 13, 28, 120), skia.Color(12, 20, 40, 245)],
        )
        canvas.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(sx + 16, sy + dy + 16, sw - 32, 240), 24, 24), skia.Paint(Shader=g))

    # Channel Brand Title
    draw_stroked_text(canvas, BRAND_NAME, sx + sw / 2.0, sy + dy + 178, fonts[68], skia.Color(253, 224, 71), stroke_w=9.0, align="center")
    sub = "Peggy × Eric 每日國際財經科技早報"
    sw_sub = fonts[32].measureText(sub)
    canvas.drawString(sub, sx + (sw - sw_sub) / 2.0, sy + dy + 232, fonts[32], skia.Paint(Color=skia.Color(241, 245, 249), AntiAlias=True))

    # 3 Value Proposition Cards
    features = [
        ("每天 07:00 前準時更新", "開車、搭車 25 分鐘聽完昨夜美股與全球大事", skia.Color(56, 189, 248)),
        ("純粹國際視角・零政治口水", "華爾街財經 × AI 科技 × 全球局勢輕鬆對談", skia.Color(52, 211, 153)),
        ("YouTube 完整版 + Spotify 同步", "搜尋《早安咖啡聊世界》免費訂閱收聽", skia.Color(250, 204, 21)),
    ]
    fy = sy + dy + 286
    for title, desc, col in features:
        draw_rrect(canvas, sx + 44, fy, sw - 88, 114, 20, fill=skia.Color(24, 36, 62, 230), stroke=col, stroke_w=2.5)
        draw_rrect(canvas, sx + 44, fy, 14, 114, 7, fill=col)
        canvas.drawString(title, sx + 82, fy + 48, fonts[36], skia.Paint(Color=col, AntiAlias=True))
        canvas.drawString(desc, sx + 82, fy + 92, fonts[28], skia.Paint(Color=skia.Color(226, 232, 240), AntiAlias=True))
        fy += 132

    # Pulsing Subscribe + Watch Full Episode CTA Button
    pulse = 1.0 + 0.025 * math.sin(t_local * 6.0)
    bw, bh = 780.0 * min(1.04, 0.90 + 0.10 * pop) * pulse, 84.0
    bx = sx + (sw - bw) / 2.0
    by = sy + dy + 690
    draw_rrect(canvas, bx, by, bw, bh, 42, fill=skia.Color(239, 68, 68, 248), stroke=skia.Color(254, 240, 138), stroke_w=3.0)
    cta_txt = "點左下角頻道頭像 • 看今日 25 分鐘完整版"
    ctw = fonts[34].measureText(cta_txt)
    canvas.drawString(cta_txt, sx + (sw - ctw) / 2.0, by + 55, fonts[34], skia.Paint(Color=skia.Color(255, 255, 255), AntiAlias=True))


def render_digest_short_video(
    plan: Dict,
    timed_turns: List[Dict],
    total_dur: float,
    audio_m4a: Path,
    date_label: str,
    pub_dir: Path,
    out_mp4: Path,
    fps: int = 24,
) -> Path:
    """Render 1080x1920 vertical digest Short via Skia + RTX 4070 h264_nvenc."""
    total_frames = max(1, int(math.ceil(total_dur * fps)))

    # Build mobile-friendly captions timed cleanly to each synthesized turn
    captions: List[Dict] = []
    for tt in timed_turns:
        chunks = split_caption_chunks(tt.get("caption_text") or tt["tts_text"], max_chars=24)
        tot_c = sum(max(1, len(c)) for c in chunks)
        t_cur = float(tt["start"])
        for c in chunks:
            c_dur = float(tt["dur"]) * (max(1, len(c)) / tot_c)
            captions.append({
                "start": t_cur,
                "end": t_cur + c_dur,
                "speaker": tt["speaker_name"],
                "text": c,
            })
            t_cur += c_dur
        if captions:
            captions[-1]["end"] = float(tt["end"])

    # Preload & pre-scale images once
    img_cache: Dict[str, Optional[skia.Image]] = {}
    img_keys = ["brand_coffee.jpg"] + [st.get("image", "") for st in plan["stories"]]
    for key in img_keys:
        if key and key not in img_cache:
            p = pub_dir / key
            if p.exists():
                raw = skia.Image.open(str(p))
                if raw is not None and raw.width() > 1160:
                    sc = 1120.0 / raw.width()
                    nw, nh = int(raw.width() * sc), int(raw.height() * sc)
                    stmp = skia.Surface(skia.ImageInfo.Make(nw, nh, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType))
                    stmp.getCanvas().drawImageRect(raw, skia.Rect.MakeWH(nw, nh), skia.SamplingOptions(skia.FilterMode.kLinear))
                    raw = stmp.makeImageSnapshot()
                img_cache[key] = raw
            else:
                img_cache[key] = None

    bg_img = img_cache.get(plan["stories"][0].get("image", "")) or img_cache.get("brand_coffee.jpg")
    brand_img = img_cache.get("brand_coffee.jpg")

    tf = load_cjk_typeface()
    fonts = {sz: skia.Font(tf, sz) for sz in (22, 26, 28, 29, 30, 32, 34, 36, 42, 46, 54, 60, 62, 68, 72)}

    # Pre-render static background + top header + top 2-line banner ONCE (silent tail CTA fades in ONLY during last 4.5s)
    bg_surf = skia.Surface(skia.ImageInfo.Make(W, H, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType))
    bg_cv = bg_surf.getCanvas()
    bg_cv.clear(skia.Color(10, 17, 34))
    if bg_img is not None:
        draw_cover_image_in_rrect(bg_cv, bg_img, 0, 0, W, H, 0, zoom=1.10)
        g_bg = skia.GradientShader.MakeLinear(
            points=[(0.0, 0.0), (0.0, float(H))],
            colors=[skia.Color(8, 13, 28, 236), skia.Color(10, 17, 34, 222), skia.Color(8, 13, 28, 244)],
            positions=[0.0, 0.50, 1.0],
        )
        bg_cv.drawRect(skia.Rect.MakeWH(W, H), skia.Paint(Shader=g_bg))

    bg_cv.drawRect(skia.Rect.MakeXYWH(0, 0, W, 10), skia.Paint(Color=skia.Color(250, 204, 21)))
    pill_txt = f"{BRAND_NAME}  •  {date_label}"
    pw = fonts[28].measureText(pill_txt) + 56
    px = (W - pw) / 2.0
    draw_rrect(bg_cv, px, 72, pw, 50, 25, fill=skia.Color(15, 23, 42, 230), stroke=skia.Color(250, 204, 21, 210), stroke_w=2.0)
    bg_cv.drawCircle(px + 26, 97, 7, skia.Paint(Color=skia.Color(239, 68, 68), AntiAlias=True))
    bg_cv.drawString(pill_txt, px + 44, 107, fonts[28], skia.Paint(Color=skia.Color(248, 250, 252), AntiAlias=True))

    draw_stroked_text(bg_cv, plan["top_line1"], W / 2.0, 204, fonts[68], skia.Color(255, 255, 255), stroke_w=10.0, align="center")
    draw_stroked_text(bg_cv, plan["top_line2"], W / 2.0, 286, fonts[62], skia.Color(253, 224, 71), stroke_w=10.0, align="center")
    static_bg_snap = bg_surf.makeImageSnapshot()
    cta_start = max(4.0, total_dur - 4.5)

    # Determine act spans so continuous turns in the same act share one smooth stage animation
    act_spans: List[Dict] = []
    for tt in timed_turns:
        key = (tt["act"], tt.get("story_idx", -1))
        if not act_spans or act_spans[-1]["key"] != key:
            act_spans.append({"key": key, "act": tt["act"], "story_idx": tt.get("story_idx", -1), "start": tt["start"], "end": tt["end"]})
        else:
            act_spans[-1]["end"] = tt["end"]

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ff_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(fps),
        "-i", "-",
        "-i", str(audio_m4a),
        "-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "20", "-b:v", "0",
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-movflags", "+faststart",
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)

    surface = skia.Surface(skia.ImageInfo.Make(W, H, skia.ColorType.kRGBA_8888_ColorType, skia.AlphaType.kPremul_AlphaType))
    canvas = surface.getCanvas()
    t0_wall = time.time()

    a_idx = 0
    c_idx = 0

    try:
        for fi in range(total_frames):
            t = fi / fps
            while a_idx + 1 < len(act_spans) and t >= act_spans[a_idx]["end"]:
                a_idx += 1
            act = act_spans[a_idx]

            while c_idx + 1 < len(captions) and t >= captions[c_idx]["end"]:
                c_idx += 1
            cap = captions[c_idx] if (captions and captions[c_idx]["start"] - 0.05 <= t <= captions[c_idx]["end"] + 0.1) else None

            canvas.drawImage(static_bg_snap, 0, 0)

            t_local = max(0.0, t - act["start"])
            act_dur = max(1.0, act["end"] - act["start"])
            if act["act"] == "hook":
                _draw_top_step_pills(canvas, -1, False, fonts)
                _render_hook_stage(canvas, plan["stories"], t_local, fonts, img_cache)
            elif act["act"] == "story":
                s_idx = max(0, min(len(plan["stories"]) - 1, act["story_idx"]))
                _draw_top_step_pills(canvas, s_idx, False, fonts)
                _render_story_stage(canvas, plan["stories"][s_idx], s_idx, t_local, act_dur, fonts, tf, img_cache)
            else:
                _draw_top_step_pills(canvas, 2, True, fonts)
                _render_cta_stage(canvas, t_local, fonts, brand_img)

            # Giant 60px subtitles in Shorts-safe zone (X: 54..905, Y: 1226..1505)
            if cap:
                spk = cap["speaker"]
                spk_col = skia.Color(251, 146, 60) if spk == "Peggy" else skia.Color(56, 189, 248)
                sw_tag = fonts[30].measureText(spk) + 34
                draw_rrect(canvas, 56, 1226, sw_tag, 46, 12, fill=spk_col)
                canvas.drawString(spk, 73, 1260, fonts[30], skia.Paint(Color=skia.Color(15, 23, 42), AntiAlias=True))

                cap_txt = _normalize_display_numbers(cap["text"])
                cap_lines = wrap_lines(cap_txt, fonts[60], 845.0, max_lines=2)
                cy_cap = 1352.0
                for cl in cap_lines:
                    draw_stroked_text(canvas, cl, 56, cy_cap, fonts[60], skia.Color(255, 255, 255), stroke_w=10.0, align="left")
                    cy_cap += 78.0

            # Silent minimalist tail CTA fades in ONLY during final 4.5s (zero spoken ad!)
            if t >= cta_start:
                cta_alpha = int(255 * min(1.0, (t - cta_start) / 0.45))
                draw_rrect(
                    canvas, 54, 1522, 790, 62, 16,
                    fill=skia.Color(15, 23, 42, int(228 * cta_alpha / 255)),
                    stroke=skia.Color(56, 189, 248, int(190 * cta_alpha / 255)),
                    stroke_w=2.0,
                )
                tri = skia.Path()
                tri.moveTo(82, 1540)
                tri.lineTo(82, 1566)
                tri.lineTo(103, 1553)
                tri.close()
                canvas.drawPath(tri, skia.Paint(Color=skia.Color(250, 204, 21, cta_alpha), AntiAlias=True))
                canvas.drawString(
                    "完整 25 分鐘早報 • 點左下角頭像或相關影片",
                    120,
                    1563,
                    fonts[29],
                    skia.Paint(Color=skia.Color(241, 245, 249, cta_alpha), AntiAlias=True),
                )

            # Progress bar
            prog = min(1.0, t / max(total_dur, 0.1))
            draw_rrect(canvas, 54, 1602, 846, 8, 4, fill=skia.Color(51, 65, 85, 200))
            draw_rrect(canvas, 54, 1602, max(8.0, 846.0 * prog), 8, 4, fill=skia.Color(250, 204, 21))

            proc.stdin.write(surface.makeImageSnapshot().tobytes())
            if (fi + 1) % 150 == 0 or fi + 1 == total_frames:
                el = time.time() - t0_wall
                print(f"[digest-short] {fi+1}/{total_frames} frames ({(fi+1)/max(0.1,el):.1f} fps)", flush=True)
    finally:
        if proc.stdin:
            proc.stdin.close()
        rc = proc.wait()

    if rc != 0:
        raise RuntimeError(f"FFmpeg digest Shorts render failed (rc={rc})")

    print(f"[digest-short] Rendered {out_mp4.name} ({total_dur:.1f}s @ {fps}fps) in {time.time() - t0_wall:.1f}s", flush=True)
    return out_mp4


def main():
    parser = argparse.ArgumentParser(description="Build 50s Daily Top-3 News Digest + Spoken CTA 9:16 Shorts")
    parser.add_argument("--storyboard", required=True, help="Path to storyboard_v3.json")
    parser.add_argument("--script", required=True, help="Path to YYYY-MM-DD_agent_script.json")
    parser.add_argument("--public-dir", required=True, help="Path to yt_video/public")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--digest-json", default="", help="Optional custom digest plan JSON")
    parser.add_argument("--ref-repo-dir", default="", help="Optional repo dir containing assets/refs")
    parser.add_argument("--fps", type=int, default=24, help="Output FPS (default 24 for smooth mobile playback)")
    parser.add_argument("--upload", action="store_true", help="Upload to YouTube")
    parser.add_argument("--privacy", default="public", choices=["private", "unlisted", "public"])
    args = parser.parse_args()

    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    script_data = json.loads(Path(args.script).read_text(encoding="utf-8"))
    pub_dir = Path(args.public_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ref_repo_dir = Path(args.ref_repo_dir) if args.ref_repo_dir else REPO_DIR

    if args.digest_json and Path(args.digest_json).exists():
        plan = json.loads(Path(args.digest_json).read_text(encoding="utf-8"))
    else:
        stories = pick_top3_diverse_stories(sb["beats"], script_data, pub_dir)
        plan = auto_build_digest_plan(args.date, stories)

    work_dir = out_dir / f"_work_digest_{args.date}"
    audio_m4a, timed_turns, total_dur = synthesize_digest_turns(plan, work_dir, ref_repo_dir)

    dt = datetime.date.fromisoformat(args.date[:10])
    full_date_dot = f"{dt.year}.{dt.month:02d}.{dt.day:02d}"
    date_label = f"{full_date_dot} ({WEEKDAYS_ZH[dt.weekday()]})"
    out_mp4 = out_dir / f"{args.date}_youtube_short.mp4"
    render_digest_short_video(plan, timed_turns, total_dur, audio_m4a, date_label, pub_dir, out_mp4, fps=args.fps)

    # Save metadata + daily Threads quick-brief post (tags & hashtags strictly aligned to THIS Short's 3 stories)
    tags = extract_digest_tags(plan, max_tags=12)
    top_hash = " ".join(f"#{t.replace(' ', '')}" for t in tags[:3])
    title = build_digest_title(plan, full_date_dot)
    s_names = "、".join(st["chapter"] for st in plan["stories"][:2])
    story_bullets = []
    num_emojis = ["1️⃣", "2️⃣", "3️⃣"]
    for i, st in enumerate(plan["stories"][:3]):
        hl = (st.get("headline") or st.get("chapter") or "").strip()
        pts = st.get("points") or []
        detail = pts[0] if pts else hl
        line = f"{num_emojis[i]} {st['chapter']}：{detail}" if detail and detail != st["chapter"] else f"{num_emojis[i]} {hl}"
        story_bullets.append(line)
    bullets_block = "\n".join(story_bullets)
    spotify_url = os.getenv("SPOTIFY_SHOW_URL", "https://open.spotify.com/show/4bNAwvmj5kiXmhtFTJ7jWq")
    apple_url = os.getenv("APPLE_PODCAST_URL", "https://podcasts.apple.com/tw/podcast/id6850977836")
    listen_url = os.getenv("PODCAST_LISTEN_URL", "https://cheyuan1115.github.io/tesla-morning-radio/listen.html")
    support_url = os.getenv("SUPPORT_URL", "https://buymeacoffee.com/EricChen1115")
    desc = (
        f"☕ {BRAND_NAME}｜{args.date[:10]}（週{WEEKDAYS_ZH[dt.weekday()]}）今日 3 大國際新聞重點\n"
        f"{bullets_block}\n\n"
        "👉 想聽今天完整 25 分鐘早報？點左下角頻道頭像或相關影片即可收聽！\n"
        "每天早上 07:00 前準時更新・零政治口水，開車／搭車剛剛好聽完。\n\n"
        f"🔔 訂閱 YouTube：{YT_CHANNEL_URL}?sub_confirmation=1\n"
        f"🎧 Spotify：{spotify_url}\n"
        f"🟣 Apple Podcasts：{apple_url}\n"
        f"🌐 全平台收聽：{listen_url}\n"
        f"☕ 請我們喝杯早安咖啡：{support_url}\n\n"
        f"#Shorts {top_hash} #{BRAND_NAME}"
    )
    meta = {
        "title": title,
        "description": desc,
        "tags": ["Shorts", "YouTubeShorts", "國際新聞大綱"] + [t for t in tags if t not in ("Shorts", "YouTubeShorts", "國際新聞大綱")][:11],
        "duration": round(total_dur, 2),
        "stories": [st["chapter"] for st in plan["stories"]],
    }
    (out_dir / f"{args.date}_youtube_short_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / f"{args.date}_youtube_short_desc.txt").write_text(desc, encoding="utf-8")

    # Also generate daily Threads 30-second digest post + IG/FB Reels/TikTok caption
    _, threads_post, _ = build_shorts_metadata_and_threads(
        args.date,
        {"line1": plan["top_line1"], "line2": plan["top_line2"], "headline": s_names, "chapter": s_names, "clip_start": 0.0, "clip_end": total_dur, "duration": total_dur},
        script_data,
        sb["beats"],
    )
    (out_dir / f"{args.date}_threads_post.txt").write_text(threads_post, encoding="utf-8")
    reels_hash = " ".join(f"#{t.replace(' ', '')}" for t in tags[:5])
    reels_caption = (
        f"{title.replace(' #Shorts', '').strip()}\n\n"
        f"{bullets_block}\n\n"
        f"☕ 《{BRAND_NAME}》每天 07:00 前更新 25 分鐘國際財經科技早報（零政治口水）\n"
        f"👇 全平台收聽（YouTube / Spotify / Apple / KKBOX）：\n"
        f"{listen_url}\n\n"
        f"{reels_hash} #國際新聞 #財經早報 #美股 #通勤必聽 #{BRAND_NAME}"
    )
    (out_dir / f"{args.date}_reels_caption.txt").write_text(reels_caption, encoding="utf-8")
    print(f"[digest-short] Title: {title}", flush=True)

    if args.upload:
        up_cmd = [
            sys.executable, str(REPO_DIR / "youtube_uploader.py"),
            "--video", str(out_mp4),
            "--title", title,
            "--description-file", str(out_dir / f"{args.date}_youtube_short_desc.txt"),
            "--tags", ",".join(meta["tags"]),
            "--no-playlist",
            "--privacy", args.privacy,
        ]
        subprocess.run(up_cmd, cwd=str(REPO_DIR), check=True)


if __name__ == "__main__":
    main()
