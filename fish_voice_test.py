import argparse
import os
from pathlib import Path

from fish_audio_sdk import ReferenceAudio, Session, TTSRequest

from config import BASE_DIR, OUTPUT_DIR

DEFAULT_REF_TEXT = (
    "哈囉大家好，今天早上天氣不錯，開車出門前我們來快速看一下美股 NVIDIA "
    "跟台積電的最新動態，順便聊聊聯準會接下來會不會降息。"
)

DEFAULT_GEN_TEXT = (
    "大家早安！歡迎收聽今天的早安國際財經科技，這是用 Fish Audio 複製你的聲音合成的測試播報。"
    "昨天美股表現相當精采，NVIDIA 跟 TSMC 台積電在 AI 伺服器供應鏈上依然是市場焦點，"
    "至於聯準會 Fed 接下來的利率動向，也是投資人緊盯的關鍵指標。祝你今天開車順利！"
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Test Fish Audio zero-shot voice cloning")
    parser.add_argument("--api-key", default=os.environ.get("FISH_API_KEY", ""), help="Fish Audio API key")
    parser.add_argument("--ref-audio", default=str(BASE_DIR / "my_voice.wav"), help="Reference WAV/MP3 path")
    parser.add_argument("--ref-text", default=DEFAULT_REF_TEXT, help="Transcript of reference audio")
    parser.add_argument("--text", default=DEFAULT_GEN_TEXT, help="Text to synthesize")
    parser.add_argument("--out", default=str(OUTPUT_DIR / "my_voice_fish_test.mp3"), help="Output MP3 path")
    args = parser.parse_args()

    if not args.api_key:
        raise RuntimeError("請提供 FISH_API_KEY（環境變數或 --api-key）")

    ref_path = Path(args.ref_audio)
    if not ref_path.exists():
        raise FileNotFoundError(f"找不到錄音檔：{ref_path}")

    session = Session(args.api_key)
    out_path = Path(args.out)

    print(f"[fish] Cloning voice from {ref_path.name} and synthesizing test clip...")
    req = TTSRequest(
        text=args.text,
        references=[
            ReferenceAudio(
                audio=ref_path.read_bytes(),
                text=args.ref_text,
            )
        ],
        format="mp3",
        mp3_bitrate=128,
    )

    with open(out_path, "wb") as f:
        for chunk in session.tts(req):
            f.write(chunk)

    print(f"✅ 完成！請試聽：{out_path} ({out_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
