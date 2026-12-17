/**
 * Dashboard Magic Link auth routes and REST API endpoints.
 */

import { renderAuthGateHtml, renderDashboardHtml, renderMagicLoginPostHtml } from "../dashboard.js";
import { fetchHistorySummary, upsertRaceInD1 } from "../lib/db.js";
import { askGeminiWithContext, clearQaHistory, generateRaceStrategyText } from "../lib/gemini.js";
import { triggerGitHubDispatch } from "../lib/telegram.js";
import {
  calculateVdotPaces,
  createSessionCookieHeader,
  getTaipeiDateStr,
  htmlResponse,
  isDashboardAuthorized,
  isSessionCookieValid,
  jsonResponse,
  normalizeTargetTime,
  safeJsonParse,
  SESSION_COOKIE_NAME,
  SESSION_TTL_SEC,
} from "../lib/utils.js";

export async function handleDashboardData(env, daysParam) {
  const days = Math.min(365, Math.max(7, Number(daysParam) || 90));
  const cutoff = getTaipeiDateStr(-days);
  const today = getTaipeiDateStr(0);

  const [metricsRes, racesRes, notesRes, settingsRes, historySummary, ephRes, latestRaw, qaRaw] = await Promise.all([
    env.COACH_DB.prepare(
      `SELECT date, vo2max, fitness_age, rhr, hrv, hrv_status, sleep_score, sleep_hours, spo2_avg,
              body_battery_wake, stress_avg, acwr, run_km_7d, run_km_28d_avg,
              primary_title, primary_dist_km, day_run_km, primary_ep, primary_eph, ai_summary
       FROM daily_metrics WHERE date >= ?1 ORDER BY date ASC`
    )
      .bind(cutoff)
      .all(),
    env.COACH_DB.prepare(
      "SELECT race_date AS date, title, distance_km, elevation_gain_m, target_time, source FROM races WHERE deleted = 0 AND race_date >= ?1 ORDER BY race_date ASC"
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
    env.COACH_KV ? env.COACH_KV.get("latest_context") : Promise.resolve(null),
    env.COACH_KV ? env.COACH_KV.get("qa_history:dashboard") : Promise.resolve(null),
  ]);

  const overrides = {};
  for (const row of settingsRes.results || []) {
    overrides[row.key] = row.value;
  }
  const latestCtx = safeJsonParse(latestRaw, {});
  let qaHistory = [];
  if (qaRaw) {
    try {
      const parsed = JSON.parse(qaRaw);
      if (Array.isArray(parsed)) qaHistory = parsed;
    } catch {}
  }

  const slimMetrics = (metricsRes.results || []).map((row) => {
    const rawSummary = row.ai_summary ? String(row.ai_summary) : "";
    const truncated = rawSummary.length > 180;
    return {
      ...row,
      ai_summary: rawSummary ? (truncated ? rawSummary.slice(0, 180) : rawSummary) : null,
      has_more_summary: truncated,
    };
  });

  return jsonResponse({
    ok: true,
    days,
    metrics: slimMetrics,
    races: racesRes.results || [],
    notes: notesRes.results || [],
    overrides,
    history_summary: historySummary || {},
    eph_avg: ephRes?.avg_eph ? Number(ephRes.avg_eph) : null,
    qa_history: qaHistory,
    latest_context: {
      date: latestCtx.date || null,
      alerts: Array.isArray(latestCtx.alerts) ? latestCtx.alerts : [],
      ai_advice: latestCtx.ai_advice || "",
      zones_text: latestCtx.zones_text || "",
      eph_baseline_text: latestCtx.eph_baseline_text || "",
      updated_at: latestCtx.updated_at || null,
    },
  });
}

export async function handleDashboardRoute(request, env, url) {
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

    if (url.pathname === "/api/dashboard/metric" && request.method === "GET") {
      const targetDate = String(url.searchParams.get("date") || "").slice(0, 10);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(targetDate)) {
        return jsonResponse({ ok: false, error: "請提供有效 YYYY-MM-DD 日期" }, 400);
      }
      const row = await env.COACH_DB.prepare(
        "SELECT date, primary_title, primary_dist_km, day_run_km, primary_ep, primary_eph, hrv, rhr, sleep_score, body_battery_wake, acwr, ai_summary FROM daily_metrics WHERE date = ?1"
      )
        .bind(targetDate)
        .first();
      if (!row) {
        return jsonResponse({ ok: false, error: "找不到該日期的歸檔紀錄" }, 404);
      }
      return jsonResponse({ ok: true, metric: row });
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
      const rawTargetTime = body.target_time != null ? String(body.target_time).trim() : "";
      const targetTime = rawTargetTime ? normalizeTargetTime(rawTargetTime) : null;
      if (rawTargetTime && !targetTime) {
        return jsonResponse({ ok: false, error: "目標完賽時間格式請用 H:MM 或 H:MM:SS（例如 3:30:00）" }, 400);
      }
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
            "UPDATE races SET race_date = ?1, title = ?2, distance_km = ?3, elevation_gain_m = ?4, target_time = ?5, source = 'dashboard', updated_at = ?6 WHERE id = ?7"
          ).bind(raceDate, title, distKm, gainM, targetTime, new Date().toISOString(), origRow.id)
        );
        await env.COACH_DB.batch(stmts);
        return jsonResponse({ ok: true, result: { status: "updated", race_date: raceDate, title, distance_km: distKm, elevation_gain_m: gainM, target_time: targetTime } });
      }
      const res = await upsertRaceInD1(env, {
        race_date: raceDate,
        title,
        distance_km: distKm,
        elevation_gain_m: gainM,
        target_time: targetTime,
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
      if (body.clear) {
        await clearQaHistory(env, "dashboard");
        return jsonResponse({ ok: true, cleared: true });
      }
      const question = String(body.question || "").trim();
      if (!question) {
        return jsonResponse({ ok: false, error: "請輸入要詢問 AI 教練的問題" }, 400);
      }
      const answer = await askGeminiWithContext(env, question.slice(0, 800), "dashboard");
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
      const strategy = await generateRaceStrategyText(env, selector, Boolean(body.refresh));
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

  return null;
}
