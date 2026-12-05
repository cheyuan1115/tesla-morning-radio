import gc
import re
import subprocess
import time
from pathlib import Path
from typing import List, Tuple

import mlx.core as mx
import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model
from opencc import OpenCC

SCRIPT_PATH = Path("output/2026-12-04_latest_script.md")
OUT_MP3 = Path("output/2026-12-04_couple_1.7b_final.mp3")
WORK_DIR = Path("output/_work_2026-12-04_couple_17b")
ASSETS_DIR = Path("assets")
MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-6bit"

WIFE_REF_WAV = Path("output/_work_qwen3_couple_v3/wife_ref_clean.wav")
WIFE_REF_TEXT = "今天早上天氣蠻舒服的耶，開車出門前，我們先來輕鬆聊一下昨天國際財經跟科技圈最熱門的新聞吧！"
HUSBAND_REF_WAV = Path("my_voice_v2.wav")
HUSBAND_REF_TEXT = "對啊，其實這件事蠻關鍵的。昨天美股跟 AI 晶片的新聞一個比一個精彩，背後牽動的不只是股價，還有整個供應鏈的佈局，我們馬上來聊聊。"


def clean_particles(text: str) -> str:
    """Remove Taiwan modal particles that Qwen3-TTS pronounces awkwardly."""
    text = re.sub(r"^[欸哎]\s*[，,]?\s*", "", text)
    text = re.sub(r"([，。！？!?\s])[欸哎](?=[，。！？!?\s\u4e00-\u9fff])", r"\1", text)
    text = text.replace("囉", "了")
    text = re.sub(r"[耶喔](?=[，。！？!?]|$)", "", text)
    return text.strip()


def parse_script(md_path: Path) -> List[Tuple[str, List[Tuple[str, str]]]]:
    sections: List[Tuple[str, List[Tuple[str, str]]]] = []
    cur_title = ""
    cur_turns: List[Tuple[str, str]] = []
    for line in md_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("## "):
            if cur_turns:
                sections.append((cur_title, cur_turns))
                cur_turns = []
            cur_title = line[3:].strip()
        else:
            m = re.match(r"^\*\*(Host[AB])\*\*:\s*(.+)$", line)
            if m:
                cur_turns.append((m.group(1), clean_particles(m.group(2).strip())))
    if cur_turns:
        sections.append((cur_title, cur_turns))
    return sections


def split_full_sentences(text: str) -> List[str]:
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?])", text) if p.strip()]
    merged: List[str] = []
    buf = ""
    for p in parts:
        if buf:
            merged.append(buf + p)
            buf = ""
        elif len(p) < 12:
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
            overlap = out[-fade:] * (1.0 - t) + nxt[:fade] * t
            out = np.concatenate([out[:-fade], overlap, nxt[fade:]])
        else:
            out = np.concatenate([out, nxt])
    return out


def main() -> None:
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(6 * 1024 * 1024 * 1024)

    cc = OpenCC("t2s")
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    if not WIFE_REF_WAV.exists():
        WIFE_REF_WAV.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", "wife_voice_v2.wav", "-ss", "3.82", "-to", "13.65", "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(WIFE_REF_WAV)],
            check=True,
        )

    wife_ref_text = cc.convert(WIFE_REF_TEXT)
    husband_ref_text = cc.convert(HUSBAND_REF_TEXT)

    sections = parse_script(SCRIPT_PATH)
    total_turns = sum(len(t) for _, t in sections)
    total_chars = sum(len(txt) for _, turns in sections for _, txt in turns)
    print(f"[final-1.7b] Parsed {len(sections)} sections, {total_turns} turns, {total_chars} chars", flush=True)

    t0 = time.time()
    print(f"[final-1.7b] Loading {MODEL_ID}...", flush=True)
    model = load_model(MODEL_ID)
    print(f"[final-1.7b] Loaded in {time.time() - t0:.1f}s (active={mx.get_active_memory()/1e9:.2f}GB)", flush=True)

    stings = {}
    for name in ["intro_sting.wav", "transition_chime.wav", "short_pause.wav", "outro_sting.wav"]:
        src = ASSETS_DIR / name
        dst = WORK_DIR / f"_sting_{name}"
        if not dst.exists():
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(dst)],
                check=True,
            )
        stings[name] = dst

    concat_entries: List[Path] = [stings["intro_sting.wav"]]
    turn_idx = 0
    total_audio_sec = 0.0

    for sec_i, (sec_title, turns) in enumerate(sections):
        print(f"\n[final-1.7b] === Section {sec_i+1}/{len(sections)}: {sec_title} ({len(turns)} turns) ===", flush=True)
        if sec_i > 0:
            concat_entries.append(stings["transition_chime.wav"])

        for speaker, text in turns:
            turn_idx += 1
            turn_wav = WORK_DIR / f"turn_{turn_idx:03d}_{speaker}.wav"
            if turn_wav.exists() and turn_wav.stat().st_size > 1000:
                print(f"[final-1.7b] [{turn_idx}/{total_turns}] {speaker} (cached)", flush=True)
                concat_entries.append(turn_wav)
                concat_entries.append(stings["short_pause.wav"])
                continue

            ref_wav = str(WIFE_REF_WAV if speaker == "HostA" else HUSBAND_REF_WAV)
            ref_text = wife_ref_text if speaker == "HostA" else husband_ref_text
            sents = split_full_sentences(text)

            t1 = time.time()
            parts_audio = []
            sr = 24000
            for s in sents:
                gen_chunks = []
                for res in model.generate(
                    text=cc.convert(s),
                    lang_code="chinese",
                    ref_audio=ref_wav,
                    ref_text=ref_text,
                    temperature=0.60,
                    top_p=0.82,
                    repetition_penalty=1.05,
                    max_tokens=360,
                ):
                    gen_chunks.append(np.array(res.audio, dtype=np.float32))
                    if hasattr(res, "sample_rate") and res.sample_rate:
                        sr = res.sample_rate
                if gen_chunks:
                    parts_audio.append(np.concatenate(gen_chunks, axis=-1).squeeze())
                mx.clear_cache()
                gc.collect()

            audio = crossfade_concat(parts_audio, sr=sr, fade_ms=20)
            raw_wav = WORK_DIR / f"turn_{turn_idx:03d}_{speaker}_raw.wav"
            sf.write(str(raw_wav), audio, sr)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(turn_wav)],
                check=True,
            )
            raw_wav.unlink(missing_ok=True)
            dur = len(audio) / sr
            total_audio_sec += dur
            print(
                f"[final-1.7b] [{turn_idx}/{total_turns}] {speaker} ({len(text)} chars, {len(sents)} sents) -> {dur:.1f}s in {time.time()-t1:.1f}s (peak={mx.get_peak_memory()/1e9:.2f}GB)",
                flush=True,
            )
            concat_entries.append(turn_wav)
            concat_entries.append(stings["short_pause.wav"])

    concat_entries.append(stings["outro_sting.wav"])
    concat_file = WORK_DIR / "concat.txt"
    concat_file.write_text("\n".join(f"file '{p.resolve()}'" for p in concat_entries) + "\n", encoding="utf-8")

    print(f"\n[final-1.7b] Mastering final MP3 -> {OUT_MP3}...", flush=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "1", "-b:a", "128k",
            str(OUT_MP3),
        ],
        check=True,
    )
    size_mb = OUT_MP3.stat().st_size / (1024 * 1024)
    print(f"✅ DONE: {OUT_MP3} ({size_mb:.2f} MB, ~{total_audio_sec/60:.1f} min audio, runtime {(time.time()-t0)/60:.1f} min)", flush=True)


if __name__ == "__main__":
    main()
