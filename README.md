# Tesla Morning Radio｜早安國際財經科技雙人對談廣播

專為 Tesla 車機打造的每日自動化晨間 Podcast 系統：
- **撰稿引擎**：Google Gemini（結合即時 RSS + Google Search Grounding 查證最新美股與國際頭條）
- **雙人語音**：Google Gemini Multi-Speaker TTS（台灣繁體中文口音＋自然英文專有名詞）
- **節目內容**：美股盤後總經、國際政治地緣局勢、科技 AI 前沿、台灣半導體與供應鏈（**嚴格過濾台灣國內政治**）
- **車上收聽**：透過免費 RSS 同步至 **Spotify**，在 Tesla 車機螢幕直接免手機點播。

---

## 本機執行方式

```bash
cd /Users/ericchen/app/tesla-morning-radio

# 1. 產出試聽版（約 5～8 分鐘，快速測試語音與內容）
.venv/bin/python main.py --mode preview

# 2. 產出完整每日節目（約 28～32 分鐘）
.venv/bin/python main.py --mode full
```

產出檔案位於 `output/`：
- `YYYY-MM-DD.mp3`：已完成 `-16 LUFS` 響度標準化、附片頭與轉場音效的廣播音檔
- `YYYY-MM-DD_script.md`：完整雙人逐字稿
- `feed.xml`：符合 Spotify / Apple Podcasts 規範的 Podcast RSS
- `cover.jpg`：1400×1400 節目封面

---

## 如何讓 Tesla 車機每天早上自動收到新節目（零費用方案）

### 步驟 1：推上 GitHub 並開啟自動排程
1. 在 GitHub 建立一個公開 Repository（例如 `tesla-morning-radio`）並推送本資料夾。
2. 到 Repo 的 **Settings → Secrets and variables → Actions**：
   - 新增 **Secret**：`GEMINI_API_KEY`（你的 Google AI Studio API Key）
   - 新增 **Variable**：`PODCAST_BASE_URL`，填入 `https://<你的GitHub帳號>.github.io/tesla-morning-radio`
   - 新增 **Variable**：`PODCAST_EMAIL`，填入你的 Email（Spotify 驗證用）
3. 到 **Actions** 手動執行一次 `Daily Tesla Morning Radio`。
4. 到 **Settings → Pages**，將 Source 設為 `Deploy from a branch`，Branch 選 `gh-pages`。
5. 完成後，你的 RSS 網址就是：
   `https://<你的GitHub帳號>.github.io/tesla-morning-radio/feed.xml`

> 排程已設為每天 **台灣時間 05:15**（美股收盤後）自動執行，並自動清理 14 天前的舊音檔。

### 步驟 2：綁定 Spotify for Creators（僅需設定一次）
1. 前往 [Spotify for Creators](https://creators.spotify.com/) 登入你的 Spotify 帳號。
2. 選擇 **「我有現有的 Podcast（I have a podcast）」**，貼上你的 `feed.xml` 網址。
3. Spotify 會寄送一封驗證碼到 `PODCAST_EMAIL`，輸入驗證碼即完成上架。
4. 在 Tesla 車機開啟 **Spotify**，搜尋你的節目名稱並按下 **追蹤（Follow）**。
5. 以後每天早上 06:00 上車，最新一集就會自動出現在 Tesla 螢幕的 Spotify「新集數」清單裡！
