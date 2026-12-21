import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import nodeCrypto from "node:crypto";
import { fileURLToPath } from "node:url";

import worker from "../src/worker.js";
import {
  renderAuthGateHtml,
  renderDashboardHtml,
  renderMagicLoginPostHtml,
} from "../src/dashboard.js";
import { calculateVdotPaces, cleanAiText, parseGpxStats } from "../src/lib/utils.js";
import { resolveGeminiModels } from "../src/lib/gemini.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Polyfill Cloudflare's crypto.subtle.timingSafeEqual when running under Node.js
if (typeof globalThis.crypto?.subtle?.timingSafeEqual !== "function") {
  globalThis.crypto.subtle.timingSafeEqual = (a, b) => {
    const bufA = Buffer.from(a);
    const bufB = Buffer.from(b);
    return bufA.length === bufB.length && nodeCrypto.timingSafeEqual(bufA, bufB);
  };
}

function createMockKv(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    store,
    async get(k) {
      return store.has(k) ? store.get(k) : null;
    },
    async put(k, v) {
      store.set(k, String(v));
    },
    async delete(k) {
      store.delete(k);
    },
  };
}

function createMockDb(initialRaces = [], initialNotes = []) {
  let nextId = initialRaces.reduce((m, r) => Math.max(m, r.id), 0) + 1;
  const races = initialRaces.map((r) => ({ target_time: null, ...r }));
  const metrics = [];
  const notes = initialNotes.map((n, i) => ({ id: i + 1, ...n }));

  const execSql = (sql, params) => {
    const norm = sql.replace(/\s+/g, " ").trim();

    if (norm.startsWith("SELECT id FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2)) AND deleted = 0")) {
      const [d, t] = params;
      const row = races.find((r) => r.race_date === d && r.title.trim().toLowerCase() === String(t).trim().toLowerCase() && r.deleted === 0);
      return { first: row ? { id: row.id } : null };
    }

    if (norm.startsWith("SELECT id, distance_km, elevation_gain_m, target_time, deleted FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2))")) {
      const [d, t] = params;
      const row = races.find((r) => r.race_date === d && r.title.trim().toLowerCase() === String(t).trim().toLowerCase());
      return { first: row ? { ...row } : null };
    }

    if (norm.startsWith("DELETE FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2)) AND deleted = 1")) {
      const [d, t] = params;
      let changes = 0;
      for (let i = races.length - 1; i >= 0; i--) {
        if (races[i].race_date === d && races[i].title.trim().toLowerCase() === String(t).trim().toLowerCase() && races[i].deleted === 1) {
          races.splice(i, 1);
          changes += 1;
        }
      }
      return { meta: { changes } };
    }

    if (norm.startsWith("UPDATE races SET deleted = 0,")) {
      const [dist, gain, tt, src, updAt, id] = params;
      const row = races.find((r) => r.id === id);
      if (!row) return { meta: { changes: 0 } };
      row.deleted = 0;
      if (dist !== null && dist !== undefined) row.distance_km = dist;
      if (gain !== null && gain !== undefined) row.elevation_gain_m = gain;
      if (tt !== null && tt !== undefined) row.target_time = tt;
      row.source = src;
      row.updated_at = updAt;
      return { meta: { changes: 1 } };
    }

    if (norm.startsWith("UPDATE races SET distance_km = COALESCE(?1, distance_km)")) {
      const [dist, gain, tt, updAt, id] = params;
      const row = races.find((r) => r.id === id);
      if (!row) return { meta: { changes: 0 } };
      if (dist !== null && dist !== undefined) row.distance_km = dist;
      if (gain !== null && gain !== undefined) row.elevation_gain_m = gain;
      if (tt !== null && tt !== undefined) row.target_time = tt;
      row.updated_at = updAt;
      return { meta: { changes: 1 } };
    }

    if (norm.startsWith("UPDATE races SET race_date = ?1, title = ?2, distance_km = ?3, elevation_gain_m = ?4, target_time = ?5, source = 'dashboard', updated_at = ?6 WHERE id = ?7")) {
      const [d, t, dist, gain, tt, updAt, id] = params;
      const conflict = races.find((r) => r.id !== id && r.race_date === d && r.title === t);
      if (conflict) {
        throw new Error("SQLITE_CONSTRAINT: UNIQUE constraint failed: races.race_date, races.title");
      }
      const row = races.find((r) => r.id === id);
      if (!row) return { meta: { changes: 0 } };
      row.race_date = d;
      row.title = t;
      row.distance_km = dist;
      row.elevation_gain_m = gain;
      row.target_time = tt;
      row.source = "dashboard";
      row.updated_at = updAt;
      return { meta: { changes: 1 } };
    }

    if (norm.startsWith("INSERT INTO daily_metrics")) {
      const [
        date, vo2max, fitness_age, rhr, hrv, hrv_status, sleep_score, sleep_hours,
        spo2_avg, body_battery_wake, stress_avg, acwr, run_km_7d, run_km_28d_avg,
        primary_title, primary_dist_km, day_run_km, primary_ep, primary_eph, ai_summary, updated_at,
      ] = params;
      const idx = metrics.findIndex((m) => m.date === date);
      const row = {
        date, vo2max, fitness_age, rhr, hrv, hrv_status, sleep_score, sleep_hours,
        spo2_avg, body_battery_wake, stress_avg, acwr, run_km_7d, run_km_28d_avg,
        primary_title, primary_dist_km, day_run_km, primary_ep, primary_eph, ai_summary, updated_at,
      };
      if (idx >= 0) metrics[idx] = row;
      else metrics.push(row);
      return { meta: { changes: 1 } };
    }

    if (norm.startsWith("INSERT INTO races")) {
      const [d, t, dist, gain, tt, src, cAt, uAt] = params;
      races.push({ id: nextId++, race_date: d, title: t, distance_km: dist, elevation_gain_m: gain, target_time: tt, source: src, deleted: 0, created_at: cAt, updated_at: uAt });
      return { meta: { changes: 1 } };
    }

    if (norm.startsWith("SELECT race_date AS date, title, distance_km, elevation_gain_m, target_time, source FROM races WHERE deleted = 0")) {
      return { all: races.filter((r) => r.deleted === 0 && r.race_date >= params[0]).map((r) => ({ date: r.race_date, title: r.title, distance_km: r.distance_km, elevation_gain_m: r.elevation_gain_m, target_time: r.target_time ?? null, source: r.source })) };
    }

    if (norm.startsWith("SELECT race_date AS date, title FROM races WHERE deleted = 1")) {
      return { all: races.filter((r) => r.deleted === 1 && r.race_date >= params[0]).map((r) => ({ date: r.race_date, title: r.title })) };
    }

    if (norm.startsWith("SELECT id, note_date, until_date, note_type, content, created_at FROM runner_notes")) {
      return { all: [...notes] };
    }

    if (norm.startsWith("SELECT note_date, until_date, note_type, content FROM runner_notes")) {
      return { all: [...notes] };
    }

    if (norm.startsWith("SELECT race_date, title, distance_km, elevation_gain_m, target_time")) {
      return { all: races.filter((r) => r.deleted === 0) };
    }

    if (norm.startsWith("DELETE FROM runner_notes WHERE COALESCE(until_date, note_date) < ?1")) {
      const cutoff = params[0];
      let changes = 0;
      for (let i = notes.length - 1; i >= 0; i--) {
        const refDate = notes[i].until_date || notes[i].note_date;
        if (refDate < cutoff) {
          notes.splice(i, 1);
          changes += 1;
        }
      }
      return { meta: { changes } };
    }

    if (norm.startsWith("SELECT key, value FROM runner_settings")) {
      return { all: [] };
    }

    if (norm.startsWith("SELECT value FROM runner_settings")) {
      return { first: null };
    }

    if (norm.startsWith("SELECT COUNT(*) AS days_recorded")) {
      return { first: { days_recorded: metrics.length } };
    }

    if (norm.startsWith("SELECT date, rhr, hrv")) {
      return { all: [] };
    }

    if (norm.startsWith("SELECT date, hrv, rhr, sleep_score")) {
      return { first: metrics.length ? metrics[metrics.length - 1] : null };
    }

    if (norm.startsWith("SELECT date, vo2max, fitness_age")) {
      return { all: metrics.filter((m) => m.date >= params[0]) };
    }

    if (norm.startsWith("SELECT date, primary_title, primary_dist_km, day_run_km")) {
      const row = metrics.find((m) => m.date === params[0]);
      return { first: row ? { ...row } : null };
    }

    if (norm.startsWith("SELECT AVG(primary_eph) AS avg_eph")) {
      return { first: { avg_eph: null } };
    }

    if (norm.startsWith("INSERT INTO runner_notes")) {
      const [nd, ud, nt, content, cAt] = params.length === 4 ? [params[0], params[1], "note", params[2], params[3]] : params;
      notes.push({ id: notes.length + 1, note_date: nd, until_date: ud, note_type: nt, content, created_at: cAt });
      return { meta: { changes: 1 } };
    }

    if (norm.startsWith("UPDATE runner_notes SET")) {
      return { meta: { changes: 0 } };
    }

    throw new Error(`Unexpected mock SQL: ${norm}`);
  };

  return {
    races,
    metrics,
    notes,
    prepare(sql) {
      let bound = [];
      const stmt = {
        bind(...args) {
          bound = args;
          return stmt;
        },
        async first() {
          return execSql(sql, bound).first ?? null;
        },
        async run() {
          return execSql(sql, bound);
        },
        async all() {
          return { results: execSql(sql, bound).all ?? [] };
        },
        _exec() {
          return execSql(sql, bound);
        },
      };
      return stmt;
    },
    async batch(stmts) {
      return stmts.map((s) => s._exec());
    },
  };
}

test("shared VDOT and cleanAiText vectors match Python reference", () => {
  const vecPath = path.resolve(__dirname, "../../tests/shared_vectors.json");
  const vectors = JSON.parse(fs.readFileSync(vecPath, "utf8"));

  for (const c of vectors.vdot_cases) {
    const res = calculateVdotPaces(c.pb);
    assert.ok(res, `Expected valid VDOT for ${c.pb}`);
    assert.equal(Number(res.vdot), c.vdot, `vdot mismatch for ${c.pb}`);
    assert.equal(res.e_fast, c.e_fast, `e_fast mismatch for ${c.pb}`);
    assert.equal(res.e_slow, c.e_slow, `e_slow mismatch for ${c.pb}`);
    assert.equal(res.m, c.m, `m mismatch for ${c.pb}`);
    assert.equal(res.t, c.t, `t mismatch for ${c.pb}`);
    assert.equal(res.i, c.i, `i mismatch for ${c.pb}`);
    assert.equal(res.r, c.r, `r mismatch for ${c.pb}`);
  }

  for (const c of vectors.clean_ai_text_cases) {
    assert.equal(cleanAiText(c.input), c.expected);
  }
});

test("parseGpxStats computes distance, elevation gain/loss and EP", () => {
  const sampleGpx = `<?xml version="1.0"?>
    <gpx version="1.1"><trk><trkseg>
      <trkpt lat="25.0000" lon="121.5000"><ele>100</ele></trkpt>
      <trkpt lat="25.0090" lon="121.5000"><ele>150</ele></trkpt>
      <trkpt lat="25.0180" lon="121.5000"><ele>120</ele></trkpt>
    </trkseg></trk></gpx>`;
  const stats = parseGpxStats(sampleGpx);
  assert.ok(stats);
  assert.equal(stats.points, 3);
  assert.equal(stats.distKm, 2.0);
  assert.equal(stats.gainM, 50);
  assert.equal(stats.lossM, 30);
  assert.equal(stats.ep, 2.5);
});

test("dashboard HTML templates emit valid inline scripts", () => {
  for (const [name, html, minScripts] of [
    ["dashboard", renderDashboardHtml(), 1],
    ["authGate", renderAuthGateHtml("Test"), 0],
    ["magicPost", renderMagicLoginPostHtml("tok123"), 1],
  ]) {
    const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
    assert.ok(scripts.length >= minScripts, `${name} should include at least ${minScripts} inline script(s)`);
    for (const m of scripts) {
      assert.doesNotThrow(() => new Function(m[1]), `${name} inline JS should parse cleanly`);
    }
  }
});

test("GET /health returns ok and unauthenticated /api/dashboard returns 401", async () => {
  const env = { COACH_INGEST_SECRET: "top-secret" };
  const healthRes = await worker.fetch(new Request("https://example.workers.dev/health"), env, {});
  assert.equal(healthRes.status, 200);
  assert.deepEqual(await healthRes.json(), { ok: true, service: "ai-coach-edge" });

  const apiRes = await worker.fetch(new Request("https://example.workers.dev/api/dashboard"), env, {});
  assert.equal(apiRes.status, 401);
});

test("POST /api/ingest and GET /api/bootstrap return previous_advice within 3 days", async () => {
  const db = createMockDb();
  const kv = createMockKv();
  const env = { COACH_INGEST_SECRET: "top-secret", COACH_DB: db, COACH_KV: kv };
  const yesterday = new Date(Date.now() + 8 * 3600 * 1000 - 86400 * 1000).toISOString().slice(0, 10);

  const ingestRes = await worker.fetch(
    new Request("https://example.workers.dev/api/ingest", {
      method: "POST",
      headers: { "content-type": "application/json", "x-coach-secret": "top-secret" },
      body: JSON.stringify({
        daily_metrics: { date: yesterday, vo2max: 50.5, acwr: 1.05 },
        races: [{ date: "2027-01-10", title: "Kaohsiung Fubon", distance_km: 42.2 }],
        candidate_models: ["models/gemini-4-hydrogen"],
        ai_advice: "1. 🎯 【今日訓練決策】：進行 E 8km\n\n2. 🔍 【昨日診斷】：一切正常",
      }),
    }),
    env,
    {}
  );
  assert.equal(ingestRes.status, 200);
  const ingestJson = await ingestRes.json();
  assert.equal(ingestJson.seeded_races, 1);

  const bootRes = await worker.fetch(
    new Request("https://example.workers.dev/api/bootstrap", {
      method: "GET",
      headers: { "x-coach-secret": "top-secret" },
    }),
    env,
    {}
  );
  assert.equal(bootRes.status, 200);
  const boot = await bootRes.json();
  assert.equal(boot.races.length, 1);
  assert.ok(boot.previous_advice);
  assert.equal(boot.previous_advice.date, yesterday);
  assert.match(boot.previous_advice.summary, /進行 E 8km/);
  assert.doesNotMatch(boot.previous_advice.summary, /昨日診斷/);
});

test("POST /api/dashboard/races handles edit, 404, 409, and soft-deleted tombstone cleanup", async () => {
  const db = createMockDb([
    { id: 1, race_date: "2026-12-20", title: "Active A", distance_km: 42.2, elevation_gain_m: 100, deleted: 0 },
    { id: 2, race_date: "2026-12-25", title: "Active B", distance_km: 21.1, elevation_gain_m: 50, deleted: 0 },
    { id: 3, race_date: "2026-12-30", title: "Deleted C", distance_km: 10.0, elevation_gain_m: 0, deleted: 1 },
  ]);
  const env = { COACH_INGEST_SECRET: "top-secret", COACH_DB: db };
  const headers = { "content-type": "application/json", "x-coach-secret": "top-secret" };

  const r404 = await worker.fetch(
    new Request("https://example.workers.dev/api/dashboard/races", {
      method: "POST",
      headers,
      body: JSON.stringify({ orig_race_date: "2026-12-30", orig_title: "Deleted C", race_date: "2026-12-31", title: "New" }),
    }),
    env,
    {}
  );
  assert.equal(r404.status, 404);

  const r409 = await worker.fetch(
    new Request("https://example.workers.dev/api/dashboard/races", {
      method: "POST",
      headers,
      body: JSON.stringify({ orig_race_date: "2026-12-20", orig_title: "Active A", race_date: "2026-12-25", title: "active b" }),
    }),
    env,
    {}
  );
  assert.equal(r409.status, 409);

  const rOk = await worker.fetch(
    new Request("https://example.workers.dev/api/dashboard/races", {
      method: "POST",
      headers,
      body: JSON.stringify({
        orig_race_date: "2026-12-20",
        orig_title: "Active A",
        race_date: "2026-12-30",
        title: "Deleted C",
        distance_km: 50,
        elevation_gain_m: 0,
      }),
    }),
    env,
    {}
  );
  assert.equal(rOk.status, 200);
  const bodyOk = await rOk.json();
  assert.equal(bodyOk.ok, true);
  assert.equal(bodyOk.result.elevation_gain_m, 0);
  assert.equal(db.races.filter((r) => r.race_date === "2026-12-30" && r.title === "Deleted C").length, 1);
  assert.equal(db.races.find((r) => r.id === 1).deleted, 0);
});

test("POST /api/dashboard/notes returns 404 when editing missing note", async () => {
  const db = createMockDb();
  const env = { COACH_INGEST_SECRET: "top-secret", COACH_DB: db };
  const res = await worker.fetch(
    new Request("https://example.workers.dev/api/dashboard/notes", {
      method: "POST",
      headers: { "content-type": "application/json", "x-coach-secret": "top-secret" },
      body: JSON.stringify({ id: 999, note_type: "note", note_date: "2026-12-15", content: "updated" }),
    }),
    env,
    {}
  );
  assert.equal(res.status, 404);
});

test("POST /api/dashboard/ask maintains multi-turn KV memory and supports clear", async () => {
  const db = createMockDb();
  const kv = createMockKv({
    latest_context: JSON.stringify({ date: "2026-12-15", candidate_models: ["models/gemini-2.5-flash"] }),
  });
  const env = { COACH_INGEST_SECRET: "top-secret", GEMINI_API_KEY: "fake-key", COACH_DB: db, COACH_KV: kv };
  const capturedContents = [];
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (url, opts) => {
    const body = JSON.parse(opts.body);
    capturedContents.push(body.contents);
    return new Response(
      JSON.stringify({ candidates: [{ content: { parts: [{ text: `建議第${capturedContents.length}輪` }] } }] }),
      { status: 200, headers: { "content-type": "application/json" } }
    );
  };
  try {
    const headers = { "content-type": "application/json", "x-coach-secret": "top-secret" };
    const r1 = await worker.fetch(
      new Request("https://example.workers.dev/api/dashboard/ask", {
        method: "POST",
        headers,
        body: JSON.stringify({ question: "明天跑幾公里？" }),
      }),
      env,
      {}
    );
    assert.equal(r1.status, 200);
    assert.equal((await r1.json()).answer, "建議第1輪");

    const r2 = await worker.fetch(
      new Request("https://example.workers.dev/api/dashboard/ask", {
        method: "POST",
        headers,
        body: JSON.stringify({ question: "改操場怎麼配？" }),
      }),
      env,
      {}
    );
    assert.equal(r2.status, 200);
    assert.equal(capturedContents[1].length, 3);
    assert.equal(capturedContents[1][0].role, "user");
    assert.match(capturedContents[1][0].parts[0].text, /明天跑幾公里/);
    assert.equal(capturedContents[1][1].role, "model");
    assert.match(capturedContents[1][1].parts[0].text, /建議第1輪/);
    assert.equal(capturedContents[1][2].role, "user");
    assert.equal(capturedContents[1][2].parts[0].text, "改操場怎麼配？");

    const clr = await worker.fetch(
      new Request("https://example.workers.dev/api/dashboard/ask", {
        method: "POST",
        headers,
        body: JSON.stringify({ clear: true }),
      }),
      env,
      {}
    );
    assert.equal((await clr.json()).cleared, true);
    assert.equal(await kv.get("qa_history:dashboard"), null);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("POST /tg/webhook records notes and replies via Telegram API", async () => {
  const db = createMockDb();
  const kv = createMockKv();
  const env = { TG_SECRET_TOKEN: "tg-sec", TG_CHAT_ID: "12345", TG_TOKEN: "bot-tok", COACH_DB: db, COACH_KV: kv };
  const sent = [];
  const bgTasks = [];
  const origFetch = globalThis.fetch;
  globalThis.fetch = async (url, opts) => {
    sent.push({ url, payload: JSON.parse(opts.body) });
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  };
  try {
    const res = await worker.fetch(
      new Request("https://example.workers.dev/tg/webhook", {
        method: "POST",
        headers: { "content-type": "application/json", "x-telegram-bot-api-secret-token": "tg-sec" },
        body: JSON.stringify({ message: { chat: { id: 12345, type: "private" }, text: "筆記 左小腿緊繃" } }),
      }),
      env,
      { waitUntil: (p) => bgTasks.push(p) }
    );
    assert.equal(res.status, 200);
    await Promise.all(bgTasks);
    assert.equal(db.notes.length, 1);
    assert.equal(db.notes[0].content, "左小腿緊繃");
    assert.equal(sent.length, 1);
    assert.match(sent[0].payload.text, /已記錄主觀體感筆記/);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("GET /apple-touch-icon.png and /manifest.json expose PWA PNG icon", async () => {
  const iconRes = await worker.fetch(new Request("https://example.workers.dev/apple-touch-icon.png"), {}, {});
  assert.equal(iconRes.status, 200);
  assert.equal(iconRes.headers.get("content-type"), "image/png");
  const iconBytes = new Uint8Array(await iconRes.arrayBuffer());
  assert.equal(iconBytes[0], 0x89);
  assert.equal(iconBytes[1], 0x50);

  const manifestRes = await worker.fetch(new Request("https://example.workers.dev/manifest.json"), {}, {});
  assert.equal(manifestRes.status, 200);
  const manifest = await manifestRes.json();
  assert.ok(manifest.icons.some((ic) => ic.src === "/apple-touch-icon.png" && ic.sizes === "180x180"));
});

test("GET /api/dashboard restores qa_history and POST /api/dashboard/races validates target_time", async () => {
  const db = createMockDb();
  const kv = createMockKv({
    "qa_history:dashboard": JSON.stringify([
      { q: "這週怎麼跑？", a: "先做 Zone 2 輕鬆跑" },
    ]),
  });
  const env = { COACH_INGEST_SECRET: "top-secret", COACH_DB: db, COACH_KV: kv };
  const headers = { "content-type": "application/json", "x-coach-secret": "top-secret" };

  const dashRes = await worker.fetch(new Request("https://example.workers.dev/api/dashboard", { headers }), env, {});
  assert.equal(dashRes.status, 200);
  const dash = await dashRes.json();
  assert.equal(dash.qa_history.length, 1);
  assert.equal(dash.qa_history[0].q, "這週怎麼跑？");
  assert.equal(dash.qa_history[0].a, "先做 Zone 2 輕鬆跑");

  const badRace = await worker.fetch(
    new Request("https://example.workers.dev/api/dashboard/races", {
      method: "POST",
      headers,
      body: JSON.stringify({ race_date: "2026-12-20", title: "Bad Target", distance_km: 42.2, target_time: "invalid" }),
    }),
    env,
    {}
  );
  assert.equal(badRace.status, 400);

  const okRace = await worker.fetch(
    new Request("https://example.workers.dev/api/dashboard/races", {
      method: "POST",
      headers,
      body: JSON.stringify({ race_date: "2026-12-20", title: "Taipei Mara", distance_km: 42.2, target_time: "3:30:00" }),
    }),
    env,
    {}
  );
  assert.equal(okRace.status, 200);
  const okBody = await okRace.json();
  assert.equal(okBody.result.target_time, "3:30:00");
  assert.equal(db.races[0].target_time, "3:30:00");
});

test("POST /api/ingest prunes runner_notes expired more than 180 days ago", async () => {
  const today = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
  const db = createMockDb([], [
    { note_date: "2020-01-01", until_date: null, note_type: "note", content: "old note", created_at: "2020-01-01T00:00:00Z" },
    { note_date: "2020-01-01", until_date: today, note_type: "travel", content: "active long note", created_at: "2020-01-01T00:00:00Z" },
  ]);
  const kv = createMockKv();
  const env = { COACH_INGEST_SECRET: "top-secret", COACH_DB: db, COACH_KV: kv };

  const res = await worker.fetch(
    new Request("https://example.workers.dev/api/ingest", {
      method: "POST",
      headers: { "content-type": "application/json", "x-coach-secret": "top-secret" },
      body: JSON.stringify({ daily_metrics: { date: today, vo2max: 50.0 } }),
    }),
    env,
    {}
  );
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.pruned_notes, 1);
  assert.equal(db.notes.length, 1);
  assert.equal(db.notes[0].content, "active long note");
});

test("POST /tg/webhook requires TG_SECRET_TOKEN even if TG_CHAT_ID matches", async () => {
  const db = createMockDb();
  const env = { TG_CHAT_ID: "12345", COACH_DB: db };
  const res = await worker.fetch(
    new Request("https://example.workers.dev/tg/webhook", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ message: { chat: { id: 12345, type: "private" }, text: "筆記 spoofed" } }),
    }),
    env,
    {}
  );
  assert.equal(res.status, 403);
  assert.equal(db.notes.length, 0);
});

test("POST /api/ingest stores day_run_km & alerts and GET /api/dashboard/metric lazy-loads full ai_summary", async () => {
  const today = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
  const longAdvice = "A".repeat(260);
  const db = createMockDb();
  const kv = createMockKv();
  const env = { COACH_INGEST_SECRET: "top-secret", COACH_DB: db, COACH_KV: kv };
  const headers = { "content-type": "application/json", "x-coach-secret": "top-secret" };

  const ingestRes = await worker.fetch(
    new Request("https://example.workers.dev/api/ingest", {
      method: "POST",
      headers,
      body: JSON.stringify({
        daily_metrics: { date: today, primary_dist_km: 10.0, day_run_km: 15.5, vo2max: 51.0 },
        alerts: ["⚠️ 起床電量偏低"],
        ai_advice_summary: longAdvice,
      }),
    }),
    env,
    {}
  );
  assert.equal(ingestRes.status, 200);

  const dashRes = await worker.fetch(new Request("https://example.workers.dev/api/dashboard", { headers }), env, {});
  const dash = await dashRes.json();
  assert.equal(dash.latest_context.alerts[0], "⚠️ 起床電量偏低");
  assert.equal(dash.metrics[0].day_run_km, 15.5);
  assert.equal(dash.metrics[0].ai_summary.length, 180);
  assert.equal(dash.metrics[0].has_more_summary, true);

  const metricRes = await worker.fetch(
    new Request(`https://example.workers.dev/api/dashboard/metric?date=${today}`, { headers }),
    env,
    {}
  );
  assert.equal(metricRes.status, 200);
  const metricBody = await metricRes.json();
  assert.equal(metricBody.metric.ai_summary.length, 260);
});

test("POST /api/dashboard/strategy caches identical parameters for 6 hours", async () => {
  const db = createMockDb([
    { id: 1, race_date: "2027-02-01", title: "Cache Mara", distance_km: 42.2, elevation_gain_m: 200, target_time: "3:30:00", deleted: 0 },
  ]);
  const kv = createMockKv({
    latest_context: JSON.stringify({ date: "2026-12-16", candidate_models: ["models/gemini-2.5-flash"] }),
  });
  const env = { COACH_INGEST_SECRET: "top-secret", GEMINI_API_KEY: "fake-key", COACH_DB: db, COACH_KV: kv };
  let fetchCount = 0;
  const origFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    fetchCount += 1;
    return new Response(
      JSON.stringify({ candidates: [{ content: { parts: [{ text: `策略第${fetchCount}版` }] } }] }),
      { status: 200, headers: { "content-type": "application/json" } }
    );
  };
  try {
    const headers = { "content-type": "application/json", "x-coach-secret": "top-secret" };
    const r1 = await worker.fetch(
      new Request("https://example.workers.dev/api/dashboard/strategy", {
        method: "POST",
        headers,
        body: JSON.stringify({ race_date: "2027-02-01", title: "Cache Mara" }),
      }),
      env,
      {}
    );
    assert.equal((await r1.json()).strategy, "策略第1版");
    const r2 = await worker.fetch(
      new Request("https://example.workers.dev/api/dashboard/strategy", {
        method: "POST",
        headers,
        body: JSON.stringify({ race_date: "2027-02-01", title: "Cache Mara" }),
      }),
      env,
      {}
    );
    assert.equal((await r2.json()).strategy, "策略第1版");
    assert.equal(fetchCount, 1);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("resolveGeminiModels prioritizes explicit gemini-helium order and filters unavailable models", async () => {
  const origFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        models: [
          { name: "models/gemini-3.0-flash", supportedGenerationMethods: ["generateContent"] },
          { name: "models/gemini-4-hydrogen", supportedGenerationMethods: ["generateContent"] },
          { name: "models/gemini-helium", supportedGenerationMethods: ["generateContent"] },
          { name: "models/gemini-2.5-flash", supportedGenerationMethods: ["generateContent"] },
        ],
      }),
      { status: 200, headers: { "content-type": "application/json" } }
    );
  try {
    const kv = createMockKv();
    const models = await resolveGeminiModels({ COACH_KV: kv }, "fake-key", []);
    assert.deepEqual(models, [
      "gemini-helium",
      "gemini-4-hydrogen",
      "gemini-3.0-flash",
      "gemini-2.5-flash",
      "gemini-2.0-flash",
    ]);
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("resolveGeminiModels skips gemini-helium when absent or lacking generateContent", async () => {
  const origFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        models: [
          { name: "models/gemini-helium", supportedGenerationMethods: ["embedContent"] },
          { name: "models/gemini-4-hydrogen", supportedGenerationMethods: ["generateContent"] },
          { name: "models/gemini-3.0-flash", supportedGenerationMethods: ["generateContent"] },
        ],
      }),
      { status: 200, headers: { "content-type": "application/json" } }
    );
  try {
    const kv = createMockKv();
    const models = await resolveGeminiModels({ COACH_KV: kv }, "fake-key", []);
    assert.deepEqual(models, [
      "gemini-4-hydrogen",
      "gemini-3.0-flash",
      "gemini-2.5-flash",
      "gemini-2.0-flash",
    ]);
  } finally {
    globalThis.fetch = origFetch;
  }
});
