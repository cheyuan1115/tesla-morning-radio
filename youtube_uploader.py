import argparse
import json
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)

CLIENT_SECRET_FILE = BASE_DIR / "youtube_client_secret.json"
TOKEN_FILE = BASE_DIR / "youtube_token.json"

BASIC_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]

FULL_SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def get_youtube_service(force_reauth: bool = False, full_scopes: bool = False):
    """Build an authorized YouTube Data API v3 client.

    By default, respects the scopes already saved in TOKEN_FILE so unattended
    05:00 scheduled runs never stall on an interactive OAuth browser prompt.
    Pass force_reauth=True, full_scopes=True once to upgrade to full management
    scopes (playlists, snippet updates, engagement comments).
    """
    creds = None
    target_scopes = FULL_SCOPES if full_scopes else BASIC_SCOPES

    if TOKEN_FILE.exists() and not force_reauth:
        try:
            saved = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            saved_scopes = saved.get("scopes") or target_scopes
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), saved_scopes)
        except Exception:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), target_scopes)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token and not force_reauth:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRET_FILE.exists():
                raise SystemExit(
                    f"找不到 {CLIENT_SECRET_FILE}！請先從 Google Cloud Console 下載 OAuth Desktop Client JSON 並存成這個檔名。"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_FILE), target_scopes)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def post_top_comment(youtube, video_id: str, text: str) -> bool:
    if not text.strip():
        return False
    try:
        youtube.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {"snippet": {"textOriginal": text.strip()}},
                }
            },
        ).execute()
        print(f"[youtube] Posted engagement comment on {video_id}", flush=True)
        return True
    except Exception as e:
        print(f"[youtube] Comment skipped (needs full youtube.force-ssl scope): {e}", flush=True)
        return False


def add_to_playlist(youtube, playlist_id: str, video_id: str) -> bool:
    if not playlist_id:
        return False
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
        print(f"[youtube] Added {video_id} to playlist {playlist_id}", flush=True)
        return True
    except Exception as e:
        print(f"[youtube] Playlist insert skipped (needs full youtube scope): {e}", flush=True)
        return False


def update_existing_video(
    video_id: str,
    title: str = "",
    description: str = "",
    tags: list[str] | None = None,
    thumbnail_path: Path | None = None,
    playlist_id: str = "",
    comment_text: str = "",
) -> None:
    youtube = get_youtube_service()
    if title or description or tags:
        cur = youtube.videos().list(part="snippet", id=video_id).execute().get("items", [])
        if not cur:
            raise SystemExit(f"找不到影片 ID: {video_id}")
        sn = cur[0]["snippet"]
        body = {
            "id": video_id,
            "snippet": {
                "title": (title or sn.get("title", ""))[:100],
                "description": (description if description else sn.get("description", ""))[:5000],
                "tags": tags if tags else sn.get("tags", []),
                "categoryId": sn.get("categoryId", "25"),
                "defaultLanguage": "zh-Hant",
                "defaultAudioLanguage": "zh-Hant",
            },
        }
        youtube.videos().update(part="snippet", body=body).execute()
        print(f"[youtube] Updated metadata for {video_id}", flush=True)

    if thumbnail_path and thumbnail_path.exists():
        youtube.thumbnails().set(
            videoId=video_id,
            media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/png"),
        ).execute()
        print(f"[youtube] Updated thumbnail for {video_id}: {thumbnail_path.name}", flush=True)

    if playlist_id:
        add_to_playlist(youtube, playlist_id, video_id)
    if comment_text:
        post_top_comment(youtube, video_id, comment_text)


def upload_video(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    privacy: str = "unlisted",
    thumbnail_path: Path | None = None,
    playlist_id: str = "",
    comment_text: str = "",
    publish_at: str = "",
) -> str:
    youtube = get_youtube_service()

    status_body = {
        "privacyStatus": "private" if publish_at else privacy,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at:
        status_body["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags,
            "categoryId": "25",  # News & Politics
            "defaultLanguage": "zh-Hant",
            "defaultAudioLanguage": "zh-Hant",
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    mode_desc = f"scheduled ({publish_at})" if publish_at else privacy
    print(f"[youtube] Uploading {video_path.name} ({video_path.stat().st_size / 1024 / 1024:.1f} MB) as {mode_desc}...", flush=True)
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
        add_to_playlist(youtube, playlist_id, video_id)
    if comment_text:
        post_top_comment(youtube, video_id, comment_text)

    return url


def main():
    parser = argparse.ArgumentParser(description="Upload & manage YouTube videos via Data API v3")
    parser.add_argument("--auth-only", action="store_true", help="Only verify OAuth login and channel")
    parser.add_argument("--reauth-full", action="store_true", help="Re-authorize with full YouTube management scopes (playlists, edits, comments)")
    parser.add_argument("--update-video-id", default="", help="Update metadata/thumbnail/playlist/comment on an existing video ID")
    parser.add_argument("--video", default="", help="Path to MP4 file")
    parser.add_argument("--title", default="", help="Video title")
    parser.add_argument("--description-file", default="", help="Path to UTF-8 text description file")
    parser.add_argument("--thumbnail", default="", help="Optional path to 16:9 PNG/JPG thumbnail")
    parser.add_argument("--tags", default="早安咖啡聊世界,國際新聞,美股,財經早報,AI,科技新聞,通勤Podcast,台灣", help="Comma-separated tags")
    parser.add_argument("--privacy", default="unlisted", choices=["private", "unlisted", "public"])
    parser.add_argument("--publish-at", default="", help="Optional ISO-8601 scheduled publish timestamp (e.g. 2026-12-23T12:00:00+08:00)")
    parser.add_argument("--playlist-id", default="", help="Optional YouTube Playlist / Podcast ID to add video into")
    parser.add_argument("--no-playlist", action="store_true", help="Do not add video to default YOUTUBE_PODCAST_PLAYLIST_ID (use for Shorts)")
    parser.add_argument("--comment-file", default="", help="Optional UTF-8 text file to post as a top-level engagement comment")
    args = parser.parse_args()

    if args.reauth_full or args.auth_only:
        yt = get_youtube_service(force_reauth=args.reauth_full, full_scopes=args.reauth_full)
        res = yt.channels().list(part="snippet", mine=True).execute()
        items = res.get("items", [])
        if items:
            ch = items[0]["snippet"]
            print(f"[youtube] ✅ Authorized channel: {ch.get('title')} ({ch.get('customUrl', '')})", flush=True)
        else:
            print("[youtube] ✅ Authorized (no channel snippet returned)", flush=True)
        return

    desc = Path(args.description_file).read_text(encoding="utf-8") if args.description_file else ""
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    thumb = Path(args.thumbnail) if args.thumbnail else None
    comment_text = Path(args.comment_file).read_text(encoding="utf-8") if args.comment_file else ""
    playlist_id = "" if args.no_playlist else (args.playlist_id or os.getenv("YOUTUBE_PODCAST_PLAYLIST_ID", "")).strip()

    if args.update_video_id:
        update_existing_video(
            args.update_video_id,
            title=args.title,
            description=desc,
            tags=tags if args.tags else None,
            thumbnail_path=thumb,
            playlist_id=playlist_id,
            comment_text=comment_text,
        )
        return

    if not args.video or not args.title:
        raise SystemExit("請提供 --video 與 --title（或用 --auth-only / --reauth-full 完成授權）")

    upload_video(
        Path(args.video),
        args.title,
        desc,
        tags,
        privacy=args.privacy,
        thumbnail_path=thumb,
        playlist_id=playlist_id,
        comment_text=comment_text,
        publish_at=args.publish_at.strip(),
    )


if __name__ == "__main__":
    main()
