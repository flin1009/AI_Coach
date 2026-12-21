/**
 * Gemini model discovery, contextual multi-turn Q&A, and race strategy generation.
 */

import {
  calculateVdotPaces,
  cleanAiText,
  formatDurationHm,
  formatTargetPace,
  getSecret,
  getTaipeiDateStr,
  logError,
  logWarn,
  safeJsonParse,
} from "./utils.js";

const QA_HISTORY_TTL_SEC = 14400; // 4 hours
const QA_HISTORY_MAX_TURNS = 4;
const STRATEGY_CACHE_TTL_SEC = 21600; // 6 hours
const GEMINI_TIMEOUT_MS = 12000;

// Explicit priority order for element-named models (Google dropped numeric prefixes
// and models.list() has no release date field, so we only use it to verify availability).
const PREFERRED_FRONTIER_MODELS = [
  "gemini-helium",
  "gemini-4-hydrogen",
];

export async function resolveGeminiModels(env, geminiKey, syncedModels) {
  const clean = (list) =>
    [...new Set((list || []).map((m) => String(m || "").replace(/^models\//, "").trim()).filter(Boolean))];
  const fallback = ["gemini-2.5-flash", "gemini-2.0-flash"];
  const synced = clean(syncedModels);
  if (synced.length > 0) return clean([...synced, ...fallback]);

  const cachedRaw = env.COACH_KV ? await env.COACH_KV.get("models_cache") : null;
  if (cachedRaw) {
    try {
      const parsed = clean(JSON.parse(cachedRaw));
      if (parsed.length > 0) return clean([...parsed, ...fallback]);
    } catch {}
  }

  try {
    const resp = await fetch(`https://generativelanguage.googleapis.com/v1beta/models?key=${encodeURIComponent(geminiKey)}`);
    if (resp.ok) {
      const data = await resp.json();
      const availableNames = new Set();
      const byGen = new Map();
      for (const m of data.models || []) {
        if (!Array.isArray(m.supportedGenerationMethods) || !m.supportedGenerationMethods.includes("generateContent")) continue;
        const name = String(m.name || "").replace(/^models\//, "");
        availableNames.add(name.toLowerCase());
        if (!/(flash|hydrogen)/i.test(name) || /(image|tts|audio|live|thinking)/i.test(name)) continue;
        const verM = /gemini-(\d+)(?:\.(\d+))?/i.exec(name);
        if (!verM) continue;
        const major = Number(verM[1]), minor = Number(verM[2] || 0);
        const score = major * 1000 + minor * 10 - (/lite/i.test(name) ? 1 : 0);
        const prev = byGen.get(major);
        if (!prev || score > prev.score) byGen.set(major, { name, score });
      }
      const preferred = PREFERRED_FRONTIER_MODELS.filter((m) => availableNames.has(m.toLowerCase()));
      const versioned = [...byGen.entries()].sort((a, b) => b[0] - a[0]).map((e) => e[1].name);
      const dynamic = clean([...preferred, ...versioned]);
      if (dynamic.length > 0) {
        if (env.COACH_KV) await env.COACH_KV.put("models_cache", JSON.stringify(dynamic), { expirationTtl: 21600 });
        return clean([...dynamic, ...fallback]);
      }
    }
  } catch (err) {
    logWarn("gemini_model_scan_failed", { error: err?.message || String(err) });
  }
  return fallback;
}

export async function invokeGeminiPrompt(env, promptOrContents, syncedModels) {
  const geminiKey = getSecret(env, "GEMINI_API_KEY");
  if (!geminiKey) {
    return { ok: false, text: "⚠️ Edge Worker 尚未設定 GEMINI_API_KEY Secret，暫無法線上問答。" };
  }
  const contents = Array.isArray(promptOrContents)
    ? promptOrContents
    : [{ role: "user", parts: [{ text: String(promptOrContents || "") }] }];
  const models = await resolveGeminiModels(env, geminiKey, syncedModels);
  for (const model of models) {
    try {
      const fetchOpts = {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ contents }),
      };
      if (typeof AbortSignal?.timeout === "function") {
        fetchOpts.signal = AbortSignal.timeout(GEMINI_TIMEOUT_MS);
      }
      const resp = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(geminiKey)}`,
        fetchOpts
      );
      if (!resp.ok) {
        const errSnippet = await resp.text().catch(() => "");
        logError("gemini_api_error", { model, status: resp.status, snippet: errSnippet.slice(0, 200) });
        continue;
      }
      const data = await resp.json();
      const reply = data?.candidates?.[0]?.content?.parts?.[0]?.text;
      if (reply) return { ok: true, text: cleanAiText(reply), model };
    } catch (err) {
      const isTimeout = err?.name === "TimeoutError" || err?.name === "AbortError";
      logError(isTimeout ? "gemini_timeout" : "gemini_network_error", { model, error: err?.message || String(err) });
    }
  }
  return { ok: false, text: "⚠️ Gemini 暫時繁忙或連線異常，請稍後再試一次。" };
}

export async function clearQaHistory(env, sessionKey = "default") {
  if (!env.COACH_KV) return;
  await env.COACH_KV.delete(`qa_history:${sessionKey}`);
}

export async function askGeminiWithContext(env, userQuestion, sessionKey = "default") {
  const historyKey = `qa_history:${sessionKey}`;
  const [latestRaw, histRaw] = await Promise.all([
    env.COACH_KV ? env.COACH_KV.get("latest_context") : Promise.resolve(null),
    env.COACH_KV ? env.COACH_KV.get(historyKey) : Promise.resolve(null),
  ]);
  const latestCtx = safeJsonParse(latestRaw, {});
  let qaTurns = [];
  if (histRaw) {
    try {
      const parsed = JSON.parse(histRaw);
      if (Array.isArray(parsed)) qaTurns = parsed.slice(-QA_HISTORY_MAX_TURNS);
    } catch {}
  }

  const today = getTaipeiDateStr(0);
  const [notesRes, liveRacesRes, pbRow] = await Promise.all([
    env.COACH_DB.prepare(
      "SELECT note_date, until_date, note_type, content FROM runner_notes WHERE COALESCE(until_date, note_date) >= ?1 ORDER BY note_date ASC LIMIT 10"
    )
      .bind(getTaipeiDateStr(-2))
      .all(),
    env.COACH_DB.prepare(
      "SELECT race_date, title, distance_km, elevation_gain_m, target_time FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC LIMIT 10"
    )
      .bind(today)
      .all(),
    env.COACH_DB.prepare("SELECT value FROM runner_settings WHERE key = 'runner_pb'").first(),
  ]);

  const notesText = (notesRes.results || [])
    .map((n) => `- [${n.note_type}] ${n.note_date}${n.until_date ? "~" + n.until_date : ""}: ${n.content}`)
    .join("\n");
  const liveRacesText = (liveRacesRes.results || [])
    .map((r) => `- ${r.race_date}: ${r.title}${r.distance_km ? " | " + r.distance_km + "km" : ""}${r.elevation_gain_m ? " | +" + Math.round(r.elevation_gain_m) + "m" : ""}${r.target_time ? " | 目標 " + r.target_time : ""}`)
    .join("\n");
  const systemPrompt = [
    `你是跑者的專屬馬拉松與越野 AI 教練，目前時間為台灣時間 ${today}。`,
    "請根據下方最新訓練遙測上下文、AI 今日已給建議、即時雲端賽事與跑者主觀筆記，直接給出高信號、精簡、可立刻執行的繁體中文回答（純文字，勿用 Markdown ** 粗體或 LaTeX）。",
    pbRow?.value ? `\n【目前雲端設定全馬 PB】${pbRow.value}` : "",
    liveRacesText ? `\n【即時雲端目標賽事（含當日新增/刪除）】\n${liveRacesText}` : "",
    latestCtx.ai_full_text ? `\n【最新訓練遙測上下文 (${latestCtx.date})】\n${latestCtx.ai_full_text}` : "",
    latestCtx.ai_advice ? `\n【今日清晨 AI 已給建議】\n${latestCtx.ai_advice}` : "",
    notesText ? `\n【跑者近期筆記與行程限制】\n${notesText}` : "",
  ]
    .filter(Boolean)
    .join("\n");

  const contents = [];
  if (qaTurns.length === 0) {
    contents.push({ role: "user", parts: [{ text: `${systemPrompt}\n\n跑者提問：${userQuestion}` }] });
  } else {
    contents.push({ role: "user", parts: [{ text: `${systemPrompt}\n\n跑者提問：${qaTurns[0].q}` }] });
    contents.push({ role: "model", parts: [{ text: qaTurns[0].a }] });
    for (let i = 1; i < qaTurns.length; i++) {
      contents.push({ role: "user", parts: [{ text: qaTurns[i].q }] });
      contents.push({ role: "model", parts: [{ text: qaTurns[i].a }] });
    }
    contents.push({ role: "user", parts: [{ text: String(userQuestion) }] });
  }

  const res = await invokeGeminiPrompt(env, contents, latestCtx.candidate_models);
  if (res.ok && env.COACH_KV) {
    const nextTurns = [
      ...qaTurns,
      { q: String(userQuestion).slice(0, 400), a: res.text.slice(0, 800), ts: new Date().toISOString() },
    ].slice(-QA_HISTORY_MAX_TURNS);
    await env.COACH_KV.put(historyKey, JSON.stringify(nextTurns), { expirationTtl: QA_HISTORY_TTL_SEC });
  }
  return res.text;
}

export async function generateRaceStrategyText(env, raceSelector = "", forceRefresh = false) {
  const today = getTaipeiDateStr(0);
  const cleanSel = String(raceSelector || "").trim();
  const [racesRes, avgRow, pbRow, notesRes, latestRow] = await Promise.all([
    env.COACH_DB.prepare(
      "SELECT race_date, title, distance_km, elevation_gain_m, target_time FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC LIMIT 20"
    )
      .bind(today)
      .all(),
    env.COACH_DB.prepare(
      "SELECT AVG(primary_eph) AS avg_eph, COUNT(*) AS cnt FROM (SELECT primary_eph FROM daily_metrics WHERE primary_eph IS NOT NULL ORDER BY date DESC LIMIT 10)"
    ).first(),
    env.COACH_DB.prepare("SELECT value FROM runner_settings WHERE key = 'runner_pb'").first(),
    env.COACH_DB.prepare(
      "SELECT note_date, until_date, note_type, content FROM runner_notes WHERE COALESCE(until_date, note_date) >= ?1 ORDER BY note_date ASC LIMIT 8"
    )
      .bind(getTaipeiDateStr(-2))
      .all(),
    env.COACH_DB.prepare(
      "SELECT date, hrv, rhr, sleep_score, body_battery_wake, acwr FROM daily_metrics ORDER BY date DESC LIMIT 1"
    ).first(),
  ]);
  const races = racesRes.results || [];
  if (races.length === 0) {
    return "📭 目前雲端尚無未來目標賽事，請先用 YYYY-MM-DD|賽事名稱|距離km 新增賽事後再產生策略。";
  }
  let target = races[0];
  if (cleanSel) {
    const low = cleanSel.toLowerCase();
    const matched = races.find((r) => r.race_date === cleanSel || String(r.title || "").toLowerCase().includes(low));
    if (!matched) {
      return `⚠️ 找不到符合「${cleanSel}」的未來目標賽事，請先用 /races 確認日期或名稱。`;
    }
    target = matched;
  }

  const latestRaw = env.COACH_KV ? await env.COACH_KV.get("latest_context") : null;
  const latestCtx = safeJsonParse(latestRaw, {});
  const todayMs = new Date(`${today}T00:00:00Z`).getTime();
  const daysLeft = Math.round((new Date(`${target.race_date}T00:00:00Z`).getTime() - todayMs) / 86400000);
  const distKm = target.distance_km != null ? Number(target.distance_km) : null;
  const gainM = target.elevation_gain_m != null ? Number(target.elevation_gain_m) : 0;
  const ep = distKm != null ? Math.round((distKm + gainM / 100) * 10) / 10 : null;
  const baseEph = avgRow?.avg_eph ? Number(avgRow.avg_eph) : null;
  const estTime = ep && baseEph ? formatDurationHm(ep / baseEph) : null;
  const pbStr = pbRow?.value || "未覆蓋";
  const vdot = pbRow?.value ? calculateVdotPaces(pbRow.value) : null;
  const notesText = (notesRes.results || [])
    .map((n) => `- [${n.note_type}] ${n.note_date}: ${n.content}`)
    .join("\n");

  const readinessLine = latestRow
    ? `【目前恢復與負荷 (${latestRow.date})】ACWR ${latestRow.acwr ?? "-"} | HRV ${latestRow.hrv ?? "-"}ms | RHR ${latestRow.rhr ?? "-"}bpm | 睡眠 ${latestRow.sleep_score ?? "-"} | 電量 ${latestRow.body_battery_wake ?? "-"}%`
    : "";

  const targetTime = target.target_time ? String(target.target_time).trim() : null;
  const targetPace = targetTime && distKm ? formatTargetPace(targetTime, distKm) : null;
  const targetLine = targetTime
    ? `【目標完賽設定】${targetTime}${targetPace ? "（目標均速 " + targetPace + "）" : ""}`
    : "";

  const cacheKey = `strategy:${target.race_date}:${String(target.title || "").trim().toLowerCase()}`;
  const cacheSig = JSON.stringify({
    today,
    distKm,
    gainM,
    targetTime,
    pbStr,
    baseEph: baseEph ? baseEph.toFixed(1) : null,
    latestDate: latestRow?.date || null,
    notesHash: notesText,
  });
  if (!forceRefresh && env.COACH_KV) {
    const cachedRaw = await env.COACH_KV.get(cacheKey);
    const cached = safeJsonParse(cachedRaw, null);
    if (cached && cached.sig === cacheSig && cached.text) {
      return cached.text;
    }
  }

  const prompt = [
    `你是跑者的專屬馬拉松與百 K 超馬賽事策略師（今日台灣時間 ${today}）。`,
    "請根據下方目標賽事條件與跑者最新生理／跑力基準，直接產出一份高密度、可實戰執行的純文字繁體中文策略（嚴禁 ** 粗體、### 或 LaTeX，條列請用 •）：",
    `【目標賽事】${target.race_date}（倒數 ${daysLeft} 天）| ${target.title}`,
    `【賽道規格】距離：${distKm != null ? distKm + " km" : "未填"} | 總爬升：+${Math.round(gainM)} m${ep ? " | 耗力指數 " + ep + " EP" : ""}`,
    targetLine,
    baseEph ? `【山路實測基準】近 ${avgRow.cnt} 場平均 ${baseEph.toFixed(1)} EPH${estTime ? " → 推估完賽約 " + estTime : ""}` : "【山路實測基準】尚無足夠 EPH 紀錄",
    `【全馬基準 PB】${pbStr}${vdot ? ` (VDOT ${vdot.vdot} | E ${vdot.e_fast}~${vdot.e_slow} | M ${vdot.m})` : ""}`,
    readinessLine,
    latestCtx.zones_text ? `\n${latestCtx.zones_text}` : "",
    notesText ? `\n【近期跑者筆記與限制】\n${notesText}` : "",
    "\n請依序給出 4 段精簡指引：\n1. ⏱️ 目標完賽時間與分段配速策略（前半程控速、爬坡與後半程抗掉速）\n2. 💓 心率與強度天花板（對齊手錶 LTHR / Z2 邊界）\n3. 💧 每小時補水、補鈉（電解質）與碳水攝取節奏\n4. 🎒 賽前減量（Taper）與關鍵檢查重點",
  ]
    .filter(Boolean)
    .join("\n");

  const res = await invokeGeminiPrompt(env, prompt, latestCtx.candidate_models);
  if (res.ok && env.COACH_KV) {
    await env.COACH_KV.put(cacheKey, JSON.stringify({ sig: cacheSig, text: res.text }), {
      expirationTtl: STRATEGY_CACHE_TTL_SEC,
    });
  }
  return res.text;
}
