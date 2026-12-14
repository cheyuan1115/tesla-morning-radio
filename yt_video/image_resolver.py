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

# 1024x576 is 0.59 MP, well under the 1024x1024 (1.05 MP) SDXL was trained at;
# below the training distribution the model loses composition and detail.
# 1344x768 is 1.03 MP and 16:9. Measured on the RTX 4070 2026-12-10:
# 1.4 s/image at the old settings, 5.8 s at these, so a 19-image episode goes
# from 27 s to about 110 s -- irrelevant inside an 05:00 batch.
GEN_WIDTH = 1344
GEN_HEIGHT = 768
GEN_STEPS = 8
GEN_GUIDANCE = 2.0

# The suffix carries the house style. "documentary photojournalism" and
# "available light" pull much harder towards a real news photo than the old
# "editorial photography" wording did.
GEN_SUFFIX = (
    "documentary photojournalism, available light, 35mm reportage, candid unposed moment, "
    "natural colour, fine film grain, sharp focus, no text, no logos, no watermark"
)
WATERCOLOR_SUFFIX = (
    "editorial pen-and-ink and watercolor illustration on warm cream textured cotton paper, "
    "fine delicate black ink outlines, muted slate-navy teal and warm ochre watercolor washes, "
    "New Yorker and Economist magazine editorial art style, understated poetic composition, "
    "no text, no shop signs, no billboards, no letters, no logos, no watermark, not a photograph"
)
# Only this one library file may still be used as-is: it is the locally
# generated brand card for the open/close. Every other photo beat is generated
# from its own text, because a fixed pool of 14 library photos cannot match an
# arbitrary news topic. On 2026-12-09 all 21 photo beats took the library path
# and the result was a Berlin photo captioned as London, a Jerusalem photo
# captioned as Beirut, and a Brooklyn bridge standing in for a comics obituary.
BRAND_IMAGE = "brand_coffee.jpg"

# Fallback prompts, used only when the daily agent forgot image_prompt. Keyed on
# words that actually recur in this show. Deliberately generic: no real people,
# no brands, no specific artworks -- an invented picture of a real person or
# logo would be a fabrication, not an illustration.
_TOPIC_PROMPTS = [
    (("聯準會", "利率", "升息", "降息", "央行", "通膨", "債務", "財政", "殖利率"),
     "Press photograph of journalists and analysts waiting in the marble lobby of a neoclassical "
     "central bank before a rate decision, figures mid-conversation holding papers, long lens"),
    (("美股", "台股", "盤勢", "股市", "財報", "投資", "交易", "基金", "市值"),
     "Documentary photograph of a trading floor mid-session, a trader leaning back from a bank of "
     "price screens, colleagues blurred behind, cool screen light on faces"),
    (("晶片", "半導體", "晶圓", "封裝", "製程", "代工", "記憶體"),
     "Documentary photograph inside a semiconductor fab, a technician in a white cleanroom bunny "
     "suit holding a wafer cassette under yellow lithography light, reflections on the wafer"),
    (("資料中心", "算力", "伺服器", "雲端", "模型", "代理人", "人工智慧"),
     "Documentary photograph of an engineer walking a data centre aisle with a laptop, rows of "
     "server racks receding, cyan and amber indicator lights, cold air haze"),
    (("資安", "駭客", "網攻", "詐騙", "個資", "外洩", "加密", "勒索"),
     "Documentary photograph of a security operations centre at night, two analysts lit only by "
     "wall-sized monitors showing network maps, reflections on their faces"),
    (("太空", "火箭", "衛星", "發射", "航太"),
     "Documentary photograph of launch engineers watching a white rocket on its coastal pad from a "
     "control room window at golden hour, heat haze over the pad"),
    (("電動車", "電池", "充電", "自駕", "車廠"),
     "Documentary photograph of a driver plugging a cable into a dark electric sedan at a charging "
     "station at dusk, reflections on wet asphalt, warm station lights"),
    # Conflict coverage: a place and its atmosphere, never identifiable people,
    # flags, insignia or crowds -- an invented photograph of a real conflict
    # would be fabrication, not illustration.
    (("中東", "以色列", "伊朗", "黎巴嫩", "加薩", "衝突", "停火", "軍事", "武裝"),
     "Documentary photograph of a shuttered market street of pale limestone buildings in harsh "
     "midday light, closed metal shutters, long shadows, no people, no flags, no insignia"),
    (("歐洲", "德國", "法國", "英國", "歐盟", "倫敦", "柏林", "選舉", "極右"),
     "Documentary photograph of press photographers waiting on the steps of a European government "
     "building in flat overcast light, long lenses raised, breath visible"),
    (("日本", "東京", "日圓", "日本央行"),
     "Documentary photograph of salaried commuters crossing a Tokyo business district intersection "
     "at blue hour, umbrellas and briefcases, glass towers behind, slight motion blur"),
    # Named groups and performers are real people: show the venue, never a face.
    (("韓國", "首爾", "女團", "男團", "經紀", "娛樂", "演唱會"),
     "Documentary photograph of stagehands rigging lights on an empty arena stage before a concert, "
     "truss and cables overhead, work lights only, no performers"),
    (("台灣", "台北", "供應鏈", "出口", "製造"),
     "Documentary photograph of the Taipei financial district skyline from a rooftop in clear "
     "golden morning light, scooters and traffic far below"),
    (("零售", "電商", "物流", "超市", "宅配", "郵政", "消費"),
     "Documentary photograph of a parcel sorting hall, a worker scanning a carton in the foreground "
     "while the conveyor sweeps past behind, motion blur on the belt, cool fluorescent light"),
    (("能源", "石油", "天然氣", "電力", "核能", "再生"),
     "Documentary photograph of a maintenance crew in hard hats walking beneath industrial energy "
     "pipework against an overcast sky, long lens compression, muted palette"),
    (("鐵路", "鐵道", "新幹線", "列車", "地鐵", "航空", "機場", "駕駛", "運輸", "客運"),
     "Documentary photograph of commuters boarding a train on a platform at dawn, breath visible in "
     "cold air, station lights flaring, slight motion blur"),
    (("咖啡", "生活", "飲食", "旅遊", "文化"),
     "Warm documentary photograph of a barista sliding a ceramic cup across a worn wooden counter, "
     "morning window light, steam catching the light, shallow depth of field"),
]

# Used when nothing matches: deliberately non-committal, so a missing prompt can
# never masquerade as a picture of a specific place or event.
_NEUTRAL_PROMPT = (
    "Editorial photograph of an out-of-focus modern city skyline at blue hour, abstract bokeh "
    "lights, muted cool palette, no identifiable landmark"
)


def _prompt_from_beat(b: dict) -> str:
    """Build a fallback prompt from the beat's own words."""
    hay = " ".join(str(b.get(k) or "") for k in
                   ("chapter", "photoCaption", "title", "headline", "caption"))
    for bullet in (b.get("bullets") or b.get("points") or []):
        hay += " " + str(bullet)
    # Score by how many of a topic's words appear, and break ties on the longest
    # matched word: "日本鐵道...駕駛荒" hits 日本 and 駕駛 equally, but 駕駛 is the
    # thing the beat is actually about, so the railway image wins over Tokyo.
    best, best_score = _NEUTRAL_PROMPT, (0, 0)
    for words, prompt in _TOPIC_PROMPTS:
        matched = [w for w in words if w in hay]
        score = (len(matched), max((len(w) for w in matched), default=0))
        if score > best_score:
            best, best_score = prompt, score
    return best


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
        blocked_domains = [
            "gettyimages", "shutterstock", "alamy", "istockphoto",
            "reuters", "apnews", "apimg", "afp", "bloomberg",
            "watermark", "logo", "default_og", "placeholder",
        ]
        if any(bad in low for bad in blocked_domains):
            print(f"[img-res] Skipping high-risk wire/stock/logo image: {img_url[:80]}", flush=True)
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


# Layouts whose renderer actually paints the beat's photo. The data layouts are
# left out on purpose: their chart or big number IS the visual, and a photo has
# nowhere to go in them. On 2026-12-10 the resolver generated 26 images while
# the renderer showed 7 -- 8 of the wasted ones were data cards.
_PHOTO_LAYOUTS = {"chapter_title", "photo_card", "hero_photo",
                  "takeaway_card", "bullets_card"}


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
    skipped = []   # (beat_idx, type) -- data layouts that never show a photo

    audit = []

    for idx, b in enumerate(beats):
        # A beat wants a photo only if it already carries one of these fields.
        # Type names are not stable across beat builders (photo_card vs
        # hero_photo vs bullets_card), so keying on them would either skip real
        # photo beats or sweep 35 text-only cards into the GPU queue.
        if not (b.get("image") or b.get("image_mode") or b.get("image_prompt")):
            continue
        # Don't burn 5 s of GPU on a photo no layout will ever draw.
        btype = (b.get("type") or "takeaway_card").strip()
        if btype not in _PHOTO_LAYOUTS:
            b.pop("image", None)
            skipped.append((idx, btype))
            continue
        # Default is generate, not library: an unlabelled beat used to fall back
        # to a fixed stock photo chosen by vibe, which is how the wrong city got
        # on screen under a specific caption.
        mode = (b.get("image_mode") or "").strip() or "ai_gen"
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
                # The credit used to be appended to photoCaption, which mixed it
                # into the editorial sentence. It is now its own field and the
                # renderer pins it to the bottom-right of the photo frame, the
                # way broadcast news does it. It must NOT be burned into the JPEG:
                # the renderer crops to cover and then zooms ~9% across the beat,
                # so a baked-in corner would drift out of frame mid-shot and the
                # attribution would simply vanish.
                b["image_credit_text"] = f"來源：{credit}"
                audit.append({"beat": idx, "mode": "news_ref", "prompt": "",
                              "caption": _beat_label(b),
                              "credit": credit, "source_url": src_url})
                continue
            # The news image could not be fetched: generate instead of reaching
            # for a library photo of somewhere else.
            prompt = (b.get("image_prompt") or "").strip() or _prompt_from_beat(b)
            ai_queue.append((idx, prompt, out_path, rel_path))
            audit.append({"beat": idx, "mode": "news_ref->ai_gen", "prompt": prompt,
                          "caption": _beat_label(b)})

        else:
            # Both 'ai_gen' and 'library' land here. A library file is kept only
            # when it is the brand card; every topical beat is generated from its
            # own words, so a stock photo can no longer stand in for the story.
            # 'custom' is the one exception to that rule: a file commissioned
            # for this exact beat (2026-12-12: Gemini illustrations drawn from
            # this episode's own script, including portraits restyled from a
            # licensed photo). That is the opposite of a stock photo standing
            # in for a story, so the guard above does not apply -- but the file
            # must really be there, or we generate rather than show nothing.
            img = (b.get("image") or "").strip()
            if img and (PUB_DIR / img).exists() and (img == BRAND_IMAGE or mode == "custom"):
                audit.append({"beat": idx,
                              "mode": "brand" if img == BRAND_IMAGE else "custom",
                              "prompt": "", "caption": _beat_label(b)})
                continue
            if mode == "custom":
                print(f"[img-res] WARNING: beat #{idx} 指定的 custom 圖 {img!r} "
                      f"不在 {PUB_DIR}，改用 SDXL 生成", flush=True)
            prompt = (b.get("image_prompt") or "").strip()
            src = "ai_gen" if prompt else "ai_gen(prompt 由 beat 文字推出)"
            if not prompt:
                prompt = _prompt_from_beat(b)
            ai_queue.append((idx, prompt, out_path, rel_path))
            audit.append({"beat": idx, "mode": src, "prompt": prompt,
                          "caption": _beat_label(b)})

    if skipped:
        print(f"[img-res] Skipped {len(skipped)} data cards that draw no photo: "
              + ", ".join(f"#{i} {t}" for i, t in skipped), flush=True)
    if ai_queue:
        _generate_batch_sdxl(beats, ai_queue)

    # Generation can fail as a whole (no CUDA, no diffusers) and used to do so
    # silently, leaving beats with no image at all. Anything still missing gets
    # the neutral brand card and says so loudly.
    missing = 0
    for idx, _prompt, out_path, rel_path in ai_queue:
        if out_path.exists():
            beats[idx]["image"] = rel_path
        else:
            beats[idx]["image"] = BRAND_IMAGE
            missing += 1
    if missing:
        print(f"[img-res] WARNING: {missing}/{len(ai_queue)} images were not generated; "
              f"those beats fall back to {BRAND_IMAGE}", flush=True)

    _write_audit(date_str, audit, beats)
    return beats


def _beat_label(b: dict) -> str:
    for k in ("chapter", "photoCaption", "headline", "title", "caption"):
        v = str(b.get(k) or "").strip()
        if v:
            return v[:60]
    return "(無字卡)"


def _write_audit(date_str: str, audit: list, beats: list):
    """One scannable line per photo beat, so a mismatch is caught by reading 20
    rows instead of watching a 25-minute video."""
    out = REPO_DIR / "output" / f"{date_str}_image_audit.md"
    try:
        lines = [f"# {date_str} 配圖稽核（{len(audit)} 張）", ""]
        for a in audit:
            img = str(beats[a["beat"]].get("image") or "(無)")
            lines.append(f"- **{a['caption']}**")
            lines.append(f"  - 方式：{a['mode']}　檔案：`{img}`")
            if a.get("credit"):
                lines.append(f"  - 引用來源：**{a['credit']}**　<{a.get('source_url','')}>")
            if a["prompt"]:
                lines.append(f"  - prompt：{a['prompt'][:160]}")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"[img-res] Wrote image audit -> {out.name}", flush=True)
    except Exception as e:
        print(f"[img-res] audit write failed: {e}", flush=True)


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

    neg_photo = (
        "text, watermark, logo, signature, blurry, low quality, worst quality, "
        "distorted faces, extra fingers, cartoon, anime, CGI, plastic, ugly"
    )
    neg_watercolor = (
        "photorealistic, photograph, 3d render, cgi, glossy, plastic, text, letters, "
        "shop signs, billboards, watermark, logo, signature, blurry, low quality, worst quality, distorted faces"
    )

    for q_i, (b_idx, prompt, out_path, rel_path) in enumerate(ai_queue, 1):
        ts = time.time()
        style = (beats[b_idx].get("image_style") or "photo").strip().lower()
        is_wc = style in ("watercolor", "ink", "editorial_ink", "illustration")
        full_prompt = f"{prompt}, {WATERCOLOR_SUFFIX if is_wc else GEN_SUFFIX}"
        neg = neg_watercolor if is_wc else neg_photo
        gen = torch.Generator(device="cuda").manual_seed(202600 + b_idx)
        img = pipe(
            prompt=full_prompt,
            negative_prompt=neg,
            width=GEN_WIDTH,
            height=GEN_HEIGHT,
            num_inference_steps=GEN_STEPS,
            guidance_scale=2.2 if is_wc else GEN_GUIDANCE,
            generator=gen,
        ).images[0]
        img.save(out_path, format="JPEG", quality=92)
        beats[b_idx]["image"] = rel_path
        tag = "watercolor" if is_wc else "photo"
        print(f"[img-res] ({q_i}/{len(ai_queue)}) Generated ai_gen[{tag}] -> {out_path.name} in {time.time() - ts:.1f}s", flush=True)

    del pipe
    gc.collect()
    torch.cuda.empty_cache()
    print(f"[img-res] Batch ai_gen complete ({len(ai_queue)} images) in {time.time() - t0:.1f}s!", flush=True)
