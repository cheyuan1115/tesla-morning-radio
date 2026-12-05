import gc
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Tuple

import mlx.core as mx
import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model
from opencc import OpenCC

SCRIPT_PATH = Path("output/2026-12-04_v2_dedup_script.md")
REFS_JSON = Path("output/_work_qwen3_couple_v2/refs.json")
OUT_MP3 = Path("output/2026-12-04_couple_qwen3.mp3")
WORK_DIR = Path("output/_work_2026-12-04_couple")
ASSETS_DIR = Path("assets")
MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"


def parse_script(md_path: Path) -> List[Tuple[str, List[Tuple[str, str]]]]:
    """Parse markdown script into [(section_title, [(speaker, text), ...]), ...]."""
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
                cur_turns.append((m.group(1), m.group(2).strip()))

    if cur_turns:
        sections.append((cur_title, cur_turns))
    return sections


def split_long_text(text: str, max_chars: int = 120) -> List[str]:
    """Split long Chinese paragraph at sentence boundaries so TTS stays crisp and bounded."""
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[。！？!?])", text)
    chunks: List[str] = []
    buf = ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if buf and len(buf) + len(s) > max_chars:
            chunks.append(buf)
            buf = s
        else:
            buf += s
    if buf:
        chunks.append(buf)
    return chunks or [text]


def main() -> None:
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(5 * 1024 * 1024 * 1024)

    cc = OpenCC("t2s")
    refs = json.loads(REFS_JSON.read_text(encoding="utf-8"))
    wife_wav = refs["wife"]["wav"]
    wife_ref_text = cc.convert(refs["wife"]["ref_text"])
    husband_wav = refs["husband"]["wav"]
    husband_ref_text = cc.convert(refs["husband"]["ref_text"])

    sections = parse_script(SCRIPT_PATH)
    total_turns = sum(len(t) for _, t in sections)
    print(f"[episode] Parsed {len(sections)} sections, {total_turns} turns from {SCRIPT_PATH.name}", flush=True)

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    print(f"[episode] Loading {MODEL_ID}...", flush=True)
    model = load_model(MODEL_ID)
    print(f"[episode] Model loaded in {time.time() - t0:.1f}s (active={mx.get_active_memory() / 1e9:.2f}GB)", flush=True)

    # Normalize stings to 24kHz mono pcm_s16le so concat is seamless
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
        print(f"\n[episode] === Section {sec_i+1}/{len(sections)}: {sec_title} ({len(turns)} turns) ===", flush=True)
        if sec_i > 0:
            concat_entries.append(stings["transition_chime.wav"])

        for speaker, text in turns:
            turn_idx += 1
            turn_wav = WORK_DIR / f"turn_{turn_idx:03d}_{speaker}.wav"
            if turn_wav.exists() and turn_wav.stat().st_size > 1000:
                print(f"[episode] [{turn_idx}/{total_turns}] {speaker} (cached)", flush=True)
                concat_entries.append(turn_wav)
                concat_entries.append(stings["short_pause.wav"])
                continue

            ref_wav = wife_wav if speaker == "HostA" else husband_wav
            ref_text = wife_ref_text if speaker == "HostA" else husband_ref_text
            sub_texts = split_long_text(text, max_chars=120)

            t1 = time.time()
            turn_audio_parts = []
            sr = 24000
            for sub in sub_texts:
                sim_text = cc.convert(sub)
                chunks = []
                for res in model.generate(
                    text=sim_text,
                    lang_code="chinese",
                    ref_audio=ref_wav,
                    ref_text=ref_text,
                    max_tokens=450,
                ):
                    chunks.append(np.array(res.audio, dtype=np.float32))
                    if hasattr(res, "sample_rate") and res.sample_rate:
                        sr = res.sample_rate
                if chunks:
                    turn_audio_parts.append(np.concatenate(chunks, axis=-1).squeeze())
                mx.clear_cache()
                gc.collect()

            audio = np.concatenate(turn_audio_parts, axis=-1) if len(turn_audio_parts) > 1 else turn_audio_parts[0]
            raw_wav = WORK_DIR / f"turn_{turn_idx:03d}_{speaker}_raw.wav"
            sf.write(str(raw_wav), audio, sr)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(turn_wav)],
                check=True,
            )
            raw_wav.unlink(missing_ok=True)
            dur = len(audio) / sr
            total_audio_sec += dur
            elapsed = time.time() - t1
            print(
                f"[episode] [{turn_idx}/{total_turns}] {speaker} ({len(text)} chars, {len(sub_texts)} parts) -> {dur:.1f}s audio in {elapsed:.1f}s (peak={mx.get_peak_memory()/1e9:.2f}GB)",
                flush=True,
            )
            concat_entries.append(turn_wav)
            concat_entries.append(stings["short_pause.wav"])

    concat_entries.append(stings["outro_sting.wav"])
    concat_file = WORK_DIR / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in concat_entries) + "\n",
        encoding="utf-8",
    )

    print(f"\n[episode] Mastering final MP3 -> {OUT_MP3}...", flush=True)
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
    total_time = time.time() - t0
    size_mb = OUT_MP3.stat().st_size / (1024 * 1024)
    print(f"✅ DONE: {OUT_MP3} ({size_mb:.2f} MB, ~{total_audio_sec/60:.1f} min audio, total runtime {total_time/60:.1f} min)", flush=True)


if __name__ == "__main__":
    main()
