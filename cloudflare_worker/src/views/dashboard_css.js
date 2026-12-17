/**
 * Responsive dark-mode CSS styles for the AI_Coach Dashboard UI.
 */

export const DASHBOARD_CSS = `
    :root {
      --bg: #0b1120; --surface: #111827; --surface-2: #1e293b; --border: #243044;
      --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --green: #22c55e;
      --amber: #f59e0b; --red: #ef4444; --purple: #a855f7;
    }
    * { box-sizing: border-box; }
    html { font-size: 16px; -webkit-text-size-adjust: 100%; }
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans TC", sans-serif; background: var(--bg); color: var(--text); line-height: 1.55; }
    .wrap { max-width: 1220px; margin: 0 auto; padding: 20px 16px 48px; }
    header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--border); }
    .brand h1 { margin: 0; font-size: 1.35rem; letter-spacing: -0.01em; }
    .brand small { color: var(--muted); font-size: 0.86rem; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    select, input, button { font-family: inherit; font-size: 0.9rem; border-radius: 10px; border: 1px solid var(--border); background: var(--surface); color: var(--text); padding: 8px 12px; }
    button { cursor: pointer; font-weight: 600; transition: opacity .15s, border-color .15s; }
    button:hover { border-color: var(--accent); }
    button.primary { background: #0284c7; border-color: #0284c7; color: #fff; }
    button.danger { background: transparent; color: #fca5a5; border-color: #7f1d1d; padding: 5px 10px; font-size: 0.8rem; }
    .alert-banner { background: rgba(245, 158, 11, 0.12); border: 1px solid #b45309; color: #fde68a; border-radius: 12px; padding: 12px 15px; margin-bottom: 16px; font-size: 0.9rem; line-height: 1.55; }
    .alert-banner strong { display: block; color: #fca5a5; margin-bottom: 4px; }
    .alert-banner ul { margin: 0; padding-left: 18px; }
    .grid-kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 12px; margin-bottom: 18px; }
    .kpi { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 14px 16px; }
    .kpi .label { font-size: 0.8rem; color: var(--muted); margin-bottom: 4px; }
    .kpi .val { font-size: 1.4rem; font-weight: 700; }
    .kpi .sub { font-size: 0.78rem; color: var(--muted); margin-top: 2px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 16px; margin-bottom: 18px; }
    .panel { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px 18px; margin-bottom: 18px; }
    .panel h2 { margin: 0 0 12px; font-size: 1.04rem; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
    .chart-box { position: relative; width: 100%; min-height: 180px; }
    svg.chart { width: 100%; aspect-ratio: 540 / 210; height: auto; max-height: 240px; overflow: visible; display: block; }
    .legend { display: flex; gap: 8px; font-size: 0.8rem; color: var(--muted); margin-bottom: 6px; flex-wrap: wrap; }
    .legend-btn { display: inline-flex; align-items: center; gap: 4px; background: #0f172a; border: 1px solid var(--border); color: var(--text); border-radius: 999px; padding: 4px 10px; font-size: 0.78rem; cursor: pointer; font-weight: 500; user-select: none; }
    .legend-btn.off { opacity: 0.42; text-decoration: line-through; }
    .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 2px; }
    .list { display: flex; flex-direction: column; gap: 10px; }
    .item { background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 11px 13px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; }
    .item-main { flex: 1 1 240px; min-width: 0; }
    .item-actions { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; flex-shrink: 0; }
    .item-title { font-weight: 600; font-size: 0.96rem; overflow-wrap: anywhere; }
    .item-meta { font-size: 0.84rem; color: var(--muted); margin-top: 3px; overflow-wrap: anywhere; }
    button.ghost { background: transparent; color: var(--accent); border-color: #1e3a5f; padding: 5px 10px; font-size: 0.8rem; }
    button.btn-sm { padding: 5px 10px; font-size: 0.8rem; }
    .qa-box { display: flex; flex-direction: column; gap: 10px; max-height: 440px; overflow-y: auto; margin-bottom: 10px; padding-right: 4px; }
    .qa-msg { border-radius: 10px; padding: 10px 13px; font-size: 0.92rem; white-space: pre-wrap; line-height: 1.55; }
    .qa-q { background: #1e293b; border: 1px solid #334155; align-self: flex-end; max-width: 92%; color: #e2e8f0; }
    .qa-a { background: #0f172a; border: 1px solid #1e3a5f; align-self: flex-start; max-width: 96%; color: #cbd5e1; }
    .vdot-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
    .vdot-pill { background: #0f172a; border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; font-size: 0.82rem; }
    .vdot-pill b { color: var(--accent); }
    .race-pace-hint { font-size: 0.82rem; color: var(--accent); margin-top: 8px; min-height: 18px; }
    details.zones-details { margin-top: 12px; margin-bottom: 10px; background: #0f172a; border: 1px solid var(--border); border-radius: 10px; padding: 8px 12px; }
    details.zones-details summary { cursor: pointer; font-size: 0.86rem; font-weight: 600; color: var(--accent); user-select: none; }
    details.zones-details pre { margin: 8px 0 0; padding: 0; border: none; background: transparent; }
    .modal-backdrop { position: fixed; inset: 0; background: rgba(2, 6, 23, 0.78); backdrop-filter: blur(4px); display: none; align-items: center; justify-content: center; padding: 16px; z-index: 80; }
    .modal-backdrop.open { display: flex; }
    .modal-card { width: 100%; max-width: 680px; max-height: 88vh; overflow-y: auto; background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 20px; box-shadow: 0 24px 60px rgba(0,0,0,.6); }
    .modal-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 12px; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
    .modal-head h3 { margin: 0; font-size: 1.08rem; }
    .modal-actions { display: flex; gap: 8px; align-items: center; flex-shrink: 0; }
    tr.clickable { cursor: pointer; transition: background .12s; }
    tr.clickable:hover { background: rgba(56, 189, 248, 0.07); }
    .badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; background: #1e293b; color: var(--accent); border: 1px solid var(--border); }
    .badge.ok { color: #86efac; border-color: #166534; }
    .badge.warn { color: #fde68a; border-color: #92400e; }
    .badge.hot { color: #fca5a5; border-color: #991b1b; }
    form.inline { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }
    pre.advice { white-space: pre-wrap; font-family: inherit; font-size: 0.92rem; line-height: 1.6; color: #cbd5e1; margin: 0; background: #0f172a; padding: 13px; border-radius: 10px; border: 1px solid var(--border); }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
    th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
    th { color: var(--muted); font-weight: 600; white-space: nowrap; }
    .tooltip { position: fixed; pointer-events: none; background: rgba(15, 23, 42, 0.96); border: 1px solid var(--accent); color: var(--text); padding: 6px 10px; border-radius: 8px; font-size: 0.82rem; z-index: 50; display: none; white-space: pre-line; box-shadow: 0 8px 24px rgba(0,0,0,.45); }
    #statusBar { font-size: 0.86rem; color: var(--accent); margin-bottom: 10px; min-height: 20px; }
    @media (max-width: 640px) {
      html { font-size: 17.5px; }
      .wrap { padding: 14px 12px 42px; }
      .panel { padding: 14px; }
      .grid-kpi { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
      .grid-2 { grid-template-columns: 1fr; }
      select, input, button { font-size: 1rem; padding: 9px 12px; }
      .item { flex-direction: column; align-items: stretch; gap: 8px; }
      .item-main { flex: none; width: 100%; }
      .item-actions { width: 100%; justify-content: flex-start; }
      .item-actions button { padding: 6px 11px; font-size: 0.88rem; }
      .qa-box { max-height: none; overflow-y: visible; padding-right: 0; }
      .qa-msg, pre.advice { font-size: 0.95rem; line-height: 1.62; }
      .kpi .label, .kpi .sub, .vdot-pill, .badge, .legend, .legend-btn { font-size: 0.84rem; }
      #archiveSearch { width: 100% !important; }
      #archiveTable thead { display: none; }
      #archiveTable tr { display: block; background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; margin-bottom: 10px; }
      #archiveTable td { display: flex; justify-content: space-between; gap: 12px; border: none; padding: 4px 0; text-align: right; max-width: 100% !important; font-size: 0.92rem; }
      #archiveTable td::before { content: attr(data-label); color: var(--muted); font-weight: 600; text-align: left; flex-shrink: 0; }
    }
`;
