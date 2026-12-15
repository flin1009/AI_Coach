import test from "node:test";
import assert from "node:assert/strict";
import nodeCrypto from "node:crypto";
import worker from "../src/worker.js";
import {
  renderAuthGateHtml,
  renderDashboardHtml,
  renderMagicLoginPostHtml,
} from "../src/dashboard.js";

// Polyfill Cloudflare's crypto.subtle.timingSafeEqual when running under Node.js
if (typeof globalThis.crypto?.subtle?.timingSafeEqual !== "function") {
  globalThis.crypto.subtle.timingSafeEqual = (a, b) => {
    const bufA = Buffer.from(a);
    const bufB = Buffer.from(b);
    return bufA.length === bufB.length && nodeCrypto.timingSafeEqual(bufA, bufB);
  };
}

function createMockDb(initialRaces = []) {
  let nextId = initialRaces.reduce((m, r) => Math.max(m, r.id), 0) + 1;
  const races = initialRaces.map((r) => ({ ...r }));

  const execSql = (sql, params) => {
    const norm = sql.replace(/\s+/g, " ").trim();

    if (norm.startsWith("SELECT id FROM races WHERE race_date = ?1 AND lower(trim(title)) = lower(trim(?2)) AND deleted = 0")) {
      const [d, t] = params;
      const row = races.find((r) => r.race_date === d && r.title.trim().toLowerCase() === String(t).trim().toLowerCase() && r.deleted === 0);
      return { first: row ? { id: row.id } : null };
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

    if (norm.startsWith("UPDATE races SET race_date = ?1, title = ?2, distance_km = ?3, elevation_gain_m = ?4, source = 'dashboard', updated_at = ?5 WHERE id = ?6")) {
      const [d, t, dist, gain, updAt, id] = params;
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
      row.source = "dashboard";
      row.updated_at = updAt;
      return { meta: { changes: 1 } };
    }

    if (norm.startsWith("UPDATE runner_notes SET")) {
      return { meta: { changes: 0 } };
    }

    if (norm.startsWith("INSERT INTO races")) {
      const [d, t, dist, gain, src, cAt, uAt] = params;
      races.push({ id: nextId++, race_date: d, title: t, distance_km: dist, elevation_gain_m: gain, source: src, deleted: 0, created_at: cAt, updated_at: uAt });
      return { meta: { changes: 1 } };
    }

    throw new Error(`Unexpected mock SQL: ${norm}`);
  };

  return {
    races,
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
          return { results: [] };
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

test("POST /api/dashboard/races handles edit, 404, 409, and soft-deleted tombstone cleanup", async () => {
  const db = createMockDb([
    { id: 1, race_date: "2026-12-20", title: "Active A", distance_km: 42.2, elevation_gain_m: 100, deleted: 0 },
    { id: 2, race_date: "2026-12-25", title: "Active B", distance_km: 21.1, elevation_gain_m: 50, deleted: 0 },
    { id: 3, race_date: "2026-12-30", title: "Deleted C", distance_km: 10.0, elevation_gain_m: 0, deleted: 1 },
  ]);
  const env = { COACH_INGEST_SECRET: "top-secret", COACH_DB: db };
  const headers = { "content-type": "application/json", "x-coach-secret": "top-secret" };

  // 1. Editing non-existent race -> 404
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

  // 2. Editing onto another active race -> 409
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

  // 3. Editing onto a soft-deleted tombstone -> removes tombstone and updates cleanly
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
