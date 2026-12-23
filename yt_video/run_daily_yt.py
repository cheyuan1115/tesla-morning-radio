import argparse
import datetime
import json
import math
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont, ImageOps

REPO_DIR = Path(__file__).resolve().parent.parent
load_dotenv(REPO_DIR / ".env", override=False)
YT_DIR = REPO_DIR / "yt_video"
if str(YT_DIR) not in sys.path:
    sys.path.insert(0, str(YT_DIR))
SRC_DIR = YT_DIR / "src"
PUB_DIR = YT_DIR / "public"
OUT_DIR = REPO_DIR / "output"

FPS = 15
BRAND_NAME = "早安咖啡聊世界"
WEEKDAYS_ZH = ["一", "二", "三", "四", "五", "六", "日"]


def find_chrome() -> str:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return ""


def find_cjk_font() -> str:
    candidates = [
        r"C:\Windows\Fonts\msjhbd.ttc",
        r"C:\Windows\Fonts\msjh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    raise FileNotFoundError("No CJK font found for thumbnail rendering")


def split_caption_chunks(text: str, max_chars: int = 21):
    """Split a turn's text into crisp mobile-readable subtitle phrases."""
    raw = [p.strip() for p in re.split(r"(?<=[。！？；，、])", text) if p.strip()]
    chunks = []
    buf = ""
    for p in raw:
        if len(buf) + len(p) <= max_chars:
            buf += p
        else:
            if buf:
                chunks.append(buf.strip())
            if len(p) <= max_chars:
                buf = p
            else:
                # Split long phrase cleanly
                for i in range(0, len(p), max_chars):
                    chunks.append(p[i : i + max_chars].strip())
                buf = ""
    if buf.strip():
        chunks.append(buf.strip())
    return chunks or [text]


def lint_beats(beats):
    errors = []
    for i, b in enumerate(beats):
        if b.get("type") == "quote_card":
            errors.append(f"Beat {i}: quote_card forbidden")
        for k in ["headline", "sub", "statLabel", "statValue", "statSub", "badge", "leftTitle", "rightTitle", "chartTitle", "chartFooter"]:
            val = b.get(k, "") or ""
            if "…" in val or "..." in val:
                errors.append(f"Beat {i} {k} contains ellipsis: {val}")
            if "本段金句" in val:
                errors.append(f"Beat {i} {k} contains 本段金句: {val}")
        hl = (b.get("headline") or "").strip()
        for lk in ["points", "leftPoints", "rightPoints"]:
            for pt in b.get(lk, []):
                if "…" in pt or "..." in pt:
                    errors.append(f"Beat {i} {lk} contains ellipsis: {pt}")
                if hl and pt.strip() == hl:
                    errors.append(f"Beat {i} duplicate headline in {lk}: {pt}")
    if errors:
        raise ValueError("BEATS LINT FAILED:\n" + "\n".join(errors))


def fmt_ts(sec: float) -> str:
    t = int(round(sec))
    m, s = divmod(t, 60)
    return f"{m:02d}:{s:02d}"


def build_thumbnail(date_label: str, headline_top: str, main_title: str, pills, bg_img_name: str, out_path: Path):
    bg_path = PUB_DIR / bg_img_name
    if not bg_path.exists():
        bg_path = PUB_DIR / "brand_coffee.jpg"
    bg = ImageOps.fit(Image.open(bg_path).convert("RGB"), (1280, 720), Image.LANCZOS)
    overlay = Image.new("RGBA", (1280, 720), (8, 13, 28, 195))
    img_t = Image.alpha_composite(bg.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img_t)

    font_path = find_cjk_font()
    f_badge = ImageFont.truetype(font_path, 32)
    f_sub = ImageFont.truetype(font_path, 46)
    f_main = ImageFont.truetype(font_path, 92 if len(main_title) <= 10 else 76)
    f_pill = ImageFont.truetype(font_path, 34)
    f_foot = ImageFont.truetype(font_path, 32)

    draw.rounded_rectangle([54, 46, 470, 106], radius=14, fill=(239, 68, 68))
    draw.text((80, 56), f"ON AIR • {BRAND_NAME}", fill=(255, 255, 255), font=f_badge)
    draw.text((980, 56), date_label, fill=(226, 232, 240), font=f_badge)

    draw.text((56, 198), headline_top[:22], fill=(251, 113, 133), font=f_sub)
    draw.text((56, 286), main_title[:14], fill=(253, 224, 71), font=f_main)

    pill_colors = [(56, 189, 248), (251, 113, 133), (52, 211, 153)]
    px = 56
    for idx, label in enumerate(pills[:3]):
        lbl = label[:11]
        w = int(draw.textlength(lbl, font=f_pill)) + 52
        if px + w > 1230:
            break
        draw.rounded_rectangle([px, 444, px + w, 508], radius=16, fill=(15, 23, 42), outline=pill_colors[idx % 3], width=4)
        draw.text((px + 26, 456), lbl, fill=(255, 255, 255), font=f_pill)
        px += w + 20

    draw.text((56, 628), "Peggy × Eric 國際財經科技早報", fill=(203, 213, 225), font=f_foot)
    draw.text((730, 628), "高頻精編圖解 • 超大動態字幕", fill=(253, 224, 71), font=f_foot)
    img_t.save(out_path)


def mix_audio_and_build_storyboard(date_str: str, script_path: Path, work_dir: Path, beats_path: Path):
    script_data = json.loads(script_path.read_text(encoding="utf-8"))
    flat = []
    for si, seg in enumerate(script_data["segments"]):
        for t in seg["dialogue"]:
            flat.append({"seg_idx": si, "speaker": t["speaker"], "text": t["text"]})

    wav_files = sorted(work_dir.glob("turn_*.wav"))
    if len(wav_files) != len(flat):
        raise RuntimeError(f"WAV count mismatch in {work_dir}: {len(wav_files)} vs {len(flat)} turns")

    tmp_mix_dir = work_dir / "_yt_mix"
    tmp_mix_dir.mkdir(exist_ok=True)
    pause_wav = tmp_mix_dir / "_pause_260ms.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "0.26", "-c:a", "pcm_s16le", str(pause_wav)],
        check=True,
    )

    turn_meta = []
    concat_lines = []
    cur_t = 0.0
    for idx, (item, wpath) in enumerate(zip(flat, wav_files), 1):
        norm_w = tmp_mix_dir / f"n_{idx:03d}.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wpath), "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(norm_w)],
            check=True,
        )
        dur = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(norm_w)],
            text=True,
        ).strip())
        turn_meta.append({
            "idx": idx - 1,
            "seg_idx": item["seg_idx"],
            "speaker": "Peggy" if item["speaker"] == "HostA" else "Eric",
            "text": item["text"],
            "start": cur_t,
            "end": cur_t + dur + 0.26,
            "dur": dur,
        })
        concat_lines.append(f"file '{norm_w.name}'")
        concat_lines.append(f"file '{pause_wav.name}'")
        cur_t += dur + 0.26

    total_dur = cur_t
    (tmp_mix_dir / "concat.txt").write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    full_voice_wav = tmp_mix_dir / "full_voice.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp_mix_dir / "concat.txt"), "-c", "copy", str(full_voice_wav)],
        check=True,
    )

    # Build mobile-readable captions synced to each turn
    captions = []
    for tm in turn_meta:
        chunks = split_caption_chunks(tm["text"], max_chars=21)
        total_c = sum(max(1, len(c)) for c in chunks)
        t_cur = tm["start"]
        for c in chunks:
            c_dur = tm["dur"] * (max(1, len(c)) / total_c)
            captions.append({
                "start": round(t_cur, 2),
                "end": round(t_cur + c_dur, 2),
                "speaker": tm["speaker"],
                "text": c,
            })
            t_cur += c_dur
        if captions:
            captions[-1]["end"] = round(tm["end"], 2)

    # Load & lint editorial beats, then resolve 3-track images (news_ref / ai_gen / library)
    raw_beats = json.loads(beats_path.read_text(encoding="utf-8"))
    lint_beats(raw_beats)
    # Numbers the hosts say must also reach the screen. Checked before the
    # expensive image + render steps so a rebuild of the beats costs nothing.
    from data_coverage import check as check_data_coverage
    _ok, _ratio, _major = check_data_coverage(script_data, raw_beats)
    if not _major:
        pass
    else:
        raise SystemExit(
            "[data] 關鍵數據沒有做成畫面卡片：" + "、".join(_major) +
            "\n請在 beats JSON 補上對應的 stat_pop / bar_chart / compare_card，再重跑。")
    from image_resolver import resolve_beat_images
    raw_beats = resolve_beat_images(date_str, raw_beats)

    final_beats = []
    cut_times = []
    for idx, eb in enumerate(raw_beats):
        t0_i = max(0, min(len(turn_meta) - 1, int(eb["t0"])))
        st = 0.0 if idx == 0 else turn_meta[t0_i]["start"]
        if idx == len(raw_beats) - 1:
            en = total_dur + 0.5
        else:
            next_i = max(0, min(len(turn_meta) - 1, int(raw_beats[idx + 1]["t0"])))
            en = turn_meta[next_i]["start"]
        b = {k: v for k, v in eb.items() if k not in ("t0", "t1")}
        b["start"] = round(st, 2)
        b["end"] = round(max(en, st + 2.0), 2)
        # Fallback image safety check
        if b.get("image") and not (PUB_DIR / b["image"]).exists():
            b["image"] = "brand_coffee.jpg"
        final_beats.append(b)
        if idx > 0:
            cut_times.append((st, b.get("type") == "chapter_title"))

    # Mix Lo-Fi Rhodes BGM + subtle transition SFX
    print(f"[daily-yt] Mixing voice ({total_dur/60:.2f} min) with Lo-Fi BGM + transition SFX...", flush=True)
    with wave.open(str(full_voice_wav), "rb") as wf:
        sr = wf.getframerate()
        voice = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    n_samples = len(voice)

    # 16-second warm Lo-Fi Rhodes chord loop
    chords = [
        [261.63, 329.63, 392.00, 493.88],
        [220.00, 261.63, 329.63, 392.00],
        [174.61, 220.00, 261.63, 329.63],
        [196.00, 246.94, 293.66, 392.00],
    ]
    bar_s = 4.0
    loop_n = int(bar_s * len(chords) * sr)
    loop_bgm = np.zeros(loop_n, dtype=np.float32)
    for ci, ch in enumerate(chords):
        s0 = int(ci * bar_s * sr)
        s1 = int((ci + 1) * bar_s * sr)
        lt = np.arange(s1 - s0, dtype=np.float32) / sr
        env = np.minimum(1.0, lt / 0.15) * np.exp(-lt * 0.45)
        sig = np.zeros_like(lt)
        for hz in ch:
            sig += 0.75 * np.sin(2 * np.pi * hz * lt) + 0.18 * np.sin(2 * np.pi * (hz * 2.0) * lt) * np.exp(-lt * 1.8)
        loop_bgm[s0:s1] = (sig / len(ch)) * env
    bgm = np.tile(loop_bgm, int(math.ceil(n_samples / loop_n)))[:n_samples]

    sfx = np.zeros(n_samples, dtype=np.float32)
    rng = np.random.default_rng(2026)
    kernel = np.ones(28, dtype=np.float32) / 28.0
    for ct, is_major in cut_times:
        s0 = max(0, int((ct - 0.10) * sr))
        dur_s = 0.40 if is_major else 0.22
        s1 = min(n_samples, s0 + int(dur_s * sr))
        if s0 >= s1:
            continue
        lt = np.arange(s1 - s0, dtype=np.float32) / sr
        env_w = np.sin(np.pi * (lt / dur_s)) ** 2
        noise = rng.normal(0, 1, s1 - s0).astype(np.float32)
        sfx[s0:s1] += np.convolve(noise, kernel, mode="same") * env_w * (0.11 if is_major else 0.045)
        if is_major:
            sfx[s0:s1] += 0.045 * np.sin(2 * np.pi * 659.25 * lt) * np.exp(-lt * 9.0)

    voice_env = np.convolve(np.abs(voice), np.ones(4410, dtype=np.float32) / 4410.0, mode="same")
    duck = np.clip(1.0 - voice_env * 2.5, 0.45, 1.0)
    mix = np.clip(voice + bgm * 0.052 * duck + sfx, -0.98, 0.98)

    mix_wav = tmp_mix_dir / "full_mix.wav"
    with wave.open(str(mix_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((mix * 32767.0).astype(np.int16).tobytes())

    date_compact = date_str.replace("-", "")
    audio_name = f"full_mix_{date_compact}.m4a"
    mix_m4a = PUB_DIR / audio_name
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(mix_wav), "-c:a", "aac", "-b:a", "192k", str(mix_m4a)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    mix_wav.unlink(missing_ok=True)

    date_base = date_str[:10]
    is_special = len(date_str) > 10
    dt = datetime.date.fromisoformat(date_base)
    date_label = f"{date_base.replace('-', '.')} ({WEEKDAYS_ZH[dt.weekday()]})" + (" 特別報導" if is_special else "")
    total_frames = int(math.ceil(total_dur * FPS))

    sb_v3 = {
        "brandName": BRAND_NAME,
        "dateLabel": date_label,
        "audioFile": audio_name,
        "durationSec": round(total_dur, 2),
        "fps": FPS,
        "totalFrames": total_frames,
        "beats": final_beats,
        "captions": captions,
        "turns": [
            {
                "idx": tm["idx"],
                "speaker": tm["speaker"],
                "text": tm["text"],
                "start": round(tm["start"], 3),
                "end": round(tm["end"], 3),
                "dur": round(tm["dur"], 3),
            }
            for tm in turn_meta
        ],
    }
    (SRC_DIR / "storyboard_v3.json").write_text(json.dumps(sb_v3, ensure_ascii=False, indent=2), encoding="utf-8")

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

    # Build YouTube chapters from unique chapter transitions
    seen_ch = []
    chapters = []
    for b in final_beats:
        ch = b.get("chapter", "")
        if ch and ch not in seen_ch:
            seen_ch.append(ch)
            ts_str = "00:00" if not chapters else fmt_ts(b["start"])
            chapters.append(f"{ts_str} {ch}")

    # Build high-CTR v4 Thumbnail + dynamic SEO title / description / tags
    from seo_and_thumb import select_hero_story, build_thumbnail_v4, build_seo_metadata

    hero = select_hero_story(final_beats, script_data, PUB_DIR)
    seo = build_seo_metadata(date_str, script_data, final_beats, chapters, hero)

    desc_path = OUT_DIR / f"{date_str}_youtube_desc.txt"
    desc_path.write_text(seo["description"], encoding="utf-8")

    comment_path = OUT_DIR / f"{date_str}_youtube_comment.txt"
    comment_path.write_text(seo["pinned_comment"], encoding="utf-8")

    seo_path = OUT_DIR / f"{date_str}_youtube_seo.json"
    seo_path.write_text(
        json.dumps({"hero": {k: v for k, v in hero.items() if k != "all_ranked"}, "seo": seo}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    thumb_path = OUT_DIR / f"{date_str}_youtube_thumb_v4.png"
    build_thumbnail_v4(date_label, hero, PUB_DIR, thumb_path)

    print(
        f"[daily-yt] Storyboard ready: {len(final_beats)} beats, {len(captions)} captions, "
        f"{total_frames}f @ {FPS}fps | hero={hero['chapter']} | tags={len(seo['tags'])}",
        flush=True,
    )
    return seo["title"], desc_path, thumb_path, seo["tags"], comment_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.date.today().isoformat())
    parser.add_argument("--beats-json", default="")
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--out-mp4", default="")
    parser.add_argument("--privacy", default="public")
    parser.add_argument("--skip-upload", action="store_true")
    parser.add_argument("--with-shorts", action="store_true", help="Also generate (and upload if not --skip-upload) daily 9:16 YouTube Shorts")
    parser.add_argument("--shorts-mode", default="digest", choices=["clip", "digest"], help="Shorts strategy: digest (high-retention 32-38s ad-free Top-3 digest) or clip (single-topic highlight)")
    parser.add_argument("--shorts-publish-hour", type=int, default=-1, help="Optional UTC+8 hour to schedule Shorts publish when --privacy public (-1 = publish immediately with main episode; e.g. 12 = noon)")
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()

    date_str = args.date
    script_path = OUT_DIR / f"{date_str}_agent_script.json"
    if not script_path.exists():
        raise FileNotFoundError(f"Missing script: {script_path}")

    if args.work_dir:
        work_dir = Path(args.work_dir)
    else:
        candidates = sorted(OUT_DIR.glob(f"_work_{date_str}*"))
        if not candidates:
            raise FileNotFoundError(f"No _work_{date_str}* directory found in {OUT_DIR}")
        work_dir = candidates[0]

    beats_path = Path(args.beats_json) if args.beats_json else (OUT_DIR / f"{date_str}_yt_beats.json")
    if not beats_path.exists():
        alt = YT_DIR / f"beats_{date_str}.json"
        if alt.exists():
            beats_path = alt
        else:
            raise FileNotFoundError(f"Missing editorial beats JSON: {beats_path}")

    yt_title, desc_path, thumb_path, yt_tags, comment_path = mix_audio_and_build_storyboard(date_str, script_path, work_dir, beats_path)

    out_mp4 = Path(args.out_mp4).resolve() if args.out_mp4 else (OUT_DIR / f"{date_str}_youtube_nvenc_24fps.mp4").resolve()
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    render_cmd = [
        sys.executable, str(YT_DIR / "render_fast_nvenc.py"),
        "--storyboard", str(SRC_DIR / "storyboard_v3.json"),
        "--out-mp4", str(out_mp4),
        "--fps", "24",
    ]
    print(f"[daily-yt] Rendering {out_mp4.name} via Skia + RTX 4070 h264_nvenc (24fps)...", flush=True)
    subprocess.run(render_cmd, cwd=str(REPO_DIR), check=True)

    if not args.skip_upload:
        up_cmd = [
            sys.executable, str(REPO_DIR / "youtube_uploader.py"),
            "--video", str(out_mp4),
            "--title", yt_title,
            "--description-file", str(desc_path),
            "--thumbnail", str(thumb_path),
            "--tags", ",".join(yt_tags),
            "--comment-file", str(comment_path),
            "--privacy", args.privacy,
        ]
        print(f"[daily-yt] Uploading to YouTube as {args.privacy}...", flush=True)
        subprocess.run(up_cmd, cwd=str(REPO_DIR), check=True)

    if args.with_shorts:
        publish_at_iso = ""
        if not args.skip_upload and args.privacy == "public" and 0 <= args.shorts_publish_hour <= 23:
            tw_tz = datetime.timezone(datetime.timedelta(hours=8))
            now_tw = datetime.datetime.now(tw_tz)
            target_dt = now_tw.replace(hour=args.shorts_publish_hour, minute=0, second=0, microsecond=0)
            # Schedule only if target time is at least 10 minutes in the future (otherwise publish immediately)
            if target_dt > now_tw + datetime.timedelta(minutes=10):
                publish_at_iso = target_dt.isoformat()

        if args.shorts_mode == "digest":
            digest_json_path = OUT_DIR / f"{date_str}_digest_plan.json"
            shorts_cmd = [
                sys.executable, str(YT_DIR / "build_digest_short.py"),
                "--storyboard", str(SRC_DIR / "storyboard_v3.json"),
                "--script", str(script_path),
                "--public-dir", str(PUB_DIR),
                "--date", date_str,
                "--out-dir", str(OUT_DIR),
                "--fps", "24",
            ]
            if digest_json_path.exists():
                shorts_cmd.extend(["--digest-json", str(digest_json_path)])
            if not args.skip_upload:
                shorts_cmd.extend(["--upload", "--privacy", args.privacy])
            print("[daily-yt] Generating daily Top-3 News Digest 9:16 YouTube Shorts...", flush=True)
        else:
            short_plan_path = OUT_DIR / f"{date_str}_short_plan.json"
            shorts_cmd = [
                sys.executable, str(YT_DIR / "build_daily_shorts.py"),
                "--storyboard", str(SRC_DIR / "storyboard_v3.json"),
                "--script", str(script_path),
                "--public-dir", str(PUB_DIR),
                "--date", date_str,
                "--out-dir", str(OUT_DIR),
                "--fps", "24",
            ]
            if short_plan_path.exists():
                shorts_cmd.extend(["--short-plan", str(short_plan_path)])
            if not args.skip_upload:
                shorts_cmd.extend(["--upload", "--privacy", args.privacy])
                if publish_at_iso:
                    shorts_cmd.extend(["--publish-at", publish_at_iso])
            sched_note = f", scheduled for {publish_at_iso}" if publish_at_iso else ""
            print(f"[daily-yt] Generating high-reach single-topic 24fps 9:16 YouTube Shorts{sched_note}...", flush=True)

        subprocess.run(shorts_cmd, cwd=str(REPO_DIR), check=True)

        # Optional free auto-publish to Facebook Reels, Instagram Reels, and Threads when configured in .env
        if not args.skip_upload and args.privacy == "public":
            social_script = REPO_DIR / "social_publisher.py"
            short_mp4 = OUT_DIR / f"{date_str}_youtube_short.mp4"
            reels_cap = OUT_DIR / f"{date_str}_reels_caption.txt"
            threads_txt = OUT_DIR / f"{date_str}_threads_post.txt"
            if social_script.exists() and short_mp4.exists():
                social_cmd = [
                    sys.executable, str(social_script),
                    "--video", str(short_mp4),
                    "--reels-caption-file", str(reels_cap),
                    "--threads-file", str(threads_txt),
                ]
                print("[daily-yt] Running free social auto-publisher (FB Reels / IG Reels / Threads if configured)...", flush=True)
                subprocess.run(social_cmd, cwd=str(REPO_DIR), check=False)


if __name__ == "__main__":
    main()
