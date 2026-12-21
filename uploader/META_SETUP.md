# Meta 공식 API 자동 업로드 2분 설정 가이드 (`@ai.daily.trend`)

**Instagram (릴스 + 5장 카드뉴스 캐러셀)** 과 **Threads (5장 카드뉴스 캐러셀)** 를 **외부 유료 서버 없이 0원**으로 자동 발행합니다.
이미 Google Drive(`AI 뉴스 쇼츠`)에 백업된 MP4·PNG 파일을 Meta 서버가 가져가는 몇 초 동안만 임시 공개(`anyone:reader`)했다가 발행 직후 즉시 권한을 회수합니다.

---

## 1. Instagram 토큰 발급 (`instagram_config_news.json`) — 1분

> **Facebook 페이지 연결 불필요!** Meta 최신 **Instagram API with Instagram Login (`IGAA...`)** 방식(60일 장기 토큰)과 기존 Facebook Graph (`EAA...`) 토큰 모두 자동 인식합니다.

1. 👉 https://developers.facebook.com/apps/ 접속 → **앱 만들기(Create App)**
2. 사용 사례: **Instagram** 선택 → 앱 이름 `AI Daily Trend Meta` 생성
3. 왼쪽 메뉴 **Instagram → Instagram 로그인으로 API 설정** 이동
4. **액세스 토큰 생성(Generate access tokens)** 섹션:
   - **`계정 추가`** 클릭 → **`@ai.daily.trend`** 프로페셔널 계정으로 직접 로그인 승인
   - **`토큰 생성(Generate token)`** 클릭 후 토큰(`IGAA...`) 복사
5. 아래 경로에 JSON 파일 저장 (`ig_user_id`는 첫 실행 시 자동 조회되어 저장됨):

   `c:\Users\user\Desktop\auto_shorts\news_shorts\uploader\credentials\instagram_config_news.json`
   ```json
   {
     "access_token": "여기에_IGAA_또는_EAA_토큰_붙여넣기"
   }
   ```

---

## 2. Threads 토큰 발급 (`threads_config_news.json`) — 1분

1. 같은 https://developers.facebook.com/apps/ 에서 **앱 만들기** (또는 기존 앱에 사용 사례 추가)
2. 사용 사례: **Threads API 액세스(Access the Threads API)** 선택 → `threads_basic`, `threads_content_publish` 권한 체크
3. 왼쪽 메뉴 **사용 사례 → 맞춤 설정 → 사용자 토큰 생성기(User Token Generator)** 이동:
   - **`@ai.daily.trend`** 스레드 계정 추가 및 로그인 승인
   - **`토큰 생성(Generate Token)`** 클릭 후 토큰 복사
4. 아래 경로에 JSON 파일 저장 (`threads_user_id`는 첫 실행 시 `GET /me`로 자동 조회되어 저장됨):

   `c:\Users\user\Desktop\auto_shorts\news_shorts\uploader\credentials\threads_config_news.json`
   ```json
   {
     "access_token": "여기에_Threads_토큰_붙여넣기"
   }
   ```

---

## 3. 드라이런(--dry-run) 검증

토큰 저장 전/후 언제든 실제 발행 없이 페이로드를 점검할 수 있습니다:

```powershell
cd c:\Users\user\Desktop\auto_shorts\news_shorts
python uploader/instagram_uploader.py ready_to_upload/NEWS-002 --mode both --dry-run
python uploader/threads_uploader.py ready_to_upload/NEWS-002 --dry-run
```

끝! 두 JSON 파일만 넣어두면 `daily_pipeline.py` Phase 7에서 **YouTube → Google Drive → Instagram (Reels + Carousel) → Threads (Carousel)** 순서로 자동 실행됩니다.
