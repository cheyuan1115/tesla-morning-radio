import gc
import json
import re
import subprocess
import time
from pathlib import Path

import mlx.core as mx
import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model
from opencc import OpenCC

MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-6bit"
REFS_JSON = Path("output/_work_qwen3_couple_v2/refs.json")
WORK_DIR = Path("output/_work_qwen3_couple_tuned")
OUT_MP3 = Path("output/tts_compare_local_qwen3_1.7b_couple_tuned.mp3")

TURNS = [
    (
        "wife",
        "大家早安，歡迎收聽早安國際視野，我是小安。阿凱，昨天紐約時報跟華爾街日報頭版真的蠻精采的，從荷莫茲海峽到 NVIDIA 黃仁勳的參院聽證會，大家都在討論。",
    ),
    (
        "husband",
        "早安小安。沒錯，而且蠻有趣的是日本觀光熱潮已經燒到二三線城市，飯店房價創下歷史新高，另外八大科技巨頭也聯手警告 AI 對網路加密的威脅，我們馬上來聊聊。",
    ),
]


def split_sentences(text: str, max_chars: int = 55):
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
    return chunks


def main() -> None:
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(6 * 1024 * 1024 * 1024)

    cc = OpenCC("t2s")
    refs = json.loads(REFS_JSON.read_text(encoding="utf-8"))
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    pause = Path("assets/short_pause.wav")

    t0 = time.time()
    print(f"[tuned] Loading {MODEL_ID}...", flush=True)
    model = load_model(MODEL_ID)
    print(f"[tuned] Loaded in {time.time() - t0:.1f}s (active={mx.get_active_memory()/1e9:.2f}GB)", flush=True)

    wavs = []
    for idx, (role, text) in enumerate(TURNS):
        ref_wav = refs[role]["wav"]
        ref_text = cc.convert(refs[role]["ref_text"])
        sub_chunks = split_sentences(text, max_chars=55)
        t1 = time.time()
        audio_parts = []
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
                audio_parts.append(np.concatenate(gen_chunks, axis=-1).squeeze())
            mx.clear_cache()
            gc.collect()

        audio = np.concatenate(audio_parts, axis=-1) if len(audio_parts) > 1 else audio_parts[0]
        raw_wav = WORK_DIR / f"turn_{idx}_raw.wav"
        norm_wav = WORK_DIR / f"turn_{idx}.wav"
        sf.write(str(raw_wav), audio, sr)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(norm_wav)],
            check=True,
        )
        wavs.append(norm_wav)
        print(f"[tuned] Turn {idx+1} ({role}, {len(sub_chunks)} sub-chunks) done in {time.time()-t1:.1f}s ({len(audio)/sr:.1f}s audio, peak={mx.get_peak_memory()/1e9:.2f}GB)", flush=True)

    concat = WORK_DIR / "concat.txt"
    concat.write_text(f"file '{wavs[0].resolve()}'\nfile '{pause.resolve()}'\nfile '{wavs[1].resolve()}'\n", encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "1", "-b:a", "128k",
            str(OUT_MP3),
        ],
        check=True,
    )
    print(f"✅ DONE: {OUT_MP3} ({OUT_MP3.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
