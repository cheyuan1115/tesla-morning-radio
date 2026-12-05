import gc
import subprocess
import sys
import time
from pathlib import Path

import mlx.core as mx
import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model

MODEL_06B = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"
MODEL_17B = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-6bit"
BENCHMARK_MP3 = Path("output/tts_compare_gemini-3.1-flash-calm.mp3")

TURNS = [
    {
        "name": "小安",
        "ref_start": "0.25",
        "ref_end": "5.15",
        "ref_text": "大家早安，欢迎收听早安国际视野，我是小安。",
        "text": "大家早安，欢迎收听早安国际视野，我是小安。阿凯，昨天纽约时报跟华尔街日报头版真的蛮精彩的，从荷莫兹海峡到 NVIDIA 黄仁勋的参院听证会，大家都在讨论。",
    },
    {
        "name": "阿凱",
        "ref_start": "15.69",
        "ref_end": "24.53",
        "ref_text": "早安小安。没错，而且蛮有趣的是日本观光热潮已经烧到二三线城市，饭店房价创下历史新高。",
        "text": "早安小安。没错，而且蛮有趣的是日本观光热潮已经烧到二三线城市，饭店房价创下历史新高，另外八大科技巨头也联手警告 AI 对网络加密的威胁，我们马上来聊聊。",
    },
]


def main() -> None:
    use_17b = "--1.7b" in sys.argv
    model_id = MODEL_17B if use_17b else MODEL_06B
    out_mp3 = Path("output/tts_compare_local_qwen3_1.7b_clone.mp3" if use_17b else "output/tts_compare_local_qwen3_0.6b_clone.mp3")

    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit((6 if use_17b else 5) * 1024 * 1024 * 1024)

    work = Path("output/_work_qwen3_base")
    work.mkdir(parents=True, exist_ok=True)
    pause = Path("assets/short_pause.wav")

    # 1. Slice clean Taiwanese reference clips from the Gemini 3.1 Flash benchmark
    ref_wavs = []
    for idx, t in enumerate(TURNS):
        ref_wav = work / f"ref_{idx}.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(BENCHMARK_MP3),
                "-ss", t["ref_start"], "-to", t["ref_end"],
                "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le",
                str(ref_wav),
            ],
            check=True,
        )
        ref_wavs.append(ref_wav)

    # 2. Load Base model
    t0 = time.time()
    print(f"[qwen3-base] Loading {model_id}...", flush=True)
    model = load_model(model_id)
    print(
        f"[qwen3-base] Model loaded in {time.time() - t0:.1f}s "
        f"(active={mx.get_active_memory() / 1e9:.2f}GB, peak={mx.get_peak_memory() / 1e9:.2f}GB)",
        flush=True,
    )

    wavs = []
    for idx, t in enumerate(TURNS):
        t1 = time.time()
        print(f"[qwen3-base] Cloning turn {idx+1}/2 ({t['name']})...", flush=True)
        chunks = []
        sr = 24000
        for res in model.generate(
            text=t["text"],
            lang_code="chinese",
            ref_audio=str(ref_wavs[idx]),
            ref_text=t["ref_text"],
            max_tokens=400,
        ):
            chunks.append(np.array(res.audio, dtype=np.float32))
            if hasattr(res, "sample_rate") and res.sample_rate:
                sr = res.sample_rate

        audio = np.concatenate(chunks, axis=-1).squeeze()
        raw_wav = work / f"turn_{idx}_raw.wav"
        norm_wav = work / f"turn_{idx}.wav"
        sf.write(str(raw_wav), audio, sr)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(norm_wav)],
            check=True,
        )
        wavs.append(norm_wav)
        mx.clear_cache()
        gc.collect()
        print(
            f"[qwen3-base] Turn {idx+1} done in {time.time() - t1:.1f}s "
            f"({len(audio)/sr:.1f}s audio, peak={mx.get_peak_memory() / 1e9:.2f}GB)",
            flush=True,
        )

    concat = work / "concat.txt"
    concat.write_text(
        f"file '{wavs[0].resolve()}'\nfile '{pause.resolve()}'\nfile '{wavs[1].resolve()}'\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "1", "-b:a", "128k",
            str(out_mp3),
        ],
        check=True,
    )
    print(f"✅ DONE: {out_mp3} ({out_mp3.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
