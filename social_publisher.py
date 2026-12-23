"""Free automated multi-platform social publisher for 早安咖啡聊世界.

Publishes today's daily outputs automatically via official free Meta Graph APIs:
1. Facebook Page Reels  (direct binary upload via rupload.facebook.com — zero hosting cost)
2. Instagram Reels      (hosted via free GitHub Pages latest_short.mp4 -> IG Graph API)
3. Threads Text Digest  (6-story daily summary via Threads Graph API + auto 60-day token refresh)

Every platform runs independently inside try/except so a missing token or transient
network error NEVER blocks Spotify or YouTube daily publishing.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(ENV_PATH, override=False)

GRAPH_VER = "v22.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VER}"
THREADS_BASE = "https://graph.threads.net/v1.0"


def _http_json(
    url: str,
    method: str = "GET",
    data: Optional[Dict[str, str]] = None,
    headers: Optional[Dict[str, str]] = None,
    raw_body: Optional[bytes] = None,
    timeout: int = 60,
) -> Dict:
    hdrs = {"User-Agent": "TeslaMorningRadioPublisher/1.0"}
    if headers:
        hdrs.update(headers)
    body = raw_body
    if data is not None and body is None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            txt = resp.read().decode("utf-8", errors="replace")
            return json.loads(txt) if txt.strip() else {}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} {url}: {err_body[:400]}") from e


def _update_env_value(key: str, value: str) -> None:
    """Safely update or append a key=value pair in local .env without touching other keys."""
    if not ENV_PATH.exists():
        ENV_PATH.write_text(f"{key}={value}\n", encoding="utf-8")
        return
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    found = False
    new_lines = []
    for ln in lines:
        if ln.startswith(f"{key}="):
            new_lines.append(f"{key}={value}")
            found = True
        else:
            new_lines.append(ln)
    if not found:
        new_lines.append(f"{key}={value}")
    ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def exchange_and_save_meta_tokens(app_id: str, app_secret: str, short_user_token: str) -> Dict:
    """Exchange a short-lived User Token -> Long-lived User Token -> Never-expiring Page Token + IG User ID."""
    q = urllib.parse.urlencode({
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": short_user_token,
    })
    ll = _http_json(f"{GRAPH_BASE}/oauth/access_token?{q}")
    long_user_token = ll["access_token"]

    # Fetch Pages managed by this user -> Page Access Token derived from a long-lived user token NEVER expires!
    acct_q = urllib.parse.urlencode({
        "fields": "id,name,access_token,instagram_business_account{id,username}",
        "access_token": long_user_token,
    })
    pages = _http_json(f"{GRAPH_BASE}/me/accounts?{acct_q}").get("data", [])
    if not pages:
        raise RuntimeError("No Facebook Pages returned by /me/accounts — check pages_show_list permission.")

    chosen = pages[0]
    for p in pages:
        if "早安咖啡" in (p.get("name") or "") or p.get("instagram_business_account"):
            chosen = p
            break

    page_id = chosen["id"]
    page_token = chosen["access_token"]
    ig_acct = chosen.get("instagram_business_account") or {}
    ig_user_id = ig_acct.get("id", "")

    _update_env_value("META_APP_ID", app_id)
    _update_env_value("META_APP_SECRET", app_secret)
    _update_env_value("META_FB_PAGE_ID", page_id)
    _update_env_value("META_FB_PAGE_TOKEN", page_token)
    if ig_user_id:
        _update_env_value("META_IG_USER_ID", ig_user_id)

    return {
        "page_id": page_id,
        "page_name": chosen.get("name", ""),
        "ig_user_id": ig_user_id,
        "ig_username": ig_acct.get("username", ""),
    }


def host_short_on_gh_pages(mp4_path: Path) -> str:
    """Upload/overwrite a single rolling latest_short.mp4 on free GitHub Pages for IG Graph API pull."""
    base_url = os.getenv("PODCAST_BASE_URL", "https://cheyuan1115.github.io/tesla-morning-radio").rstrip("/")
    with tempfile.TemporaryDirectory(prefix="gh_short_host_") as tmp:
        wt = Path(tmp) / "gh-pages"
        subprocess.run(["git", "fetch", "origin", "gh-pages", "--depth=1"], cwd=str(BASE_DIR), check=True)
        subprocess.run(["git", "worktree", "add", "--detach", str(wt), "origin/gh-pages"], cwd=str(BASE_DIR), check=True)
        try:
            shutil.copy2(mp4_path, wt / "latest_short.mp4")
            subprocess.run(["git", "add", "latest_short.mp4"], cwd=str(wt), check=True)
            st = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(wt), text=True).strip()
            if st:
                subprocess.run(["git", "commit", "-m", f"Stage latest_short.mp4 ({mp4_path.name}) for Reels"], cwd=str(wt), check=True)
                subprocess.run(["git", "push", "origin", "HEAD:gh-pages"], cwd=str(wt), check=True)
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(BASE_DIR), check=False)

    ver = int(time.time())
    url = f"{base_url}/latest_short.mp4?v={ver}"
    # Wait up to 90s for GitHub Pages CDN to serve the fresh MP4 with HTTP 200
    expected_size = mp4_path.stat().st_size
    for _ in range(18):
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "ReelsCheck/1.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                cl = int(r.headers.get("Content-Length", "0"))
                if r.status == 200 and cl == expected_size:
                    return url
        except Exception:
            pass
        time.sleep(5)
    return url


def publish_facebook_reel(mp4_path: Path, caption: str) -> Optional[str]:
    """Publish a 9:16 Reel to the Facebook Page via direct binary upload (3-step Reels API)."""
    page_id = os.getenv("META_FB_PAGE_ID", "").strip()
    page_token = os.getenv("META_FB_PAGE_TOKEN", "").strip()
    if not page_id or not page_token:
        print("[social-fb] Skipped (META_FB_PAGE_ID / META_FB_PAGE_TOKEN not configured).", flush=True)
        return None

    # Step 1: Initialize upload session
    init_res = _http_json(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        method="POST",
        data={"upload_phase": "start", "access_token": page_token},
    )
    video_id = init_res["video_id"]
    upload_url = init_res["upload_url"]

    # Step 2: Upload MP4 bytes directly to rupload.facebook.com
    video_bytes = mp4_path.read_bytes()
    _http_json(
        upload_url,
        method="POST",
        raw_body=video_bytes,
        headers={
            "Authorization": f"OAuth {page_token}",
            "offset": "0",
            "file_size": str(len(video_bytes)),
            "Content-Type": "application/octet-stream",
        },
        timeout=180,
    )

    # Step 3: Finish & publish Reel immediately
    fin_res = _http_json(
        f"{GRAPH_BASE}/{page_id}/video_reels",
        method="POST",
        data={
            "access_token": page_token,
            "video_id": video_id,
            "upload_phase": "finish",
            "video_state": "PUBLISHED",
            "description": caption[:2200],
        },
    )
    print(f"[social-fb] ✅ Published Facebook Reel: video_id={video_id} ({fin_res.get('success', True)})", flush=True)
    return video_id


def publish_instagram_reel(mp4_path: Path, caption: str) -> Optional[str]:
    """Publish a 9:16 Reel to the linked Instagram Business Account via direct resumable upload (zero external hosting!)."""
    ig_user_id = os.getenv("META_IG_USER_ID", "").strip()
    page_token = os.getenv("META_FB_PAGE_TOKEN", "").strip()
    if not ig_user_id or not page_token:
        print("[social-ig] Skipped (META_IG_USER_ID / META_FB_PAGE_TOKEN not configured).", flush=True)
        return None

    # Step 1: Create resumable Reels media container
    c_res = _http_json(
        f"{GRAPH_BASE}/{ig_user_id}/media",
        method="POST",
        data={
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": caption[:2200],
            "share_to_feed": "true",
            "access_token": page_token,
        },
    )
    creation_id = c_res["id"]
    upload_uri = c_res.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{GRAPH_VER}/{creation_id}"

    # Step 2: Upload MP4 bytes directly to Meta's rupload endpoint
    video_bytes = mp4_path.read_bytes()
    _http_json(
        upload_uri,
        method="POST",
        raw_body=video_bytes,
        headers={
            "Authorization": f"OAuth {page_token}",
            "offset": "0",
            "file_size": str(len(video_bytes)),
            "Content-Type": "application/octet-stream",
        },
        timeout=180,
    )

    # Step 3: Poll processing status (up to 3 minutes)
    for _ in range(36):
        q = urllib.parse.urlencode({"fields": "status_code,status", "access_token": page_token})
        st = _http_json(f"{GRAPH_BASE}/{creation_id}?{q}")
        code = st.get("status_code", "")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"IG Reel container failed: {st}")
        time.sleep(5)

    # Step 4: Publish container
    p_res = _http_json(
        f"{GRAPH_BASE}/{ig_user_id}/media_publish",
        method="POST",
        data={"creation_id": creation_id, "access_token": page_token},
    )
    media_id = p_res.get("id", "")
    print(f"[social-ig] ✅ Published Instagram Reel: media_id={media_id}", flush=True)
    return media_id


def refresh_threads_token_if_needed(token: str) -> str:
    """Refresh Threads 60-day long-lived token safely so automated posting never expires."""
    try:
        q = urllib.parse.urlencode({"grant_type": "th_refresh_token", "access_token": token})
        res = _http_json(f"{THREADS_BASE}/refresh_access_token?{q}")
        new_tok = res.get("access_token")
        if new_tok and new_tok != token:
            _update_env_value("THREADS_ACCESS_TOKEN", new_tok)
            return new_tok
    except Exception:
        pass
    return token


def publish_threads_post(text: str) -> Optional[str]:
    """Publish daily 6-story digest text post to Threads via official free Threads API."""
    th_user_id = os.getenv("THREADS_USER_ID", "").strip()
    th_token = os.getenv("THREADS_ACCESS_TOKEN", "").strip()
    if not th_user_id or not th_token:
        print("[social-threads] Skipped (THREADS_USER_ID / THREADS_ACCESS_TOKEN not configured).", flush=True)
        return None

    th_token = refresh_threads_token_if_needed(th_token)
    clean_text = text.strip()[:500]  # Threads hard limit is 500 chars

    c_res = _http_json(
        f"{THREADS_BASE}/{th_user_id}/threads",
        method="POST",
        data={"media_type": "TEXT", "text": clean_text, "access_token": th_token},
    )
    creation_id = c_res["id"]
    time.sleep(3)
    p_res = _http_json(
        f"{THREADS_BASE}/{th_user_id}/threads_publish",
        method="POST",
        data={"creation_id": creation_id, "access_token": th_token},
    )
    post_id = p_res.get("id", "")
    print(f"[social-threads] ✅ Published Threads post: id={post_id}", flush=True)
    return post_id


def publish_all(
    mp4_path: Optional[Path],
    reels_caption: str,
    threads_text: str,
    only: str = "",
) -> Dict[str, Optional[str]]:
    """Run all configured social publishers safely with independent error isolation."""
    results: Dict[str, Optional[str]] = {"facebook_reel": None, "instagram_reel": None, "threads": None}
    targets = {t.strip().lower() for t in only.split(",") if t.strip()} if only else {"fb", "ig", "threads"}

    if mp4_path and mp4_path.exists():
        if "fb" in targets and os.getenv("META_FB_PAGE_ID") and os.getenv("META_FB_PAGE_TOKEN"):
            try:
                results["facebook_reel"] = publish_facebook_reel(mp4_path, reels_caption)
            except Exception as e:
                print(f"[social-fb] ⚠️ Failed (non-fatal): {e}", flush=True)

        if "ig" in targets and os.getenv("META_IG_USER_ID") and os.getenv("META_FB_PAGE_TOKEN"):
            try:
                results["instagram_reel"] = publish_instagram_reel(mp4_path, reels_caption)
            except Exception as e:
                print(f"[social-ig] ⚠️ Failed (non-fatal): {e}", flush=True)

    if "threads" in targets and threads_text.strip() and os.getenv("THREADS_USER_ID") and os.getenv("THREADS_ACCESS_TOKEN"):
        try:
            results["threads"] = publish_threads_post(threads_text)
        except Exception as e:
            print(f"[social-threads] ⚠️ Failed (non-fatal): {e}", flush=True)

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Free Meta Graph API publisher (FB Reels, IG Reels, Threads)")
    parser.add_argument("--exchange-meta", nargs=3, metavar=("APP_ID", "APP_SECRET", "SHORT_USER_TOKEN"), help="Exchange short user token into never-expiring Page Token + IG User ID and save to .env")
    parser.add_argument("--video", default="", help="Path to 9:16 MP4 Short/Reel")
    parser.add_argument("--reels-caption-file", default="", help="UTF-8 caption file for FB/IG Reels")
    parser.add_argument("--threads-file", default="", help="UTF-8 text file for Threads post")
    parser.add_argument("--only", default="", help="Optional comma-separated subset: fb,ig,threads")
    args = parser.parse_args()

    if args.exchange_meta:
        info = exchange_and_save_meta_tokens(*args.exchange_meta)
        print("[social] ✅ Saved never-expiring Meta credentials to .env:", json.dumps(info, ensure_ascii=False), flush=True)
        return

    mp4 = Path(args.video) if args.video else None
    reels_cap = Path(args.reels_caption_file).read_text(encoding="utf-8") if (args.reels_caption_file and Path(args.reels_caption_file).exists()) else ""
    th_txt = Path(args.threads_file).read_text(encoding="utf-8") if (args.threads_file and Path(args.threads_file).exists()) else ""

    res = publish_all(mp4, reels_cap, th_txt, only=args.only)
    print("[social] Summary:", json.dumps(res, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
