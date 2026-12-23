# AI News Shorts Studio (`@ai.daily.trend`)

> **Cost-Aware Multi-Agent Autonomous Content Pipeline**  
> 매일 오전 06:40 KST, 4개의 병렬 AI 스카우트가 글로벌 AI 뉴스·데모·오픈소스를 수집해 **9:16 숏폼 영상(YouTube Shorts / Instagram Reels 이중 엔딩)**, **5장 매거진 카드뉴스(Instagram / Threads)**, **`.md` 자동 세팅 웹 가이드 허브**까지 무인 제작·QA·배포하는 멀티에이전트 스튜디오입니다.

[![Live YouTube](https://img.shields.io/badge/YouTube-@ai__daily__trend-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://www.youtube.com/@ai_daily_trend)
[![Live Instagram](https://img.shields.io/badge/Instagram-@ai.daily.trend-E4405F?style=for-the-badge&logo=instagram&logoColor=white)](https://www.instagram.com/ai.daily.trend/)
[![Live Threads](https://img.shields.io/badge/Threads-@ai.daily.trend-000000?style=for-the-badge&logo=threads&logoColor=white)](https://www.threads.net/@ai.daily.trend)
[![Web Guide Hub](https://img.shields.io/badge/Web_Hub-aidailytrend.vercel.app-2563EB?style=for-the-badge&logo=vercel&logoColor=white)](https://aidailytrend.vercel.app/)
[![Troubleshooting Log](https://img.shields.io/badge/Docs-Troubleshooting_Log-F59E0B?style=for-the-badge&logo=readthedocs&logoColor=white)](docs/TROUBLESHOOTING.md)

---

## 🏗️ System Architecture (Autonomous 6-Stage Pipeline)

![AI News Shorts Studio — Autonomous Multi-Agent Pipeline](docs/images/pipeline_architecture.png)

### Cost-Aware 3-Tier LLM Routing
에이전트 역할의 난이도에 따라 모델을 차등 배치해 일간 운영 비용을 최소화하면서 최종 품질(시각·팩트 검수)을 극대화했습니다.

| Phase | Agent / Component | Model / Engine | 핵심 역할 |
| :--- | :--- | :--- | :--- |
| **Phase 1** | History & Dedup Check | Deterministic Python | 최근 14일 영상 + 카드뉴스 3선 통합 중복 차단 (`history.json`) |
| **Phase 2** | **4-Scout Parallel Swarm** | `Gemini Flash` (×4 병렬) | S1 빅테크 공식 · S2 영상/로봇/3D 데모 · S3 실전 AI 툴 · S4 GitHub/스킬 동시 수집 |
| **Phase 3** | **Priority Editor Gate** | `Standard LLM` | 계층 우선순위(`S1 > S2 > S3 > S4`), 화·토 실전 툴 데이 라우팅, 72시간 신선도 게이트 |
| **Phase 4** | **Asset Hunter & Grader** | `Playwright` + `yt-dlp` + `Flash` | 공식 데모 영상·고화질 이미지 수집, Cloudflare/리다이렉트 필터링, `S+~B` 청결도 등급화 |
| **Phase 5** | **Korean Scriptwriter** | `Standard LLM` | 6챕터 JSON 설계, Verbatim(100% 원문 일치) 자막, 6종 후킹 + Ch 02→03 이탈 방지 브릿지 |
| **Phase 6A** | **V3.3 Golden Renderer** | `Playwright` + `FFmpeg` + `faster-whisper` | 1080×1920 30fps 렌더링, `Gemini TTS (Orus)`, **로컬 `faster-whisper` 0.00s 음향 강제 정렬**, 이중 엔딩 |
| **Phase 6B** | **Pro QA Supervisor** | `Gemini Pro` (Multimodal) | 6장 QA 시트 시각 검수 + 팩트·톤·싱크 검증, **최대 3회 자율 수정 루프 + Soft-Pass 가드** |
| **Phase 7** | **5-Platform Publisher** | `YouTube` · `Meta Graph` · `Drive` · `Git` | 유튜브 쇼츠(+첫 댓글), 인스타 릴스/카드뉴스(+첫 댓글), 스레드, Vercel 웹 허브, 드라이브 아카이브 |

---

## 🎬 Production Output Showcase (실제 자동 생성 결과물)

### 1. 9:16 숏폼 영상 6챕터 구성 (V3.3 Blueprint Editorial Layout)
> 실제 무인 파이프라인이 1회차 QA **9.3/10**으로 통과·발행한 에피소드 (`NEWS-017` — Google DeepMind `Lyria 4`)의 6챕터 QA 검수 시트입니다.  
> 실제 공식 미디어·Before/After 카드·공식 페이지 캡처·3줄 요약 체크리스트·노란 하이라이트 칼싱크 자막을 HTML/CSS + Playwright + FFmpeg로 프레임 단위 합성합니다.

![9:16 Shorts 6-Chapter QA Sheet](docs/images/sample_shorts_6scenes.png)

### 2. 인스타·스레드 5장 매거진 카드뉴스 (V3 Carousel)
> 1위 메인 영상과 겹치지 않는 **2~4위 AI 뉴스·오픈소스 3선**을 별도 5장 카드뉴스로 자동 렌더링해 인스타그램과 스레드에 동시 발행합니다. (`NEWS-022` 실제 발행본)

![5-Slide Editorial Magazine Carousel](docs/images/sample_carousel_5slides.png)

### 3. 인스타그램 릴스 전용 커스텀 커버
<p align="center">
  <img src="docs/images/sample_reels_cover.png" alt="Instagram Reels Custom Cover" width="280" />
</p>

- **Reels Custom Cover:** 9:16 릴스 그리드 크롭에 최적화된 중앙 안전 영역 커버를 자동 생성해 `cover_url`로 첨부합니다.

### 4. 자동 배포 웹 가이드 허브 ([aidailytrend.vercel.app](https://aidailytrend.vercel.app/))
> 영상·카드뉴스에 다 담지 못한 원문 출처, 3줄 브리핑, 그리고 Claude Code · Cursor · ChatGPT에 **1클릭 복붙으로 바로 세팅하는 실행형 `.md` 가이드**를 매일 자동으로 갱신·배포합니다.

![AI Daily Trend Web Guide Hub & 1-Click Setup Modal](docs/images/sample_web_hub.png)

---

## 🔥 Core Engineering Highlights

1. **로컬 `faster-whisper` 기반 0.00s 단어 단위 음향 강제 정렬 (Tier 0 Sync)**
   - 외부 LLM 음성 정렬 API의 `ClientError` 및 글자 수 추정 방식의 1.4~1.9초 자막 드리프트를 근본 해결하기 위해, `faster-whisper` (`small`, `int8` CPU) + FFmpeg 16kHz 직접 디코딩 + `difflib.SequenceMatcher` 단조 문자 정렬을 로컬 Tier 0으로 구축했습니다.
   - Ch 01~05 본문과 Ch 06 이중 엔딩(Shorts/Reels) 전 구간에서 API 비용 0원, ~5초 실행, **0.00~0.05초 정밀도**를 달성했습니다.
2. **Self-Healing Multimodal QA Loop (3회 자율 개선 + 결정적 보정기)**
   - `Gemini Pro` 멀티모달 QA 에이전트가 6챕터 컨택트 시트(`*_qa_sheet.png`)와 대본·팩트·타이밍 메타데이터를 동시에 검수합니다.
   - 반려 시 구체적 수정 피드백을 Scriptwriter로 되돌려 최대 3회 자율 재렌더링하며, 렌더 전 `highlight_word` 결정적 보정기와 3회차 `fact_ok && tone_ok && score >= 7.0` Soft-Pass 가드로 무인 발행 안정성을 확보했습니다.
3. **렌더러 레벨 시각 결함 자동 방어 (`engine/render_episode.py`)**
   - `PIL.Image`로 가로형 공식 OG 배너(`aspect >= 1.45`)를 감지하면 자동 블러 풀블리드 배경 + `object-fit: contain` 둥근 프레임으로 전환해 텍스트 좌우 잘림을 원천 차단합니다.
   - `trend_chart` SVG에 흰색 외곽선(`paint-order="stroke"`) 및 급상승 구간 라벨 자동 오프셋을 적용해 선-텍스트 겹침을 방지합니다.
4. **외부 플랫폼 API 장애 복원력 (Fault-Tolerant Publishers)**
   - **Meta Graph API:** 릴스↔캐러셀 간 120초 안티버스트 쿨다운 + `media_publish` 오탐 `403 (subcode 2207051)` / `500` 발생 시 `GET /media`로 직전 발행 `media_id`를 자동 복구해 첫 댓글까지 완주합니다.
   - **YouTube & Drive:** `EXPECTED_CHANNEL_ID` 하드 가드로 다중 채널 오업로드를 원천 차단하고, OAuth 스코프 사전 검증·`RefreshError` 자동 재인증 폴백·구글 드라이브 7편 롤링 로컬 캐시 정리를 수행합니다.

> 📌 **15건 이상의 실제 프로덕션 장애 및 해결 상세 기록은 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)에서 확인할 수 있습니다.**

---

## 📁 Project Structure

```text
news_shorts/
├── orchestration/
│   ├── daily_pipeline.py        # 7-Phase 멀티에이전트 오케스트레이션 메인 워크플로우
│   ├── config.json              # 3-Tier 모델 라우팅, 스카우트 소스, 화·토 툴 데이, 이중 엔딩 템플릿
│   └── channel_persona.json     # 채널 페르소나, 5축 쇼츠 기준, 톤앤매너 가드레일
├── engine/
│   ├── asset_hunter.py          # Playwright + yt-dlp 공식 미디어 수집 & S+~B 청결도 그레이더
│   ├── render_episode.py        # V3.3 9:16 렌더러 + Gemini TTS + faster-whisper 0.00s 칼싱크
│   ├── render_carousel.py       # V3 5장 매거진 카드뉴스 렌더러 (1080×1350)
│   └── update_web_hub.py        # 정적 웹 가이드 허브 JSON 갱신 및 자동 Git Push
├── uploader/
│   ├── youtube_uploader.py      # YouTube Data API v3 업로더 + 채널 ID 가드 + 자동 첫 댓글
│   ├── instagram_uploader.py    # Meta Graph API 릴스/캐러셀 + 120s 쿨다운 + 403 자동 복구
│   ├── threads_uploader.py      # Threads API 5장 캐러셀 업로더 (90s 컨테이너 폴링)
│   └── drive_archiver.py        # Google Drive 백업 + 로컬 7편 롤링 캐시 정리
├── templates/
│   └── voice_preset.json        # Gemini TTS (Orus) 음성 프리셋
├── toolkit/
│   └── qa_rules.json            # 멀티모달 QA 루브릭 및 세이프존 규칙
├── docs/
│   ├── TROUBLESHOOTING.md       # 프로덕션 트러블슈팅 & 엔지니어링 의사결정 로그
│   └── images/                  # 아키텍처 다이어그램 & 실제 자동 생성 결과물 샘플
└── .env.example                 # 환경 변수 템플릿
```

---

## 🚀 Quick Start (Local Dry-Run)

```bash
# 1. 환경 변수 설정
cp .env.example .env
# .env 파일에 GEMINI_API_KEY 입력

# 2. 의존성 설치
pip install google-genai playwright pillow numpy opencv-python imageio-ffmpeg faster-whisper yt-dlp google-api-python-client google-auth-oauthlib requests
playwright install chromium

# 3. 단일 에피소드 렌더링 테스트 (이중 엔딩 모드)
python engine/render_episode.py --spec episodes/SAMPLE/episode_spec.json --out-dir episodes/SAMPLE --dual-ending

# 4. 5장 매거진 카드뉴스 렌더링 테스트
python engine/render_carousel.py --spec episodes/SAMPLE/carousel_spec.json --out-dir ready_to_upload/SAMPLE/carousel
```

---

## 📄 License & Links
- **Live Channels:** [YouTube `@ai_daily_trend`](https://www.youtube.com/@ai_daily_trend) · [Instagram `@ai.daily.trend`](https://www.instagram.com/ai.daily.trend/) · [Threads `@ai.daily.trend`](https://www.threads.net/@ai.daily.trend)
- **Web Guide Hub:** [https://aidailytrend.vercel.app/](https://aidailytrend.vercel.app/) ([Repo](https://github.com/Seungyeopkang/ai.daily.trend))
- **Troubleshooting Log:** [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
