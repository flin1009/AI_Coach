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
  <title>AI_Coach 私人訓練戰情室</title>
  <style>
    :root {
      --bg: #0b1120; --surface: #111827; --surface-2: #1e293b; --border: #243044;
      --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --green: #22c55e;
      --amber: #f59e0b; --red: #ef4444; --purple: #a855f7;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }
    .wrap { max-width: 1220px; margin: 0 auto; padding: 20px 16px 48px; }
    header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--border); }
    .brand h1 { margin: 0; font-size: 1.35rem; letter-spacing: -0.01em; }
    .brand small { color: var(--muted); font-size: 0.85rem; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    select, input, button { font-family: inherit; font-size: 0.875rem; border-radius: 10px; border: 1px solid var(--border); background: var(--surface); color: var(--text); padding: 8px 12px; }
    button { cursor: pointer; font-weight: 600; transition: opacity .15s, border-color .15s; }
    button:hover { border-color: var(--accent); }
    button.primary { background: #0284c7; border-color: #0284c7; color: #fff; }
    button.danger { background: transparent; color: #fca5a5; border-color: #7f1d1d; padding: 4px 10px; font-size: 0.78rem; }
    .grid-kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 12px; margin-bottom: 18px; }
    .kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 14px 16px; }
    .kpi .label { font-size: 0.78rem; color: var(--muted); margin-bottom: 4px; }
    .kpi .val { font-size: 1.4rem; font-weight: 700; }
    .kpi .sub { font-size: 0.76rem; color: var(--muted); margin-top: 2px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 16px; margin-bottom: 18px; }
    .panel { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px; margin-bottom: 18px; }
    .panel h2 { margin: 0 0 12px; font-size: 1rem; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .chart-box { position: relative; width: 100%; min-height: 180px; }
    svg.chart { width: 100%; aspect-ratio: 540 / 210; height: auto; max-height: 240px; overflow: visible; display: block; }
    .legend { display: flex; gap: 14px; font-size: 0.78rem; color: var(--muted); margin-bottom: 6px; flex-wrap: wrap; }
    .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; }
    .list { display: flex; flex-direction: column; gap: 10px; }
    .item { background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
    .item-main { flex: 1; min-width: 0; }
    .item-title { font-weight: 600; font-size: 0.92rem; }
    .item-meta { font-size: 0.8rem; color: var(--muted); margin-top: 2px; }
    .badge { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.74rem; font-weight: 600; background: #1e293b; color: var(--accent); border: 1px solid var(--border); }
    .badge.ok { color: #86efac; border-color: #166534; }
    .badge.warn { color: #fde68a; border-color: #92400e; }
    .badge.hot { color: #fca5a5; border-color: #991b1b; }
    form.inline { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }
    pre.advice { white-space: pre-wrap; font-family: inherit; font-size: 0.88rem; color: #cbd5e1; margin: 0; max-height: 360px; overflow-y: auto; background: #0f172a; padding: 12px; border-radius: 10px; border: 1px solid var(--border); }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.84rem; }
    th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { color: var(--muted); font-weight: 600; white-space: nowrap; }
    .tooltip { position: fixed; pointer-events: none; background: rgba(15, 23, 42, 0.96); border: 1px solid var(--accent); color: var(--text); padding: 6px 10px; border-radius: 8px; font-size: 0.78rem; z-index: 50; display: none; white-space: pre-line; box-shadow: 0 8px 24px rgba(0,0,0,.45); }
    #statusBar { font-size: 0.82rem; color: var(--accent); margin-bottom: 10px; min-height: 20px; }
    @media (max-width: 640px) { .grid-2 { grid-template-columns: 1fr; } }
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
        <button id="runActionBtn" class="primary" type="button">🚀 重算今日報表</button>
        <button id="logoutBtn" type="button">登出</button>
      </div>
    </header>

    <div id="statusBar"></div>

    <section class="grid-kpi" id="kpiGrid"></section>

    <section class="grid-2">
      <div class="panel">
        <h2><span>💓 有氧能力與生理恢復</span><span class="badge" id="vo2RangeBadge">-</span></h2>
        <div class="legend">
          <span><i class="dot" style="background:#38bdf8"></i>VO2Max</span>
          <span><i class="dot" style="background:#22c55e"></i>HRV (ms)</span>
          <span><i class="dot" style="background:#f59e0b"></i>RHR (bpm)</span>
        </div>
        <div class="chart-box" id="physioChart"></div>
      </div>

      <div class="panel">
        <h2><span>📈 ACWR 負荷比與週跑量</span><span class="badge" id="acwrBadge">-</span></h2>
        <div class="legend">
          <span><i class="dot" style="background:#a855f7"></i>ACWR (綠帶 0.8~1.3)</span>
          <span><i class="dot" style="background:#38bdf8"></i>近 7 日跑量 (km)</span>
        </div>
        <div class="chart-box" id="loadChart"></div>
      </div>
    </section>

    <section class="grid-2">
      <div class="panel">
        <h2><span>⛰️ 越野／爬坡效率 (EP &amp; EPH)</span><span class="badge" id="ephBadge">-</span></h2>
        <div class="legend">
          <span><i class="dot" style="background:#f59e0b"></i>單場 EP</span>
          <span><i class="dot" style="background:#22c55e"></i>爬坡效率 EPH (EP/h)</span>
        </div>
        <div class="chart-box" id="ephChart"></div>
      </div>

      <div class="panel">
        <h2><span>🤖 最新 AI 教練指令與手錶區間</span><span class="badge" id="ctxDateBadge">-</span></h2>
        <pre class="advice" id="latestAdviceBox">尚無快取上下文。</pre>
      </div>
    </section>

    <section class="grid-2">
      <div class="panel">
        <h2><span>🏆 目標賽事行事曆</span><span class="badge" id="racesCountBadge">0 場</span></h2>
        <div class="list" id="racesList"></div>
        <form class="inline" id="raceForm">
          <input type="date" name="race_date" required />
          <input type="text" name="title" placeholder="賽事名稱" required />
          <input type="number" name="distance_km" step="0.1" min="0.1" placeholder="距離 (km)" />
          <input type="number" name="elevation_gain_m" step="1" min="0" placeholder="爬升 (m，選填)" />
          <button type="submit" class="primary">新增／更新賽事</button>
        </form>
      </div>

      <div class="panel">
        <h2><span>📝 跑者主觀筆記與出差鎖休</span><span class="badge" id="notesCountBadge">0 筆</span></h2>
        <div class="list" id="notesList"></div>
        <form class="inline" id="noteForm">
          <select name="note_type">
            <option value="note">體感筆記</option>
            <option value="blackout">行程／鎖休</option>
          </select>
          <input type="date" name="note_date" required />
          <input type="date" name="until_date" title="結束日（選填）" />
          <input type="text" name="content" placeholder="例如：左小腿微痠 或 出差無法跑" required />
          <button type="submit" class="primary">儲存筆記</button>
        </form>
      </div>
    </section>

    <section class="panel">
      <h2>
        <span>🗄️ 歷史每日 AI 日報歸檔</span>
        <input type="search" id="archiveSearch" placeholder="搜尋活動名稱或建議關鍵字..." style="width: 240px; max-width: 100%;" />
      </h2>
      <div class="table-wrap">
        <table>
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

  <script>
    const state = { data: null };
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
      const validRows = rows.filter((r) => series.some((s) => r[s.key] != null));
      if (validRows.length === 0) {
        el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:64px 0;text-align:center;">尚無足夠時間序列資料</div>';
        return;
      }
      const W = 540, H = 210, padL = 40, padR = 40, padT = 16, padB = 26;
      const plotW = W - padL - padR, plotH = H - padT - padB;
      const xAt = (idx) => validRows.length === 1 ? padL + plotW / 2 : padL + (idx / (validRows.length - 1)) * plotW;

      let bandSvg = "";
      let pathsSvg = "";
      let dotsSvg = "";
      let yLabelMin = "", yLabelMax = "", yLabelColor = "#94a3b8";
      let y2LabelMin = "", y2LabelMax = "", y2LabelColor = "#94a3b8";

      series.forEach((s, sIdx) => {
        const vals = validRows.map((r) => r[s.key]).filter((v) => v != null).map(Number);
        if (vals.length === 0) return;
        let minV = s.min != null ? s.min : Math.min(...vals);
        let maxV = s.max != null ? s.max : Math.max(...vals);
        if (maxV - minV < 0.001) { minV -= 1; maxV += 1; }
        else { const pad = (maxV - minV) * 0.12; if (s.min == null) minV -= pad; if (s.max == null) maxV += pad; }
        const yAt = (v) => padT + plotH - ((Number(v) - minV) / (maxV - minV)) * plotH;

        if (sIdx === 0) {
          yLabelMax = Number(maxV).toFixed(s.decimals ?? 1);
          yLabelMin = Number(minV).toFixed(s.decimals ?? 1);
          yLabelColor = s.color;
          if (opts.sweetBand) {
            const yTop = Math.max(padT, yAt(opts.sweetBand[1]));
            const yBot = Math.min(padT + plotH, yAt(opts.sweetBand[0]));
            if (yBot > yTop) {
              bandSvg = '<rect x="' + padL + '" y="' + yTop.toFixed(1) + '" width="' + plotW + '" height="' + (yBot - yTop).toFixed(1) + '" fill="rgba(34,197,94,0.12)" rx="3"/>';
            }
          }
        } else if (sIdx === 1) {
          y2LabelMax = Number(maxV).toFixed(s.decimals ?? 1);
          y2LabelMin = Number(minV).toFixed(s.decimals ?? 1);
          y2LabelColor = s.color;
        }

        let d = "";
        validRows.forEach((r, idx) => {
          const val = r[s.key];
          if (val == null) return;
          const x = xAt(idx).toFixed(1);
          const y = yAt(val).toFixed(1);
          d += (d === "" ? "M" : "L") + x + "," + y;
          const tipText = r.date + "\\n" + s.label + ": " + Number(val).toFixed(s.decimals ?? 1) + (s.unit || "");
          dotsSvg += '<circle cx="' + x + '" cy="' + y + '" r="4.2" fill="' + s.color + '" stroke="#0b1120" stroke-width="1.3" style="cursor:pointer" data-tip="' + esc(tipText) + '"/>';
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
        bandSvg +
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
      el.querySelectorAll("circle[data-tip]").forEach((c) => {
        c.addEventListener("mouseenter", (ev) => showDotTip(c, ev));
        c.addEventListener("mouseleave", () => { tip.style.display = "none"; });
        c.addEventListener("click", (ev) => { ev.stopPropagation(); showDotTip(c, ev); });
      });
    }

    function renderAll() {
      const d = state.data;
      if (!d) return;
      const metrics = d.metrics || [];
      const latest = metrics[metrics.length - 1] || {};
      const hist = d.history_summary || {};
      const pb = (d.overrides && d.overrides.runner_pb) || "預設環境";

      $("lastSync").textContent = "雲端累計 " + (hist.days_recorded || metrics.length) + " 天紀錄 | 最新日報：" + (latest.date || "尚未同步");
      $("kpiGrid").innerHTML = [
        { label: "VO2Max", val: fmtNum(latest.vo2max, 1), sub: hist.min_vo2max_90d != null ? "90d " + fmtNum(hist.min_vo2max_90d, 1) + "~" + fmtNum(hist.peak_vo2max_90d, 1) : "等待更多紀錄" },
        { label: "體能年齡", val: fmtNum(latest.fitness_age, 1, "歲"), sub: "長期指標" },
        { label: "HRV / RHR", val: (latest.hrv ?? "-") + " / " + (latest.rhr ?? "-"), sub: latest.hrv_status || "均衡監測" },
        { label: "睡眠分數", val: latest.sleep_score ?? "-", sub: latest.sleep_hours != null ? latest.sleep_hours + " 小時" : "無睡眠時數" },
        { label: "ACWR 負荷比", val: fmtNum(latest.acwr, 2), sub: "近7日 " + fmtNum(latest.run_km_7d, 1, "km") },
        { label: "目前基準 PB", val: esc(pb), sub: d.eph_avg ? "山路均 " + fmtNum(d.eph_avg, 1, " EPH") : "尚未累積山路" },
      ].map((k) => '<div class="kpi"><div class="label">' + k.label + '</div><div class="val">' + k.val + '</div><div class="sub">' + k.sub + '</div></div>').join("");

      const acwr = Number(latest.acwr);
      const acwrBadge = $("acwrBadge");
      if (Number.isFinite(acwr)) {
        acwrBadge.textContent = acwr >= 0.8 && acwr <= 1.3 ? "甜點區 " + acwr.toFixed(2) : acwr > 1.3 ? "高負荷 " + acwr.toFixed(2) : "減量 " + acwr.toFixed(2);
        acwrBadge.className = "badge " + (acwr > 1.3 ? "hot" : acwr >= 0.8 ? "ok" : "warn");
      } else {
        acwrBadge.textContent = "-";
      }
      $("vo2RangeBadge").textContent = metrics.length + " 筆";
      $("ephBadge").textContent = d.eph_avg ? "均 " + Number(d.eph_avg).toFixed(1) + " EPH" : "無紀錄";

      drawMultiLineSvg("physioChart", metrics, [
        { key: "vo2max", label: "VO2Max", color: "#38bdf8", decimals: 1 },
        { key: "hrv", label: "HRV", color: "#22c55e", decimals: 0, unit: "ms" },
        { key: "rhr", label: "RHR", color: "#f59e0b", decimals: 0, unit: "bpm" },
      ]);
      drawMultiLineSvg("loadChart", metrics, [
        { key: "acwr", label: "ACWR", color: "#a855f7", decimals: 2, min: 0 },
        { key: "run_km_7d", label: "7日跑量", color: "#38bdf8", decimals: 1, unit: "km" },
      ], { sweetBand: [0.8, 1.3] });
      drawMultiLineSvg("ephChart", metrics.filter((m) => m.primary_eph != null || m.primary_ep != null), [
        { key: "primary_ep", label: "單場 EP", color: "#f59e0b", decimals: 1 },
        { key: "primary_eph", label: "爬坡 EPH", color: "#22c55e", decimals: 1 },
      ]);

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
            return '<div class="item"><div class="item-main"><div class="item-title">🚩 ' + esc(r.date) + ' · ' + esc(r.title) + '</div><div class="item-meta">倒數 ' + days + ' 天' +
              (dist ? ' | ' + dist + 'km' : '') + (gain ? ' | +' + Math.round(gain) + 'm' : '') + (ep ? ' (EP ' + ep + ')' : '') + esc(est) +
              ' [' + esc(r.source || "manual") + ']</div></div><button class="danger del-race" data-date="' + esc(r.date) + '" data-title="' + esc(r.title) + '">刪除</button></div>';
          }).join("");

      const notes = d.notes || [];
      $("notesCountBadge").textContent = notes.length + " 筆";
      $("notesList").innerHTML = notes.length === 0
        ? '<div class="item-meta">近期無筆記或出差鎖休。</div>'
        : notes.map((n) => {
            const span = n.until_date && n.until_date !== n.note_date ? n.note_date + "~" + n.until_date : n.note_date;
            const label = n.note_type === "blackout" ? "行程/鎖休" : "體感筆記";
            return '<div class="item"><div class="item-main"><div class="item-title">[' + label + '] ' + esc(span) + '</div><div class="item-meta">' + esc(n.content) + '</div></div><button class="danger del-note" data-id="' + n.id + '">刪除</button></div>';
          }).join("");

      renderArchiveTable();
    }

    function renderArchiveTable() {
      const q = $("archiveSearch").value.trim().toLowerCase();
      const rows = (state.data?.metrics || []).slice().reverse().filter((r) => {
        if (!q) return true;
        return [r.date, r.primary_title, r.ai_summary].some((v) => String(v || "").toLowerCase().includes(q));
      });
      $("archiveBody").innerHTML = rows.length === 0
        ? '<tr><td colspan="5" style="color:#64748b;">沒有符合條件的歷史紀錄。</td></tr>'
        : rows.slice(0, 60).map((r) =>
            '<tr><td>' + esc(r.date) + '</td><td>' + esc(r.primary_title || "休整日") +
            (r.primary_dist_km ? '<br><small style="color:#94a3b8">' + r.primary_dist_km + ' km' + (r.primary_ep ? ' · EP ' + r.primary_ep : '') + '</small>' : '') +
            '</td><td>HRV ' + (r.hrv ?? '-') + ' / RHR ' + (r.rhr ?? '-') + '<br><small style="color:#94a3b8">睡 ' + (r.sleep_score ?? '-') + ' (' + (r.sleep_hours ?? '-') + 'h)</small></td>' +
            '<td>ACWR ' + fmtNum(r.acwr, 2) + '<br><small style="color:#94a3b8">7d ' + fmtNum(r.run_km_7d, 1, 'km') + '</small></td>' +
            '<td style="max-width:420px;white-space:pre-wrap;color:#cbd5e1;">' + esc((r.ai_summary || "").slice(0, 260)) + ((r.ai_summary || "").length > 260 ? "…" : "") + '</td></tr>'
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

    $("raceForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = {
        race_date: fd.get("race_date"),
        title: fd.get("title"),
        distance_km: fd.get("distance_km") ? Number(fd.get("distance_km")) : null,
        elevation_gain_m: fd.get("elevation_gain_m") ? Number(fd.get("elevation_gain_m")) : null,
      };
      try {
        await apiFetch("/api/dashboard/races", { method: "POST", body: JSON.stringify(body) });
        e.target.reset();
        await loadDashboard();
        setStatus("✅ 賽事已儲存並同步雲端。");
      } catch (err) {
        setStatus("儲存賽事失敗：" + err.message, true);
      }
    });

    $("noteForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = {
        note_type: fd.get("note_type"),
        note_date: fd.get("note_date"),
        until_date: fd.get("until_date") || null,
        content: fd.get("content"),
      };
      try {
        await apiFetch("/api/dashboard/notes", { method: "POST", body: JSON.stringify(body) });
        e.target.reset();
        await loadDashboard();
        setStatus("📝 筆記已儲存，下次 AI 分析將納入考量。");
      } catch (err) {
        setStatus("儲存筆記失敗：" + err.message, true);
      }
    });

    document.addEventListener("click", async (e) => {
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
