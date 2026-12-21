"""Automated News Asset Hunter (Playwright + yt-dlp + Cleanliness S+~B Grader).

Usage:
    python asset_hunter.py --plan hunt_plan.json --out episodes/EP-001/assets
"""

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import cv2
from PIL import Image
from playwright.sync_api import sync_playwright

try:
    import yt_dlp
except ImportError:
    yt_dlp = None


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}


def download_binary(url: str, dest: Path, timeout: int = 20) -> bool:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if len(data) < 4000:
            return False
        dest.write_bytes(data)
        return True
    except Exception:
        return False


def grade_image(path: Path) -> dict | None:
    try:
        im = Image.open(path)
        w, h = im.size
        im.close()
        if w < 480 or h < 300:
            return {"grade": "B", "width": w, "height": h, "reason": "low_res"}
        ar = w / h
        if ar > 3.2 or ar < 0.35:
            return {"grade": "B", "width": w, "height": h, "reason": "extreme_aspect"}
        if w >= 1200 and h >= 650:
            return {"grade": "S+", "width": w, "height": h, "reason": "hd_editorial"}
        if w >= 800 and h >= 450:
            return {"grade": "S", "width": w, "height": h, "reason": "clean_standard"}
        return {"grade": "A", "width": w, "height": h, "reason": "medium_res_crop_ok"}
    except Exception:
        return None


def grade_video(path: Path) -> dict | None:
    try:
        cap = cv2.VideoCapture(str(path))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        dur = frames / fps if fps > 0 else 0.0
        if w < 640 or h < 360 or dur < 2.0:
            return {"grade": "B", "width": w, "height": h, "duration": round(dur, 2), "reason": "too_small_or_short"}
        if w >= 1280 and dur >= 4.0:
            return {"grade": "S+", "width": w, "height": h, "duration": round(dur, 2), "reason": "hd_demo_clip"}
        return {"grade": "S", "width": w, "height": h, "duration": round(dur, 2), "reason": "clean_demo_clip"}
    except Exception:
        return None


def download_via_ytdlp(url: str, out_dir: Path, idx: int) -> Path | None:
    if yt_dlp is None:
        return None
    out_tpl = str(out_dir / f"ytdlp_vid_{idx}.%(ext)s")
    opts = {
        "outtmpl": out_tpl,
        "format": "bestvideo[height<=1080][ext=mp4]/best[height<=1080][ext=mp4]/best[height<=1080]",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "max_filesize": 35 * 1024 * 1024,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            fname = Path(ydl.prepare_filename(info))
            if fname.exists():
                return fname
    except Exception as e:
        print(f"  [yt-dlp skip] {url[:80]} -> {e}", flush=True)
    return None


def fetch_wikimedia_photos(queries: list[str], out_dir: Path) -> list[dict]:
    """Fetch clean high-res real press/editorial photos from Wikimedia Commons (free, reliable, no watermarks)."""
    wiki_headers = {
        "User-Agent": "AIDailyTrendStudio/1.0 (https://aidailytrend.vercel.app/; kangseungyeop.ai@gmail.com)"
    }
    found = []
    for qi, q in enumerate(queries[:3]):
        if qi > 0:
            time.sleep(1.1)
        try:
            api = (
                "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
                f"&gsrsearch={urllib.parse.quote(q)}&gsrnamespace=6&gsrlimit=5"
                "&prop=imageinfo&iiprop=url|size|mime&iiurlwidth=1280&format=json"
            )
            req = urllib.request.Request(api, headers=wiki_headers)
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
            pages = data.get("query", {}).get("pages", {})
            for pi, pdata in enumerate(pages.values()):
                info = (pdata.get("imageinfo") or [{}])[0]
                mime = info.get("mime", "")
                if not mime.startswith("image/") or "svg" in mime:
                    continue
                img_url = info.get("thumburl") or info.get("url")
                if not img_url:
                    continue
                dest = out_dir / f"wiki_{qi}_{pi}.jpg"
                if download_binary(img_url, dest):
                    g = grade_image(dest)
                    if g and g["grade"] in ("S+", "S", "A"):
                        found.append({
                            "type": "image",
                            "source": "wikimedia",
                            "query": q,
                            "path": str(dest),
                            "url": img_url,
                            **g,
                        })
                        if len(found) >= 3:
                            return found
        except Exception as e:
            print(f"  [wiki skip] {q} -> {e}", flush=True)
    return found


def hunt_assets(plan: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    assets = {"videos": [], "images": [], "screenshots": [], "recommended_route": "B_ui_mockup"}

    page_urls = plan.get("page_urls", [])[:3]
    video_urls = plan.get("video_urls", [])[:3]
    photo_queries = plan.get("photo_queries", [])[:3]
    direct_image_urls = plan.get("direct_image_urls", [])[:4]

    # 1) yt-dlp direct video downloads
    for idx, vurl in enumerate(video_urls):
        print(f"[AssetHunter] yt-dlp: {vurl[:90]}", flush=True)
        vf = download_via_ytdlp(vurl, out_dir, idx)
        if vf:
            g = grade_video(vf)
            if g and g["grade"] != "B":
                assets["videos"].append({"type": "video", "source": "yt-dlp", "path": str(vf), "url": vurl, **g})

    # 2) Direct high-res image URLs
    for idx, iurl in enumerate(direct_image_urls):
        dest = out_dir / f"direct_img_{idx}.jpg"
        if download_binary(iurl, dest):
            g = grade_image(dest)
            if g and g["grade"] != "B":
                assets["images"].append({"type": "image", "source": "direct", "path": str(dest), "url": iurl, **g})

    # 3) Playwright official page screenshots + embedded og:image / imgs / <video> extraction
    if page_urls:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860}, device_scale_factor=2)
            for idx, url in enumerate(page_urls):
                try:
                    print(f"[AssetHunter] Playwright capture: {url[:90]}", flush=True)
                    page.goto(url, wait_until="domcontentloaded", timeout=22000)
                    page.wait_for_timeout(2500)
                    # Dismiss common cookie banners
                    for label in ["Accept", "Agree", "Accept all", "Got it", "Allow", "확인", "동의"]:
                        try:
                            page.get_by_role("button", name=label).first.click(timeout=600)
                        except Exception:
                            pass
                    page.wait_for_timeout(500)

                    page_title = (page.title() or "").strip()
                    if any(bad in page_title.lower() for bad in ("just a moment", "attention required", "access denied", "cloudflare")):
                        print(f"  [playwright skip] anti-bot page: {page_title}", flush=True)
                        continue

                    # Save clean hero screenshot (crop bottom 12% in case sticky footer remains)
                    raw_shot = out_dir / f"shot_{idx}_raw.png"
                    clean_shot = out_dir / f"shot_{idx}.jpg"
                    page.screenshot(path=str(raw_shot))
                    im = Image.open(raw_shot).convert("RGB")
                    w, h = im.size
                    im.crop((0, 0, w, int(h * 0.88))).save(clean_shot, quality=93)
                    raw_shot.unlink(missing_ok=True)
                    assets["screenshots"].append({
                        "type": "screenshot",
                        "source": "playwright",
                        "path": str(clean_shot),
                        "url": page.url,
                        "title": page.title(),
                        "grade": "S",
                    })

                    # Extract og:image + large editorial images
                    img_urls = page.evaluate("""() => {
                        const out = [];
                        const og = document.querySelector('meta[property="og:image"], meta[name="twitter:image"]');
                        if (og && og.content) out.push(og.content);
                        document.querySelectorAll('img').forEach(i => {
                            const s = i.currentSrc || i.src;
                            if (s && i.naturalWidth >= 600 && i.naturalHeight >= 340) out.push(s);
                        });
                        return [...new Set(out)].slice(0, 6);
                    }""")
                    for j, iu in enumerate(img_urls):
                        if len(assets["images"]) >= 6:
                            break
                        dest = out_dir / f"page_{idx}_img_{j}.jpg"
                        if download_binary(iu, dest):
                            g = grade_image(dest)
                            if g and g["grade"] in ("S+", "S", "A"):
                                assets["images"].append({"type": "image", "source": "page_img", "path": str(dest), "url": iu, **g})

                    # Extract embedded <video> tags if we don't have enough videos yet
                    if len(assets["videos"]) < 3:
                        v_urls = page.evaluate("""() => {
                            const out = [];
                            document.querySelectorAll('video').forEach(v => {
                                const s = v.currentSrc || v.src || (v.querySelector('source') ? v.querySelector('source').src : '');
                                if (s && s.startsWith('http')) out.push(s);
                            });
                            return [...new Set(out)].slice(0, 3);
                        }""")
                        for j, vu in enumerate(v_urls):
                            if len(assets["videos"]) >= 3:
                                break
                            dest = out_dir / f"page_{idx}_vid_{j}.mp4"
                            if download_binary(vu, dest, timeout=30):
                                g = grade_video(dest)
                                if g and g["grade"] != "B":
                                    assets["videos"].append({"type": "video", "source": "page_video", "path": str(dest), "url": vu, **g})
                except Exception as e:
                    print(f"  [Playwright skip] {url[:80]} -> {e}", flush=True)
            browser.close()

    # 4) Wikimedia Commons fallback for person/company/tech photos (e.g., Jensen Huang, NVIDIA, AI chips)
    if photo_queries and len(assets["images"]) < 3:
        wiki_imgs = fetch_wikimedia_photos(photo_queries, out_dir)
        assets["images"].extend(wiki_imgs)

    # Sort best grades first (S+ > S > S- > A)
    rank = {"S+": 0, "S": 1, "S-": 2, "A": 3, "B": 4}
    assets["videos"].sort(key=lambda x: rank.get(x.get("grade", "B"), 4))
    assets["images"].sort(key=lambda x: rank.get(x.get("grade", "B"), 4))

    # Decide recommended visual route
    if assets["videos"] or len([x for x in assets["images"] if x.get("grade") in ("S+", "S")]) >= 1:
        assets["recommended_route"] = "A_demo_hybrid"
    else:
        assets["recommended_route"] = "B_ui_mockup"

    manifest_path = out_dir / "assets_manifest.json"
    # Ensure all paths are absolute so renderer finds them from any CWD
    for bucket in ("videos", "images", "screenshots"):
        for item in assets[bucket]:
            if item.get("path"):
                item["path"] = str(Path(item["path"]).resolve())
    manifest_path.write_text(json.dumps(assets, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[AssetHunter] DONE | videos={len(assets['videos'])} images={len(assets['images'])} "
        f"screenshots={len(assets['screenshots'])} | route={assets['recommended_route']}",
        flush=True,
    )
    return assets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True, help="Path to hunt_plan.json")
    ap.add_argument("--out", required=True, help="Output assets directory")
    args = ap.parse_args()
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    hunt_assets(plan, Path(args.out))


if __name__ == "__main__":
    main()
