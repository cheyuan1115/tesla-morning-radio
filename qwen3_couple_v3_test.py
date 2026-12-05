import gc
import subprocess
import time
from pathlib import Path
from typing import List

import mlx.core as mx
import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model
from opencc import OpenCC

MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-6bit"
WORK_DIR = Path("output/_work_qwen3_couple_v3")
OUT_MP3 = Path("output/tts_compare_local_qwen3_1.7b_couple_v3.mp3")

# Natural, colloquial Taiwanese rewrite of Section 1 opening (zero Mainland idioms, no awkward particles)
TURNS = [
    (
        "wife",
        "大家早安！今天開車上班還順嗎？禮拜五了，再撐一下就週末了。阿凱，今天財經跟科技圈最大條的事，應該就是輝達的黃仁勳去美國參議院聽證會了吧？",
    ),
    (
        "husband",
        "早安！對啊，這場聽證會整整開了三個小時，氣氛非常硬。平常我們看黃仁勳在鏡頭前都很輕鬆、很有自信，但這次面對參議員一路追問，他竟然親口承認，高階 AI 晶片確實有透過客戶轉手流進中國。",
    ),
    (
        "wife",
        "真的假的？過去輝達不是一直強調他們出口管制盯得很緊嗎？這樣一講，大家馬上就會擔心，美國政府接下來會不會祭出更嚴格的限制，甚至影響到股價。",
    ),
    (
        "husband",
        "其實這就是市場最在意的地方。短線上大家當然會怕政策風險，但往深一層看，這代表美國對 AI 晶片的圍堵，已經從單純限制出貨，升級到要追查每一顆晶片最後到底跑到誰手上了。",
    ),
]


def split_full_sentences(text: str) -> List[str]:
    """Split ONLY on full sentence endings (never mid-sentence commas)."""
    import re
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?])", text) if p.strip()]
    # Merge very short fragments (<12 chars) with the next sentence so prosody stays natural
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
    return merged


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
    pause = Path("assets/short_pause.wav")

    # Use cleanly trimmed wife clip + newly recorded (already silence-trimmed) husband v2 clip
    wife_ref = WORK_DIR / "wife_ref_clean.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", "wife_voice_v2.wav", "-ss", "3.82", "-to", "13.65", "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(wife_ref)],
        check=True,
    )

    refs = {
        "wife": (
            str(wife_ref),
            cc.convert("今天早上天氣蠻舒服的耶，開車出門前，我們先來輕鬆聊一下昨天國際財經跟科技圈最熱門的新聞吧！"),
        ),
        "husband": (
            "my_voice_v2.wav",
            cc.convert("對啊，其實這件事蠻關鍵的。昨天美股跟 AI 晶片的新聞一個比一個精彩，背後牽動的不只是股價，還有整個供應鏈的佈局，我們馬上來聊聊。"),
        ),
    }

    t0 = time.time()
    print(f"[v3] Loading {MODEL_ID}...", flush=True)
    model = load_model(MODEL_ID)
    print(f"[v3] Loaded in {time.time() - t0:.1f}s", flush=True)

    wavs = []
    for idx, (role, text) in enumerate(TURNS):
        ref_wav, ref_text = refs[role]
        sents = split_full_sentences(text)
        t1 = time.time()
        parts_audio = []
        sr = 24000
        for s in sents:
            sim_s = cc.convert(s)
            gen_chunks = []
            for res in model.generate(
                text=sim_s,
                lang_code="chinese",
                ref_audio=ref_wav,
                ref_text=ref_text,
                temperature=0.60,
                top_p=0.82,
                repetition_penalty=1.05,
                max_tokens=320,
            ):
                gen_chunks.append(np.array(res.audio, dtype=np.float32))
                if hasattr(res, "sample_rate") and res.sample_rate:
                    sr = res.sample_rate
            if gen_chunks:
                parts_audio.append(np.concatenate(gen_chunks, axis=-1).squeeze())
            mx.clear_cache()
            gc.collect()

        audio = crossfade_concat(parts_audio, sr=sr, fade_ms=20)
        raw_wav = WORK_DIR / f"turn_{idx}_raw.wav"
        norm_wav = WORK_DIR / f"turn_{idx}.wav"
        sf.write(str(raw_wav), audio, sr)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(norm_wav)],
            check=True,
        )
        wavs.append(norm_wav)
        print(f"[v3] Turn {idx+1} ({role}, {len(sents)} sents) -> {len(audio)/sr:.1f}s in {time.time()-t1:.1f}s (peak={mx.get_peak_memory()/1e9:.2f}GB)", flush=True)

    concat = WORK_DIR / "concat.txt"
    entries = []
    for i, w in enumerate(wavs):
        entries.append(f"file '{w.resolve()}'")
        if i < len(wavs) - 1:
            entries.append(f"file '{pause.resolve()}'")
    concat.write_text("\n".join(entries) + "\n", encoding="utf-8")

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
