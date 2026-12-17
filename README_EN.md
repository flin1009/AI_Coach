# 🏃 AI Coach - Personalized Smart Marathon AI Coach

<p align="center">
  <a href="README.md">繁體中文</a> | <b>English</b>
</p>

<div align="center">

[![Python 3.11](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/)
[![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-Automated-green.svg)](https://github.com/features/actions)
[![Cloudflare Workers](https://img.shields.io/badge/Cloudflare-Workers_%2B_D1_%2B_KV-F38020.svg)](https://workers.cloudflare.com/)
[![Garmin Personal API](https://img.shields.io/badge/Garmin-Personal_API-007cc3.svg)](https://connect.garmin.com/)
[![Google Gemini](https://img.shields.io/badge/Google_Gemini-4_Hydrogen_%26_Flash-orange.svg)](https://ai.google.dev/)
[![Telegram Bot](https://img.shields.io/badge/Telegram-Two--Way_Coach-24A1DE.svg)](https://telegram.org/)
[![Website](https://img.shields.io/badge/Website-GitHub_Pages-2ea44f.svg)](https://flin1009.github.io/AI_Coach/en.html)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/flin1009/AI_Coach?style=social)](https://github.com/flin1009/AI_Coach/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/flin1009/AI_Coach?style=social)](https://github.com/flin1009/AI_Coach/network/members)

</div>

> 🌐 **Official Interactive Showcase Website**: [https://flin1009.github.io/AI_Coach/en.html](https://flin1009.github.io/AI_Coach/en.html) (Features mobile Telegram report preview, live VDOT running formula calculator & aerobic decoupling laboratory)

**AI Coach v4.0** is a fully automated, serverless marathon, 100K ultra, and trail coaching platform with **bidirectional Telegram intelligence and a private web cockpit**. Operating daily via **GitHub Actions** + **Cloudflare Workers / D1 / KV** (100% zero-server cost), it syncs **Garmin Connect** telemetry, **90-day cross-season D1 baselines**, **cloud target races & runner notes**, and **Open-Meteo** micro-weather, then runs **Google Gemini AI** (cross-generation failover) over **VDOT**, **ACWR**, **Aerobic Decoupling %**, **Form Fatigue**, and **Conditional Climb EP/EPH** to deliver an **Action-First 3-section prescription** and 3 HD charts to **Telegram**—plus anytime Q&A, `.gpx` elevation parsing, and a Magic-Link `/dashboard`.

---

## 📐 System Architecture

<div align="center">
  <img src="assets/architecture.png" alt="Garmin Connect Marathon AI Coach System Architecture with Google Gemini, Open-Meteo, VDOT and Telegram Bot" width="100%" style="border-radius: 10px; box-shadow: 0 4px 20px rgba(0,0,0,0.5);" />
</div>

<br/>

<details open>
<summary><b>📊 Click to Toggle / Expand Interactive Vector Diagram (Mermaid High-Contrast)</b></summary>

```mermaid
flowchart TB
    %% ================= Stage 1: Trigger, Edge Bootstrap & Data Collection =================
    subgraph STAGE1["<b>[Stage 1] Scheduling, Cloud Memory Bootstrap & Telemetry Ingestion</b>"]
        direction LR
        subgraph G_TRIG["⏰ Triggers"]
            direction TB
            GHA["<b>GitHub Actions</b><br/>Daily Cron (03:23 TPE)<br/>TG /run & Manual Dispatch"]
        end

        subgraph G_CORE["⚙️ Python Core Engine"]
            direction TB
            MAIN["<b>main.py</b><br/>D-1 Analysis / Rest Day Mode<br/>Dual-Track (Mobile + Full AI)"]
            EDGE_PY["<b>edge_service.py</b><br/>Bootstrap Sync & Daily Ingest"]
            CONF["<b>config.py & utils.py</b><br/>VDOT / ACWR / Decoupling / EP-EPH"]
        end

        subgraph G_DATA["📡 Data Services"]
            direction TB
            GARMIN["<b>garmin_service.py</b><br/>Personal API Key + .FIT Parser<br/>GAP/NP/Stamina, HRV/Sleep, races.json"]
            WEATHER["<b>weather_service.py</b><br/>Open-Meteo Weather API<br/>On-the-Spot Micro-Weather & Forecast"]
        end
    end

    %% ================= Stage 2: AI Inference, Charts & Telegram Push =================
    subgraph STAGE2["<b>[Stage 2] Cross-Gen AI Diagnostics, 3 HD Charts & Telegram Delivery</b>"]
        direction LR
        subgraph G_AI["🧠 AI Inference Layer"]
            direction TB
            AI["<b>ai_service.py</b><br/>Gemini 4 Hydrogen / 3.x / 2.5 Failover<br/>90d History Baseline + Runner Notes<br/><b>🎯 Menu ➔ 🔍 Diagnostics ➔ 💧 Recovery</b>"]
        end

        subgraph G_CHART["📊 Telemetry Charts"]
            direction TB
            CHART["<b>chart_service.py</b><br/>3 Standalone HD Charts:<br/>• 📈 ACWR Workload Gauge<br/>• 💓 Z1~Z5 HR Zones Donut<br/>• ⚡ Pace & HR Dual-Axis"]
        end

        subgraph G_PUSH["📲 Delivery & Client"]
            direction TB
            NOTIFY["<b>notifier.py</b><br/>Dual-Track Split Delivery<br/>Full-Res sendPhoto Push"]
            TG[("<b>Telegram Mobile App</b><br/>💬 Morning Action-First Report<br/>🔄 Q&A, GPX, Notes, /dashboard")]
        end
    end

    %% ================= Stage 3: Cloudflare Edge, D1/KV Memory & Private Cockpit =================
    subgraph STAGE3["<b>[Stage 3] Cloudflare Edge Two-Way Bot, Persistent D1/KV & Private Cockpit</b>"]
        direction LR
        CF_WORKER["<b>ai-coach-edge Worker</b><br/>worker.js (Webhook / REST API)<br/>/dashboard Magic Link Auth"]
        CF_DB[("<b>Cloudflare D1 + KV</b><br/>• daily_metrics (90d History)<br/>• races (Soft-Delete) / notes / PB<br/>• KV latest_context & Model Cache")]
        CF_UI["<b>Private Web Cockpit (dashboard.js)</b><br/>Zero-CDN SVG Trend Charts<br/>Race/Note Manager & AI Archive"]
    end

    %% External Cloud Services
    GARMIN_CLOUD[("⌚ Garmin Connect Cloud")]
    METEO_CLOUD[("🌤️ Open-Meteo Station")]
    GEMINI_CLOUD[("✨ Google Gemini AI")]

    %% Connections
    GHA -->|1. Start Pipeline| MAIN
    CONF -.->|Metrics & Config| MAIN
    MAIN <-->|2. Bootstrap Races/Notes/PB/90d History| EDGE_PY
    EDGE_PY <-->|GET /bootstrap & POST /ingest| CF_WORKER

    MAIN -->|3. Fetch Activities & Recovery| GARMIN
    GARMIN <-->|Personal API / FIT| GARMIN_CLOUD
    MAIN -->|4. Fetch Weather & Forecast| WEATHER
    WEATHER <-->|API| METEO_CLOUD

    MAIN -->|5. Analyze Full Context| AI
    AI <-->|Dynamic Model Failover| GEMINI_CLOUD
    MAIN -->|6. Render 3 HD Charts| CHART
    STAGE1 ==>|Data Ready| STAGE2

    CHART -->|Chart Files| NOTIFY
    AI -->|Coaching Prescription| NOTIFY
    NOTIFY -->|7. Morning Push| TG

    TG <-->|Webhook Q&A / .gpx / Notes /races /run| CF_WORKER
    CF_WORKER <-->|Persist State| CF_DB
    CF_WORKER -->|Magic Link Session & API| CF_UI
    CF_WORKER -.->|/run workflow_dispatch| GHA
    CF_WORKER <-->|Real-Time Q&A| GEMINI_CLOUD

    %% High-Contrast Styles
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

## 🌟 Core Highlights

### 1. ⌚ Comprehensive Garmin Telemetry Analysis (Official Personal API + `.FIT`)
* **Core Performance & Readable Durations**: Moving vs. elapsed time (`XhXXm` for runs ≥ 60 min + pause duration), distance, calories, avg/best pace, **Grade Adjusted Pace (GAP)**, avg/max HR, and total ascent/descent with min~max elevation range.
* **Advanced Running Dynamics & Form Fatigue**: Parses **Running Power / NP**, **Cadence**, **Stride Length**, **Vertical Oscillation**, **Stride Ratio**, and **GCT**, plus first-vs-second half **Form Fatigue** deltas (GCT drift, stance balance shift, cadence drop) and FIT session **RPE / Feel**.
* **Conditional Trail & Climb Efficiency (`EP` / `EPH`)**: Automatically activates on `trail` runs or climbs (elevation gain ≥ 200m or ≥ 10 m/km) to report **Effort Points (`dist_km + gain_m/100`)** and **Elapsed/Moving EPH**, while keeping a **28-day hill/trail EPH baseline** for AI race-readiness assessment—zero clutter on flat road runs.
* **Stamina & Physiological Drain**: Tracks **Real-time Stamina** (`begin` → `end` / `min %`), **Body Battery Drain**, and **Estimated Sweat Loss (`waterEstimated` mL)** to refine marathon and 100K/120K ultra fueling strategies.
* **HR Zones, Watch Thresholds & Fitness Trends**: Parses `.FIT` time-in-zone, syncs watch **Z1~Z5 boundaries & LTHR**, and fetches **28-day precise VO2 Max trend (`vo2MaxPreciseValue`)** alongside **Fitness Age v2**.
* **Smart 5km Aggregation & Interval Summaries**: Decodes per-lap details and collapses marathons/ultras (`> 20` laps) into compact **5km segments** to prevent mobile bloat, while isolating `INTERVAL_*` blocks (filtering out `RWD_*` walk/stand noise).
* **Dual-Window Rolling Mileage**: Displays cumulative **7-day running distance (and run count)** alongside the **28-day weekly average** inside the ACWR block.

### 2. 🌤️ Historical Micro-Weather Ingestion (Open-Meteo)
* Automatically queries Open-Meteo hourly historical archives using the activity's **exact starting coordinates** and **start time**.
* Pulls ambient temperature, relative humidity, heat index (feels-like temperature), and general weather conditions to help the AI evaluate thermal stress, hydration efficiency, and cardiac drift.
* For indoor runs (without GPS track), smoothly falls back to the runner's default station coordinates.

### 3. 🤖 Adaptive Workout Detection & Gemini 503 Failover
* **Adaptive Workout Classification**: AI objectively identifies the true nature of the workout from pace, heart rate, power, time-in-zone distributions, and race tags:
  * 🏁 **Official Race (Race Day)**: Links yesterday's scheduled Garmin calendar race or `race` event flag for authentic post-race debriefs (instead of misclassifying as a simulation run)
  * 🟢 Active Recovery Run
  * 🔵 Zone 2 Aerobic Base Endurance
  * 🟡 Marathon Pace (MP) Run
  * 🟠 Lactate Threshold / Tempo Run
  * 🔴 High-Intensity Intervals / Repetitions
* **28-Day Activity Pool & Micro-Cycle Context**: Selects yesterday's primary workout across the full 28-day pool (never missing a run on multi-activity days) and tracks 7d/28d mileage and cross-training context.
* **Cross-Generation Dynamic Failover**: Scans available Flash / Hydrogen generations ordered from newest to stable production models, automatically failing over on 503 UNAVAILABLE, 429 quota, or retired-model errors.

### 4. 📈 ACWR Workload Ratio & Injury Prevention (Acute:Chronic Workload Ratio)
* Automatically backtracks 28 days of training history to compute the ratio between Acute Load (last 7 days) and Chronic Fitness (rolling 28-day weekly average).
* Scientifically flags training adaptation and injury risk zones:
  * 🟢 **Sweet Spot (0.8 ~ 1.3)**: Optimal fitness adaptation with lowest injury risk.
  * 🟡 **Caution Zone (1.3 ~ 1.5)**: Acute fatigue rapidly accumulating; monitors muscle soreness.
  * 🔴 **Danger Zone (≥ 1.5)**: Overtraining alert; AI coach intervenes with mandatory taper/deload.

### 5. 🎯 Jack Daniels' VDOT Formula & 5 Target Paces
* Derives the runner's precise **VDOT Running Fitness Score** from their Marathon Personal Best (PB) using the **Daniels & Gilbert (1979) oxygen cost formula**.
* Computes exact target pace ranges down to `min:sec/km`:
  * 🟢 **E Pace (Easy / LSD)**: Zone 2 aerobic foundation, recovery, and long runs (~65-74% VDOT).
  * 🔵 **M Pace (Marathon)**: Race cruise rhythm and specific marathon pace simulation (~80% VDOT).
  * 🟡 **T Pace (Threshold / Tempo)**: Lactate clearance and speed-endurance threshold (~88% VDOT).
  * 🟠 **I Pace (Interval)**: Stimulates maximal aerobic capacity / VO2 Max (~98% VDOT).
  * 🔴 **R Pace (Repetition)**: Neuromuscular coordination and running economy (~108% VDOT).
* **Precise AI Workout Prescription**: Daily recommendations provide exact targets, e.g., *"Perform 6~8km E-Pace run (5:32~6:08/km)"*.

### 6. 💓 Aerobic Decoupling Rate (Decoupling %)
* Incorporates Joe Friel's renowned **Efficiency Factor (EF = Speed or Power / Heart Rate)** methodology.
* Splits running activities into first half (first 50% distance) and second half (last 50% distance) to compute cardiac drift:

$$
\text{Decoupling (\\%)} = \frac{\text{EF}_1 - \text{EF}_2}{\text{EF}_1} \times 100\\%
$$

* **Four Endurance Tiers**:
  * 🟢 **< 3.0% (Elite Aerobic Base)**: Rock-solid aerobic foundation with virtually zero cardiac drift.
  * 🔵 **3.0% ~ 5.0% (Well-Trained)**: Excellent heart-rate-to-pace equilibrium for marathon endurance.
  * 🟡 **5.1% ~ 8.0% (Moderate Drift)**: Second-half drift detected; flags heat dissipation or mild dehydration.
  * 🔴 **> 8.0% (High Drift)**: Cardiovascular overload or thermal stress; AI coach advises pace reduction.
* **First vs. Second Half Pace Split**: Outputs half-by-half average pace and exact second delta (**Negative Split**, **Positive Split**, or **Even Split**).
* **Telemetry Visualization**: Automatically plots purple halfway split lines and decoupling badges on dual-axis trend charts, with adaptive X-axis ticks for 42+ marathon laps and IQR pace clamping for outlier cooldown/tail laps.

### 7. 🏆 Race Countdown, D-1 Race Debrief & Post-Race Recovery
* **Flexible Race Target Sources (`races.json` / `TARGET_RACES` / Dashboard)**: Since Garmin's official Personal API does not expose calendar endpoints, the system prioritizes [`races.json`](races.json) and the `TARGET_RACES` Secret (`YYYY-MM-DD|Title|Distance_km|Target_Time` or JSON, plus interactive `target_time` goal/pace calculation on the Dashboard) to track races within the next 90 days and past 7 days.
* **D-1 Race Attribution & 7-Day Recovery Guard**: On D+1, links yesterday's race name and distance directly into the AI prompt; on D+2 through D+7, carries recent race context into both active and rest-day reports so the coach prioritizes progressive post-race recovery.
* **Race Countdown Cards**: Displays badges like `🚩 2027-01-10 (27 Days to go (~3 Weeks)) Kaohsiung Fubon Marathon | 42.2km`.
* **Periodization & Adaptive Menu**: Identifies current training phase (Base, Specific Prep, Peak, Taper) and formulates a specific daily menu.
* **Weekday vs. Weekend Adaptive Logic**:
  * **Weekdays**: Provides a single core workout alongside dual execution options: **Morning Runners** (warmup/fasted fueling) vs. **Evening Runners** (afternoon nutrition/workday stress regulation).
  * **Weekends**: Prescribes a core long workout with dynamic 3-slot adaptations: **Afternoon (Top Pick)**, **Morning (Race Simulation)**, and **Evening (Short & Controlled)**.

### 8. 🩺 HRV, Sleep, SpO2 Alerts & Freshness Protection
* Ingests overnight **HRV (with 7-day trend & freshness guard against stale nights)**, **Resting HR (7d avg)**, **Body Battery**, **Stress**, **Daily Steps / Sedentary minutes**, and **Sleep Quality (Duration, Score, Deep/REM, Sleep HR, Sleep Stress, Respiration & SpO2)**.
* **Anomaly-Only Mobile Alerts**: Compact Telegram mode keeps high-signal readiness metrics and surfaces `⚠️ SpO2 Low Alert` only when average `< 93%` or min `< 90%`, while passing full sleep/step telemetry and `sleepScoreFeedback` to Gemini.
* **Zero-Crash Protection**: Seamlessly skips stale HRV or unworn sleep nights without failing.

### 9. 📊 Action-First AI Coaching & Dual-Track Telegram Delivery
* **Mobile-Compact vs. Full AI Context Decoupling**:
  * **Message 1 (Compact Mobile Telemetry)**: Merges VO2Max & Fitness Age into the header, hides redundant static tables/raw enums, collapses `>20` laps into 5km summaries, and formats long durations cleanly.
  * **Message 2 (Action-First 3-Section Gemini Insights)**: Receives the complete telemetry payload (watch HR zones, 28d VO2Max curve, sleep stress/HR, 5km EPH, 28d EPH baseline) and responds in strict order: **`1. 🎯 Today's Decision & Menu` → `2. 🔍 Key Diagnostics` → `3. 💧 Recovery & Fueling`**.
  * **Character Limit Safety**: Automatic segmentation if any block exceeds Telegram's 4,000-character limit.
* **3 Standalone Full-Resolution Charts**: Pushes high-definition charts (**ACWR Gauge**, **HR Zones Donut**, and **Pace & HR Dual-Axis Trend**) individually via Telegram `sendPhoto` for crystal-clear readability on mobile devices.
* **Clean Monospace Lap Tables**: Cleanly formatted lap splits with elevation gain and cadence.
* **LaTeX & Markdown Cleanup**: Filters raw LaTeX syntax (`$\rightarrow$`) into standard arrows (`→`) and strips exposed Markdown markers (`**bold**`, `###`, `* ` bullets) for clean plain-text readability on Telegram.

### 10. ☁️ Cloudflare Edge Two-Way Coach, Cross-Season Memory & Private Cockpit (`v4.0`)
* **Zero-Cost Edge Persistence (Workers + D1 + KV)**: [`edge_service.py`](edge_service.py) and [`cloudflare_worker/`](cloudflare_worker/src/worker.js) synchronize daily telemetry summaries, dynamic target races, subjective notes, and PB overrides; gracefully degrades when unconfigured.
* **Bidirectional Telegram Bot Commands & Natural Q&A**:
  * `YYYY-MM-DD|Race Title|Distance_km`: Add goal races directly in chat (D1 deduplication & soft-delete protection prevent `races.json` resurrection).
  * **`.gpx` File Upload**: Calculates total distance, elevation gain/loss, `EP`, and projected finish time from recent average `EPH`.
  * **`筆記 ...` / `出差 YYYY-MM-DD[~YYYY-MM-DD] ...`**: Logs subjective soreness or travel blackout dates directly into tomorrow's AI coaching prompt and live Q&A.
  * **On-Demand Commands**: `/dashboard` (`/web`), `/races`, `/delrace`, `/zones`, `/eph`, `/predict`, `/vdot`, `/pb`, `/weather` (next 6h rain forecast), `/trend`, `/run` (remote GitHub Actions dispatch), plus free-form Gemini Q&A with dynamic cross-generation failover.
* **Cross-Season AI Memory Feedback**: `/api/bootstrap` injects a 90-day D1 fitness summary (VO2Max range, avg HRV/RHR, peak weekly mileage, avg climbing EPH) back into `ai_service.py`.
* **Private Web Cockpit (`/dashboard`)**: Protected by a 5-minute single-use Telegram Magic Link + HMAC-SHA256 `HttpOnly` cookie session, featuring zero-CDN interactive SVG trend charts, race/note CRUD, and searchable historical AI briefing archives.

---

## 📂 Project Structure

```text
AI_Coach/
├── .github/
│   └── workflows/
│       ├── ci.yml               # Automated Python & Worker JS unit test CI on push / PR
│       ├── deploy_worker.yml    # Automated Cloudflare Worker validation & Wrangler deploy
│       ├── daily_task.yml       # GitHub Actions daily schedule & CI/CD environment
│       ├── test_calendar.yml    # Legacy credential-based calendar diagnostic workflow
│       └── cleanup_runs.yml     # Prunes old Actions runs (retains last 30 days & >= 10 runs)
├── docs/                        # GitHub Pages bilingual official showcase website
│   ├── assets/                  # High-resolution architecture diagram & telemetry charts
│   ├── index.html               # Traditional Chinese website (Tailwind CSS + live calculators)
│   └── en.html                  # English website (Tailwind CSS + live running lab)
├── cloudflare_worker/           # Cloudflare Workers + D1 + KV two-way coach & web cockpit
│   ├── schema.sql               # D1 SQLite schema (daily_metrics, races, runner_notes, runner_settings)
│   ├── wrangler.jsonc           # Wrangler deploy & observability configuration
│   ├── wrangler.example.jsonc   # Template for forks (placeholder D1/KV IDs)
│   ├── tests/worker.test.mjs    # Node built-in test runner suite (incl. shared VDOT/clean vectors)
│   └── src/
│       ├── worker.js            # Edge Worker router (/health, /apple-touch-icon.png, /api/ingest, /api/bootstrap, /tg/webhook)
│       ├── dashboard.js         # Private training cockpit composer (loads src/views/*)
│       ├── views/               # auth_views.js, dashboard_css.js, dashboard_script.js
│       ├── lib/                 # db.js, gemini.js (native multi-turn/6h cache), telegram.js, utils.js, icon_png.js
│       └── routes/              # dashboard_api.js (Magic Link auth, cockpit APIs & lazy metric details)
├── scripts/
│   └── legacy/
│       └── test_garmin_calendar.py # [Archived] Legacy credential-based calendar diagnostic script
├── tests/
│   ├── _test_helpers.py         # Shared bootstrap and stub setup for unit tests
│   ├── shared_vectors.json      # Shared Python & Worker formula validation vectors
│   ├── test_shared_vectors.py   # Shared vectors & previous-advice formatting tests
│   ├── test_config_and_utils.py # Config, metrics & formatting unit tests
│   ├── test_garmin_service.py   # Garmin auth, .FIT & race target unit tests
│   ├── test_services.py         # Weather, AI, notifier & chart service tests
│   └── test_main_flow.py        # Main workflow & weekly/smart-alert integration tests
├── requirements.txt             # Pinned compatible Python dependencies
├── config.py                    # Manages Secrets environment variables & runner settings
├── http_client.py               # Shared HTTP retry helper with backoff for transient errors
├── metrics_utils.py             # VDOT, decoupling %, ACWR, EP/EPH, alerts & weekly digest math
├── format_utils.py              # Telegram report, lap, recovery & AI text formatters
├── report_builder.py            # Daily report text builder, day_run_km & Edge ingest payload helper
├── utils.py                     # Backward-compatible facade re-exporting metrics & formatters
├── edge_service.py              # Cloudflare Edge Worker /api/bootstrap & /api/ingest sync client
├── weather_service.py           # Open-Meteo API historical weather ingestion module
├── chart_service.py             # Professional Matplotlib dark-themed telemetry visualization
├── notifier.py                  # Telegram Bot multi-part message & photo delivery
├── garmin_auth.py               # Garmin Personal API Key auth, token fallback & .FIT parser
├── garmin_metrics.py            # Garmin activity, HRV, sleep, VO2 Max & recovery telemetry fetchers
├── garmin_races.py              # Race target parsing (target_time), merging & sorting
├── garmin_service.py            # Backward-compatible facade re-exporting auth / metrics / races
├── ai_service.py                # Gemini AI dynamic scanner, failover & periodized coaching
├── main.py                      # Main orchestration engine (ThreadPoolExecutor parallel fetch)
├── races.json                   # Target races config file (standalone mode / initial D1 seed)
├── races.example.json           # Example target races config file
├── .gitignore                   # Git exclusion rules
├── README.md                    # Traditional Chinese documentation
└── README_EN.md                 # English documentation (this file)
```

---

## 🔑 Prerequisites & Required APIs

The system connects to 4 services. All of them can be used **100% free**:

| Service | Purpose | Registration Required? | Cost | How to Obtain |
| :--- | :--- | :---: | :---: | :--- |
| **Google Gemini API** | AI telemetry analysis, periodization & workout menus | **Yes** | Generous free tier | Apply via [Google AI Studio](https://aistudio.google.com/) |
| **Telegram Bot API** | Automated report & chart delivery to mobile app | **Yes** | Free | Create bot via Telegram [@BotFather](https://t.me/botfather) |
| **Garmin Connect** | Syncs activities, `.FIT` splits, sleep & recovery data | **Self-serve API Key** | Free | Generate Personal API Key in Garmin Connect Web settings |
| **Open-Meteo API** | Fetches historical temperature & humidity by GPS/time | **No key needed** | Free (10,000 req/day) | Direct open access via [Open-Meteo](https://open-meteo.com/) |

---

### 1. 🤖 Google Gemini API Key Guide
Gemini API powers the core reasoning engine for deep endurance analytics.

1. **Visit Google AI Studio**: Go to [Google AI Studio (https://aistudio.google.com/)](https://aistudio.google.com/).
2. **Log in**: Sign in with your personal Google account.
3. **Generate Key**:
   - Click **"Get API key"** in the top left menu.
   - Click **"Create API key"** (select an existing Google Cloud project or create a new one).
4. **Copy & Save**: Copy the string starting with `AIzaSy...`. This is your `GEMINI_API_KEY`.
5. **Documentation**:
   - [Gemini API Python Quickstart](https://ai.google.dev/gemini-api/docs/quickstart?lang=python)
   - [Google AI Studio Documentation](https://ai.google.dev/aistudio)

---

### 2. 💬 Telegram Bot Token & Chat ID Guide
Used to push scheduled reports and telemetry charts directly to your phone.

#### Step A: Create a Telegram Bot for `TG_TOKEN`
1. Open Telegram on your phone or desktop, search for the official bot manager: [`@BotFather`](https://t.me/botfather) (verified with a blue checkmark).
2. Tap **Start** or send `/start`.
3. Send `/newbot` to start the bot creation wizard.
4. Provide two names:
   - **Name**: Display name (e.g. `My AI Coach`).
   - **Username**: Unique username ending in `bot` (e.g. `my_runner_coach_bot`).
5. BotFather will reply with an **HTTP API Token** (format: `7123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ`). This is your `TG_TOKEN`.

#### Step B: Retrieve your Personal `TG_CHAT_ID`
1. **Critical Prerequisite**: Search for your newly created bot username (e.g. `@my_runner_coach_bot`) in Telegram, open the chat, and click **"Start"**. (You must initiate conversation with the bot first so it has permission to message you).
2. Search for an ID lookup bot: [`@userinfobot`](https://t.me/userinfobot) or [`@RawDataBot`](https://t.me/RawDataBot).
3. Click **Start**; the bot will immediately reply with your account info. The **`Id`** field (numeric, e.g. `123456789`) is your `TG_CHAT_ID`.
   > If delivering to a **Telegram group or channel**: Add your bot to the group as an admin. Group Chat IDs typically start with a minus sign (e.g. `-100123456789`).

---

### 3. ⌚ Garmin Connect Authentication (Official Personal API Key Recommended)
* **Option 1: Official Personal API Key (Recommended)**
  * Garmin's Personal API lets individuals generate a read-only API key directly without storing account passwords or worrying about 2FA/SSO changes.
  * **How to Generate**: Log in to **Garmin Connect Web** → **Profile & Account** → **Personal API Key** → **Create Key** (choose 30/90/180 days or up to 1 year), copy once, and save it to GitHub Secret `GARMIN_PERSONAL_API_KEY`.
  * **Expiry Reminder**: Optionally set `GARMIN_API_KEY_EXPIRES_AT` (`YYYY-MM-DD`, defaults to `2027-12-14`) to receive automatic Telegram renewal reminders starting 30 days (`GARMIN_API_KEY_REMIND_DAYS`) before expiration.
  * **Future Races**: Since Personal API does not expose calendar endpoints, maintain your goal races in [`races.json`](races.json) or the `TARGET_RACES` Secret (`YYYY-MM-DD|Title|Distance_km`).
* **Option 2: Legacy Credentials / OAuth Token Fallback (Optional)**
  * Backward-compatible with [`python-garminconnect`](https://github.com/cyberjunky/python-garminconnect) via `GARMINTOKENS` or `GARMIN_EMAIL` / `GARMIN_PWD` if `GARMIN_PERSONAL_API_KEY` is not set.

---

### 4. 🌤️ Open-Meteo Weather API
* **100% Free & Zero Key Required!**
* Integrates national weather models (ECMWF, NOAA, JMA, DWD).
* Automatically called via coordinates and timestamp, offering up to **10,000 requests per day** for free.

---

## 🚀 Quick Start & Setup

### Step 1: Fork or Clone the Repository
```bash
git clone https://github.com/your-username/AI_Coach.git
cd AI_Coach
```

### Step 2: Configure Repository Secrets

#### What are GitHub Repository Secrets?
Encrypted environment variables stored securely in your GitHub repository:
* **One-Way Encryption**: Once saved, values cannot be viewed in plain text by anyone.
* **Automatic Masking**: GitHub Actions automatically masks these values as `***` in execution logs.
* **Public Repo Safe**: Even if your repository is Public, external visitors and forks **cannot** read your Secrets.

#### 🛠️ Steps to Add Secrets:
1. Navigate to your repository page on GitHub.
2. Click **Settings** in the top navigation bar.
3. Select **Secrets and variables &rarr; Actions** in the left sidebar.
4. Click the green **"New repository secret"** button.
5. Add each secret name and value from the tables below.

---

#### Secrets Reference Table

##### A. Essential Authentication Secrets (4 Required with Personal API)
| Secret Name | Description | Example / Instructions |
| :--- | :--- | :--- |
| `GARMIN_PERSONAL_API_KEY` | Official Garmin Personal API Key (Primary) | Generated via Garmin Connect Web Account Settings (no password needed) |
| `TG_TOKEN` | Telegram Bot API Token | Token obtained from [@BotFather](https://t.me/botfather) |
| `TG_CHAT_ID` | Telegram recipient Chat ID | Numeric ID obtained from [@userinfobot](https://t.me/userinfobot) |
| `GEMINI_API_KEY` | Google Gemini API Key | Generated via [Google AI Studio](https://aistudio.google.com/) |

> *(Legacy Fallback: If `GARMIN_PERSONAL_API_KEY` is omitted, `GARMINTOKENS` or `GARMIN_EMAIL` + `GARMIN_PWD` remain supported.)*

##### B. Optional Personalization, Races & Key Reminder Parameters
> [!TIP]
> **Privacy by Design**: By injecting your name, birth year, PB, and coordinates via Secrets, your personal details **never appear in public source code**. If left unset, safe defaults are automatically applied.

| Secret Name | Description | Default | Example |
| :--- | :--- | :---: | :--- |
| `GARMIN_API_KEY_EXPIRES_AT` | Personal API Key expiry date for TG reminders | `2027-12-14` | Format `YYYY-MM-DD`; update when renewing your key |
| `GARMIN_API_KEY_REMIND_DAYS` | Days before expiry to show TG reminder | `30` | Appends a renewal reminder to daily Telegram messages |
| `TARGET_RACES` | Target races list (alternative to `races.json`) | `None` | `2027-01-10\|Kaohsiung Marathon\|42.2; ...` or JSON |
| `COACH_EDGE_URL` | Cloudflare Edge Worker URL (Optional) | `None` | e.g. `https://ai-coach-edge.<subdomain>.workers.dev` for two-way bot & cockpit |
| `COACH_INGEST_SECRET` | Cloudflare Edge shared auth secret (Optional) | `None` | Must match `COACH_INGEST_SECRET` set in Cloudflare Worker Secrets |
| `GARMINTOKENS` | Legacy Garmin OAuth Token (Optional) | `None` | Used only when `GARMIN_PERSONAL_API_KEY` is not set |
| `RUNNER_NAME` | Runner's name / nickname | `Runner` | Used in report headers and AI coaching prompts |
| `RUNNER_BIRTH_YEAR` | 4-digit birth year | `1985` | Used by AI for age and heart-rate zone estimates |
| `RUNNER_PB` | Marathon Personal Best (PB) | `3:45` | Used for VDOT derivations (e.g. `3:30` or `4:15`) |
| `ZONE2_MAX_HR` | Fallback Zone 2 HR Ceiling (bpm) | `140` | Automatically superseded by watch Z2 ceiling when available |
| `DEFAULT_LAT` | Fallback Latitude for Weather | `25.03` | Fallback for indoor/treadmill runs |
| `DEFAULT_LON` | Fallback Longitude for Weather | `121.56` | Fallback for indoor/treadmill runs |

---

### Step 3: Verify Configuration in `config.py` (Optional)
If not using GitHub Secrets for runner parameters, you can inspect or adjust defaults in [`config.py`](config.py):
```python
# --- Runner Background Parameters ---
RUNNER_NAME = os.getenv("RUNNER_NAME", "Runner")
RUNNER_BIRTH_YEAR = int(os.getenv("RUNNER_BIRTH_YEAR", "1985"))
RUNNER_PB = os.getenv("RUNNER_PB", "3:45")
ZONE2_MAX_HR = int(os.getenv("ZONE2_MAX_HR", "140"))

# --- System & Weather Parameters ---
ACTIVITIES_COUNT = int(os.getenv("ACTIVITIES_COUNT", "7"))
DEFAULT_LAT = float(os.getenv("DEFAULT_LAT", "25.03"))
DEFAULT_LON = float(os.getenv("DEFAULT_LON", "121.56"))
```

---

### Step 4: GitHub Actions Manual Test & Scheduling

#### 🛠️ Manual Test Execution:
1. Click the **"Actions"** tab in your repository.
   *(If prompted with "I understand my workflows, go ahead and enable them", click to approve)*.
2. In the left workflow list, select **"Garmin AI Coach Report"**.
3. Click the **"Run workflow"** dropdown on the right side.
4. Keep `Branch: main` selected and click the green **"Run workflow"** button.
5. Refresh the page to see the active job. Click in to inspect live logs.
6. Once completed (typically 15-30 seconds), you will receive the full telemetry report and 3 HD charts on Telegram!

#### ⏰ Customizing Daily Delivery Schedule (Cron Adjustment):
Defined in [`.github/workflows/daily_task.yml`](.github/workflows/daily_task.yml):
```yaml
on:
  schedule:
    # Default: Daily at UTC 19:23 (03:23 AM in UTC+8; off-peak minute with buffer before 04:00 AM)
    - cron: '23 19 * * *'
```
* **UTC Time Conversion Note**: GitHub Actions operates on Coordinated Universal Time (UTC).
  * To receive before **04:00 AM in UTC+8**: Set to `- cron: '23 19 * * *'` (03:23 AM local time, avoiding top-of-hour/5-min spikes).
  * To receive at **06:00 AM in UTC+8**: `06:00 - 8 hours = UTC 22:00`, set to `- cron: '0 22 * * *'`.
  * To receive at **07:00 AM in EST (UTC-5)**: `07:00 + 5 hours = UTC 12:00`, set to `- cron: '0 12 * * *'`.
* 📖 **Helpful Resources**:
  - [Crontab.guru - Visual Cron Schedule Expression Editor](https://crontab.guru/)
  - [GitHub Actions Quickstart Guide](https://docs.github.com/en/actions/writing-workflows/quickstart)

---

### 🌐 Enable GitHub Pages Project Website

This repository includes a standalone, mobile-responsive showcase website in the `docs/` folder (**supporting instant switching between Traditional Chinese and English**, with live VDOT and Aerobic Decoupling calculators):

1. Go to your GitHub repository and click **"Settings"**.
2. Select **"Pages"** in the left sidebar.
3. Under **Build and deployment**:
   - Set **Source** to `Deploy from a branch`.
   - Set **Branch** to `main`, and folder to **`/docs`**.
4. Click **"Save"**.
5. Within 30-60 seconds, your site will be live at `https://<your-username>.github.io/AI_Coach/en.html`!

---

## ⭐ Support & Community (Star History)

If you find this project helpful for your marathon training, race preparation, or sports science development, please consider giving it a **Star ⭐️**!  
Your encouragement keeps this open-source project actively maintained and evolving.

[![Star History Chart](https://api.star-history.com/svg?repos=flin1009/AI_Coach&type=Date)](https://star-history.com/#flin1009/AI_Coach&Date)

---

## 🏷️ Keywords & Search Topics

`#Garmin` `#GarminPersonalAPI` `#GarminConnect` `#Marathon` `#MarathonTraining` `#Running` `#VDOT` `#JackDaniels` `#ACWR` `#AerobicDecoupling` `#SportsScience` `#GoogleGemini` `#Gemini4Hydrogen` `#TelegramBot` `#OpenMeteo` `#GitHubActions` `#Python` `#Endurance` `#RunningCalculator` `#WorkoutPrescription` `#Automation`

---

## ⚠️ Disclaimer

* This project is an unofficial open-source tool developed for endurance sports enthusiasts. AI-generated analyses and training prescriptions are for informational and educational purposes only.
* If you experience chest pain, joint strain, or severe fatigue during training, stop immediately and consult a medical physician or certified running coach.

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).

