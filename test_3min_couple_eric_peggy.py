import gc
import re
import subprocess
import time
from pathlib import Path
from typing import List

import mlx.core as mx
import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model
from opencc import OpenCC

from tw_pronunciation import apply_tw_pronunciation

MODEL_ID = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-6bit"
WORK_DIR = Path("output/_work_test_3min_couple")
OUT_MP3 = Path("output/test_3min_eric_peggy_couple.mp3")
ASSETS_DIR = Path("assets")

WIFE_REF_WAV = Path("output/_work_qwen3_couple_v3/wife_ref_clean.wav")
WIFE_REF_TEXT = "今天早上天氣蠻舒服的耶，開車出門前，我們先來輕鬆聊一下昨天國際財經跟科技圈最熱門的新聞吧！"
HUSBAND_REF_WAV = Path("my_voice_v2.wav")
HUSBAND_REF_TEXT = "對啊，其實這件事蠻關鍵的。昨天美股跟 AI 晶片的新聞一個比一個精彩，背後牽動的不只是股價，還有整個供應鏈的佈局，我們馬上來聊聊。"

SEGMENTS = [
    [
        ("HostA", "大家好，歡迎收聽今天的國際新聞與財經對談。今天是二零二六年十二月四日，星期五，我是 Peggy。"),
        ("HostB", "哈囉大家好，我是 Eric。今天全球財經與科技頭條非常有看頭，我們直接切入兩則牽動市場資金與政策走向的大事。"),
        ("HostA", "沒錯，第一則焦點就是輝達執行長黃仁勳本週出席美國參議院銀行委員會，接受長達三小時的聽證質詢。Eric，平常大家看到的黃仁勳總是很有自信，這次在國會現場氣氛是不是完全不一樣？"),
        ("HostB", "氣氛確實非常硬。根據 CNBC 跟華爾街日報的報導，參議員一路追問高階 AI 晶片的流向，黃仁勳也在會中坦言，確實有高階晶片透過第三方客戶轉手流進中國市場。這件事之所以敏感，是因為它直接踩到美國出口管制與國安紅線。"),
        ("HostA", "對一般投資人來說，最直覺的反應就是擔心政策風險吧？如果美國政府接下來把監管從出貨端一路拉長到終端追蹤，會不會拖慢輝達跟台灣半導體供應鏈的出貨節奏？"),
        ("HostB", "短線上市場一定會重新定價這個合規成本，不過從另一個角度看，只要 AI 算力需求依然供不應求，輝達跟台積電的核心護城河並不會因為單次聽證會就動搖，真正要觀察的是美方接下來會不會出台更具體的晶片追蹤法案。"),
        ("HostA", "好，我們先休息一下，馬上接著看第二個跟大家資產息息相關的焦點：AI 運算力大躍進，為什麼突然讓華爾街開始重新審視傳統加密技術與資安板塊？"),
    ],
    [
        ("HostB", "歡迎回來。美國國家安全局最近示警，隨著 AI 算力與演算法快速演進，傳統加密協定正面臨前所未有的破解壓力。消息一出，加密貨幣市場立刻承壓，資金快速轉進黃金與資安防禦類股。"),
        ("HostA", "也就是說，當舊的加密防護開始受到挑戰，企業跟金融機構就不得不砸大錢升級後量子加密與新一代防禦系統，像是 Cloudflare、Palo Alto Networks 跟 CrowdStrike 反而成了這波資金的新避風港。"),
        ("HostB", "完全正確。這其實給了我們一個很清楚的投資視角：AI 不只是算力競賽，下一階段的龐大商機，正在往企業資安與底層防禦基礎設施移動。"),
        ("HostA", "今天的三分鐘精華對談就到這邊，感謝大家的收聽，祝大家今天一切順利，我們下一集見！"),
        ("HostB", "大家掰掰，下集見！"),
    ],
]


def split_full_sentences(text: str, min_chars: int = 24) -> List[str]:
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?])", text) if p.strip()]
    merged: List[str] = []
    buf = ""
    for p in parts:
        if buf:
            cand = buf + p
            if len(cand) < min_chars:
                buf = cand
            else:
                merged.append(cand)
                buf = ""
        elif len(p) < min_chars:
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
            out = np.concatenate([out[:-fade], out[-fade:] * (1.0 - t) + nxt[:fade] * t, nxt[fade:]])
        else:
            out = np.concatenate([out, nxt])
    return out


def main() -> None:
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.set_memory_limit(6 * 1024 * 1024 * 1024)

    cc = OpenCC("t2s")
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    wife_ref_text = cc.convert(WIFE_REF_TEXT)
    husband_ref_text = cc.convert(HUSBAND_REF_TEXT)

    t0 = time.time()
    print(f"[couple-3m] Loading {MODEL_ID}...", flush=True)
    model = load_model(MODEL_ID)
    print(f"[couple-3m] Loaded in {time.time() - t0:.1f}s", flush=True)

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
    idx = 0
    total = sum(len(s) for s in SEGMENTS)

    for seg_i, seg in enumerate(SEGMENTS):
        if seg_i > 0:
            concat_entries.append(stings["transition_chime.wav"])
        for speaker, text in seg:
            idx += 1
            ref_wav = str(WIFE_REF_WAV if speaker == "HostA" else HUSBAND_REF_WAV)
            ref_text = wife_ref_text if speaker == "HostA" else husband_ref_text
            temp = 0.60 if speaker == "HostA" else 0.75
            top_p = 0.82 if speaker == "HostA" else 0.90

            sents = split_full_sentences(text, min_chars=24)
            parts_audio = []
            sr = 24000
            t1 = time.time()
            for s in sents:
                fixed = cc.convert(apply_tw_pronunciation(s))
                chunks = []
                for res in model.generate(
                    text=fixed,
                    lang_code="chinese",
                    ref_audio=ref_wav,
                    ref_text=ref_text,
                    temperature=temp,
                    top_p=top_p,
                    repetition_penalty=1.05,
                    max_tokens=360,
                ):
                    chunks.append(np.array(res.audio, dtype=np.float32))
                    if hasattr(res, "sample_rate") and res.sample_rate:
                        sr = res.sample_rate
                if chunks:
                    parts_audio.append(np.concatenate(chunks, axis=-1).squeeze())
                mx.clear_cache()
                gc.collect()

            audio = crossfade_concat(parts_audio, sr=sr, fade_ms=20)
            raw_wav = WORK_DIR / f"turn_{idx:02d}_raw.wav"
            norm_wav = WORK_DIR / f"turn_{idx:02d}.wav"
            sf.write(str(raw_wav), audio, sr)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-ar", "24000", "-ac", "1", "-acodec", "pcm_s16le", str(norm_wav)],
                check=True,
            )
            raw_wav.unlink(missing_ok=True)
            print(f"[couple-3m] [{idx}/{total}] {speaker} -> {len(audio)/sr:.1f}s in {time.time()-t1:.1f}s", flush=True)
            concat_entries.append(norm_wav)
            concat_entries.append(stings["short_pause.wav"])

    concat_entries.append(stings["outro_sting.wav"])
    concat_file = WORK_DIR / "concat.txt"
    concat_file.write_text("\n".join(f"file '{p.resolve()}'" for p in concat_entries) + "\n", encoding="utf-8")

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
    print(f"✅ DONE: {OUT_MP3} ({OUT_MP3.stat().st_size / (1024*1024):.2f} MB)")


if __name__ == "__main__":
    main()
