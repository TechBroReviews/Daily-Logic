#!/usr/bin/env python3
"""Auto-sync YouTube videos, real individual product photos, stock status, and affiliate links for Tech Bro Reviews."""
import html as html_lib
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

CHANNEL_HANDLE_URL = "https://www.youtube.com/@TechBroReviewsbyRishu"
AMAZON_TAG = os.getenv("AMAZON_PARTNER_TAG", "techbroreview-21")
FLIPKART_AFFID = os.getenv("FLIPKART_AFFID", "inf_dd0423fe-569b-4b29-9c0e-59586261b1e2")
VIDEOS_PATH = "data/videos.json"
PRODUCTS_PATH = "data/products.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
}

OOS_MARKERS = (
    "currently unavailable",
    "out of stock",
    "sold out",
    "temporarily out of stock",
    "notify me when available",
)


def append_affiliate(url: str) -> str:
    if not url:
        return url
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "amazon." in parsed.netloc:
        qs["tag"] = [AMAZON_TAG]
    elif "flipkart." in parsed.netloc:
        qs["affid"] = [FLIPKART_AFFID]
    new_query = urlencode({k: v[0] for k, v in qs.items()})
    return urlunparse(parsed._replace(query=new_query))


def fetch_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def resolve_channel_id() -> str:
    env_id = os.getenv("YOUTUBE_CHANNEL_ID", "").strip()
    if env_id:
        return env_id
    try:
        page = fetch_text(CHANNEL_HANDLE_URL)
        m = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"', page) or re.search(r"channel_id=(UC[a-zA-Z0-9_-]{22})", page)
        return m.group(1) if m else ""
    except Exception as exc:
        print("Channel ID lookup warning:", exc)
        return ""


def sync_youtube_videos():
    cid = resolve_channel_id()
    if not cid:
        print("Could not resolve YouTube channel ID; keeping existing data/videos.json.")
        return
    rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    xml_data = urllib.request.urlopen(rss_url, timeout=15).read()
    root = ET.fromstring(xml_data)
    ns = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}

    existing = {}
    if os.path.exists(VIDEOS_PATH):
        with open(VIDEOS_PATH, "r", encoding="utf-8") as f:
            for item in json.load(f):
                existing[item["id"]] = item

    new_list = []
    for entry in root.findall("atom:entry", ns)[:12]:
        vid_id = entry.findtext("yt:videoId", default="", namespaces=ns)
        title = entry.findtext("atom:title", default="", namespaces=ns)
        published = entry.findtext("atom:published", default="", namespaces=ns)
        if not vid_id:
            continue
        prev = existing.get(vid_id, {})
        new_list.append({
            "id": vid_id,
            "title": title,
            "platform": "youtube",
            "thumbnailUrl": f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg",
            "videoUrl": f"https://www.youtube.com/watch?v={vid_id}",
            "meta": prev.get("meta") or "YouTube • Tech Bro Reviews",
            "dateAdded": published or prev.get("dateAdded", ""),
            "productId": prev.get("productId", ""),
        })

    if new_list:
        seen = {v["id"] for v in new_list}
        for old_id, old_item in existing.items():
            if old_id not in seen:
                new_list.append(old_item)
        with open(VIDEOS_PATH, "w", encoding="utf-8") as f:
            json.dump(new_list[:15], f, indent=2, ensure_ascii=False)
        print(f"Synced {len(new_list[:15])} videos to {VIDEOS_PATH}.")


def extract_image_and_stock_from_page(url: str):
    """Fetch direct product page and extract image URL + stock availability."""
    if not url or "/s?" in url or "/search?" in url:
        return "", None
    try:
        page = fetch_text(url, timeout=10)
        low = page.lower()
        in_stock = not any(marker in low for marker in OOS_MARKERS)

        img = ""
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', page, re.I)
        if m:
            img = m.group(1)
        if not img:
            m2 = re.search(r'https://rukminim[0-9]\.flixcart\.com/image/[^\s"\'<>]+', page)
            if m2:
                img = m2.group(0)
        return img, in_stock
    except Exception:
        return "", None


def lookup_amazon_search(product_name: str):
    """Try Amazon India search for product photo + direct /dp/ASIN link."""
    q = urllib.parse.quote_plus(product_name)
    try:
        page = fetch_text(f"https://www.amazon.in/s?k={q}", timeout=10)
        img_m = re.search(r'class="s-image"[^>]+src="(https://m\.media-amazon\.com/images/I/[^"]+)"', page)
        if not img_m:
            img_m = re.search(r'(https://m\.media-amazon\.com/images/I/[A-Za-z0-9._%-]+?\.(?:jpg|jpeg|png))', page)
        asin_m = re.search(r'data-asin="([A-Z0-9]{10})"', page)
        img = img_m.group(1) if img_m else ""
        dp_url = f"https://www.amazon.in/dp/{asin_m.group(1)}?tag={AMAZON_TAG}" if asin_m else ""
        return img, dp_url
    except Exception:
        return "", ""


def lookup_flipkart_search(product_name: str) -> str:
    """Try Flipkart search HTML for real product thumbnail."""
    q = urllib.parse.quote_plus(product_name)
    try:
        page = fetch_text(f"https://www.flipkart.com/search?q={q}", timeout=10)
        m = re.search(r'(https://rukminim[0-9]\.flixcart\.com/image/[^\s"\'<>]+?\.(?:jpeg|jpg|png|webp)[^\s"\'<>]*)', page)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def lookup_yahoo_or_bing_image(product_name: str) -> str:
    """Fallback: Yahoo Image Search & Bing Image Search for real product photo."""
    q = urllib.parse.quote_plus(f"{product_name} india")
    try:
        page = fetch_text(f"https://images.search.yahoo.com/search/images?p={q}", timeout=10)
        m = re.search(r'<img[^>]+(?:data-src|src)=["\'](https://tse[0-9]\.mm\.bing\.net/[^"\']+)["\']', page, re.I)
        if m:
            return html_lib.unescape(m.group(1))
    except Exception:
        pass
    try:
        page = fetch_text(f"https://www.bing.com/images/search?q={q}&first=1", timeout=10)
        m = re.search(r'murl&quot;:&quot;(https?://[^&]+?\.(?:jpg|jpeg|png|webp))', page, re.I)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def find_real_product_image(p: dict):
    """Try multiple live sources in order to get the actual product image."""
    opts = p.get("purchaseOptions", {})
    fk_url = opts.get("flipkart", "")

    img, in_stock = extract_image_and_stock_from_page(fk_url)
    if img:
        return img, "", in_stock

    amz_img, amz_dp = lookup_amazon_search(p["name"])
    if amz_img:
        return amz_img, amz_dp, in_stock

    fk_img = lookup_flipkart_search(p["name"])
    if fk_img:
        return fk_img, amz_dp, in_stock

    web_img = lookup_yahoo_or_bing_image(p["name"])
    return web_img, amz_dp, in_stock


def sync_products():
    if not os.path.exists(PRODUCTS_PATH):
        return
    with open(PRODUCTS_PATH, "r", encoding="utf-8") as f:
        prods = json.load(f)

    refresh_mode = os.getenv("REFRESH_PRODUCTS", "false").lower() == "true"
    img_filled = 0
    oos_marked = 0

    for p in prods:
        opts = p.get("purchaseOptions", {})
        if opts.get("amazon"):
            opts["amazon"] = append_affiliate(opts["amazon"])
        if opts.get("flipkart"):
            opts["flipkart"] = append_affiliate(opts["flipkart"])

        if not p.get("imageUrl"):
            img, amz_dp, in_stock = find_real_product_image(p)
            if img:
                p["imageUrl"] = img
                img_filled += 1
            if amz_dp and "/s?" in opts.get("amazon", ""):
                opts["amazon"] = amz_dp
            if in_stock is False:
                p["status"] = "out_of_stock"
                oos_marked += 1
            time.sleep(0.25)

        elif refresh_mode:
            fk_url = opts.get("flipkart", "")
            _, in_stock = extract_image_and_stock_from_page(fk_url)
            if in_stock is False:
                p["status"] = "out_of_stock"
                oos_marked += 1
            elif in_stock is True:
                p["status"] = "available"

    with open(PRODUCTS_PATH, "w", encoding="utf-8") as f:
        json.dump(prods, f, indent=2, ensure_ascii=False)
    generate_seo_and_rss(prods)
    print(f"Products synced: {len(prods)} total, {img_filled} new real images fetched, {oos_marked} marked out_of_stock.")



def generate_seo_and_rss(prods: list):
    """Regenerate sitemap.xml and feed.xml (for Google Search, Discover, and Pinterest RSS)."""
    from datetime import datetime, timezone
    from xml.sax.saxutils import escape

    site_url = os.getenv("SITE_URL", "https://tech-bro-reviews.pages.dev").rstrip("/")
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    now_rfc = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")

    cats = sorted({p.get("category", "") for p in prods if p.get("category")})
    urls = [f"{site_url}/", f"{site_url}/pages/about.html", f"{site_url}/pages/contact.html"]
    urls += [f"{site_url}/pages/category.html?cat={urllib.parse.quote(c)}" for c in cats]

    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        sm.append(f"  <url><loc>{escape(u)}</loc><lastmod>{now_iso}</lastmod><changefreq>daily</changefreq></url>")
    sm.append("</urlset>")
    with open("sitemap.xml", "w", encoding="utf-8") as f:
        f.write("\n".join(sm) + "\n")

    items = []
    for p in [x for x in prods if x.get("status") != "out_of_stock" and x.get("imageUrl")][:40]:
        t = escape(f"{p['name']} — {p.get('price', '')}".strip(" —"))
        d = escape(f"{p.get('description', '')} | Category: {p.get('category', '')} | Tech Bro Reviews")
        lnk = escape(f"{site_url}/pages/category.html?cat={urllib.parse.quote(p.get('category', 'All'))}#{p['id']}")
        img = escape(p["imageUrl"])
        items.append(
            f"  <item>\n    <title>{t}</title>\n    <link>{lnk}</link>\n    <guid isPermaLink=\"false\">{escape(p['id'])}</guid>\n    <pubDate>{now_rfc}</pubDate>\n    <description>{d}</description>\n    <media:content url=\"{img}\" medium=\"image\" />\n    <enclosure url=\"{img}\" type=\"image/jpeg\" />\n  </item>"
        )

    rss = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">\n<channel>\n'
        f"  <title>Tech Bro Reviews — Trending Tech &amp; Deals</title>\n  <link>{site_url}/</link>\n"
        f"  <description>Latest trending tech deals curated by Tech Bro Reviews.</description>\n  <lastBuildDate>{now_rfc}</lastBuildDate>\n"
        + "\n".join(items)
        + "\n</channel>\n</rss>\n"
    )
    with open("feed.xml", "w", encoding="utf-8") as f:
        f.write(rss)
    print("Regenerated sitemap.xml and feed.xml.")


if __name__ == "__main__":
    sync_youtube_videos()
    sync_products()
