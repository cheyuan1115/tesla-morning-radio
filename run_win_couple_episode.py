import argparse
import datetime
import gc
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

os.environ.setdefault("HOST_A_NAME", "Peggy")
os.environ.setdefault("HOST_B_NAME", "Eric")
os.environ.setdefault("PODCAST_BASE_URL", "https://cheyuan1115.github.io/tesla-morning-radio")
os.environ.setdefault("PODCAST_EMAIL", "cheyuan@gmail.com")

import numpy as np
import soundfile as sf
import torch
from opencc import OpenCC
from faster_qwen3_tts import FasterQwen3TTS

from audio_generator import _ensure_stings, get_audio_duration_seconds
from config import ASSETS_DIR, BASE_DIR, OUTPUT_DIR
from news_fetcher import (
    fetch_all_news,
    fetch_essays,
    fetch_light,
    fetch_us_market_status,
    format_essay_digest,
    format_light_digest,
    format_news_digest,
)
from rss_builder import build_rss_feed
from seo_pages_builder import build_seo_pages
from script_generator import generate_full_episode_script
from tw_pronunciation import apply_tw_pronunciation

TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))
# Official full-precision bf16 Base model on Windows RTX 4070 CUDA
MODEL_ID = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"

WIFE_REF_WAV = BASE_DIR / "assets" / "refs" / "wife_ref_clean.wav"
WIFE_REF_TEXT = "今天早上天氣蠻舒服的耶，開車出門前，我們先來輕鬆聊一下昨天國際財經跟科技圈最熱門的新聞吧！"
HUSBAND_REF_WAV = BASE_DIR / "assets" / "refs" / "husband_ref_clean.wav"
HUSBAND_REF_TEXT = "終於禮拜五了，今天這杯咖啡泡得蠻香的。剛剛滑手機看到美股還有輝達的新聞超熱鬧，趁現在有空，我們來輕鬆聊一下吧。"

SPEECH_ATEMPO = 1.00   # Original natural speed (no slowdown)
PAUSE_SECONDS = 0.28   # Crisp conversational turn-taking pause
WIFE_PITCH = 0.97      # -3% (~0.5 semitone) softer, less fatiguing Peggy voice
WIFE_WARM_EQ = "highshelf=f=4500:g=-3,equalizer=f=220:t=q:w=1.2:g=2"
HUSBAND_PITCH = 1.05   # +5% (~0.85 semitone) pitch lift for brighter, livelier Eric voice
HUSBAND_ATEMPO = 1.00  # -10% speed for Eric to match Peggy's relaxed broadcast pace


def save_readable_script(script_data: Dict, md_path: Path) -> None:
    lines = [
        f"# {script_data['date']} {script_data['episode_title']}",
        "",
        f"> {script_data.get('episode_summary', '')}",
        "",
        f"- 模式：`{script_data['mode']}`",
        f"- 總字數：{script_data['total_chars']} 字",
        "",
    ]
    for seg in script_data["segments"]:
        lines.append(f"## {seg['title']}")
        lines.append("")
        for turn in seg["dialogue"]:
            lines.append(f"**{turn['speaker']}**: {turn['text']}")
            lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")


def split_full_sentences(text: str, min_chars: int = 24) -> List[str]:
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?])", text) if p.strip()]
    merged: List[str] = []
    buf = ""
    for p in parts:
        if buf:
            cand = buf + p
            if len(cand) < min_chars:
                buf = cand
            else:
                merged.append(cand)
                buf = ""
        elif len(p) < min_chars:
            buf = p
        else:
            merged.append(p)
    if buf:
        if merged:
            merged[-1] += buf
        else:
            merged.append(buf)
    return merged or [text]


def crossfade_concat(parts: List[np.ndarray], sr: int = 24000, fade_ms: int = 20) -> np.ndarray:
    if len(parts) == 1:
        return parts[0]
    fade = int(sr * fade_ms / 1000)
    out = parts[0]
    for nxt in parts[1:]:
        if len(out) > fade and len(nxt) > fade:
            t = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            out = np.concatenate([out[:-fade], out[-fade:] * (1.0 - t) + nxt[:fade] * t, nxt[fade:]])
        else:
            out = np.concatenate([out, nxt])
    return out


def synthesize_sentence_guarded(
    model: FasterQwen3TTS,
    fixed_text: str,
    ref_audio: str,
    ref_text: str,
    temperature: float,
    top_p: float,
    max_attempts: int = 3,
):
    """Generate one sentence with automatic duration guard to catch premature EOS cutoffs."""
    cn_chars = len(re.findall(r"[\u4e00-\u9fff]", fixed_text))
    en_words = len(re.findall(r"[A-Za-z0-9]+", fixed_text))
    units = cn_chars + en_words * 2
    min_expected_sec = max(0.65, units * 0.145)
    max_expected_sec = max(8.0, units * 0.42)

    best_audio = None
    best_sr = 24000
    best_score = -1.0

    for attempt in range(1, max_attempts + 1):
        # On retry, nudge temperature slightly lower for stability
        cur_temp = temperature if attempt == 1 else max(0.58, temperature - 0.08 * (attempt - 1))
        with torch.inference_mode():
            wavs, sr = model.generate_voice_clone(
                text=fixed_text,
                language="Chinese",
                ref_audio=ref_audio,
                ref_text=ref_text,
                do_sample=True,
                temperature=cur_temp,
                top_p=top_p,
                repetition_penalty=1.05,
                max_new_tokens=360,
                non_streaming_mode=True,
                append_silence=False,
            )
        if not wavs:
            continue
        audio = np.asarray(wavs[0], dtype=np.float32).squeeze()
        dur = len(audio) / sr
        rms = float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0
        tail_n = int(sr * 0.025)
        tail = audio[-tail_n:] if len(audio) > tail_n else audio
        tail_rms = float(np.sqrt(np.mean(tail ** 2))) if len(tail) else 0.0
        clean_end = (tail_rms / max(rms, 1e-6)) <= 0.20
        in_range = (min_expected_sec <= dur <= max_expected_sec) and (rms >= 0.012) and clean_end
        score = (100.0 if in_range else 0.0) - abs(dur - units * 0.21) - (0.0 if clean_end else 25.0)
        if score > best_score:
            best_audio, best_sr, best_score = audio, sr, score
        if in_range:
            return audio, sr
        if rms < 0.012:
            reason = "silent"
        elif not clean_end:
            reason = f"cut-tail (tail/rms={tail_rms / max(rms, 1e-6):.2f})"
        elif dur < min_expected_sec:
            reason = "short"
        else:
            reason = "too-long/loop"
        print(
            f"  [guard] {reason} ({dur:.2f}s, rms={rms:.3f}) for '{fixed_text[:20]}...', retrying ({attempt}/{max_attempts})",
            flush=True,
        )

    return best_audio, best_sr


def publish_to_gh_pages(today: str, script_data: Dict, mp3_path: Path, md_path: Path) -> None:
    """Sync existing gh-pages history, add today's episode, rebuild RSS feed, and push to origin/gh-pages."""
    print("[publish] Syncing origin/gh-pages and publishing today's episode...", flush=True)
    duration_sec = get_audio_duration_seconds(mp3_path)
    now_iso = datetime.datetime.now(TAIPEI_TZ).isoformat()
    meta = {
        "date": today,
        "mode": "full",
        "guid": f"tesla-morning-radio-{today}",
        "episode_title": script_data["episode_title"],
        "episode_summary": script_data.get("episode_summary", ""),
        "mp3_filename": f"{today}.mp3",
        "duration_seconds": duration_sec,
        "total_chars": script_data["total_chars"],
        "published_iso": now_iso,
    }

    with tempfile.TemporaryDirectory(prefix="gh_pages_pub_") as tmp:
        wt = Path(tmp) / "gh-pages"
        subprocess.run(["git", "fetch", "origin", "gh-pages", "--depth=1"], cwd=str(BASE_DIR), check=True)
        subprocess.run(["git", "worktree", "add", "--detach", str(wt), "origin/gh-pages"], cwd=str(BASE_DIR), check=True)
        try:
            shutil.copy2(mp3_path, wt / f"{today}.mp3")
            shutil.copy2(md_path, wt / f"{today}_script.md")
            (wt / f"{today}_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

            # Prune files older than 14 days
            cutoff = time.time() - 14 * 86400
            for pattern in ("*.mp3", "*_meta.json", "*_script.*"):
                for p in wt.glob(pattern):
                    if p.stat().st_mtime < cutoff:
                        p.unlink(missing_ok=True)

            # Rebuild RSS feed, Google SEO episode pages + sitemap, & copy web assets
            build_rss_feed(wt)
            build_seo_pages(wt)
            for asset_name in ("index.html", "listen.html", "cover.jpg", "googleb4661c6aab59a89e.html"):
                src_asset = BASE_DIR / "web" / asset_name
                if src_asset.exists():
                    shutil.copy2(src_asset, wt / asset_name)

            subprocess.run(["git", "add", "-A"], cwd=str(wt), check=True)
            status = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(wt), text=True).strip()
            if status:
                subprocess.run(["git", "commit", "-m", f"Publish {today} Windows CUDA couple episode (Peggy & Eric)"], cwd=str(wt), check=True)
                subprocess.run(["git", "push", "origin", "HEAD:gh-pages"], cwd=str(wt), check=True)
                print(f"[publish] ✅ Published {today}.mp3 and updated feed.xml on gh-pages!", flush=True)
            else:
                print("[publish] No changes to push.", flush=True)
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(BASE_DIR), check=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse-script", default="", help="Path to existing script JSON to synthesize")
    parser.add_argument("--preview-turns", type=int, default=0, help="Only synthesize first N turns (for quick test)")
    parser.add_argument("--mode", default="auto",
                        choices=["auto", "news", "essay", "light", "commentary"],
                        help="auto = light on Sat, commentary on Sun, news on weekdays")
    parser.add_argument("--slugs", default="",
                        help="--mode commentary 要討論的 No Stupid Questions 單集 slug，逗號分隔")
    parser.add_argument("--only-turns", default="", help="Re-synthesize just these 1-based turn numbers (e.g. 42,51,117) and reuse every other existing turn wav")
    parser.add_argument("--out", default="", help="Custom output MP3 path")
    parser.add_argument("--model", default="", help="Override TTS model ID (default: Qwen/Qwen3-TTS-12Hz-1.7B-Base)")
    parser.add_argument("--publish", action="store_true", help="Publish generated episode to GitHub Pages (gh-pages) & RSS")
    parser.add_argument("--publish-id", default="", help="Optional custom publish slug/date ID (e.g. 2026-12-07-test) to avoid overwriting today's main episode")
    parser.add_argument("--script-only", action="store_true", help="Only fetch news and generate script JSON/MD (stop before TTS)")
    parser.add_argument("--publish-only", action="store_true", help="Publish an already-synthesized MP3 + script to gh-pages without re-synthesizing")
    args = parser.parse_args()

    t0 = time.time()
    today = datetime.datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d")
    dt_obj = datetime.date.fromisoformat(today)
    weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    date_label = f"{today}（{weekdays[dt_obj.weekday()]}）"

    run_id = args.publish_id or today
    script_json_path = OUTPUT_DIR / f"{run_id}_eric_peggy_script.json"
    script_md_path = OUTPUT_DIR / f"{run_id}_eric_peggy_script.md"

    if args.reuse_script:
        script_data = json.loads(Path(args.reuse_script).read_text(encoding="utf-8"))
        save_readable_script(script_data, script_md_path)
        print(f"[win-ep] Reusing script: {args.reuse_script}", flush=True)
    else:
        print(f"[win-ep] 1/3 Fetching international news & generating Peggy+Eric script ({date_label})...", flush=True)
        weekday = dt_obj.weekday()
        if args.mode != "auto":
            mode = args.mode
        else:
            mode = {5: "light", 6: "commentary"}.get(weekday, "news")
        if mode == "commentary":
            print(f"[win-ep] 週日 podcast 評論模式（--mode={args.mode}）", flush=True)
            from dub_pipeline import (fetch_episode, format_podcast_digest,
                                      mark_used, pick_fresh_episodes)
            slugs = [x.strip() for x in args.slugs.split(",") if x.strip()]
            eps = []
            if slugs:
                for sl in slugs:
                    try:
                        ep = fetch_episode(sl)
                        ep["slug"] = sl
                        print(f"[win-ep]   {ep['title']}（{len(ep['turns'])} turns）", flush=True)
                        eps.append(ep)
                    except Exception as exc:
                        print(f"[win-ep]   ✗ {sl}：{type(exc).__name__}", flush=True)
            else:
                eps = pick_fresh_episodes(2)
                for ep in eps:
                    print(f"[win-ep]   {ep['title']}（{len(ep['turns'])} turns）", flush=True)
            if eps:
                mark_used([e.get("slug", "") for e in eps if e.get("slug")])
            if len(eps) < 2:
                print("[win-ep] 可用單集不足 2 集，退回輕鬆模式", flush=True)
                mode = "light"
            else:
                digest = format_podcast_digest(eps)
                script_data = generate_full_episode_script(digest, date_label, mode="commentary")

        if mode == "light":
            print(f"[win-ep] 週六輕鬆版模式（--mode={args.mode}）", flush=True)
            items = fetch_light()
            if sum(len(v) for v in items.values()) < 4:
                print("[win-ep] 可用輕鬆題材不足 4 篇，退回長文模式", flush=True)
                mode = "essay"
            else:
                digest = format_light_digest(items)
                script_data = generate_full_episode_script(digest, date_label, mode="light")

        if mode == "essay":
            print(f"[win-ep] 週末長文特輯模式（--mode={args.mode}）", flush=True)
            essays = fetch_essays()
            if sum(len(v) for v in essays.values()) < 4:
                print("[win-ep] 可用長文不足 4 篇，退回新聞模式", flush=True)
                mode = "news"
            else:
                digest = format_essay_digest(essays)
                script_data = generate_full_episode_script(digest, date_label, mode="essay")

        if mode == "news":
            news_by_cat = fetch_all_news()
            market_status = fetch_us_market_status()
            digest = format_news_digest(news_by_cat, market_status=market_status)
            script_data = generate_full_episode_script(digest, date_label, mode="full")

        script_data["date"] = today
        script_json_path.write_text(json.dumps(script_data, ensure_ascii=False, indent=2), encoding="utf-8")
        save_readable_script(script_data, script_md_path)
        print(f"[win-ep] Saved script: {script_md_path} ({script_data['total_chars']} chars)", flush=True)

    if args.script_only:
        print(f"[win-ep] --script-only finished: {script_json_path}", flush=True)
        return

    out_mp3 = Path(args.out) if args.out else (
        OUTPUT_DIR / f"{run_id}_eric_peggy_preview.mp3" if args.preview_turns else OUTPUT_DIR / f"{run_id}_eric_peggy_final.mp3"
    )
    out_mp3.parent.mkdir(parents=True, exist_ok=True)

    if args.publish_only:
        publish_to_gh_pages(args.publish_id or today, script_data, out_mp3, script_md_path)
        return

    # Guard against accidental "進廣告" in the final turn
    last_seg = script_data["segments"][-1]["dialogue"]
    if last_seg and ("廣告" in last_seg[-1]["text"]):
        last_seg[-1]["text"] = "今天的咖啡也差不多喝完了，感謝大家的收聽，祝大家今天一切順利，我們下一集見！"

    active_model_id = args.model or MODEL_ID
    work_suffix = "preview" if args.preview_turns else "eric_peggy_bf16"
    work_dir = OUTPUT_DIR / f"_work_{run_id}_{work_suffix}"
    work_dir.mkdir(parents=True, exist_ok=True)

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU not detected! Please verify PyTorch CUDA installation.")
    gpu_name = torch.cuda.get_device_name(0)
    print(f"[win-ep] CUDA GPU: {gpu_name} (bf16={torch.cuda.is_bf16_supported()})", flush=True)

    cc = OpenCC("t2s")
    wife_ref_text = cc.convert(WIFE_REF_TEXT)
    refs_json = OUTPUT_DIR / "_work_qwen3_couple_v2" / "refs.json"
    if refs_json.exists():
        saved_refs = json.loads(refs_json.read_text(encoding="utf-8"))
        husband_raw_ref = saved_refs.get("husband", {}).get("ref_text") or HUSBAND_REF_TEXT
    else:
        husband_raw_ref = HUSBAND_REF_TEXT
    husband_ref_text = cc.convert(husband_raw_ref)
    print(f"[win-ep] Using husband ref_text: {husband_raw_ref}", flush=True)

    print(f"[win-ep] Loading FasterQwen3TTS {active_model_id} in bf16 (CUDA Graphs)...", flush=True)
    model = FasterQwen3TTS.from_pretrained(
        active_model_id,
        device="cuda",
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )

    _ensure_stings()
    stings = {}
    for name in ["intro_sting.wav", "transition_chime.wav", "outro_sting.wav"]:
        src = ASSETS_DIR / name
        dst = work_dir / f"_sting_{name}"
        if not dst.exists():
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(dst)],
                check=True,
            )
        stings[name] = dst

    pause_wav = work_dir / f"_pause_{int(PAUSE_SECONDS * 1000)}ms.wav"
    if not pause_wav.exists():
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", str(PAUSE_SECONDS), "-acodec", "pcm_s16le", str(pause_wav)],
            check=True,
        )

    only_turns = {int(x) for x in re.findall(r"\d+", args.only_turns)}
    if only_turns:
        print(f"[win-ep] --only-turns: 只重做第 {sorted(only_turns)} 句，其餘沿用既有音檔", flush=True)

    segments = script_data["segments"]
    total_turns = min(args.preview_turns, sum(len(s["dialogue"]) for s in segments)) if args.preview_turns else sum(len(s["dialogue"]) for s in segments)
    concat_entries: List[Path] = [stings["intro_sting.wav"]]
    turn_idx = 0
    total_audio_sec = 0.0

    done_preview = False
    for seg_i, seg in enumerate(segments):
        if done_preview:
            break
        print(f"\n[win-ep] === Segment {seg_i + 1}/{len(segments)}: {seg['title']} ===", flush=True)
        if seg_i > 0:
            concat_entries.append(stings["transition_chime.wav"])
        for turn in seg["dialogue"]:
            turn_idx += 1
            if args.preview_turns and turn_idx > args.preview_turns:
                done_preview = True
                break
            speaker = turn["speaker"]
            text = turn["text"]
            turn_wav = work_dir / f"turn_{turn_idx:03d}_{speaker}.wav"

            if only_turns and turn_idx not in only_turns:
                if not turn_wav.exists():
                    raise SystemExit(
                        f"--only-turns needs every other turn already synthesized, but {turn_wav.name} is missing"
                    )
                concat_entries.append(turn_wav)
                concat_entries.append(pause_wav)
                continue

            ref_wav = str(WIFE_REF_WAV if speaker == "HostA" else HUSBAND_REF_WAV)
            ref_txt = wife_ref_text if speaker == "HostA" else husband_ref_text
            temp = 0.60 if speaker == "HostA" else 0.72
            top_p = 0.82 if speaker == "HostA" else 0.85

            sents = split_full_sentences(text, min_chars=24)
            parts_audio = []
            sr = 24000
            t1 = time.time()
            for s in sents:
                fixed = cc.convert(apply_tw_pronunciation(s))
                audio_part, sr = synthesize_sentence_guarded(model, fixed, ref_wav, ref_txt, temp, top_p)
                if audio_part is not None:
                    parts_audio.append(audio_part)

            audio = crossfade_concat(parts_audio, sr=sr, fade_ms=20)
            raw_wav = work_dir / f"turn_{turn_idx:03d}_{speaker}_raw.wav"
            sf.write(str(raw_wav), audio, sr)
            af_chain = []
            if speaker == "HostA":
                if WIFE_PITCH != 1.0:
                    af_chain.append(f"asetrate={sr}*{WIFE_PITCH:.4f},aresample={sr},atempo={SPEECH_ATEMPO / WIFE_PITCH:.6f}")
                elif SPEECH_ATEMPO != 1.0:
                    af_chain.append(f"atempo={SPEECH_ATEMPO}")
                if WIFE_WARM_EQ:
                    af_chain.append(WIFE_WARM_EQ)
            elif speaker == "HostB":
                if HUSBAND_PITCH != 1.0:
                    af_chain.append(f"asetrate={sr}*{HUSBAND_PITCH:.4f},aresample={sr},atempo={HUSBAND_ATEMPO / HUSBAND_PITCH:.6f},volume=1.5dB")
                elif HUSBAND_ATEMPO != 1.0:
                    af_chain.append(f"atempo={HUSBAND_ATEMPO:.6f},volume=1.5dB")
            elif SPEECH_ATEMPO != 1.0:
                af_chain.append(f"atempo={SPEECH_ATEMPO}")
            ff_cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav)]
            if af_chain:
                ff_cmd += ["-af", ",".join(af_chain)]
            ff_cmd += ["-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(turn_wav)]
            subprocess.run(ff_cmd, check=True)
            raw_wav.unlink(missing_ok=True)
            eff_atempo = HUSBAND_ATEMPO if speaker == "HostB" else SPEECH_ATEMPO
            dur = (len(audio) / sr) / eff_atempo
            total_audio_sec += dur
            print(
                f"[win-ep] [{turn_idx}/{total_turns}] {speaker} ({len(text)}c) -> {dur:.1f}s in {time.time() - t1:.1f}s",
                flush=True,
            )
            concat_entries.append(turn_wav)
            concat_entries.append(pause_wav)

            if turn_idx % 20 == 0:
                torch.cuda.empty_cache()
                gc.collect()

    if not args.preview_turns:
        concat_entries.append(stings["outro_sting.wav"])
    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in concat_entries) + "\n",
        encoding="utf-8",
    )

    print(f"\n[win-ep] Mastering final MP3 -> {out_mp3}...", flush=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "1", "-b:a", "128k",
            str(out_mp3),
        ],
        check=True,
    )
    size_mb = out_mp3.stat().st_size / (1024 * 1024)
    print(
        f"✅ DONE: {out_mp3} ({size_mb:.2f} MB, ~{total_audio_sec / 60:.1f} min audio, runtime {(time.time() - t0) / 60:.1f} min)",
        flush=True,
    )

    if args.publish and not args.preview_turns:
        publish_to_gh_pages(args.publish_id or today, script_data, out_mp3, script_md_path)
        # Keep today's work_dir for fast --only-turns post-publish fixes; prune dated _work_20* older than 2 days.
        cutoff = time.time() - 2 * 86400
        for old_work in OUTPUT_DIR.glob("_work_20*"):
            if old_work.is_dir() and old_work != work_dir and old_work.stat().st_mtime < cutoff:
                shutil.rmtree(old_work, ignore_errors=True)


if __name__ == "__main__":
    main()
