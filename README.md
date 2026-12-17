# 🏃 AI Coach - 個人化智慧馬拉松 AI 教練 (Personalized Marathon AI Coach)

<p align="center">
  <b>繁體中文</b> | <a href="README_EN.md">English</a>
</p>

<div align="center">

[![Python 3.11](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/)
[![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-Automated-green.svg)](https://github.com/features/actions)
[![Cloudflare Workers](https://img.shields.io/badge/Cloudflare-Workers_%2B_D1_%2B_KV-F38020.svg)](https://workers.cloudflare.com/)
[![Garmin Personal API](https://img.shields.io/badge/Garmin-Personal_API-007cc3.svg)](https://connect.garmin.com/)
[![Google Gemini](https://img.shields.io/badge/Google_Gemini-4_Hydrogen_%26_Flash-orange.svg)](https://ai.google.dev/)
[![Telegram Bot](https://img.shields.io/badge/Telegram-Two--Way_Coach-24A1DE.svg)](https://telegram.org/)
[![Website](https://img.shields.io/badge/Website-GitHub_Pages-2ea44f.svg)](https://flin1009.github.io/AI_Coach/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/flin1009/AI_Coach?style=social)](https://github.com/flin1009/AI_Coach/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/flin1009/AI_Coach?style=social)](https://github.com/flin1009/AI_Coach/network/members)

</div>

> 🌐 **專案官方形象與互動介紹網站**：[https://flin1009.github.io/AI_Coach/](https://flin1009.github.io/AI_Coach/)（支援手機實機報表預覽、VDOT 跑力與有氧解耦率即時線上試算）

**AI Coach v4.0** 是一個專為全馬、百K超馬與越野跑者打造的「**全自動化智慧訓練診斷、雙向 AI 教練與私人戰情室系統**」。系統每日透過 **GitHub Actions** 定時全自動排程執行（零伺服器成本），結合 **Cloudflare Workers + D1 + KV** 雲端底座，主動同步 **Garmin Connect** 跑步遙測數據、**近 90 天跨週期體能基準**、**雲端目標賽事與跑者主觀筆記**，整合 **Open-Meteo** 歷史微氣候與未來時段預報，並透過 **Google Gemini AI**（跨世代多模型自動降級容錯）深度融合 **VDOT**、**ACWR**、**有氧解耦率**、**跑姿退化對比** 與 **條件式爬升 EP / EPH**，產出 **Action-First 三段式決策菜單** 與 3 張高清圖表推播至 **Telegram**，同時支援隨時透過 Telegram 進行 **自然語言問答、上傳 `.gpx` 算爬升、管理賽事/筆記與開啟 `/dashboard` 私人戰情室**！

---

## 📐 系統架構圖 (System Architecture)

<div align="center">
  <img src="assets/architecture.png" alt="Garmin Connect Marathon AI Coach System Architecture with Google Gemini, Open-Meteo, VDOT and Telegram Bot" width="100%" style="border-radius: 10px; box-shadow: 0 4px 20px rgba(0,0,0,0.5);" />
</div>

<br/>

<details open>
<summary><b>📊 點擊切換 / 展開 互動式向量流程圖 (Mermaid High-Contrast Diagram)</b></summary>

```mermaid
flowchart TB
    %% ================= 階段一：觸發、雲端同步與數據採集 =================
    subgraph STAGE1["<b>【階段一】排程調度、雲端記憶回流與多源數據採集</b>"]
        direction LR
        subgraph G_TRIG["⏰ 觸發層 (Triggers)"]
            direction TB
            GHA["<b>GitHub Actions</b><br/>每日清晨 Cron (03:23 TPE)<br/>支援 TG /run 與手動觸發"]
        end

        subgraph G_CORE["⚙️ Python 核心引擎 (Orchestrator)"]
            direction TB
            MAIN["<b>main.py</b><br/>昨日(D-1)分析 / 休整日模式<br/>雙軌分離 (TG精簡 + AI完整)"]
            EDGE_PY["<b>edge_service.py</b><br/>Bootstrap 讀取 & Ingest 回寫"]
            CONF["<b>config.py & utils.py</b><br/>VDOT / ACWR / 解耦率 / EP-EPH"]
        end

        subgraph G_DATA["📡 外部數據採集 (Data Services)"]
            direction TB
            GARMIN["<b>garmin_service.py</b><br/>Personal API Key + .FIT 解析<br/>GAP/NP/Stamina, HRV/睡眠, races.json"]
            WEATHER["<b>weather_service.py</b><br/>Open-Meteo 氣象 API<br/>活動當下微氣候 & 今日預報"]
        end
    end

    %% ================= 階段二：AI 推理、圖表與推播 =================
    subgraph STAGE2["<b>【階段二】跨世代 AI 診斷、3 大獨立圖表與 Telegram 推播</b>"]
        direction LR
        subgraph G_AI["🧠 AI 教練推理 (AI Coach)"]
            direction TB
            AI["<b>ai_service.py</b><br/>Gemini 4 Hydrogen / 3.x / 2.5 備援<br/>融合 90d 歷史基準 & 跑者筆記<br/><b>🎯 決策 ➔ 🔍 診斷 ➔ 💧 處方</b>"]
        end

        subgraph G_CHART["📊 遙測圖表繪製 (Charts)"]
            direction TB
            CHART["<b>chart_service.py</b><br/>3 張 Matplotlib 高清大圖：<br/>• 📈 ACWR 負荷比量規<br/>• 💓 Z1~Z5 心率甜甜圈<br/>• ⚡ 配速心率雙軸走勢"]
        end

        subgraph G_PUSH["📲 推播與用戶端 (Delivery)"]
            direction TB
            NOTIFY["<b>notifier.py</b><br/>雙段訊息自動切分<br/>sendPhoto 滿版大圖推播"]
            TG[("<b>Telegram 跑者手機</b><br/>💬 清晨 Action-First 日報<br/>🔄 隨時對話 / GPX / /dashboard")]
        end
    end

    %% ================= 階段三：Cloudflare Edge 雙向互動與戰情室 =================
    subgraph STAGE3["<b>【階段三】Cloudflare Edge 雙向機器人、長記憶底座與私人戰情室</b>"]
        direction LR
        CF_WORKER["<b>ai-coach-edge Worker</b><br/>worker.js (Webhook / REST API)<br/>/dashboard Magic Link Auth"]
        CF_DB[("<b>Cloudflare D1 + KV</b><br/>• daily_metrics (90d 跨週期基準)<br/>• races (軟刪除防復活) / notes / PB<br/>• KV latest_context & 模型快取")]
        CF_UI["<b>私人訓練戰情室 (dashboard.js)</b><br/>互動 SVG 趨勢圖 (VO2/HRV/ACWR/EPH)<br/>賽事管理、筆記編輯與歷史歸檔檢索"]
    end

    %% 外部雲端節點
    GARMIN_CLOUD[("⌚ Garmin Connect 雲端")]
    METEO_CLOUD[("🌤️ Open-Meteo 測站")]
    GEMINI_CLOUD[("✨ Google Gemini AI")]

    %% 連線關聯
    GHA -->|1. 啟動日報| MAIN
    CONF -.->|參數與公式| MAIN
    MAIN <-->|2. Bootstrap 賽事/筆記/PB/90d基準| EDGE_PY
    EDGE_PY <-->|GET /bootstrap & POST /ingest| CF_WORKER

    MAIN -->|3. 調閱活動與恢復| GARMIN
    GARMIN <-->|Personal API / FIT| GARMIN_CLOUD
    MAIN -->|4. 查詢氣象與預報| WEATHER
    WEATHER <-->|API| METEO_CLOUD

    MAIN -->|5. 彙整分析| AI
    AI <-->|動態模型備援| GEMINI_CLOUD
    MAIN -->|6. 產出 3 張圖表| CHART
    STAGE1 ==>|數據就緒| STAGE2

    CHART -->|圖檔| NOTIFY
    AI -->|教練處方| NOTIFY
    NOTIFY -->|7. 早晨自動送達| TG

    TG <-->|Webhook 雙向問答 / .gpx / 筆記 /races /run| CF_WORKER
    CF_WORKER <-->|讀寫持久化狀態| CF_DB
    CF_WORKER -->|Magic Link 登入 & API| CF_UI
    CF_WORKER -.->|/run workflow_dispatch| GHA
    CF_WORKER <-->|線上問答即時推理| GEMINI_CLOUD

    %% 高對比樣式定義
    classDef triggerNode fill:#1e1b4b,stroke:#818cf8,stroke-width:2.5px,color:#ffffff;
    classDef coreNode fill:#0f172a,stroke:#38bdf8,stroke-width:2.5px,color:#ffffff;
    classDef dataNode fill:#064e3b,stroke:#34d399,stroke-width:2.5px,color:#ffffff;
    classDef aiNode fill:#3b0764,stroke:#c084fc,stroke-width:2.5px,color:#ffffff;
    classDef chartNode fill:#431407,stroke:#fb923c,stroke-width:2.5px,color:#ffffff;
    classDef pushNode fill:#083344,stroke:#22d3ee,stroke-width:2.5px,color:#ffffff;
    classDef edgeNode fill:#451a03,stroke:#f59e0b,stroke-width:2.5px,color:#ffffff;
    classDef cloudNode fill:#1e293b,stroke:#94a3b8,stroke-width:2px,color:#ffffff;

    class GHA triggerNode;
    class MAIN,EDGE_PY,CONF coreNode;
    class GARMIN,WEATHER dataNode;
    class AI aiNode;
    class CHART chartNode;
    class NOTIFY,TG pushNode;
    class CF_WORKER,CF_DB,CF_UI edgeNode;
    class GARMIN_CLOUD,METEO_CLOUD,GEMINI_CLOUD cloudNode;

    style STAGE1 fill:#0f141c,stroke:#334155,stroke-width:2px,color:#38bdf8
    style STAGE2 fill:#0f141c,stroke:#334155,stroke-width:2px,color:#38bdf8
    style STAGE3 fill:#17120b,stroke:#92400e,stroke-width:2px,color:#fbbf24
    style G_TRIG fill:#161f2e,stroke:#475569,stroke-width:1px,color:#e2e8f0
    style G_CORE fill:#161f2e,stroke:#475569,stroke-width:1px,color:#e2e8f0
    style G_DATA fill:#161f2e,stroke:#475569,stroke-width:1px,color:#e2e8f0
    style G_AI fill:#161f2e,stroke:#475569,stroke-width:1px,color:#e2e8f0
    style G_CHART fill:#161f2e,stroke:#475569,stroke-width:1px,color:#e2e8f0
    style G_PUSH fill:#161f2e,stroke:#475569,stroke-width:1px,color:#e2e8f0
```
</details>

---

## 🌟 核心功能亮點

### 1. ⌚ 全維度 Garmin 數據深度解剖 (支援官方 Personal API + `.FIT`)
* **基礎運動表現與時間易讀性**：移動與總耗時對比（超過 60 分鐘自動轉 `XhXXm` 並標註停等分鐘數）、距離、卡路里、平均/最佳配速、**等效平地配速 (GAP)**、平均/最高心率、海拔上升/下降與最低~最高範圍。
* **高階跑步動態與跑姿退化對比**：全面解析 **跑步功率 / 標準化功率 (NP)**、**步頻 (spm)**、**步幅 (m)**、**垂直振幅 (cm)**、**步幅比 (%)** 與 **觸地時間 (ms)**，並從 `.FIT` 分圈計算 **前後半程跑姿退化（觸地時間 GCT、左右腳觸地平衡與步頻變化）** 與賽後自評 **RPE / 體感**。
* **條件式越野與爬坡效率 (`EP` / `EPH`)**：僅在越野跑 (`trail`) 或顯著爬升（總爬升 ≥ 200m 或 ≥ 10 m/km）場次自動計算 **Effort Point (`距離km + 爬升m/100`)** 與 **總計／移動 EPH**，同步統計 **近 28 日爬坡 EPH 基準** 供 AI 評估山路／百K推進效率，平路訓練零干擾。
* **體力與生理耗損**：整合 **Stamina 即時體力變化**（起終與最低剩餘 %）、**Body Battery 電量消耗** 與 **預估流汗失水量 (mL)**，協助百K超馬與全馬補給策略復盤。
* **心率區間、手錶閾值與跑力長期趨勢**：自動解析 Z1~Z5 心率佔比、同步手錶 **Z1~Z5 動態邊界與 LTHR 乳酸閾值**、並讀取 **近 28 日精確 VO2 Max 趨勢 (`vo2MaxPreciseValue`)** 與 **Fitness Age 體能年齡**。
* **智慧分圈與結構分段彙整**：由 `.FIT` 逐圈解析單圈明細；超過 20 圈的全馬／百K超馬自動彙整為 **每 5km 區段摘要** 防爆版，結構性間歇課表自動摘錄 `INTERVAL_*` 分段（自動過濾 `RWD_*` 跑走偵測雜訊）。
* **雙視窗滾動跑量**：於 ACWR 區塊同步提供截至昨日的 **近 7 日累積跑量（含趟數）** 與 **近 28 日週均跑量**。

### 2. 🌤️ 歷史氣候精準還原 (Open-Meteo)
* 系統根據活動的 **起始經緯度座標** 與 **起跑時間**，動態查詢 Open-Meteo 每小時歷史氣象數據。
* 即時帶出當時氣溫、相對濕度、體感溫度與天氣概況，幫助 AI 評估熱壓力、補水效率與心率漂移（Cardiac Drift）。
* 若為室內跑步（無 GPS 軌跡），系統自動切換至預設測站座標查詢室外天候。

### 3. 🤖 自適應課表判讀與 Gemini 503 備援機制
* **自適應課表類型辨識**：不拘泥於單一 Zone 2 判斷，AI 自動依心率、配速、功率、各區間佔比與賽事標記，精準識別：
  * 🏁 **正式賽事 (Race Day)**：關聯昨日行事曆目標賽事或 `race` 事件標籤，直接進行賽後實戰復盤（不誤判為模擬跑）
  * 🟢 輕鬆恢復跑 (Recovery Run)
  * 🔵 有氧基礎耐力跑 (Zone 2 Endurance)
  * 🟡 馬拉松配速跑 (Marathon Pace, MP)
  * 🟠 乳酸閾值 / 節奏跑 (Tempo Run)
  * 🔴 高強度間歇 / 衝刺 (Interval)
* **長週期活動池與微週期監控**：結合近 28 天活動池挑選昨日主課表（單日多筆紀錄不遺漏），並統計 7 日/28 日跑量與交叉訓練（自行車、重訓、游泳等）脈絡，給予次日最科學的訓練/休整處方。
* **跨世代多模型動態降級 (Fallback Mechanism)**：啟動時自動掃描最新各世代 Flash / Hydrogen 模型並依版本排序。遭遇尖峰 503 UNAVAILABLE、429 配額或模型下線錯誤時，自動無縫切換備援模型重試。

### 4. 📈 ACWR 負荷比與體能監測 (Acute:Chronic Workload Ratio)
* 自動回溯近 28 天訓練大數據，精準計算急劇負荷（近 7 天）與慢性體能（近 28 天週均）之比值。
* 科學標記體能增長區間與預防受傷風險：
  * 🟢 **最佳適應甜點區 (Sweet Spot, 0.8 ~ 1.3)**：安全增長有氧體能，受傷風險最低。
  * 🟡 **疲勞警戒期 (Caution, 1.3 ~ 1.5)**：急劇疲勞快速累積，提醒跑者密切監控肌肉狀態。
  * 🔴 **高受傷風險區 (Danger Zone, ≥ 1.5)**：過度訓練預警，AI 教練主動介入要求減量。

### 5. 🎯 丹尼爾博士 VDOT 跑力與五大訓練靶心配速 (Jack Daniels' Formula)
* 系統根據跑者全馬 PB 自動套用 **Daniels & Gilbert (1979) 攝氧量阻力公式**，計算當前精準 **VDOT 跑力值**。
* 自動推算並輸出精確到「分:秒/km」的五大訓練靶心配速指針：
  * 🟢 **E 輕鬆/長距離跑配速 (Easy)**：Zone 2 有氧基礎、主動恢復跑與 LSD 巡航區間。
  * 🔵 **M 馬拉松目標配速 (Marathon)**：比賽巡航節奏與專項配速體感建立。
  * 🟡 **T 乳酸閾值/節奏跑配速 (Threshold)**：提升抗乳酸閾限與速耐力。
  * 🟠 **I 最大攝氧量間歇配速 (Interval)**：刺激心肺極限容量 (VO2Max)。
  * 🔴 **R 重複衝刺配速 (Repetition)**：神經肌肉速度協調與跑姿經濟性強化。
* **AI 教練精準開立課表**：次日課表建議不再僅是籠統的文字描述，而是直接指定「*建議進行 6~8km E 配速跑 (5:45~6:15/km)*」，訓練目標極為具體。

### 6. 💓 前後半程有氧解耦率 (Aerobic Decoupling / Decoupling %)
* 引入運動生理學權威 Joe Friel 之 **效率因子 EF (Efficiency Factor = 功率或速度 / 心率)** 模型。
* 將長跑活動切分為前半程（前 50% 距離）與後半程（後 50% 距離），精準計算心率漂移率：

$$
\text{Decoupling (\\%)} = \frac{\text{EF}_1 - \text{EF}_2}{\text{EF}_1} \times 100\\%
$$

* **參數定義**：
  * $\text{EF}_1$：前半程效率因子（有功率時為 `功率 (W) / 心率 (bpm)`，無功率時為 `速度 (m/min) / 心率 (bpm)`）
  * $\text{EF}_2$：後半程效率因子（計算方式同前半程）

* **四大科學耐力等級判定**：
  * 🟢 **< 3.0% (極度穩定 Elite Aerobic Base)**：有氧底層堅固，幾乎無心率漂移。
  * 🔵 **3.0% ~ 5.0% (最佳適應 Well-Trained)**：心率與配速平衡良好，具備優秀馬拉松耐力。
  * 🟡 **5.1% ~ 8.0% (輕度漂移 Moderate Drift)**：後半程出現散熱或肌耐力衰退，提醒加強電解質與水分補充。
  * 🔴 **> 8.0% (顯著解耦 High Drift)**：體能超載、配速過快或外部熱壓力過大，AI 教練主動提出預警。
* **前後半程配速對比 (Split Analysis)**：同步輸出前半程 vs 後半程平均配速與秒數變化，直接判定 **負分段加速 (Negative Split)**、**後半程掉速 (Positive Split)** 或 **均速 (Even Split)**。
* **走勢圖視覺化**：於各公里配速心率雙軸走勢圖自動標繪半程分割線 (Halfway Split) 與解耦漂移數據徽章；面對全馬 42+ 圈會自動調整 X 軸刻度密度並裁剪極端慢速尾圈，確保曲線清晰不重疊。

### 7. 🏆 目標賽事倒數、昨日賽事復盤與賽後恢復週期 (Race Target & Recovery)
* **多元目標賽事來源 (`races.json` / `TARGET_RACES` / Dashboard)**：因為 Garmin 官方 Personal API 未開放行事曆端點，系統優先讀取專案根目錄 [`races.json`](races.json) 與 `TARGET_RACES` Secret（支援 `YYYY-MM-DD|賽事名稱|距離km|目標時間` 純文字或 JSON 格式，並支援 Dashboard 互動管理 `target_time` 目標成績與目標均速換算），自動追蹤未來三個月（90 天內）目標賽事與近 7 日剛完賽賽事。
* **昨日賽事日關聯 & 7 日賽後恢復保護**：隔天（D+1）分析昨日比賽時自動帶入賽事名稱與距離進行正式賽事復盤；賽後第 2～7 天（D+2 ~ D+7）持續保留「近期剛完賽目標賽事」脈絡，避免休整日或恢復期過早開出高強度課表。
* **倒數週數與里程卡片**：於 Telegram 日報以清楚卡片呈現 `🚩 2027-01-10 (倒數 27 天 (約 3 週)) Kaohsiung Fubon Marathon | 42.2km`（無賽事時自動優雅隱藏，不佔版面）。
* **備賽週期判讀與每日具體菜單**：Gemini AI 自動根據賽事倒數天數/週數，識別跑者當前處於何種備賽階段（基礎耐力期、專項速度期、高峰期、賽前減量期 Taper），結合近期的 ACWR 急性與慢性負荷比、今日生理恢復狀況與丹尼爾 VDOT 靶心配速，為跑者量身開立「**每日具體訓練菜單**」（指定訓練目的 E/M/T/I/R、預計公里數、精確靶心配速範圍與暖身收操指引）。系統更**智慧識別平日與週末**：平日開立基準核心課表並同時提供「晨跑族（動態熱身/空腹燃脂）vs. 夜跑族（能量儲備/壓力調控）」二擇一指南；週末則動態附上「下午起跑（首選）、晨間起跑（賽事模擬）、晚間起跑（短平快）」之 3 大起跑時段微調指南！

### 8. 🩺 智慧生理恢復、血氧警示與雙軌優雅降級
* 自動安全讀取夜間 **HRV 心率變異度**（前夜平均、近 7 日趨勢連升/連降與新鮮度檢查、個人綠區基準）、**靜止心率 (含 7 日均值)**、**身體電量 (起床電量 / 睡眠充電 / 目前電量)**、**全日壓力**、**日常步數/久坐分鐘** 與 **昨夜睡眠品質（總時長、分數、深睡/REM、睡眠心率、睡眠壓力、呼吸速率與血氧 SpO2）**。
* **異常優先減噪顯示**：Telegram 手機版僅保留高信號核心摘要，且僅在血氧偏低（平均 `<93%` 或最低 `<90%`）時顯示 `⚠️ 血氧偏低警示`；完整細節與 `sleep_feedback` 則保留給 Gemini AI 深入診斷。
* **零干擾防護**：若手錶未同步或連續多日未配戴，系統自動略過無數據或過期數值，絕不誤報也絕不拋錯中斷。

### 9. 📊 Action-First AI 教練與 Telegram 雙軌精簡推播
* **手機減噪 vs. AI 完整上下文雙軌分離**：
  * **第一則（Telegram 手機精簡版）**：移除重複數據與靜態心率表、英文 TE 標籤轉中文、`>20` 圈自動壓縮為每 5km 彙整，確保一至兩屏內看清所有重點。
  * **第二則（Gemini AI 完整上下文 + Action-First 3 段式建議）**：AI 接收手錶全區間、VO2Max 28 日曲線、睡眠心率/壓力與每 5km `EPH`，輸出強制按 **`1. 🎯 今日訓練決策與菜單` → `2. 🔍 昨日關鍵診斷（不重複抄寫已知數字）` → `3. 💧 恢復與補給處方`** 順序呈現，早晨 30 秒看懂今天怎麼練。
  * **字數安全切分**：每則訊息若超過 4000 字元上限，系統自動再行分段，不遺失文字。
* **獨立高清晰度圖表 (Standalone Telemetry Charts)**：告別多圖擠在一起排版擁擠的困擾，系統將各項核心指標獨立繪製為大尺寸圖表（包含 **ACWR 急性與慢性負荷指標圖**、**Z1~Z5 心率區間環圈甜甜圈圖**、**各公里配速心率雙軸走勢圖**），透過 Telegram 逐張推播，手機端滿版呈現、字體大且數據清晰易讀。
* **純文字清晰分圈明細**：逐公里配速、心率、海拔上升、步頻與總時間以條理分明之格式排版，保證在所有裝置上完美相容。
* **格式與符號淨化**：自動過濾 AI 產生的 `$\rightarrow$` LaTeX 符號為箭頭 `→`，並清理純文字模式會外露的 Markdown 語法（`**粗體**`、`###` 標題與 `* ` 條列），確保 Telegram 手機排版整潔。

### 10. ☁️ Cloudflare Edge 雙向互動教練、跨週期記憶與私人戰情室 (`v4.0`)
* **全免費邊緣持久化（Workers + D1 + KV）**：透過 [`edge_service.py`](edge_service.py) 與 [`cloudflare_worker/`](cloudflare_worker/src/worker.js) 將每日遙測摘要、目標賽事、跑者筆記與 PB 設定同步至雲端；未設定 Edge 變數時自動優雅降級，完全不影響原排程運作。
* **Telegram 雙向互動指令與自然語言問答**：
  * `YYYY-MM-DD|賽事名稱|距離km`：對話直接新增目標賽事（D1 唯一起重與軟刪除保護，不會因 `races.json` 重複或復活）。
  * **上傳 `.gpx` 軌跡檔**：自動解析總距離、累積爬升／下降與 `EP`，並依近期平均 `EPH` 推估完賽時間。
  * **`筆記 ...` / `出差 YYYY-MM-DD[~YYYY-MM-DD] ...`**：記錄手錶讀不到的肌肉痠痛或行程限制，自動納入當日問答與明早 AI 教練處方。
  * **即時指令群**：`/dashboard`（一鍵開啟私人戰情室）、`/races`、`/delrace`、`/zones`（手錶 Z1~Z5 與 LTHR）、`/eph`、`/predict 距離 爬升`、`/vdot` / `/pb`、`/weather`（未來 6 小時降雨）、`/trend`（近 7 筆趨勢）、`/run`（遠端觸發 GitHub Actions 重算）、`/clear`（清除近期多輪追問記憶），以及直接打字連續追問（KV 保留近期對話脈絡＋動態多世代模型備援即時回覆）。
* **跨週期長期記憶與昨日處方閉環**：`/api/bootstrap` 自動回傳 D1 近 90 日體能基準（VO2Max 區間、均 HRV/RHR、峰值週跑量與山路均 EPH）與前日 AI 開立處方摘要，讓 AI 進行跨賽季比對並檢核昨日課表依從度。
* **私人訓練戰情室 (`/dashboard`)**：採 Telegram 5 分鐘單次有效 Magic Link ＋ 簽章 `HttpOnly` Cookie 雙重保護，內建零依賴互動 SVG 趨勢圖（VO2Max/HRV/RHR、ACWR/跑量、EP/EPH）、賽事與筆記管理面板及歷史日報檢索歸檔。

---

## 📂 專案檔案結構 (File Structure)

```text
AI_Coach/
├── .github/
│   └── workflows/
│       ├── ci.yml               # Push / PR 自動執行 Python 與 Worker JS 單元測試 CI 工作流
│       ├── deploy_worker.yml    # cloudflare_worker 異動時自動驗證並部署 Cloudflare Worker
│       ├── daily_task.yml       # GitHub Actions 每日排程與自動化環境
│       ├── test_calendar.yml    # 舊版帳密行事曆手動診斷工作流 (Legacy)
│       └── cleanup_runs.yml     # 清理過舊 Actions 執行紀錄 (預設保留近 30 天與至少 10 筆)
├── docs/                        # GitHub Pages 官方形象與互動介紹網站 (支援繁中/英文切換)
│   ├── assets/                  # 網站專用高解析度架構圖與遙測圖表
│   ├── index.html               # 繁體中文官網 (Tailwind CSS + VDOT/解耦率線上試算)
│   └── en.html                  # 英文版官網 (English Landing Page with Interactive Lab)
├── cloudflare_worker/           # Cloudflare Workers + D1 + KV 雙向互動與戰情室服務
│   ├── schema.sql               # D1 SQLite 資料庫結構 (daily_metrics, races, runner_notes, runner_settings)
│   ├── wrangler.jsonc           # Wrangler 部署與 Observability 設定檔
│   ├── wrangler.example.jsonc   # 開源 Fork 範本 (含 D1/KV 佔位符)
│   ├── tests/worker.test.mjs    # Node.js 內建 test runner 驗證套件 (含共用 VDOT/淨化夾具)
│   └── src/
│       ├── worker.js            # Edge Worker 入口路由 (/health, /apple-touch-icon.png, /api/ingest, /api/bootstrap, /tg/webhook)
│       ├── dashboard.js         # 私人訓練戰情室 UI 組合入口 (呼叫 src/views/*)
│       ├── views/               # auth_views.js, dashboard_css.js, dashboard_script.js
│       ├── lib/                 # db.js, gemini.js (多輪原生對話/6h 策略快取), telegram.js, utils.js, icon_png.js
│       └── routes/              # dashboard_api.js (Magic Link 驗證與戰情室 API / 單日詳情懶載)
├── scripts/
│   └── legacy/
│       └── test_garmin_calendar.py # [歸檔] 舊版帳密登入行事曆與課表診斷腳本
├── tests/
│   ├── _test_helpers.py         # 測試共用環境初始化與 Stub 設定
│   ├── shared_vectors.json      # Python 與 Cloudflare Worker 共用公式驗證測資
│   ├── test_shared_vectors.py   # 共用公式與前日處方格式化測試
│   ├── test_config_and_utils.py # 設定與指標／格式化單元測試
│   ├── test_garmin_service.py   # Garmin API 認證、.FIT 與賽事單元測試
│   ├── test_services.py         # Weather、AI、Notifier 與圖表模組測試
│   └── test_main_flow.py        # 主流程與週報／預警整合測試
├── requirements.txt             # 相依套件與相容版本定義
├── config.py                    # 集中管理 Secrets 環境變數與跑者個人化參數
├── http_client.py               # 共用 HTTP 請求有限次退避重試輔助模組
├── metrics_utils.py             # VDOT 跑力、有氧解耦率、ACWR、EP/EPH、預警與週報演算法
├── format_utils.py              # Telegram 報表、分圈、恢復指標與 AI 文本格式化／淨化
├── report_builder.py            # 日報上下文組裝、單日總跑量計算與 Edge 上傳載荷建構
├── utils.py                     # 向下相容匯出介面 (整合 metrics_utils 與 format_utils)
├── edge_service.py              # Cloudflare Edge Worker /api/bootstrap & /api/ingest 雙向同步客戶端
├── weather_service.py           # Open-Meteo 氣象 API 連線與歷史小時氣候模組
├── chart_service.py             # 專業運動遙測儀表板圖表繪製模組 (Matplotlib 深色高科技風格)
├── notifier.py                  # Telegram 機器人訊息分段推播 (條件切分+字數防護) 與高清圖檔發送
├── garmin_auth.py               # Garmin Personal API Key 認證、Token 備援與 .FIT 檔案解析
├── garmin_metrics.py            # Garmin 活動、HRV、睡眠、VO2 Max 趨勢與生理恢復指標擷取
├── garmin_races.py              # 目標賽事讀取、target_time 解析、去重與日期排序
├── garmin_service.py            # Garmin 服務向下相容整合門面 (整合 auth / metrics / races)
├── ai_service.py                # Gemini AI 模型動態掃描、備賽週期判讀與每日具體訓練菜單開立
├── main.py                      # 系統主協調調度核心引擎（ThreadPoolExecutor 並行擷取與主流程控制）
├── races.json                   # 目標賽事設定檔（供單機模式或初次同步 D1 讀取）
├── races.example.json           # 目標賽事設定範例檔
├── .gitignore                   # Git 排除清單（忽略敏感檔案、快取、虛擬環境與本機記錄）
├── README.md                    # 專案詳細介紹與架構文檔 (繁體中文)
└── README_EN.md                 # 英文版說明文檔 (English Documentation)
```

---

## 🔑 依賴 API 清單與申請教學 (APIs & Prerequisites)

本專案運作需串接以下 4 項服務，各服務的申請需求與教學如下：

| 服務名稱 | 角色與用途 | 是否需申請 | 費用 | 取得方式 / 參考教學 |
| :--- | :--- | :---: | :---: | :--- |
| **Google Gemini API** | 智慧教練數據分析、課表判讀與疲勞建議 | **需申請** | 免費額度足夠日常使用 | [Google AI Studio](https://aistudio.google.com/) 申請 API Key |
| **Telegram Bot API** | 每日分析報表推播至手機 Telegram | **需申請** | 完全免費 | 透過 Telegram [@BotFather](https://t.me/botfather) 建立機器人 |
| **Garmin Connect** | 取得手錶同步之活動、`.FIT` 分圈、睡眠與生理恢復數據 | **自助申請 API Key** | 免費 | 登入 Garmin Connect 網頁版帳號設定產生 Personal API Key |
| **Open-Meteo API** | 依活動 GPS 與時間查詢歷史氣溫與濕度 | **免申請 / 免 Key** | 開源免費 (非商業每日萬次) | 免註冊直接調用 [Open-Meteo Docs](https://open-meteo.com/) |

---

### 1. 🤖 Google Gemini API Key 申請教學
Gemini API 提供頂尖的生成式 AI 推理能力，用於深度解析跑者的各維度數據。

1. **前往申請網站**：瀏覽 [Google AI Studio (https://aistudio.google.com/)](https://aistudio.google.com/)。
2. **登入帳號**：使用您的個人 Google 帳號登入。
3. **建立 API Key**：
   - 點選左上角選單的 **「Get API key」** 按鈕。
   - 點擊 **「Create API key」**。
   - 選擇既有的 Google Cloud 專案，或直接選擇「Create API key in new project」自動建立新專案。
4. **複製保存**：系統將產生一串以 `AIzaSy...` 開頭的金鑰字串，複製並妥善保管，此即為 `GEMINI_API_KEY`。
5. **官方參考教學**：
   - [Gemini API 快速入門指南 (官方繁中)](https://ai.google.dev/gemini-api/docs/quickstart?lang=python)
   - [Google AI Studio 說明文件](https://ai.google.dev/aistudio)

---

### 2. 💬 Telegram Bot Token 與 Chat ID 取得教學
用於在 GitHub Actions 執行完畢後，透過 Telegram 即時將排程報表推送到您的手機。

#### 步驟 A：建立 Telegram 機器人取得 `TG_TOKEN`
1. 打開手機或電腦上的 Telegram，在搜尋欄搜尋官方機器人管理員：[`@BotFather`](https://t.me/botfather)（認明名字旁有藍色打勾認證標章）。
2. 點擊畫面底部的 **Start** 或發送 `/start`。
3. 發送指令 `/newbot` 開始建立新機器人。
4. 依序回答兩道問題：
   - **Name (顯示暱稱)**：輸入您喜歡的名稱（例如：`My AI Coach`）。
   - **Username (帳號代號)**：必須是全域唯一且字尾必須以 `bot` 結尾（例如：`my_runner_coach_bot`）。
5. 建立完成後，BotFather 會發送一則成功訊息，其中包含一串 **HTTP API Token**（格式例如：`7123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ`），此即為 `TG_TOKEN`。

#### 步驟 B：取得您的個人 `TG_CHAT_ID`
1. **重要先決條件**：在 Telegram 搜尋您剛剛建立的機器人帳號（例如 `@my_runner_coach_bot`），點進去並按下 **「Start」**（必須先主動向機器人發送第一則訊息，機器人才有權限私訊給您）。
2. 在 Telegram 搜尋欄尋找查詢 ID 的小工具：[`@userinfobot`](https://t.me/userinfobot) 或 [`@RawDataBot`](https://t.me/RawDataBot)。
3. 點擊 **Start**，機器人會立即回傳您的帳號資訊，其中的 **`Id`** 欄位（一串純數字，例如 `123456789`）即為您的 `TG_CHAT_ID`。
   > 若希望將報表推播到**群組或頻道**：請將建立好的機器人加入該群組並設為管理員，群組的 Chat ID 通常為負數（例如 `-100123456789`）。
4. **官方參考教學**：
   - [Telegram 官方機器人教學手冊 (Bots Tutorial)](https://core.telegram.org/bots/tutorial)
   - [BotFather 功能與指令清單](https://core.telegram.org/bots/features#botfather)

---

### 3. ⌚ Garmin Connect 認證說明（推薦使用官方 Personal API Key）
* **方式一：官方 Personal API Key（首選推薦）**
  * Garmin 已於 2026 年開放個人開發者免費申請 **Personal API Key**，無需儲存帳號密碼，也不受 2FA / SSO 登入改版影響。
  * **申請步驟**：登入 **Garmin Connect Web** → 右上角 **Profile & Account（個人檔案與帳號）** → **Personal API Key** → 點擊 **Create Key**、選擇效期（30 / 90 / 180 天或最長 1 年）並複製（僅顯示一次），填入 GitHub Secret `GARMIN_PERSONAL_API_KEY`。
  * **到期前自動提醒**：可選填 `GARMIN_API_KEY_EXPIRES_AT`（格式 `YYYY-MM-DD`，預設 `2027-12-14`），到期前 30 天（可調 `GARMIN_API_KEY_REMIND_DAYS`）起會在 Telegram 日報尾端自動提醒換發金鑰。
  * **未來目標賽事輸入**：因為官方 Personal API 不提供行事曆端點，請直接編輯 [`races.json`](races.json) 或設定 Secret `TARGET_RACES`（支援 `YYYY-MM-DD|賽事名稱|距離km`）。
* **方式二：舊版帳號密碼 / OAuth Token 備援（選填相容）**
  * 若尚未切換至 Personal API Key，系統仍向下相容 [`python-garminconnect`](https://github.com/cyberjunky/python-garminconnect)，可填入 `GARMINTOKENS` 或 `GARMIN_EMAIL` / `GARMIN_PWD` 登入。

---

### 4. 🌤️ Open-Meteo 氣象 API 說明
* **完全免申請、免 API Key！**
* Open-Meteo 是一個高品質的開源天氣 API 平台，整合各大國家氣象局（ECMWF、NOAA、JMA、DWD）的歷史觀測模型。
* 本專案透過其 `/v1/forecast` 端口，即時利用經緯度座標與活動發生時間查詢歷史小時溫濕度。
* 免費版提供非商業用途每天高達 **10,000 次** 請求，對於每日自動分析完全充裕且永久免費。
* **官方參考網址**：
   - [Open-Meteo 官方網站](https://open-meteo.com/)
   - [Open-Meteo API 文件與參數說明](https://open-meteo.com/en/docs)

---

## 🚀 快速開始與設定 (Setup & Usage)

### 步驟 1：Fork 或 Clone 專案
```bash
git clone https://github.com/your-username/AI_Coach.git
cd AI_Coach
```

### 步驟 2：設定 Repository Secrets (金鑰與個人化參數)

#### 什麼是 GitHub Repository Secrets？
GitHub Secrets 是 GitHub 提供的加密環境變數庫。存放在這裡的帳密與金鑰享有以下最高安全性保障：
* **單向加密存儲**：一旦建立並儲存，任何人（包含您自己）都無法再點開查看原始明文。
* **自動遮蔽保護**：即便程式碼意外印出變數，GitHub Actions 在執行日誌（Log）中也會強制將其遮蔽為 `***`。
* **開源無憂**：即使專案設為公開（Public），外部訪客與 Fork 使用者也完全**無法**讀取您的 Secrets。

#### 🛠️ 新增 Secret 的操作步驟教學：
1. 進入您在 GitHub 上的本專案儲存庫頁面。
2. 點選上方導航列最右側的 **「Settings」**（若看不到請確認是否已登入專案擁有者帳號）。
3. 在左側選單中找到並點擊 **「Secrets and variables」**，在展開的子選單中選擇 **「Actions」**。
4. 在「Repository secrets」區塊右側，點擊綠色的 **「New repository secret」** 按鈕。
5. 依序填入變數：
   - **Name**：輸入 Secret 名稱（如 `GEMINI_API_KEY`，大小寫需完全一致）。
   - **Secret**：貼上該變數對應的金鑰或數值。
6. 點擊綠色 **「Add secret」** 完成新增。
7. 重複上述步驟，將下方表格中的變數逐一建立。

> 📖 **官方參考教學**：[GitHub 官方文件：在 GitHub Actions 中使用 Secrets (繁中指南)](https://docs.github.com/zh/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions)

---

#### 變數清單與預設值對照表

##### A. 核心服務與 API 認證金鑰（推薦 4 項搞定）
| Secret 名稱 | 說明 | 範例與填寫方式 |
| :--- | :--- | :--- |
| `GARMIN_PERSONAL_API_KEY` | Garmin 官方 Personal API Key（首選） | 於 Garmin Connect Web 帳號設定產生（優先認證，不需填帳密） |
| `TG_TOKEN` | Telegram Bot Token | 向 [@BotFather](https://t.me/botfather) 建立機器人取得之金鑰 |
| `TG_CHAT_ID` | 接收訊息的 Telegram Chat ID | 透過 [@userinfobot](https://t.me/userinfobot) 查詢取得之純數字 ID |
| `GEMINI_API_KEY` | Google Gemini API Key | 前往 [Google AI Studio](https://aistudio.google.com/) 免費建立 |

> *(向下相容備援：若未設定 `GARMIN_PERSONAL_API_KEY`，亦可改填舊版 `GARMINTOKENS` 或 `GARMIN_EMAIL` + `GARMIN_PWD`。)*

##### B. 個人化跑者背景、賽事與金鑰提醒參數（建議填寫，完全保護隱私）
> [!TIP]
> **隱私安全設計**：透過 GitHub Secrets 注入以下跑者參數，您的真實姓名、出生年、全馬成績與居住地座標**完全不會寫在公開的程式碼中**。若未設定這些 Secrets，系統亦會自動套用泛用預設值平穩運行。

| Secret 名稱 | 說明 | 預設值參考 | 範例與填寫建議 |
| :--- | :--- | :---: | :--- |
| `GARMIN_API_KEY_EXPIRES_AT` | Personal API Key 到期日（到期前 TG 提醒） | `2027-12-14` | 格式 `YYYY-MM-DD`，換發新金鑰時同步更新此日期 |
| `GARMIN_API_KEY_REMIND_DAYS` | 提前幾天在 TG 提醒金鑰到期 | `30` | 到期前 30 天起於每日推播尾端提醒 |
| `TARGET_RACES` | 目標賽事清單（亦可寫於 `races.json`） | `未設定` | 支援 `2027-01-10\|Kaohsiung Marathon\|42.2; ...` 或 JSON |
| `COACH_EDGE_URL` | Cloudflare Edge Worker 網址（選填） | `未設定` | 例 `https://ai-coach-edge.<subdomain>.workers.dev`（啟用雙向同步與戰情室） |
| `COACH_INGEST_SECRET` | Cloudflare Edge 雙向驗證密鑰（選填） | `未設定` | 需與 Cloudflare Worker Secret `COACH_INGEST_SECRET` 一致 |
| `GARMINTOKENS` | 舊版 Garmin OAuth Token (選填) | `未設定` | 僅在未設定 `GARMIN_PERSONAL_API_KEY` 時使用 |
| `RUNNER_NAME` | 跑者稱呼 / 暱稱 | `Runner` | 填寫自己的稱呼，供 AI 教練抬頭與對話稱呼使用 |
| `RUNNER_BIRTH_YEAR` | 出生年份 (四位數西元) | `1985` | 用於 AI 精準推算年齡、生理衰減與心率負荷（例如 `1988`） |
| `RUNNER_PB` | 馬拉松或主要目標賽事 PB | `3:45` | 個人全馬最佳成績（例如 `3:30` 或 `4:15`），供 AI 評估強度 |
| `ZONE2_MAX_HR` | Zone 2 有氧耐力心率上限備援值 (bpm) | `140` | 若成功讀取手錶個人心率區間設定，將自動以手錶 Z2 上限為主 |
| `DEFAULT_LAT` | 預設生活圈緯度 | `25.03` | 用於跑步機或室內運動（無 GPS 軌跡）時之反查氣象備援座標 |
| `DEFAULT_LON` | 預設生活圈經度 | `121.56` | 用於跑步機或室內運動（無 GPS 軌跡）時之反查氣象備援座標 |

### 步驟 3：自訂程式預設值 (可選)
若不使用 GitHub Secrets 注入跑者參數，亦可直接於 [`config.py`](config.py) 中檢視或修改內建的備援預設值：
```python
# --- 跑者背景參數 (優先讀取環境變數，兼顧個人隱私與預設泛用值) ---
RUNNER_NAME = os.getenv("RUNNER_NAME", "Runner")
RUNNER_BIRTH_YEAR = int(os.getenv("RUNNER_BIRTH_YEAR", "1985"))
RUNNER_PB = os.getenv("RUNNER_PB", "3:45")
ZONE2_MAX_HR = int(os.getenv("ZONE2_MAX_HR", "140"))

# --- 系統與查詢參數 ---
ACTIVITIES_COUNT = int(os.getenv("ACTIVITIES_COUNT", "7"))
DEFAULT_LAT = float(os.getenv("DEFAULT_LAT", "25.03"))   # 預設緯度 (室內無 GPS 活動之室外氣象備援)
DEFAULT_LON = float(os.getenv("DEFAULT_LON", "121.56"))  # 預設經度 (室內無 GPS 活動之室外氣象備援)
```

### 步驟 4：GitHub Actions 執行、驗證與排程調整教學

#### 什麼是 GitHub Actions？
GitHub Actions 是 GitHub 內建的雲端自動化 CI/CD 平台，無需自備伺服器即可每日免費定時執行 Python 腳本。

#### 🛠️ 手動測試執行（確認設定是否正確）：
1. 點擊專案儲存庫上方的 **「Actions」** 頁籤。
   *(若是新 Fork 的專案，若畫面上出現提示按鈕「I understand my workflows, go ahead and enable them」，請點擊以啟用)*。
2. 在左側工作流程清單中，點選 **「Garmin AI Coach Report」**。
3. 在畫面右側找到 **「Run workflow」** 下拉選單。
4. 保持選擇 `Branch: main`，點擊綠色 **「Run workflow」** 按鈕。
5. 重新整理頁面，會看見正在運行的工作流程；點進去可查看即時 Log。
6. 若各項 API 與帳密設定正確，稍候約 15~30 秒，工作流程將顯示綠色打勾（Success），並且您的手機 Telegram 會立即收到最新的 AI 教練報表！

#### ⏰ 自動排程時間自訂（Cron 排程調整）：
自動排程定義在 [`.github/workflows/daily_task.yml`](.github/workflows/daily_task.yml) 檔案中：
```yaml
on:
  schedule:
    # 預設：每日 UTC 19:23 (對應台灣時間 UTC+8 為清晨 03:23，冷門分鐘錯開尖峰並於 04:00 前送達)
    - cron: '23 19 * * *'
```
* **UTC 時間換算提示**：GitHub 伺服器一律採用 UTC 世界協調時間（台灣時間需減去 8 小時）。
  * 若希望在**台灣時間清晨 04:00 晨跑前**收到報表：設定為 `- cron: '23 19 * * *'`（03:23 觸發，避開整點/5分倍數尖峰並預留排程緩衝，於 04:00 前送達）。
  * 若希望在**台灣時間早上 06:00** 收到報表：`06:00 - 8小時 = UTC 22:00`，設定為 `- cron: '0 22 * * *'`。
  * 若希望在**台灣時間晚上 21:30** 收到報表：`21:30 - 8小時 = UTC 13:30`，設定為 `- cron: '30 13 * * *'`。
* 📖 **實用工具與官方文件**：
  - [Crontab.guru - 視覺化 Cron 時間表達式產生器](https://crontab.guru/)
  - [GitHub Actions 快速入門 (官方繁中)](https://docs.github.com/zh/actions/writing-workflows/quickstart)
  - [GitHub Actions 排程事件語法說明 (Schedule Event)](https://docs.github.com/zh/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows#schedule)

---

### 🌐 啟用 GitHub Pages 專案形象官網 (Enable GitHub Pages)

本專案於 `docs/` 資料夾內建現代科技運動風之專案介紹形象官網（**支援繁體中文與 English 英文版雙向即時切換**，含手機實機日報切換、VDOT 跑力與有氧解耦率即時線上試算機）。只需以下步驟即可免費啟用：

1. 前往 GitHub 儲存庫頁面，點選上方的 **「Settings」**。
2. 在左側側邊欄點選 **「Pages」**。
3. 在 **Build and deployment** 區塊：
   - **Source** 保持為 `Deploy from a branch`。
   - **Branch** 選擇 `main`，後方目錄選擇 **`/docs`**。
4. 點擊 **「Save」** 儲存。
5. 稍等約 30~60 秒，網頁上方將顯示上線網址（例如：`https://<你的帳號>.github.io/AI_Coach/`）！

---

## ⭐ 支持與社群 (Star & Community)

如果你覺得這個專案對你的日常跑步訓練、備賽或運動科技開發有所啟發，歡迎為這個專案點亮一顆 **Star ⭐️**！  
你的支持是持續優化演算法、導入更多運動科學模型與維護開源社群的最大動力！

[![Star History Chart](https://api.star-history.com/svg?repos=flin1009/AI_Coach&type=Date)](https://star-history.com/#flin1009/AI_Coach&Date)

---

## 🏷️ 關鍵字索引 (Topics & Keywords)

`#Garmin` `#GarminPersonalAPI` `#GarminConnect` `#Marathon` `#MarathonTraining` `#Running` `#VDOT` `#JackDaniels` `#ACWR` `#AerobicDecoupling` `#SportsScience` `#GoogleGemini` `#Gemini4Hydrogen` `#TelegramBot` `#OpenMeteo` `#GitHubActions` `#Python` `#Endurance` `#RunningCalculator` `#WorkoutPrescription` `#Automation` `#馬拉松訓練` `#跑步教練` `#運動科學`

---

## ⚠️ 免責聲明 (Disclaimer)

* 本專案為個人運動愛好者之智慧輔助工具，AI 教練之分析與處方建議僅供運動訓練參考。
* 若訓練過程身體出現不適、胸悶、關節劇烈疼痛，請以自身體感為準並尋求專業醫師或實體專業教練協助。

---

## 📄 授權 (License)

本專案採用 [MIT License](LICENSE) 授權。

