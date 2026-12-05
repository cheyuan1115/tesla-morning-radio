import argparse
import subprocess
from pathlib import Path

from f5_tts_mlx.generate import generate
from google import genai
from google.genai import types

from config import GEMINI_API_KEY, OUTPUT_DIR, SCRIPT_MODEL

DEFAULT_TEST_TEXT = (
    "大家早安！歡迎收聽今天的早安國際財經科技，我是用你的聲音合成的測試主播。"
    "昨天美股表現相當精采，NVIDIA 跟 TSMC 台積電在 AI 伺服器供應鏈上依然是市場焦點，"
    "至於聯準會 Fed 接下來的利率動向，也是投資人緊盯的關鍵指標。祝你今天開車順利！"
)


def prepare_ref_audio(input_path: Path, out_wav: Path, max_seconds: int = 12) -> Path:
    """Convert any audio (m4a/mp3/wav) to 24kHz mono WAV, trimmed to ~10-12s for F5-TTS."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(input_path),
            "-t", str(max_seconds),
            "-ar", "24000",
            "-ac", "1",
            "-acodec", "pcm_s16le",
            str(out_wav),
        ],
        check=True,
    )
    return out_wav


def transcribe_ref_audio(wav_path: Path) -> str:
    """Use Gemini to accurately transcribe the reference clip (required by F5-TTS)."""
    client = genai.Client(api_key=GEMINI_API_KEY)
    audio_bytes = wav_path.read_bytes()
    resp = client.models.generate_content(
        model=SCRIPT_MODEL,
        contents=[
            "請精準逐字轉錄這段台灣中文語音（保留標點符號與英文專有名詞，不要加任何額外說明）：",
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
        ],
        config=types.GenerateContentConfig(temperature=0.0),
    )
    return resp.text.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Test local zero-shot voice cloning with F5-TTS MLX")
    parser.add_argument("ref_audio", help="Path to your voice recording (.m4a, .mp3, .wav)")
    parser.add_argument("--ref-text", default="", help="Optional exact transcript of ref_audio (auto-transcribed if omitted)")
    parser.add_argument("--text", default=DEFAULT_TEST_TEXT, help="Text to synthesize in your cloned voice")
    parser.add_argument("--out", default=str(OUTPUT_DIR / "my_voice_test.mp3"), help="Output MP3 path")
    args = parser.parse_args()

    ref_in = Path(args.ref_audio).expanduser().resolve()
    if not ref_in.exists():
        raise FileNotFoundError(f"找不到錄音檔：{ref_in}")

    ref_wav = OUTPUT_DIR / "_ref_voice_24k.wav"
    raw_out_wav = OUTPUT_DIR / "_my_voice_raw.wav"
    final_mp3 = Path(args.out)

    print(f"[1/4] 轉換參考音檔為 24kHz WAV（取前 12 秒）: {ref_in.name}")
    prepare_ref_audio(ref_in, ref_wav, max_seconds=12)

    if args.ref_text:
        ref_text = args.ref_text.strip()
    else:
        print("[2/4] 使用 Gemini 自動辨識參考音檔逐字稿...")
        ref_text = transcribe_ref_audio(ref_wav)
    print(f"      參考逐字稿：{ref_text}")

    print("[3/4] 正在 Apple M4 本機用 F5-TTS MLX 複製你的聲音並合成測試片段...")
    print("      （首次執行會自動下載約 1.2GB 模型權重，請稍候）")
    generate(
        generation_text=args.text,
        ref_audio_path=str(ref_wav),
        ref_audio_text=ref_text,
        output_path=str(raw_out_wav),
        estimate_duration=True,
        steps=16,
        method="euler",
        speed=1.0,
    )

    print(f"[4/4] 轉檔並標準化音量 -> {final_mp3}")
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(raw_out_wav),
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100",
            "-b:a", "128k",
            str(final_mp3),
        ],
        check=True,
    )
    print(f"\n✅ 完成！請試聽：{final_mp3}")


if __name__ == "__main__":
    main()
