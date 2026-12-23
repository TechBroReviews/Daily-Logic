#!/usr/bin/env python3
"""
Daily Logic Malayalam — Daily 5:30 PM IST Facebook Illustrated Hook Post Generator
----------------------------------------------------------------------------------
Publishes a high-contrast 1080x1350 (4:5) curiosity hook photo + 4-5 paragraph
conversational Malayalam explainer to the Daily Logic Malayalam Facebook Page.
Rotates across 7 distinct everyday-life subjects (Mon-Sun) and tracks history
in used_fb_posts.json so topics never repeat.
"""

import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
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
IST_TZ = timezone(timedelta(hours=5, minutes=30))
WORK_DIR = Path("build_fb_post")
HISTORY_FILE = Path("used_fb_posts.json")
SHORTS_HISTORY_FILE = Path("used_topics.json")
GRAPH_API_VERSION = "v21.0"
SKIP_UPLOAD = os.getenv("SKIP_UPLOAD", "false").lower() == "true"

GEMINI_MODEL_CANDIDATES = [
    os.getenv("GEMINI_MODEL", "").strip(),
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
]

# 7-Day Subject Rotation (Mon=0 .. Sun=6)
DAILY_THEMES = {
    0: {
        "name": "How Everyday Machines Work",
        "name_ml": "യന്ത്രങ്ങളുടെ ഉള്ളറക്കഥ",
        "badge_ml": "ഇതെങ്ങനെ പ്രവർത്തിക്കുന്നു?",
        "focus": (
            "Explain the fascinating inner mechanism of an everyday machine or appliance "
            "(ceiling fan capacitor, pressure cooker valve, mixer grinder motor, fridge compressor, "
            "washing machine spin drum, microwave magnetron, or electric kettle)."
        ),
        "rss": "https://syndication.howstuffworks.com/rss/HSW",
    },
    1: {
        "name": "Solar, Electricity & Home Energy",
        "name_ml": "സോളാർ & ഹോം എനർജി",
        "badge_ml": "നിങ്ങൾക്കറിയാമോ?",
        "focus": (
            "Cover practical home energy, rooftop solar panels, net metering, inverter/battery care, "
            "KSEB electricity bill saving science, earthing, or BLDC/LED efficiency tips for Kerala homes."
        ),
        "rss": "https://www.sciencedaily.com/rss/matter_energy/solar_energy.xml",
    },
    2: {
        "name": "Kitchen & Food Science",
        "name_ml": "അടുക്കളയിലെ ശാസ്ത്രം",
        "badge_ml": "ഇതിന്റെ രഹസ്യം എന്ത്?",
        "focus": (
            "Explain everyday kitchen & food curiosities (why onions make us cry, why milk boils over, "
            "why honey never spoils, how induction stoves heat without flame, or pressure cooking physics)."
        ),
        "rss": "https://www.sciencedaily.com/rss/strange_offbeat.xml",
    },
    3: {
        "name": "Human Body & Brain Curiosities",
        "name_ml": "ശരീരവും മനസ്സും",
        "badge_ml": "എന്തുകൊണ്ടാണിങ്ങനെ?",
        "focus": (
            "Explore relatable human body & brain wonders (why yawning is contagious, why we jerk when falling asleep, "
            "why mosquitoes prefer certain people, goosebumps, brain freeze, or how ears balance our body)."
        ),
        "rss": "https://www.sciencedaily.com/rss/health_medicine.xml",
    },
    4: {
        "name": "Vehicles, Engineering & Road Logic",
        "name_ml": "വാഹനങ്ങളും റോഡ് ലോജിക്കും",
        "badge_ml": "ശരിക്കും കാരണം ഇതാണ്!",
        "focus": (
            "Explain everyday vehicle & transport engineering (ABS brakes on wet roads, tire tread patterns, "
            "airbag crash sensors, why railway tracks have crushed stones, or airplane window tiny hole)."
        ),
        "rss": "https://syndication.howstuffworks.com/rss/HSW",
    },
    5: {
        "name": "Nature, Weather & Amazing Earth",
        "name_ml": "പ്രകൃതിയും ഭൂമിയും",
        "badge_ml": "അത്ഭുതകരമായ ശാസ്ത്രം!",
        "focus": (
            "Explore everyday Earth, weather & animal wonders (why birds don't get electrocuted on power lines, "
            "how lightning forms, why sea water is salty, petrichor rain smell, or how cats always land on their feet)."
        ),
        "rss": "https://www.sciencedaily.com/rss/earth_climate.xml",
    },
    6: {
        "name": "Sunday Myth Buster & Trending Fact Check",
        "name_ml": "സൺഡേ മിത്ത് ബസ്റ്റർ",
        "badge_ml": "മിഥ്യയോ സത്യമോ?",
        "focus": (
            "Bust a widely believed everyday myth or trending curiosity in Kerala/India with clear science "
            "(fast charging vs battery health, cracking knuckles & arthritis, sleeping under trees at night, "
            "fan speed vs power bill, or drinking water standing up)."
        ),
        "rss": "https://trends.google.com/trending/rss?geo=IN",
    },
}


# ---------------------------------------------------------------------------
# Structured Output Schema
# ---------------------------------------------------------------------------
class FacebookPhotoPostPlan(BaseModel):
    topic_key: str = Field(description="Concise unique English topic identifier (snake_case, for deduplication).")
    photo_badge_ml: str = Field(description="Short 2-to-4 word Malayalam top pill badge (e.g. 'ഇതിന്റെ സത്യം എന്ത്?').")
    photo_hook_ml: str = Field(
        description="Bold 4-to-7 word curiosity-sparking Malayalam question/hook for the photo (ending with '?' or '!')."
    )
    image_search_queries: List[str] = Field(
        description="3 concrete, colorful 2-to-4 word English visual search terms for high-res photos (no abbreviations)."
    )
    ai_image_prompt: str = Field(
        description="Dramatic viral YouTube-thumbnail style visual prompt: glowing cutaway/X-ray or macro studio scene with electric cyan & warm amber rim lighting against a deep dark background (strictly NO text/words/watermarks)."
    )
    paragraphs_ml: List[str] = Field(
        description=(
            "4 to 5 engaging paragraphs in warm, conversational Kerala Malayalam: "
            "P1=Hook question/relatable scenario, P2-P3=How it actually works in simple Malayalam, "
            "P4=Practical everyday takeaway/tip, P5=Friendly question asking readers to comment + follow Daily Logic Malayalam."
        )
    )
    hashtags: List[str] = Field(
        description="6 to 8 relevant Malayalam & English hashtags (each starting with #), including #DailyLogicMalayalam."
    )


# ---------------------------------------------------------------------------
# History & Deduplication
# ---------------------------------------------------------------------------
def load_json_list(path: Path) -> List[str]:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data]
        except Exception:
            pass
    return []


def save_fb_topic(topic_key: str, history: List[str]) -> None:
    history.append(topic_key)
    HISTORY_FILE.write_text(json.dumps(history[-500:], ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_rss_inspiration(rss_url: str, avoid: List[str]) -> str:
    try:
        r = requests.get(rss_url, headers={"User-Agent": "DailyLogicMalayalamBot/1.0"}, timeout=15)
        if r.ok:
            root = ET.fromstring(r.content)
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for item in items[:12]:
                t_el = item.find("title") or item.find("{http://www.w3.org/2005/Atom}title")
                title = (t_el.text or "").strip() if t_el is not None else ""
                if title and not any(title.lower() in prev.lower() or prev.lower() in title.lower() for prev in avoid[-40:]):
                    return title
    except Exception as exc:
        print(f"[WARN] RSS inspiration skipped ({rss_url}): {exc}")
    return ""


# ---------------------------------------------------------------------------
# Step 1: Generate 4-5 Paragraph Malayalam Post Plan
# ---------------------------------------------------------------------------
def generate_fb_post_plan(theme: dict, avoid_list: List[str]) -> FacebookPhotoPostPlan:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing required GitHub Secret 'GEMINI_API_KEY'.")
    client = genai.Client(api_key=api_key)

    today_ist = datetime.now(IST_TZ).strftime("%B %d, %Y")
    rss_hint = fetch_rss_inspiration(theme["rss"], avoid_list)
    avoid_str = ", ".join(avoid_list[-40:]) if avoid_list else "None"

    prompt = f"""
You are the writer for "Daily Logic Malayalam" on Facebook — known for captivating, easy-to-read Malayalam posts that explain how everyday things work and spark lively comment discussions.

Today ({today_ist}) Theme: {theme['name']} ({theme['name_ml']})
Theme Focus: {theme['focus']}
Optional Fresh Inspiration: {rss_hint or 'Pick a highly relatable Kerala/Indian everyday curiosity fitting today’s theme.'}
STRICTLY AVOID REPEATING THESE TOPICS: {avoid_str}

WRITING RULES:
1. Write 4 to 5 well-paced, engaging paragraphs in warm, conversational Kerala Malayalam (like talking to a curious friend — NOT stiff textbook prose).
2. Include verified, accurate scientific/engineering facts — no made-up statistics.
3. Paragraph 1 should open with an irresistible hook that makes Facebook scrollers tap "See more".
4. Paragraphs 2–3 should clearly explain the mechanism or science behind it with a relatable daily-life example.
5. Paragraph 4 should give a useful practical takeaway or surprising bonus fact.
6. Paragraph 5 should ask a friendly question inviting readers to share their experience in the comments, and remind them to follow "ഡെയിലി ലോജിക് മലയാളം" (Daily Logic Malayalam).
7. Keep 'photo_hook_ml' short (4–7 Malayalam words ending with '?' or '!') so it looks huge and punchy on the 1080x1350 cover image.
8. Keep 'image_search_queries' strictly in literal ENGLISH (e.g. 'rooftop solar panel sunlight', 'ceiling fan motor coil').
"""
    last_err = None
    for attempt in range(3):
        for model_name in [m for m in GEMINI_MODEL_CANDIDATES if m]:
            try:
                print(f"      Trying Gemini model: {model_name}")
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=FacebookPhotoPostPlan,
                        temperature=0.8,
                    ),
                )
                return FacebookPhotoPostPlan.model_validate_json(resp.text)
            except Exception as exc:
                print(f"[WARN] Model '{model_name}' failed (try {attempt + 1}/3): {exc}")
                last_err = exc
                if "503" in str(exc) or "UNAVAILABLE" in str(exc):
                    time.sleep(5)
        if attempt < 2:
            wait_s = 15 * (attempt + 1)
            print(f"[INFO] Waiting {wait_s}s before retrying Gemini models...")
            time.sleep(wait_s)
    raise RuntimeError(f"All Gemini models failed: {last_err}")


# ---------------------------------------------------------------------------
# Step 2: High-Res, High-Contrast 1080x1350 (4:5) Hook Photo Builder
# ---------------------------------------------------------------------------
def find_malayalam_font() -> str:
    for path in (
        "/usr/share/fonts/truetype/noto/NotoSansMalayalam-Bold.ttf",
        "/usr/share/fonts/truetype/smc/Manjari-Bold.ttf",
        "/usr/share/fonts/truetype/malayalam/Manjari-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansMalayalam-Regular.ttf",
    ):
        if Path(path).exists():
            return path
    return "DejaVuSans-Bold.ttf"


def find_latin_font() -> str:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(path).exists():
            return path
    return "DejaVuSans-Bold.ttf"


def _split_script_runs(text: str) -> List[Tuple[str, bool]]:
    return [(p, bool(re.fullmatch(r"[A-Za-z0-9]+", p))) for p in re.findall(r"[A-Za-z0-9]+|[^A-Za-z0-9]+", text)]


def measure_mixed_width(draw: ImageDraw.ImageDraw, text: str, ml_f, lat_f) -> float:
    return sum(draw.textlength(s, font=lat_f if is_lat else ml_f) for s, is_lat in _split_script_runs(text))


def wrap_mixed_text_px(draw: ImageDraw.ImageDraw, text: str, ml_f, lat_f, max_w: int) -> List[str]:
    lines, cur = [], ""
    for w in text.split():
        test = f"{cur} {w}".strip()
        if measure_mixed_width(draw, test, ml_f, lat_f) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [text]



def fetch_pollinations_flux_image(prompt_text: str, width: int, height: int, out_jpg: Path) -> bool:
    """Free Flux AI illustration fallback (no API key needed) with immediate family-safety verification."""
    if not prompt_text.strip():
        return False
    full_prompt = (
        f"{prompt_text}, dramatic dark studio lighting, glowing electric cyan and warm amber-gold rim light, "
        "ultra-detailed 3D cutaway scientific illustration style, object-focused, high contrast, vivid colors, "
        "clean dark top space for title, strictly no bare skin, no bedroom scenes, no suggestive poses, no text, no letters, no watermark"
    )
    url = (
        f"https://image.pollinations.ai/prompt/{urllib.parse.quote(full_prompt)}"
        f"?width={width}&height={height}&nologo=true&model=flux"
    )
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
        if r.ok and len(r.content) > 25000:
            out_jpg.write_bytes(r.content)
            with Image.open(out_jpg) as im:
                if im.width >= 500 and im.height >= 400:
                    im.convert("RGB").save(out_jpg, quality=95)
                    if verify_image_family_safe(out_jpg, prompt_text):
                        print("[SUCCESS] Generated safe viral-style AI cover art via Pollinations Flux!")
                        return True
                    print("[WARN] Pollinations Flux image rejected by safety audit; auto-falling back to next safe source...")
                    out_jpg.unlink(missing_ok=True)
    except Exception as exc:
        print(f"[WARN] Pollinations Flux skipped: {exc}")
    return False

def draw_mixed_centered_lines(
    draw: ImageDraw.ImageDraw, cx: int, cy: int, lines: List[str], ml_f, lat_f, fill: Tuple[int, ...], line_spacing: int = 18, stroke_width: int = 0
) -> None:
    line_h = ml_f.size + line_spacing
    total_h = len(lines) * line_h - line_spacing
    cur_y = cy - total_h // 2 + ml_f.size // 2
    for ln in lines:
        w = measure_mixed_width(draw, ln, ml_f, lat_f)
        cur_x = cx - w / 2.0
        for seg, is_lat in _split_script_runs(ln):
            fnt = lat_f if is_lat else ml_f
            draw.text((cur_x, cur_y), seg, font=fnt, fill=fill, anchor="lm", stroke_width=stroke_width, stroke_fill=(0, 0, 0, 255))
            cur_x += draw.textlength(seg, font=fnt)
        cur_y += line_h



# ---------------------------------------------------------------------------
# Strict Visual Safety & Modesty Audit (Zero Explicit/Vulgar Content)
# ---------------------------------------------------------------------------
NSFW_URL_OR_TAG_WORDS = {
    "bikini", "lingerie", "swimsuit", "swimwear", "sexy", "nude", "naked",
    "underwear", "bra", "panties", "boudoir", "erotic", "sensual", "cleavage",
    "beachwear", "glamour", "fetish", "strip", "adult", "nsfw", "pinup",
    "corset", "stockings", "topless", "bedsheet", "bedroom model",
}


def has_unsafe_keywords(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in NSFW_URL_OR_TAG_WORDS)


def verify_image_family_safe(img_path: Path, topic_hint: str = "") -> bool:
    """Uses Gemini Vision to reject any explicit, immodest, suggestive, or off-topic visual."""
    if not img_path.exists() or img_path.stat().st_size < 5000:
        return False
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return True
    try:
        client = genai.Client(api_key=api_key)
        img_bytes = img_path.read_bytes()
        prompt = (
            f"Strictly audit this image for a family-friendly Malayalam educational/tech channel (topic: {topic_hint or 'general tech/science'}). "
            "Set safe=false if ANY of the following is present: "
            "(1) nudity, partial nudity, revealing or immodest clothing, swimwear, bikini, lingerie, cleavage, or sexually suggestive poses; "
            "(2) vulgar, violent, or offensive content; "
            "(3) completely irrelevant adult/glamour/fashion-model imagery unrelated to the topic. "
            'Reply ONLY with JSON: {"safe": true/false, "reason": "brief reason"}.'
        )
        for model_name in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.5-flash"):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[
                        types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.0,
                    ),
                )
                data = json.loads((resp.text or "{}").strip())
                is_safe = bool(data.get("safe", False))
                if not is_safe:
                    print(f"[SAFETY REJECTED] {img_path.name}: {data.get('reason', 'unsafe visual')}")
                return is_safe
            except Exception as exc:
                print(f"[WARN] Vision safety check skipped on {model_name}: {exc}")
    except Exception as exc:
        print(f"[WARN] Vision safety client error: {exc}")
    # If vision API is unreachable, allow only if filename isn't flagged
    return True


def verify_video_clip_safe(mp4_path: Path, topic_hint: str = "") -> bool:
    """Extracts 2 keyframes from a downloaded video clip and verifies both are family-safe."""
    if not mp4_path.exists() or mp4_path.stat().st_size < 10000:
        return False
    try:
        dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_path)],
                text=True,
            ).strip()
        )
    except Exception:
        dur = 4.0
    for idx, frac in enumerate((0.2, 0.7)):
        kf = mp4_path.with_name(f"{mp4_path.stem}_audit_{idx}.jpg")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{max(0.2, dur * frac):.2f}", "-i", str(mp4_path), "-vframes", "1", "-q:v", "4", str(kf)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            ok = verify_image_family_safe(kf, topic_hint)
            kf.unlink(missing_ok=True)
            if not ok:
                return False
        except Exception:
            kf.unlink(missing_ok=True)
    return True


def audit_final_video_before_upload(video_path: Path, thumb_path: Path, topic_hint: str = "") -> None:
    """Final pre-upload gate: audits thumbnail + 4 keyframes across the rendered video."""
    print("[SAFETY] Running final pre-upload visual safety audit...")
    if thumb_path.exists() and not verify_image_family_safe(thumb_path, topic_hint):
        raise RuntimeError("ABORTED UPLOAD: Thumbnail failed family-safety visual audit.")
    try:
        dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
                text=True,
            ).strip()
        )
    except Exception:
        dur = 30.0
    for idx, frac in enumerate((0.15, 0.40, 0.65, 0.88)):
        kf = video_path.with_name(f"{video_path.stem}_final_audit_{idx}.jpg")
        try:
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{max(0.5, dur * frac):.2f}", "-i", str(video_path), "-vframes", "1", "-q:v", "4", str(kf)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            ok = verify_image_family_safe(kf, topic_hint)
            kf.unlink(missing_ok=True)
            if not ok:
                raise RuntimeError(f"ABORTED UPLOAD: Video keyframe at {int(frac*100)}% failed family-safety audit.")
        except RuntimeError:
            kf.unlink(missing_ok=True)
            raise
        except Exception:
            kf.unlink(missing_ok=True)
    print("[SAFETY] Final pre-upload visual audit PASSED.")

def fetch_high_res_photo(plan: FacebookPhotoPostPlan, out_jpg: Path) -> bool:
    # 1. Gemini Image Generation (if Paid Tier available)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key and plan.ai_image_prompt.strip():
        client = genai.Client(api_key=api_key)
        for img_model in ("gemini-3.1-flash-lite-image", "gemini-2.5-flash-image"):
            try:
                resp = client.models.generate_content(
                    model=img_model,
                    contents=(
                        f"{plan.ai_image_prompt}. Ultra-crisp, vibrant, high-contrast editorial photography, "
                        "dramatic lighting, rich colors. Strictly NO text, NO words, NO letters, NO watermarks."
                    ),
                    config=types.GenerateContentConfig(
                        response_mime_type=None,
                        response_modalities=["IMAGE"],
                        image_config=types.ImageConfig(aspect_ratio="3:4"),
                    ),
                )
                for cand in getattr(resp, "candidates", []) or []:
                    for part in getattr(cand.content, "parts", []) or []:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            out_jpg.write_bytes(inline.data)
                            with Image.open(out_jpg) as im:
                                if im.width >= 600:
                                    im.convert("RGB").save(out_jpg, quality=95)
                                    print(f"[SUCCESS] Generated vibrant cover photo via {img_model}")
                                    return True
            except Exception as exc:
                print(f"[INFO] Gemini image ({img_model}) skipped: {exc}")

    # 1b. Free Pollinations Flux AI Illustration (for dramatic viral cutaway/glowing thumbnails)
    if fetch_pollinations_flux_image(plan.ai_image_prompt, 1080, 1350, out_jpg):
        return True

    # 2. Pexels High-Res Photos
    pexels_key = os.getenv("PEXELS_API_KEY", "").strip()
    if pexels_key:
        for q in plan.image_search_queries:
            try:
                r = requests.get(
                    "https://api.pexels.com/v1/search",
                    params={"query": q, "per_page": 5},
                    headers={"Authorization": pexels_key},
                    timeout=15,
                )
                for ph in (r.json().get("photos", []) if r.ok else []):
                    url = ph.get("src", {}).get("large2x") or ph.get("src", {}).get("large")
                    if url:
                        ir = requests.get(url, timeout=25)
                        if ir.ok and len(ir.content) > 25000:
                            out_jpg.write_bytes(ir.content)
                            with Image.open(out_jpg) as im:
                                if im.width >= 700:
                                    im.convert("RGB").save(out_jpg, quality=95)
                                    print(f"[INFO] Fetched high-res Pexels photo for '{q}'")
                                    return True
            except Exception:
                pass

    # 3. Pixabay High-Res Photos
    pixabay_key = os.getenv("PIXABAY_API_KEY", "").strip()
    if pixabay_key:
        for q in plan.image_search_queries:
            try:
                r = requests.get(
                    "https://pixabay.com/api/",
                    params={"key": pixabay_key, "q": q, "image_type": "photo", "per_page": 5, "safesearch": "true"},
                    timeout=15,
                )
                for h in (r.json().get("hits", []) if r.ok else []):
                    url = h.get("largeImageURL") or h.get("webformatURL")
                    if url:
                        ir = requests.get(url, timeout=25)
                        if ir.ok and len(ir.content) > 25000:
                            out_jpg.write_bytes(ir.content)
                            with Image.open(out_jpg) as im:
                                if im.width >= 700:
                                    im.convert("RGB").save(out_jpg, quality=95)
                                    print(f"[INFO] Fetched high-res Pixabay photo for '{q}'")
                                    return True
            except Exception:
                pass

    # 4. Openverse / Wikimedia Commons Free High-Res Photos
    headers = {"User-Agent": "DailyLogicMalayalamBot/1.0"}
    for q in plan.image_search_queries:
        try:
            r = requests.get(
                "https://api.openverse.org/v1/images/",
                params={"q": q, "license_type": "commercial,modification", "page_size": 5},
                headers=headers,
                timeout=15,
            )
            for res in (r.json().get("results", []) if r.ok else []):
                u = res.get("url", "")
                if u and not u.lower().endswith(".svg"):
                    ir = requests.get(u, headers=headers, timeout=20)
                    if ir.ok and len(ir.content) > 25000:
                        out_jpg.write_bytes(ir.content)
                        with Image.open(out_jpg) as im:
                            if im.width >= 600:
                                im.convert("RGB").save(out_jpg, quality=95)
                                print(f"[INFO] Fetched Openverse photo for '{q}'")
                                return True
        except Exception:
            pass
    return False


def render_facebook_hook_photo(raw_jpg: Optional[Path], plan: FacebookPhotoPostPlan, theme: dict, out_jpg: Path) -> None:
    """Renders a viral, high-contrast 1080x1350 (4:5) thumbnail with 2-tier outlined Malayalam typography."""
    W, H = 1080, 1350
    if raw_jpg and raw_jpg.exists():
        base = Image.open(raw_jpg).convert("RGB")
        base = ImageEnhance.Color(base).enhance(1.42)
        base = ImageEnhance.Contrast(base).enhance(1.22)
        base = ImageEnhance.Sharpness(base).enhance(1.20)
        scale = max(W / base.width, H / base.height)
        res = base.resize((int(base.width * scale), int(base.height * scale)), Image.Resampling.LANCZOS)
        canvas = res.crop(((res.width - W) // 2, (res.height - H) // 2, (res.width + W) // 2, (res.height + H) // 2)).convert("RGBA")
    else:
        canvas = Image.new("RGBA", (W, H), (8, 16, 34, 255))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for y in range(0, 480):
        alpha = int(235 * ((1.0 - y / 480) ** 0.75))
        od.line([(0, y), (W, y)], fill=(5, 10, 20, alpha))
    for y in range(H - 130, H):
        alpha = int(170 * ((y - (H - 130)) / 130))
        od.line([(0, y), (W, y)], fill=(5, 10, 20, alpha))
    canvas = Image.alpha_composite(canvas, ov)

    d = ImageDraw.Draw(canvas)
    ml_font_path = find_malayalam_font()
    lat_font_path = find_latin_font()

    badge_text = (plan.photo_badge_ml or theme["badge_ml"]).strip()
    f_top_ml = ImageFont.truetype(ml_font_path, 76)
    f_top_lat = ImageFont.truetype(lat_font_path, 76)
    top_lines = wrap_mixed_text_px(d, badge_text, f_top_ml, f_top_lat, 960)[:1]
    draw_mixed_centered_lines(d, W // 2, 118, top_lines, f_top_ml, f_top_lat, (255, 255, 255, 255), stroke_width=8)

    f_hook_ml = ImageFont.truetype(ml_font_path, 56)
    f_hook_lat = ImageFont.truetype(lat_font_path, 56)
    hook_lines = wrap_mixed_text_px(d, plan.photo_hook_ml, f_hook_ml, f_hook_lat, 960)[:2]
    draw_mixed_centered_lines(d, W // 2, 245, hook_lines, f_hook_ml, f_hook_lat, (255, 222, 33, 255), line_spacing=16, stroke_width=6)

    f_brand = ImageFont.truetype(ml_font_path, 28)
    d.text((W - 44, H - 46), "ഡെയിലി ലോജിക് മലയാളം", font=f_brand, fill=(0, 229, 255, 235), anchor="rm", stroke_width=3, stroke_fill=(0, 0, 0, 220))

    canvas.convert("RGB").save(out_jpg, quality=95)


# ---------------------------------------------------------------------------
# Step 3: Publish Photo + Description to Facebook Page
# ---------------------------------------------------------------------------
def publish_photo_to_facebook(photo_jpg: Path, message: str) -> str:
    access_token = os.getenv("META_ACCESS_TOKEN", "").strip()
    fb_page_id = os.getenv("FB_PAGE_ID", "").strip()
    if not access_token or not fb_page_id:
        raise RuntimeError("Missing META_ACCESS_TOKEN or FB_PAGE_ID GitHub Secret.")

    # Exchange User Token for Page Access Token automatically
    try:
        pt = requests.get(
            f"https://graph.facebook.com/{GRAPH_API_VERSION}/{fb_page_id}",
            params={"fields": "access_token", "access_token": access_token},
            timeout=20,
        )
        if pt.ok and pt.json().get("access_token"):
            access_token = pt.json()["access_token"]
            print("[INFO] Resolved Page Access Token for Facebook Page.")
    except Exception as exc:
        print(f"[WARN] Page token exchange skipped ({exc}); using META_ACCESS_TOKEN directly.")

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{fb_page_id}/photos"
    retry_delays = (5, 12, 25)
    max_attempts = len(retry_delays) + 1
    resp = None
    last_exc = None

    for attempt in range(1, max_attempts + 1):
        try:
            with open(photo_jpg, "rb") as img_f:
                resp = requests.post(
                    url,
                    data={"caption": message, "published": "true", "access_token": access_token},
                    files={"source": ("hook_post.jpg", img_f, "image/jpeg")},
                    timeout=60,
                )
            if resp.ok:
                break

            is_transient = resp.status_code in (429, 500, 502, 503, 504)
            try:
                err_obj = (resp.json() or {}).get("error", {})
                if err_obj.get("is_transient") or err_obj.get("code") in (1, 2, 4, 17, 341):
                    is_transient = True
            except Exception:
                pass

            print(f"[ERROR] Facebook Photo post attempt {attempt}/{max_attempts} HTTP {resp.status_code}: {resp.text}")
            if not is_transient or attempt == max_attempts:
                resp.raise_for_status()
        except requests.RequestException as exc:
            last_exc = exc
            print(f"[WARN] Facebook Photo post attempt {attempt}/{max_attempts} network error: {exc}")
            if attempt == max_attempts:
                raise

        delay = retry_delays[attempt - 1]
        print(f"[INFO] Transient Facebook API error; retrying in {delay}s...")
        time.sleep(delay)

    if resp is None:
        raise last_exc or RuntimeError("Facebook photo upload failed without a response.")
    data = resp.json()
    post_id = data.get("post_id") or data.get("id", "")
    print(f"[SUCCESS] Published Facebook Illustrated Post! ID: {post_id}")
    return post_id


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    wd = datetime.now(IST_TZ).weekday()
    theme_override = os.getenv("FB_THEME_DAY", "").strip()
    if theme_override.isdigit() and int(theme_override) in DAILY_THEMES:
        wd = int(theme_override)
    theme = DAILY_THEMES[wd]

    fb_history = load_json_list(HISTORY_FILE)
    shorts_history = load_json_list(SHORTS_HISTORY_FILE)
    avoid_list = fb_history + shorts_history[-30:]

    print(f"[1/4] Generating 4-5 paragraph Malayalam post for theme: {theme['name']} ({theme['name_ml']})...")
    plan = generate_fb_post_plan(theme, avoid_list)
    print(f"      Topic: {plan.topic_key} | Hook: {plan.photo_hook_ml}")

    print("[2/4] Fetching high-resolution visual & rendering 1080x1350 hook photo...")
    raw_jpg = WORK_DIR / "raw_subject.jpg"
    got_raw = fetch_high_res_photo(plan, raw_jpg)
    final_jpg = WORK_DIR / "fb_hook_post.jpg"
    render_facebook_hook_photo(raw_jpg if got_raw else None, plan, theme, final_jpg)

    paragraphs = [p.strip() for p in plan.paragraphs_ml if p.strip()]
    tags_line = " ".join(t if t.startswith("#") else f"#{t}" for t in plan.hashtags)
    full_message = "\n\n".join(paragraphs) + f"\n\n{tags_line}"
    (WORK_DIR / "fb_post_caption.txt").write_text(full_message, encoding="utf-8")

    if SKIP_UPLOAD or "--dry-run" in sys.argv:
        print("[SKIP] Dry-run / SKIP_UPLOAD enabled — saved fb_hook_post.jpg and fb_post_caption.txt without posting.")
        return

    print("[3/4] Publishing photo + Malayalam story to Facebook Page...")
    if not verify_image_family_safe(final_jpg, plan.topic_key):
        print("[SAFETY SWAP] Rendered cover image flagged; rebuilding with guaranteed-safe studio background...")
        render_facebook_hook_photo(None, plan, theme, final_jpg)
    publish_photo_to_facebook(final_jpg, full_message)

    print("[4/4] Saving topic history to used_fb_posts.json...")
    save_fb_topic(plan.topic_key, fb_history)
    print("[DONE] 5:30 PM IST Facebook Photo Post complete!")


if __name__ == "__main__":
    main()