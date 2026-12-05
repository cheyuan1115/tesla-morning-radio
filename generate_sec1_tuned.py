import gc
import json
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
REFS_JSON = Path("output/_work_qwen3_couple_v2/refs.json")
OUT_MP3 = Path("output/2026-12-04_sec1_couple_1.7b_tuned.mp3")
WORK_DIR = Path("output/_work_2026-12-04_sec1_tuned")
ASSETS_DIR = Path("assets")
MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-6bit"


def parse_first_section(md_path: Path) -> Tuple[str, List[Tuple[str, str]]]:
    title = ""
    turns: List[Tuple[str, str]] = []
    in_first = False
    for line in md_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("## "):
            if in_first:
                break
            in_first = True
            title = line[3:].strip()
        elif in_first:
            m = re.match(r"^\*\*(Host[AB])\*\*:\s*(.+)$", line)
            if m:
                turns.append((m.group(1), m.group(2).strip()))
    return title, turns


def split_sentences(text: str, max_chars: int = 55) -> List[str]:
    parts = re.split(r"(?<=[。！？!?，,])", text)
    chunks, buf = [], ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if buf and len(buf) + len(p) > max_chars:
            chunks.append(buf)
            buf = p
        else:
            buf += p
    if buf:
        chunks.append(buf)
    return chunks or [text]


def main() -> None:
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(6 * 1024 * 1024 * 1024)

    cc = OpenCC("t2s")
    refs = json.loads(REFS_JSON.read_text(encoding="utf-8"))
    wife_wav = refs["wife"]["wav"]
    wife_ref_text = cc.convert(refs["wife"]["ref_text"])
    husband_wav = refs["husband"]["wav"]
    husband_ref_text = cc.convert(refs["husband"]["ref_text"])

    sec_title, turns = parse_first_section(SCRIPT_PATH)
    total_chars = sum(len(t) for _, t in turns)
    print(f"[sec1] Section 1: {sec_title} ({len(turns)} turns, {total_chars} chars)", flush=True)

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print(f"[sec1] Loading {MODEL_ID}...", flush=True)
    model = load_model(MODEL_ID)
    print(f"[sec1] Loaded in {time.time() - t0:.1f}s (active={mx.get_active_memory()/1e9:.2f}GB)", flush=True)

    stings = {}
    for name in ["intro_sting.wav", "short_pause.wav", "outro_sting.wav"]:
        src = ASSETS_DIR / name
        dst = WORK_DIR / f"_sting_{name}"
        if not dst.exists():
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(dst)],
                check=True,
            )
        stings[name] = dst

    concat_entries: List[Path] = [stings["intro_sting.wav"]]
    total_audio_sec = 0.0

    for idx, (speaker, text) in enumerate(turns, start=1):
        turn_wav = WORK_DIR / f"turn_{idx:03d}_{speaker}.wav"
        if turn_wav.exists() and turn_wav.stat().st_size > 1000:
            print(f"[sec1] [{idx}/{len(turns)}] {speaker} (cached)", flush=True)
            concat_entries.append(turn_wav)
            concat_entries.append(stings["short_pause.wav"])
            continue

        ref_wav = wife_wav if speaker == "HostA" else husband_wav
        ref_text = wife_ref_text if speaker == "HostA" else husband_ref_text
        sub_chunks = split_sentences(text, max_chars=55)

        t1 = time.time()
        parts_audio = []
        sr = 24000
        for sub in sub_chunks:
            sim_sub = cc.convert(sub)
            gen_chunks = []
            for res in model.generate(
                text=sim_sub,
                lang_code="chinese",
                ref_audio=ref_wav,
                ref_text=ref_text,
                temperature=0.65,
                top_p=0.85,
                repetition_penalty=1.05,
                max_tokens=300,
            ):
                gen_chunks.append(np.array(res.audio, dtype=np.float32))
                if hasattr(res, "sample_rate") and res.sample_rate:
                    sr = res.sample_rate
            if gen_chunks:
                parts_audio.append(np.concatenate(gen_chunks, axis=-1).squeeze())
            mx.clear_cache()
            gc.collect()

        audio = np.concatenate(parts_audio, axis=-1) if len(parts_audio) > 1 else parts_audio[0]
        raw_wav = WORK_DIR / f"turn_{idx:03d}_{speaker}_raw.wav"
        sf.write(str(raw_wav), audio, sr)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(turn_wav)],
            check=True,
        )
        raw_wav.unlink(missing_ok=True)
        dur = len(audio) / sr
        total_audio_sec += dur
        print(
            f"[sec1] [{idx}/{len(turns)}] {speaker} ({len(text)} chars, {len(sub_chunks)} parts) -> {dur:.1f}s audio in {time.time()-t1:.1f}s (peak={mx.get_peak_memory()/1e9:.2f}GB)",
            flush=True,
        )
        concat_entries.append(turn_wav)
        concat_entries.append(stings["short_pause.wav"])

    concat_entries.append(stings["outro_sting.wav"])
    concat_file = WORK_DIR / "concat.txt"
    concat_file.write_text("\n".join(f"file '{p.resolve()}'" for p in concat_entries) + "\n", encoding="utf-8")

    print(f"[sec1] Mastering final MP3 -> {OUT_MP3}...", flush=True)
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
