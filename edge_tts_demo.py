import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

from audio_generator import _ensure_stings, get_audio_duration_seconds
from config import OUTPUT_DIR

VOICE_MAP = {
    "HostA": "zh-TW-HsiaoChenNeural",  # 台灣女聲（曉臻）
    "HostB": "zh-TW-YunJheNeural",     # 台灣男聲（雲哲）
}


async def synth_turn(text: str, voice: str, out_mp3: Path) -> None:
    last_err = None
    for attempt in range(1, 4):
        try:
            comm = edge_tts.Communicate(text=text, voice=voice, rate="+5%")
            await comm.save(str(out_mp3))
            return
        except Exception as e:
            last_err = e
            print(f"[edge-tts] Attempt {attempt} failed ({voice}): {e}, retrying...")
            await asyncio.sleep(2 * attempt)
    raise last_err


async def main() -> None:
    script_path = OUTPUT_DIR / "2026-12-03_script.json"
    data = json.loads(script_path.read_text(encoding="utf-8"))

    # Pick first ~320 chars (~1 minute of dialogue) from segment 0
    turns = []
    total_chars = 0
    for t in data["segments"][0]["dialogue"]:
        turns.append(t)
        total_chars += len(t["text"])
        if total_chars >= 320:
            break

    work_dir = OUTPUT_DIR / "_work_edge_demo"
    work_dir.mkdir(parents=True, exist_ok=True)
    stings = _ensure_stings()

    playlist = [stings["intro"], stings["pause"]]

    for idx, t in enumerate(turns):
        mp3_part = work_dir / f"turn_{idx:02d}.mp3"
        wav_part = work_dir / f"turn_{idx:02d}.wav"
        voice = VOICE_MAP[t["speaker"]]
        print(f"[edge-tts] Turn {idx+1}/{len(turns)} ({t['speaker']} -> {voice}): {t['text'][:35]}...")
        await synth_turn(t["text"], voice, mp3_part)
        # Convert to 24kHz mono WAV to match stings cleanly
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(mp3_part),
                "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le",
                str(wav_part),
            ],
            check=True,
        )
        playlist.append(wav_part)
        if idx < len(turns) - 1:
            playlist.append(stings["pause"])

    playlist.append(stings["pause"])
    playlist.append(stings["outro"])

    concat_file = work_dir / "concat.txt"
    with open(concat_file, "w", encoding="utf-8") as f:
        for p in playlist:
            safe_path = str(p.resolve()).replace("'", "'\\''")
            f.write(f"file '{safe_path}'\n")

    out_mp3 = OUTPUT_DIR / "2026-12-03_edge_1min_demo.mp3"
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

    dur = get_audio_duration_seconds(out_mp3)
    print(f"\n✅ 完成！{out_mp3} ({dur:.1f}s, {total_chars} chars)")


if __name__ == "__main__":
    asyncio.run(main())
