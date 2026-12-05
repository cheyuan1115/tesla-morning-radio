import gc
import subprocess
import sys
import time
from pathlib import Path

import mlx.core as mx
import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model

MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit"

TURNS_STD = [
    (
        "小安",
        "说标准普通话的年轻女性晨间播客主持人，声音温暖亲切、知性从容，语速自然平稳、吐字清晰，语气轻松不亢奋。",
        "大家早安，欢迎收听早安国际视野，我是小安。阿凯，昨天纽约时报跟华尔街日报头版真的蛮精彩的，从荷莫兹海峡到 NVIDIA 黄仁勋的参院听证会，大家都在讨论。",
    ),
    (
        "阿凱",
        "说标准普通话的年轻男性科技财经播客主持人，声音沉稳轻松、有亲和力，温暖自然、节奏流畅，吐字清晰。",
        "早安小安。没错，而且蛮有趣的是日本观光热潮已经烧到二三线城市，饭店房价创下历史新高，另外八大科技巨头也联手警告 AI 对网络加密的威胁，我们马上来聊聊。",
    ),
]

TURNS_TW = [
    (
        "小安",
        "带有自然柔和台湾腔的台湾年轻女性晨间播客主持人，说台湾国语，声音温暖亲切、知性从容，平舌音自然、不卷舌不儿化，语气轻松不亢奋。",
        "大家早安，欢迎收听早安国际视野，我是小安。阿凯，昨天纽约时报跟华尔街日报头版真的蛮精彩的，从荷莫兹海峡到 NVIDIA 黄仁勋的参院听证会，大家都在讨论。",
    ),
    (
        "阿凱",
        "带有自然台湾腔的台湾年轻男性科技财经播客主持人，说台湾国语，声音沉稳轻松、有亲和力，平舌音自然、不卷舌不儿化，温暖自然、节奏流畅。",
        "早安小安。没错，而且蛮有趣的是日本观光热潮已经烧到二三线城市，饭店房价创下历史新高，另外八大科技巨头也联手警告 AI 对网络加密的威胁，我们马上来聊聊。",
    ),
]


TURNS_TW2 = [
    (
        "小安",
        "来自台北的二十多岁台湾女生，像跟朋友吃早餐聊天一样轻松自然地说话，道地台湾腔，语调柔软平顺，尾音轻轻带点台湾口语感，完全不卷舌，没有播音腔。",
        "大家早安，欢迎收听早安国际视野，我是小安。阿凯，昨天纽约时报跟华尔街日报头版真的蛮精彩的，从荷莫兹海峡到 NVIDIA 黄仁勋的参院听证会，大家都在讨论。",
    ),
    (
        "阿凱",
        "来自台北的三十岁台湾男生，像跟朋友轻松聊新闻一样自然说话，道地台湾腔，声音温和放松，语调平顺不夸张，完全不卷舌，没有播音腔。",
        "早安小安。没错，而且蛮有趣的是日本观光热潮已经烧到二三线城市，饭店房价创下历史新高，另外八大科技巨头也联手警告 AI 对网络加密的威胁，我们马上来聊聊。",
    ),
]


def main() -> None:
    if "--tw2" in sys.argv:
        mode = "tw2"
        turns = TURNS_TW2
        out_mp3 = Path("output/tts_compare_local_qwen3_1.7b_tw2.mp3")
    elif "--tw" in sys.argv:
        mode = "tw"
        turns = TURNS_TW
        out_mp3 = Path("output/tts_compare_local_qwen3_1.7b_tw.mp3")
    else:
        mode = "std"
        turns = TURNS_STD
        out_mp3 = Path("output/tts_compare_local_qwen3_1.7b.mp3")
    # Cap MLX Metal cache & working memory to prevent 16GB unified-memory exhaustion
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(6 * 1024 * 1024 * 1024)

    t0 = time.time()
    print(f"[qwen3] Loading {MODEL_ID} (cached, mode={mode})...", flush=True)
    model = load_model(MODEL_ID)
    print(
        f"[qwen3] Model loaded in {time.time() - t0:.1f}s "
        f"(active={mx.get_active_memory() / 1e9:.2f}GB, peak={mx.get_peak_memory() / 1e9:.2f}GB)",
        flush=True,
    )

    work = Path("output/_work_qwen3")
    work.mkdir(parents=True, exist_ok=True)
    pause = Path("assets/short_pause.wav")
    wavs = []

    for idx, (name, instruct, text) in enumerate(turns):
        t1 = time.time()
        print(f"[qwen3] Generating turn {idx+1}/2 ({name})...", flush=True)
        chunks = []
        sr = 24000
        for res in model.generate_voice_design(
            text=text,
            language="chinese",
            instruct=instruct,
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
            f"[qwen3] Turn {idx+1} done in {time.time() - t1:.1f}s "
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
