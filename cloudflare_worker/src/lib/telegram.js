/**
 * Telegram Bot webhook handlers, message sender & GitHub dispatch trigger.
 */

import { buildWeeklyDigestText, upsertRaceInD1 } from "./db.js";
import { askGeminiWithContext, clearQaHistory, generateRaceStrategyText } from "./gemini.js";
import {
  bytesToHex,
  calculateVdotPaces,
  formatDurationHm,
  getSecret,
  getTaipeiDateStr,
  logError,
  logInfo,
  logWarn,
  MAX_GPX_BYTES,
  parseGpxStats,
  parseRaceLines,
  safeJsonParse,
} from "./utils.js";

export async function sendTelegramMessage(env, chatId, text, options = {}) {
  const token = getSecret(env, "TG_TOKEN");
  if (!token || !chatId) {
    logWarn("tg_send_skipped", { hasToken: Boolean(token), hasChatId: Boolean(chatId) });
    return;
  }
  const chunks = [];
  let rem = String(text || "");
  while (rem.length > 3900) {
    let idx = rem.lastIndexOf("\n", 3900);
    if (idx <= 0) idx = 3900;
    chunks.push(rem.slice(0, idx));
    rem = rem.slice(idx).replace(/^\n+/, "");
  }
  if (rem) chunks.push(rem);

  for (const chunk of chunks) {
    const payload = { chat_id: chatId, text: chunk };
    if (options.disableWebPagePreview) {
      payload.disable_web_page_preview = true;
    }
    const resp = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      const errBody = await resp.text().catch(() => "");
      logError("tg_send_failed", { status: resp.status, body: errBody.slice(0, 200) });
    } else {
      logInfo("tg_send_ok", { status: resp.status });
    }
  }
}

export async function triggerGitHubDispatch(env) {
  const pat = getSecret(env, "GH_DISPATCH_PAT");
  if (!pat) return { ok: false, status: 503, error: "GH_DISPATCH_PAT_MISSING" };
  const repo = env.GH_REPO || "flin1009/AI_Coach";
  const wf = env.GH_WORKFLOW || "daily_task.yml";
  const ghResp = await fetch(
    `https://api.github.com/repos/${repo}/actions/workflows/${wf}/dispatches`,
    {
      method: "POST",
      headers: {
        authorization: `Bearer ${pat}`,
        accept: "application/vnd.github+json",
        "user-agent": "ai-coach-edge-worker",
        "content-type": "application/json",
      },
      body: JSON.stringify({ ref: "main" }),
    }
  );
  if (ghResp.status === 204) {
    return { ok: true, status: 204 };
  }
  const errBody = await ghResp.text().catch(() => "");
  logError("github_dispatch_failed", { status: ghResp.status, body: errBody.slice(0, 300) });
  return { ok: false, status: ghResp.status, error: errBody.slice(0, 200) };
}

export async function handleTelegramUpdate(update, env, origin = "") {
  const msg = update?.message || update?.edited_message;
  if (!msg) return;
  const chatId = String(msg.chat?.id || "");
  const expectedChatId = getSecret(env, "TG_CHAT_ID");
  if (expectedChatId && chatId !== expectedChatId) {
    logWarn("tg_webhook_unauthorized_chat", {
      incomingLast4: chatId.slice(-4),
      expectedLast4: expectedChatId.slice(-4),
      chatType: msg.chat?.type,
    });
    return;
  }
  logInfo("tg_webhook_accepted", { chatType: msg.chat?.type, textLen: String(msg.text || msg.caption || "").length });

  const text = String(msg.text || msg.caption || "").trim();
  const firstSpaceIdx = text.search(/\s/);
  const rawHead = firstSpaceIdx === -1 ? text : text.slice(0, firstSpaceIdx);
  const cmd = rawHead.split("@")[0].toLowerCase();
  const cmdArg = firstSpaceIdx === -1 ? "" : text.slice(firstSpaceIdx + 1).trim();
  const tgToken = getSecret(env, "TG_TOKEN");

  // 1. Handle GPX document upload
  if (msg.document && /\.gpx$/i.test(msg.document.file_name || "")) {
    if (!tgToken) return;
    if ((msg.document.file_size || 0) > MAX_GPX_BYTES) {
      await sendTelegramMessage(env, chatId, "⚠️ GPX 檔案超過 5MB 限制，請先簡化軌跡再傳送。");
      return;
    }
    const fileInfoResp = await fetch(
      `https://api.telegram.org/bot${tgToken}/getFile?file_id=${encodeURIComponent(msg.document.file_id)}`
    );
    if (!fileInfoResp.ok) {
      await sendTelegramMessage(env, chatId, `⚠️ 無法向 Telegram 查詢 GPX 檔案資訊 (HTTP ${fileInfoResp.status})。`);
      return;
    }
    const fileInfo = await fileInfoResp.json().catch(() => ({}));
    const filePath = fileInfo?.result?.file_path;
    if (!filePath) {
      await sendTelegramMessage(env, chatId, "⚠️ 無法取得 Telegram GPX 檔案連結。");
      return;
    }
    const gpxResp = await fetch(`https://api.telegram.org/file/bot${tgToken}/${filePath}`);
    if (!gpxResp.ok) {
      await sendTelegramMessage(env, chatId, `⚠️ 下載 Telegram GPX 檔案失敗 (HTTP ${gpxResp.status})。`);
      return;
    }
    const gpxText = await gpxResp.text();
    const stats = parseGpxStats(gpxText);
    if (!stats) {
      await sendTelegramMessage(env, chatId, "⚠️ 無法從該 GPX 解析出有效座標軌跡。");
      return;
    }

    const parsedRaces = parseRaceLines(text);
    let saveNote = "（若要順便寫入賽事表，傳送 GPX 時於說明欄填寫：YYYY-MM-DD|賽事名稱）";
    if (parsedRaces.length > 0) {
      const target = parsedRaces[0];
      const res = await upsertRaceInD1(env, {
        race_date: target.race_date,
        title: target.title,
        distance_km: target.distance_km ?? stats.distKm,
        elevation_gain_m: stats.gainM,
        source: "gpx",
      });
      saveNote = `✅ 已更新賽事「${target.race_date} ${target.title}」（狀態：${res.status}）`;
    }

    const avgEphRow = await env.COACH_DB.prepare(
      "SELECT AVG(primary_eph) AS avg_eph FROM (SELECT primary_eph FROM daily_metrics WHERE primary_eph IS NOT NULL ORDER BY date DESC LIMIT 10)"
    ).first();
    let estStr = "";
    if (avgEphRow?.avg_eph > 0) {
      estStr = `\n⏱️ 依你近期平均 ${Number(avgEphRow.avg_eph).toFixed(1)} EPH 預估完賽：約 ${formatDurationHm(stats.ep / avgEphRow.avg_eph)}`;
    }

    await sendTelegramMessage(
      env,
      chatId,
      `🗺️ 【GPX 軌跡解析完成】(${msg.document.file_name})\n• 總距離：${stats.distKm} km\n• 累積爬升：+${stats.gainM} m | 總下降：-${stats.lossM} m\n• 預估耗力指數：${stats.ep} EP${estStr}\n${saveNote}`
    );
    return;
  }

  if (!text) return;

  // 2. Direct race addition: "YYYY-MM-DD|Title|Distance"
  const isNoteOrCmd = /^(?:筆記|備註|體感|傷痛|出差|鎖休|休跑|行程|\/)/.test(text);
  const directRaces = isNoteOrCmd ? [] : parseRaceLines(text);
  if (directRaces.length > 0) {
    const replies = [];
    for (const r of directRaces) {
      const res = await upsertRaceInD1(env, { ...r, source: "telegram" });
      const distLabel = res.distance_km != null ? ` (${res.distance_km}km)` : "";
      if (res.status === "inserted") {
        replies.push(`✅ 已新增目標賽事：${res.race_date} ${res.title}${distLabel}`);
      } else if (res.status === "updated") {
        replies.push(`🔄 已補齊/更新賽事資訊：${res.race_date} ${res.title}${distLabel}`);
      } else {
        replies.push(`⚠️ 已存在賽事：${res.race_date} ${res.title}${distLabel}，未重複新增。`);
      }
    }
    await sendTelegramMessage(env, chatId, replies.join("\n"));
    return;
  }

  // 3. Slash commands
  if (cmd === "/help" || cmd === "/start") {
    await sendTelegramMessage(
      env,
      chatId,
      [
        "🤖 【AI_Coach 雙向互動指令】",
        "• 直接傳送 2027-03-21|大亞旺萊馬拉松|42.2 → 自動比對並新增目標賽事",
        "• 直接傳送 .gpx 檔 → 計算總距離/爬升/EP（搭配說明 YYYY-MM-DD|賽事名 同步存檔）",
        "• 筆記 內容 / 出差 YYYY-MM-DD[~YYYY-MM-DD] 內容 → 寫入 AI 教練排程考量",
        "• /dashboard → 取得私人戰情室一次性安全登入連結",
        "• /races → 查看雲端與排程賽事列表",
        "• /delrace YYYY-MM-DD|名稱 → 刪除目標賽事",
        "• /zones → 查看手錶 Z1~Z5 心率區間與 LTHR",
        "• /eph / /predict 距離km 爬升m → 查看爬坡 EPH 與預估完賽時間",
        "• /plan [日期或關鍵字] → AI 產生賽事分段配速、心率與補給策略",
        "• /weekly → 查看近 7 日週訓練量與恢復均值總結",
        "• /vdot 3:45 / /pb 3:45 → 試算 VDOT 配速或更新全馬 PB",
        "• /weather → 查詢目前座標即時與未來 6 小時天氣預報",
        "• /trend → 查看近 7 筆 VO2Max / HRV / ACWR 歷史趨勢",
        "• /run → 立即觸發 GitHub Actions 重算今日報表",
        "• /clear → 清除近期 AI 多輪追問對話記憶",
        "• 直接打字問問題 → 依今日報表、即時賽事與近期對話脈絡回答",
      ].join("\n")
    );
    return;
  }

  if (cmd === "/clear") {
    await clearQaHistory(env, `tg:${chatId}`);
    await sendTelegramMessage(env, chatId, "🧹 已清除近期 AI 對話追問記憶，下次提問將從全新脈絡開始。");
    return;
  }

  if (cmd === "/dashboard" || cmd === "/web") {
    if (!env.COACH_KV || !getSecret(env, "COACH_INGEST_SECRET")) {
      await sendTelegramMessage(env, chatId, "⚠️ 戰情室需綁定 COACH_KV 與 COACH_INGEST_SECRET。");
      return;
    }
    const rand = new Uint8Array(24);
    crypto.getRandomValues(rand);
    const loginToken = bytesToHex(rand);
    await env.COACH_KV.put(`dash_login:${loginToken}`, "1", { expirationTtl: 300 });
    const baseUrl = String(env.DASHBOARD_PUBLIC_URL || origin || "").replace(/\/$/, "");
    await sendTelegramMessage(
      env,
      chatId,
      `📊 【AI_Coach 私人訓練戰情室】\n請點擊下方專屬連結進入（5 分鐘內單次有效，登入後憑證維持 7 天）：\n${baseUrl}/dashboard?token=${loginToken}`,
      { disableWebPagePreview: true }
    );
    return;
  }

  if (cmd === "/races") {
    const minDate = getTaipeiDateStr(0);
    const { results } = await env.COACH_DB.prepare(
      "SELECT race_date, title, distance_km, elevation_gain_m, target_time, source FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC"
    )
      .bind(minDate)
      .all();
    if (!results || results.length === 0) {
      await sendTelegramMessage(env, chatId, "📭 目前雲端尚無未來目標賽事。可直接傳 YYYY-MM-DD|賽事名稱|距離km 新增！");
      return;
    }
    const todayMs = new Date(`${minDate}T00:00:00Z`).getTime();
    const lines = ["🏆 【雲端目標賽事清單】"];
    for (const r of results) {
      const days = Math.round((new Date(`${r.race_date}T00:00:00Z`).getTime() - todayMs) / 86400000);
      const dist = r.distance_km != null ? `${r.distance_km}km` : "未填距離";
      const gain = r.elevation_gain_m != null ? ` | +${Math.round(r.elevation_gain_m)}m` : "";
      const tgt = r.target_time ? ` | 目標 ${r.target_time}` : "";
      lines.push(`• ${r.race_date} (倒數 ${days} 天) ${r.title} | ${dist}${gain}${tgt}`);
    }
    await sendTelegramMessage(env, chatId, lines.join("\n"));
    return;
  }

  if (cmd === "/delrace") {
    const parsed = parseRaceLines(cmdArg);
    if (parsed.length === 0) {
      await sendTelegramMessage(env, chatId, "格式請用：/delrace YYYY-MM-DD|賽事名稱");
      return;
    }
    const target = parsed[0];
    const info = await env.COACH_DB.prepare(
      "UPDATE races SET deleted = 1, updated_at = ?1 WHERE race_date = ?2 AND lower(trim(title)) = lower(trim(?3)) AND deleted = 0"
    )
      .bind(new Date().toISOString(), target.race_date, target.title)
      .run();
    const changes = info?.meta?.changes || 0;
    await sendTelegramMessage(
      env,
      chatId,
      changes > 0
        ? `🗑️ 已刪除賽事（同步生效，不會因 races.json 復活）：${target.race_date} ${target.title}`
        : `⚠️ 找不到賽事：${target.race_date} ${target.title}`
    );
    return;
  }

  if (cmd === "/zones") {
    const raw = env.COACH_KV ? await env.COACH_KV.get("latest_context") : null;
    const ctxData = safeJsonParse(raw, {});
    await sendTelegramMessage(
      env,
      chatId,
      ctxData.zones_text || "ℹ️ 尚無手錶心率區間快取（待下次日報執行後同步）。"
    );
    return;
  }

  if (cmd === "/eph") {
    const { results } = await env.COACH_DB.prepare(
      "SELECT date, primary_title, primary_dist_km, primary_ep, primary_eph FROM daily_metrics WHERE primary_eph IS NOT NULL ORDER BY date DESC LIMIT 10"
    ).all();
    const raw = env.COACH_KV ? await env.COACH_KV.get("latest_context") : null;
    const ctxData = safeJsonParse(raw, {});
    const lines = [ctxData.eph_baseline_text || "⛰️ 【近期爬坡／越野 EPH 紀錄】"];
    for (const r of results || []) {
      lines.push(`• ${r.date}: ${r.primary_title || "活動"} | ${r.primary_dist_km}km | EP ${r.primary_ep} | ${r.primary_eph} EPH`);
    }
    await sendTelegramMessage(env, chatId, lines.join("\n"));
    return;
  }

  if (cmd === "/predict") {
    const predictMatch = /^(\d+(?:\.\d+)?)\s*(?:km)?(?:\s+\+?(\d+(?:\.\d+)?)\s*m?)?$/i.exec(cmdArg);
    if (!predictMatch || Number(predictMatch[1]) <= 0) {
      await sendTelegramMessage(env, chatId, "⚠️ 格式請用：/predict 距離km [爬升m]，例如 /predict 42.2 1200");
      return;
    }
    const distKm = Number(predictMatch[1]);
    const gainM = predictMatch[2] ? Number(predictMatch[2]) : 0;
    const ep = Math.round((distKm + gainM / 100) * 10) / 10;
    const avgRow = await env.COACH_DB.prepare(
      "SELECT AVG(primary_eph) AS avg_eph, COUNT(*) AS cnt FROM (SELECT primary_eph FROM daily_metrics WHERE primary_eph IS NOT NULL ORDER BY date DESC LIMIT 10)"
    ).first();
    const baseEph = avgRow?.avg_eph ? Number(avgRow.avg_eph) : null;
    if (!baseEph) {
      await sendTelegramMessage(env, chatId, `⛰️ 賽道耗力指數 EP = ${ep}\nℹ️ 尚無歷史爬坡 EPH 基準，改預設 8.5~9.5 EPH 推算：約 ${(ep / 9.5).toFixed(1)}h ~ ${(ep / 8.5).toFixed(1)}h`);
      return;
    }
    await sendTelegramMessage(
      env,
      chatId,
      `⛰️ 試算條件：${distKm}km / +${gainM}m → ${ep} EP\n• 依近 ${avgRow.cnt} 場平均 ${baseEph.toFixed(1)} EPH：預估總時間約 ${formatDurationHm(ep / baseEph)}`
    );
    return;
  }

  if (cmd === "/vdot" || cmd === "/pb") {
    const isSetPb = cmd === "/pb";
    const pbVal = cmdArg;
    const v = calculateVdotPaces(pbVal);
    if (!v) {
      await sendTelegramMessage(env, chatId, "⚠️ 請輸入正確全馬時間格式，例如 /vdot 3:45 或 /pb 3:42:30");
      return;
    }
    if (isSetPb) {
      await env.COACH_DB.prepare(
        "INSERT INTO runner_settings (key, value, updated_at) VALUES ('runner_pb', ?1, ?2) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at"
      )
        .bind(pbVal, new Date().toISOString())
        .run();
    }
    await sendTelegramMessage(
      env,
      chatId,
      `${isSetPb ? "✅ 已更新雲端全馬 PB 為 " + pbVal + "\n" : ""}🎯 【VDOT ${v.vdot} 靶心配速】\n• E (輕鬆): ${v.e_fast}~${v.e_slow}\n• M (馬拉松): ${v.m}\n• T (乳酸閾值): ${v.t}\n• I (間歇): ${v.i}\n• R (衝刺): ${v.r}`
    );
    return;
  }

  if (cmd === "/weather") {
    const lat = env.DEFAULT_LAT || "25.03";
    const lon = env.DEFAULT_LON || "121.56";
    const wResp = await fetch(
      `https://api.open-meteo.com/v1/forecast?latitude=${encodeURIComponent(lat)}&longitude=${encodeURIComponent(lon)}&current=temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m&hourly=temperature_2m,precipitation_probability,wind_speed_10m&timezone=Asia%2FTaipei&forecast_days=2`
    );
    if (!wResp.ok) {
      await sendTelegramMessage(env, chatId, "⚠️ 氣象資料暫時無法取得。");
      return;
    }
    const w = await wResp.json();
    const cur = w.current || {};
    const nowHour = new Date(Date.now() + 8 * 3600 * 1000).getUTCHours();
    const probs = w.hourly?.precipitation_probability || [];
    const maxRain6h = Math.max(...probs.slice(nowHour, nowHour + 6).map((v) => Number(v || 0)), 0);
    await sendTelegramMessage(
      env,
      chatId,
      `🌤️ 【即時氣候快報 (${lat}, ${lon})】\n• 目前：${cur.temperature_2m ?? "-"}°C (體感 ${cur.apparent_temperature ?? "-"}°C) | 濕度 ${cur.relative_humidity_2m ?? "-"}% | 風速 ${cur.wind_speed_10m ?? "-"}km/h\n• 未來 6 小時最高降雨機率：${maxRain6h}%`
    );
    return;
  }

  if (cmd === "/trend") {
    const { results } = await env.COACH_DB.prepare(
      "SELECT date, vo2max, hrv, rhr, sleep_score, acwr, run_km_7d FROM daily_metrics ORDER BY date DESC LIMIT 7"
    ).all();
    if (!results || results.length === 0) {
      await sendTelegramMessage(env, chatId, "ℹ️ 尚無每日遙測歷史紀錄（待下次日報寫入後即可查詢）。");
      return;
    }
    const lines = ["📈 【近 7 筆雲端訓練與生理趨勢】"];
    for (const r of results) {
      lines.push(
        `• ${r.date}: VO2 ${r.vo2max ?? "-"} | HRV ${r.hrv ?? "-"}ms | RHR ${r.rhr ?? "-"} | 睡 ${r.sleep_score ?? "-"} | ACWR ${r.acwr ?? "-"} | 7d ${r.run_km_7d ?? "-"}km`
      );
    }
    await sendTelegramMessage(env, chatId, lines.join("\n"));
    return;
  }

  if (cmd === "/weekly") {
    const weeklyMsg = await buildWeeklyDigestText(env);
    await sendTelegramMessage(env, chatId, weeklyMsg);
    return;
  }

  if (cmd === "/plan" || cmd === "/strategy") {
    const planMsg = await generateRaceStrategyText(env, cmdArg);
    await sendTelegramMessage(env, chatId, planMsg);
    return;
  }

  if (cmd === "/run") {
    const dispatchRes = await triggerGitHubDispatch(env);
    if (dispatchRes.error === "GH_DISPATCH_PAT_MISSING") {
      await sendTelegramMessage(env, chatId, "⚠️ 尚未設定 GH_DISPATCH_PAT Secret，無法遠端觸發 GitHub Actions。");
      return;
    }
    if (dispatchRes.ok) {
      await sendTelegramMessage(env, chatId, "🚀 已觸發 GitHub Actions daily_task.yml 重新運算，約 20~40 秒後報表會送達！");
    } else {
      await sendTelegramMessage(env, chatId, `⚠️ 觸發失敗 (HTTP ${dispatchRes.status})，請確認 GH_DISPATCH_PAT 權限設定。`);
    }
    return;
  }

  // 4. Subjective runner note / travel blackout: "筆記 ..." or "出差 YYYY-MM-DD[~YYYY-MM-DD] ..."
  const noteMatch = /^(?:筆記|備註|體感|傷痛)(?:\s*[:：]\s*|\s+)(.+)$/is.exec(text);
  if (noteMatch && noteMatch[1].trim()) {
    const content = noteMatch[1].trim();
    const today = getTaipeiDateStr(0);
    const tomorrow = getTaipeiDateStr(1);
    await env.COACH_DB.prepare(
      "INSERT INTO runner_notes (note_date, until_date, note_type, content, created_at) VALUES (?1, ?2, 'note', ?3, ?4)"
    )
      .bind(today, tomorrow, content, new Date().toISOString())
      .run();
    await sendTelegramMessage(env, chatId, `📝 已記錄主觀體感筆記（將於今日問答與明早 AI 教練分析納入考量）：\n• ${content}`);
    return;
  }

  const tripMatch = /^(?:出差|鎖休|休跑|行程)(?:\s*[:：]\s*|\s+)(\d{4}-\d{2}-\d{2})(?:[~～\-到](\d{4}-\d{2}-\d{2}))?\s*(.*)$/i.exec(text);
  if (tripMatch) {
    const startDate = tripMatch[1];
    const untilDate = tripMatch[2] || startDate;
    const detail = (tripMatch[3] || "無法正常外出跑步，改排輕量徒手/休整").trim();
    await env.COACH_DB.prepare(
      "INSERT INTO runner_notes (note_date, until_date, note_type, content, created_at) VALUES (?1, ?2, 'blackout', ?3, ?4)"
    )
      .bind(startDate, untilDate, detail, new Date().toISOString())
      .run();
    await sendTelegramMessage(
      env,
      chatId,
      `📅 已鎖定行程 (${startDate}${untilDate !== startDate ? "~" + untilDate : ""})：${detail}\n明早起 AI 教練會自動配合調整菜單！`
    );
    return;
  }

  // 5. General Q&A -> Gemini AI (with per-chat KV multi-turn memory)
  const answer = await askGeminiWithContext(env, text, `tg:${chatId}`);
  await sendTelegramMessage(env, chatId, answer);
}
