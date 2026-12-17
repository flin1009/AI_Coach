/**
 * Client-side Dashboard browser script (syntax-checked as native ES module and serialized via IIFE).
 */

export function dashboardBrowserApp() {
  const DEFAULT_QA_WELCOME =
    '<div class="qa-msg qa-a">👋 我已載入最新訓練遙測、雲端賽事與近期筆記，支援連續追問（保留近期對話脈絡）！</div>';
  const state = { data: null, hiddenSeries: {}, visibleArchive: [], runPollTimer: null };
  const $ = (id) => document.getElementById(id);
  const tip = $("tooltip");

  function setStatus(msg, isErr = false) {
    const el = $("statusBar");
    el.style.color = isErr ? "#fca5a5" : "#38bdf8";
    el.textContent = msg || "";
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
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
      throw new Error(data.error || "HTTP " + resp.status);
    }
    return data;
  }

  function bindChartTips(el) {
    const showTip = (c, ev) => {
      const rect = c.getBoundingClientRect();
      const cx = ev && typeof ev.clientX === "number" && ev.clientX > 0 ? ev.clientX : rect.left + rect.width / 2;
      const cy = ev && typeof ev.clientY === "number" && ev.clientY > 0 ? ev.clientY : rect.top;
      tip.textContent = c.getAttribute("data-tip");
      tip.style.display = "block";
      tip.style.left = Math.max(8, Math.min(window.innerWidth - 200, cx + 10)) + "px";
      tip.style.top = Math.max(10, cy - 46) + "px";
    };
    if (!window.__aiCoachTipBound) {
      window.__aiCoachTipBound = true;
      document.addEventListener("click", () => {
        tip.style.display = "none";
      });
    }
    el.querySelectorAll("[data-tip]").forEach((c) => {
      c.addEventListener("mouseenter", (ev) => showTip(c, ev));
      c.addEventListener("mouseleave", () => {
        tip.style.display = "none";
      });
      c.addEventListener("click", (ev) => {
        ev.stopPropagation();
        showTip(c, ev);
      });
    });
  }

  function drawMultiLineSvg(containerId, rows, series, opts = {}) {
    const el = $(containerId);
    const activeSeries = series.filter((s) => !(state.hiddenSeries[containerId] && state.hiddenSeries[containerId][s.key]));
    if (activeSeries.length === 0) {
      el.innerHTML =
        '<div style="color:#64748b;font-size:0.85rem;padding:64px 0;text-align:center;">已隱藏全部曲線，請點擊上方圖例重新顯示</div>';
      return;
    }
    const validRows = rows.filter((r) => activeSeries.some((s) => r[s.key] != null));
    if (validRows.length === 0) {
      el.innerHTML = '<div style="color:#64748b;font-size:0.85rem;padding:64px 0;text-align:center;">尚無足夠時間序列資料</div>';
      return;
    }
    const W = 540, H = 210, padL = 40, padR = 40, padT = 16, padB = 26;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const xAt = (idx) => (validRows.length === 1 ? padL + plotW / 2 : padL + (idx / (validRows.length - 1)) * plotW);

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
      if (maxV - minV < 0.001) {
        minV -= 1;
        maxV += 1;
      } else {
        const pad = (maxV - minV) * 0.12;
        if (s.min == null) minV -= pad;
        if (s.max == null) maxV += pad;
      }
      const yAt = (v) => padT + plotH - ((Number(v) - minV) / (maxV - minV)) * plotH;

      if (axisSlot === 0) {
        yLabelMax = Number(maxV).toFixed(s.decimals ?? 1);
        yLabelMin = Number(minV).toFixed(s.decimals ?? 1);
        yLabelColor = s.color;
        if (opts.sweetBand && s.key === "acwr") {
          const yTop = Math.max(padT, yAt(opts.sweetBand[1]));
          const yBot = Math.min(padT + plotH, yAt(opts.sweetBand[0]));
          if (yBot > yTop) {
            bandSvg =
              '<rect x="' + padL + '" y="' + yTop.toFixed(1) + '" width="' + plotW + '" height="' + (yBot - yTop).toFixed(1) + '" fill="rgba(34,197,94,0.12)" rx="3"/>';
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
          refSvg =
            '<line x1="' + padL + '" y1="' + ry.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + ry.toFixed(1) + '" stroke="' + s.color + '" stroke-width="1" stroke-dasharray="4,4" opacity="0.6"/>';
        }
      }

      let d = "";
      validRows.forEach((r, idx) => {
        const val = r[s.key];
        if (val == null) return;
        const x = xAt(idx).toFixed(1);
        const y = yAt(val).toFixed(1);
        d += (d === "" ? "M" : "L") + x + "," + y;
        const tipText = r.date + "\n" + s.label + ": " + Number(val).toFixed(s.decimals ?? 1) + (s.unit || "");
        dotsSvg += '<circle cx="' + x + '" cy="' + y + '" r="4.2" fill="' + s.color + '" stroke="#0b1120" stroke-width="1.3" pointer-events="none"/>';
        dotsSvg += '<circle cx="' + x + '" cy="' + y + '" r="13" fill="transparent" style="cursor:pointer" data-tip="' + esc(tipText) + '"/>';
      });
      if (d) {
        pathsSvg += '<path d="' + d + '" fill="none" stroke="' + s.color + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>';
      }
    });

    const firstDate = validRows[0].date.slice(5);
    const lastDate = validRows[validRows.length - 1].date.slice(5);
    const rightAxisSvg = y2LabelMax
      ? '<line x1="' + (W - padR) + '" y1="' + padT + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1" stroke-dasharray="2,3"/>' +
        '<text x="' + (W - 4) + '" y="' + (padT + 8) + '" text-anchor="end" fill="' + y2LabelColor + '" font-size="10">' + esc(y2LabelMax) + "</text>" +
        '<text x="' + (W - 4) + '" y="' + (padT + plotH) + '" text-anchor="end" fill="' + y2LabelColor + '" font-size="10">' + esc(y2LabelMin) + "</text>"
      : "";
    el.innerHTML =
      '<svg class="chart" viewBox="0 0 ' + W + " " + H + '" preserveAspectRatio="xMidYMid meet">' +
      bandSvg +
      refSvg +
      '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
      '<line x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
      '<text x="' + (padL - 4) + '" y="' + (padT + 8) + '" text-anchor="end" fill="' + yLabelColor + '" font-size="10">' + esc(yLabelMax) + "</text>" +
      '<text x="' + (padL - 4) + '" y="' + (padT + plotH) + '" text-anchor="end" fill="' + yLabelColor + '" font-size="10">' + esc(yLabelMin) + "</text>" +
      rightAxisSvg +
      '<text x="' + padL + '" y="' + (H - 6) + '" fill="#64748b" font-size="10">' + esc(firstDate) + "</text>" +
      '<text x="' + (W - padR) + '" y="' + (H - 6) + '" text-anchor="end" fill="#64748b" font-size="10">' + esc(lastDate) + "</text>" +
      pathsSvg +
      dotsSvg +
      "</svg>";

    bindChartTips(el);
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
    const weeksMap = new Map();
    const sorted = rows.slice().sort((a, b) => String(a.date).localeCompare(String(b.date)));
    for (const r of sorted) {
      if (!r.date) continue;
      const dt = new Date(r.date + "T00:00:00Z");
      const day = dt.getUTCDay();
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
        const dayKm = Number(r.day_run_km ?? r.primary_dist_km ?? 0);
        weeksMap.set(sunDate, { weekEnd: sunDate, km: prevKm + dayKm, exact: false });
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
      const tipMsg =
        "週止 " +
        w.weekEnd +
        "\n跑量: " +
        w.km.toFixed(1) +
        " km" +
        (wow != null ? "\n較前週: " + (wow >= 0 ? "+" : "") + wow.toFixed(0) + "%" + (isWarn ? " ⚠️ >10%" : "") : "");
      barsSvg += '<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + bh.toFixed(1) + '" rx="4" fill="' + barColor + '" opacity="0.88"/>';
      barsSvg += '<text x="' + (x + barW / 2).toFixed(1) + '" y="' + (y - 5).toFixed(1) + '" text-anchor="middle" fill="' + (isWarn ? "#fde68a" : "#cbd5e1") + '" font-size="10">' + w.km.toFixed(0) + (isWarn ? "⚠" : "") + "</text>";
      barsSvg += '<text x="' + (x + barW / 2).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" fill="#64748b" font-size="10">' + esc(w.weekEnd.slice(5)) + "</text>";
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
      '<svg class="chart" viewBox="0 0 ' + W + " " + H + '" preserveAspectRatio="xMidYMid meet">' +
      '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
      '<line x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (W - padR) + '" y2="' + (padT + plotH) + '" stroke="#334155" stroke-width="1"/>' +
      '<text x="' + (padL - 5) + '" y="' + (padT + 8) + '" text-anchor="end" fill="#94a3b8" font-size="10">' + maxKm.toFixed(0) + "</text>" +
      '<text x="' + (padL - 5) + '" y="' + (padT + plotH) + '" text-anchor="end" fill="#94a3b8" font-size="10">0</text>' +
      barsSvg +
      "</svg>";
    bindChartTips(el);
  }

  function renderChartPanel(containerId, legendId, rows, series, opts = {}) {
    const legEl = $(legendId);
    const hiddenMap = state.hiddenSeries[containerId] || {};
    legEl.innerHTML = series
      .map((s) => {
        const isOff = Boolean(hiddenMap[s.key]);
        return (
          '<button type="button" class="legend-btn' +
          (isOff ? " off" : "") +
          '" data-series="' +
          esc(s.key) +
          '"><i class="dot" style="background:' +
          s.color +
          '"></i>' +
          esc(s.legendLabel || s.label) +
          "</button>"
        );
      })
      .join("");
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
    if (!/^\d{1,2}:[0-5]\d(?::[0-5]\d)?$/.test(clean)) return null;
    const p = clean.split(":").map(Number);
    const min = p.length === 2 ? p[0] * 60 + p[1] : p[0] * 60 + p[1] + p[2] / 60;
    if (min < 60) return null;
    const v = 42195 / min;
    const vo2 = -4.6 + 0.182258 * v + 0.000104 * v * v;
    const pct = 0.8 + 0.1894393 * Math.exp(-0.012778 * min) + 0.2989558 * Math.exp(-0.1932605 * min);
    const vdot = vo2 / pct;
    const pace = (f) => {
      const tv = vdot * f,
        disc = 0.182258 ** 2 - 4 * 0.000104 * (-4.6 - tv);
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
      ["E 輕鬆", v.e],
      ["M 馬拉松", v.m],
      ["T 閾值", v.t],
      ["I 間歇", v.i],
      ["R 衝刺", v.r],
    ]
      .map(([k, val]) => '<div class="vdot-pill">' + k + " <b>" + val + "</b></div>")
      .join("");
  }

  function formatTargetPaceClient(tgtRaw, distRaw) {
    const clean = String(tgtRaw || "").trim();
    const dist = Number(distRaw);
    if (!clean || !/^\d{1,2}:[0-5]\d(?::[0-5]\d)?$/.test(clean) || !Number.isFinite(dist) || dist <= 0) return null;
    const tp = clean.split(":").map(Number);
    const totalMin = tp.length === 2 ? tp[0] * 60 + tp[1] : tp[0] * 60 + tp[1] + tp[2] / 60;
    if (totalMin < 10) return null;
    const totalSec = tp.length === 2 ? tp[0] * 3600 + tp[1] * 60 : tp[0] * 3600 + tp[1] * 60 + tp[2];
    const spk = Math.round(totalSec / dist);
    return Math.floor(spk / 60) + ":" + String(spk % 60).padStart(2, "0") + "/km";
  }

  function updateRacePacePreview() {
    const el = $("racePacePreview");
    const f = $("raceForm");
    if (!el || !f) return;
    const dist = f.querySelector('input[name="distance_km"]')?.value;
    const tgt = f.querySelector('input[name="target_time"]')?.value;
    const pace = formatTargetPaceClient(tgt, dist);
    if (pace) {
      el.textContent = "⏱️ 目標均速預覽：" + pace + "（" + Number(dist).toFixed(1) + " km / " + String(tgt).trim() + "）";
    } else if (String(tgt || "").trim()) {
      el.textContent = "格式請用 H:MM 或 H:MM:SS（搭配距離可即時換算均速）";
    } else {
      el.textContent = "";
    }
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
    ]
      .map((k) => '<div class="kpi"><div class="label">' + k.label + '</div><div class="val">' + k.val + '</div><div class="sub">' + k.sub + "</div></div>")
      .join("");

    const ctx = d.latest_context || {};
    const alertBanner = $("alertBanner");
    const alerts = Array.isArray(ctx.alerts) ? ctx.alerts : [];
    const todayStr = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
    const yestStr = new Date(Date.now() + 8 * 3600 * 1000 - 86400000).toISOString().slice(0, 10);
    if (alerts.length > 0 && (!ctx.date || ctx.date >= yestStr || ctx.date === todayStr)) {
      alertBanner.innerHTML =
        "<strong>🚨 異常恢復預警 (" + esc(ctx.date || todayStr) + ")</strong><ul>" +
        alerts.map((a) => "<li>" + esc(a) + "</li>").join("") +
        "</ul>";
      alertBanner.style.display = "block";
    } else {
      alertBanner.style.display = "none";
      alertBanner.innerHTML = "";
    }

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
    $("sleepBadge").textContent = hist.avg_bb_wake_90d != null ? "均電量 " + hist.avg_bb_wake_90d + "%" : latest.sleep_score != null ? "分數 " + latest.sleep_score : "-";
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
      qaBox.innerHTML = qaItems.map((t) => '<div class="qa-msg qa-q">' + esc(t.q) + '</div><div class="qa-msg qa-a">' + esc(t.a) + "</div>").join("");
      qaBox.scrollTop = qaBox.scrollHeight;
    } else {
      qaBox.innerHTML = DEFAULT_QA_WELCOME;
    }

    $("ctxDateBadge").textContent = ctx.date || "-";
    const zonesDetails = $("zonesDetails");
    if (ctx.zones_text) {
      $("zonesBox").textContent = ctx.zones_text;
      zonesDetails.style.display = "block";
    } else {
      zonesDetails.style.display = "none";
      $("zonesBox").textContent = "";
    }
    $("latestAdviceBox").textContent = ctx.ai_advice || "尚無最新 AI 建議快取。";

    const races = d.races || [];
    $("racesCountBadge").textContent = races.length + " 場";
    const ephBase = Number(d.eph_avg) || null;
    const nowMs = new Date(todayStr + "T00:00:00Z").getTime();
    $("racesList").innerHTML =
      races.length === 0
        ? '<div class="item-meta">目前無未來目標賽事。</div>'
        : races
            .map((r) => {
              const days = Math.round((new Date(r.date + "T00:00:00Z").getTime() - nowMs) / 86400000);
              const dist = r.distance_km != null ? Number(r.distance_km) : null;
              const gain = r.elevation_gain_m != null ? Number(r.elevation_gain_m) : null;
              const ep = dist != null ? Math.round((dist + (gain || 0) / 100) * 10) / 10 : null;
              let est = "";
              if (ep && ephBase && gain && gain >= 200) {
                const totalMins = Math.max(0, Math.round((ep / ephBase) * 60));
                const hh = Math.floor(totalMins / 60),
                  mm = totalMins % 60;
                est = " | 預估 ~" + hh + "h" + String(mm).padStart(2, "0") + "m";
              }
              const tgt = r.target_time ? String(r.target_time).trim() : "";
              let tgtLabel = "";
              if (tgt) {
                const paceStr = formatTargetPaceClient(tgt, dist);
                tgtLabel = " | 目標 " + tgt + (paceStr ? " (" + paceStr + ")" : "");
              }
              return (
                '<div class="item"><div class="item-main"><div class="item-title">🚩 ' + esc(r.date) + " · " + esc(r.title) + '</div><div class="item-meta">倒數 ' + days + " 天" +
                (dist ? " | " + dist + "km" : "") + (gain ? " | +" + Math.round(gain) + "m" : "") + (ep ? " (EP " + ep + ")" : "") + esc(tgtLabel) + esc(est) +
                " [" + esc(r.source || "manual") + ']</div></div><div class="item-actions">' +
                '<button type="button" class="ghost plan-race" data-date="' + esc(r.date) + '" data-title="' + esc(r.title) + '">🧭 策略</button>' +
                '<button type="button" class="btn-sm edit-race" data-date="' + esc(r.date) + '" data-title="' + esc(r.title) + '" data-dist="' + (dist ?? "") + '" data-gain="' + (gain ?? "") + '" data-target="' + esc(tgt) + '">✏️ 編輯</button>' +
                '<button type="button" class="danger del-race" data-date="' + esc(r.date) + '" data-title="' + esc(r.title) + '">刪除</button></div></div>'
              );
            })
            .join("");

    const notes = d.notes || [];
    $("notesCountBadge").textContent = notes.length + " 筆";
    $("notesList").innerHTML =
      notes.length === 0
        ? '<div class="item-meta">近期無筆記或出差鎖休。</div>'
        : notes
            .map((n) => {
              const span = n.until_date && n.until_date !== n.note_date ? n.note_date + "~" + n.until_date : n.note_date;
              const label = n.note_type === "blackout" ? "行程/鎖休" : "體感筆記";
              return (
                '<div class="item"><div class="item-main"><div class="item-title">[' + label + "] " + esc(span) + '</div><div class="item-meta">' + esc(n.content) + '</div></div><div class="item-actions">' +
                '<button type="button" class="btn-sm edit-note" data-id="' + n.id + '" data-type="' + esc(n.note_type) + '" data-start="' + esc(n.note_date) + '" data-until="' + esc(n.until_date || "") + '" data-content="' + esc(n.content) + '">✏️ 編輯</button>' +
                '<button type="button" class="danger del-note" data-id="' + n.id + '">刪除</button></div></div>'
              );
            })
            .join("");

    renderArchiveTable();
  }

  function renderArchiveTable() {
    const q = $("archiveSearch").value.trim().toLowerCase();
    const rows = (state.data?.metrics || [])
      .slice()
      .reverse()
      .filter((r) => {
        if (!q) return true;
        return [r.date, r.primary_title, r.ai_summary].some((v) => String(v || "").toLowerCase().includes(q));
      });
    state.visibleArchive = rows.slice(0, 60);
    $("archiveBody").innerHTML =
      state.visibleArchive.length === 0
        ? '<tr><td colspan="5" style="color:#64748b;">沒有符合條件的歷史紀錄。</td></tr>'
        : state.visibleArchive
            .map(
              (r, idx) =>
                '<tr class="clickable archive-row" data-idx="' + idx + '"><td data-label="日期">' + esc(r.date) + '</td><td data-label="主活動">' + esc(r.primary_title || "休整日") +
                (r.primary_dist_km ? '<br><small style="color:#94a3b8">' + r.primary_dist_km + " km" + (r.primary_ep ? " · EP " + r.primary_ep : "") + "</small>" : "") +
                '</td><td data-label="生理恢復">HRV ' + (r.hrv ?? "-") + " / RHR " + (r.rhr ?? "-") + '<br><small style="color:#94a3b8">睡 ' + (r.sleep_score ?? "-") + " (" + (r.sleep_hours ?? "-") + "h) · 電 " + (r.body_battery_wake ?? "-") + '%</small></td>' +
                '<td data-label="負荷與跑量">ACWR ' + fmtNum(r.acwr, 2) + '<br><small style="color:#94a3b8">7d ' + fmtNum(r.run_km_7d, 1, "km") + "</small></td>" +
                '<td data-label="AI 摘要" style="max-width:420px;white-space:pre-wrap;color:#cbd5e1;">' + esc((r.ai_summary || "").slice(0, 160)) + ((r.ai_summary || "").length > 160 || r.has_more_summary ? "…（點看全文）" : "") + "</td></tr>"
            )
            .join("");
  }

  function stopRunPolling() {
    if (state.runPollTimer) {
      clearInterval(state.runPollTimer);
      state.runPollTimer = null;
    }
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
  $("refreshBtn").addEventListener("click", () => {
    stopRunPolling();
    loadDashboard();
  });
  $("archiveSearch").addEventListener("input", renderArchiveTable);

  $("runActionBtn").addEventListener("click", async () => {
    const prevUpdatedAt = state.data?.latest_context?.updated_at || null;
    stopRunPolling();
    setStatus("正在觸發 GitHub Actions daily_task.yml...");
    try {
      await apiFetch("/api/dashboard/run", { method: "POST", body: "{}" });
      setStatus("🚀 已觸發重算，背景偵測更新中（約 20~40 秒自動刷新）...");
      let attempts = 0;
      state.runPollTimer = setInterval(async () => {
        attempts += 1;
        if (attempts > 18) {
          stopRunPolling();
          setStatus("⏱️ 背景重算仍在執行或未改變時間戳，可稍後按「重新整理」。");
          return;
        }
        if (document.hidden) return;
        try {
          const days = $("daysSelect").value;
          const next = await apiFetch("/api/dashboard?days=" + encodeURIComponent(days));
          if (next?.latest_context?.updated_at && next.latest_context.updated_at !== prevUpdatedAt) {
            state.data = next;
            renderAll();
            stopRunPolling();
            setStatus("✅ 今日報表重算完成並已自動更新！");
          }
        } catch {}
      }, 5000);
    } catch (err) {
      setStatus("觸發失敗：" + err.message, true);
    }
  });

  $("logoutBtn").addEventListener("click", async () => {
    stopRunPolling();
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
    updateRacePacePreview();
  }

  $("raceForm").addEventListener("input", updateRacePacePreview);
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
    box.insertAdjacentHTML("beforeend", '<div class="qa-msg qa-q">' + esc(q) + "</div>");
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
    if (rows.length === 0) {
      setStatus("尚無紀錄可匯出。", true);
      return;
    }
    const cols = [
      "date", "vo2max", "fitness_age", "rhr", "hrv", "hrv_status", "sleep_score", "sleep_hours",
      "spo2_avg", "body_battery_wake", "stress_avg", "acwr", "run_km_7d", "run_km_28d_avg",
      "primary_title", "primary_dist_km", "day_run_km", "primary_ep", "primary_eph",
    ];
    const csvSafe = (val) => {
      let s = String(val ?? "");
      if (/^[=+\-@\t\r]/.test(s) && !/^-?\d+(?:\.\d+)?$/.test(s)) s = "'" + s;
      return '"' + s.replace(/"/g, '""') + '"';
    };
    const csvLines = [cols.join(",")];
    for (const r of rows) {
      csvLines.push(cols.map((c) => csvSafe(r[c])).join(","));
    }
    const blob = new Blob(["\uFEFF" + csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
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

  $("modalCopyBtn").addEventListener("click", async () => {
    const txt = ($("modalTitle").textContent + "\n" + $("modalMeta").textContent + "\n\n" + $("modalBody").textContent).trim();
    try {
      await navigator.clipboard.writeText(txt);
      setStatus("📋 已複製內容至剪貼簿。");
    } catch {
      setStatus("⚠️ 無法存取剪貼簿，請長按文字選取複製。", true);
    }
  });
  $("modalCloseBtn").addEventListener("click", () => $("detailModal").classList.remove("open"));
  $("detailModal").addEventListener("click", (e) => {
    if (e.target === $("detailModal")) $("detailModal").classList.remove("open");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") $("detailModal").classList.remove("open");
  });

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
      updateRacePacePreview();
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
        ]
          .filter(Boolean)
          .join(" | ");
        let bodyText = row.ai_summary || "當日無儲存文字建議摘要。";
        if (row.has_more_summary) {
          openModal("🗄️ " + row.date + " 日報歸檔", meta, "載入完整日報摘要中...");
          try {
            const fullRes = await apiFetch("/api/dashboard/metric?date=" + encodeURIComponent(row.date));
            bodyText = fullRes?.metric?.ai_summary || bodyText;
          } catch {}
          $("modalBody").textContent = bodyText;
        } else {
          openModal("🗄️ " + row.date + " 日報歸檔", meta, bodyText);
        }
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
}
