import gc
import subprocess
import time
from pathlib import Path

import mlx.core as mx
from f5_tts_mlx.generate import generate

TURNS = [
    {
        "name": "小安",
        "ref_wav": Path("output/_work_qwen3_base/ref_0.wav"),
        "ref_text": "大家早安，歡迎收聽早安國際視野，我是小安。",
        "text": "大家早安，歡迎收聽早安國際視野，我是小安。阿凱，昨天紐約時報跟華爾街日報頭版真的蠻精采的，從荷莫茲海峽到 NVIDIA 黃仁勳的參院聽證會，大家都在討論。",
    },
    {
        "name": "阿凱",
        "ref_wav": Path("output/_work_qwen3_base/ref_1.wav"),
        "ref_text": "早安小安。沒錯，而且蠻有趣的是日本觀光熱潮已經燒到二三線城市，飯店房價創下歷史新高。",
        "text": "早安小安。沒錯，而且蠻有趣的是日本觀光熱潮已經燒到二三線城市，飯店房價創下歷史新高，另外八大科技巨頭也聯手警告 AI 對網路加密的威脅，我們馬上來聊聊。",
    },
]


def main() -> None:
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(5 * 1024 * 1024 * 1024)

    work = Path("output/_work_f5_clone")
    work.mkdir(parents=True, exist_ok=True)
    pause = Path("assets/short_pause.wav")

    wavs = []
    for idx, t in enumerate(TURNS):
        t1 = time.time()
        raw_wav = work / f"turn_{idx}_raw.wav"
        norm_wav = work / f"turn_{idx}.wav"
        print(f"[f5-tts] Generating turn {idx+1}/2 ({t['name']})...", flush=True)
        generate(
            generation_text=t["text"],
            ref_audio_path=str(t["ref_wav"]),
            ref_audio_text=t["ref_text"],
            output_path=str(raw_wav),
            estimate_duration=True,
            steps=16,
            method="euler",
            speed=1.0,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(norm_wav)],
            check=True,
        )
        wavs.append(norm_wav)
        mx.clear_cache()
        gc.collect()
        print(f"[f5-tts] Turn {idx+1} done in {time.time() - t1:.1f}s (peak={mx.get_peak_memory() / 1e9:.2f}GB)", flush=True)

    concat = work / "concat.txt"
    concat.write_text(
        f"file '{wavs[0].resolve()}'\nfile '{pause.resolve()}'\nfile '{wavs[1].resolve()}'\n",
        encoding="utf-8",
    )
    out_mp3 = Path("output/tts_compare_local_f5_clone.mp3")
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
