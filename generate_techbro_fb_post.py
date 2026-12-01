#!/usr/bin/env python3
"""
Tech Bro Reviews — Daily Facebook Illustrated Hook Post Generator
-----------------------------------------------------------------
Publishes a high-contrast 1080x1350 (4:5) curiosity hook photo + 4-5 paragraph
engaging English tech explainer to the Tech Bro Reviews Facebook Page.
Rotates across 7 distinct tech subjects (Mon-Sun) and tracks history in
used_techbro_fb_posts.json so topics never repeat.
"""

import json
import os
import re
import sys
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
GRAPH_API_VERSION = "v21.0"
SKIP_UPLOAD = os.getenv("SKIP_UPLOAD", "false").lower() == "true"

GEMINI_MODEL_CANDIDATES = [
    os.getenv("GEMINI_MODEL", "").strip(),
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
]

# 7-Day Tech Bro Reviews Subject Rotation (Mon=0 .. Sun=6)
TECHBRO_THEMES = {
    0: {
        "name": "Smartphone & Hardware Secrets",
        "badge": "HIDDEN TECH SECRET",
        "focus": (
            "Explain a fascinating smartphone or hardware engineering detail: camera sensor size vs megapixels, "
            "vapor chamber cooling, LTPO OLED displays, battery charging curves, UFS storage speeds, or hidden Android/iOS features."
        ),
        "rss": "https://www.gsmarena.com/rss-news-reviews.php3",
    },
    1: {
        "name": "Buying Mistakes & Spec Traps",
        "badge": "SMART BUYER ALERT",
        "focus": (
            "Expose a common tech buying trap that wastes money: virtual RAM marketing, peak brightness vs sustained brightness, "
            "charger wattage myths, laptop U vs H series CPUs, or budget TV panel differences."
        ),
        "rss": "https://news.google.com/rss/search?q=tech+buying+guide+OR+smartphone+comparison+2026&hl=en-IN&gl=IN&ceid=IN:en",
    },
    2: {
        "name": "AI Tools & Productivity Hacks",
        "badge": "WORK SMARTER",
        "focus": (
            "Share practical AI workflows, free productivity tools, or hidden Windows/Mac/Chrome/Android shortcuts "
            "that save real time in daily work or study."
        ),
        "rss": "https://news.google.com/rss/search?q=AI+productivity+tools+OR+tech+tips&hl=en-IN&gl=IN&ceid=IN:en",
    },
    3: {
        "name": "Smart Home & Appliance Tech",
        "badge": "SMART HOME LOGIC",
        "focus": (
            "Break down smart home & appliance tech: Mesh Wi-Fi vs range extenders, OLED vs Mini-LED vs QLED TVs, "
            "LiDAR robotic vacuums, inverter AC efficiency, or smart energy-monitoring plugs."
        ),
        "rss": "https://syndication.howstuffworks.com/rss/HSW",
    },
    4: {
        "name": "Audio, Wearables & Gaming Gear",
        "badge": "GEAR BREAKDOWN",
        "focus": (
            "Explain audio, wearable, or gaming tech: Active Noise Cancellation (ANC) physics, LDAC vs AAC Bluetooth codecs, "
            "smartwatch optical heart-rate accuracy, mechanical keyboard switches, or 120Hz+ monitor response times."
        ),
        "rss": "https://news.google.com/rss/search?q=wireless+earbuds+OR+smartwatch+OR+gaming+monitor+tech&hl=en-IN&gl=IN&ceid=IN:en",
    },
    5: {
        "name": "Cybersecurity, Privacy & Scam Alerts",
        "badge": "SECURITY ALERT",
        "focus": (
            "Explain how modern tech scams work and how to stay safe: AI voice cloning scams, OTP/UPI phishing, "
            "juice-jacking on public USB ports, risky free VPNs, or 2-minute router and phone privacy locks."
        ),
        "rss": "https://news.google.com/rss/search?q=cybersecurity+scam+alert+smartphone+privacy&hl=en-IN&gl=IN&ceid=IN:en",
    },
    6: {
        "name": "Tech Myth Buster & Future Tech",
        "badge": "MYTH VS REALITY",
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
    photo_badge: str = Field(description="Short 2-to-4 word uppercase English badge (e.g. 'SMART BUYER ALERT').")
    photo_hook: str = Field(
        description="Punchy 5-to-9 word curiosity-sparking English hook question/statement for the cover image (ending with '?' or '!')."
    )
    image_search_queries: List[str] = Field(
        description="3 concrete, high-contrast 2-to-4 word English photo search queries (no abbreviations)."
    )
    ai_image_prompt: str = Field(
        description="Detailed English visual prompt for a crisp, dramatic, colorful tech editorial photo (strictly NO text/words/watermarks)."
    )
    paragraphs: List[str] = Field(
        description=(
            "4 to 5 engaging paragraphs in crisp, friendly, authoritative English: "
            "P1=Scroll-stopping hook, P2-P3=Clear technical breakdown with real-world example, "
            "P4=Actionable pro tip or buying takeaway, P5=Comment-sparking question + follow Tech Bro Reviews CTA."
        )
    )
    hashtags: List[str] = Field(
        description="6 to 8 relevant tech hashtags (each starting with #), including #TechBroReviews."
    )


# ---------------------------------------------------------------------------
# History & Inspiration
# ---------------------------------------------------------------------------
def load_history() -> List[str]:
    if HISTORY_FILE.exists():
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data]
        except Exception:
            pass
    return []


def save_topic(topic_key: str, history: List[str]) -> None:
    history.append(topic_key)
    HISTORY_FILE.write_text(json.dumps(history[-500:], ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_rss_hint(rss_url: str, avoid: List[str]) -> str:
    try:
        r = requests.get(rss_url, headers={"User-Agent": "TechBroReviewsBot/1.0"}, timeout=15)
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
# Step 1: Generate 4-5 Paragraph Tech Post Plan
# ---------------------------------------------------------------------------
def generate_post_plan(theme: dict, avoid_list: List[str]) -> TechBroPostPlan:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing required GitHub Secret 'GEMINI_API_KEY'.")
    client = genai.Client(api_key=api_key)

    today_ist = datetime.now(IST_TZ).strftime("%B %d, %Y")
    rss_hint = fetch_rss_hint(theme["rss"], avoid_list)
    avoid_str = ", ".join(avoid_list[-40:]) if avoid_list else "None"

    prompt = f"""
You are the editor of "Tech Bro Reviews" on Facebook — a sharp, trustworthy tech & gadget page known for high-reach visual posts that bust spec hype and explain real-world tech clearly.

Today ({today_ist}) Theme: {theme['name']}
Theme Focus: {theme['focus']}
Optional Fresh Inspiration: {rss_hint or 'Pick a highly relevant, evergreen or trending tech topic fitting today’s theme.'}
STRICTLY AVOID REPEATING THESE TOPICS: {avoid_str}

WRITING RULES:
1. Write 4 to 5 crisp, conversational English paragraphs (easy to scan on mobile, zero fluff, zero made-up specs/numbers).
2. Paragraph 1: Open with a bold hook or surprising truth that makes scrollers tap "See more".
3. Paragraphs 2–3: Explain the real engineering/logic behind it using clear, everyday examples.
4. Paragraph 4: Give one actionable takeaway or smart buyer rule.
5. Paragraph 5: Ask an engaging question inviting readers to debate or share their setup in the comments, and invite them to follow Tech Bro Reviews.
6. Keep 'photo_hook' short (5–9 words) so it looks huge and punchy on the 1080x1350 cover image.
"""
    last_err = None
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
            return TechBroPostPlan.model_validate_json(resp.text)
        except Exception as exc:
            print(f"[WARN] Model '{model_name}' failed: {exc}")
            last_err = exc
    raise RuntimeError(f"All Gemini models failed: {last_err}")


# ---------------------------------------------------------------------------
# Step 2: High-Contrast 1080x1350 (4:5) Hook Photo Renderer
# ---------------------------------------------------------------------------
def find_bold_font() -> str:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ):
        if Path(path).exists():
            return path
    return "DejaVuSans-Bold.ttf"


def wrap_text_px(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    lines, cur = [], ""
    for w in text.split():
        test = f"{cur} {w}".strip()
        if draw.textlength(test, font=font) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [text]


def fetch_high_res_photo(plan: TechBroPostPlan, out_jpg: Path) -> bool:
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
                                    print(f"[SUCCESS] Generated cover image via {img_model}")
                                    return True
            except Exception as exc:
                print(f"[INFO] Gemini image ({img_model}) skipped: {exc}")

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

    headers = {"User-Agent": "TechBroReviewsBot/1.0"}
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


def render_hook_photo(raw_jpg: Optional[Path], plan: TechBroPostPlan, theme: dict, out_jpg: Path) -> None:
    W, H = 1080, 1350
    if raw_jpg and raw_jpg.exists():
        base = Image.open(raw_jpg).convert("RGB")
        base = ImageEnhance.Color(base).enhance(1.35)
        base = ImageEnhance.Contrast(base).enhance(1.20)
        base = ImageEnhance.Sharpness(base).enhance(1.15)
        scale = max(W / base.width, H / base.height)
        res = base.resize((int(base.width * scale), int(base.height * scale)), Image.Resampling.LANCZOS)
        canvas = res.crop(((res.width - W) // 2, (res.height - H) // 2, (res.width + W) // 2, (res.height + H) // 2)).convert("RGBA")
    else:
        canvas = Image.new("RGBA", (W, H), (11, 18, 36, 255))

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for y in range(0, 260):
        od.line([(0, y), (W, y)], fill=(8, 14, 28, int(175 * (1.0 - y / 260))))
    for y in range(int(H * 0.50), H):
        prog = (y - H * 0.50) / (H * 0.50)
        od.line([(0, y), (W, y)], fill=(8, 14, 28, int(235 * min(1.0, prog ** 0.85))))
    canvas = Image.alpha_composite(canvas, ov)

    d = ImageDraw.Draw(canvas)
    font_path = find_bold_font()

    # Neon cyan border
    d.rectangle([8, 8, W - 9, H - 9], outline=(0, 229, 255, 255), width=14)

    # Top badge
    badge_text = (plan.photo_badge or theme["badge"]).strip().upper()
    f_badge = ImageFont.truetype(font_path, 34)
    bw = min(840, int(d.textlength(badge_text, font=f_badge)) + 88)
    bx0 = (W - bw) // 2
    d.rounded_rectangle([bx0, 56, bx0 + bw, 132], radius=38, fill=(239, 68, 68, 255), outline=(255, 255, 255, 255), width=4)
    d.text((W // 2, 94), badge_text, font=f_badge, fill=(255, 255, 255, 255), anchor="mm")

    # Hook headline in lower third
    f_hook = ImageFont.truetype(font_path, 62)
    lines = wrap_text_px(d, plan.photo_hook, f_hook, 920)[:3]
    line_h = 78
    total_h = len(lines) * line_h - 16
    cy = int(H * 0.76) - total_h // 2 + 31
    for ln in lines:
        d.text((W // 2 + 4, cy + 4), ln, font=f_hook, fill=(0, 0, 0, 235), anchor="mm")
        d.text((W // 2, cy), ln, font=f_hook, fill=(250, 204, 21, 255), anchor="mm")
        cy += line_h

    # Brand pill at bottom
    f_brand = ImageFont.truetype(font_path, 28)
    d.rounded_rectangle([310, H - 116, W - 310, H - 56], radius=30, fill=(0, 180, 216, 240))
    d.text((W // 2, H - 86), "TECH BRO REVIEWS", font=f_brand, fill=(255, 255, 255, 255), anchor="mm")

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
    print(f"[SUCCESS] Published Tech Bro Reviews Facebook Post! ID: {post_id}")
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

    history = load_history()
    print(f"[1/4] Generating 4-5 paragraph post for Tech Bro Reviews ({theme['name']})...")
    plan = generate_post_plan(theme, history)
    print(f"      Topic: {plan.topic_key} | Hook: {plan.photo_hook}")

    print("[2/4] Fetching high-resolution visual & rendering 1080x1350 hook photo...")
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

    print("[3/4] Publishing photo + tech story to Tech Bro Reviews Facebook Page...")
    publish_photo_to_facebook(final_jpg, full_message)

    print("[4/4] Saving topic history to used_techbro_fb_posts.json...")
    save_topic(plan.topic_key, history)
    print("[DONE] Tech Bro Reviews Facebook Photo Post complete!")


if __name__ == "__main__":
    main()