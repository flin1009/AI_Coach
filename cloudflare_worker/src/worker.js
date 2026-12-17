/**
 * AI_Coach Edge Worker (Cloudflare Workers + D1 + KV)
 * Endpoints:
 *   GET  /health                 -> Liveness check
 *   POST /api/ingest             -> Receives daily summary + races from GitHub Actions main.py
 *   GET  /api/bootstrap          -> Returns D1 races, deleted races, active notes, PB overrides, 90d baseline & previous_advice
 *   GET  /dashboard              -> Private training cockpit UI (Magic Link / signed HttpOnly session)
 *   POST /dashboard/auth         -> Exchanges one-time KV login token for signed session cookie
 *   GET/POST/DEL /api/dashboard* -> Dashboard data & race/note/run/Q&A mutations
 *   POST /tg/webhook             -> Bidirectional Telegram Bot coach, race/GPX manager, /run, /dashboard
 */

import { handleBootstrap, handleIngest } from "./lib/db.js";
import { APPLE_TOUCH_ICON_B64 } from "./lib/icon_png.js";
import { handleTelegramUpdate, sendTelegramMessage } from "./lib/telegram.js";
import { getSecret, jsonResponse, logError, logWarn, timingSafeEquals } from "./lib/utils.js";
import { handleDashboardRoute } from "./routes/dashboard_api.js";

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
          icons: [
            { src: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" },
            { src: "/icon.svg", sizes: "any", type: "image/svg+xml" },
          ],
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

    if (request.method === "GET" && url.pathname === "/apple-touch-icon.png") {
      const bin = atob(APPLE_TOUCH_ICON_B64);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      return new Response(bytes, {
        status: 200,
        headers: {
          "content-type": "image/png",
          "cache-control": "public, max-age=86400",
        },
      });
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

    const dashResp = await handleDashboardRoute(request, env, url);
    if (dashResp) return dashResp;

    if (url.pathname === "/tg/webhook" && request.method === "POST") {
      const tgSecret = getSecret(env, "TG_SECRET_TOKEN");
      const tgChatId = getSecret(env, "TG_CHAT_ID");
      if (!tgSecret) {
        logWarn("tg_webhook_missing_secret");
        return jsonResponse({ ok: false, error: "Forbidden" }, 403);
      }
      const tgSig = (request.headers.get("x-telegram-bot-api-secret-token") || "").trim();
      if (!(await timingSafeEquals(tgSig, tgSecret))) {
        return jsonResponse({ ok: false, error: "Forbidden" }, 403);
      }
      let update;
      try {
        update = await request.json();
      } catch {
        return jsonResponse({ ok: false, error: "Invalid update" }, 400);
      }
      ctx.waitUntil(
        handleTelegramUpdate(update, env, url.origin).catch(async (err) => {
          logError("tg_webhook_handler_error", { error: err?.message || String(err) });
          const msgChatId = String(update?.message?.chat?.id || update?.edited_message?.chat?.id || "");
          if (tgChatId && msgChatId === tgChatId) {
            await sendTelegramMessage(env, msgChatId, "⚠️ Edge 處理訊息時發生異常，請稍後重試。").catch(() => {});
          }
        })
      );
      return jsonResponse({ ok: true });
    }

    return jsonResponse({ ok: false, error: "Not Found" }, 404);
  },
};
