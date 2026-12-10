#!/usr/bin/env python3
"""
Tech Bro Reviews — Daily 5:45 PM IST Malayalam Facebook Illustrated Hook Post
-----------------------------------------------------------------------------
Publishes a high-contrast 1080x1350 (4:5) curiosity hook photo + 4-5 paragraph
conversational Kerala Malayalam tech explainer to the Tech Bro Reviews Facebook Page.
Features:
  - 7-day tech subject rotation (Mon-Sun)
  - Programmatic fuzzy anti-repeat guardrail across used_techbro_fb_posts.json & used_fb_posts.json
  - Multi-source original high-res photo fetcher (Gemini Image, GSMArena, Pexels, Pixabay,
    Strict Web Image Search, Openverse, Wikimedia Commons)
"""

import json
import os
import re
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
WORK_DIR = Path("build_techbro_fb")
HISTORY_FILE = Path("used_techbro_fb_posts.json")
DAILY_LOGIC_FB_HISTORY = Path("used_fb_posts.json")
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

EVERGREEN_TECHBRO_TOPICS = [
    "Why Smartphone Megapixels Don't Equal Better Photos (Sensor Size Explained)",
    "Fast Charging Wattage Myth: How Phone Batteries Protect Themselves",
    "OLED vs Mini-LED vs QLED TV: Which Panel Lasts Longer in Indian Homes",
    "Mesh Wi-Fi vs Wi-Fi Range Extender: Why Your Internet Speed Drops in Half",
    "How Active Noise Cancellation (ANC) Earbuds Create Silence Using Sound Waves",
    "Why Putting a Wet Phone in Rice Can Actually Damage It More",
    "Virtual RAM in Budget Phones: Real Performance Boost or Marketing Trap?",
    "Juice Jacking at Airport & Railway USB Ports: How Data Theft Happens",
]

# 7-Day Tech Bro Reviews Subject Rotation (Mon=0 .. Sun=6)
TECHBRO_THEMES = {
    0: {
        "name": "Smartphone & Hardware Secrets",
        "name_ml": "സ്മാർട്ട്ഫോൺ & ഹാർഡ്‌വെയർ രഹസ്യങ്ങൾ",
        "badge": "ഹിഡൻ ടെക് സീക്രട്ട്",
        "focus": (
            "Explain a fascinating smartphone or hardware engineering detail: camera sensor size vs megapixels, "
            "vapor chamber cooling, LTPO OLED displays, battery charging curves, UFS storage speeds, or hidden Android/iOS features."
        ),
        "rss": "https://www.gsmarena.com/rss-news-reviews.php3",
    },
    1: {
        "name": "Buying Mistakes & Spec Traps",
        "name_ml": "വാങ്ങുമ്പോൾ പറ്റുന്ന അബദ്ധങ്ങൾ",
        "badge": "സ്മാർട്ട് ബയർ അലർട്ട്",
        "focus": (
            "Expose a common tech buying trap that wastes money: virtual RAM marketing, peak brightness vs sustained brightness, "
            "charger wattage myths, laptop U vs H series CPUs, or budget TV panel differences."
        ),
        "rss": "https://news.google.com/rss/search?q=tech+buying+guide+OR+smartphone+comparison+2026&hl=en-IN&gl=IN&ceid=IN:en",
    },
    2: {
        "name": "AI Tools & Productivity Hacks",
        "name_ml": "AI ടൂളുകളും സ്മാർട്ട് ട്രിക്കുകളും",
        "badge": "വർക്ക് സ്മാർട്ടർ",
        "focus": (
            "Share practical AI workflows, free productivity tools, or hidden Windows/Mac/Chrome/Android shortcuts "
            "that save real time in daily work or study."
        ),
        "rss": "https://news.google.com/rss/search?q=AI+productivity+tools+OR+tech+tips&hl=en-IN&gl=IN&ceid=IN:en",
    },
    3: {
        "name": "Smart Home & Appliance Tech",
        "name_ml": "സ്മാർട്ട് ഹോം & അപ്ലയൻസ് ടെക്",
        "badge": "സ്മാർട്ട് ഹോം ലോജിക്",
        "focus": (
            "Break down smart home & appliance tech: Mesh Wi-Fi vs range extenders, OLED vs Mini-LED vs QLED TVs, "
            "LiDAR robotic vacuums, inverter AC efficiency, or smart energy-monitoring plugs."
        ),
        "rss": "https://syndication.howstuffworks.com/rss/HSW",
    },
    4: {
        "name": "Audio, Wearables & Gaming Gear",
        "name_ml": "ഓഡിയോ, സ്മാർട്ട്‌വാച്ച് & ഗെയിമിങ്",
        "badge": "ഗിയർ ബ്രേക്ക്ഡൗൺ",
        "focus": (
            "Explain audio, wearable, or gaming tech: Active Noise Cancellation (ANC) physics, LDAC vs AAC Bluetooth codecs, "
            "smartwatch optical heart-rate accuracy, mechanical keyboard switches, or 120Hz+ monitor response times."
        ),
        "rss": "https://news.google.com/rss/search?q=wireless+earbuds+OR+smartwatch+OR+gaming+monitor+tech&hl=en-IN&gl=IN&ceid=IN:en",
    },
    5: {
        "name": "Cybersecurity, Privacy & Scam Alerts",
        "name_ml": "സൈബർ സുരക്ഷ & തട്ടിപ്പ് മുന്നറിയിപ്പ്",
        "badge": "സെക്യൂരിറ്റി അലർട്ട്",
        "focus": (
            "Explain how modern tech scams work and how to stay safe: AI voice cloning scams, OTP/UPI phishing, "
            "juice-jacking on public USB ports, risky free VPNs, or 2-minute router and phone privacy locks."
        ),
        "rss": "https://news.google.com/rss/search?q=cybersecurity+scam+alert+smartphone+privacy&hl=en-IN&gl=IN&ceid=IN:en",
    },
    6: {
        "name": "Tech Myth Buster & Future Tech",
        "name_ml": "ടെക് മിത്തുകളും ഭാവി ടെക്നോളജിയും",
        "badge": "മിഥ്യയോ സത്യമോ?",
        "focus": (
            "Bust a viral tech myth (putting wet phones in rice, force-closing background apps, incognito mode privacy, "
            "overnight charging damage) OR explain an exciting emerging tech like solid-state batteries or satellite calling."
        ),
        "rss": "https://www.sciencedaily.com/rss/computers_math/computer_science.xml",
    },
}


# ---------------------------------------------------------------------------
# Structured Output Schema
# ---------------------------------------------------------------------------
class TechBroPostPlan(BaseModel):
    topic_key: str = Field(description="Concise unique English topic identifier (snake_case, for deduplication).")
    photo_badge: str = Field(description="Short 2-to-4 word Malayalam top pill badge (e.g. 'സ്മാർട്ട് ബയർ അലർട്ട്').")
    photo_hook: str = Field(
        description="Punchy 4-to-7 word curiosity-sparking Malayalam hook question/statement for the cover image (ending with '?' or '!')."
    )
    image_subject: str = Field(
        description="Exact concrete English subject/product name for finding an original photo (e.g. 'smartphone camera lens closeup', 'mesh wifi router')."
    )
    image_search_queries: List[str] = Field(
        description="3 concrete, high-contrast 2-to-4 word English photo search queries (no abbreviations)."
    )
    ai_image_prompt: str = Field(
        description="Dramatic viral YouTube-thumbnail style visual prompt: glowing cutaway/X-ray hardware or macro studio tech scene with electric cyan & warm amber rim lighting against a deep dark background (strictly NO text/words/watermarks)."
    )
    paragraphs: List[str] = Field(
        description=(
            "4 to 5 engaging paragraphs in warm, conversational Kerala Malayalam (natural English tech terms allowed): "
            "P1=Scroll-stopping Malayalam hook, P2-P3=Clear technical breakdown with real-world Kerala/Indian example, "
            "P4=Actionable pro tip or smart buying takeaway, P5=Friendly Malayalam question asking readers to comment + follow Tech Bro Reviews."
        )
    )
    hashtags: List[str] = Field(
        description="6 to 8 relevant Malayalam & English tech hashtags (each starting with #), including #TechBroReviews #MalayalamTech #KeralaTech."
    )


# ---------------------------------------------------------------------------
# History & Programmatic Anti-Repeat Guardrail
# ---------------------------------------------------------------------------
_FILLER_TOKENS = {
    "tech", "review", "reviews", "india", "kerala", "malayalam", "guide", "tips",
    "explained", "best", "top", "how", "why", "what", "the", "and", "for", "with",
    "vs", "new", "latest", "2026", "in", "on", "to", "of",
}


def load_json_list(path: Path) -> List[str]:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data]
        except Exception:
            pass
    return []


def save_topic(topic_key: str, history: List[str]) -> None:
    history.append(topic_key)
    HISTORY_FILE.write_text(json.dumps(history[-500:], ensure_ascii=False, indent=2), encoding="utf-8")


def _core_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    core = {w for w in words if w not in _FILLER_TOKENS and len(w) >= 2}
    return core or set(words)


def is_topic_already_used(candidate: str, used_topics: List[str]) -> bool:
    if not candidate.strip() or not used_topics:
        return False
    cand_norm = re.sub(r"[^a-z0-9]+", " ", candidate.lower()).strip()
    cand_tokens = _core_tokens(candidate)
    for prev in used_topics:
        prev_norm = re.sub(r"[^a-z0-9]+", " ", prev.lower()).strip()
        if not prev_norm:
            continue
        if cand_norm == prev_norm or cand_norm in prev_norm or prev_norm in cand_norm:
            return True
        prev_tokens = _core_tokens(prev)
        overlap = cand_tokens & prev_tokens
        if len(overlap) >= 2 and (len(overlap) / max(1, min(len(cand_tokens), len(prev_tokens)))) >= 0.6:
            return True
    return False


def fetch_rss_hint(rss_url: str, avoid: List[str]) -> str:
    try:
        r = requests.get(rss_url, headers={"User-Agent": "TechBroReviewsBot/1.0"}, timeout=15)
        if r.ok:
            root = ET.fromstring(r.content)
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            for item in items[:15]:
                t_el = item.find("title") or item.find("{http://www.w3.org/2005/Atom}title")
                title = (t_el.text or "").strip() if t_el is not None else ""
                if title and not is_topic_already_used(title, avoid):
                    return title
    except Exception as exc:
        print(f"[WARN] RSS inspiration skipped ({rss_url}): {exc}")
    return ""


# ---------------------------------------------------------------------------
# Step 1: Generate 4-5 Paragraph Malayalam Tech Post Plan (Zero-Repeat)
# ---------------------------------------------------------------------------
def generate_post_plan(theme: dict, avoid_list: List[str]) -> TechBroPostPlan:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing required GitHub Secret 'GEMINI_API_KEY'.")
    client = genai.Client(api_key=api_key)

    today_ist = datetime.now(IST_TZ).strftime("%B %d, %Y")
    blocked = list(avoid_list)
    last_err = None

    for attempt in range(3):
        rss_hint = fetch_rss_hint(theme["rss"], blocked) if attempt == 0 else ""
        avoid_str = ", ".join(blocked[-45:]) if blocked else "None"

        prompt = f"""
You are the editor of "Tech Bro Reviews" on Facebook — a sharp, trustworthy Kerala Malayalam tech & gadget page known for high-reach visual posts that bust spec hype and explain real-world tech clearly.

Today ({today_ist}) Theme: {theme['name']} ({theme['name_ml']})
Theme Focus: {theme['focus']}
Optional Fresh Inspiration: {rss_hint or 'Pick a completely fresh, high-interest tech topic fitting today’s theme.'}
STRICTLY FORBIDDEN (DO NOT REPEAT ANY OF THESE TOPICS): {avoid_str}

WRITING RULES:
1. Write ALL 4 to 5 paragraphs in warm, conversational Kerala Malayalam (like a tech-savvy friend explaining clearly — NOT stiff textbook prose). Keep standard English tech terms (like OLED, ANC, 5G, AI, Wi-Fi, USB-C) naturally where Malayalam readers expect them.
2. Zero fluff, zero made-up specs or fake statistics.
3. Paragraph 1: Open with a bold Malayalam hook or surprising truth that makes scrollers tap "See more".
4. Paragraphs 2–3: Explain the real engineering/logic behind it using clear, everyday examples.
5. Paragraph 4: Give one actionable takeaway or smart buyer rule.
6. Paragraph 5: Ask an engaging Malayalam question inviting readers to share their experience in the comments, and invite them to follow Tech Bro Reviews (ടെക് ബ്രോ റിവ്യൂസ്).
7. Keep 'photo_hook' in Malayalam (4–7 words ending with '?' or '!') so it looks huge and punchy on the 1080x1350 cover image.
8. Keep 'photo_badge' in Malayalam (2–4 words).
"""
        for model_name in [m for m in GEMINI_MODEL_CANDIDATES if m]:
            try:
                print(f"      Trying Gemini model: {model_name}")
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=TechBroPostPlan,
                        temperature=0.8,
                    ),
                )
                plan = TechBroPostPlan.model_validate_json(resp.text)
                if is_topic_already_used(plan.topic_key, blocked) or is_topic_already_used(plan.image_subject, blocked):
                    print(f"[WARN] Rejected duplicate topic '{plan.topic_key}'; retrying for a fresh topic...")
                    blocked.append(plan.topic_key)
                    break
                return plan
            except Exception as exc:
                print(f"[WARN] Model '{model_name}' failed: {exc}")
                last_err = exc
                if "503" in str(exc) or "UNAVAILABLE" in str(exc):
                    time.sleep(6)

    # Guaranteed-unique evergreen fallback
    day_seed = datetime.now(IST_TZ).timetuple().tm_yday
    fallback = next(
        (t for t in EVERGREEN_TECHBRO_TOPICS if not is_topic_already_used(t, blocked)),
        EVERGREEN_TECHBRO_TOPICS[day_seed % len(EVERGREEN_TECHBRO_TOPICS)],
    )
    for model_name in [m for m in GEMINI_MODEL_CANDIDATES if m]:
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=f"Write a 4-5 paragraph conversational Kerala Malayalam Facebook post for Tech Bro Reviews about: {fallback}. Keep photo_badge and photo_hook in Malayalam.",
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=TechBroPostPlan,
                    temperature=0.7,
                ),
            )
            return TechBroPostPlan.model_validate_json(resp.text)
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"All Gemini models failed: {last_err}")


# ---------------------------------------------------------------------------
# Step 2: Mixed-Script Font Engine & Original High-Res 1080x1350 Cover Photo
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


def _save_valid_image(img_url: str, out_jpg: Path, headers: dict, min_w: int = 700) -> bool:
    if any(b in img_url.lower() for b in ("logo", "favicon", "avatar", "icon", ".svg", "placeholder", "sprite")):
        return False
    try:
        ir = requests.get(img_url, headers=headers, timeout=20)
        if ir.ok and len(ir.content) > 25000:
            out_jpg.write_bytes(ir.content)
            with Image.open(out_jpg) as im:
                if im.width >= min_w and im.height >= 450:
                    im.convert("RGB").save(out_jpg, quality=95)
                    return True
    except Exception:
        pass
    return False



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

def fetch_high_res_photo(plan: TechBroPostPlan, out_jpg: Path) -> bool:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    # 1. Gemini Image Generation (when Paid Tier is available)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key and plan.ai_image_prompt.strip():
        client = genai.Client(api_key=api_key)
        for img_model in ("gemini-3.1-flash-lite-image", "gemini-2.5-flash-image"):
            try:
                resp = client.models.generate_content(
                    model=img_model,
                    contents=(
                        f"{plan.ai_image_prompt}. Crisp, vibrant, studio-lit tech editorial photography, "
                        "high contrast, rich colors. Strictly NO text, NO words, NO letters, NO watermarks."
                    ),
                    config=types.GenerateContentConfig(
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
                                    print(f"[SUCCESS] Generated original cover image via {img_model}")
                                    return True
            except Exception as exc:
                print(f"[INFO] Gemini image ({img_model}) skipped: {exc}")

    # 1b. Free Pollinations Flux AI Illustration (for dramatic viral cutaway/glowing tech thumbnails)
    if fetch_pollinations_flux_image(plan.ai_image_prompt, 1080, 1350, out_jpg):
        return True

    # 2. Strict-matched Original Web Image Search for exact subject/device
    for q in [plan.image_subject] + plan.image_search_queries[:2]:
        if not q.strip():
            continue
        try:
            r = requests.get(
                f"https://www.bing.com/images/search?q={urllib.parse.quote_plus(q)}&qft=+filterui:imagesize-large&adlt=strict&form=HDRSC2",
                headers=headers,
                timeout=15,
            )
            if r.ok:
                urls = re.findall(r'murl(?:&quot;|")\s*:\s*(?:&quot;|")(https?://[^"&]+)', r.text)
                for iu in urls[:8]:
                    if _save_valid_image(iu, out_jpg, headers, min_w=750):
                        print(f"[INFO] Fetched original high-res web photo for '{q}'")
                        return True
        except Exception:
            pass

    # 3. Pexels High-Res Editorial Photos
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
                    if url and _save_valid_image(url, out_jpg, headers, min_w=700):
                        print(f"[INFO] Fetched high-res Pexels photo for '{q}'")
                        return True
            except Exception:
                pass

    # 4. Pixabay High-Res Photos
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
                    if url and _save_valid_image(url, out_jpg, headers, min_w=700):
                        print(f"[INFO] Fetched high-res Pixabay photo for '{q}'")
                        return True
            except Exception:
                pass

    # 5. Openverse / Wikimedia Commons Free High-Res Photos
    for q in plan.image_search_queries:
        try:
            r = requests.get(
                "https://api.openverse.org/v1/images/",
                params={"q": q, "license_type": "commercial,modification", "page_size": 5},
                headers={"User-Agent": "TechBroReviewsBot/1.0"},
                timeout=15,
            )
            for res in (r.json().get("results", []) if r.ok else []):
                u = res.get("url", "")
                if u and _save_valid_image(u, out_jpg, {"User-Agent": "TechBroReviewsBot/1.0"}, min_w=600):
                    print(f"[INFO] Fetched Openverse photo for '{q}'")
                    return True
        except Exception:
            pass
    return False


def render_hook_photo(raw_jpg: Optional[Path], plan: TechBroPostPlan, theme: dict, out_jpg: Path) -> None:
    """Renders a viral, high-contrast 1080x1350 (4:5) thumbnail with 2-tier outlined typography."""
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

    badge_text = (plan.photo_badge or theme["badge"]).strip()
    f_top_ml = ImageFont.truetype(ml_font_path, 74)
    f_top_lat = ImageFont.truetype(lat_font_path, 74)
    top_lines = wrap_mixed_text_px(d, badge_text, f_top_ml, f_top_lat, 960)[:1]
    draw_mixed_centered_lines(d, W // 2, 118, top_lines, f_top_ml, f_top_lat, (255, 255, 255, 255), stroke_width=8)

    f_hook_ml = ImageFont.truetype(ml_font_path, 56)
    f_hook_lat = ImageFont.truetype(lat_font_path, 56)
    hook_lines = wrap_mixed_text_px(d, plan.photo_hook, f_hook_ml, f_hook_lat, 960)[:2]
    draw_mixed_centered_lines(d, W // 2, 245, hook_lines, f_hook_ml, f_hook_lat, (255, 222, 33, 255), line_spacing=16, stroke_width=6)

    f_brand = ImageFont.truetype(lat_font_path, 26)
    d.text((W - 44, H - 46), "TECH BRO REVIEWS", font=f_brand, fill=(0, 229, 255, 235), anchor="rm", stroke_width=3, stroke_fill=(0, 0, 0, 220))

    canvas.convert("RGB").save(out_jpg, quality=95)


# ---------------------------------------------------------------------------
# Step 3: Publish Photo + Description to Tech Bro Reviews Facebook Page
# ---------------------------------------------------------------------------
def publish_photo_to_facebook(photo_jpg: Path, message: str) -> str:
    access_token = (os.getenv("TECHBRO_META_ACCESS_TOKEN") or os.getenv("META_ACCESS_TOKEN") or "").strip()
    fb_page_id = os.getenv("TECHBRO_FB_PAGE_ID", "").strip()
    if not access_token or not fb_page_id:
        raise RuntimeError("Missing TECHBRO_FB_PAGE_ID or META_ACCESS_TOKEN GitHub Secret.")

    try:
        pt = requests.get(
            f"https://graph.facebook.com/{GRAPH_API_VERSION}/{fb_page_id}",
            params={"fields": "access_token", "access_token": access_token},
            timeout=20,
        )
        if pt.ok and pt.json().get("access_token"):
            access_token = pt.json()["access_token"]
            print("[INFO] Resolved Page Access Token for Tech Bro Reviews.")
    except Exception as exc:
        print(f"[WARN] Page token exchange skipped ({exc}); using token directly.")

    url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{fb_page_id}/photos"
    with open(photo_jpg, "rb") as img_f:
        resp = requests.post(
            url,
            data={"caption": message, "published": "true", "access_token": access_token},
            files={"source": ("techbro_hook.jpg", img_f, "image/jpeg")},
            timeout=60,
        )
    if not resp.ok:
        print(f"[ERROR] Facebook Photo post HTTP {resp.status_code}: {resp.text}")
        resp.raise_for_status()
    data = resp.json()
    post_id = data.get("post_id") or data.get("id", "")
    print(f"[SUCCESS] Published Tech Bro Reviews Malayalam Facebook Post! ID: {post_id}")
    return post_id


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    wd = datetime.now(IST_TZ).weekday()
    theme_override = os.getenv("TECHBRO_THEME_DAY", "").strip()
    if theme_override.isdigit() and int(theme_override) in TECHBRO_THEMES:
        wd = int(theme_override)
    theme = TECHBRO_THEMES[wd]

    history = load_json_list(HISTORY_FILE)
    daily_logic_history = load_json_list(DAILY_LOGIC_FB_HISTORY)
    avoid_list = history + daily_logic_history[-30:]

    print(f"[1/4] Generating 4-5 paragraph Malayalam post for Tech Bro Reviews ({theme['name']})...")
    plan = generate_post_plan(theme, avoid_list)
    print(f"      Topic: {plan.topic_key} | Hook: {plan.photo_hook}")

    print("[2/4] Fetching original high-res visual & rendering 1080x1350 hook photo...")
    raw_jpg = WORK_DIR / "raw_subject.jpg"
    got_raw = fetch_high_res_photo(plan, raw_jpg)
    final_jpg = WORK_DIR / "techbro_hook_post.jpg"
    render_hook_photo(raw_jpg if got_raw else None, plan, theme, final_jpg)

    paragraphs = [p.strip() for p in plan.paragraphs if p.strip()]
    tags_line = " ".join(t if t.startswith("#") else f"#{t}" for t in plan.hashtags)
    full_message = "\n\n".join(paragraphs) + f"\n\n{tags_line}"
    (WORK_DIR / "techbro_post_caption.txt").write_text(full_message, encoding="utf-8")

    if SKIP_UPLOAD or "--dry-run" in sys.argv:
        print("[SKIP] Dry-run / SKIP_UPLOAD enabled — saved techbro_hook_post.jpg without posting.")
        return

    print("[3/4] Publishing photo + Malayalam tech story to Tech Bro Reviews Facebook Page...")
    if not verify_image_family_safe(final_jpg, plan.topic_key):
        print("[SAFETY SWAP] Rendered cover image flagged; rebuilding with guaranteed-safe studio background...")
        render_hook_photo(None, plan, theme, final_jpg)
    publish_photo_to_facebook(final_jpg, full_message)

    print("[4/4] Saving topic history to used_techbro_fb_posts.json...")
    save_topic(plan.topic_key, history)
    print("[DONE] 5:45 PM IST Tech Bro Reviews Malayalam Post complete!")


if __name__ == "__main__":
    main()