import argparse
import datetime
import json
import shutil
from pathlib import Path
from typing import Dict

from audio_generator import generate_episode_audio
from config import OUTPUT_DIR
from news_fetcher import fetch_all_news, fetch_us_market_status, format_news_digest
from rss_builder import build_rss_feed
from script_generator import (
    generate_full_episode_script,
    generate_special_episode_script,
    generate_topic_suggestions,
)

TAIPEI_TZ = datetime.timezone(datetime.timedelta(hours=8))


def save_readable_script(script_data: Dict, md_path: Path) -> None:
    lines = [
        f"# {script_data['date']} {script_data['episode_title']}",
        "",
        f"> {script_data.get('episode_summary', '')}",
        "",
        f"- 模式：`{script_data['mode']}`",
        f"- 總字數：{script_data['total_chars']} 字",
        "",
    ]
    for seg in script_data["segments"]:
        lines.append(f"## {seg['title']}")
        lines.append("")
        for turn in seg["dialogue"]:
            lines.append(f"**{turn['speaker']}**: {turn['text']}")
            lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Tesla Morning Radio - Daily AI Podcast Generator")
    parser.add_argument(
        "--mode",
        choices=["preview", "full"],
        default="full",
        help="preview (~5-6 min quick test) or full (~30 min daily broadcast)",
    )
    parser.add_argument(
        "--date",
        default=datetime.datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d"),
        help="Episode date in YYYY-MM-DD (default: today in Taipei time)",
    )
    parser.add_argument(
        "--keep-work",
        action="store_true",
        help="Keep intermediate WAV chunk files",
    )
    parser.add_argument(
        "--reuse-script",
        action="store_true",
        help="Reuse existing script JSON for this date/mode if present",
    )
    parser.add_argument(
        "--topic",
        default="",
        help="Optional special episode topic (skips daily news and creates a deep-dive episode)",
    )
    parser.add_argument(
        "--minutes",
        type=int,
        default=20,
        help="Target duration in minutes for --topic special episodes (default: 20)",
    )
    args = parser.parse_args()

    now_taipei = datetime.datetime.now(TAIPEI_TZ)
    is_special = bool(args.topic.strip())
    if is_special:
        base_name = f"{args.date}_special_{now_taipei.strftime('%H%M')}"
    else:
        suffix = "_preview" if args.mode == "preview" else ""
        base_name = f"{args.date}{suffix}"

    script_json_path = OUTPUT_DIR / f"{base_name}_script.json"
    script_md_path = OUTPUT_DIR / f"{base_name}_script.md"
    mp3_path = OUTPUT_DIR / f"{base_name}.mp3"
    meta_path = OUTPUT_DIR / f"{base_name}_meta.json"
    work_dir = OUTPUT_DIR / f"_work_{base_name}"

    print(f"=== Tesla Morning Radio ({args.date}, {'special: ' + args.topic if is_special else 'mode=' + args.mode}) ===")

    if args.reuse_script and script_json_path.exists():
        print(f"[script] Reusing existing script: {script_json_path}")
        script_data = json.loads(script_json_path.read_text(encoding="utf-8"))
    else:
        dt_obj = datetime.date.fromisoformat(args.date)
        weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
        date_label = f"{args.date}（{weekdays[dt_obj.weekday()]}）"

        if is_special:
            script_data = generate_special_episode_script(
                topic=args.topic.strip(),
                date_str=date_label,
                minutes=max(8, min(40, args.minutes)),
            )
        else:
            # 1. Fetch News & Verified US Market Open/Holiday Status
            news_by_cat = fetch_all_news()
            market_status = fetch_us_market_status()
            digest = format_news_digest(news_by_cat, market_status=market_status)
            # 2. Generate Daily News Script
            script_data = generate_full_episode_script(digest, date_label, mode=args.mode)
            # 2b. Refresh timely special-episode suggestions for the Web Console
            try:
                suggestions = generate_topic_suggestions(digest, date_label)
                (OUTPUT_DIR / "suggestions.json").write_text(
                    json.dumps({"updated_at": args.date, "items": suggestions}, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception as e:
                print(f"[warn] Could not refresh suggestions.json: {e}")

        script_data["date"] = args.date
        script_json_path.write_text(json.dumps(script_data, ensure_ascii=False, indent=2), encoding="utf-8")
        save_readable_script(script_data, script_md_path)
        print(f"[script] Saved transcript to {script_md_path}")

    # 3. Synthesize Audio
    duration_sec = generate_episode_audio(script_data, mp3_path, work_dir)

    if not args.keep_work and work_dir.exists():
        shutil.rmtree(work_dir)

    # 4. Save Episode Metadata & Update RSS Feed
    now_iso = datetime.datetime.now(TAIPEI_TZ).isoformat()
    meta = {
        "date": args.date,
        "mode": args.mode,
        "guid": f"tesla-morning-radio-{base_name}",
        "episode_title": script_data["episode_title"],
        "episode_summary": script_data["episode_summary"],
        "mp3_filename": mp3_path.name,
        "duration_seconds": duration_sec,
        "total_chars": script_data["total_chars"],
        "published_iso": now_iso,
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    feed_path = build_rss_feed(OUTPUT_DIR)

    mins, secs = divmod(int(duration_sec), 60)
    print("\n=== ALL DONE ===")
    print(f"Title    : {script_data['episode_title']}")
    print(f"Duration : {mins}m {secs:02d}s ({script_data['total_chars']} chars)")
    print(f"Audio    : {mp3_path}")
    print(f"Script   : {script_md_path}")
    print(f"RSS Feed : {feed_path}")


if __name__ == "__main__":
    main()
