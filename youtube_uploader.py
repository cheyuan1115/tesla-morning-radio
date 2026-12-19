import argparse
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

BASE_DIR = Path(__file__).resolve().parent
CLIENT_SECRET_FILE = BASE_DIR / "youtube_client_secret.json"
TOKEN_FILE = BASE_DIR / "youtube_token.json"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def get_youtube_service():
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRET_FILE.exists():
                raise SystemExit(
                    f"找不到 {CLIENT_SECRET_FILE}！請先從 Google Cloud Console 下載 OAuth Desktop Client JSON 並存成這個檔名。"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def upload_video(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    privacy: str = "unlisted",
    thumbnail_path: Path | None = None,
    playlist_id: str = "",
) -> str:
    youtube = get_youtube_service()

    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags,
            "categoryId": "25",  # News & Politics
            "defaultLanguage": "zh-Hant",
            "defaultAudioLanguage": "zh-Hant",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    print(f"[youtube] Uploading {video_path.name} ({video_path.stat().st_size / 1024 / 1024:.1f} MB) as {privacy}...", flush=True)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"[youtube] Upload progress: {int(status.progress() * 100)}%", flush=True)

    video_id = response["id"]
    url = f"https://youtu.be/{video_id}"
    print(f"[youtube] Uploaded! {url}", flush=True)

    if thumbnail_path and thumbnail_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/png"),
            ).execute()
            print(f"[youtube] Thumbnail set: {thumbnail_path.name}", flush=True)
        except Exception as e:
            print(f"[youtube] Thumbnail upload skipped (channel may need phone verification): {e}", flush=True)

    if playlist_id:
        try:
            youtube.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            print(f"[youtube] Added to playlist: {playlist_id}", flush=True)
        except Exception as e:
            print(f"[youtube] Playlist insert skipped (re-auth with youtube scope if needed): {e}", flush=True)

    return url


def main():
    parser = argparse.ArgumentParser(description="Upload episode video to YouTube via Data API v3")
    parser.add_argument("--auth-only", action="store_true", help="Only run OAuth login and verify channel")
    parser.add_argument("--video", default="", help="Path to MP4 file")
    parser.add_argument("--title", default="", help="Video title")
    parser.add_argument("--description-file", default="", help="Path to UTF-8 text description file")
    parser.add_argument("--thumbnail", default="", help="Optional path to 16:9 PNG/JPG thumbnail")
    parser.add_argument("--tags", default="早安咖啡聊世界,國際新聞,美股,財經早報,AI,科技新聞,通勤Podcast,台灣", help="Comma-separated tags")
    parser.add_argument("--privacy", default="unlisted", choices=["private", "unlisted", "public"])
    parser.add_argument("--playlist-id", default="", help="Optional YouTube Playlist / Podcast ID to add video into")
    args = parser.parse_args()

    if args.auth_only:
        yt = get_youtube_service()
        res = yt.channels().list(part="snippet", mine=True).execute()
        items = res.get("items", [])
        if items:
            ch = items[0]["snippet"]
            print(f"[youtube] ✅ Authorized channel: {ch.get('title')} ({ch.get('customUrl', '')})", flush=True)
        else:
            print("[youtube] ✅ Authorized (no channel snippet returned)", flush=True)
        return

    if not args.video or not args.title:
        raise SystemExit("請提供 --video 與 --title（或用 --auth-only 先完成授權）")

    desc = Path(args.description_file).read_text(encoding="utf-8") if args.description_file else ""
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    thumb = Path(args.thumbnail) if args.thumbnail else None
    playlist_id = (args.playlist_id or os.getenv("YOUTUBE_PODCAST_PLAYLIST_ID", "")).strip()
    upload_video(Path(args.video), args.title, desc, tags, privacy=args.privacy, thumbnail_path=thumb, playlist_id=playlist_id)


if __name__ == "__main__":
    main()
