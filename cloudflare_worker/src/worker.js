/**
 * AI_Coach Edge Worker (Cloudflare Workers + D1 + KV)
 * Endpoints:
 *   GET  /health               -> Liveness check
 *   POST /api/ingest           -> Receives daily summary + races from GitHub Actions main.py
 *   GET  /api/bootstrap        -> Returns D1 races, deleted races, active notes, PB overrides & 90d history baseline
 *   GET  /dashboard            -> Private training cockpit UI (Magic Link / signed HttpOnly session)
 *   POST /dashboard/auth       -> Exchanges one-time KV login token for signed session cookie
 *   GET/POST/DEL /api/dashboard* -> Dashboard data & race/note/run mutations
 *   POST /tg/webhook           -> Bidirectional Telegram Bot coach, race/GPX manager, /run, /dashboard
 */

import { renderAuthGateHtml, renderDashboardHtml, renderMagicLoginPostHtml } from "./dashboard.js";

const TEXT_ENCODER = new TextEncoder();
const MAX_GPX_BYTES = 5 * 1024 * 1024; // 5 MiB safety cap
const MAX_GPX_SAMPLE_POINTS = 15000;
const SESSION_COOKIE_NAME = "ai_coach_session";
const SESSION_TTL_SEC = 7 * 86400;

function getSecret(env, key) {
  return String(env?.[key] || "").trim();
}

function safeJsonParse(raw, fallback = {}) {
  if (!raw) return fallback;
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : fallback;
  } catch {
    return fallback;
  }
}

function htmlResponse(html, status = 200, extraHeaders = {}) {
  return new Response(html, {
    status,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      ...extraHeaders,
    },
  });
}

function bytesToHex(bytes) {
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function hexToBytes(hex) {
  if (typeof hex !== "string" || hex.length % 2 !== 0 || !/^[0-9a-f]+$/i.test(hex)) return null;
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) {
    out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return out;
}

function parseCookies(cookieHeader) {
  const out = {};
  for (const part of String(cookieHeader || "").split(";")) {
    const eq = part.indexOf("=");
    if (eq <= 0) continue;
    out[part.slice(0, eq).trim()] = part.slice(eq + 1).trim();
  }
  return out;
}

async function deriveHmacKey(secret, usage) {
  return crypto.subtle.importKey("raw", TEXT_ENCODER.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, [usage]);
}

async function createSessionCookieHeader(env, ttlSec = SESSION_TTL_SEC) {
  const secret = getSecret(env, "COACH_INGEST_SECRET");
  if (!secret) return null;
  const expMs = Date.now() + ttlSec * 1000;
  const key = await deriveHmacKey(secret, "sign");
  const sig = await crypto.subtle.sign("HMAC", key, TEXT_ENCODER.encode(`v1.${expMs}`));
  const value = `${expMs}.${bytesToHex(sig)}`;
  return `${SESSION_COOKIE_NAME}=${value}; Max-Age=${ttlSec}; Path=/; HttpOnly; Secure; SameSite=Lax`;
}

async function isSessionCookieValid(request, env) {
  const secret = getSecret(env, "COACH_INGEST_SECRET");
  if (!secret) return false;
  const cookies = parseCookies(request.headers.get("cookie"));
  const raw = cookies[SESSION_COOKIE_NAME];
  if (!raw) return false;
  const dot = raw.indexOf(".");
  if (dot <= 0) return false;
  const expStr = raw.slice(0, dot);
  const sigHex = raw.slice(dot + 1);
  const expMs = Number(expStr);
  if (!Number.isFinite(expMs) || expMs <= Date.now()) return false;
  const sigBytes = hexToBytes(sigHex);
  if (!sigBytes) return false;
  const key = await deriveHmacKey(secret, "verify");
  return crypto.subtle.verify("HMAC", key, sigBytes, TEXT_ENCODER.encode(`v1.${expStr}`));
}

async function isDashboardAuthorized(request, env) {
  const secret = getSecret(env, "COACH_INGEST_SECRET");
  const provided = (request.headers.get("x-coach-secret") || "").trim();
  if (secret && provided && (await timingSafeEquals(provided, secret))) {
    return true;
  }
  return isSessionCookieValid(request, env);
}

async function timingSafeEquals(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) {
    return false;
  }
  const [hashA, hashB] = await Promise.all([
    crypto.subtle.digest("SHA-256", TEXT_ENCODER.encode(a)),
    crypto.subtle.digest("SHA-256", TEXT_ENCODER.encode(b)),
  ]);
  return crypto.subtle.timingSafeEqual(hashA, hashB);
}

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

function getTaipeiDateStr(offsetDays = 0) {
  const nowMs = Date.now() + 8 * 3600 * 1000 + offsetDays * 86400 * 1000;
  return new Date(nowMs).toISOString().slice(0, 10);
}

function parseRaceLines(text) {
  const results = [];
  const rawChunks = String(text || "").split(/[\n;]+/);
  for (const chunk of rawChunks) {
    const trimmed = chunk.trim();
    if (!trimmed) continue;
    const parts = trimmed.split("|").map((p) => p.trim());
    if (parts.length < 2) continue;
    const [raceDate, title, distRaw] = parts;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(raceDate) || !title) continue;
    let distKm = null;
    if (distRaw !== undefined && distRaw !== "") {
      const parsed = Number(distRaw.replace(/km$/i, "").trim());
      if (Number.isFinite(parsed) && parsed > 0) {
        distKm = Math.round(parsed * 10) / 10;
      }
    }
    results.push({ race_date: raceDate, title, distance_km: distKm });
  }
  return results;
}

function formatDurationHm(hours) {
  const totalMins = Math.max(0, Math.round(Number(hours || 0) * 60));
  const h = Math.floor(totalMins / 60);
  const m = totalMins % 60;
  return `${h}h${String(m).padStart(2, "0")}m`;
}

function calculateVdotPaces(pbStr) {
  const cleanPb = String(pbStr || "").trim();
  if (!/^\d{1,2}:[0-5]\d(?::[0-5]\d)?$/.test(cleanPb)) return null;
  const parts = cleanPb.split(":").map(Number);
  let totalMin = 0;
  if (parts.length === 2) totalMin = parts[0] * 60 + parts[1];
  else if (parts.length === 3) totalMin = parts[0] * 60 + parts[1] + parts[2] / 60;
  else return null;
  if (totalMin < 60) return null;

  const d = 42195.0;
  const v = d / totalMin;
  const vo2 = -4.6 + 0.182258 * v + 0.000104 * v * v;
  const pct =
    0.8 +
    0.1894393 * Math.exp(-0.012778 * totalMin) +
    0.2989558 * Math.exp(-0.1932605 * totalMin);
  const vdot = vo2 / pct;

  const paceForPct = (p) => {
    const targetVo2 = vdot * p;
    const disc = 0.182258 ** 2 - 4 * 0.000104 * (-4.6 - targetVo2);
    if (disc < 0) return "N/A";
    const spd = (-0.182258 + Math.sqrt(disc)) / (2 * 0.000104);
    const secPerKm = Math.round((1000.0 / spd) * 60);
    return `${Math.floor(secPerKm / 60)}:${String(secPerKm % 60).padStart(2, "0")}`;
  };

  return {
    vdot: vdot.toFixed(1),
    e_fast: paceForPct(0.74),
    e_slow: paceForPct(0.65),
    m: paceForPct(0.8),
    t: paceForPct(0.88),
    i: paceForPct(0.98),
    r: paceForPct(1.08),
  };
}

function parseGpxStats(gpxText) {
  const hasTrkpt = /<trkpt\b/i.test(gpxText);
  const tagName = hasTrkpt ? "trkpt" : "rtept";
  const tagRegex = new RegExp(`<${tagName}\\b([^>]*?)(?:/>|>([\\s\\S]*?)<\\/${tagName}>)`, "gi");
  const rawPoints = [];
  let match;
  while ((match = tagRegex.exec(gpxText)) !== null) {
    const attrs = match[1];
    const inner = match[2] || "";
    const latM = /\blat=["']([^"']+)["']/i.exec(attrs);
    const lonM = /\blon=["']([^"']+)["']/i.exec(attrs);
    if (!latM || !lonM) continue;
    const lat = Number(latM[1]);
    const lon = Number(lonM[1]);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    const eleM = inner ? /<ele>\s*([^<]+)\s*<\/ele>/i.exec(inner) : null;
    const ele = eleM && Number.isFinite(Number(eleM[1])) ? Number(eleM[1]) : null;
    rawPoints.push({ lat, lon, ele });
  }
  if (rawPoints.length < 2) return null;

  const stride = rawPoints.length > MAX_GPX_SAMPLE_POINTS ? Math.ceil(rawPoints.length / MAX_GPX_SAMPLE_POINTS) : 1;
  const points = [];
  if (stride === 1) {
    points.push(...rawPoints);
  } else {
    for (let idx = 0; idx < rawPoints.length; idx += stride) {
      points.push(rawPoints[idx]);
    }
    if ((rawPoints.length - 1) % stride !== 0) {
      points.push(rawPoints[rawPoints.length - 1]);
    }
  }
  if (points.length < 2) return null;

  const toRad = (deg) => (deg * Math.PI) / 180;
  let distMeters = 0;
  let gainMeters = 0;
  let lossMeters = 0;
  let lastEle = points[0].ele;

  for (let i = 1; i < points.length; i++) {
    const prev = points[i - 1];
    const curr = points[i];
    const dLat = toRad(curr.lat - prev.lat);
    const dLon = toRad(curr.lon - prev.lon);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(prev.lat)) * Math.cos(toRad(curr.lat)) * Math.sin(dLon / 2) ** 2;
    distMeters += 6371000 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));

    if (curr.ele !== null && lastEle !== null) {
      const diff = curr.ele - lastEle;
      // Ignore tiny <1.5m elevation jitter
      if (diff >= 1.5) {
        gainMeters += diff;
        lastEle = curr.ele;
      } else if (diff <= -1.5) {
        lossMeters += Math.abs(diff);
        lastEle = curr.ele;
      }
    } else if (curr.ele !== null) {
      lastEle = curr.ele;
    }
  }

  const distKm = Math.round((distMeters / 1000) * 10) / 10;
  const gainM = Math.round(gainMeters);
  const lossM = Math.round(lossMeters);
  const ep = Math.round((distKm + gainM / 100) * 10) / 10;
  return { points: rawPoints.length, distKm, gainM, lossM, ep };
}

async function sendTelegramMessage(env, chatId, text, options = {}) {
  const token = getSecret(env, "TG_TOKEN");
  if (!token || !chatId) {
    console.warn("sendTelegramMessage skipped: missing TG_TOKEN or chatId", { hasToken: Boolean(token), chatId });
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
      console.error("TG sendMessage failed:", resp.status, errBody);
    } else {
      console.log("TG sendMessage ok:", resp.status);
    }
  }
}

function cleanAiText(text) {
  let out = String(text || "");
  out = out.replace(/\$?\s*(?:\\rightarrow|\\to)\s*\$?/g, "→");
  out = out.replace(/\*\*(.*?)\*\*/g, "$1");
  out = out.replace(/(^|\n)#{1,6}\s*/g, "$1");
  out = out.replace(/(^|\n)[ \t]*\*[ \t]+/g, "$1• ");
  return out.trim();
}


async function upsertRaceInD1(env, { race_date, title, distance_km = null, elevation_gain_m = null, source = "manual" }) {
  const nowIso = new Date().toISOString();
  const cleanTitle = title.trim();
  const existing = await env.COACH_DB.prepare(
    "SELECT id, distance_km, elevation_gain_m, deleted FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2))"
  )
    .bind(race_date, cleanTitle)
    .first();

  if (existing) {
    if (existing.deleted === 1) {
      if (source === "repo") {
        return { status: "deleted_skipped", race_date, title: cleanTitle, distance_km: existing.distance_km, elevation_gain_m: existing.elevation_gain_m };
      }
      await env.COACH_DB.prepare(
        "UPDATE races SET deleted = 0, distance_km = COALESCE(?1, distance_km), elevation_gain_m = COALESCE(?2, elevation_gain_m), source = ?3, updated_at = ?4 WHERE id = ?5"
      )
        .bind(distance_km, elevation_gain_m, source, nowIso, existing.id)
        .run();
      return { status: "inserted", race_date, title: cleanTitle, distance_km: distance_km ?? existing.distance_km, elevation_gain_m: elevation_gain_m ?? existing.elevation_gain_m };
    }
    const needsDist =
      distance_km != null &&
      (source === "repo" ? existing.distance_km == null : existing.distance_km !== distance_km);
    const needsGain =
      elevation_gain_m != null &&
      (source === "repo" ? existing.elevation_gain_m == null : existing.elevation_gain_m !== elevation_gain_m);
    if (needsDist || needsGain) {
      await env.COACH_DB.prepare(
        "UPDATE races SET distance_km = COALESCE(?1, distance_km), elevation_gain_m = COALESCE(?2, elevation_gain_m), updated_at = ?3 WHERE id = ?4"
      )
        .bind(distance_km, elevation_gain_m, nowIso, existing.id)
        .run();
      return { status: "updated", race_date, title: cleanTitle, distance_km: distance_km ?? existing.distance_km, elevation_gain_m: elevation_gain_m ?? existing.elevation_gain_m };
    }
    return { status: "duplicate", race_date, title: cleanTitle, distance_km: existing.distance_km, elevation_gain_m: existing.elevation_gain_m };
  }

  await env.COACH_DB.prepare(
    "INSERT INTO races (race_date, title, distance_km, elevation_gain_m, source, deleted, created_at, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, 0, ?6, ?7)"
  )
    .bind(race_date, cleanTitle, distance_km, elevation_gain_m, source, nowIso, nowIso)
    .run();
  return { status: "inserted", race_date, title: cleanTitle, distance_km, elevation_gain_m };
}

async function handleIngest(request, env) {
  let body;
  try {
    body = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: "Invalid JSON body" }, 400);
  }

  const nowIso = new Date().toISOString();
  const metrics = body.daily_metrics || {};
  if (metrics.date) {
    await env.COACH_DB.prepare(
      `INSERT INTO daily_metrics (
        date, vo2max, fitness_age, rhr, hrv, hrv_status, sleep_score, sleep_hours,
        spo2_avg, body_battery_wake, stress_avg, acwr, run_km_7d, run_km_28d_avg,
        primary_title, primary_dist_km, primary_ep, primary_eph, ai_summary, updated_at
      ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18, ?19, ?20)
      ON CONFLICT(date) DO UPDATE SET
        vo2max=excluded.vo2max, fitness_age=excluded.fitness_age, rhr=excluded.rhr,
        hrv=excluded.hrv, hrv_status=excluded.hrv_status, sleep_score=excluded.sleep_score,
        sleep_hours=excluded.sleep_hours, spo2_avg=excluded.spo2_avg,
        body_battery_wake=excluded.body_battery_wake, stress_avg=excluded.stress_avg,
        acwr=excluded.acwr, run_km_7d=excluded.run_km_7d, run_km_28d_avg=excluded.run_km_28d_avg,
        primary_title=excluded.primary_title, primary_dist_km=excluded.primary_dist_km,
        primary_ep=excluded.primary_ep, primary_eph=excluded.primary_eph,
        ai_summary=excluded.ai_summary, updated_at=excluded.updated_at`
    )
      .bind(
        metrics.date,
        metrics.vo2max ?? null,
        metrics.fitness_age ?? null,
        metrics.rhr ?? null,
        metrics.hrv ?? null,
        metrics.hrv_status ?? null,
        metrics.sleep_score ?? null,
        metrics.sleep_hours ?? null,
        metrics.spo2_avg ?? null,
        metrics.body_battery_wake ?? null,
        metrics.stress_avg ?? null,
        metrics.acwr ?? null,
        metrics.run_km_7d ?? null,
        metrics.run_km_28d_avg ?? null,
        metrics.primary_title ?? null,
        metrics.primary_dist_km ?? null,
        metrics.primary_ep ?? null,
        metrics.primary_eph ?? null,
        body.ai_advice_summary ?? null,
        nowIso
      )
      .run();
  }

  let seededRaces = 0;
  if (Array.isArray(body.races)) {
    for (const r of body.races) {
      if (r && r.date && r.title) {
        const res = await upsertRaceInD1(env, {
          race_date: String(r.date).slice(0, 10),
          title: String(r.title),
          distance_km: r.distance_km ?? null,
          elevation_gain_m: r.elevation_gain_m ?? null,
          source: r.source || "repo",
        });
        if (res.status === "inserted") seededRaces++;
      }
    }
  }

  if (env.COACH_KV) {
    const kvPayload = {
      date: metrics.date || getTaipeiDateStr(),
      candidate_models: Array.isArray(body.candidate_models) ? body.candidate_models : [],
      ai_full_text: body.ai_full_text || "",
      ai_advice: body.ai_advice || "",
      zones_text: body.zones_text || "",
      eph_baseline_text: body.eph_baseline_text || "",
      updated_at: nowIso,
    };
    await env.COACH_KV.put("latest_context", JSON.stringify(kvPayload));
  }

  return jsonResponse({ ok: true, seeded_races: seededRaces });
}

async function fetchHistorySummary(env, days = 90) {
  const cutoff = getTaipeiDateStr(-days);
  return env.COACH_DB.prepare(
    `SELECT
      COUNT(*) AS days_recorded,
      MIN(date) AS first_date,
      MAX(date) AS last_date,
      ROUND(AVG(hrv), 1) AS avg_hrv_90d,
      ROUND(AVG(rhr), 1) AS avg_rhr_90d,
      ROUND(AVG(body_battery_wake), 0) AS avg_bb_wake_90d,
      ROUND(AVG(stress_avg), 0) AS avg_stress_90d,
      MAX(vo2max) AS peak_vo2max_90d,
      MIN(vo2max) AS min_vo2max_90d,
      MAX(run_km_7d) AS peak_run_km_7d,
      MAX(acwr) AS peak_acwr_90d,
      MAX(primary_ep) AS peak_ep_90d,
      ROUND(AVG(primary_eph), 1) AS avg_eph_90d
    FROM daily_metrics
    WHERE date >= ?1`
  )
    .bind(cutoff)
    .first();
}

async function handleBootstrap(env) {
  const minDate = getTaipeiDateStr(-7);
  const today = getTaipeiDateStr(0);

  const [racesRes, deletedRes, notesRes, settingsRes, historySummary, recentMetricsRes] = await Promise.all([
    env.COACH_DB.prepare(
      "SELECT race_date AS date, title, distance_km, elevation_gain_m, source FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC"
    )
      .bind(minDate)
      .all(),
    env.COACH_DB.prepare(
      "SELECT race_date AS date, title FROM races WHERE deleted = 1 AND race_date >= ?1"
    )
      .bind(minDate)
      .all(),
    env.COACH_DB.prepare(
      "SELECT id, note_date, until_date, note_type, content, created_at FROM runner_notes WHERE COALESCE(until_date, note_date) >= ?1 ORDER BY note_date ASC, id DESC LIMIT 20"
    )
      .bind(today)
      .all(),
    env.COACH_DB.prepare("SELECT key, value FROM runner_settings").all(),
    fetchHistorySummary(env, 90),
    env.COACH_DB.prepare(
      "SELECT date, rhr, hrv, hrv_status, sleep_score, sleep_hours, spo2_avg, body_battery_wake, stress_avg, acwr FROM daily_metrics ORDER BY date DESC LIMIT 7"
    ).all(),
  ]);

  const overrides = {};
  for (const row of settingsRes.results || []) {
    overrides[row.key] = row.value;
  }

  return jsonResponse({
    ok: true,
    races: racesRes.results || [],
    deleted_races: deletedRes.results || [],
    notes: notesRes.results || [],
    overrides,
    history_summary: historySummary || {},
    recent_metrics: recentMetricsRes.results || [],
  });
}

async function resolveGeminiModels(env, geminiKey, syncedModels) {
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
      const byGen = new Map();
      for (const m of data.models || []) {
        if (!Array.isArray(m.supportedGenerationMethods) || !m.supportedGenerationMethods.includes("generateContent")) continue;
        const name = String(m.name || "").replace(/^models\//, "");
        if (!/(flash|hydrogen)/i.test(name) || /(image|tts|audio|live|thinking)/i.test(name)) continue;
        const verM = /gemini-(\d+)(?:\.(\d+))?/i.exec(name);
        if (!verM) continue;
        const major = Number(verM[1]), minor = Number(verM[2] || 0);
        const score = major * 1000 + minor * 10 - (/lite/i.test(name) ? 1 : 0);
        const prev = byGen.get(major);
        if (!prev || score > prev.score) byGen.set(major, { name, score });
      }
      const dynamic = [...byGen.entries()].sort((a, b) => b[0] - a[0]).map((e) => e[1].name);
      if (dynamic.length > 0) {
        if (env.COACH_KV) await env.COACH_KV.put("models_cache", JSON.stringify(dynamic), { expirationTtl: 21600 });
        return clean([...dynamic, ...fallback]);
      }
    }
  } catch (err) {
    console.warn("Gemini dynamic model scan failed:", err);
  }
  return fallback;
}

async function invokeGeminiPrompt(env, promptText, syncedModels) {
  const geminiKey = getSecret(env, "GEMINI_API_KEY");
  if (!geminiKey) {
    return "⚠️ Edge Worker 尚未設定 GEMINI_API_KEY Secret，暫無法線上問答。";
  }
  const models = await resolveGeminiModels(env, geminiKey, syncedModels);
  for (const model of models) {
    try {
      const resp = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(geminiKey)}`,
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            contents: [{ role: "user", parts: [{ text: promptText }] }],
          }),
        }
      );
      if (!resp.ok) {
        const errSnippet = await resp.text().catch(() => "");
        console.error("Gemini ask error:", model, resp.status, errSnippet.slice(0, 200));
        continue;
      }
      const data = await resp.json();
      const reply = data?.candidates?.[0]?.content?.parts?.[0]?.text;
      if (reply) return cleanAiText(reply);
    } catch (err) {
      console.error("Gemini ask network/parse error:", model, err);
    }
  }
  return "⚠️ Gemini 暫時繁忙或連線異常，請稍後再試一次。";
}

async function askGeminiWithContext(env, userQuestion) {
  const latestRaw = env.COACH_KV ? await env.COACH_KV.get("latest_context") : null;
  const latestCtx = safeJsonParse(latestRaw, {});
  const today = getTaipeiDateStr(0);

  const [notesRes, liveRacesRes, pbRow] = await Promise.all([
    env.COACH_DB.prepare(
      "SELECT note_date, until_date, note_type, content FROM runner_notes WHERE COALESCE(until_date, note_date) >= ?1 ORDER BY note_date ASC LIMIT 10"
    )
      .bind(getTaipeiDateStr(-2))
      .all(),
    env.COACH_DB.prepare(
      "SELECT race_date, title, distance_km, elevation_gain_m FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC LIMIT 10"
    )
      .bind(today)
      .all(),
    env.COACH_DB.prepare("SELECT value FROM runner_settings WHERE key = 'runner_pb'").first(),
  ]);

  const notesText = (notesRes.results || [])
    .map((n) => `- [${n.note_type}] ${n.note_date}${n.until_date ? "~" + n.until_date : ""}: ${n.content}`)
    .join("\n");
  const liveRacesText = (liveRacesRes.results || [])
    .map((r) => `- ${r.race_date}: ${r.title}${r.distance_km ? " | " + r.distance_km + "km" : ""}${r.elevation_gain_m ? " | +" + Math.round(r.elevation_gain_m) + "m" : ""}`)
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

  return invokeGeminiPrompt(env, `${systemPrompt}\n\n跑者提問：${userQuestion}`, latestCtx.candidate_models);
}

async function buildWeeklyDigestText(env) {
  const cutoff7 = getTaipeiDateStr(-6);
  const cutoff14 = getTaipeiDateStr(-14);
  const { results } = await env.COACH_DB.prepare(
    `SELECT date, vo2max, rhr, hrv, sleep_score, sleep_hours, body_battery_wake, stress_avg, acwr, run_km_7d, primary_ep, primary_eph
     FROM daily_metrics WHERE date >= ?1 ORDER BY date DESC`
  )
    .bind(cutoff14)
    .all();
  const rows = results || [];
  if (rows.length === 0) {
    return "ℹ️ 尚無雲端歷史紀錄可供彙整週報，待日報累積後即可使用 /weekly。";
  }
  const curRows = rows.filter((r) => r.date >= cutoff7);
  if (curRows.length === 0) {
    return "ℹ️ 近 7 日尚無雲端歸檔紀錄可供彙整週報（待日報累積後即可使用 /weekly）。";
  }
  const prevRows = rows.filter((r) => r.date < cutoff7);
  const avg = (list, key, digits = 1) => {
    const vals = list.map((r) => r[key]).filter((v) => v != null && Number.isFinite(Number(v))).map(Number);
    return vals.length ? (vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(digits) : "-";
  };
  const latestKm7 = curRows[0]?.run_km_7d;
  const prevKm7 = prevRows[0]?.run_km_7d;
  let kmDiffStr = "";
  if (latestKm7 != null && prevKm7 != null && Number(prevKm7) > 0) {
    const pct = ((Number(latestKm7) - Number(prevKm7)) / Number(prevKm7)) * 100;
    const warn = pct > 10 ? " ⚠️ 增幅 >10%" : "";
    kmDiffStr = ` (較前週 ${pct >= 0 ? "+" : ""}${pct.toFixed(0)}%${warn})`;
  }
  const peakEp = Math.max(0, ...curRows.map((r) => Number(r.primary_ep) || 0));
  const ephVals = curRows.map((r) => r.primary_eph).filter((v) => v != null).map(Number);
  const lines = [
    `📅 【近 7 日雲端週訓總結】(${curRows[curRows.length - 1].date} ~ ${curRows[0].date}，歸檔 ${curRows.length} 天)`,
    `• 7 日跑量：${latestKm7 != null ? Number(latestKm7).toFixed(1) + " km" : "-"}${kmDiffStr} | 最新 ACWR：${curRows[0]?.acwr ?? "-"}`,
    `• 生理恢復均值：HRV ${avg(curRows, "hrv", 0)}ms | RHR ${avg(curRows, "rhr", 0)}bpm | 起床電量 ${avg(curRows, "body_battery_wake", 0)}% | 壓力 ${avg(curRows, "stress_avg", 0)}`,
    `• 睡眠均值：分數 ${avg(curRows, "sleep_score", 0)} | 時數 ${avg(curRows, "sleep_hours", 1)}h`,
  ];
  if (peakEp > 0 || ephVals.length > 0) {
    lines.push(`• 山徑／爬坡：最高單場 ${peakEp.toFixed(1)} EP${ephVals.length ? " | 均 " + (ephVals.reduce((a, b) => a + b, 0) / ephVals.length).toFixed(1) + " EPH" : ""}`);
  }
  return lines.join("\n");
}

async function generateRaceStrategyText(env, raceSelector = "") {
  const today = getTaipeiDateStr(0);
  const cleanSel = String(raceSelector || "").trim();
  const [racesRes, avgRow, pbRow, notesRes, latestRow] = await Promise.all([
    env.COACH_DB.prepare(
      "SELECT race_date, title, distance_km, elevation_gain_m FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC LIMIT 20"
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

  const prompt = [
    `你是跑者的專屬馬拉松與百 K 超馬賽事策略師（今日台灣時間 ${today}）。`,
    "請根據下方目標賽事條件與跑者最新生理／跑力基準，直接產出一份高密度、可實戰執行的純文字繁體中文策略（嚴禁 ** 粗體、### 或 LaTeX，條列請用 •）：",
    `【目標賽事】${target.race_date}（倒數 ${daysLeft} 天）| ${target.title}`,
    `【賽道規格】距離：${distKm != null ? distKm + " km" : "未填"} | 總爬升：+${Math.round(gainM)} m${ep ? " | 耗力指數 " + ep + " EP" : ""}`,
    baseEph ? `【山路實測基準】近 ${avgRow.cnt} 場平均 ${baseEph.toFixed(1)} EPH${estTime ? " → 推估完賽約 " + estTime : ""}` : "【山路實測基準】尚無足夠 EPH 紀錄",
    `【全馬基準 PB】${pbStr}${vdot ? ` (VDOT ${vdot.vdot} | E ${vdot.e_fast}~${vdot.e_slow} | M ${vdot.m})` : ""}`,
    readinessLine,
    latestCtx.zones_text ? `\n${latestCtx.zones_text}` : "",
    notesText ? `\n【近期跑者筆記與限制】\n${notesText}` : "",
    "\n請依序給出 4 段精簡指引：\n1. ⏱️ 目標完賽時間與分段配速策略（前半程控速、爬坡與後半程抗掉速）\n2. 💓 心率與強度天花板（對齊手錶 LTHR / Z2 邊界）\n3. 💧 每小時補水、補鈉（電解質）與碳水攝取節奏\n4. 🎒 賽前減量（Taper）與關鍵檢查重點",
  ]
    .filter(Boolean)
    .join("\n");

  return invokeGeminiPrompt(env, prompt, latestCtx.candidate_models);
}

async function triggerGitHubDispatch(env) {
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
  console.error("GitHub dispatch failed:", ghResp.status, errBody.slice(0, 300));
  return { ok: false, status: ghResp.status, error: errBody.slice(0, 200) };
}

async function handleDashboardData(env, daysParam) {
  const days = Math.min(365, Math.max(7, Number(daysParam) || 90));
  const cutoff = getTaipeiDateStr(-days);
  const today = getTaipeiDateStr(0);

  const [metricsRes, racesRes, notesRes, settingsRes, historySummary, ephRes] = await Promise.all([
    env.COACH_DB.prepare(
      `SELECT date, vo2max, fitness_age, rhr, hrv, hrv_status, sleep_score, sleep_hours, spo2_avg,
              body_battery_wake, stress_avg, acwr, run_km_7d, run_km_28d_avg,
              primary_title, primary_dist_km, primary_ep, primary_eph, ai_summary
       FROM daily_metrics WHERE date >= ?1 ORDER BY date ASC`
    )
      .bind(cutoff)
      .all(),
    env.COACH_DB.prepare(
      "SELECT race_date AS date, title, distance_km, elevation_gain_m, source FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC"
    )
      .bind(today)
      .all(),
    env.COACH_DB.prepare(
      "SELECT id, note_date, until_date, note_type, content, created_at FROM runner_notes WHERE COALESCE(until_date, note_date) >= ?1 ORDER BY note_date ASC, id DESC LIMIT 30"
    )
      .bind(getTaipeiDateStr(-7))
      .all(),
    env.COACH_DB.prepare("SELECT key, value FROM runner_settings").all(),
    fetchHistorySummary(env, days),
    env.COACH_DB.prepare(
      "SELECT AVG(primary_eph) AS avg_eph FROM (SELECT primary_eph FROM daily_metrics WHERE primary_eph IS NOT NULL ORDER BY date DESC LIMIT 10)"
    ).first(),
  ]);

  const overrides = {};
  for (const row of settingsRes.results || []) {
    overrides[row.key] = row.value;
  }
  const latestRaw = env.COACH_KV ? await env.COACH_KV.get("latest_context") : null;
  const latestCtx = safeJsonParse(latestRaw, {});

  return jsonResponse({
    ok: true,
    days,
    metrics: metricsRes.results || [],
    races: racesRes.results || [],
    notes: notesRes.results || [],
    overrides,
    history_summary: historySummary || {},
    eph_avg: ephRes?.avg_eph ? Number(ephRes.avg_eph) : null,
    latest_context: {
      date: latestCtx.date || null,
      ai_advice: latestCtx.ai_advice || "",
      zones_text: latestCtx.zones_text || "",
      eph_baseline_text: latestCtx.eph_baseline_text || "",
      updated_at: latestCtx.updated_at || null,
    },
  });
}

async function handleTelegramUpdate(update, env, origin = "") {
  const msg = update?.message || update?.edited_message;
  if (!msg) return;
  const chatId = String(msg.chat?.id || "");
  const expectedChatId = getSecret(env, "TG_CHAT_ID");
  if (expectedChatId && chatId !== expectedChatId) {
    console.warn("TG webhook ignored unauthorized chatId", { incomingChatId: chatId, incomingLast4: chatId.slice(-4), expectedLast4: expectedChatId.slice(-4), chatType: msg.chat?.type });
    return;
  }
  console.log("TG webhook accepted", { chatType: msg.chat?.type, textLen: String(msg.text || msg.caption || "").length });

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
        "• 直接打字問問題 → 依今日最新報表、即時賽事與筆記回答",
      ].join("\n")
    );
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
      "SELECT race_date, title, distance_km, elevation_gain_m, source FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC"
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
      lines.push(`• ${r.race_date} (倒數 ${days} 天) ${r.title} | ${dist}${gain}`);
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

  // 5. General Q&A -> Gemini AI
  const answer = await askGeminiWithContext(env, text);
  await sendTelegramMessage(env, chatId, answer);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const ingestSecret = getSecret(env, "COACH_INGEST_SECRET");

    if (request.method === "GET" && url.pathname === "/health") {
      return jsonResponse({ ok: true, service: "ai-coach-edge" });
    }

    if (request.method === "GET" && url.pathname === "/manifest.json") {
      return new Response(
        JSON.stringify({
          name: "AI_Coach 私人訓練戰情室",
          short_name: "AI_Coach",
          start_url: "/dashboard",
          scope: "/",
          display: "standalone",
          background_color: "#0b1120",
          theme_color: "#0b1120",
          icons: [{ src: "/icon.svg", sizes: "any", type: "image/svg+xml" }],
        }),
        {
          status: 200,
          headers: {
            "content-type": "application/manifest+json; charset=utf-8",
            "cache-control": "public, max-age=86400",
          },
        }
      );
    }

    if (request.method === "GET" && url.pathname === "/icon.svg") {
      const svgIcon = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><rect width="128" height="128" rx="28" fill="#0b1120"/><rect x="8" y="8" width="112" height="112" rx="22" fill="#111827" stroke="#38bdf8" stroke-width="4"/><path d="M24 84 L46 66 L64 74 L86 42 L104 52" fill="none" stroke="#22c55e" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/><circle cx="86" cy="42" r="7" fill="#38bdf8"/><text x="64" y="106" text-anchor="middle" fill="#e2e8f0" font-family="system-ui,sans-serif" font-weight="700" font-size="18">COACH</text></svg>`;
      return new Response(svgIcon, {
        status: 200,
        headers: {
          "content-type": "image/svg+xml; charset=utf-8",
          "cache-control": "public, max-age=86400",
        },
      });
    }

    if (url.pathname === "/api/ingest" && request.method === "POST") {
      const provided = (request.headers.get("x-coach-secret") || "").trim();
      if (!(await timingSafeEquals(provided, ingestSecret))) {
        return jsonResponse({ ok: false, error: "Unauthorized" }, 401);
      }
      return handleIngest(request, env);
    }

    if (url.pathname === "/api/bootstrap" && request.method === "GET") {
      const provided = (request.headers.get("x-coach-secret") || "").trim();
      if (!(await timingSafeEquals(provided, ingestSecret))) {
        return jsonResponse({ ok: false, error: "Unauthorized" }, 401);
      }
      return handleBootstrap(env);
    }

    if (url.pathname === "/dashboard" && request.method === "GET") {
      const token = (url.searchParams.get("token") || "").trim();
      if (token) {
        if (!env.COACH_KV) {
          return htmlResponse(renderAuthGateHtml("Worker 尚未綁定 COACH_KV，無法使用登入連結。"), 503);
        }
        const exists = await env.COACH_KV.get(`dash_login:${token}`);
        if (!exists) {
          return htmlResponse(renderAuthGateHtml("一次性登入連結已過期或已使用，請回 Telegram 輸入 /dashboard 重新取得。"), 401);
        }
        return htmlResponse(renderMagicLoginPostHtml(token), 200);
      }
      if (!(await isSessionCookieValid(request, env))) {
        return htmlResponse(renderAuthGateHtml(), 401);
      }
      return htmlResponse(renderDashboardHtml(), 200);
    }

    if (url.pathname === "/dashboard/auth" && request.method === "POST") {
      let token = "";
      try {
        const fd = await request.formData();
        token = String(fd.get("token") || "").trim();
      } catch {
        return htmlResponse(renderAuthGateHtml("登入請求格式錯誤。"), 400);
      }
      if (!token || !env.COACH_KV) {
        return htmlResponse(renderAuthGateHtml("無效的一次性登入憑證。"), 401);
      }
      const key = `dash_login:${token}`;
      const exists = await env.COACH_KV.get(key);
      if (!exists) {
        return htmlResponse(renderAuthGateHtml("一次性登入連結已過期或已使用，請回 Telegram 輸入 /dashboard 重新取得。"), 401);
      }
      await env.COACH_KV.delete(key);
      const cookieHeader = await createSessionCookieHeader(env, SESSION_TTL_SEC);
      if (!cookieHeader) {
        return htmlResponse(renderAuthGateHtml("Worker 尚未設定 COACH_INGEST_SECRET。"), 503);
      }
      return new Response(null, {
        status: 303,
        headers: {
          location: "/dashboard",
          "set-cookie": cookieHeader,
          "cache-control": "no-store",
        },
      });
    }

    if (url.pathname.startsWith("/api/dashboard")) {
      if (request.method !== "GET") {
        const reqOrigin = request.headers.get("origin");
        if (reqOrigin && reqOrigin !== url.origin) {
          return jsonResponse({ ok: false, error: "Forbidden origin" }, 403);
        }
      }
      if (url.pathname === "/api/dashboard/logout" && request.method === "POST") {
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: {
            "content-type": "application/json; charset=utf-8",
            "set-cookie": `${SESSION_COOKIE_NAME}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Lax`,
          },
        });
      }
      if (!(await isDashboardAuthorized(request, env))) {
        return jsonResponse({ ok: false, error: "Unauthorized" }, 401);
      }

      if (url.pathname === "/api/dashboard" && request.method === "GET") {
        return handleDashboardData(env, url.searchParams.get("days"));
      }

      if (url.pathname === "/api/dashboard/races" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        const raceDate = String(body.race_date || "").slice(0, 10);
        const title = String(body.title || "").trim();
        const origDate = body.orig_race_date ? String(body.orig_race_date).slice(0, 10) : null;
        const origTitle = body.orig_title ? String(body.orig_title).trim() : null;
        if (!/^\d{4}-\d{2}-\d{2}$/.test(raceDate) || !title) {
          return jsonResponse({ ok: false, error: "請提供有效 YYYY-MM-DD 日期與賽事名稱" }, 400);
        }
        const distKm = body.distance_km != null && body.distance_km !== "" && Number.isFinite(Number(body.distance_km)) && Number(body.distance_km) > 0
          ? Math.round(Number(body.distance_km) * 10) / 10
          : null;
        const gainM = body.elevation_gain_m != null && body.elevation_gain_m !== "" && Number.isFinite(Number(body.elevation_gain_m)) && Number(body.elevation_gain_m) >= 0
          ? Math.round(Number(body.elevation_gain_m))
          : null;
        if (origDate && origTitle) {
          const origRow = await env.COACH_DB.prepare(
            "SELECT id FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2)) AND deleted = 0"
          )
            .bind(origDate, origTitle)
            .first();
          if (!origRow) {
            return jsonResponse({ ok: false, error: "找不到要更新的賽事（可能已被刪除）" }, 404);
          }
          const sameIdentity = origDate === raceDate && origTitle.toLowerCase() === title.toLowerCase();
          if (!sameIdentity) {
            const clash = await env.COACH_DB.prepare(
              "SELECT id FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2)) AND deleted = 0"
            )
              .bind(raceDate, title)
              .first();
            if (clash) {
              return jsonResponse({ ok: false, error: "目標日期與名稱已有另一筆進行中賽事" }, 409);
            }
          }
          const stmts = [];
          if (!(origDate === raceDate && origTitle === title)) {
            stmts.push(
              env.COACH_DB.prepare(
                "DELETE FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2)) AND deleted = 1"
              ).bind(raceDate, title)
            );
          }
          stmts.push(
            env.COACH_DB.prepare(
              "UPDATE races SET race_date = ?1, title = ?2, distance_km = ?3, elevation_gain_m = ?4, source = 'dashboard', updated_at = ?5 WHERE id = ?6"
            ).bind(raceDate, title, distKm, gainM, new Date().toISOString(), origRow.id)
          );
          await env.COACH_DB.batch(stmts);
          return jsonResponse({ ok: true, result: { status: "updated", race_date: raceDate, title, distance_km: distKm, elevation_gain_m: gainM } });
        }
        const res = await upsertRaceInD1(env, {
          race_date: raceDate,
          title,
          distance_km: distKm,
          elevation_gain_m: gainM,
          source: "dashboard",
        });
        return jsonResponse({ ok: true, result: res });
      }

      if (url.pathname === "/api/dashboard/races" && request.method === "DELETE") {
        const body = await request.json().catch(() => ({}));
        const raceDate = String(body.race_date || "").slice(0, 10);
        const title = String(body.title || "").trim();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(raceDate) || !title) {
          return jsonResponse({ ok: false, error: "請提供賽事日期與名稱" }, 400);
        }
        const info = await env.COACH_DB.prepare(
          "UPDATE races SET deleted = 1, updated_at = ?1 WHERE race_date = ?2 AND lower(trim(title)) = lower(trim(?3)) AND deleted = 0"
        )
          .bind(new Date().toISOString(), raceDate, title)
          .run();
        return jsonResponse({ ok: true, changes: info?.meta?.changes || 0 });
      }

      if (url.pathname === "/api/dashboard/notes" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        const noteId = body.id != null ? Number(body.id) : null;
        const noteDate = String(body.note_date || "").slice(0, 10);
        const untilRaw = body.until_date ? String(body.until_date).slice(0, 10) : null;
        const noteType = body.note_type === "blackout" ? "blackout" : "note";
        const content = String(body.content || "").trim();
        if (!/^\d{4}-\d{2}-\d{2}$/.test(noteDate) || !content) {
          return jsonResponse({ ok: false, error: "請提供有效日期與筆記內容" }, 400);
        }
        const untilDate = untilRaw && /^\d{4}-\d{2}-\d{2}$/.test(untilRaw)
          ? untilRaw
          : (noteType === "note" && noteDate === getTaipeiDateStr(0) ? getTaipeiDateStr(1) : noteDate);
        if (noteId != null && Number.isInteger(noteId) && noteId > 0) {
          const info = await env.COACH_DB.prepare(
            "UPDATE runner_notes SET note_date = ?1, until_date = ?2, note_type = ?3, content = ?4 WHERE id = ?5"
          )
            .bind(noteDate, untilDate, noteType, content, noteId)
            .run();
          if ((info?.meta?.changes || 0) === 0) {
            return jsonResponse({ ok: false, error: "找不到要編輯的筆記（可能已被刪除）" }, 404);
          }
        } else {
          await env.COACH_DB.prepare(
            "INSERT INTO runner_notes (note_date, until_date, note_type, content, created_at) VALUES (?1, ?2, ?3, ?4, ?5)"
          )
            .bind(noteDate, untilDate, noteType, content, new Date().toISOString())
            .run();
        }
        return jsonResponse({ ok: true });
      }

      if (url.pathname === "/api/dashboard/ask" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        const question = String(body.question || "").trim();
        if (!question) {
          return jsonResponse({ ok: false, error: "請輸入要詢問 AI 教練的問題" }, 400);
        }
        const answer = await askGeminiWithContext(env, question.slice(0, 800));
        return jsonResponse({ ok: true, answer });
      }

      if (url.pathname === "/api/dashboard/settings" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        const pbVal = String(body.runner_pb || "").trim();
        const vdot = calculateVdotPaces(pbVal);
        if (!vdot) {
          return jsonResponse({ ok: false, error: "PB 格式請用 H:MM 或 H:MM:SS（例如 3:45 或 3:42:30）" }, 400);
        }
        await env.COACH_DB.prepare(
          "INSERT INTO runner_settings (key, value, updated_at) VALUES ('runner_pb', ?1, ?2) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at"
        )
          .bind(pbVal, new Date().toISOString())
          .run();
        return jsonResponse({ ok: true, runner_pb: pbVal, vdot });
      }

      if (url.pathname === "/api/dashboard/strategy" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        const selector = String(body.race_date || body.title || "").trim();
        const strategy = await generateRaceStrategyText(env, selector);
        return jsonResponse({ ok: true, strategy });
      }

      if (url.pathname === "/api/dashboard/notes" && request.method === "DELETE") {
        const id = Number(url.searchParams.get("id"));
        if (!Number.isInteger(id) || id <= 0) {
          return jsonResponse({ ok: false, error: "無效的筆記 ID" }, 400);
        }
        await env.COACH_DB.prepare("DELETE FROM runner_notes WHERE id = ?1").bind(id).run();
        return jsonResponse({ ok: true });
      }

      if (url.pathname === "/api/dashboard/run" && request.method === "POST") {
        const dispatchRes = await triggerGitHubDispatch(env);
        if (!dispatchRes.ok) {
          return jsonResponse({ ok: false, error: `GitHub dispatch failed (${dispatchRes.status})` }, dispatchRes.status === 503 ? 503 : 502);
        }
        return jsonResponse({ ok: true });
      }

      return jsonResponse({ ok: false, error: "Not Found" }, 404);
    }

    if (url.pathname === "/tg/webhook" && request.method === "POST") {
      const tgSecret = getSecret(env, "TG_SECRET_TOKEN");
      const tgChatId = getSecret(env, "TG_CHAT_ID");
      if (!tgSecret && !tgChatId) {
        return jsonResponse({ ok: false, error: "Forbidden" }, 403);
      }
      if (tgSecret) {
        const tgSig = (request.headers.get("x-telegram-bot-api-secret-token") || "").trim();
        if (!(await timingSafeEquals(tgSig, tgSecret))) {
          return jsonResponse({ ok: false, error: "Forbidden" }, 403);
        }
      }
      let update;
      try {
        update = await request.json();
      } catch {
        return jsonResponse({ ok: false, error: "Invalid update" }, 400);
      }
      ctx.waitUntil(
        handleTelegramUpdate(update, env, url.origin).catch(async (err) => {
          console.error("TG webhook handler error:", err);
          const msgChatId = String(update?.message?.chat?.id || update?.edited_message?.chat?.id || "");
          if (tgChatId && msgChatId === tgChatId) {
            await sendTelegramMessage(env, msgChatId, `⚠️ Edge 處理訊息時發生異常，請稍後重試。`).catch(() => {});
          }
        })
      );
      return jsonResponse({ ok: true });
    }

    return jsonResponse({ ok: false, error: "Not Found" }, 404);
  },
};
