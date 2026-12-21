# 🛠️ Engineering Troubleshooting & Decision Log

> **AI News Shorts Studio (`@ai_daily_trend` / `@ai.daily.trend`)**  
> 프로덕션 무인 크론(매일 06:40 KST)을 운영하며 실제로 발생한 **음성·자막 싱크, 렌더링/시각 QA, 멀티에이전트 오케스트레이션, 외부 API 장애**와 이를 코드 레벨에서 영구 해결한 기록입니다.

---

## 📋 Incident Summary (요약)

| 날짜 | 영역 | 핵심 문제 | 해결 및 재발 방지 |
| :--- | :--- | :--- | :--- |
| 2026-11-30 | Infra / OS | Windows `cp949` 이모지 인코딩 크래시 | 전 서브프로세스 `PYTHONIOENCODING=utf-8` 및 stdout UTF-8 재설정 |
| 2026-11-30 | Scraping | Vertex AI Search 리다이렉트 URL 혼입으로 자산 수집 실패 | `vertexaisearch` URL 사전 필터링 및 유효 원문 상위 3개 선별 |
| 2026-12-01 | OAuth / API | YouTube OAuth 스코프 업그레이드 `invalid_scope` | 저장된 토큰 `scopes` 사전 비교 + 자동 재인증 + 댓글 멱등성 |
| 2026-12-01 | QA / Gate | QA 2회차 반려 영상 강제 승인 및 Threads 스킵 오보고 | `QA_PASSED` 엄격 차단 플래그 + exit code 2 분리 + `media_id` 2중 검증 |
| 2026-12-01 | TTS / Sync | TTS 캐시 오재사용 · 이중 엔딩 러닝타임 초과(61s) | SHA-256 시그니처 캐시 무효화 + Ch 01~05 베이스 / Ch 06 단일 교체 |
| 2026-12-02 | Runtime | 격리 파이썬(`sys.executable`) `ModuleNotFoundError` | `WORKSPACE_PYTHON` 우선순위 리졸버 도입 |
| 2026-12-02 | Editorial | 오래된 뉴스 재선정 & 카드뉴스 3선 14일 중복 누락 | `TODAY_STR` 72시간 신선도 게이트 + `carousel_topics` 14일 통합 차단 |
| 2026-12-03 | Rendering | 불투명 3채널(RGB) 오버레이 알파 블렌딩 크래시 | `ov.shape[2] == 4` 채널 가드 + `content_type` 기반 뉴스/가이드 분리 |
| 2026-12-03 | Sync | 대본-자막 의역으로 인한 0.6~0.8s 조기 전환 | Verbatim(100% 원문 일치) 자막 규칙 + 무음 스냅 윈도우 확대 |
| 2026-12-03 | Publisher | 스레드·인스타 카드뉴스에 #1 영상 훅이 혼입되는 캡션 버그 | `carousel_spec.json` 전용 캡션 생성기 분리 (`1️⃣~3️⃣` + 뱃지) |
| 2026-12-04 | **Audio Sync** | **Gemini 음성 정렬 `ClientError` 폴백 시 1.4~1.9s 드리프트** | **로컬 `faster-whisper` (`small`, `int8`) 단어 단위 강제 정렬(Tier 0) 영구 교체 → 0.00s 오차** |
| 2026-12-07 | OAuth / API | Google OAuth Testing 7일 토큰 만료(`invalid_grant`) | OAuth 프로덕션 전환 + `RefreshError` 시 `InstalledAppFlow` 자동 폴백 |
| 2026-12-09 | Meta API | 릴스→캐러셀 연속 발행 시 Meta `403 (2207051)` 버스트 차단 | 120초 안티버스트 쿨다운 + Meta 403/500 오탐 후 `GET /media` 자동 복구 가드 |
| 2026-12-15 | **QA Loop** | **QA 2회 제한 + `highlight_word` 누락으로 연속 `BLOCKED_BY_QA`** | **3회 자율 개선 루프 + 결정적 `highlight_word` 보정기 + 3회차 소프트 패스 가드** |
| 2026-12-21 | **Rendering** | **`media_hook` 가로 OG 배너 크롭 잘림 & `trend_chart` 라벨 겹침** | **종횡비(`>=1.45`) 감지 블러 배경+`contain` 프레임 & SVG 흰색 halo/오프셋** |

---

## 1. Audio & Subtitle Sync (음성·자막 0.00s 칼싱크)

### 1.1 Gemini 음성 정렬 `ClientError` 폴백 드리프트 → 로컬 `faster-whisper` Tier 0 영구 교체 `[2026-12-04]`
- **증상:** `NEWS-006` 렌더링 중 Gemini 음성 타임스탬프 정렬이 일시적 `ClientError`로 실패하면서 로컬 음절 수 추정 폴백으로 떨어졌고, 32.6초 단일 음원에서 자막이 1.4~1.9초씩 앞서는 드리프트가 재발함.
- **원인:** 외부 LLM API 기반 정렬은 네트워크·쿼터·`ClientError`에 취약하며, 음절 수 비율 추정만으로는 한국어 숫자·영어 혼용 구간과 휴지(pause) 길이를 정밀 추적할 수 없음.
- **해결책:** `engine/render_episode.py`에 100% 로컬 결정적 단어 단위 음향 강제 정렬(`_try_whisper_audio_align`)을 **Tier 0(최우선)**으로 구축:
  - `faster-whisper` (`small`, `int8` CPU) 도입
  - PyAV `metadata_errors` 호환성 버그를 우회하기 위해 FFmpeg로 WAV를 16kHz float32 NumPy 배열로 직접 디코딩해 전달
  - `initial_prompt` 사용 시 앞 구간 26초가 통째로 스킵되는 현상을 제거하고 `condition_on_previous_text=False` 적용
  - `difflib.SequenceMatcher` 기반 단조 문자 정렬 + 65% 최소 문자 커버리지 가드로 Ch 01~05 본문 및 Ch 06 이중 엔딩(Shorts/Reels) 전 구간 정렬
- **재발 방지:** 외부 API 의존성 없이 ~5초 만에 전 구간 **0.00~0.05초 정밀도** 달성 (`NEWS-006` 195/195자 + 엔딩 58/58자, `NEWS-022` 188자 전 구간 0.00s 오차 검증).

### 1.2 통합 TTS 캐시 오재사용 · 이중 엔딩 러닝타임 초과 · 대본-자막 어순 불일치 `[2026-12-01 ~ 12-03]`
- **원인:** 텍스트 변경 여부 없이 기존 `voice_base.wav`를 재사용했고, `--dual-ending` 모드에서 Ch 06 음성을 중복 합산해 55~61초로 초과됨. 또한 대본(`tts`)과 자막(`subtitles`) 간 의역으로 시청각 불일치 발생.
- **해결책:**
  - TTS 텍스트 SHA-256 시그니처 기반 캐시 무효화 적용
  - `--dual-ending` 시 Ch 01~05만 단일 베이스로 합성하고 Ch 06은 플랫폼별 엔딩(YouTube Shorts / IG Reels)으로 단일 교체해 40~49초 황금 러닝타임 고정
  - Scriptwriter 프롬프트에 **Verbatim(100% 원문 일치) 자막 규칙** 강제

---

## 2. Rendering & Visual QA (V3.3 렌더러 · 시각 결함 방어)

### 2.1 `media_hook` 가로형 OG 배너 좌우 크롭 잘림 & `trend_chart` SVG 라벨-선 겹침 `[2026-12-21]`
- **증상:** `NEWS-022` QA에서 1200×657 가로형 공식 OG 배너가 Ch 01 상단(`object-fit: cover`)에 들어가며 양옆 텍스트가 잘렸고, Ch 03 `trend_chart`에서 급상승 구간의 파란 선이 `"MiMo-V2.6"` 라벨 글자를 관통함.
- **해결책:**
  - `engine/render_episode.py`의 `top_media_block`에서 `PIL.Image`로 원본 종횡비를 검사해 가로형 배너(`w / h >= 1.45`)인 경우 **어두운 블러 풀블리드 배경 + 둥근 테두리 `object-fit: contain` 프레임**으로 자동 전환
  - `trend_chart` SVG 좌우 여백 확대(`xs: 98~722`), 라벨·수치에 흰색 외곽선(`paint-order="stroke" stroke="#FFFFFF"`) 추가, 급상승 직전 포인트 라벨 좌측 오프셋(`-18px`) 적용
- **재발 방지:** 향후 모든 가로형 공식 OG 배너·스크린샷 및 급등락 차트에서 텍스트 잘림·겹침을 렌더러 레벨에서 원천 차단.

### 2.2 불투명 3채널(RGB) 오버레이 알파 블렌딩 크래시 `[2026-12-03]`
- **원인:** `_capture_frames_range`가 모든 오버레이 이미지를 4채널(RGBA)로 가정해 3채널(RGB) 불투명 이미지 합성 시 `ValueError: (1920,1080,3) (1920,1080,0)` 발생.
- **해결책:** `ov.shape[2] == 4` 채널 분기 가드를 추가해 3채널/4채널 오버레이 모두 무크래시 합성 보장.

---

## 3. Multi-Agent Orchestration & QA Gate (자율 루프 · 품질 가드)

### 3.1 QA 2회 제한 및 `highlight_word` 누락으로 연속 `BLOCKED_BY_QA` 중단 `[2026-12-15]`
- **증상:** `NEWS-014`·`NEWS-016`이 팩트·톤은 완벽함에도 2회차 수정 시 전 챕터 `highlight_word`가 누락되어 7.1/10으로 자동 차단됨.
- **해결책:**
  - `orchestration/daily_pipeline.py`의 QA 루프를 **3회(`range(1, 4)`)**로 확장
  - `highlight_word`를 JSON 스키마 `required` 필드로 승격 + 렌더 직전 파이썬 **결정적 자동 보정기(Deterministic Sanitizer)** 추가
  - 3회차에서도 `fact_ok=True && tone_ok=True && score >= 7.0`이면 사소한 시각 디테일로 일간 발행이 끊기지 않도록 **소프트 패스 가드(Soft-Pass Guard)** 도입
- **재발 방지:** 스키마 누락에 의한 무의미한 감점 제거 + 팩트/톤 안전성을 유지한 무인 발행 안정성 확보.

### 3.2 QA 반려 영상 강제 승인 버그 및 Threads 스킵 오보고 `[2026-12-01]`
- **원인:** `if qa_report["approved"] or attempt == 2:` 분기가 반려 영상도 강제 통과시켰고, `threads_uploader.py`가 스킵 시 exit code 0을 반환해 `PUBLISHED`로 오기록됨.
- **해결책:** `QA_PASSED` 엄격 플래그로 기준 미달 시 패키징·업로드·히스토리 전면 차단(`BLOCKED_BY_QA`), `threads_uploader.py` 스킵 시 exit code 2 반환 및 `upload_status.json`의 실제 `media_id` 2중 검증 도입.

### 3.3 오래된 뉴스 재선정 · 카드뉴스 3선 중복 노출 · Vertex AI Search 리다이렉트 URL `[2026-11-30 ~ 12-02]`
- **원인:** 스카우트에 당일 기준 컷오프가 없었고, `history.json`이 #1 영상만 추적해 #2~#4 카드뉴스가 14일 중복 차단에서 누락됨. 검색 결과에 `vertexaisearch` 리다이렉트 링크가 섞여 Asset Hunter가 파싱 실패.
- **해결책:** `TODAY_STR` 기반 신선도 게이트(S1·S2 72시간, S3·S4 7일 이내) + `carousel_topics` 14일 통합 차단 + `vertexaisearch` 필터링 + Wikimedia User-Agent/1.1s 딜레이 및 Cloudflare 스킵 가드 적용.

---

## 4. Platform API Resilience (Meta · YouTube · Google Drive · OS)

### 4.1 Meta Graph API `403 (subcode 2207051)` 버스트 차단 및 오탐(False-Positive) 자동 복구 `[2026-12-09]`
- **증상:** 인스타 릴스 발행+첫 댓글 직후 0초 간격으로 5장 캐러셀을 호출해 Meta `403 (2207051)` 발생. 또한 실제로는 Meta 서버에 게시물이 정상 발행되었는데 `media_publish` 응답만 `403`/`500`을 반환하는 오탐 빈발.
- **해결책:** `uploader/instagram_uploader.py`에 릴스↔캐러셀 간 **120초 안티버스트 쿨다운** 추가 + `403`/`500` 응답 시 `GET /{ig_user_id}/media`로 직전 발행 게시물을 조회해 `media_id`를 자동 복구(`RECOVERED`)하고 첫 댓글까지 이어서 작성하도록 구현.

### 4.2 스레드·인스타 카드뉴스(5장) 본문-이미지 불일치 버그 `[2026-12-03]`
- **원인:** 카드뉴스 5장(#2~#4 아이템)을 발행하면서 캡션을 #1 영상의 `threads_hook`에서 읽어와 본문과 이미지가 불일치함.
- **해결책:** `threads_uploader.py`·`instagram_uploader.py`·`daily_pipeline.py`에서 카드뉴스 본문을 무조건 `carousel_spec.json`의 실제 3개 아이템(`1️⃣/2️⃣/3️⃣` + `⚡ 실전 세팅 가이드` 뱃지 + 질문 CTA)으로만 조립하도록 분리.

### 4.3 YouTube 채널 오업로드 방지 가드 & Google OAuth 7일 만료 폴백 `[2026-12-01 ~ 12-09]`
- **원인:** 다중 유튜브 채널 환경에서 OAuth 재인증 시 다른 채널로 업로드될 위험이 있었고, Google OAuth Testing 7일 만료 시 `RefreshError`로 크래시 발생.
- **해결책:** `youtube_uploader.py`에 `EXPECTED_CHANNEL_ID` 하드 가드(불일치 시 즉시 토큰 삭제 및 업로드 중단) + 스코프 사전 비교 + 첫 댓글 멱등성 적용. `drive_archiver.py`에 `RefreshError` 포착 시 `InstalledAppFlow` 자동 재인증 폴백 추가.

### 4.4 Windows `cp949` 인코딩 에러 & 격리 파이썬(`sys.executable`) 미탐지 `[2026-11-30 ~ 12-02]`
- **해결책:** 전 엔트리포인트 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` + 서브프로세스 `PYTHONIOENCODING=utf-8` 통일, `WORKSPACE_PYTHON` 리졸버로 격리 런타임 의존성 오류 해결.
