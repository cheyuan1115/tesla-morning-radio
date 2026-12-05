import argparse
import os
import subprocess
import time
from pathlib import Path

from fish_audio_sdk import Session, TTSRequest

from config import OUTPUT_DIR

DEFAULT_GEN_TEXT = (
    "大家早安！歡迎收聽早安國際財經科技。昨天美股表現相當精采，"
    "NVIDIA 跟 TSMC 台積電在 AI 伺服器供應鏈上依然是市場焦點，"
    "至於聯準會 Fed 接下來的利率動向，也是投資人緊盯的關鍵指標。祝你今天開車順利！"
)


def clean_audio_for_training(input_path: Path, out_wav: Path) -> Path:
    """Convert iPhone m4a/mp3/wav to clean 44.1kHz mono WAV with gentle high-pass rumble removal."""
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(input_path),
            "-af", "highpass=f=80",
            "-ar", "44100",
            "-ac", "1",
            "-acodec", "pcm_s16le",
            str(out_wav),
        ],
        check=True,
    )
    return out_wav


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a private Fish Audio voice model and test with S1")
    parser.add_argument("audio_file", help="Path to clean 30-90s iPhone recording (.m4a/.wav/.mp3)")
    parser.add_argument("--title", default="My Custom Radio Voice", help="Model name on Fish Audio")
    parser.add_argument("--text", default=DEFAULT_GEN_TEXT, help="Test text to synthesize")
    parser.add_argument("--out", default=str(OUTPUT_DIR / "fish_trained_test.mp3"), help="Output MP3 path")
    parser.add_argument("--api-key", default=os.environ.get("FISH_API_KEY", ""), help="Fish Audio API key")
    args = parser.parse_args()

    if not args.api_key:
        raise RuntimeError("Missing FISH_API_KEY")

    src = Path(args.audio_file).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"找不到錄音檔：{src}")

    clean_wav = OUTPUT_DIR / "_fish_train_clean.wav"
    print(f"[1/3] 清理並轉換錄音檔: {src.name}")
    clean_audio_for_training(src, clean_wav)

    session = Session(args.api_key)
    print(f"[2/3] 上傳至 Fish Audio 建立私人專屬聲音模型「{args.title}」（含自動降噪）...")
    model = session.create_model(
        visibility="private",
        type="tts",
        title=args.title,
        voices=[clean_wav.read_bytes()],
        enhance_audio_quality=True,
    )
    print(f"      ✅ 模型建立成功！Model ID: {model.id} (state={model.state})")

    # Wait briefly if model is still indexing
    for _ in range(15):
        info = session.get_model(model.id)
        if getattr(info, "state", "trained") == "trained":
            break
        print(f"      模型訓練中 (state={info.state})，稍候 3 秒...")
        time.sleep(3)

    out_path = Path(args.out)
    print(f"[3/3] 使用專屬模型 ({model.id}) + S1 引擎合成試聽檔...")
    req = TTSRequest(
        text=args.text,
        reference_id=model.id,
        format="mp3",
        mp3_bitrate=128,
    )
    with open(out_path, "wb") as f:
        for chunk in session.tts(req, backend="s1"):
            f.write(chunk)

    print(f"\n✅ 完成！\nModel ID : {model.id}\n試聽音檔 : {out_path} ({out_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
