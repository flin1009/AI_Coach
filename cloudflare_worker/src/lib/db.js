/**
 * D1 and KV persistence helpers for AI_Coach Edge Worker.
 */

import { getTaipeiDateStr, jsonResponse, safeJsonParse } from "./utils.js";

export function extractPrescriptionSummary(aiAdvice) {
  const raw = String(aiAdvice || "").trim();
  if (!raw) return "";
  const sec2Idx = raw.search(/\n\s*2\.\s*🔍/);
  const head = (sec2Idx > 0 ? raw.slice(0, sec2Idx) : raw).trim();
  return head.length > 750 ? `${head.slice(0, 750)}…` : head;
}

export async function upsertRaceInD1(env, { race_date, title, distance_km = null, elevation_gain_m = null, target_time = null, source = "manual" }) {
  const nowIso = new Date().toISOString();
  const cleanTitle = title.trim();
  const existing = await env.COACH_DB.prepare(
    "SELECT id, distance_km, elevation_gain_m, target_time, deleted FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2))"
  )
    .bind(race_date, cleanTitle)
    .first();

  if (existing) {
    if (existing.deleted === 1) {
      if (source === "repo") {
        return { status: "deleted_skipped", race_date, title: cleanTitle, distance_km: existing.distance_km, elevation_gain_m: existing.elevation_gain_m, target_time: existing.target_time ?? null };
      }
      await env.COACH_DB.prepare(
        "UPDATE races SET deleted = 0, distance_km = COALESCE(?1, distance_km), elevation_gain_m = COALESCE(?2, elevation_gain_m), target_time = COALESCE(?3, target_time), source = ?4, updated_at = ?5 WHERE id = ?6"
      )
        .bind(distance_km, elevation_gain_m, target_time, source, nowIso, existing.id)
        .run();
      return { status: "inserted", race_date, title: cleanTitle, distance_km: distance_km ?? existing.distance_km, elevation_gain_m: elevation_gain_m ?? existing.elevation_gain_m, target_time: target_time ?? existing.target_time ?? null };
    }
    const needsDist =
      distance_km != null &&
      (source === "repo" ? existing.distance_km == null : existing.distance_km !== distance_km);
    const needsGain =
      elevation_gain_m != null &&
      (source === "repo" ? existing.elevation_gain_m == null : existing.elevation_gain_m !== elevation_gain_m);
    const needsTarget =
      target_time != null &&
      (source === "repo" ? existing.target_time == null : existing.target_time !== target_time);
    if (needsDist || needsGain || needsTarget) {
      await env.COACH_DB.prepare(
        "UPDATE races SET distance_km = COALESCE(?1, distance_km), elevation_gain_m = COALESCE(?2, elevation_gain_m), target_time = COALESCE(?3, target_time), updated_at = ?4 WHERE id = ?5"
      )
        .bind(distance_km, elevation_gain_m, target_time, nowIso, existing.id)
        .run();
      return { status: "updated", race_date, title: cleanTitle, distance_km: distance_km ?? existing.distance_km, elevation_gain_m: elevation_gain_m ?? existing.elevation_gain_m, target_time: target_time ?? existing.target_time ?? null };
    }
    return { status: "duplicate", race_date, title: cleanTitle, distance_km: existing.distance_km, elevation_gain_m: existing.elevation_gain_m, target_time: existing.target_time ?? null };
  }

  await env.COACH_DB.prepare(
    "INSERT INTO races (race_date, title, distance_km, elevation_gain_m, target_time, source, deleted, created_at, updated_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6, 0, ?7, ?8)"
  )
    .bind(race_date, cleanTitle, distance_km, elevation_gain_m, target_time, source, nowIso, nowIso)
    .run();
  return { status: "inserted", race_date, title: cleanTitle, distance_km, elevation_gain_m, target_time };
}

export async function handleIngest(request, env) {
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
        primary_title, primary_dist_km, day_run_km, primary_ep, primary_eph, ai_summary, updated_at
      ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18, ?19, ?20, ?21)
      ON CONFLICT(date) DO UPDATE SET
        vo2max=excluded.vo2max, fitness_age=excluded.fitness_age, rhr=excluded.rhr,
        hrv=excluded.hrv, hrv_status=excluded.hrv_status, sleep_score=excluded.sleep_score,
        sleep_hours=excluded.sleep_hours, spo2_avg=excluded.spo2_avg,
        body_battery_wake=excluded.body_battery_wake, stress_avg=excluded.stress_avg,
        acwr=excluded.acwr, run_km_7d=excluded.run_km_7d, run_km_28d_avg=excluded.run_km_28d_avg,
        primary_title=excluded.primary_title, primary_dist_km=excluded.primary_dist_km,
        day_run_km=excluded.day_run_km, primary_ep=excluded.primary_ep, primary_eph=excluded.primary_eph,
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
        metrics.day_run_km ?? metrics.primary_dist_km ?? null,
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
          target_time: r.target_time ?? null,
          source: r.source || "repo",
        });
        if (res.status === "inserted") seededRaces++;
      }
    }
  }

  let prunedNotes = 0;
  try {
    const pruneCutoff = getTaipeiDateStr(-180);
    const pruneRes = await env.COACH_DB.prepare(
      "DELETE FROM runner_notes WHERE COALESCE(until_date, note_date) < ?1"
    )
      .bind(pruneCutoff)
      .run();
    prunedNotes = pruneRes?.meta?.changes || 0;
  } catch {}

  if (env.COACH_KV) {
    const kvPayload = {
      date: metrics.date || getTaipeiDateStr(),
      candidate_models: Array.isArray(body.candidate_models) ? body.candidate_models : [],
      alerts: Array.isArray(body.alerts) ? body.alerts.slice(0, 10).map((a) => String(a)) : [],
      ai_full_text: body.ai_full_text || "",
      ai_advice: body.ai_advice || "",
      zones_text: body.zones_text || "",
      eph_baseline_text: body.eph_baseline_text || "",
      updated_at: nowIso,
    };
    await env.COACH_KV.put("latest_context", JSON.stringify(kvPayload));
  }

  return jsonResponse({ ok: true, seeded_races: seededRaces, pruned_notes: prunedNotes });
}

export async function fetchHistorySummary(env, days = 90) {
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

export async function handleBootstrap(env) {
  const minDate = getTaipeiDateStr(-7);
  const minAdviceDate = getTaipeiDateStr(-3);
  const today = getTaipeiDateStr(0);

  const [racesRes, deletedRes, notesRes, settingsRes, historySummary, recentMetricsRes, latestRaw] = await Promise.all([
    env.COACH_DB.prepare(
      "SELECT race_date AS date, title, distance_km, elevation_gain_m, target_time, source FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC"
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
    env.COACH_KV ? env.COACH_KV.get("latest_context") : Promise.resolve(null),
  ]);

  const overrides = {};
  for (const row of settingsRes.results || []) {
    overrides[row.key] = row.value;
  }

  let previousAdvice = null;
  const latestCtx = safeJsonParse(latestRaw, null);
  if (latestCtx && latestCtx.date && latestCtx.date < today && latestCtx.date >= minAdviceDate) {
    const summary = extractPrescriptionSummary(latestCtx.ai_advice);
    if (summary) {
      previousAdvice = { date: latestCtx.date, summary };
    }
  }

  return jsonResponse({
    ok: true,
    races: racesRes.results || [],
    deleted_races: deletedRes.results || [],
    notes: notesRes.results || [],
    overrides,
    history_summary: historySummary || {},
    recent_metrics: recentMetricsRes.results || [],
    previous_advice: previousAdvice,
  });
}

export async function buildWeeklyDigestText(env) {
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
