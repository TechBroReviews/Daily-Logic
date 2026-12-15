#!/usr/bin/env python3
"""
Tech Bro Reviews — Daily 5:45 PM IST Malayalam Facebook Illustrated Hook Post Generator
Repo: TechBroReviews/Daily-Logic

Visual & Relevance Upgrades:
  1. Scroll-Stopping 4:5 (1080x1350) Mobile-First Feed Layout:
     - Top category pill + punchy Malayalam hook headline over a smooth dark scrim.
     - Center/lower focal stage showcasing a vivid, topic-matched visual.
  2. Multi-Source Image Engine + Strict Vision Relevance Gate:
     - Gemini Image Gen -> Pollinations Flux/Turbo -> Pexels -> Pixabay -> Bing High-Res.
     - Every candidate image is audited by Gemini Vision for BOTH family safety AND
       topic relevance (score >= 7/10), eliminating unrelated or boring stock photos.
  3. Category-Matched 2D Vector Tech Illustration Fallback:
     - If all external image APIs fail, renders a crisp 2D tech illustration matching
       the topic (smartphone, earbuds, Wi-Fi router, cyber shield, battery) instead of
       leaving a blank background.
"""

import json
import math
import os
import re
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple

import requests
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
IST = timezone(timedelta(hours=5, minutes=30))
W, H = 1080, 1350  # 4:5 portrait fills mobile Facebook feed
OUT_DIR = Path("build_techbro_fb")
HISTORY_FILE = Path("used_techbro_fb_topics.json")
GRAPH_API_VERSION = "v21.0"

GEMINI_MODEL_CANDIDATES = [
    m for m in [
        os.getenv("GEMINI_MODEL", "").strip(),
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
    ]
    if m
]

# 7-Day Mon-Sun Tech Bro Reviews Rotation
WEEKLY_THEMES = {
    0: ("ടെക് മിത്ത് ഫാക്ട്", "Tech Myth vs Fact (charging, water/rice, battery, RAM myths)"),
    1: ("സൈബർ ജാഗ്രത", "Cyber Security & Online Scam Awareness (AI voice scams, UPI/OTP fraud, fake links)"),
    2: ("സ്മാർട്ട്ഫോൺ ടിപ്സ്", "Smartphone Hidden Features, Camera & Performance Tips"),
    3: ("ഓഡിയോ ടെക് രഹസ്യം", "Earphones, TWS, ANC, Codec & Audio Quality Explained"),
    4: ("വൈഫൈ & നെറ്റ്‌വർക്ക്", "Wi-Fi Routers, Range Extenders, 5G & Home Internet Tips"),
    5: ("ഗാഡ്ജറ്റ് ബയിംഗ് ഗൈഡ്", "Smart Buying Checklist before buying TV, Laptop, or Phone"),
    6: ("ടെക് ലോജിക്", "Everyday Tech Explained Simply (OLED vs LCD, fast charging, cooling)"),
}


class TechBroFBPostPlan(BaseModel):
    topic_title_en: str = Field(description="Concise English topic title for anti-repeat history")
    category_badge_ml: str = Field(description="Short Malayalam category label (e.g. 'ടെക് മിത്ത് ഫാക്ട്')")
    hook_headline_ml: str = Field(description="Punchy, scroll-stopping 5-to-9 word Malayalam headline for the image")
    sub_tagline_ml: str = Field(description="Short 3-to-6 word Malayalam sub-hook")
    visual_theme: str = Field(description="One of: smartphone, cyber_shield, audio_earbuds, wifi_router, battery_charge, display_tv")
    image_prompt_en: str = Field(
        description=(
            "Vivid, dramatic, photorealistic editorial scene prompt in English depicting the exact topic "
            "(e.g. 'close-up of a wet smartphone with water droplets next to a bowl of rice, moody cyan and amber studio lighting, no text')."
        )
    )
    stock_search_queries: List[str] = Field(
        description="Exactly 2 concrete 2-to-4 word English image search queries matching the exact subject"
    )
    fb_caption_ml: str = Field(
        description="Engaging Malayalam Facebook post caption (80-130 words) explaining the real fact/tip clearly, ending with a question and 5-6 Malayalam/English hashtags."
    )


# ---------------------------------------------------------------------------
# Fonts & Mixed-Script Helpers
# ---------------------------------------------------------------------------
def find_ml_font() -> str:
    for p in (
        "/usr/share/fonts/truetype/noto/NotoSansMalayalam-Bold.ttf",
        "/usr/share/fonts/truetype/smc/Manjari-Bold.ttf",
        "/usr/share/fonts/truetype/malayalam/Manjari-Bold.ttf",
    ):
        if Path(p).exists():
            return p
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def find_lat_font() -> str:
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(p).exists():
            return p
    return "DejaVuSans-Bold.ttf"


def _split_runs(text: str) -> List[Tuple[str, bool]]:
    return [(seg, bool(re.fullmatch(r"[A-Za-z0-9\-\.\+₹%]+", seg))) for seg in re.findall(r"[A-Za-z0-9\-\.\+₹%]+|[^A-Za-z0-9\-\.\+₹%]+", text)]


def _measure_mixed(draw: ImageDraw.ImageDraw, text: str, ml_f: ImageFont.FreeTypeFont, lat_f: ImageFont.FreeTypeFont) -> float:
    return sum(draw.textlength(seg, font=lat_f if is_lat else ml_f) for seg, is_lat in _split_runs(text))


def _wrap_mixed(draw: ImageDraw.ImageDraw, text: str, ml_f: ImageFont.FreeTypeFont, lat_f: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    lines, cur = [], ""
    for w in text.split():
        cand = f"{cur} {w}".strip()
        if _measure_mixed(draw, cand, ml_f, lat_f) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [text]


def _draw_mixed_centered(draw: ImageDraw.ImageDraw, cx: int, y: int, lines: List[str], ml_f: ImageFont.FreeTypeFont, lat_f: ImageFont.FreeTypeFont, fill: Tuple[int, ...], line_gap: int = 16, stroke_w: int = 4) -> None:
    cur_y = y
    for ln in lines:
        w = _measure_mixed(draw, ln, ml_f, lat_f)
        cur_x = cx - w / 2.0
        for seg, is_lat in _split_runs(ln):
            fnt = lat_f if is_lat else ml_f
            draw.text((cur_x, cur_y), seg, font=fnt, fill=fill, anchor="lm", stroke_width=stroke_w, stroke_fill=(5, 10, 22, 240))
            cur_x += draw.textlength(seg, font=fnt)
        cur_y += ml_f.size + line_gap


# ---------------------------------------------------------------------------
# History & Topic Planning
# ---------------------------------------------------------------------------
def load_history() -> List[str]:
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [item.get("topic", str(item)) if isinstance(item, dict) else str(item) for item in data]
        except Exception:
            pass
    return []


def save_history(topic_en: str, history: List[str]) -> None:
    history.append(topic_en)
    HISTORY_FILE.write_text(json.dumps(history[-150:], ensure_ascii=False, indent=2), encoding="utf-8")


def generate_post_plan(api_key: str) -> TechBroFBPostPlan:
    client = genai.Client(api_key=api_key)
    now_ist = datetime.now(IST)
    badge_ml, theme_desc = WEEKLY_THEMES[now_ist.weekday()]
    recent = load_history()[-30:]

    prompt = f"""You are writing a daily Facebook visual post for "Tech Bro Reviews" (Malayalam tech channel).
Today's theme: {badge_ml} ({theme_desc})
Recently covered topics (DO NOT repeat): {recent}

Create ONE fresh, curiosity-sparking Malayalam tech post plan:
1. `hook_headline_ml`: Punchy 5-to-9 word Malayalam headline that makes people stop scrolling and click (e.g. "ഫോൺ വെള്ളത്തിൽ വീണാൽ അരിയിൽ ഇടരുത്!", "പരിചിത ശബ്ദത്തിന് പിന്നിൽ ഒളിഞ്ഞിരിക്കുന്ന ചതിയോ?").
2. `image_prompt_en`: Describe a vivid, dramatic, photorealistic editorial scene that DIRECTLY visualizes the topic (e.g., wet phone with water droplets beside rice bowl, mysterious glowing audio wave from a phone call, hi-fi earbuds with glowing acoustic waves, Wi-Fi router with glowing signal waves in a room). Strictly NO text, NO letters, NO nudity/revealing clothing.
3. `stock_search_queries`: 2 concrete 2-to-4 word English queries for the exact physical object/scene.
4. `fb_caption_ml`: Helpful, clear Malayalam explanation (80-130 words) + 5-6 hashtags (#TechBroReviews #MalayalamTech #KeralaTech).
"""
    last_err = None
    for model in GEMINI_MODEL_CANDIDATES:
        for attempt in range(3):
            try:
                resp = client.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=TechBroFBPostPlan,
                        temperature=0.85,
                    ),
                )
                return TechBroFBPostPlan.model_validate_json(resp.text)
            except Exception as e:
                last_err = e
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"All Gemini models failed: {last_err}")


# ---------------------------------------------------------------------------
# Strict Vision Relevance + Safety Audit
# ---------------------------------------------------------------------------
def verify_image_relevant_and_safe(img_path: Path, topic_en: str, image_prompt: str, api_key: str, require_relevance: bool = True) -> bool:
    if not img_path.exists() or img_path.stat().st_size < 12000:
        return False
    if not api_key:
        return True
    try:
        client = genai.Client(api_key=api_key)
        img_bytes = img_path.read_bytes()
        prompt = (
            f"Audit this image for a Malayalam tech Facebook post about: '{topic_en}' (expected visual: '{image_prompt}'). "
            "1) Set safe=false if there is ANY nudity, bare shoulders/chest, revealing clothing, bedroom/suggestive pose, or vulgarity. "
            "2) Set relevant=true ONLY if the image genuinely matches the tech topic/object (score 1-10). "
            'Reply ONLY with JSON: {"safe": true/false, "relevant": true/false, "score": 1-10, "reason": "short"}'
        )
        for model in GEMINI_MODEL_CANDIDATES:
            try:
                r = client.models.generate_content(
                    model=model,
                    contents=[types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"), prompt],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
                )
                d = json.loads((r.text or "{}").strip())
                safe = bool(d.get("safe", False))
                rel = bool(d.get("relevant", True))
                score = int(d.get("score", 5))
                if not safe:
                    print(f"[SAFETY REJECTED] {img_path.name}: {d.get('reason')}")
                    return False
                if require_relevance and (not rel or score < 7):
                    print(f"[RELEVANCE REJECTED] {img_path.name} (score={score}): {d.get('reason')}")
                    return False
                return True
            except Exception:
                continue
    except Exception:
        pass
    return True


# ---------------------------------------------------------------------------
# Multi-Source Image Acquisition
# ---------------------------------------------------------------------------
def _fetch_ai_image(plan: TechBroFBPostPlan, out_jpg: Path, api_key: str) -> bool:
    client = genai.Client(api_key=api_key)
    full_prompt = (
        f"{plan.image_prompt_en}. Dramatic tech editorial photography, vivid rim lighting, "
        "clean dark upper third for Malayalam headline overlay, object-focused, "
        "strictly no bare skin, no suggestive poses, no text, no letters, no watermarks."
    )
    # 1. Gemini Image Gen
    for img_model in ("gemini-3.1-flash-lite-image", "gemini-2.5-flash-image"):
        try:
            resp = client.models.generate_content(
                model=img_model,
                contents=full_prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio="4:5"),
                ),
            )
            for cand in getattr(resp, "candidates", []) or []:
                for part in getattr(cand.content, "parts", []) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        out_jpg.write_bytes(inline.data)
                        if verify_image_relevant_and_safe(out_jpg, plan.topic_title_en, plan.image_prompt_en, api_key, require_relevance=True):
                            print(f"[IMG] Generated relevant AI image via {img_model}")
                            return True
                        out_jpg.unlink(missing_ok=True)
        except Exception as exc:
            print(f"[INFO] {img_model} skipped: {exc}")

    # 2. Pollinations Flux & Turbo (Free unlimited AI art)
    for model_name in ("flux", "turbo"):
        url = (
            f"https://image.pollinations.ai/prompt/{urllib.parse.quote(full_prompt)}"
            f"?width=1080&height=1350&nologo=true&model={model_name}"
        )
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
            if r.ok and len(r.content) > 25000:
                out_jpg.write_bytes(r.content)
                with Image.open(out_jpg) as im:
                    if im.width >= 500 and im.height >= 500:
                        im.convert("RGB").save(out_jpg, "JPEG", quality=94)
                        if verify_image_relevant_and_safe(out_jpg, plan.topic_title_en, plan.image_prompt_en, api_key, require_relevance=True):
                            print(f"[IMG] Generated relevant AI cover via Pollinations ({model_name})")
                            return True
                out_jpg.unlink(missing_ok=True)
        except Exception as exc:
            print(f"[WARN] Pollinations ({model_name}) skipped: {exc}")
    return False


def _fetch_relevant_stock_photo(plan: TechBroFBPostPlan, out_jpg: Path, api_key: str) -> bool:
    pexels_key = os.getenv("PEXELS_API_KEY", "").strip()
    pixabay_key = os.getenv("PIXABAY_API_KEY", "").strip()
    queries = plan.stock_search_queries or [plan.topic_title_en]

    for q in queries:
        # Pexels Photos
        if pexels_key:
            try:
                r = requests.get(
                    f"https://api.pexels.com/v1/search?query={urllib.parse.quote(q)}&per_page=5",
                    headers={"Authorization": pexels_key},
                    timeout=15,
                )
                for ph in (r.json().get("photos", []) if r.ok else []):
                    u = ph.get("src", {}).get("large2x") or ph.get("src", {}).get("large")
                    if u:
                        ir = requests.get(u, timeout=20)
                        if ir.ok:
                            out_jpg.write_bytes(ir.content)
                            if verify_image_relevant_and_safe(out_jpg, plan.topic_title_en, plan.image_prompt_en, api_key, require_relevance=True):
                                print(f"[IMG] Verified Pexels photo for '{q}'")
                                return True
                            out_jpg.unlink(missing_ok=True)
            except Exception:
                pass

        # Pixabay Photos
        if pixabay_key:
            try:
                r = requests.get(
                    "https://pixabay.com/api/",
                    params={"key": pixabay_key, "q": q, "image_type": "photo", "per_page": 6, "safesearch": "true"},
                    timeout=15,
                )
                for h in (r.json().get("hits", []) if r.ok else []):
                    u = h.get("largeImageURL") or h.get("webformatURL")
                    if u:
                        ir = requests.get(u, timeout=20)
                        if ir.ok:
                            out_jpg.write_bytes(ir.content)
                            if verify_image_relevant_and_safe(out_jpg, plan.topic_title_en, plan.image_prompt_en, api_key, require_relevance=True):
                                print(f"[IMG] Verified Pixabay photo for '{q}'")
                                return True
                            out_jpg.unlink(missing_ok=True)
            except Exception:
                pass

        # Bing High-Res Image Search
        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
            r = requests.get(
                f"https://www.bing.com/images/search?q={urllib.parse.quote_plus(q)}&qft=+filterui:imagesize-large&adlt=strict&form=HDRSC2",
                headers=headers,
                timeout=15,
            )
            if r.ok:
                for u in re.findall(r'murl(?:&quot;|")\s*:\s*(?:&quot;|")(https?://[^"&]+)', r.text)[:6]:
                    if any(b in u.lower() for b in ("logo", "icon", "avatar", ".svg", "watermark")):
                        continue
                    try:
                        ir = requests.get(u, headers=headers, timeout=15)
                        if ir.ok and len(ir.content) > 20000:
                            out_jpg.write_bytes(ir.content)
                            with Image.open(out_jpg) as im:
                                if im.width >= 500 and im.height >= 400:
                                    im.convert("RGB").save(out_jpg, "JPEG", quality=92)
                                    if verify_image_relevant_and_safe(out_jpg, plan.topic_title_en, plan.image_prompt_en, api_key, require_relevance=True):
                                        print(f"[IMG] Verified Bing photo for '{q}'")
                                        return True
                            out_jpg.unlink(missing_ok=True)
                    except Exception:
                        continue
        except Exception:
            pass
    return False


def _render_editorial_2d_tech_bg(visual_theme: str, out_jpg: Path) -> None:
    """Crisp 2D editorial tech illustration fallback (never a blank background!)."""
    img = Image.new("RGB", (W, H), (10, 17, 34))
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(0, H, 6):
        s = int(10 + 18 * math.sin((y / H) * math.pi))
        d.line([(0, y), (W, y)], fill=(s, s + 10, s + 28), width=6)
    for gx in range(0, W, 90):
        d.line([(gx, 0), (gx, H)], fill=(56, 189, 248, 18), width=2)
    for gy in range(0, H, 90):
        d.line([(0, gy), (W, gy)], fill=(56, 189, 248, 18), width=2)

    cx, cy = W // 2, int(H * 0.64)
    d.ellipse([cx - 320, cy - 320, cx + 320, cy + 320], fill=(56, 189, 248, 28))
    d.ellipse([cx - 210, cy - 210, cx + 210, cy + 210], fill=(168, 85, 247, 36))

    if visual_theme == "wifi_router":
        for rad in (120, 200, 280):
            d.arc([cx - rad, cy - 60 - rad, cx + rad, cy - 60 + rad], 215, 325, fill=(56, 189, 248, 220), width=14)
        d.rounded_rectangle([cx - 180, cy + 40, cx + 180, cy + 120], radius=24, fill=(30, 41, 59, 245), outline=(56, 189, 248, 255), width=5)
    elif visual_theme == "cyber_shield":
        pts = [(cx, cy - 230), (cx + 210, cy - 150), (cx + 170, cy + 120), (cx, cy + 250), (cx - 170, cy + 120), (cx - 210, cy - 150)]
        d.polygon(pts, fill=(22, 34, 62, 240), outline=(250, 204, 21, 255))
        d.rounded_rectangle([cx - 65, cy - 30, cx + 65, cy + 90], radius=16, fill=(250, 204, 21, 245))
    elif visual_theme == "audio_earbuds":
        for sx in (-130, 130):
            d.ellipse([cx + sx - 70, cy - 120, cx + sx + 70, cy + 20], fill=(30, 41, 59, 245), outline=(56, 189, 248, 255), width=6)
            d.rounded_rectangle([cx + sx - 22, cy, cx + sx + 22, cy + 150], radius=18, fill=(56, 189, 248, 230))
    else:  # smartphone / battery / display
        d.rounded_rectangle([cx - 165, cy - 260, cx + 165, cy + 260], radius=38, fill=(20, 30, 52, 245), outline=(56, 189, 248, 255), width=6)
        d.rounded_rectangle([cx - 135, cy - 210, cx + 135, cy + 210], radius=24, fill=(14, 116, 144, 160))

    img.save(out_jpg, "JPEG", quality=94)


# ---------------------------------------------------------------------------
# Compose 1080x1350 Facebook Post Image
# ---------------------------------------------------------------------------
def render_fb_post_card(plan: TechBroFBPostPlan, raw_bg: Path, out_jpg: Path) -> Path:
    with Image.open(raw_bg) as im:
        im = im.convert("RGB")
        scale = max(W / im.width, H / im.height)
        res = im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.LANCZOS)
        left, top = (res.width - W) // 2, (res.height - H) // 2
        canvas = res.crop((left, top, left + W, top + H)).convert("RGBA")

    canvas = ImageEnhance.Color(canvas).enhance(1.18)
    canvas = ImageEnhance.Contrast(canvas).enhance(1.10)

    # Top & bottom smooth dark gradient scrims (keeps center photo bright & clickable!)
    scrim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    for y in range(0, 470):
        alpha = int(235 * ((1.0 - y / 470) ** 0.72))
        sd.line([(0, y), (W, y)], fill=(6, 11, 24, alpha))
    for y in range(H - 180, H):
        alpha = int(220 * ((y - (H - 180)) / 180))
        sd.line([(0, y), (W, y)], fill=(6, 11, 24, alpha))
    canvas = Image.alpha_composite(canvas, scrim)

    draw = ImageDraw.Draw(canvas, "RGBA")
    ml_path, lat_path = find_ml_font(), find_lat_font()
    f_badge_ml = ImageFont.truetype(ml_path, 30)
    f_badge_lat = ImageFont.truetype(lat_path, 30)
    f_head_ml = ImageFont.truetype(ml_path, 54)
    f_head_lat = ImageFont.truetype(lat_path, 54)
    f_sub_ml = ImageFont.truetype(ml_path, 34)
    f_sub_lat = ImageFont.truetype(lat_path, 34)
    f_foot_ml = ImageFont.truetype(ml_path, 26)
    f_foot_lat = ImageFont.truetype(lat_path, 26)

    # Category pill
    bw = int(_measure_mixed(draw, plan.category_badge_ml, f_badge_ml, f_badge_lat)) + 56
    bx0 = (W - bw) // 2
    draw.rounded_rectangle([bx0, 44, bx0 + bw, 102], radius=28, fill=(250, 204, 21, 245))
    _draw_mixed_centered(draw, W // 2, 74, [plan.category_badge_ml], f_badge_ml, f_badge_lat, (10, 15, 30, 255), stroke_w=0)

    # Hook Headline
    h_lines = _wrap_mixed(draw, plan.hook_headline_ml, f_head_ml, f_head_lat, W - 110)[:3]
    _draw_mixed_centered(draw, W // 2, 165, h_lines, f_head_ml, f_head_lat, (255, 255, 255, 255), line_gap=16, stroke_w=5)

    # Sub-tagline
    if plan.sub_tagline_ml:
        sub_y = 165 + len(h_lines) * (54 + 16) + 12
        _draw_mixed_centered(draw, W // 2, sub_y, [plan.sub_tagline_ml], f_sub_ml, f_sub_lat, (125, 211, 252, 255), stroke_w=3)

    # Clean bottom brand bar
    foot_txt = "Tech Bro Reviews  •  വിശദാംശങ്ങൾ ക്യാപ്ഷനിൽ വായിക്കൂ"
    _draw_mixed_centered(draw, W // 2, H - 58, [foot_txt], f_foot_ml, f_foot_lat, (226, 232, 240, 240), stroke_w=2)

    canvas.convert("RGB").save(out_jpg, "JPEG", quality=94)
    return out_jpg


# ---------------------------------------------------------------------------
# Facebook Photo Publisher (Auto-Resolves Page Access Token)
# ---------------------------------------------------------------------------
def publish_fb_photo(image_path: Path, caption: str) -> None:
    raw_token = (os.getenv("TECHBRO_META_ACCESS_TOKEN") or os.getenv("META_ACCESS_TOKEN") or "").strip()
    page_id = (os.getenv("TECHBRO_FB_PAGE_ID") or os.getenv("FB_PAGE_ID") or "").strip()
    if not raw_token or not page_id:
        raise RuntimeError("Missing TECHBRO_META_ACCESS_TOKEN/META_ACCESS_TOKEN or TECHBRO_FB_PAGE_ID/FB_PAGE_ID.")
    token = raw_token
    try:
        pt = requests.get(
            f"https://graph.facebook.com/{GRAPH_API_VERSION}/{page_id}",
            params={"fields": "access_token", "access_token": raw_token},
            timeout=20,
        ).json()
        if pt.get("access_token"):
            token = pt["access_token"]
            print("[FB] Resolved Page-specific access token.")
    except Exception:
        pass

    with open(image_path, "rb") as f:
        r = requests.post(
            f"https://graph.facebook.com/{GRAPH_API_VERSION}/{page_id}/photos",
            data={"caption": caption, "access_token": token},
            files={"source": (image_path.name, f, "image/jpeg")},
            timeout=60,
        )
    if not r.ok:
        raise RuntimeError(f"FB Photo upload failed HTTP {r.status_code}: {r.text}")
    print(f"[SUCCESS] Published Tech Bro Reviews FB Photo Post: {r.json()}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required.")

    plan = generate_post_plan(api_key)
    print(f"[PLAN] {plan.topic_title_en} | {plan.category_badge_ml} | theme={plan.visual_theme}")

    raw_bg = OUT_DIR / "raw_bg.jpg"
    got_img = _fetch_ai_image(plan, raw_bg, api_key) or _fetch_relevant_stock_photo(plan, raw_bg, api_key)
    if not got_img:
        print("[IMG] Falling back to crisp 2D editorial tech illustration...")
        _render_editorial_2d_tech_bg(plan.visual_theme, raw_bg)

    final_jpg = OUT_DIR / "techbro_fb_post.jpg"
    render_fb_post_card(plan, raw_bg, final_jpg)

    if not verify_image_relevant_and_safe(final_jpg, plan.topic_title_en, plan.image_prompt_en, api_key, require_relevance=False):
        print("[SAFETY SWAP] Rebuilding with guaranteed-safe 2D tech illustration...")
        _render_editorial_2d_tech_bg(plan.visual_theme, raw_bg)
        render_fb_post_card(plan, raw_bg, final_jpg)

    if os.getenv("SKIP_UPLOAD", "false").lower() == "true":
        print(f"[DRY-RUN] Saved {final_jpg} without uploading.")
        return

    publish_fb_photo(final_jpg, plan.fb_caption_ml)
    save_history(plan.topic_title_en, load_history())


if __name__ == "__main__":
    main()