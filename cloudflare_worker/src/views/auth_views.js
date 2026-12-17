/**
 * Auth gate and Magic Link POST bridge HTML views.
 */

export function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function renderAuthGateHtml(message = "請在 Telegram Bot 輸入 /dashboard 取得一次性安全登入連結。") {
  return `<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI_Coach 私人戰情室 | 驗證存取</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif; background: #0b1120; color: #e2e8f0; display: grid; place-items: center; min-height: 100vh; padding: 20px; }
    .card { max-width: 440px; width: 100%; background: #111827; border: 1px solid #1f2937; border-radius: 16px; padding: 28px; box-shadow: 0 20px 50px rgba(0,0,0,.45); text-align: center; }
    h1 { font-size: 1.25rem; margin: 0 0 12px; color: #f8fafc; }
    p { font-size: 0.95rem; line-height: 1.65; color: #94a3b8; margin: 0; }
    code { background: #1e293b; color: #38bdf8; padding: 2px 8px; border-radius: 6px; font-size: 0.9rem; }
  </style>
</head>
<body>
  <div class="card">
    <h1>🔒 AI_Coach 私人訓練戰情室</h1>
    <p>${escapeHtml(message)}</p>
  </div>
</body>
</html>`;
}

export function renderMagicLoginPostHtml(token) {
  return `<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>正在登入 AI_Coach 戰情室...</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif; background: #0b1120; color: #e2e8f0; display: grid; place-items: center; min-height: 100vh; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 16px; padding: 28px 32px; text-align: center; }
    button { margin-top: 14px; background: #0284c7; color: #fff; border: none; padding: 10px 20px; border-radius: 10px; font-size: 0.95rem; cursor: pointer; font-weight: 600; }
  </style>
</head>
<body>
  <div class="card">
    <div>🔓 正在驗證一次性登入憑證...</div>
    <form id="loginForm" method="POST" action="/dashboard/auth">
      <input type="hidden" name="token" value="${escapeHtml(token)}" />
      <button type="submit">進入私人戰情室</button>
    </form>
  </div>
  <script>document.getElementById("loginForm").submit();</script>
</body>
</html>`;
}
