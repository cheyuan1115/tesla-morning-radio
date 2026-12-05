import gc
import subprocess
import time
from pathlib import Path

import mlx.core as mx
import numpy as np
import soundfile as sf
from google import genai
from google.genai import types
from mlx_audio.tts.utils import load_model

from config import GEMINI_API_KEY, SCRIPT_MODEL

MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit"

TURNS = [
    {
        "name": "太太（小安）",
        "src_wav": Path("wife_voice.wav"),
        "text": "大家早安，欢迎收听早安国际视野，我是小安。阿凯，昨天纽约时报跟华尔街日报头版真的蛮精彩的，从荷莫兹海峡到 NVIDIA 黄仁勋的参院听证会，大家都在讨论。",
    },
    {
        "name": "你（阿凱）",
        "src_wav": Path("my_voice.wav"),
        "text": "早安小安。没错，而且蛮有趣的是日本观光热潮已经烧到二三线城市，饭店房价创下历史新高，另外八大科技巨头也联手警告 AI 对网络加密的威胁，我们马上来聊聊。",
    },
]


def transcribe_simplified(client: genai.Client, wav_path: Path) -> str:
    resp = client.models.generate_content(
        model=SCRIPT_MODEL,
        contents=[
            "请精准逐字转录这段中文语音，务必输出简体中文（保留标点符号与英文专有名词，不要加任何额外说明）：",
            types.Part.from_bytes(data=wav_path.read_bytes(), mime_type="audio/wav"),
        ],
        config=types.GenerateContentConfig(temperature=0.0),
    )
    return resp.text.strip()


def main() -> None:
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(5 * 1024 * 1024 * 1024)

    work = Path("output/_work_qwen3_couple")
    work.mkdir(parents=True, exist_ok=True)
    pause = Path("assets/short_pause.wav")

    client = genai.Client(api_key=GEMINI_API_KEY)
    ref_items = []
    for idx, t in enumerate(TURNS):
        ref_wav = work / f"ref_{idx}.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(t["src_wav"]),
                "-t", "12",
                "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le",
                str(ref_wav),
            ],
            check=True,
        )
        ref_text = transcribe_simplified(client, ref_wav)
        print(f"[qwen3-couple] Ref {idx+1} ({t['name']}): {ref_text}", flush=True)
        ref_items.append((ref_wav, ref_text))

    t0 = time.time()
    print(f"[qwen3-couple] Loading {MODEL_ID} (cached)...", flush=True)
    model = load_model(MODEL_ID)
    print(
        f"[qwen3-couple] Model loaded in {time.time() - t0:.1f}s "
        f"(active={mx.get_active_memory() / 1e9:.2f}GB, peak={mx.get_peak_memory() / 1e9:.2f}GB)",
        flush=True,
    )

    wavs = []
    for idx, t in enumerate(TURNS):
        ref_wav, ref_text = ref_items[idx]
        t1 = time.time()
        print(f"[qwen3-couple] Cloning turn {idx+1}/2 ({t['name']})...", flush=True)
        chunks = []
        sr = 24000
        for res in model.generate(
            text=t["text"],
            lang_code="chinese",
            ref_audio=str(ref_wav),
            ref_text=ref_text,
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
            f"[qwen3-couple] Turn {idx+1} done in {time.time() - t1:.1f}s "
            f"({len(audio)/sr:.1f}s audio, peak={mx.get_peak_memory() / 1e9:.2f}GB)",
            flush=True,
        )

    concat = work / "concat.txt"
    concat.write_text(
        f"file '{wavs[0].resolve()}'\nfile '{pause.resolve()}'\nfile '{wavs[1].resolve()}'\n",
        encoding="utf-8",
    )
    out_mp3 = Path("output/tts_compare_local_qwen3_0.6b_couple.mp3")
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
