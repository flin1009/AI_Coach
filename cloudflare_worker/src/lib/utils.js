/**
 * Shared helpers, structured logging, crypto auth, VDOT, GPX parser & text cleaners.
 */

export const TEXT_ENCODER = new TextEncoder();
export const MAX_GPX_BYTES = 5 * 1024 * 1024; // 5 MiB safety cap
export const MAX_GPX_SAMPLE_POINTS = 15000;
export const SESSION_COOKIE_NAME = "ai_coach_session";
export const SESSION_TTL_SEC = 7 * 86400;

export function logInfo(event, fields = {}) {
  console.log(JSON.stringify({ level: "info", event, ...fields }));
}

export function logWarn(event, fields = {}) {
  console.warn(JSON.stringify({ level: "warn", event, ...fields }));
}

export function logError(event, fields = {}) {
  console.error(JSON.stringify({ level: "error", event, ...fields }));
}

export function getSecret(env, key) {
  return String(env?.[key] || "").trim();
}

export function safeJsonParse(raw, fallback = {}) {
  if (!raw) return fallback;
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : fallback;
  } catch {
    return fallback;
  }
}

export function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

export function htmlResponse(html, status = 200, extraHeaders = {}) {
  return new Response(html, {
    status,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      ...extraHeaders,
    },
  });
}

export function getTaipeiDateStr(offsetDays = 0) {
  const nowMs = Date.now() + 8 * 3600 * 1000 + offsetDays * 86400 * 1000;
  return new Date(nowMs).toISOString().slice(0, 10);
}

export function bytesToHex(bytes) {
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function hexToBytes(hex) {
  if (typeof hex !== "string" || hex.length % 2 !== 0 || !/^[0-9a-f]+$/i.test(hex)) return null;
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) {
    out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return out;
}

export function parseCookies(cookieHeader) {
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

export async function createSessionCookieHeader(env, ttlSec = SESSION_TTL_SEC) {
  const secret = getSecret(env, "COACH_INGEST_SECRET");
  if (!secret) return null;
  const expMs = Date.now() + ttlSec * 1000;
  const key = await deriveHmacKey(secret, "sign");
  const sig = await crypto.subtle.sign("HMAC", key, TEXT_ENCODER.encode(`v1.${expMs}`));
  const value = `${expMs}.${bytesToHex(sig)}`;
  return `${SESSION_COOKIE_NAME}=${value}; Max-Age=${ttlSec}; Path=/; HttpOnly; Secure; SameSite=Lax`;
}

export async function isSessionCookieValid(request, env) {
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

export async function timingSafeEquals(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) {
    return false;
  }
  const [hashA, hashB] = await Promise.all([
    crypto.subtle.digest("SHA-256", TEXT_ENCODER.encode(a)),
    crypto.subtle.digest("SHA-256", TEXT_ENCODER.encode(b)),
  ]);
  return crypto.subtle.timingSafeEqual(hashA, hashB);
}

export async function isDashboardAuthorized(request, env) {
  const secret = getSecret(env, "COACH_INGEST_SECRET");
  const provided = (request.headers.get("x-coach-secret") || "").trim();
  if (secret && provided && (await timingSafeEquals(provided, secret))) {
    return true;
  }
  return isSessionCookieValid(request, env);
}

export function normalizeTargetTime(raw) {
  const clean = String(raw || "").trim();
  if (!clean) return null;
  if (!/^\d{1,2}:[0-5]\d(?::[0-5]\d)?$/.test(clean)) return null;
  const parts = clean.split(":").map(Number);
  const totalMin = parts.length === 2 ? parts[0] * 60 + parts[1] : parts[0] * 60 + parts[1] + parts[2] / 60;
  return totalMin >= 10 ? clean : null;
}

export function formatTargetPace(targetTimeStr, distKm) {
  const clean = normalizeTargetTime(targetTimeStr);
  const dist = Number(distKm);
  if (!clean || !Number.isFinite(dist) || dist <= 0) return null;
  const parts = clean.split(":").map(Number);
  const totalSec = parts.length === 2 ? (parts[0] * 3600 + parts[1] * 60) : (parts[0] * 3600 + parts[1] * 60 + parts[2]);
  const secPerKm = Math.round(totalSec / dist);
  return `${Math.floor(secPerKm / 60)}:${String(secPerKm % 60).padStart(2, "0")}/km`;
}

export function parseRaceLines(text) {
  const results = [];
  const rawChunks = String(text || "").split(/[\n;]+/);
  for (const chunk of rawChunks) {
    const trimmed = chunk.trim();
    if (!trimmed) continue;
    const parts = trimmed.split("|").map((p) => p.trim());
    if (parts.length < 2) continue;
    const [raceDate, title, distRaw, targetRaw] = parts;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(raceDate) || !title) continue;
    let distKm = null;
    if (distRaw !== undefined && distRaw !== "") {
      const parsed = Number(distRaw.replace(/km$/i, "").trim());
      if (Number.isFinite(parsed) && parsed > 0) {
        distKm = Math.round(parsed * 10) / 10;
      }
    }
    const targetTime = normalizeTargetTime(targetRaw);
    results.push({ race_date: raceDate, title, distance_km: distKm, target_time: targetTime });
  }
  return results;
}

export function formatDurationHm(hours) {
  const totalMins = Math.max(0, Math.round(Number(hours || 0) * 60));
  const h = Math.floor(totalMins / 60);
  const m = totalMins % 60;
  return `${h}h${String(m).padStart(2, "0")}m`;
}

export function calculateVdotPaces(pbStr) {
  const cleanPb = String(pbStr || "").trim();
  if (!/^\d{1,2}:[0-5]\d(?::[0-5]\d)?$/.test(cleanPb)) return null;
  const parts = cleanPb.split(":").map(Number);
  let totalMin = 0;
  if (parts.length === 2) totalMin = parts[0] * 60 + parts[1];
  else if (parts.length === 3) totalMin = parts[0] * 60 + parts[1] + parts[2] / 60;
  else return null;
  if (totalMin < 60) return null;

  const vel = 42195.0 / totalMin;
  const pctVo2max =
    0.8 +
    0.1894393 * Math.exp(-0.012778 * totalMin) +
    0.2989558 * Math.exp(-0.1932605 * totalMin);
  const vo2 = -4.6 + 0.182258 * vel + 0.000104 * vel * vel;
  const vdot = vo2 / pctVo2max;

  const paceForPct = (pct) => {
    const targetVo2 = vdot * pct;
    const disc = 0.182258 * 0.182258 - 4 * 0.000104 * (-4.6 - targetVo2);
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

export function parseGpxStats(gpxText) {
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

export function cleanAiText(text) {
  let out = String(text || "");
  out = out.replace(/\$?\\rightarrow\$?/g, "→");
  out = out.replace(/\$?\\to\$?/g, "→");
  out = out.replace(/\$?\\leftarrow\$?/g, "←");
  out = out.replace(/\$?\\sim\$?/g, "~");
  out = out.replace(/\*\*(.+?)\*\*/g, "$1");
  out = out.replace(/(^|\n)([ \t]*)\*[ \t]+/g, "$1$2• ");
  out = out.replace(/(^|\n)#{1,6}[ \t]+/g, "$1");
  return out;
}
