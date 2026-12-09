import gc
import io
import os
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO_DIR = Path(__file__).resolve().parent.parent
YT_DIR = REPO_DIR / "yt_video"
PUB_DIR = YT_DIR / "public"

SDXL_MODEL_ID = "SG161222/RealVisXL_V4.0_Lightning"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _extract_og_image(page_url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(page_url, headers={"User-Agent": USER_AGENT})
    html = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", errors="ignore")
    patterns = [
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image["\']',
    ]
    for pat in patterns:
        m = re.search(pat, html, re.IGNORECASE)
        if m:
            img_url = m.group(1).replace("&amp;", "&").strip()
            if img_url.startswith("//"):
                img_url = "https:" + img_url
            if img_url.startswith("http"):
                return img_url
    return ""


def _download_clean_news_image(page_url: str, out_path: Path) -> bool:
    try:
        img_url = _extract_og_image(page_url)
        if not img_url:
            return False
        low = img_url.lower()
        if any(bad in low for bad in ["gettyimages", "watermark", "logo", "default_og", "placeholder"]):
            print(f"[img-res] Skipping watermarked/logo image: {img_url[:80]}", flush=True)
            return False
        req = urllib.request.Request(img_url, headers={"User-Agent": USER_AGENT, "Referer": page_url})
        raw = urllib.request.urlopen(req, timeout=15).read()
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        if im.width < 500 or im.height < 280:
            print(f"[img-res] Skipping low-res news image ({im.width}x{im.height})", flush=True)
            return False
        im.save(out_path, format="JPEG", quality=92)
        print(f"[img-res] Downloaded news_ref ({im.width}x{im.height}) -> {out_path.name}", flush=True)
        return True
    except Exception as e:
        print(f"[img-res] news_ref fetch failed ({page_url[:60]}): {e}", flush=True)
        return False


def _prune_old_daily_dirs(keep_days: int = 3):
    dirs = sorted(PUB_DIR.glob("daily_*"))
    for d in dirs[:-keep_days]:
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)


def resolve_beat_images(date_str: str, beats: list) -> list:
    """Resolve 3-track images for all beats:
    - image_mode == 'news_ref': fetch og:image from source_url, stamp photoCaption with source credit.
    - image_mode == 'ai_gen': batch-generate 1024x576 editorial photos locally on RTX 4070 (RealVisXL Lightning).
    - image_mode == 'library' (default): use existing yt_video/public/{image}.
    """
    _prune_old_daily_dirs(keep_days=3)
    daily_subdir = f"daily_{date_str.replace('-', '')}"
    daily_dir = PUB_DIR / daily_subdir
    daily_dir.mkdir(parents=True, exist_ok=True)

    ai_queue = []  # list of (beat_idx, prompt, out_path, rel_path)

    for idx, b in enumerate(beats):
        mode = b.get("image_mode", "library")
        out_name = f"beat_{idx:02d}.jpg"
        out_path = daily_dir / out_name
        rel_path = f"{daily_subdir}/{out_name}"

        if mode == "news_ref":
            src_url = (b.get("source_url") or "").strip()
            credit = (b.get("image_credit") or "新聞報導").strip()
            ok = False
            if src_url:
                ok = _download_clean_news_image(src_url, out_path)
            if ok:
                b["image"] = rel_path
                base_cap = (b.get("photoCaption") or b.get("chapter") or "").strip()
                if credit not in base_cap:
                    b["photoCaption"] = f"{base_cap}（資料畫面來源：{credit}）" if base_cap else f"資料畫面來源：{credit}"
                continue
            # Graceful fallback to ai_gen if image_prompt exists, else library
            if b.get("image_prompt"):
                ai_queue.append((idx, b["image_prompt"], out_path, rel_path))
            elif not b.get("image") or not (PUB_DIR / b["image"]).exists():
                b["image"] = "brand_coffee.jpg"

        elif mode == "ai_gen":
            prompt = (b.get("image_prompt") or "").strip()
            if prompt:
                ai_queue.append((idx, prompt, out_path, rel_path))
            elif not b.get("image") or not (PUB_DIR / b["image"]).exists():
                b["image"] = "brand_coffee.jpg"

    if ai_queue:
        _generate_batch_sdxl(beats, ai_queue)

    return beats


def _generate_batch_sdxl(beats: list, ai_queue: list):
    """Generate all daily editorial images in one fast RTX 4070 pass (~2s/image)."""
    t0 = time.time()
    try:
        import torch
        from diffusers import StableDiffusionXLPipeline, EulerDiscreteScheduler
    except Exception as e:
        print(f"[img-res] diffusers/torch unavailable, falling back to library images: {e}", flush=True)
        return

    if not torch.cuda.is_available():
        print("[img-res] CUDA not available, skipping local ai_gen (using library fallback).", flush=True)
        return

    print(f"[img-res] Loading {SDXL_MODEL_ID} on RTX 4070 for {len(ai_queue)} daily editorial images...", flush=True)
    pipe = StableDiffusionXLPipeline.from_pretrained(
        SDXL_MODEL_ID,
        torch_dtype=torch.float16,
        variant="fp16",
        use_safetensors=True,
    )
    pipe.scheduler = EulerDiscreteScheduler.from_config(
        pipe.scheduler.config, timestep_spacing="trailing"
    )
    pipe.to("cuda")
    if hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_tiling"):
        pipe.vae.enable_tiling()

    neg = (
        "text, watermark, logo, signature, blurry, low quality, worst quality, "
        "distorted faces, extra fingers, cartoon, anime, CGI, plastic, ugly"
    )

    for q_i, (b_idx, prompt, out_path, rel_path) in enumerate(ai_queue, 1):
        ts = time.time()
        full_prompt = (
            f"{prompt}, crisp photojournalistic editorial photography, Reuters Bloomberg documentary style, "
            "35mm lens, natural dramatic lighting, sharp focus, no text, no logos"
        )
        gen = torch.Generator(device="cuda").manual_seed(202600 + b_idx)
        img = pipe(
            prompt=full_prompt,
            negative_prompt=neg,
            width=1024,
            height=576,
            num_inference_steps=6,
            guidance_scale=1.8,
            generator=gen,
        ).images[0]
        img.save(out_path, format="JPEG", quality=92)
        beats[b_idx]["image"] = rel_path
        print(f"[img-res] ({q_i}/{len(ai_queue)}) Generated ai_gen -> {out_path.name} in {time.time() - ts:.1f}s", flush=True)

    del pipe
    gc.collect()
    torch.cuda.empty_cache()
    print(f"[img-res] Batch ai_gen complete ({len(ai_queue)} images) in {time.time() - t0:.1f}s!", flush=True)
