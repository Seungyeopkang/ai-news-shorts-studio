"""AI News Shorts Daily Orchestration Workflow (Korean V3.3 Golden Studio).

7-Phase Pipeline:
1. History & 14-Day Dedup Check (`flash_lite`)
2. 4-Scout Parallel Swarm (`flash` x 4 -> S1 BigTech, S2 Demos, S3 Practical Tools, S4 GitHub/Skills)
   * Skipped automatically if `override_topic` is passed (direct backend test mode)
3. Hierarchical Priority Editor Gate (`inherit`): Tier 1 (S1) > Tier 2 (S2) > Tier 3 (S3) > Tier 4 (S4) + 2-Way Visual Router
4. Asset Hunter (`flash` + `engine/asset_hunter.py` with Playwright + yt-dlp + Wikimedia + S+~B Cleanliness Grader)
5. Korean Shorts Scriptwriter (`inherit`): @ai.antenna.kr calm 해요체 + 01~06 chapters + rapid 52px subtitles + V3.3 scene JSON
6. Production Builder (`engine/render_episode.py` with unified Orus 1.0x TTS) + QA Supervisor (`pro`) retry loop
7. Package to `ready_to_upload/<ep_id>/` (MP4 + upload_pack.txt + QA sheet) & update `history.json`
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

DRY_RUN = bool(args.get("dry_run", False))
OVERRIDE_TOPIC = str(args.get("override_topic", "")).strip()
SKIP_HISTORY_UPDATE = bool(args.get("skip_history_update", False))
DM_MODE = bool(args.get("dm_mode", False))  # False during 10-post warmup; True enables Instagram DM CTA
CHANNEL_HANDLE = str(args.get("handle", "@ai.daily.trend"))
AUTO_UPLOAD_YOUTUBE = bool(args.get("auto_upload_youtube", True))
UPLOAD_PRIVACY = str(args.get("upload_privacy", "private")).strip() or "private"
SCHEDULE_KR_MORNING = bool(args.get("schedule_kr_morning", True))
ARCHIVE_DRIVE = bool(args.get("archive_drive", True))
AUTO_UPLOAD_INSTAGRAM = bool(args.get("auto_upload_instagram", True))
AUTO_UPLOAD_THREADS = bool(args.get("auto_upload_threads", True))

with open("orchestration/config.json", "r", encoding="utf-8") as f:
    ORCH = json.load(f)

CHANNEL_PERSONA = {}
if os.path.isfile("orchestration/channel_persona.json"):
    with open("orchestration/channel_persona.json", "r", encoding="utf-8") as pf:
        CHANNEL_PERSONA = json.load(pf)

MODELS = ORCH["agent_models"]
PATHS = ORCH["paths"]
SWARM = ORCH["scout_swarm"]
PRIORITY = ORCH["hierarchical_priority"]

PYTHON_EXE = r"C:\Users\user\anaconda3\python.exe"
if not os.path.isfile(PYTHON_EXE):
    PYTHON_EXE = shutil.which("python") or sys.executable

os.makedirs(PATHS["ready_dir"], exist_ok=True)
os.makedirs(PATHS["episodes_dir"], exist_ok=True)

# ---------------------------------------------------------------------------
# PHASE 1: History & 14-Day Dedup Check
# ---------------------------------------------------------------------------
phase("1. History & 14-Day Dedup Check")
with open(PATHS["history_file"], "r", encoding="utf-8") as hf:
    HIST = json.load(hf)

TODAY_STR = datetime.now().strftime("%Y-%m-%d")
import re as _re_ep
_max_ep = int(HIST.get("last_episode_num", 0))
for _ep in HIST.get("episodes", []):
    _m = _re_ep.match(r"^NEWS-(\d+)$", str(_ep.get("episode_id", "")))
    if _m:
        _max_ep = max(_max_ep, int(_m.group(1)))
for _d in os.listdir(PATHS["ready_dir"]):
    _m = _re_ep.match(r"^NEWS-(\d+)$", _d)
    if _m and os.path.isfile(os.path.join(PATHS["ready_dir"], _d, "upload_status.json")):
        _max_ep = max(_max_ep, int(_m.group(1)))
next_num = _max_ep + 1
EP_ID = f"NEWS-{next_num:03d}" if not OVERRIDE_TOPIC else f"TEST-{datetime.now().strftime('%H%M%S')}"
recent_topics = []
for ep in HIST.get("episodes", [])[-14:]:
    if ep.get("topic"):
        recent_topics.append(ep["topic"])
    for ct in ep.get("carousel_topics", []):
        if ct:
            recent_topics.append(ct)
recent_urls = [ep.get("source_url", "") for ep in HIST.get("episodes", [])[-14:]]
log(f"Date: {TODAY_STR} | Episode ID: {EP_ID} | Override Topic: '{OVERRIDE_TOPIC or 'NONE (Full Swarm)'}' | Blocked recent: {len(recent_topics)}")

# ---------------------------------------------------------------------------
# PHASE 2 & 3: 4-Scout Parallel Swarm + Hierarchical Editor Gate
# ---------------------------------------------------------------------------
if OVERRIDE_TOPIC:
    phase("2-3. Direct Topic Research (Override Mode)")
    selected = await agent(
        f"""You are the Senior AI News Editor & Fact-Checker.
The user requested a direct pipeline test on the specific topic:
"{OVERRIDE_TOPIC}"

Use `search_web` (2-3 targeted queries) to find the latest verified real facts, primary source URLs (news articles, official blogs, Wikipedia/Wikimedia), exact numbers/dates, and real photo/video search leads about this exact topic.
Remember: NEVER invent or hallucinate facts. If the topic refers to a real recent event (or if there is a specific real nuance/clarification in the news), stick strictly to verified facts from your web search.

Return JSON via `finish` with:
- selected_tier (1..4)
- scout_source ("override")
- topic_ko (crisp Korean topic title)
- primary_source_url (verified URL)
- secondary_urls (array of 1-2 additional verified article/official URLs)
- video_urls (array of any verified YouTube/demo video URLs, or empty array)
- photo_queries (array of 2-3 crisp English Wikimedia Commons search queries for real press/person/company photos, e.g. ["Jensen Huang NVIDIA", "NVIDIA headquarters"])
- verified_facts (array of 4-6 bullet facts strictly verified from search_web)
- recommended_route ("A_demo_hybrid" or "B_ui_mockup")
- hook_angle_ko (1-sentence @ai.antenna.kr style hook angle)""",
        schema={
            "type": "object",
            "properties": {
                "selected_tier": {"type": "integer"},
                "scout_source": {"type": "string"},
                "topic_ko": {"type": "string"},
                "primary_source_url": {"type": "string"},
                "secondary_urls": {"type": "array", "items": {"type": "string"}},
                "video_urls": {"type": "array", "items": {"type": "string"}},
                "photo_queries": {"type": "array", "items": {"type": "string"}},
                "verified_facts": {"type": "array", "items": {"type": "string"}},
                "recommended_route": {"type": "string"},
                "hook_angle_ko": {"type": "string"},
            },
            "required": [
                "selected_tier", "scout_source", "topic_ko", "primary_source_url",
                "secondary_urls", "video_urls", "photo_queries", "verified_facts",
                "recommended_route", "hook_angle_ko",
            ],
        },
        role="Override Topic Editor",
        model=MODELS["editor_gate"],
    )
else:
    phase("2. 4-Scout Parallel News Swarm (S1 BigTech | S2 Demos | S3 Tools | S4 GitHub)")

    def _make_scout(spec):
        sources_txt = "\n".join(f"- {s}" for s in spec["sources"])
        freshness_rule = (
            f"STRICT FRESHNESS WINDOW: Today is {TODAY_STR}. ONLY return news/demos published or announced within the LAST 72 HOURS (3 days) from {TODAY_STR}. "
            f"HARD-REJECT anything older than 3 days (e.g. 1-2 week old model launches) — this is a DAILY breaking news channel!"
            if spec["tier"] in (1, 2)
            else f"STRICT FRESHNESS WINDOW: Today is {TODAY_STR}. ONLY return tools/repos newly launched, updated, or actively trending within the LAST 7 DAYS from {TODAY_STR}. "
                 f"HARD-REJECT old/stale news from 2+ weeks ago!"
        )
        return agent(
            f"""You are {spec["role"]} (Tier {spec["tier"]}).
Today's Date: {TODAY_STR}
{freshness_rule}

Scan broadly across these sources using 2-3 targeted `search_web` queries (include recent month/date keywords like "{TODAY_STR[:7]}"):
{sources_txt}

Avoid already-covered topics (both video and card-news): {recent_topics}

Return your Top {spec["return_top"]} strongest, verified, FRESH candidates for a Korean general-audience (2030 non-developer friendly) daily AI Shorts channel via `finish`.
For EVERY candidate, extract:
- `published_date` (`YYYY-MM-DD`)
- `content_type`: one of `"release" | "update" | "howto" | "demo" | "open_source" | "research" | "interview" | "security"`
- `source_type`: `"official" | "paper" | "firsthand" | "reporting" | "social"` (be honest — a tech blog/press article is `"reporting"`, NOT `"official"`!)
- `user_job`: concrete 1-line task a Korean 2030 user can solve or understand right away
- `access_note`: verified price / plan / Korea availability (write `"미확인"` if not explicitly verified — NEVER guess!)
Score each candidate's `impact_score` (1.0-10.0) honestly:
- 9.0-10.0: Major frontier model launch, huge BigTech CEO/product bombshell, or viral mind-blowing demo (within last 72h)
- 7.5-8.9: Strong practical free tool, reproducible workflow/prompt, impressive demo, or major open-source/skill release (fresh)
- <7.5: Minor update, stale (>3d for news / >7d for tools), or niche dev-only news""",
            schema={
                "type": "object",
                "properties": {
                    "scout_id": {"type": "string"},
                    "tier": {"type": "integer"},
                    "candidates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "company_or_project": {"type": "string"},
                                "content_type": {"type": "string"},
                                "published_date": {"type": "string"},
                                "summary": {"type": "string"},
                                "user_job": {"type": "string"},
                                "access_note": {"type": "string"},
                                "source_url": {"type": "string"},
                                "source_type": {"type": "string"},
                                "has_demo_video": {"type": "boolean"},
                                "video_url": {"type": "string"},
                                "impact_score": {"type": "number"},
                                "why_general_public_cares": {"type": "string"},
                            },
                            "required": [
                                "title", "company_or_project", "content_type", "published_date", "summary",
                                "user_job", "access_note", "source_url", "source_type",
                                "has_demo_video", "video_url", "impact_score", "why_general_public_cares",
                            ],
                        },
                    },
                },
                "required": ["scout_id", "tier", "candidates"],
            },
            role=spec["role"],
            model=MODELS["scouts"],
        )

    scout_results = await parallel(SWARM, _make_scout)
    log("All 4 Scouts completed. Running Hierarchical Priority Editor Gate...")

    phase("3. Hierarchical Priority Editor Gate (S1 > S2 > S3 > S4) + 2-Way Router")
    _practical_days = ORCH.get("practical_tool_days_weekday", [1, 5])
    _is_practical_day = datetime.now().weekday() in _practical_days
    _selection_priority_block = (
        f"""TODAY IS PRACTICAL TOOL / SKILL DAY (Tue/Sat — Drive Website & .md Setup Guide Traffic!):
0. HARD FRESHNESS GATE (Today = {TODAY_STR}): DISCARD any news/demo candidate published more than 3 days ago (and any tool/GitHub candidate older than 7 days). NEVER repeat any topic in `Blocked recent`: {recent_topics}.
1. PRIMARY PRIORITY ON TUE/SAT (S4 GitHub Open-Source / AI Agent Skill OR S3 Free Practical Tool, impact_score >= 7.0):
   - PICK an actionable free AI tool, MCP server, open-source project, or installable AI Agent Skill (`content_type` MUST be `"howto"` or `"open_source"`) that viewers can IMMEDIATELY install or copy-paste today!
   - MUST include executable `setup_md` (exact install commands / `SKILL.md` rules) and `workflow` (`input`, `tool`, `steps`, `output`) so viewers have a concrete reason to visit our web hub (`aidailytrend.vercel.app`) to copy-paste!
   - Prefer candidates with real visual demo/screenshots/GIFs so the video still looks crisp and dynamic.
2. FALLBACK ONLY if zero qualifying S3/S4 practical candidates exist: fall back to Tier 1 (S1 BigTech) > Tier 2 (S2 Demo).
3. Put the best remaining BigTech / Demo news into `carousel_picks` (#2-#4) so viewers still get today's top AI news in the 5-slide card-news!"""
        if _is_practical_day
        else f"""STRICT HIERARCHICAL SELECTION RULE (follow in exact order):
0. HARD FRESHNESS GATE (Today = {TODAY_STR}): DISCARD any news/demo candidate published more than 3 days ago (and any tool/GitHub candidate older than 7 days) — NEVER pick 1-2 week old launches for either #1 video OR #2-#4 `carousel_picks`! Also NEVER repeat any topic in `Blocked recent`: {recent_topics}.
1. Tier 1 (S1 BigTech Official): If there is a major BigTech launch / new AI model / major CEO or company news (impact_score >= 8.0) that fits our channel persona, PICK IT FIRST.
   - VISUAL TIE-BREAKER (CRITICAL): If a text-only essay topic (e.g., behind Cloudflare with `has_demo_video=false` and no strong visuals) is within 0.3 points of a visually rich BigTech/Robotics demo topic (`has_demo_video=true` or rich official visuals), ALWAYS prefer the visually rich topic so the rendered video has real motion/photos!
   - IMPORTANT: If the Tier 1 winner is a NEW AI MODEL release, explicitly search & include verified **benchmark scores / model comparisons / speed or price numbers** in `verified_facts` so the Visual Prep & Chart Helper can render a real comparison chart or gauge!
2. Tier 2 (Any Hot AI WITH Verified Real Demo Video): If no Tier 1 winner meets threshold, look across ALL 4 scouts (S2 demos/robotics/3D, S3 useful tools, S4 high-star GitHub repos) and pick the highest-impact candidate that has a **verified real demo video (`has_demo_video=true` and valid `video_url` or official page with embedded video)** (impact_score >= 7.5).
3. Tier 3 (S3 Practical Everyday Tools without demo video): Only if Tiers 1-2 have no qualifying winner, pick the best free everyday/office AI tool (impact_score >= 7.0).
4. Tier 4 (S4 GitHub Open-Source/Skills without demo video): Only if Tiers 1-3 are quiet, pick the best GitHub skill/guide."""
    )
    log(f"Editorial Day Mode: {'PRACTICAL_TOOL_SKILL_DAY (Tue/Sat)' if _is_practical_day else 'NEWS_FIRST_DAY'}")
    selected = await agent(
        f"""You are the Chief Editor of a top Korean Daily AI Shorts channel.
CHANNEL PERSONA & BRAND FIT (ALWAYS balance external trend score WITH our channel identity — reject off-brand noise!):
{json.dumps(CHANNEL_PERSONA, ensure_ascii=False)}

Review all candidates gathered by the 4-Scout Swarm:
{json.dumps(scout_results, ensure_ascii=False)}

{_selection_priority_block}

Verify the winning story's facts with 1 quick `search_web` call if needed so there are ZERO hallucinations.
Also decide `recommended_route`:
- `"A_demo_hybrid"` if we have real demo video or strong real editorial/product photos
- `"B_ui_mockup"` if it's an abstract tool/skill best explained via Korean UI mockups & gauges

MANDATORY 5-AXIS SHORTS ANALYSIS (`shorts_5_axis`):
Explicitly design all 5 axes for the winning topic:
1. `first_3s_hook`: sharp opening hook for seconds 0-3 — FIRST check if there is a **natural, genuinely relevant familiar anchor** that Korean 2030 viewers already know (a hot AI tool/trend or everyday paid app like 포토샵, 캡컷, 노션, 엑셀, 피클, 커서, 챗GPT) to frame it as `"[익숙한 대상]의 [브랜드] 버전?"` or `"[유료앱] 대체하는 무료 AI"` (**OPTIONAL — ONLY when the functional analogy is 100% natural; NEVER force a cringe/unrelated analogy!**). If no natural anchor fits, use a crisp number/contrast/question hook. NEVER open with an unfamiliar product name alone!
2. `structure_and_loop`: crisp 6-chapter pacing flow from hook to wrap-up CTA
3. `comment_debate_trigger`: one open question or relatable debate angle that makes Korean 2030 viewers comment
4. `editing_style`: best V3.3 visual mix (demo video/chart/gauge/UI) for this specific topic
5. `viral_hypothesis`: 1-sentence hypothesis on why viewers will watch to 100%, save, and comment

Return JSON via `finish`.
EVIDENCE & ACCESS INTEGRITY (CHOI BENCHMARK STANDARD):
- Fill `content_type` (`release|update|howto|demo|open_source|research|interview|security`), `user_job`, `source_type` (`official|paper|firsthand|reporting|social`), and `access` (`price`, `plan`, `region` — write `"미확인"` if not explicitly verified; NEVER claim `"직접 테스트"`!).
- Fill `claims`: array of `{{claim, source_url, source_type, status}}` so every major number/feature is tied to its real source grade (do not upgrade secondary `"reporting"` into `"official"`!).
- Also include `carousel_picks` (3 non-overlapping Rank #2, #3, #4 items from the swarm for the 5-slide V3 magazine card-news!).
MANDATORY `carousel_picks` MIX RULE:
- At least **1 of the 3 `carousel_picks` MUST be an actionable AI Skill / GitHub Open-Source / Free Practical Tool (`content_type` = `"howto"` or `"open_source"`)** from Scout S4 or S3.
- For EVERY carousel pick, include `content_type`, `source_type`, `source_url` (real verified URL), `access` (`price/plan/region` or `"미확인"`), and for `howto`/`open_source` picks fill `workflow` (`input`, `tool`, `steps`, `output`) AND `setup_md` (executable Agent Setup Markdown with exact `SKILL.md` rules or `git clone` + install commands; leave `setup_md` as `""` for pure news items).""",
        schema={
            "type": "object",
            "properties": {
                "selected_tier": {"type": "integer"},
                "scout_source": {"type": "string"},
                "content_type": {"type": "string"},
                "topic_ko": {"type": "string"},
                "user_job": {"type": "string"},
                "primary_source_url": {"type": "string"},
                "source_type": {"type": "string"},
                "secondary_urls": {"type": "array", "items": {"type": "string"}},
                "video_urls": {"type": "array", "items": {"type": "string"}},
                "photo_queries": {"type": "array", "items": {"type": "string"}},
                "verified_facts": {"type": "array", "items": {"type": "string"}},
                "access": {
                    "type": "object",
                    "properties": {
                        "price": {"type": "string"},
                        "plan": {"type": "string"},
                        "region": {"type": "string"},
                    },
                    "required": ["price", "plan", "region"],
                },
                "claims": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "claim": {"type": "string"},
                            "source_url": {"type": "string"},
                            "source_type": {"type": "string"},
                            "status": {"type": "string"},
                        },
                        "required": ["claim", "source_url", "source_type", "status"],
                    },
                },
                "recommended_route": {"type": "string"},
                "hook_angle_ko": {"type": "string"},
                "shorts_5_axis": {
                    "type": "object",
                    "properties": {
                        "first_3s_hook": {"type": "string"},
                        "structure_and_loop": {"type": "string"},
                        "comment_debate_trigger": {"type": "string"},
                        "editing_style": {"type": "string"},
                        "viral_hypothesis": {"type": "string"},
                    },
                    "required": ["first_3s_hook", "structure_and_loop", "comment_debate_trigger", "editing_style", "viral_hypothesis"],
                },
                "carousel_picks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content_type": {"type": "string"},
                            "category": {"type": "string"},
                            "source_label": {"type": "string"},
                            "source_type": {"type": "string"},
                            "source_url": {"type": "string"},
                            "short_title": {"type": "string"},
                            "title": {"type": "string"},
                            "highlight_word": {"type": "string"},
                            "bullets": {"type": "array", "items": {"type": "string"}},
                            "takeaway": {"type": "string"},
                            "access": {
                                "type": "object",
                                "properties": {
                                    "price": {"type": "string"},
                                    "plan": {"type": "string"},
                                    "region": {"type": "string"},
                                },
                                "required": ["price", "plan", "region"],
                            },
                            "workflow": {
                                "type": "object",
                                "properties": {
                                    "input": {"type": "string"},
                                    "tool": {"type": "string"},
                                    "steps": {"type": "array", "items": {"type": "string"}},
                                    "output": {"type": "string"},
                                },
                            },
                            "setup_md": {"type": "string"},
                        },
                        "required": ["content_type", "category", "source_label", "source_type", "source_url", "short_title", "title", "bullets", "takeaway", "access", "setup_md"],
                    },
                },
            },
            "required": [
                "selected_tier", "scout_source", "content_type", "topic_ko", "user_job",
                "primary_source_url", "source_type", "secondary_urls", "video_urls",
                "photo_queries", "verified_facts", "access", "claims",
                "recommended_route", "hook_angle_ko", "shorts_5_axis", "carousel_picks",
            ],
        },
        role="Chief Editor Gate",
        model=MODELS["editor_gate"],
    )

log(f"SELECTED [Tier {selected['selected_tier']} | {selected['recommended_route']}]: {selected['topic_ko']}")

# ---------------------------------------------------------------------------
# PHASE 4: Asset Hunter (Playwright + yt-dlp + Wikimedia + S+~B Grader)
# ---------------------------------------------------------------------------
phase("4. Asset Hunter (Playwright + yt-dlp + Cleanliness Grader)")
ep_dir = os.path.join(PATHS["episodes_dir"], EP_ID)
assets_dir = os.path.join(ep_dir, "assets")
os.makedirs(assets_dir, exist_ok=True)

hunt_plan = {
    "page_urls": [u for u in ([selected["primary_source_url"]] + selected.get("secondary_urls", [])) if u and u.startswith("http") and "vertexaisearch" not in u][:3],
    "video_urls": [u for u in selected.get("video_urls", []) if u and u.startswith("http")][:3],
    "photo_queries": selected.get("photo_queries", [])[:3],
    "direct_image_urls": [],
}
hunt_plan_path = os.path.join(ep_dir, "hunt_plan.json")
with open(hunt_plan_path, "w", encoding="utf-8") as f:
    json.dump(hunt_plan, f, ensure_ascii=False, indent=2)

subprocess.run(
    [PYTHON_EXE, PATHS["asset_hunter_script"], "--plan", hunt_plan_path, "--out", assets_dir],
    check=True,
)

manifest_path = os.path.join(assets_dir, "assets_manifest.json")
if os.path.exists(manifest_path):
    with open(manifest_path, "r", encoding="utf-8") as mf:
        ASSETS_MANIFEST = json.load(mf)
else:
    ASSETS_MANIFEST = {"videos": [], "images": [], "screenshots": [], "recommended_route": "B_ui_mockup"}

log(
    f"Assets hunted: videos={len(ASSETS_MANIFEST.get('videos', []))}, "
    f"images={len(ASSETS_MANIFEST.get('images', []))}, "
    f"screenshots={len(ASSETS_MANIFEST.get('screenshots', []))} | "
    f"route={ASSETS_MANIFEST.get('recommended_route')}"
)

# ---------------------------------------------------------------------------
# PHASE 4B: Visual Prep & Chart Helper ("허드렛일 에이전트" — flash)
# ---------------------------------------------------------------------------
phase("4B. Visual Prep & Chart Helper (Data/Chart/Asset Matcher)")
visual_prep = await agent(
    f"""You are the Visual Prep & Data Helper Agent ("허드렛일 담당").
Your job is to prepare clean visual building blocks for the Scriptwriter so no chapter ever uses mismatched photos (like a random server rack for stock news) or clipped text-baked OG banners.

Topic: {selected["topic_ko"]}
Verified Facts: {json.dumps(selected["verified_facts"], ensure_ascii=False)}
Raw Hunted Assets: {json.dumps(ASSETS_MANIFEST, ensure_ascii=False)}

Tasks:
1. If the topic mentions stock movement, market cap, benchmark scores, or growth trends, prepare `suggested_chart`: a 4-point mini trend chart (`chart_subtitle`, `badge`, `chart_points`: array of `{{label, y (15-90), val}}`) strictly reflecting verified directional facts (never invent fake exact stock prices if unverified; use directional labels like "사임", "급락", "지지", "복귀").
2. Filter `clean_media_paths`: list only the best non-clipped, non-text-banner asset paths with a short Korean description of what each image/video actually shows.
3. Recommend which chapter (if any) should use `"trend_chart"` instead of a photo.

Return JSON via `finish`.""",
    schema={
        "type": "object",
        "properties": {
            "needs_trend_chart": {"type": "boolean"},
            "suggested_chart": {
                "type": "object",
                "properties": {
                    "chart_subtitle": {"type": "string"},
                    "badge": {"type": "string"},
                    "chart_points": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "y": {"type": "integer"},
                                "val": {"type": "string"},
                            },
                            "required": ["label", "y"],
                        },
                    },
                },
            },
            "clean_media_notes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "what_it_shows": {"type": "string"},
                    },
                    "required": ["path", "what_it_shows"],
                },
            },
            "visual_direction_tip": {"type": "string"},
        },
        "required": ["needs_trend_chart", "clean_media_notes", "visual_direction_tip"],
    },
    role="Visual Prep & Chart Helper",
    model=MODELS["asset_hunter"],
)
log(f"Visual Prep: needs_chart={visual_prep['needs_trend_chart']} | clean_assets={len(visual_prep['clean_media_notes'])}")

# ---------------------------------------------------------------------------
# PHASE 5 & 6: Korean Scriptwriter -> V3.3 Builder -> Pro QA Supervisor Loop
# ---------------------------------------------------------------------------
qa_feedback = ""
approved = False
qa_report = {}
render_meta = {}
spec_path = os.path.join(ep_dir, "episode_spec.json")

with open(PATHS["qa_rules_file"], "r", encoding="utf-8") as qf:
    QA_RULES = json.load(qf)

for attempt in range(1, 4):
    phase(f"5. Korean Scriptwriter & Visual Spec (Attempt {attempt})")
    episode_spec = await agent(
        f"""You are the Lead Korean Shorts Scriptwriter & Visual Director (@ai.antenna.kr tone + V3.3 neo-editorial layout).
Write a complete 6-chapter episode specification JSON for:
- Episode ID: {EP_ID}
- Topic: {selected["topic_ko"]} (content_type: {selected.get("content_type", "release")})
- User Job (what Korean 2030 viewers gain): {selected.get("user_job", "")}
- Access / Plan / Region (NEVER fabricate if "미확인"): {json.dumps(selected.get("access", {}), ensure_ascii=False)}
- Verified Facts & Source-Graded Claims (USE ONLY THESE — ZERO HALLUCINATION; attribute secondary reporting honestly): {json.dumps(selected.get("claims") or selected["verified_facts"], ensure_ascii=False)}
- Primary Source: {selected["primary_source_url"]} ({selected.get("source_type", "reporting")})
- Hook Angle: {selected["hook_angle_ko"]}
- 5-Axis Shorts Strategy (MUST reflect in Ch 01 hook & Ch 06 comment trigger): {json.dumps(selected.get("shorts_5_axis", {}), ensure_ascii=False)}

CONTENT-TYPE FORMAT GUIDE (pick the exact flow matching `content_type`):
- A. 뉴스형 (`release`/`update`/`security`): 0~3초 사용자 변화 → 발표 주체·기능 → 이전 대비 차이 → 실사용 예시 → 가격/플랜/지역 조건 중 핵심 1개
- B. 활용형 (`howto`): 0~3초 해결할 작업·결과물 → 필요한 도구·입력 → 2~3단계 절차 → 실제 결과·주의 조건
- C. 오픈소스·데모형 (`open_source`/`demo`): 0~3초 움직이는 데모 결과 → 해결 문제 → 작동 원리(입력→출력) → 대상 사용자·설치/실행 조건
- D. 연구·발언형 (`research`/`interview`): 0~3초 연구 질문/화제 발언 → 누가 말했는지·핵심 결과 → 실험 조건/반대 근거/한계(전망을 확정 사실로 단정 금지!) → 실생활 의미
- Available Real Assets (pick exact `path` strings from here for `media_path`!):
{json.dumps(ASSETS_MANIFEST, ensure_ascii=False)}
- Visual Prep & Chart Helper Recommendations (USE `trend_chart` when `needs_trend_chart=true`!):
{json.dumps(visual_prep, ensure_ascii=False)}
- QA Rules: {json.dumps(QA_RULES, ensure_ascii=False)}
{f'- PREVIOUS QA FEEDBACK TO FIX: {qa_feedback}' if qa_feedback else ''}

STRICT WRITING RULES:
1. Natural Korean 해요체 (`~해요`, `~잖아요`, `~예요`). ZERO banned AI clichés (`미쳤습니다`, `혁명`, `시대가 열렸습니다`, `충격`, `역대급`, `잠깐, 이거`). ZERO filler greetings/intros — jump straight into the hook on second 0!
2. 6-TYPE HOOK BRAINSTORM -> PICK STRONGEST 1 (Ch 01):
   - **Priority 1 (Optional — ONLY if genuinely natural, ZERO forced analogies!)**: ⑥ **트렌드·일상앱 앵커 비유형** — When the topic naturally parallels a hot trending service or familiar paid app Korean 2030 viewers already know (e.g. `"피클의 클로드 버전?"`, `"포토샵 누끼 무료 대체"`, `"캡컷 대신 무료 오픈소스"`), frame Ch 01 `title`, opening `tts`, and `youtube_title` with that familiar anchor first (strictly as a functional analogy, NEVER implying official partnership!). If no natural comparison exists, SKIP this type — NEVER force it!
   - **Priority 2 (Always draft & compare)**: ① 상식 파괴형 ② 손실 회피형 ③ 숫자 증명형 ④ 공감 자극형 ⑤ 역발상 질문형 (<=15 chars each, zero fluff).
   - **HARD RULE**: NEVER open Ch 01 `tts` or `title` with an unfamiliar new English product name alone — lead with the familiar analogy, concrete result, or number first, then reveal the product name in sentence 2!
3. RETENTION BRIDGE (Ch 02 -> Ch 03): Insert one natural curiosity bridge line transitioning from Ch 02 into Ch 03 (e.g. `"근데 여기서 하나 더 봐야 해요"`, `"근데 진짜 핵심은 다음이에요"`) so viewers don't drop off at the 10-15s mark.
4. Exactly 6 chapters (`01`..`06`). Keep Chapters 01-05 crisp and tight (~32-38s spoken total, 1-2 short sentences per chapter) so with the ~7s Ch 06 ending total duration stays strictly inside 40-49 seconds (NEVER over 52s!). Vary sentence endings (`~해요`, `~거든요`, `~예요`, `~죠`).
5. VERBATIM SUBTITLE SYNC (CRITICAL): Each chapter's `subtitles` array MUST be the EXACT spoken words of that chapter's `tts` split sequentially into 3-4 short chunks (6-16 chars each) in the EXACT SAME word order — NEVER paraphrase, reorder, or add/drop words between `tts` and `subtitles`! Wrap 1 key phrase per chunk in `<em>키워드</em>` for yellow highlight.
6. Choose diverse `scene_type` values (NEVER repeat `before_after` twice, and keep at least 3 chapters with real media/screenshots):
   - `"media_hook"` (Chapter 1 — use best video or S+/S image in `media_path`, ALWAYS fill `card2_title` & `card2_emphasis`)
   - `"gauge_bars"` (3 bars with label, value, pct + stamp_text + footer_left/footer_right — ZERO empty space)
   - `"trend_chart"` (animated SVG line chart for stock/metric/benchmark swings — fill `chart_subtitle`, `badge`, `chart_points`, `tip_left`, `tip_right`)
   - `"official_capture"` (use screenshot or photo in `media_path` + typing_text + 3 short specs <= 9 chars)
   - `"media_insight"` (use real video/photo in `media_path` + tip_left/tip_right)
   - `"chat_or_quote"` (use real video/photo in `media_path` + typing_text <= 20 chars + badge)
   - `"before_after"` (old_label/old_text vs new_label/new_text + tip_left/tip_right)
   - `"wrap_checklist"` (Chapter 6 — use best text-free photo/video + 3 checklist items + comment CTA)
7. NEVER invent fake file paths! Only use exact `path` values from `Available Real Assets` (or `""` if a scene is pure UI mockup like `gauge_bars` or `before_after`).
8. Also generate platform-tailored copy:
   - `youtube_title`: crisp Korean Shorts title
   - `instagram_caption`: @ai.antenna.kr style summary + **A vs B binary-choice comment question** (양자택일 댓글 유도, e.g. "바로 써볼래요 vs 아직 지켜볼래요?" — NO external links during warmup!)
   - `naver_clip_title`: factual, search-SEO Korean title (no clickbait, includes exact company/product keywords for Naver Search)
   - `threads_hook`: 1 short curiosity-provoking conversational Korean line (with a crisp A vs B choice when natural)
   - `hashtags`: 6-8 relevant Korean/English tags

Return the full JSON via `finish`.""",
        schema={
            "type": "object",
            "properties": {
                "episode_id": {"type": "string"},
                "youtube_title": {"type": "string"},
                "instagram_caption": {"type": "string"},
                "naver_clip_title": {"type": "string"},
                "threads_hook": {"type": "string"},
                "hashtags": {"type": "array", "items": {"type": "string"}},
                "chapters": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "scene_type": {"type": "string"},
                            "chapter_tag": {"type": "string"},
                            "title": {"type": "string"},
                            "highlight_word": {"type": "string"},
                            "tts": {"type": "string"},
                            "subtitles": {"type": "array", "items": {"type": "string"}},
                            "media_path": {"type": "string"},
                            "card2_title": {"type": "string"},
                            "card2_emphasis": {"type": "string"},
                            "badge": {"type": "string"},
                            "bars": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "label": {"type": "string"},
                                        "value": {"type": "string"},
                                        "pct": {"type": "integer"},
                                    },
                                },
                            },
                            "stamp_text": {"type": "string"},
                            "footer_left": {"type": "string"},
                            "footer_right": {"type": "string"},
                            "typing_text": {"type": "string"},
                            "button_text": {"type": "string"},
                            "source_label": {"type": "string"},
                            "source_domain": {"type": "string"},
                            "specs": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "label": {"type": "string"},
                                        "value": {"type": "string"},
                                    },
                                },
                            },
                            "tip_left": {"type": "string"},
                            "tip_right": {"type": "string"},
                            "old_label": {"type": "string"},
                            "old_text": {"type": "string"},
                            "new_label": {"type": "string"},
                            "new_text": {"type": "string"},
                            "checklist": {"type": "array", "items": {"type": "string"}},
                            "cta_text": {"type": "string"},
                            "chart_subtitle": {"type": "string"},
                            "chart_points": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "label": {"type": "string"},
                                        "y": {"type": "integer"},
                                        "val": {"type": "string"},
                                    },
                                },
                            },
                        },
                        "required": ["scene_type", "chapter_tag", "title", "highlight_word", "tts", "subtitles", "media_path"],
                    },
                },
            },
            "required": ["episode_id", "youtube_title", "instagram_caption", "hashtags", "chapters"],
        },
        role="Korean Shorts Scriptwriter",
        model=MODELS["scriptwriter"],
    )

    episode_spec["episode_id"] = EP_ID
    # Deterministic sanitizer: guarantee every chapter has a valid highlight_word from its title
    for _ch in episode_spec.get("chapters", []):
        _ttl = str(_ch.get("title", "")).strip()
        _hl = str(_ch.get("highlight_word", "")).strip()
        if _ttl and (not _hl or _hl not in _ttl):
            _tokens = [t for t in _ttl.split() if len(t) >= 2]
            _ch["highlight_word"] = _tokens[-1] if _tokens else _ttl[:6]
    with open(spec_path, "w", encoding="utf-8") as sf:
        json.dump(episode_spec, sf, ensure_ascii=False, indent=2)

    if DRY_RUN:
        log("DRY_RUN=True: Skipping video render and QA.")
        approved = True
        break

    phase(f"6A. Production Builder — V3.3 Render (Attempt {attempt})")
    render_cmd = [
        PYTHON_EXE, "-u", PATHS["renderer_script"],
        "--spec", spec_path,
        "--out-dir", ep_dir,
        "--dual-ending",
    ]
    if DM_MODE:
        render_cmd.append("--dm-mode")
    if str(selected.get("content_type", "")).strip().lower() in ("howto", "open_source"):
        render_cmd.append("--practical-cta")
    subprocess.run(render_cmd, check=True)

    qa_sheet = os.path.join(ep_dir, f"{EP_ID}_qa_sheet.png")
    mp4_path = os.path.join(ep_dir, f"{EP_ID}.mp4")

    phase(f"6B. QA Supervisor (pro) — Visual, Fact & Tone Inspection (Attempt {attempt})")
    qa_report = await agent(
        f"""You are the strict QA Supervisor (`pro`) for Korean AI News Shorts Studio.
1. Inspect the rendered 6-chapter contact sheet image using `read_file`: `{qa_sheet}`
2. Review the episode script JSON: {json.dumps(episode_spec, ensure_ascii=False)}
3. Cross-check against verified facts: {json.dumps(selected["verified_facts"], ensure_ascii=False)}

Check strictly (5-Axis Shorts Rubric + Visual Comfort):
- Fact integrity: zero hallucinated numbers/claims
- Tone & Channel Fit: natural Korean 해요체 matching our channel persona, zero banned AI clichés
- 5-Axis Execution: sharp first-3s hook, tight 40-50s pacing structure, natural comment/debate trigger in caption/Ch 06, diverse topic-matched visual scenes
- Visual polish & comfort: crisp high-contrast text (zero muddy/yellowish eye-strain), no overlaps, no empty dead voids, good real photo/video usage, Shorts/Reels UI safe zone respected

Score 1.0-10.0. Approve (`approved: true`) if score >= {QA_RULES["visual_v3_3_standard"]["min_qa_score_to_pass"]}. Otherwise explain exact fixes in `feedback`.""",
        schema={
            "type": "object",
            "properties": {
                "score": {"type": "number"},
                "approved": {"type": "boolean"},
                "fact_ok": {"type": "boolean"},
                "tone_ok": {"type": "boolean"},
                "visual_ok": {"type": "boolean"},
                "feedback": {"type": "string"},
            },
            "required": ["score", "approved", "fact_ok", "tone_ok", "visual_ok", "feedback"],
        },
        role="News QA Supervisor",
        model=MODELS["qa_supervisor"],
    )
    log(f"QA Score: {qa_report['score']}/10 | Approved: {qa_report['approved']} | {qa_report['feedback']}")
    min_qa = float(QA_RULES["visual_v3_3_standard"]["min_qa_score_to_pass"])
    score_val = float(qa_report.get("score", 0))
    if qa_report.get("approved") and score_val >= min_qa:
        approved = True
        break
    if attempt == 3 and qa_report.get("fact_ok") and qa_report.get("tone_ok") and score_val >= 7.0:
        log(f"QA Soft-Pass on Attempt 3 (score={score_val}, fact_ok=True, tone_ok=True) -> proceeding to publish.")
        approved = True
        break
    qa_feedback = qa_report["feedback"]

QA_PASSED = bool(DRY_RUN or approved)

# ---------------------------------------------------------------------------
# PHASE 7: Render V2 Card-News Carousel (#2-#4 Picks) + Package 3 Platforms
# ---------------------------------------------------------------------------
phase("7. Render V2 Card-News (5 Slides) & Package for YouTube / Instagram / Threads")
ready_ep_dir = os.path.join(PATHS["ready_dir"], EP_ID)
final_mp4 = os.path.join(ready_ep_dir, f"{EP_ID}.mp4")
final_shorts_mp4 = os.path.join(ready_ep_dir, f"{EP_ID}_shorts.mp4")
final_reels_mp4 = os.path.join(ready_ep_dir, f"{EP_ID}_reels.mp4")
final_reels_cover = os.path.join(ready_ep_dir, f"{EP_ID}_reels_cover.png")
final_qa = os.path.join(ready_ep_dir, f"{EP_ID}_qa_sheet.png")
src_mp4 = os.path.join(ep_dir, f"{EP_ID}.mp4")
src_shorts_mp4 = os.path.join(ep_dir, f"{EP_ID}_shorts.mp4")
src_reels_mp4 = os.path.join(ep_dir, f"{EP_ID}_reels.mp4")
src_reels_cover = os.path.join(ep_dir, f"{EP_ID}_reels_cover.png")
carousel_sheet = ""
youtube_upload_status = "BLOCKED_BY_QA" if not QA_PASSED else "SKIPPED"
drive_archive_status = "BLOCKED_BY_QA" if not QA_PASSED else "SKIPPED"
instagram_upload_status = "BLOCKED_BY_QA" if not QA_PASSED else "SKIPPED"
threads_upload_status = "BLOCKED_BY_QA" if not QA_PASSED else "SKIPPED"

if not QA_PASSED:
    log(f"PIPELINE STOPPED (QA REJECTED): score={qa_report.get('score')} | {qa_report.get('feedback', '')}")

if QA_PASSED:
    os.makedirs(ready_ep_dir, exist_ok=True)
    if not DRY_RUN:
        src_qa = os.path.join(ep_dir, f"{EP_ID}_qa_sheet.png")
        for src_p, dst_p in [
            (src_mp4, final_mp4),
            (src_shorts_mp4, final_shorts_mp4),
            (src_reels_mp4, final_reels_mp4),
            (src_reels_cover, final_reels_cover),
            (src_qa, final_qa),
            (spec_path, os.path.join(ready_ep_dir, "episode_spec.json")),
        ]:
            if os.path.exists(src_p):
                shutil.copy2(src_p, dst_p)

# Generate 5-slide V2 Editorial Magazine Card-News for Rank #2, #3, #4 (non-overlapping with Rank #1 video!)
carousel_dir = os.path.join(ready_ep_dir, "carousel")
carousel_picks = list(selected.get("carousel_picks", []))
_pinned_carousel_path = os.path.join("orchestration", "pinned_carousel_once.json")
if os.path.isfile(_pinned_carousel_path) and not DRY_RUN and QA_PASSED:
    try:
        with open(_pinned_carousel_path, "r", encoding="utf-8") as pf:
            _pinned_item = json.load(pf)
        if isinstance(_pinned_item, dict) and _pinned_item.get("title"):
            if len(carousel_picks) >= 3:
                carousel_picks[2] = _pinned_item
            else:
                carousel_picks.append(_pinned_item)
            selected["carousel_picks"] = carousel_picks
            os.remove(_pinned_carousel_path)
            log(f"Applied one-shot pinned carousel item: {_pinned_item.get('short_title') or _pinned_item.get('title')}")
    except Exception as _pe:
        log(f"Pinned carousel load skipped: {_pe}")
carousel_sheet = ""
threads_carousel_text = ""
if len(carousel_picks) >= 3 and not DRY_RUN and QA_PASSED:
    _num_icons = ["1️⃣", "2️⃣", "3️⃣"]
    _t_lines = ["오늘 꼭 알아야 할 AI 트렌드 3선, 옆으로 넘겨서 확인해 보세요 👇", ""]
    _has_guide = False
    for _ci, _citem in enumerate(carousel_picks[:3]):
        _ctitle = str(_citem.get("short_title") or _citem.get("title") or "").strip()
        if not _ctitle:
            continue
        _ctype = str(_citem.get("content_type") or "").strip().lower()
        _has_md = bool(str(_citem.get("setup_md") or "").strip()) or _ctype in ("howto", "open_source")
        if _has_md:
            _has_guide = True
        _badge = " (⚡ 실전 세팅 가이드)" if _has_md else ""
        _t_lines.append(f"{_num_icons[_ci]} {_ctitle}{_badge}")
    _t_lines.append("")
    if _has_guide:
        _t_lines.append("📌 실전 사용법 & .md 자동 세팅 가이드는 프로필 링크에 정리해 뒀어요!")
    _t_lines.append("💬 3가지 중 오늘 바로 써보고 싶은 건 몇 번인가요?")
    threads_carousel_text = "\n".join(_t_lines).strip()

    carousel_spec = {
        "handle": CHANNEL_HANDLE,
        "cover_tag": "AI 데일리 트렌드 · DAILY",
        "cover_title": "오늘 꼭 알아야 할\nAI 트렌드 3선",
        "cover_highlight": "AI 트렌드 3선",
        "cover_subtitle": "직장인·일반인이 오늘 바로 써먹을 무료 툴과 소식만 골랐어요",
        "cta_headline": "💬 3가지 중 오늘 바로 써보고 싶은 건 몇 번인가요?",
        "cta_sub": "저장해 두고 필요할 때 꺼내 보세요 · 매일 아침 AI 데일리 트렌드",
        "threads_caption": threads_carousel_text,
        "items": carousel_picks[:3],
    }
    cspec_path = os.path.join(ep_dir, "carousel_spec.json")
    with open(cspec_path, "w", encoding="utf-8") as cf:
        json.dump(carousel_spec, cf, ensure_ascii=False, indent=2)
    shutil.copy2(cspec_path, os.path.join(ready_ep_dir, "carousel_spec.json"))
    subprocess.run(
        [PYTHON_EXE, "engine/render_carousel.py", "--spec", cspec_path, "--out-dir", carousel_dir],
        check=True,
    )
    carousel_sheet = os.path.abspath(os.path.join(carousel_dir, "carousel_preview_sheet_v2.png"))

# Update static Web Guide Hub (web_hub/data/posts.json + auto git push if remote configured)
if not DRY_RUN and QA_PASSED:
    try:
        sel_dump = os.path.join(ep_dir, "selected_topic.json")
        with open(sel_dump, "w", encoding="utf-8") as sf_sel:
            json.dump(selected, sf_sel, ensure_ascii=False, indent=2)
        hub_cmd = [
            PYTHON_EXE,
            "engine/update_web_hub.py",
            "--ep-id", EP_ID,
            "--selected-json", sel_dump,
            "--episode-spec", spec_path,
        ]
        cspec_candidate = os.path.join(ep_dir, "carousel_spec.json")
        if os.path.exists(cspec_candidate):
            hub_cmd.extend(["--carousel-spec", cspec_candidate])
        subprocess.run(hub_cmd, check=False)
    except Exception as hub_err:
        log(f"WebHub update skipped: {hub_err}")

dm_keyword = str(ORCH.get("dm_keyword", "트렌드")).strip() or "트렌드"
notion_url = str(ORCH.get("notion_url", "")).strip()
notion_display = notion_url if notion_url else "(노션 정리 링크 입력 예정)"

reels_cta_line = (
    f"\n\n📩 실전 사용법과 .md 자동 세팅 가이드 링크가 필요하면 댓글에 '{dm_keyword}'라고 남겨 주세요! (팔로우 필수)"
    if DM_MODE
    else "\n\n📌 실전 사용법 & .md 자동 세팅 가이드는 프로필 링크에서 무료로 확인하세요!\n💾 저장해 두고 필요할 때 꺼내 보세요 · 매일 아침 1분 AI 브리핑 @ai.daily.trend"
)

yt_pinned_comment = (
    f"📌 오늘 다룬 내용 자세한 정리 & 실전 사용법 (.md 자동 세팅 가이드)\n"
    f"👉 채널 프로필 상단 'AI 사용법·브리핑 가이드' 링크에서 바로 확인하세요! ({notion_display})\n"
    f"👉 원문 출처: {selected['primary_source_url']}\n\n"
    f"매일 아침 1분 AI 브리핑, 구독해 두시면 놓치지 않아요!"
)

upload_pack_txt = (
    f"[EPISODE] {EP_ID}\n"
    f"[TIER] Tier {selected['selected_tier']} ({selected['scout_source']})\n"
    f"[ROUTE] {ASSETS_MANIFEST.get('recommended_route')}\n"
    f"[SOURCE] {selected['primary_source_url']}\n\n"
    f"[YOUTUBE SHORTS TITLE]\n{episode_spec['youtube_title']}\n\n"
    f"[YOUTUBE PINNED COMMENT]\n{yt_pinned_comment}\n\n"
    f"[INSTAGRAM REELS CAPTION]\n{episode_spec['instagram_caption']}{reels_cta_line}\n\n"
    f"[THREADS — 카드뉴스 5장 전용 본문]\n{threads_carousel_text or '오늘 꼭 알아야 할 AI 트렌드 3선, 옆으로 넘겨서 확인해 보세요!'}\n\n"
    f"[HASHTAGS]\n{' '.join(episode_spec['hashtags'])}\n"
)
if QA_PASSED:
    with open(os.path.join(ready_ep_dir, "upload_pack.txt"), "w", encoding="utf-8") as uf:
        uf.write(upload_pack_txt)

if QA_PASSED and not DRY_RUN and os.path.exists(final_mp4):
    # Optional Hook 1: YouTube Auto-Upload (@ai_daily_trend separate channel token)
    yt_token_path = os.path.join("uploader", "credentials", "youtube_token_news.json")
    if AUTO_UPLOAD_YOUTUBE:
        if os.path.isfile(yt_token_path):
            yt_cmd = [
                PYTHON_EXE,
                "uploader/youtube_uploader.py",
                ready_ep_dir,
                "--privacy",
                UPLOAD_PRIVACY,
            ]
            if SCHEDULE_KR_MORNING:
                yt_cmd.append("--schedule-kr-morning")
            elif UPLOAD_PRIVACY != "private":
                yt_cmd.append("--auto-comment")
            yt_proc = subprocess.run(yt_cmd, check=False)
            youtube_upload_status = "UPLOADED" if yt_proc.returncode == 0 else f"FAILED(rc={yt_proc.returncode})"
            log(f"YouTube auto-upload status: {youtube_upload_status}")
        else:
            youtube_upload_status = "YOUTUBE_AUTH_PENDING"
            log("YOUTUBE_AUTH_PENDING: uploader/credentials/youtube_token_news.json not found.")

    # Optional Hook 2: Google Drive Archiver ('AI 뉴스 쇼츠' + 7-episode rolling local cache)
    drive_token_path = os.path.normpath(
        os.path.join("..", "physics_shorts", "uploader", "credentials", "drive_token.json")
    )
    if ARCHIVE_DRIVE:
        if os.path.isfile(drive_token_path):
            drive_cmd = [PYTHON_EXE, "uploader/drive_archiver.py", ready_ep_dir]
            extra_mp4s = [p for p in [src_mp4, src_shorts_mp4, src_reels_mp4] if os.path.exists(p)]
            if extra_mp4s:
                drive_cmd.extend(["--extra-mp4", ";".join(extra_mp4s)])
            drive_proc = subprocess.run(drive_cmd, check=False)
            drive_archive_status = "ARCHIVED" if drive_proc.returncode == 0 else f"FAILED(rc={drive_proc.returncode})"
            log(f"Google Drive archive status: {drive_archive_status}")
        else:
            drive_archive_status = "DRIVE_AUTH_PENDING"
            log("DRIVE_AUTH_PENDING: shared drive_token.json not found.")

    # Optional Hook 3: Instagram Auto-Upload (Reels + 5-slide Carousel via Meta Graph API)
    ig_cfg_path = os.path.join("uploader", "credentials", "instagram_config_news.json")
    if AUTO_UPLOAD_INSTAGRAM:
        if os.path.isfile(ig_cfg_path):
            ig_cmd = [PYTHON_EXE, "uploader/instagram_uploader.py", ready_ep_dir, "--mode", "both"]
            ig_proc = subprocess.run(ig_cmd, check=False)
            instagram_upload_status = "PUBLISHED" if ig_proc.returncode == 0 else f"FAILED(rc={ig_proc.returncode})"
            log(f"Instagram auto-upload status: {instagram_upload_status}")
        else:
            instagram_upload_status = "INSTAGRAM_AUTH_PENDING"
            log("INSTAGRAM_AUTH_PENDING: uploader/credentials/instagram_config_news.json not found.")

    # Optional Hook 4: Threads Auto-Upload (5-slide Carousel via Official Meta Threads API)
    th_cfg_path = os.path.join("uploader", "credentials", "threads_config_news.json")
    if AUTO_UPLOAD_THREADS:
        if os.path.isfile(th_cfg_path):
            th_cmd = [PYTHON_EXE, "uploader/threads_uploader.py", ready_ep_dir]
            th_proc = subprocess.run(th_cmd, check=False)
            if th_proc.returncode == 2:
                threads_upload_status = "SKIPPED_NO_SLIDES"
            elif th_proc.returncode == 0:
                st_path = os.path.join(ready_ep_dir, "upload_status.json")
                has_th_id = False
                if os.path.isfile(st_path):
                    with open(st_path, "r", encoding="utf-8") as stf:
                        has_th_id = bool(json.load(stf).get("threads", {}).get("media_id"))
                threads_upload_status = "PUBLISHED" if has_th_id else "SKIPPED_NO_MEDIA_ID"
            else:
                threads_upload_status = f"FAILED(rc={th_proc.returncode})"
            log(f"Threads auto-upload status: {threads_upload_status}")
        else:
            threads_upload_status = "THREADS_AUTH_PENDING"
            log("THREADS_AUTH_PENDING: uploader/credentials/threads_config_news.json not found.")

if QA_PASSED and not SKIP_HISTORY_UPDATE and not OVERRIDE_TOPIC:
    HIST["last_episode_num"] = next_num
    HIST.setdefault("episodes", []).append({
        "episode_id": EP_ID,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "tier": selected["selected_tier"],
        "topic": selected["topic_ko"],
        "carousel_topics": [
            f"{it.get('source_label', '')} {it.get('short_title', '')}".strip()
            for it in carousel_picks[:3]
        ],
        "source_url": selected["primary_source_url"],
        "route": ASSETS_MANIFEST.get("recommended_route"),
        "qa_score": qa_report.get("score", 0),
    })
    with open(PATHS["history_file"], "w", encoding="utf-8") as hf:
        json.dump(HIST, hf, ensure_ascii=False, indent=2)

result = {
    "episode_id": EP_ID,
    "topic_ko": selected["topic_ko"],
    "selected_tier": selected["selected_tier"],
    "route": ASSETS_MANIFEST.get("recommended_route"),
    "assets_summary": {
        "videos": len(ASSETS_MANIFEST.get("videos", [])),
        "images": len(ASSETS_MANIFEST.get("images", [])),
        "screenshots": len(ASSETS_MANIFEST.get("screenshots", [])),
    },
    "qa_score": qa_report.get("score"),
    "qa_approved": qa_report.get("approved"),
    "qa_feedback": qa_report.get("feedback", ""),
    "mp4_path": os.path.abspath(final_mp4) if os.path.exists(final_mp4) else "",
    "shorts_mp4_path": os.path.abspath(final_shorts_mp4) if os.path.exists(final_shorts_mp4) else "",
    "reels_mp4_path": os.path.abspath(final_reels_mp4) if os.path.exists(final_reels_mp4) else "",
    "reels_cover_path": os.path.abspath(final_reels_cover) if os.path.exists(final_reels_cover) else "",
    "qa_sheet_path": os.path.abspath(final_qa) if os.path.exists(final_qa) else "",
    "upload_pack_path": os.path.abspath(os.path.join(ready_ep_dir, "upload_pack.txt")),
    "youtube_upload_status": youtube_upload_status,
    "drive_archive_status": drive_archive_status,
    "instagram_upload_status": instagram_upload_status,
    "threads_upload_status": threads_upload_status,
}
log("PIPELINE COMPLETE: " + json.dumps(result, ensure_ascii=False))
return result
