"""V3 Modern Editorial + Brand-Unified 4:5 Card-News Carousel Generator (1080x1350, 5 slides).

Inspired by clean modern editorial magazines + AI Daily Trend brand palette
(#0F172A deep navy, #2563EB cobalt blue, #FACC15 yellow accent, #F6F9FF ice-white):
  - Slide 1 (Cover): Modern dark navy editorial cover with subtle cobalt glow, visual index card
    (or cover image if provided), crisp category pill, and bold 2-line headline with yellow highlight.
  - Slides 2-4 (3 AI Picks): Ultra-clean minimalist magazine typography on #F6F9FF ice-white
    with large cobalt blue numeral (01/02/03), bold keep-all headline, source/date line, thin blue
    hairline divider, airy body copy (or clean paragraphs), and a subtle takeaway bar.
  - Slide 5 (Notion & Follow CTA): Cobalt blue blueprint-grid canvas + neo-editorial hard-shadow
    white card featuring a clean Notion Hub UI preview (auto-swaps with branding/notion_preview.png
    if present) + 3 structured benefit rows + yellow Follow pill CTA. Zero mascots/characters.
"""

import argparse
import base64
import html as html_lib
import json
from datetime import datetime
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
NOTION_PREVIEW_PATH = ROOT_DIR / "branding" / "notion_preview.png"


def esc(s: str) -> str:
    return html_lib.escape(str(s or ""))


def render_hl(text: str, hl_word: str = "", cls: str = "hl-yellow") -> str:
    safe = esc(text).replace("\n", "<br/>")
    if hl_word and esc(hl_word) in safe:
        safe = safe.replace(esc(hl_word), f'<span class="{cls}">{esc(hl_word)}</span>', 1)
    return safe


def file_to_data_uri(path: Path) -> str:
    if not path or not path.exists():
        return ""
    ext = path.suffix.lower()
    mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


BASE_CSS = """
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1080px;
    height: 1350px;
    overflow: hidden;
    font-family: 'Pretendard', 'Malgun Gothic', -apple-system, sans-serif;
    letter-spacing: -0.032em;
    word-break: keep-all;
    overflow-wrap: break-word;
    position: relative;
  }
  /* Slide 1: Modern Dark Navy Editorial Cover */
  body.cover-slide {
    background-color: #0B1120;
    background-image:
      radial-gradient(ellipse 880px 560px at 78% 14%, rgba(37, 99, 235, 0.34), transparent 68%),
      radial-gradient(ellipse 700px 460px at 14% 88%, rgba(59, 130, 246, 0.18), transparent 65%),
      linear-gradient(to right, rgba(255, 255, 255, 0.035) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(255, 255, 255, 0.035) 1px, transparent 1px);
    background-size: 100% 100%, 100% 100%, 48px 48px, 48px 48px;
    color: #F8FAFC;
  }
  /* Slides 2-4: Ultra-clean Modern Magazine Ice-White */
  body.editorial-slide {
    background-color: #F6F9FF;
    color: #0F172A;
  }
  /* Slide 5: Brand Signature Cobalt Blueprint CTA */
  body.cta-slide {
    background-color: #1D4ED8;
    background-image:
      radial-gradient(ellipse 920px 560px at 85% 12%, rgba(96, 165, 250, 0.38), transparent 68%),
      radial-gradient(ellipse 760px 520px at 15% 88%, rgba(15, 23, 42, 0.32), transparent 68%),
      linear-gradient(to right, rgba(255, 255, 255, 0.085) 1.5px, transparent 1.5px),
      linear-gradient(to bottom, rgba(255, 255, 255, 0.085) 1.5px, transparent 1.5px);
    background-size: 100% 100%, 100% 100%, 48px 48px, 48px 48px;
    color: #FFFFFF;
  }
  .hl-yellow { color: #FACC15; }
  .hl-blue { color: #2563EB; }
  .hl-sky { color: #60A5FA; }
  .wrap {
    position: absolute;
    inset: 64px 72px 58px 72px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .dots { display: flex; gap: 10px; align-items: center; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: rgba(148, 163, 184, 0.35); }
  .dot.on-yellow { width: 34px; border-radius: 999px; background: #FACC15; }
  .dot.on-blue { width: 34px; border-radius: 999px; background: #2563EB; }
"""


def wrap_doc(body: str, body_cls: str) -> str:
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="UTF-8" />
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css" />
    <style>{BASE_CSS}</style></head><body class="{body_cls}">{body}</body></html>"""


def footer_html(slide_idx: int, total: int, handle: str, mode: str = "dark") -> str:
    if mode == "editorial":
        dots = "".join(
            f'<span class="dot {"on-blue" if i == slide_idx else ""}"></span>' for i in range(total)
        )
        return f"""
        <div style="display:flex; justify-content:space-between; align-items:center; padding-top:24px; border-top:1px solid #DBEAFE;">
          <div style="font-size:23px; font-weight:700; color:#64748B;">AI 데일리 트렌드 · <span style="color:#2563EB;">{esc(handle)}</span></div>
          <div style="display:flex; align-items:center; gap:18px;">
            <div class="dots">{dots}</div>
            <span style="font-size:22px; font-weight:800; color:#94A3B8; font-variant-numeric:tabular-nums;">{slide_idx + 1}/{total}</span>
          </div>
        </div>"""

    on_cls = "on-yellow"
    dots = "".join(
        f'<span class="dot {on_cls if i == slide_idx else ""}"></span>' for i in range(total)
    )
    border_col = "rgba(255,255,255,0.14)" if mode == "dark" else "rgba(255,255,255,0.22)"
    txt_col = "#94A3B8" if mode == "dark" else "#DBEAFE"
    return f"""
    <div style="display:flex; justify-content:space-between; align-items:center; padding-top:22px; border-top:1px solid {border_col};">
      <div class="dots">{dots}</div>
      <div style="font-size:23px; font-weight:800; color:{txt_col}; letter-spacing:0.02em;">{esc(handle)}</div>
    </div>"""


def build_cover_slide(spec: dict, handle: str) -> str:
    items = spec.get("items", [])[:3]
    date_str = esc(spec.get("date", datetime.now().strftime("%Y.%m.%d")))
    cover_tag = esc(spec.get("cover_tag", "AI 데일리 트렌드 · DAILY"))

    rows = ""
    for i, it in enumerate(items):
        rows += f"""
        <div style="background:#F1F5FF; border:1.5px solid #DBEAFE; border-radius:16px; padding:22px 24px; display:flex; align-items:center; justify-content:space-between; gap:16px;">
          <div style="display:flex; align-items:center; gap:18px; min-width:0;">
            <span style="background:#2563EB; color:#FFFFFF; font-size:24px; font-weight:900; padding:6px 13px; border-radius:10px; font-variant-numeric:tabular-nums; flex-shrink:0;">0{i+1}</span>
            <span style="font-size:30px; font-weight:900; color:#0F172A; line-height:1.25;">{esc(it.get("short_title", it.get("title", "")))}</span>
          </div>
          <span style="font-size:20px; font-weight:800; color:#2563EB; background:#FFFFFF; border:1.5px solid #BFDBFE; padding:7px 14px; border-radius:999px; white-space:nowrap; flex-shrink:0;">{esc(it.get("category", "AI"))}</span>
        </div>"""

    body = f"""
    <div class="wrap">
      <!-- Top Brand Pill (exact twin of Slide 5) -->
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <span style="background:#FFFFFF; color:#1D4ED8; font-size:23px; font-weight:900; padding:10px 22px; border-radius:999px; border:2.5px solid #0F172A; box-shadow:0 4px 0 #0F172A;">
          ⚡ {cover_tag}
        </span>
        <span style="background:rgba(15,23,42,0.35); color:#FFFFFF; font-size:22px; font-weight:800; padding:8px 18px; border-radius:999px; border:1px solid rgba(255,255,255,0.25); font-variant-numeric:tabular-nums;">
          {date_str}
        </span>
      </div>

      <!-- Bold Headline -->
      <div style="margin-top:26px;">
        <div style="font-size:74px; font-weight:900; line-height:1.18; color:#FFFFFF;">
          {render_hl(spec.get("cover_title", "오늘 꼭 알아야 할\nAI 트렌드 3선"), spec.get("cover_highlight", "AI 트렌드 3선"), "hl-yellow")}
        </div>
        <div style="margin-top:18px; font-size:28px; font-weight:700; color:#DBEAFE; line-height:1.4;">
          {esc(spec.get("cover_subtitle", "직장인·일반인이 오늘 바로 써먹을 핵심 AI 소식과 무료 툴"))}
        </div>
      </div>

      <!-- Center Neo-Editorial Hard-Shadow White Card (matches Slide 5!) -->
      <div style="background:#FFFFFF; border:4px solid #0F172A; border-radius:28px; box-shadow:0 12px 0 #0F172A; padding:28px; display:flex; flex-direction:column; gap:16px;">
        <div style="display:flex; justify-content:space-between; align-items:center; padding-bottom:10px; border-bottom:2px solid #E2E8F0;">
          <span style="font-size:22px; font-weight:900; color:#475569;">TODAY'S 3 PICKS</span>
          <span style="font-size:20px; font-weight:800; color:#2563EB; background:#EFF6FF; padding:5px 14px; border-radius:999px;">30초 몰아보기</span>
        </div>
        <div style="display:flex; flex-direction:column; gap:14px;">
          {rows}
        </div>
      </div>

      <!-- Bottom Yellow Swipe Pill -->
      <div style="width:100%; background:#FACC15; color:#0F172A; border:3.5px solid #0F172A; box-shadow:0 8px 0 #0F172A; border-radius:999px; padding:22px 34px; text-align:center; font-size:31px; font-weight:900;">
        옆으로 넘겨서 핵심만 빠르게 보기 →
      </div>

      {footer_html(0, 5, handle, mode="cta")}
    </div>"""
    return wrap_doc(body, "cta-slide")


def build_item_slide(idx: int, item: dict, handle: str, date_str: str) -> str:
    # Support both paragraph body (`body`) and structured `bullets` cleanly in modern magazine style
    body_text = str(item.get("body", "")).strip()
    bullets = item.get("bullets", [])[:3]

    if body_text:
        content_html = f"""
        <div style="font-size:35px; font-weight:500; color:#1E293B; line-height:1.74;">
          {esc(body_text).replace(chr(10), '<br/><br/>')}
        </div>"""
    else:
        paras = ""
        for bi, b in enumerate(bullets):
            paras += f"""
            <div style="display:flex; align-items:flex-start; gap:18px;">
              <span style="width:10px; height:10px; border-radius:50%; background:#2563EB; margin-top:21px; flex-shrink:0;"></span>
              <span style="font-size:34px; font-weight:600; color:#1E293B; line-height:1.62;">{esc(b)}</span>
            </div>"""
        content_html = f'<div style="display:flex; flex-direction:column; gap:26px;">{paras}</div>'

    source_lbl = esc(item.get("source_label", "AI 데일리 트렌드"))
    category_lbl = esc(item.get("category", "AI 브리핑"))
    takeaway = esc(item.get("takeaway", ""))

    takeaway_html = ""
    if takeaway:
        takeaway_html = f"""
        <div style="background:#EAF1FF; border-left:6px solid #2563EB; border-radius:0 16px 16px 0; padding:24px 28px; display:flex; flex-direction:column; gap:6px;">
          <span style="font-size:21px; font-weight:900; color:#2563EB; letter-spacing:0.04em;">💡 한 줄 요약</span>
          <span style="font-size:30px; font-weight:800; color:#0F172A; line-height:1.38;">{takeaway}</span>
        </div>"""

    body = f"""
    <!-- Clean cobalt brand top hairline -->
    <div style="position:absolute; top:0; left:0; right:0; height:10px; background:linear-gradient(90deg, #1E40AF 0%, #2563EB 60%, #60A5FA 100%);"></div>
    <div class="wrap">
      <!-- Top Editorial Header -->
      <div>
        <div style="display:flex; align-items:baseline; gap:20px;">
          <span style="font-size:74px; font-weight:900; color:#2563EB; line-height:1; font-variant-numeric:tabular-nums;">0{idx}</span>
          <span style="font-size:26px; font-weight:700; color:#64748B;">데일리 AI 브리핑 · {idx}/3 · {category_lbl}</span>
        </div>

        <div style="margin-top:34px; font-size:58px; font-weight:900; line-height:1.22; color:#0F172A;">
          {render_hl(item.get("title", ""), item.get("highlight_word", ""), "hl-blue")}
        </div>

        <div style="margin-top:22px; font-size:24px; font-weight:600; color:#64748B;">
          {source_lbl} · {esc(date_str)}
        </div>

        <div style="margin-top:26px; height:2px; background:linear-gradient(90deg, #2563EB 0%, rgba(37,99,235,0.22) 100%);"></div>
      </div>

      <!-- Airy Modern Magazine Body -->
      <div style="flex:1; display:flex; flex-direction:column; justify-content:center; gap:34px; padding:24px 0;">
        {content_html}
        {takeaway_html}
      </div>

      {footer_html(idx, 5, handle, mode="editorial")}
    </div>"""
    return wrap_doc(body, "editorial-slide")


def _notion_mockup_html(notion_uri: str) -> str:
    if notion_uri:
        return f"""
        <div style="width:100%; height:100%; border-radius:18px; overflow:hidden; border:2.5px solid #0F172A; background:#FFFFFF;">
          <img src="{notion_uri}" style="width:100%; height:100%; object-fit:cover; object-position:top center;" />
        </div>"""
    # Clean built-in Notion Hub mini UI mockup (zero mascots!)
    return """
    <div style="width:100%; height:100%; border-radius:18px; border:2.5px solid #0F172A; background:#F8FAFC; overflow:hidden; display:flex; flex-direction:column; box-shadow:0 6px 0 rgba(15,23,42,0.12);">
      <div style="background:#0F172A; padding:12px 16px; display:flex; align-items:center; justify-content:space-between;">
        <div style="display:flex; gap:6px;">
          <span style="width:10px; height:10px; border-radius:50%; background:#EF4444;"></span>
          <span style="width:10px; height:10px; border-radius:50%; background:#FACC15;"></span>
          <span style="width:10px; height:10px; border-radius:50%; background:#22C55E;"></span>
        </div>
        <span style="font-size:16px; font-weight:800; color:#93C5FD; letter-spacing:0.04em;">NOTION HUB</span>
      </div>
      <div style="padding:18px 18px 16px 18px; display:flex; flex-direction:column; gap:12px; flex:1; justify-content:space-between;">
        <div>
          <div style="font-size:17px; font-weight:800; color:#2563EB;">⚡ AI 데일리 트렌드</div>
          <div style="font-size:23px; font-weight:900; color:#0F172A; margin-top:4px; line-height:1.25;">AI 뉴스·사용법<br/>아카이브</div>
        </div>
        <div style="display:flex; flex-direction:column; gap:9px;">
          <div style="background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:10px; padding:10px 12px; display:flex; align-items:center; gap:8px;">
            <span style="font-size:16px; font-weight:900; color:#2563EB;">01</span>
            <span style="font-size:17px; font-weight:800; color:#1E293B;">오늘의 AI 핵심 요약</span>
          </div>
          <div style="background:#FFFFFF; border:1.5px solid #CBD5E1; border-radius:10px; padding:10px 12px; display:flex; align-items:center; gap:8px;">
            <span style="font-size:16px; font-weight:900; color:#2563EB;">02</span>
            <span style="font-size:17px; font-weight:800; color:#1E293B;">따라 하는 스킬·사용법</span>
          </div>
          <div style="background:#EFF6FF; border:1.5px solid #93C5FD; border-radius:10px; padding:10px 12px; display:flex; align-items:center; gap:8px;">
            <span style="font-size:16px; font-weight:900; color:#1D4ED8;">03</span>
            <span style="font-size:17px; font-weight:800; color:#1E3A8A;">원문 출처·무료 링크</span>
          </div>
        </div>
      </div>
    </div>"""


def build_cta_slide(spec: dict, handle: str) -> str:
    notion_img = spec.get("notion_preview_image", "")
    notion_path = Path(notion_img) if notion_img else NOTION_PREVIEW_PATH
    notion_uri = file_to_data_uri(notion_path) if notion_path.exists() else ""

    cta_features = spec.get(
        "cta_features",
        [
            {"title": "매일 핵심 AI 브리핑 한눈에", "tag": "데일리 이슈"},
            {"title": "따라 하는 실전 사용법·활용 팁", "tag": "실전 가이드"},
            {"title": "AI 자동 세팅 .md 파일 무료 제공", "tag": "원클릭 다운로드"},
        ],
    )[:3]

    feat_html = ""
    for f in cta_features:
        feat_html += f"""
        <div style="background:#F1F5FF; border:1.5px solid #DBEAFE; border-radius:16px; padding:20px 22px; display:flex; flex-direction:column; gap:6px;">
          <div style="font-size:27px; font-weight:900; color:#0F172A; line-height:1.25;">{esc(f.get("title", ""))}</div>
          <div style="font-size:20px; font-weight:800; color:#2563EB;">{esc(f.get("tag", ""))}</div>
        </div>"""

    body = f"""
    <div class="wrap">
      <!-- Top Brand Pill -->
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <div style="display:inline-flex; align-items:center; gap:12px;">
          <span style="background:#FFFFFF; color:#1D4ED8; font-size:23px; font-weight:900; padding:10px 22px; border-radius:999px; border:2.5px solid #0F172A; box-shadow:0 4px 0 #0F172A;">
            ⚡ AI 데일리 트렌드 · GUIDE HUB
          </span>
        </div>
        <span style="background:rgba(15,23,42,0.35); color:#FFFFFF; font-size:22px; font-weight:800; padding:8px 18px; border-radius:999px; border:1px solid rgba(255,255,255,0.25);">
          5 / 5
        </span>
      </div>

      <!-- Bold Headline -->
      <div style="margin-top:34px;">
        <div style="font-size:60px; font-weight:900; line-height:1.2; color:#FFFFFF;">
          실전 사용법 &amp; .md 가이드,<br/>
          <span class="hl-yellow">프로필 링크</span>에서 바로 확인해요
        </div>
      </div>

      <!-- Center Neo-Editorial Hard-Shadow White Card (Live Guide Hub Preview + 3 Feature Rows) -->
      <div style="background:#FFFFFF; border:4px solid #0F172A; border-radius:28px; box-shadow:0 12px 0 #0F172A; padding:30px; display:flex; flex-direction:column; gap:20px;">
        <div style="display:flex; justify-content:space-between; align-items:center; padding-bottom:10px; border-bottom:2px solid #E2E8F0;">
          <span style="font-size:22px; font-weight:900; color:#475569;">aidailytrend.vercel.app</span>
          <span style="font-size:20px; font-weight:800; color:#2563EB; background:#EFF6FF; padding:5px 14px; border-radius:999px;">무료 열람</span>
        </div>
        <div style="display:flex; gap:22px; align-items:stretch;">
          <div style="width:41%; flex-shrink:0;">
            {_notion_mockup_html(notion_uri)}
          </div>
          <div style="flex:1; display:flex; flex-direction:column; justify-content:space-between; gap:14px;">
            {feat_html}
          </div>
        </div>
      </div>

      <!-- Bottom Yellow Follow CTA Pill + Save Note -->
      <div style="display:flex; flex-direction:column; align-items:center; gap:18px; margin-top:8px;">
        <div style="width:100%; background:#FACC15; color:#0F172A; border:3.5px solid #0F172A; box-shadow:0 8px 0 #0F172A; border-radius:999px; padding:24px 36px; text-align:center; font-size:33px; font-weight:900;">
          {esc(handle)} 팔로우하고 매일 받아보기
        </div>
        <div style="font-size:24px; font-weight:700; color:#DBEAFE; text-align:center;">
          프로필 링크에서 실전 가이드 무료 열람 · 저장해 두면 필요할 때 다시 볼 수 있어요
        </div>
      </div>

      {footer_html(4, 5, handle, mode="cta")}
    </div>"""
    return wrap_doc(body, "cta-slide")


def render_carousel(spec: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    handle = spec.get("handle", "@ai.daily.trend")
    date_str = spec.get("date", datetime.now().strftime("%Y-%m-%d"))
    items = spec.get("items", [])[:3]

    slides_html = [
        ("slide_01_cover.png", build_cover_slide(spec, handle)),
        ("slide_02_item1.png", build_item_slide(1, items[0], handle, date_str)),
        ("slide_03_item2.png", build_item_slide(2, items[1], handle, date_str)),
        ("slide_04_item3.png", build_item_slide(3, items[2], handle, date_str)),
        ("slide_05_cta.png", build_cta_slide(spec, handle)),
    ]

    paths = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)
        for fname, html_str in slides_html:
            page.set_content(html_str, wait_until="networkidle")
            out_p = out_dir / fname
            page.screenshot(path=str(out_p))
            paths.append(str(out_p.resolve()))
        b.close()

    thumbs = [Image.open(p_).resize((360, 450), Image.Resampling.LANCZOS) for p_ in paths]
    pad, gap = 28, 20
    sheet = Image.new("RGB", (pad * 2 + 360 * 5 + gap * 4, pad * 2 + 450), (15, 23, 42))
    for i, im in enumerate(thumbs):
        sheet.paste(im, (pad + i * (360 + gap), pad))
    sheet_path = out_dir / "carousel_preview_sheet_v2.png"
    sheet.save(sheet_path, quality=94)

    res = {"slides": paths, "preview_sheet": str(sheet_path.resolve())}
    print("[Carousel V3] DONE:", json.dumps(res, ensure_ascii=False), flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    render_carousel(spec, Path(args.out_dir))


if __name__ == "__main__":
    main()
