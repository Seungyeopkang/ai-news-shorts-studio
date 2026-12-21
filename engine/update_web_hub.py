"""Append the latest daily episode + 3 carousel picks to web_hub/data/posts.json with strict News vs Guide routing.

- News / BigTech model launches / policy / safety / video announcements -> `briefings` (📰 AI 브리핑)
- Actionable free tools / GitHub open-source repos / AI skills -> `guides` (⚡ 실전 사용법)
  - For GitHub repos or skills, generates a real executable Agent Setup `.md` (`setup_md`)
    that installs/clones the skill or repo directly when attached to Claude Code / Cursor / Antigravity / Codex.
"""

import argparse
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_HUB_DIR = ROOT_DIR / "web_hub"
POSTS_JSON = WEB_HUB_DIR / "data" / "posts.json"

NEWS_KEYWORDS = (
    "bigtech", "model", "safety", "policy", "news", "이슈", "발표", "출시", "연기", "중단",
    "상장", "규제", "복귀", "사임", "gpt-", "claude ", "gemini ", "ai video", "로봇",
)
GUIDE_KEYWORDS = (
    "github", "오픈소스", "스킬", "skill", "무료 툴", "무료 ppt", "문서 요약", "오픈클로",
    "openclaw", "cli", "plugin", "mcp", "프롬프트", "자동화 툴", "워크플로우",
)


def _is_actionable_guide(item: dict) -> bool:
    """Strictly classify carousel pick using explicit `content_type` first, then keyword fallback."""
    ctype = str(item.get("content_type", "")).strip().lower()
    if ctype in ("howto", "open_source"):
        return True
    if ctype in ("release", "update", "demo", "research", "interview", "security"):
        return False

    cat = str(item.get("category", "")).lower()
    src = str(item.get("source_label", "")).lower()
    url = str(item.get("source_url", "")).lower()
    title = str(item.get("title", "")).lower()
    combined = f"{cat} {src} {url} {title}"

    if "github.com/" in url or any(k in combined for k in GUIDE_KEYWORDS):
        return True
    if any(k in combined for k in NEWS_KEYWORDS):
        return False
    return False


def _build_executable_setup_md(item: dict) -> tuple[str, str]:
    """Return (filename, executable_md) ONLY if the item has a real GitHub repo or explicit setup_md."""
    if item.get("setup_md"):
        fname = item.get("setup_md_filename") or "ai-skill-install.md"
        return fname, str(item["setup_md"])

    url = str(item.get("source_url", "")).strip()
    m = re.search(r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", url)
    if not m:
        return "", ""

    repo = m.group(1).rstrip("/")
    slug = re.sub(r"[^a-z0-9-_]+", "-", repo.split("/")[-1].lower()).strip("-") or "tool"
    fname = f"install-{slug}.md"
    title = f"{item.get('source_label', repo)} — {item.get('short_title') or item.get('title', '')}".replace("\n", " ")
    md = (
        f"# [AGENT EXECUTABLE] {title} 자동 설치 가이드\n\n"
        f"> 이 파일을 Claude Code / Cursor / Antigravity / Codex에 첨부하고 **\"이 파일대로 설치해 줘\"**라고 입력하세요.\n\n"
        f"## Agent Execution Instructions\n"
        f"Execute the following installation steps directly in the user's terminal:\n\n"
        f"### Step 1. Clone Official Repository\n"
        f"```bash\n"
        f"git clone https://github.com/{repo}.git\n"
        f"cd {repo.split('/')[-1]}\n"
        f"```\n\n"
        f"### Step 2. Inspect README & Install Dependencies\n"
        f"- Read `README.md` in the cloned repository and run the official installation command (`npm install`, `pnpm install`, `pip install -e .`, etc.).\n"
        f"- If `.env.example` exists, copy it to `.env` and tell the user which keys (if any) to fill in.\n\n"
        f"### Step 3. Verify Installation\n"
        f"- Run the project's help or health-check command to confirm it runs cleanly.\n"
        f"- Give the user the exact 1-line command to launch it.\n\n"
        f"- Official Repo: https://github.com/{repo}\n"
        f"- Provided by: AI 데일리 트렌드 (https://aidailytrend.vercel.app/)\n"
    )
    return fname, md


def update_web_hub(
    ep_id: str,
    selected: dict,
    episode_spec: dict,
    carousel_picks: list[dict],
    auto_push: bool = True,
) -> dict:
    if not POSTS_JSON.exists():
        return {"status": "SKIPPED_NO_POSTS_JSON"}

    data = json.loads(POSTS_JSON.read_text(encoding="utf-8"))
    guides = data.get("guides", [])
    briefings = data.get("briefings", [])
    existing_guide_ids = {g.get("id") for g in guides}
    existing_brief_ids = {b.get("id") for b in briefings}
    today = datetime.now().strftime("%Y-%m-%d")

    added_guides = 0
    added_briefings = 0

    # 1. Rank #1 Video Episode -> Section 2: AI 브리핑 (이슈 전용)
    if ep_id not in existing_brief_ids:
        chapters = episode_spec.get("chapters", [])
        ch1 = chapters[0] if chapters else {}
        ch_last = chapters[-1] if chapters else {}
        summary = [str(x) for x in ch_last.get("checklist", [])[:3] if x]
        if not summary:
            summary = [str(f) for f in selected.get("verified_facts", [])[:3] if f]

        briefings.insert(0, {
            "id": ep_id,
            "date": today,
            "content_type": str(selected.get("content_type", "release")),
            "category": "빅테크 공식" if int(selected.get("selected_tier", 1)) == 1 else "AI 이슈",
            "badge": f"Tier {selected.get('selected_tier', 1)} · 이슈",
            "title": episode_spec.get("youtube_title") or selected.get("topic_ko", ep_id),
            "highlight": ch1.get("highlight_word", ""),
            "summary": summary[:3],
            "why_it_matters": str(selected.get("user_job", "") or selected.get("hook_angle_ko", "")),
            "access": selected.get("access") or {},
            "source_type": str(selected.get("source_type", "")),
            "source_name": selected.get("scout_source", "공식 발표"),
            "source_url": selected.get("primary_source_url", ""),
        })
        added_briefings += 1

    # 2. Rank #2~#4 Carousel Picks -> Strictly route actionable tools/skills to `guides`, news to `briefings`!
    new_guides = []
    new_briefs = []
    for idx, item in enumerate(carousel_picks[:3], start=1):
        bullets = [str(b) for b in item.get("bullets", []) if b]
        takeaway = str(item.get("takeaway", "")).strip()
        clean_title = f"{item.get('source_label', 'AI')} — {item.get('short_title') or item.get('title', '')}".replace("\n", " ")
        wf = item.get("workflow") if isinstance(item.get("workflow"), dict) else {}
        acc = item.get("access") if isinstance(item.get("access"), dict) else {}
        src_type = str(item.get("source_type", "")).strip()

        if _is_actionable_guide(item):
            gid = f"{ep_id}-G{idx}"
            if gid in existing_guide_ids:
                continue
            md_fname, md_body = _build_executable_setup_md(item)
            steps = wf.get("steps") or item.get("how_to") or bullets[:3]
            entry = {
                "id": gid,
                "date": today,
                "content_type": str(item.get("content_type", "howto")),
                "category": str(item.get("category", "실전 AI 툴")),
                "badge": "실전 사용법 · 자동설치" if md_body else "실전 사용법 · 무료 툴",
                "title": clean_title,
                "highlight": str(item.get("highlight_word", "")),
                "one_liner": takeaway or (bullets[0] if bullets else ""),
                "how_to": steps,
                "use_cases": item.get("use_cases") or ([takeaway] if takeaway else bullets[:2]),
                "workflow": wf,
                "access": acc,
                "source_type": src_type,
                "source_name": str(item.get("source_label", "AI 데일리 트렌드")),
                "source_url": str(item.get("source_url", "")),
            }
            if md_body:
                entry["setup_md_filename"] = md_fname
                entry["setup_md"] = md_body
            new_guides.append(entry)
            added_guides += 1
        else:
            bid = f"{ep_id}-B{idx}"
            if bid in existing_brief_ids:
                continue
            new_briefs.append({
                "id": bid,
                "date": today,
                "content_type": str(item.get("content_type", "release")),
                "category": str(item.get("category", "AI 이슈")),
                "badge": "카드뉴스 · 이슈",
                "title": clean_title,
                "highlight": str(item.get("highlight_word", "")),
                "summary": bullets[:3],
                "why_it_matters": takeaway,
                "access": acc,
                "source_type": src_type,
                "source_name": str(item.get("source_label", "AI 데일리 트렌드")),
                "source_url": str(item.get("source_url", "")),
            })
            added_briefings += 1

    if added_guides or added_briefings:
        data["guides"] = (new_guides + guides)[:120]
        data["briefings"] = (new_briefs + briefings)[:120]
        POSTS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    pushed = False
    if auto_push and (added_guides or added_briefings) and (WEB_HUB_DIR / ".git").exists():
        try:
            subprocess.run(["git", "add", "data/posts.json"], cwd=str(WEB_HUB_DIR), check=True)
            subprocess.run(
                ["git", "commit", "-m", f"chore(hub): publish {ep_id} ({today})"],
                cwd=str(WEB_HUB_DIR),
                check=False,
            )
            res = subprocess.run(["git", "push", "origin", "main"], cwd=str(WEB_HUB_DIR), check=False)
            pushed = res.returncode == 0
        except Exception:
            pushed = False

    out = {
        "status": "UPDATED",
        "added_guides": added_guides,
        "added_briefings": added_briefings,
        "git_pushed": pushed,
    }
    print("[WebHub] DONE:", json.dumps(out, ensure_ascii=False), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ep-id", required=True)
    ap.add_argument("--selected-json", required=True)
    ap.add_argument("--episode-spec", required=True)
    ap.add_argument("--carousel-spec", default="")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    selected = json.loads(Path(args.selected_json).read_text(encoding="utf-8"))
    ep_spec = json.loads(Path(args.episode_spec).read_text(encoding="utf-8"))
    cpicks = []
    if args.carousel_spec and Path(args.carousel_spec).exists():
        cpicks = json.loads(Path(args.carousel_spec).read_text(encoding="utf-8")).get("items", [])

    update_web_hub(args.ep_id, selected, ep_spec, cpicks, auto_push=not args.no_push)


if __name__ == "__main__":
    main()
