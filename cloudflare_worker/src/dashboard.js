/**
 * Private Dashboard HTML/CSS/JS views for AI_Coach Edge Worker (composed from src/views/*).
 */

import { renderAuthGateHtml, renderMagicLoginPostHtml } from "./views/auth_views.js";
import { DASHBOARD_CSS } from "./views/dashboard_css.js";
import { dashboardBrowserApp } from "./views/dashboard_script.js";

export { renderAuthGateHtml, renderMagicLoginPostHtml };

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
  <style>${DASHBOARD_CSS}</style>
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
    <div id="alertBanner" class="alert-banner" style="display:none;"></div>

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
        <details class="zones-details" id="zonesDetails" style="display:none;">
          <summary>⌚ 手錶心率區間基準</summary>
          <pre class="advice" id="zonesBox"></pre>
        </details>
        <h2 style="margin-top: 14px;"><span>🤖 最新 AI 教練指令</span><span class="badge" id="ctxDateBadge">-</span></h2>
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
        <div class="race-pace-hint" id="racePacePreview"></div>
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
        <div class="modal-actions">
          <button type="button" class="ghost" id="modalCopyBtn">📋 複製內容</button>
          <button type="button" id="modalCloseBtn">關閉</button>
        </div>
      </div>
      <div id="modalMeta" style="font-size:0.82rem;color:#94a3b8;margin-bottom:12px;"></div>
      <pre class="advice" id="modalBody" style="max-height:70vh;overflow-y:auto;"></pre>
    </div>
  </div>

  <script>(${dashboardBrowserApp.toString()})();</script>
</body>
</html>`;
}
