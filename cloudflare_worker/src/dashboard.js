/**
 * Private Dashboard HTML/CSS/JS views for AI_Coach Edge Worker.
 * Zero external CDN dependencies; renders responsive dark-mode cockpit + SVG telemetry charts.
 */

export function renderAuthGateHtml(message = "請在 Telegram Bot 輸入 /dashboard 取得一次性安全登入連結。") {
  return `<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI_Coach 私人戰情室 | 驗證存取</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif; background: #0b1120; color: #e2e8f0; display: grid; place-items: center; min-height: 100vh; padding: 20px; }
    .card { max-width: 440px; width: 100%; background: #111827; border: 1px solid #1f2937; border-radius: 16px; padding: 28px; box-shadow: 0 20px 50px rgba(0,0,0,.45); text-align: center; }
    h1 { font-size: 1.25rem; margin: 0 0 12px; color: #f8fafc; }
    p { font-size: 0.95rem; line-height: 1.65; color: #94a3b8; margin: 0; }
    code { background: #1e293b; color: #38bdf8; padding: 2px 8px; border-radius: 6px; font-size: 0.9rem; }
  </style>
</head>
<body>
  <div class="card">
    <h1>🔒 AI_Coach 私人訓練戰情室</h1>
    <p>${escapeHtml(message)}</p>
  </div>
</body>
</html>`;
}

export function renderMagicLoginPostHtml(token) {
  return `<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>正在登入 AI_Coach 戰情室...</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif; background: #0b1120; color: #e2e8f0; display: grid; place-items: center; min-height: 100vh; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 16px; padding: 28px 32px; text-align: center; }
    button { margin-top: 14px; background: #0284c7; color: #fff; border: none; padding: 10px 20px; border-radius: 10px; font-size: 0.95rem; cursor: pointer; font-weight: 600; }
  </style>
</head>
<body>
  <div class="card">
    <div>🔓 正在驗證一次性登入憑證...</div>
    <form id="loginForm" method="POST" action="/dashboard/auth">
      <input type="hidden" name="token" value="${escapeHtml(token)}" />
      <button type="submit">進入私人戰情室</button>
    </form>
  </div>
  <script>document.getElementById("loginForm").submit();</script>
</body>
</html>`;
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function renderDashboardHtml() {
  return `<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" content="#0b1120" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <link rel="manifest" href="/manifest.json" />
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
  <link rel="icon" href="/icon.svg" type="image/svg+xml" />
  <title>AI_Coach 私人訓練戰情室</title>
  <style>
    :root {
      --bg: #0b1120; --surface: #111827; --surface-2: #1e293b; --border: #243044;
      --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --green: #22c55e;
      --amber: #f59e0b; --red: #ef4444; --purple: #a855f7;
    }
    * { box-sizing: border-box; }
    html { font-size: 16px; -webkit-text-size-adjust: 100%; }
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }
    .wrap { max-width: 1220px; margin: 0 auto; padding: 20px 16px 48px; }
    header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--border); }
    .brand h1 { margin: 0; font-size: 1.35rem; letter-spacing: -0.01em; }
    .brand small { color: var(--muted); font-size: 0.86rem; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    select, input, button { font-family: inherit; font-size: 0.9rem; border-radius: 10px; border: 1px solid var(--border); background: var(--surface); color: var(--text); padding: 8px 12px; }
    button { cursor: pointer; font-weight: 600; transition: opacity .15s, border-color .15s; }
    button:hover { border-color: var(--accent); }
    button.primary { background: #0284c7; border-color: #0284c7; color: #fff; }
    button.danger { background: transparent; color: #fca5a5; border-color: #7f1d1d; padding: 5px 10px; font-size: 0.8rem; }
    .grid-kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 12px; margin-bottom: 18px; }
    .kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 14px 16px; }
    .kpi .label { font-size: 0.8rem; color: var(--muted); margin-bottom: 4px; }
    .kpi .val { font-size: 1.4rem; font-weight: 700; }
    .kpi .sub { font-size: 0.78rem; color: var(--muted); margin-top: 2px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 16px; margin-bottom: 18px; }
    .panel { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px; margin-bottom: 18px; }
    .panel h2 { margin: 0 0 12px; font-size: 1.04rem; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
    .chart-box { position: relative; width: 100%; min-height: 180px; }
    svg.chart { width: 100%; aspect-ratio: 540 / 210; height: auto; max-height: 240px; overflow: visible; display: block; }
    .legend { display: flex; gap: 8px; font-size: 0.8rem; color: var(--muted); margin-bottom: 6px; flex-wrap: wrap; }
    .legend-btn { display: inline-flex; align-items: center; gap: 4px; background: #0f172a; border: 1px solid var(--border); color: var(--text); border-radius: 999px; padding: 4px 10px; font-size: 0.78rem; cursor: pointer; font-weight: 500; user-select: none; }
    .legend-btn.off { opacity: 0.42; text-decoration: line-through; }
    .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 2px; }
    .list { display: flex; flex-direction: column; gap: 10px; }
    .item { background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 11px 13px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; }
    .item-main { flex: 1 1 240px; min-width: 0; }
    .item-actions { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; flex-shrink: 0; }
    .item-title { font-weight: 600; font-size: 0.96rem; overflow-wrap: anywhere; }
    .item-meta { font-size: 0.84rem; color: var(--muted); margin-top: 3px; overflow-wrap: anywhere; }
    button.ghost { background: transparent; color: var(--accent); border-color: #1e3a5f; padding: 5px 10px; font-size: 0.8rem; }
    button.btn-sm { padding: 5px 10px; font-size: 0.8rem; }
    .qa-box { display: flex; flex-direction: column; gap: 10px; max-height: 440px; overflow-y: auto; margin-bottom: 10px; padding-right: 4px; }
    .qa-msg { border-radius: 10px; padding: 10px 13px; font-size: 0.92rem; white-space: pre-wrap; line-height: 1.55; }
    .qa-q { background: #1e293b; border: 1px solid #334155; align-self: flex-end; max-width: 92%; color: #e2e8f0; }
    .qa-a { background: #0f172a; border: 1px solid #1e3a5f; align-self: flex-start; max-width: 96%; color: #cbd5e1; }
    .vdot-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
    .vdot-pill { background: #0f172a; border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; font-size: 0.82rem; }
    .vdot-pill b { color: var(--accent); }
    .modal-backdrop { position: fixed; inset: 0; background: rgba(2, 6, 23, 0.78); backdrop-filter: blur(4px); display: none; align-items: center; justify-content: center; padding: 16px; z-index: 80; }
    .modal-backdrop.open { display: flex; }
    .modal-card { width: 100%; max-width: 680px; max-height: 88vh; overflow-y: auto; background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 20px; box-shadow: 0 24px 60px rgba(0,0,0,.6); }
    .modal-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
    .modal-head h3 { margin: 0; font-size: 1.08rem; }
    tr.clickable { cursor: pointer; transition: background .12s; }
    tr.clickable:hover { background: rgba(56, 189, 248, 0.07); }
    .badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; background: #1e293b; color: var(--accent); border: 1px solid var(--border); }
    .badge.ok { color: #86efac; border-color: #166534; }
    .badge.warn { color: #fde68a; border-color: #92400e; }
    .badge.hot { color: #fca5a5; border-color: #991b1b; }
    form.inline { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }
    pre.advice { white-space: pre-wrap; font-family: inherit; font-size: 0.92rem; line-height: 1.6; color: #cbd5e1; margin: 0; background: #0f172a; padding: 13px; border-radius: 10px; border: 1px solid var(--border); }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { color: var(--muted); font-weight: 600; white-space: nowrap; }
    .tooltip { position: fixed; pointer-events: none; background: rgba(15, 23, 42, 0.96); border: 1px solid var(--accent); color: var(--text); padding: 6px 10px; border-radius: 8px; font-size: 0.82rem; z-index: 50; display: none; white-space: pre-line; box-shadow: 0 8px 24px rgba(0,0,0,.45); }
    #statusBar { font-size: 0.86rem; color: var(--accent); margin-bottom: 10px; min-height: 20px; }
    @media (max-width: 640px) {
      html { font-size: 17.5px; }
      .wrap { padding: 14px 12px 42px; }
      .panel { padding: 14px; }
      .grid-kpi { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
      .grid-2 { grid-template-columns: 1fr; }
      select, input, button { font-size: 1rem; padding: 9px 12px; }
      .item { flex-direction: column; align-items: stretch; gap: 8px; }
      .item-main { flex: none; width: 100%; }
      .item-actions { width: 100%; justify-content: flex-start; }
      .item-actions button { padding: 6px 11px; font-size: 0.88rem; }
      .qa-box { max-height: none; overflow-y: visible; padding-right: 0; }
      .qa-msg, pre.advice { font-size: 0.95rem; line-height: 1.62; }
      .kpi .label, .kpi .sub, .vdot-pill, .badge, .legend, .legend-btn { font-size: 0.84rem; }
      #archiveSearch { width: 100% !important; }
      #archiveTable thead { display: none; }
      #archiveTable tr { display: block; background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; margin-bottom: 10px; }
      #archiveTable td { display: flex; justify-content: space-between; gap: 12px; border: none; padding: 4px 0; text-align: right; max-width: 100% !important; font-size: 0.92rem; }
      #archiveTable td::before { content: attr(data-label); color: var(--muted); font-weight: 600; text-align: left; flex-shrink: 0; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="brand">
        <h1>🏃 AI_Coach 私人訓練戰情室</h1>
        <small id="lastSync">載入雲端數據中...</small>
      </div>
      <div class="toolbar">
        <select id="daysSelect" aria-label="歷史天數">
          <option value="30">近 30 天</option>
          <option value="90" selected>近 90 天</option>
          <option value="180">近 180 天</option>
          <option value="365">近 1 年</option>
        </select>
        <button id="refreshBtn" type="button">🔄 重新整理</button>
        <button id="exportCsvBtn" type="button">⬇️ 匯出 CSV</button>
        <button id="runActionBtn" class="primary" type="button">🚀 重算今日報表</button>
        <button id="logoutBtn" type="button">登出</button>
      </div>
    </header>

    <div id="statusBar"></div>

    <section class="grid-kpi" id="kpiGrid"></section>

    <section class="grid-2">
      <div class="panel">
        <h2><span>💓 有氧能力與生理恢復</span><span class="badge" id="vo2RangeBadge">-</span></h2>
        <div class="legend" id="physioLegend"></div>
        <div class="chart-box" id="physioChart"></div>
      </div>

      <div class="panel">
        <h2><span>📈 ACWR 負荷比與週跑量</span><span class="badge" id="acwrBadge">-</span></h2>
        <div class="legend" id="loadLegend"></div>
        <div class="chart-box" id="loadChart"></div>
      </div>
    </section>

    <section class="grid-2">
      <div class="panel">
        <h2><span>🛌 睡眠品質、身體電量與壓力</span><span class="badge" id="sleepBadge">-</span></h2>
        <div class="legend" id="sleepLegend"></div>
        <div class="chart-box" id="sleepChart"></div>
      </div>

      <div class="panel">
        <h2><span>⛰️ 越野／爬坡效率 (EP &amp; EPH)</span><span class="badge" id="ephBadge">-</span></h2>
        <div class="legend" id="ephLegend"></div>
        <div class="chart-box" id="ephChart"></div>
      </div>
    </section>

    <section class="panel">
      <h2><span>📊 近 12 週跑量趨勢（含 &gt;10% 增幅警戒）</span><span class="badge" id="weeklyWarnBadge">-</span></h2>
      <div class="chart-box" id="weeklyBarChart"></div>
    </section>

    <section class="grid-2">
      <div class="panel">
        <h2><span>💬 向 AI 教練即時提問</span><button type="button" id="askClearBtn" class="ghost">清除記憶</button></h2>
        <div class="qa-box" id="qaHistory">
          <div class="qa-msg qa-a">👋 我已載入最新訓練遙測、雲端賽事與近期筆記，支援連續追問（保留近期對話脈絡）！</div>
        </div>
        <form class="inline" id="askForm" style="grid-template-columns: 1fr auto; margin-top: 6px;">
          <input type="text" id="askInput" placeholder="例如：明天間歇該跑幾趟？或 159甲百K前一個月怎麼減量？" maxlength="800" required />
          <button type="submit" id="askSendBtn" class="primary">送出提問</button>
        </form>
      </div>

      <div class="panel">
        <h2><span>⚙️ 全馬 PB 與 VDOT 靶心配速</span><span class="badge" id="vdotBadge">-</span></h2>
        <form class="inline" id="pbForm" style="margin-top: 0; padding-top: 0; border-top: none; grid-template-columns: 1fr auto;">
          <input type="text" id="pbInput" placeholder="H:MM 或 H:MM:SS（例如 3:45）" required />
          <button type="submit" class="primary">更新雲端 PB</button>
        </form>
        <div class="vdot-pills" id="vdotPills"></div>
        <h2 style="margin-top: 16px;"><span>🤖 最新 AI 教練指令與手錶區間</span><span class="badge" id="ctxDateBadge">-</span></h2>
        <pre class="advice" id="latestAdviceBox">尚無快取上下文。</pre>
      </div>
    </section>

    <section class="grid-2">
      <div class="panel">
        <h2><span>🏆 目標賽事行事曆</span><span class="badge" id="racesCountBadge">0 場</span></h2>
        <div class="list" id="racesList"></div>
        <form class="inline" id="raceForm">
          <input type="hidden" name="orig_race_date" value="" />
          <input type="hidden" name="orig_title" value="" />
          <input type="date" name="race_date" required />
          <input type="text" name="title" placeholder="賽事名稱" required />
          <input type="number" name="distance_km" step="0.1" min="0.1" placeholder="距離 (km)" />
          <input type="number" name="elevation_gain_m" step="1" min="0" placeholder="爬升 (m，選填)" />
          <input type="text" name="target_time" placeholder="目標成績 (如 3:30:00，選填)" />
          <button type="submit" class="primary" id="raceSubmitBtn">新增／更新賽事</button>
          <button type="button" id="raceCancelEditBtn" style="display:none;">取消編輯</button>
        </form>
      </div>

      <div class="panel">
        <h2><span>📝 跑者主觀筆記與出差鎖休</span><span class="badge" id="notesCountBadge">0 筆</span></h2>
        <div class="list" id="notesList"></div>
        <form class="inline" id="noteForm">
          <input type="hidden" name="id" value="" />
          <select name="note_type">
            <option value="note">體感筆記</option>
            <option value="blackout">行程／鎖休</option>
          </select>
          <input type="date" name="note_date" required />
          <input type="date" name="until_date" title="結束日（選填）" />
          <input type="text" name="content" placeholder="例如：左小腿微痠 或 出差無法跑" required />
          <button type="submit" class="primary" id="noteSubmitBtn">儲存筆記</button>
          <button type="button" id="noteCancelEditBtn" style="display:none;">取消編輯</button>
        </form>
      </div>
    </section>

    <section class="panel">
      <h2>
        <span>🗄️ 歷史每日 AI 日報歸檔（點擊列可展開全文）</span>
        <input type="search" id="archiveSearch" placeholder="搜尋活動名稱或建議關鍵字..." style="width: 240px; max-width: 100%;" />
      </h2>
      <div class="table-wrap">
        <table id="archiveTable">
          <thead>
            <tr>
              <th>日期</th>
              <th>主活動 / 距離</th>
              <th>生理恢復</th>
              <th>ACWR / 7d km</th>
              <th>AI 建議摘要</th>
            </tr>
          </thead>
          <tbody id="archiveBody"></tbody>
        </table>
      </div>
    </section>
  </div>
  <div class="tooltip" id="tooltip"></div>
  <div class="modal-backdrop" id="detailModal" role="dialog" aria-modal="true">
    <div class="modal-card">
      <div class="modal-head">
        <h3 id="modalTitle">詳細紀錄</h3>
        <button type="button" id="modalCloseBtn">關閉</button>
      </div>
      <div id="modalMeta" style="font-size:0.82rem;color:#94a3b8;margin-bottom:12px;"></div>
      <pre class="advice" id="modalBody" style="max-height:70vh;overflow-y:auto;"></pre>
    </div>
  </div>

  <script>
    const state = { data: null, hiddenSeries: {}, qa: [] };
    const $ = (id) => document.getElementById(id);
    const tip = $("tooltip");

    function setStatus(msg, isErr = false) {
      const el = $("statusBar");
      el.style.color = isErr ? "#fca5a5" : "#38bdf8";
      el.textContent = msg || "";
    }

    function esc(s) {
      return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    function fmtNum(v, digits = 1, suffix = "") {
      return v == null || Number.isNaN(Number(v)) ? "-" : Number(v).toFixed(digits) + suffix;
    }

    async function apiFetch(path, opts = {}) {
      const resp = await fetch(path, {
        ...opts,
        headers: { "content-type": "application/json", ...(opts.headers || {}) },
      });
      if (resp.status === 401 || resp.status === 403) {
        location.reload();
        throw new Error("未授權或工作階段已過期");
      }
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || data.ok === false) {
        throw new Error(data.error || ("HTTP " + resp.status));
      }
      return data;
    }

    function drawMultiLineSvg(containerId, rows, series, opts = {}) {
      const el = $(containerId);
      const activeSeries = series.filter((s) => !(state.hiddenSeries[containerId] && state.hiddenSeries[containerId][s.key]));
      if (activeSeries.length === 0) {
        el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:64px 0;text-align:center;">已隱藏全部曲線，請點擊上方圖例重新顯示</div>';
        return;
      }
      const validRows = rows.filter((r) => activeSeries.some((s) => r[s.key] != null));
      if (validRows.length === 0) {
        el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:64px 0;text-align:center;">尚無足夠時間序列資料</div>';
        return;
      }
      const W = 540, H = 210, padL = 40, padR = 40, padT = 16, padB = 26;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const xAt = (idx) => validRows.length === 1 ? padL + plotW / 2 : padL + (idx / (validRows.length - 1)) * plotW;

      let bandSvg = "";
      let refSvg = "";
      let pathsSvg = "";
      let dotsSvg = "";
      let yLabelMin = "", yLabelMax = "", yLabelColor = "#94a3b8";
      let y2LabelMin = "", y2LabelMax = "", y2LabelColor = "#94a3b8";

      let axisSlot = 0;
      activeSeries.forEach((s) => {
        const vals = validRows.map((r) => r[s.key]).filter((v) => v != null).map(Number);
        if (vals.length === 0) return;
        let minV = s.min != null ? s.min : Math.min(...vals);
        let maxV = s.max != null ? s.max : Math.max(...vals);
        if (maxV - minV < 0.001) { minV -= 1; maxV += 1; }
        else { const pad = (maxV - minV) * 0.12; if (s.min == null) minV -= pad; if (s.max == null) maxV += pad; }
        const yAt = (v) => padT + plotH - ((Number(v) - minV) / (maxV - minV)) * plotH;

        if (axisSlot === 0) {
          yLabelMax = Number(maxV).toFixed(s.decimals ?? 1);
          yLabelMin = Number(minV).toFixed(s.decimals ?? 1);
          yLabelColor = s.color;
          if (opts.sweetBand && s.key === "acwr") {
            const yTop = Math.max(padT, yAt(opts.sweetBand[1]));
            const yBot = Math.min(padT + plotH, yAt(opts.sweetBand[0]));
            if (yBot > yTop) {
              bandSvg = '<rect x="' + padL + '" y="' + yTop.toFixed(1) + '" width="' + plotW + '" height="' + (yBot - yTop).toFixed(1) + '" fill="rgba(34,197,94,0.12)" rx="3"/>';
            }
          }
        } else if (axisSlot === 1) {
          y2LabelMax = Number(maxV).toFixed(s.decimals ?? 1);
          y2LabelMin = Number(minV).toFixed(s.decimals ?? 1);
          y2LabelColor = s.color;
        }
        axisSlot += 1;
        if (opts.refLine && opts.refLine.key === s.key && opts.refLine.value != null) {
          const ry = yAt(opts.refLine.value);
          if (ry >= padT && ry <= padT + plotH) {
            refSvg = '<line x1="' + padL + '" y1="' + ry.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + ry.toFixed(1) + '" stroke="' + s.color + '" stroke-width="1" stroke-dasharray="4,4" opacity="0.6"/>';
          }
        }

        let d = "";
        validRows.forEach((r, idx) => {
          const val = r[s.key];
          if (val == null) return;
          const x = xAt(idx).toFixed(1);
          const y = yAt(val).toFixed(1);
          d += (d === "" ? "M" : "L") + x + "," + y;
          const tipText = r.date + "\\n" + s.label + ": " + Number(val).toFixed(s.decimals ?? 1) + (s.unit || "");
          dotsSvg += '<circle cx="' + x + '" cy="' + y + '" r="4.2" fill="' + s.color + '" stroke="#0b1120" stroke-width="1.3" pointer-events="none"/>';
          dotsSvg += '<circle cx="' + x + '" cy="' + y + '" r="13" fill="transparent" style="cursor:pointer" data-tip="' + esc(tipText) + '"/>';
        });
        if (d) pathsSvg += '<path d="' + d + '" fill="none" stroke="' + s.color + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>';
      });

      const firstDate = validRows[0].date.slice(5);
      const lastDate = validRows[validRows.length - 1].date.slice(5);
      const rightAxisSvg = y2LabelMax
        ? '<line x1="' + (W - padR) + '" y1="' + padT + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1" stroke-dasharray="2,3"/>' +
          '<text x="' + (W - 4) + '" y="' + (padT + 8) + '" text-anchor="end" fill="' + y2LabelColor + '" font-size="10">' + esc(y2LabelMax) + '</text>' +
          '<text x="' + (W - 4) + '" y="' + (padT + plotH) + '" text-anchor="end" fill="' + y2LabelColor + '" font-size="10">' + esc(y2LabelMin) + '</text>'
        : "";
      el.innerHTML =
        '<svg class="chart" viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="xMidYMid meet">' +
        bandSvg + refSvg +
        '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
        '<line x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
        '<text x="' + (padL - 4) + '" y="' + (padT + 8) + '" text-anchor="end" fill="' + yLabelColor + '" font-size="10">' + esc(yLabelMax) + '</text>' +
        '<text x="' + (padL - 4) + '" y="' + (padT + plotH) + '" text-anchor="end" fill="' + yLabelColor + '" font-size="10">' + esc(yLabelMin) + '</text>' +
        rightAxisSvg +
        '<text x="' + padL + '" y="' + (H - 6) + '" fill="#64748b" font-size="10">' + esc(firstDate) + '</text>' +
        '<text x="' + (W - padR) + '" y="' + (H - 6) + '" text-anchor="end" fill="#64748b" font-size="10">' + esc(lastDate) + '</text>' +
        pathsSvg + dotsSvg + '</svg>';

      const showDotTip = (c, ev) => {
        const rect = c.getBoundingClientRect();
        const cx = (ev && typeof ev.clientX === "number" && ev.clientX > 0) ? ev.clientX : rect.left + rect.width / 2;
        const cy = (ev && typeof ev.clientY === "number" && ev.clientY > 0) ? ev.clientY : rect.top;
        tip.textContent = c.getAttribute("data-tip");
        tip.style.display = "block";
        tip.style.left = Math.max(8, Math.min(window.innerWidth - 190, cx + 10)) + "px";
        tip.style.top = Math.max(10, cy - 42) + "px";
      };
      if (!window.__aiCoachTipBound) {
        window.__aiCoachTipBound = true;
        document.addEventListener("click", () => { tip.style.display = "none"; });
      }
      el.querySelectorAll("[data-tip]").forEach((c) => {
        c.addEventListener("mouseenter", (ev) => showDotTip(c, ev));
        c.addEventListener("mouseleave", () => { tip.style.display = "none"; });
        c.addEventListener("click", (ev) => { ev.stopPropagation(); showDotTip(c, ev); });
      });
    }

    function bindChartTips(el) {
      const showTip = (c, ev) => {
        const rect = c.getBoundingClientRect();
        const cx = (ev && typeof ev.clientX === "number" && ev.clientX > 0) ? ev.clientX : rect.left + rect.width / 2;
        const cy = (ev && typeof ev.clientY === "number" && ev.clientY > 0) ? ev.clientY : rect.top;
        tip.textContent = c.getAttribute("data-tip");
        tip.style.display = "block";
        tip.style.left = Math.max(8, Math.min(window.innerWidth - 200, cx + 10)) + "px";
        tip.style.top = Math.max(10, cy - 46) + "px";
      };
      if (!window.__aiCoachTipBound) {
        window.__aiCoachTipBound = true;
        document.addEventListener("click", () => { tip.style.display = "none"; });
      }
      el.querySelectorAll("[data-tip]").forEach((c) => {
        c.addEventListener("mouseenter", (ev) => showTip(c, ev));
        c.addEventListener("mouseleave", () => { tip.style.display = "none"; });
        c.addEventListener("click", (ev) => { ev.stopPropagation(); showTip(c, ev); });
      });
    }

    function renderWeeklyBarChart(rows) {
      const el = $("weeklyBarChart");
      const badge = $("weeklyWarnBadge");
      if (!Array.isArray(rows) || rows.length === 0) {
        el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:48px 0;text-align:center;">尚無足夠週跑量資料</div>';
        badge.textContent = "-";
        badge.className = "badge";
        return;
      }
      // Group metrics into Mon..Sun weeks using Monday snapshot's exact run_km_7d (covering prior Mon..Sun) or fallback sum of primary_dist_km
      const weeksMap = new Map();
      const sorted = rows.slice().sort((a, b) => String(a.date).localeCompare(String(b.date)));
      for (const r of sorted) {
        if (!r.date) continue;
        const dt = new Date(r.date + "T00:00:00Z");
        const day = dt.getUTCDay(); // 0=Sun, 1=Mon
        if (day === 1 && r.run_km_7d != null) {
          const sun = new Date(dt.getTime() - 86400000);
          const key = sun.toISOString().slice(0, 10);
          weeksMap.set(key, { weekEnd: key, km: Number(r.run_km_7d), exact: true });
        }
        const offsetToSun = day === 0 ? 0 : 7 - day;
        const sunDate = new Date(dt.getTime() + offsetToSun * 86400000).toISOString().slice(0, 10);
        const cur = weeksMap.get(sunDate);
        if (!cur || !cur.exact) {
          const prevKm = cur ? cur.km : 0;
          weeksMap.set(sunDate, { weekEnd: sunDate, km: prevKm + Number(r.primary_dist_km || 0), exact: false });
        }
      }
      const weeks = [...weeksMap.values()].sort((a, b) => a.weekEnd.localeCompare(b.weekEnd)).slice(-12);
      if (weeks.length === 0) {
        el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:48px 0;text-align:center;">尚無足夠週跑量資料</div>';
        badge.textContent = "-";
        badge.className = "badge";
        return;
      }
      const maxKm = Math.max(10, ...weeks.map((w) => w.km)) * 1.15;
      const W = 720, H = 200, padL = 42, padR = 16, padT = 22, padB = 28;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const step = plotW / weeks.length;
      const barW = Math.min(36, step * 0.62);
      let barsSvg = "";
      let lastWow = null;
      weeks.forEach((w, i) => {
        const prev = i > 0 ? weeks[i - 1] : null;
        const wow = prev && prev.km > 0 ? ((w.km - prev.km) / prev.km) * 100 : null;
        if (wow != null) lastWow = wow;
        const isWarn = wow != null && wow > 10;
        const barColor = isWarn ? "#f59e0b" : "#38bdf8";
        const bh = Math.max(2, (w.km / maxKm) * plotH);
        const x = padL + i * step + (step - barW) / 2;
        const y = padT + plotH - bh;
        const tipMsg = "週止 " + w.weekEnd + "\\n跑量: " + w.km.toFixed(1) + " km" + (wow != null ? "\\n較前週: " + (wow >= 0 ? "+" : "") + wow.toFixed(0) + "%" + (isWarn ? " ⚠️ >10%" : "") : "");
        barsSvg += '<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + bh.toFixed(1) + '" rx="4" fill="' + barColor + '" opacity="0.88"/>';
        barsSvg += '<text x="' + (x + barW / 2).toFixed(1) + '" y="' + (y - 5).toFixed(1) + '" text-anchor="middle" fill="' + (isWarn ? "#fde68a" : "#cbd5e1") + '" font-size="10">' + w.km.toFixed(0) + (isWarn ? "⚠" : "") + '</text>';
        barsSvg += '<text x="' + (x + barW / 2).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" fill="#64748b" font-size="10">' + esc(w.weekEnd.slice(5)) + '</text>';
        barsSvg += '<rect x="' + (padL + i * step).toFixed(1) + '" y="' + padT + '" width="' + step.toFixed(1) + '" height="' + plotH + '" fill="transparent" style="cursor:pointer" data-tip="' + esc(tipMsg) + '"/>';
      });
      const latestW = weeks[weeks.length - 1];
      if (lastWow != null) {
        badge.textContent = "最新 " + latestW.km.toFixed(1) + "km (" + (lastWow >= 0 ? "+" : "") + lastWow.toFixed(0) + "%)";
        badge.className = "badge " + (lastWow > 10 ? "hot" : "ok");
      } else {
        badge.textContent = "最新 " + latestW.km.toFixed(1) + "km";
        badge.className = "badge";
      }
      el.innerHTML =
        '<svg class="chart" viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="xMidYMid meet">' +
        '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
        '<line x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
        '<text x="' + (padL - 5) + '" y="' + (padT + 8) + '" text-anchor="end" fill="#94a3b8" font-size="10">' + maxKm.toFixed(0) + '</text>' +
        '<text x="' + (padL - 5) + '" y="' + (padT + plotH) + '" text-anchor="end" fill="#94a3b8" font-size="10">0</text>' +
        barsSvg + '</svg>';
      bindChartTips(el);
    }

    function renderChartPanel(containerId, legendId, rows, series, opts = {}) {
      const legEl = $(legendId);
      const hiddenMap = state.hiddenSeries[containerId] || {};
      legEl.innerHTML = series.map((s) => {
        const isOff = Boolean(hiddenMap[s.key]);
        return '<button type="button" class="legend-btn' + (isOff ? ' off' : '') + '" data-series="' + esc(s.key) + '"><i class="dot" style="background:' + s.color + '"></i>' + esc(s.legendLabel || s.label) + '</button>';
      }).join("");
      legEl.querySelectorAll("button[data-series]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const key = btn.getAttribute("data-series");
          if (!state.hiddenSeries[containerId]) state.hiddenSeries[containerId] = {};
          state.hiddenSeries[containerId][key] = !state.hiddenSeries[containerId][key];
          renderChartPanel(containerId, legendId, rows, series, opts);
        });
      });
      drawMultiLineSvg(containerId, rows, series, opts);
    }

    function calcVdotClient(pbStr) {
      const clean = String(pbStr || "").trim();
      if (!/^\\d{1,2}:[0-5]\\d(?::[0-5]\\d)?$/.test(clean)) return null;
      const p = clean.split(":").map(Number);
      const min = p.length === 2 ? p[0] * 60 + p[1] : p[0] * 60 + p[1] + p[2] / 60;
      if (min < 60) return null;
      const v = 42195 / min;
      const vo2 = -4.6 + 0.182258 * v + 0.000104 * v * v;
      const pct = 0.8 + 0.1894393 * Math.exp(-0.012778 * min) + 0.2989558 * Math.exp(-0.1932605 * min);
      const vdot = vo2 / pct;
      const pace = (f) => {
        const tv = vdot * f, disc = 0.182258 ** 2 - 4 * 0.000104 * (-4.6 - tv);
        if (disc < 0) return "-";
        const spd = (-0.182258 + Math.sqrt(disc)) / (2 * 0.000104);
        const sec = Math.round((1000 / spd) * 60);
        return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0");
      };
      return { vdot: vdot.toFixed(1), e: pace(0.74) + "~" + pace(0.65), m: pace(0.8), t: pace(0.88), i: pace(0.98), r: pace(1.08) };
    }

    function renderVdotPreview(pbStr) {
      const v = calcVdotClient(pbStr);
      if (!v) {
        $("vdotBadge").textContent = "未設定";
        $("vdotPills").innerHTML = '<div class="item-meta">輸入有效全馬 PB（如 3:45）即時預覽靶心配速</div>';
        return;
      }
      $("vdotBadge").textContent = "VDOT " + v.vdot;
      $("vdotPills").innerHTML = [
        ["E 輕鬆", v.e], ["M 馬拉松", v.m], ["T 閾值", v.t], ["I 間歇", v.i], ["R 衝刺", v.r],
      ].map(([k, val]) => '<div class="vdot-pill">' + k + ' <b>' + val + '</b></div>').join("");
    }

    function openModal(title, meta, body) {
      $("modalTitle").textContent = title || "詳細資訊";
      $("modalMeta").textContent = meta || "";
      $("modalBody").textContent = body || "";
      $("detailModal").classList.add("open");
    }

    function renderAll() {
      const d = state.data;
      if (!d) return;
      const metrics = d.metrics || [];
      const latest = metrics[metrics.length - 1] || {};
      const hist = d.history_summary || {};
      const pb = (d.overrides && d.overrides.runner_pb) || "3:45";
      const pbRaw = d.overrides && d.overrides.runner_pb;
      $("pbInput").value = pbRaw || "";
      renderVdotPreview(pbRaw || "3:45");

      $("lastSync").textContent = "雲端累計 " + (hist.days_recorded || metrics.length) + " 天紀錄 | 最新日報：" + (latest.date || "尚未同步");
      $("kpiGrid").innerHTML = [
        { label: "VO2Max", val: fmtNum(latest.vo2max, 1), sub: hist.min_vo2max_90d != null ? "90d " + fmtNum(hist.min_vo2max_90d, 1) + "~" + fmtNum(hist.peak_vo2max_90d, 1) : "等待更多紀錄" },
        { label: "體能年齡", val: fmtNum(latest.fitness_age, 1, "歲"), sub: "長期指標" },
        { label: "HRV / RHR", val: (latest.hrv ?? "-") + " / " + (latest.rhr ?? "-"), sub: latest.hrv_status || "均衡監測" },
        { label: "睡眠 / 起床電量", val: (latest.sleep_score ?? "-") + " / " + (latest.body_battery_wake != null ? latest.body_battery_wake + "%" : "-"), sub: latest.sleep_hours != null ? latest.sleep_hours + "h · 壓力 " + (latest.stress_avg ?? "-") : "無睡眠時數" },
        { label: "ACWR 負荷比", val: fmtNum(latest.acwr, 2), sub: "近7日 " + fmtNum(latest.run_km_7d, 1, "km") },
        { label: "目前基準 PB", val: esc(pbRaw || "預設環境"), sub: d.eph_avg ? "山路均 " + fmtNum(d.eph_avg, 1, " EPH") : "尚未累積山路" },
      ].map((k) => '<div class="kpi"><div class="label">' + k.label + '</div><div class="val">' + k.val + '</div><div class="sub">' + k.sub + '</div></div>').join("");

      const acwrRaw = latest.acwr;
      const acwr = acwrRaw != null ? Number(acwrRaw) : NaN;
      const acwrBadge = $("acwrBadge");
      if (Number.isFinite(acwr)) {
        acwrBadge.textContent = acwr >= 0.8 && acwr <= 1.3 ? "甜點區 " + acwr.toFixed(2) : acwr > 1.3 ? "高負荷 " + acwr.toFixed(2) : "減量 " + acwr.toFixed(2);
        acwrBadge.className = "badge " + (acwr > 1.3 ? "hot" : acwr >= 0.8 ? "ok" : "warn");
      } else {
        acwrBadge.textContent = "-";
        acwrBadge.className = "badge";
      }
      $("vo2RangeBadge").textContent = metrics.length + " 筆";
      $("sleepBadge").textContent = hist.avg_bb_wake_90d != null ? "均電量 " + hist.avg_bb_wake_90d + "%" : (latest.sleep_score != null ? "分數 " + latest.sleep_score : "-");
      $("ephBadge").textContent = d.eph_avg ? "均 " + Number(d.eph_avg).toFixed(1) + " EPH" : "無紀錄";

      renderChartPanel("physioChart", "physioLegend", metrics, [
        { key: "vo2max", label: "VO2Max", color: "#38bdf8", decimals: 1 },
        { key: "hrv", label: "HRV", legendLabel: "HRV (ms)", color: "#22c55e", decimals: 0, unit: "ms" },
        { key: "rhr", label: "RHR", legendLabel: "RHR (bpm)", color: "#f59e0b", decimals: 0, unit: "bpm" },
      ], { refLine: hist.avg_hrv_90d ? { key: "hrv", value: Number(hist.avg_hrv_90d) } : null });
      renderChartPanel("loadChart", "loadLegend", metrics, [
        { key: "acwr", label: "ACWR", legendLabel: "ACWR (綠帶 0.8~1.3)", color: "#a855f7", decimals: 2, min: 0 },
        { key: "run_km_7d", label: "7日跑量", legendLabel: "近 7 日跑量 (km)", color: "#38bdf8", decimals: 1, unit: "km" },
      ], { sweetBand: [0.8, 1.3] });
      renderChartPanel("sleepChart", "sleepLegend", metrics, [
        { key: "sleep_score", label: "睡眠分數", color: "#38bdf8", decimals: 0, min: 0, max: 100 },
        { key: "sleep_hours", label: "睡眠時數", legendLabel: "時數 (h)", color: "#22c55e", decimals: 1, unit: "h", min: 0 },
        { key: "body_battery_wake", label: "起床電量", legendLabel: "電量 (%)", color: "#a855f7", decimals: 0, unit: "%", min: 0, max: 100 },
        { key: "stress_avg", label: "壓力均值", color: "#f59e0b", decimals: 0, min: 0, max: 100 },
      ]);
      renderChartPanel("ephChart", "ephLegend", metrics.filter((m) => m.primary_eph != null || m.primary_ep != null), [
        { key: "primary_ep", label: "單場 EP", color: "#f59e0b", decimals: 1 },
        { key: "primary_eph", label: "爬坡 EPH", legendLabel: "爬坡效率 EPH", color: "#22c55e", decimals: 1 },
      ]);
      renderWeeklyBarChart(metrics);

      const qaBox = $("qaHistory");
      const qaItems = Array.isArray(d.qa_history) ? d.qa_history : [];
      if (qaItems.length > 0) {
        qaBox.innerHTML = qaItems.map((t) =>
          '<div class="qa-msg qa-q">' + esc(t.q) + '</div><div class="qa-msg qa-a">' + esc(t.a) + '</div>'
        ).join("");
        qaBox.scrollTop = qaBox.scrollHeight;
      }

      const ctx = d.latest_context || {};
      $("ctxDateBadge").textContent = ctx.date || "-";
      const adviceParts = [];
      if (ctx.zones_text) adviceParts.push(ctx.zones_text);
      if (ctx.ai_advice) adviceParts.push(ctx.ai_advice);
      $("latestAdviceBox").textContent = adviceParts.join("\\n\\n" + "-".repeat(28) + "\\n\\n") || "尚無最新 AI 建議快取。";

      const races = d.races || [];
      $("racesCountBadge").textContent = races.length + " 場";
      const ephBase = Number(d.eph_avg) || null;
      const nowMs = new Date(new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10) + "T00:00:00Z").getTime();
      $("racesList").innerHTML = races.length === 0
        ? '<div class="item-meta">目前無未來目標賽事。</div>'
        : races.map((r) => {
            const days = Math.round((new Date(r.date + "T00:00:00Z").getTime() - nowMs) / 86400000);
            const dist = r.distance_km != null ? Number(r.distance_km) : null;
            const gain = r.elevation_gain_m != null ? Number(r.elevation_gain_m) : null;
            const ep = dist != null ? Math.round((dist + (gain || 0) / 100) * 10) / 10 : null;
            let est = "";
            if (ep && ephBase && gain && gain >= 200) {
              const totalMins = Math.max(0, Math.round((ep / ephBase) * 60));
              const hh = Math.floor(totalMins / 60), mm = totalMins % 60;
              est = " | 預估 ~" + hh + "h" + String(mm).padStart(2, "0") + "m";
            }
            const tgt = r.target_time ? String(r.target_time).trim() : "";
            let tgtLabel = "";
            if (tgt) {
              let paceStr = "";
              if (dist) {
                const tp = tgt.split(":").map(Number);
                const tSec = tp.length === 2 ? (tp[0] * 3600 + tp[1] * 60) : (tp[0] * 3600 + tp[1] * 60 + tp[2]);
                const spk = Math.round(tSec / dist);
                paceStr = " (" + Math.floor(spk / 60) + ":" + String(spk % 60).padStart(2, "0") + "/km)";
              }
              tgtLabel = " | 目標 " + tgt + paceStr;
            }
            return '<div class="item"><div class="item-main"><div class="item-title">🚩 ' + esc(r.date) + ' · ' + esc(r.title) + '</div><div class="item-meta">倒數 ' + days + ' 天' +
              (dist ? ' | ' + dist + 'km' : '') + (gain ? ' | +' + Math.round(gain) + 'm' : '') + (ep ? ' (EP ' + ep + ')' : '') + esc(tgtLabel) + esc(est) +
              ' [' + esc(r.source || "manual") + ']</div></div><div class="item-actions">' +
              '<button type="button" class="ghost plan-race" data-date="' + esc(r.date) + '" data-title="' + esc(r.title) + '">🧭 策略</button>' +
              '<button type="button" class="btn-sm edit-race" data-date="' + esc(r.date) + '" data-title="' + esc(r.title) + '" data-dist="' + (dist ?? "") + '" data-gain="' + (gain ?? "") + '" data-target="' + esc(tgt) + '">✏️ 編輯</button>' +
              '<button type="button" class="danger del-race" data-date="' + esc(r.date) + '" data-title="' + esc(r.title) + '">刪除</button></div></div>';
          }).join("");

      const notes = d.notes || [];
      $("notesCountBadge").textContent = notes.length + " 筆";
      $("notesList").innerHTML = notes.length === 0
        ? '<div class="item-meta">近期無筆記或出差鎖休。</div>'
        : notes.map((n) => {
            const span = n.until_date && n.until_date !== n.note_date ? n.note_date + "~" + n.until_date : n.note_date;
            const label = n.note_type === "blackout" ? "行程/鎖休" : "體感筆記";
            return '<div class="item"><div class="item-main"><div class="item-title">[' + label + '] ' + esc(span) + '</div><div class="item-meta">' + esc(n.content) + '</div></div><div class="item-actions">' +
              '<button type="button" class="btn-sm edit-note" data-id="' + n.id + '" data-type="' + esc(n.note_type) + '" data-start="' + esc(n.note_date) + '" data-until="' + esc(n.until_date || "") + '" data-content="' + esc(n.content) + '">✏️ 編輯</button>' +
              '<button type="button" class="danger del-note" data-id="' + n.id + '">刪除</button></div></div>';
          }).join("");

      renderArchiveTable();
    }

    function renderArchiveTable() {
      const q = $("archiveSearch").value.trim().toLowerCase();
      const rows = (state.data?.metrics || []).slice().reverse().filter((r) => {
        if (!q) return true;
        return [r.date, r.primary_title, r.ai_summary].some((v) => String(v || "").toLowerCase().includes(q));
      });
      state.visibleArchive = rows.slice(0, 60);
      $("archiveBody").innerHTML = state.visibleArchive.length === 0
        ? '<tr><td colspan="5" style="color:#64748b;">沒有符合條件的歷史紀錄。</td></tr>'
        : state.visibleArchive.map((r, idx) =>
            '<tr class="clickable archive-row" data-idx="' + idx + '"><td data-label="日期">' + esc(r.date) + '</td><td data-label="主活動">' + esc(r.primary_title || "休整日") +
            (r.primary_dist_km ? '<br><small style="color:#94a3b8">' + r.primary_dist_km + ' km' + (r.primary_ep ? ' · EP ' + r.primary_ep : '') + '</small>' : '') +
            '</td><td data-label="生理恢復">HRV ' + (r.hrv ?? '-') + ' / RHR ' + (r.rhr ?? '-') + '<br><small style="color:#94a3b8">睡 ' + (r.sleep_score ?? '-') + ' (' + (r.sleep_hours ?? '-') + 'h) · 電 ' + (r.body_battery_wake ?? '-') + '%</small></td>' +
            '<td data-label="負荷與跑量">ACWR ' + fmtNum(r.acwr, 2) + '<br><small style="color:#94a3b8">7d ' + fmtNum(r.run_km_7d, 1, 'km') + '</small></td>' +
            '<td data-label="AI 摘要" style="max-width:420px;white-space:pre-wrap;color:#cbd5e1;">' + esc((r.ai_summary || "").slice(0, 160)) + ((r.ai_summary || "").length > 160 ? "…（點看全文）" : "") + '</td></tr>'
          ).join("");
    }

    async function loadDashboard() {
      const days = $("daysSelect").value;
      setStatus("讀取 D1 與 KV 最新資料中...");
      try {
        state.data = await apiFetch("/api/dashboard?days=" + encodeURIComponent(days));
        renderAll();
        setStatus("");
      } catch (err) {
        setStatus("載入失敗：" + err.message, true);
      }
    }

    $("daysSelect").addEventListener("change", loadDashboard);
    $("refreshBtn").addEventListener("click", loadDashboard);
    $("archiveSearch").addEventListener("input", renderArchiveTable);

    $("runActionBtn").addEventListener("click", async () => {
      setStatus("正在觸發 GitHub Actions daily_task.yml...");
      try {
        await apiFetch("/api/dashboard/run", { method: "POST", body: "{}" });
        setStatus("🚀 已觸發重算，約 20~40 秒後報表與雲端資料將更新。");
      } catch (err) {
        setStatus("觸發失敗：" + err.message, true);
      }
    });

    $("logoutBtn").addEventListener("click", async () => {
      await fetch("/api/dashboard/logout", { method: "POST" });
      location.reload();
    });

    function resetRaceForm() {
      const f = $("raceForm");
      f.reset();
      f.querySelector('input[name="orig_race_date"]').value = "";
      f.querySelector('input[name="orig_title"]').value = "";
      $("raceSubmitBtn").textContent = "新增／更新賽事";
      $("raceCancelEditBtn").style.display = "none";
    }

    $("raceForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const origDate = String(fd.get("orig_race_date") || "").trim();
      const origTitle = String(fd.get("orig_title") || "").trim();
      const body = {
        orig_race_date: origDate || null,
        orig_title: origTitle || null,
        race_date: fd.get("race_date"),
        title: fd.get("title"),
        distance_km: fd.get("distance_km") !== "" ? Number(fd.get("distance_km")) : null,
        elevation_gain_m: fd.get("elevation_gain_m") !== "" ? Number(fd.get("elevation_gain_m")) : null,
        target_time: String(fd.get("target_time") || "").trim() || null,
      };
      try {
        await apiFetch("/api/dashboard/races", { method: "POST", body: JSON.stringify(body) });
        resetRaceForm();
        await loadDashboard();
        setStatus(origDate ? "✅ 賽事已更新並同步雲端。" : "✅ 賽事已儲存並同步雲端。");
      } catch (err) {
        setStatus("儲存賽事失敗：" + err.message, true);
      }
    });

    $("raceCancelEditBtn").addEventListener("click", resetRaceForm);

    $("noteForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const idVal = fd.get("id") ? Number(fd.get("id")) : null;
      const body = {
        id: idVal,
        note_type: fd.get("note_type"),
        note_date: fd.get("note_date"),
        until_date: fd.get("until_date") || null,
        content: fd.get("content"),
      };
      try {
        await apiFetch("/api/dashboard/notes", { method: "POST", body: JSON.stringify(body) });
        e.target.reset();
        e.target.querySelector('input[name="id"]').value = "";
        $("noteSubmitBtn").textContent = "儲存筆記";
        $("noteCancelEditBtn").style.display = "none";
        const tf = e.target.querySelector('input[name="note_date"]');
        if (tf) tf.value = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
        await loadDashboard();
        setStatus(idVal ? "📝 筆記已更新。" : "📝 筆記已儲存，下次 AI 分析將納入考量。");
      } catch (err) {
        setStatus("儲存筆記失敗：" + err.message, true);
      }
    });

    $("noteCancelEditBtn").addEventListener("click", () => {
      const f = $("noteForm");
      f.reset();
      f.querySelector('input[name="id"]').value = "";
      $("noteSubmitBtn").textContent = "儲存筆記";
      $("noteCancelEditBtn").style.display = "none";
      const tf = f.querySelector('input[name="note_date"]');
      if (tf) tf.value = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
    });

    $("pbInput").addEventListener("input", (e) => renderVdotPreview(e.target.value));
    $("pbForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const val = $("pbInput").value.trim();
      try {
        const res = await apiFetch("/api/dashboard/settings", { method: "POST", body: JSON.stringify({ runner_pb: val }) });
        await loadDashboard();
        setStatus("✅ 雲端全馬 PB 已更新為 " + res.runner_pb + "（VDOT " + res.vdot.vdot + "）");
      } catch (err) {
        setStatus("更新 PB 失敗：" + err.message, true);
      }
    });

    $("askClearBtn").addEventListener("click", async () => {
      try {
        await apiFetch("/api/dashboard/ask", { method: "POST", body: JSON.stringify({ clear: true }) });
        $("qaHistory").innerHTML = '<div class="qa-msg qa-a">🧹 已清除近期多輪對話記憶，請輸入新問題。</div>';
      } catch (err) {
        setStatus("清除記憶失敗：" + err.message, true);
      }
    });

    $("askForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const q = $("askInput").value.trim();
      if (!q) return;
      const box = $("qaHistory");
      box.insertAdjacentHTML("beforeend", '<div class="qa-msg qa-q">' + esc(q) + '</div>');
      const thinkingEl = document.createElement("div");
      thinkingEl.className = "qa-msg qa-a";
      thinkingEl.textContent = "🤖 Gemini 教練思考中...";
      box.appendChild(thinkingEl);
      box.scrollTop = box.scrollHeight;
      $("askInput").value = "";
      $("askSendBtn").disabled = true;
      try {
        const res = await apiFetch("/api/dashboard/ask", { method: "POST", body: JSON.stringify({ question: q }) });
        thinkingEl.textContent = res.answer || "（無回覆）";
      } catch (err) {
        thinkingEl.textContent = "⚠️ 提問失敗：" + err.message;
      } finally {
        $("askSendBtn").disabled = false;
        box.scrollTop = box.scrollHeight;
      }
    });

    $("exportCsvBtn").addEventListener("click", () => {
      const rows = state.data?.metrics || [];
      if (rows.length === 0) { setStatus("尚無紀錄可匯出。", true); return; }
      const cols = ["date", "vo2max", "fitness_age", "rhr", "hrv", "hrv_status", "sleep_score", "sleep_hours", "spo2_avg", "body_battery_wake", "stress_avg", "acwr", "run_km_7d", "run_km_28d_avg", "primary_title", "primary_dist_km", "primary_ep", "primary_eph"];
      const csvSafe = (val) => {
        let s = String(val ?? "");
        if (/^[=+\\-@\\t\\r]/.test(s) && !/^-?\\d+(?:\\.\\d+)?$/.test(s)) s = "'" + s;
        return '"' + s.replace(/"/g, '""') + '"';
      };
      const csvLines = [cols.join(",")];
      for (const r of rows) {
        csvLines.push(cols.map((c) => csvSafe(r[c])).join(","));
      }
      const blob = new Blob(["\\uFEFF" + csvLines.join("\\n")], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "ai_coach_metrics_" + new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10) + ".csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStatus("⬇️ 已匯出 " + rows.length + " 天訓練與恢復 CSV。");
    });

    $("modalCloseBtn").addEventListener("click", () => $("detailModal").classList.remove("open"));
    $("detailModal").addEventListener("click", (e) => { if (e.target === $("detailModal")) $("detailModal").classList.remove("open"); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("detailModal").classList.remove("open"); });

    document.addEventListener("click", async (e) => {
      const planRace = e.target.closest(".plan-race");
      if (planRace) {
        planRace.disabled = true;
        setStatus("🧭 正在為「" + planRace.dataset.title + "」生成配速與補給策略...");
        try {
          const res = await apiFetch("/api/dashboard/strategy", {
            method: "POST",
            body: JSON.stringify({ race_date: planRace.dataset.date, title: planRace.dataset.title }),
          });
          openModal("🧭 賽事配速與補給策略", planRace.dataset.date + " · " + planRace.dataset.title, res.strategy);
          setStatus("");
        } catch (err) {
          setStatus("生成策略失敗：" + err.message, true);
        } finally {
          planRace.disabled = false;
        }
        return;
      }
      const editRace = e.target.closest(".edit-race");
      if (editRace) {
        const f = $("raceForm");
        f.querySelector('input[name="orig_race_date"]').value = editRace.dataset.date || "";
        f.querySelector('input[name="orig_title"]').value = editRace.dataset.title || "";
        f.querySelector('input[name="race_date"]').value = editRace.dataset.date || "";
        f.querySelector('input[name="title"]').value = editRace.dataset.title || "";
        f.querySelector('input[name="distance_km"]').value = editRace.dataset.dist || "";
        f.querySelector('input[name="elevation_gain_m"]').value = editRace.dataset.gain || "";
        f.querySelector('input[name="target_time"]').value = editRace.dataset.target || "";
        $("raceSubmitBtn").textContent = "更新賽事";
        $("raceCancelEditBtn").style.display = "inline-block";
        f.scrollIntoView({ behavior: "smooth", block: "center" });
        setStatus("✏️ 已帶入賽事資訊，修改完成後按「更新賽事」即可原地更新。");
        return;
      }
      const editNote = e.target.closest(".edit-note");
      if (editNote) {
        const f = $("noteForm");
        f.querySelector('input[name="id"]').value = editNote.dataset.id || "";
        f.querySelector('select[name="note_type"]').value = editNote.dataset.type || "note";
        f.querySelector('input[name="note_date"]').value = editNote.dataset.start || "";
        f.querySelector('input[name="until_date"]').value = editNote.dataset.until || "";
        f.querySelector('input[name="content"]').value = editNote.dataset.content || "";
        $("noteSubmitBtn").textContent = "更新筆記";
        $("noteCancelEditBtn").style.display = "inline-block";
        f.scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }
      const archRow = e.target.closest(".archive-row");
      if (archRow) {
        const row = (state.visibleArchive || [])[Number(archRow.dataset.idx)];
        if (row) {
          const meta = [
            row.primary_title || "休整日",
            row.primary_dist_km ? row.primary_dist_km + "km" : null,
            row.primary_ep ? "EP " + row.primary_ep : null,
            "HRV " + (row.hrv ?? "-"),
            "RHR " + (row.rhr ?? "-"),
            "睡 " + (row.sleep_score ?? "-"),
            "電 " + (row.body_battery_wake ?? "-") + "%",
            "ACWR " + fmtNum(row.acwr, 2),
          ].filter(Boolean).join(" | ");
          openModal("🗄️ " + row.date + " 日報歸檔", meta, row.ai_summary || "當日無儲存文字建議摘要。");
        }
        return;
      }
      const delRace = e.target.closest(".del-race");
      if (delRace) {
        try {
          await apiFetch("/api/dashboard/races", {
            method: "DELETE",
            body: JSON.stringify({ race_date: delRace.dataset.date, title: delRace.dataset.title }),
          });
          await loadDashboard();
          setStatus("🗑️ 已軟刪除賽事，不會被 races.json 復活。");
        } catch (err) {
          setStatus("刪除失敗：" + err.message, true);
        }
      }
      const delNote = e.target.closest(".del-note");
      if (delNote) {
        try {
          await apiFetch("/api/dashboard/notes?id=" + encodeURIComponent(delNote.dataset.id), { method: "DELETE" });
          await loadDashboard();
          setStatus("🗑️ 已移除該筆筆記。");
        } catch (err) {
          setStatus("刪除筆記失敗：" + err.message, true);
        }
      }
    });

    const todayField = $("noteForm").querySelector('input[name="note_date"]');
    if (todayField) todayField.value = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
    loadDashboard();
  </script>
</body>
</html>`;
}
