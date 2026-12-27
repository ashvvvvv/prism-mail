"""Standalone HTML template for `/account` (account, MCP setup, temp-mailbox history and admin console).

Kept apart from `auth_portal.py` so UI refinements never touch authentication or session middleware.

Security invariant: the page never parses markup from strings. Every dynamic node is built with
`document.createElement` and filled through `.textContent`, and every request carries the
`X-Requested-With: PrismMail` header that the CSRF middleware expects.
"""

from portal_theme import portal_theme


def render_account(edition: str, mode: str) -> str:
    theme = portal_theme(edition, mode)
    return (ACCOUNT_HTML
            .replace("__EDITION__", theme.edition)
            .replace("__MODE__", theme.mode)
            .replace("__PORTAL_CSS__", theme.css)
            .replace("__WORDMARK__", theme.wordmark))


ACCOUNT_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN" data-edition="__EDITION__" data-theme="__MODE__">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="color-scheme" content="light dark" />
  <title>账户与 MCP · PrismMail</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <style>
    __PORTAL_CSS__
    :root { --topbar-h: 56px; }

    *, *::before, *::after { box-sizing: border-box; }
    [hidden] { display: none !important; }
    html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
    body {
      margin: 0;
      min-height: 100vh;
      background: var(--bg);
      color: var(--text);
      font-family: var(--sans);
      font-size: 15px;
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
      overflow-x: hidden;
    }
    h1, h2, h3, h4, p, dl, dd { margin: 0; }
    a { color: inherit; }
    code, pre, .mono { font-family: var(--mono); }
    .num { font-variant-numeric: tabular-nums; }
    .muted { color: var(--muted) !important; }
    .sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
    :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }

    /* Top bar */
    .topbar {
      position: sticky; top: 0; z-index: 30;
      height: var(--topbar-h);
      display: flex; align-items: center; gap: 12px;
      padding: 0 max(20px, env(safe-area-inset-right)) 0 max(20px, env(safe-area-inset-left));
      background: var(--bg-glass);
      -webkit-backdrop-filter: saturate(1.6) blur(14px);
      backdrop-filter: saturate(1.6) blur(14px);
      border-bottom: 1px solid var(--line);
    }
    .brand { display: flex; align-items: center; gap: 10px; text-decoration: none; min-width: 0; flex: 0 1 auto; }
    .brand .wordmark { min-width: 0; flex-shrink: 1; }
    .brand svg { max-width: 100%; }
    .brand-sub { color: var(--muted); font-size: 14px; white-space: nowrap; }
    .topbar-spacer { flex: 1 1 auto; min-width: 0; }
    .topbar-links { display: flex; align-items: center; gap: 2px; flex: none; }
    .user-chip {
      display: inline-flex; align-items: center; gap: 8px; min-width: 0;
      height: 34px; padding: 0 10px 0 3px; border-radius: 999px;
      text-decoration: none; color: var(--text); font-size: 13.5px;
    }
    .user-chip:hover { background: var(--hover); }
    .user-chip .avatar { width: 28px; height: 28px; font-size: 12.5px; }
    .user-chip-name { max-width: 140px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

    /* Shell */
    .shell {
      max-width: 1180px; margin: 0 auto;
      padding: 0 24px 120px;
      display: grid; grid-template-columns: 196px minmax(0, 1fr); gap: 56px;
    }
    .sidenav {
      position: sticky; top: var(--topbar-h); align-self: start;
      padding-top: 40px;
      display: flex; flex-direction: column; gap: 2px;
    }
    .sidenav a {
      display: flex; align-items: center; justify-content: space-between; gap: 10px;
      padding: 7px 10px; border-radius: 8px;
      color: var(--text-2); text-decoration: none; font-size: 14px; white-space: nowrap;
      transition: background 0.15s ease, color 0.15s ease;
    }
    .sidenav a:hover { background: var(--hover); color: var(--text); }
    .sidenav a[aria-current="page"] { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
    .sidenav .count { font-size: 12px; font-weight: 500; color: var(--muted); font-variant-numeric: tabular-nums; }
    .sidenav .nav-sep { height: 1px; background: var(--line); margin: 10px 10px; }
    main { min-width: 0; max-width: 840px; padding-top: 40px; }
    .boot { padding: 48px 0; color: var(--muted); }

    /* Views & blocks */
    .view-head { margin-bottom: 28px; }
    .view-head.with-action { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
    .view-head.with-action > div { min-width: 0; flex: 1 1 320px; }
    .view-head h1 { font-family: var(--display); font-size: 28px; font-weight: 650; line-height: 1.2; letter-spacing: -0.018em; }
    .view-head p { margin-top: 6px; color: var(--text-2); max-width: 62ch; }
    .view-head .stats { margin-top: 10px; color: var(--muted); font-size: 13.5px; }
    .stats .num { color: var(--text); font-weight: 600; }
    .block { padding: 32px 0; border-top: 1px solid var(--line); }
    .block-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin-bottom: 18px; }
    .block-head > div { min-width: 0; flex: 1 1 300px; }
    h2 { font-family: var(--display); font-size: 17px; font-weight: 600; line-height: 1.35; letter-spacing: -0.005em; }
    h3 { font-size: 14.5px; font-weight: 600; line-height: 1.4; }
    h4 { font-size: 13.5px; font-weight: 600; line-height: 1.4; }
    .lede { margin-top: 4px; color: var(--text-2); font-size: 14px; max-width: 64ch; }
    .hint { font-size: 12.5px; color: var(--muted); line-height: 1.5; }
    .sub { font-size: 13px; color: var(--text-2); overflow-wrap: anywhere; }
    .meta { font-size: 12.5px; color: var(--muted); overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
    .mt { margin-top: 16px; }

    /* Profile strip */
    .profile { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; padding: 4px 0 32px; }
    .profile-main { min-width: 0; flex: 1 1 220px; }
    .profile-name { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 17px; font-weight: 600; line-height: 1.3; }
    .profile-name > span:first-child { min-width: 0; overflow-wrap: anywhere; }
    .profile-facts { display: flex; gap: 28px; flex-wrap: wrap; }
    .fact dt { font-size: 12.5px; color: var(--muted); }
    .fact dd { font-size: 14px; font-weight: 550; font-variant-numeric: tabular-nums; }
    .avatar {
      display: inline-grid; place-items: center; flex: none;
      width: 32px; height: 32px; border-radius: 50%;
      background: var(--accent-soft); color: var(--accent);
      font-size: 13.5px; font-weight: 650; line-height: 1;
    }
    .avatar.lg { width: 48px; height: 48px; font-size: 19px; }

    /* Forms */
    .fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
    .field { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
    .span-2 { grid-column: 1 / -1; }
    .field > label { font-size: 13px; font-weight: 500; color: var(--text-2); }
    input[type="text"], input[type="password"], input[type="email"], input[type="number"], input[type="search"], select, textarea {
      width: 100%; min-width: 0; height: 36px; padding: 0 11px;
      font: inherit; font-size: 14px; line-height: 1.4; color: var(--text);
      background: var(--surface);
      border: 1px solid var(--line-strong); border-radius: 8px;
      transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }
    input[type="number"] { font-variant-numeric: tabular-nums; }
    select { padding-right: 30px; cursor: pointer; }
    textarea { height: auto; min-height: 92px; padding: 9px 11px; font-family: var(--mono); font-size: 13px; line-height: 1.55; resize: vertical; }
    input::placeholder, textarea::placeholder { color: var(--muted); }
    input:focus, select:focus, textarea:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--ring); }
    input:disabled, select:disabled { opacity: 0.55; cursor: not-allowed; }
    .form-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 4px; }
    .form-err { color: var(--danger); font-size: 13px; min-height: 0; flex: 1 1 auto; min-width: 0; }
    .form-err:empty { display: none; }

    /* Buttons */
    .btn {
      appearance: none; -webkit-appearance: none;
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
      height: 34px; padding: 0 14px; border-radius: 8px;
      border: 1px solid transparent; background: var(--btn-bg); color: var(--btn-ink);
      font: inherit; font-size: 13.5px; font-weight: 550; line-height: 1;
      white-space: nowrap; text-decoration: none; cursor: pointer;
      transition: background 0.15s ease, border-color 0.15s ease, opacity 0.15s ease, color 0.15s ease;
    }
    .btn:hover { opacity: 0.86; }
    .btn.ghost { background: transparent; color: var(--text); border-color: var(--line-strong); }
    .btn.ghost:hover { background: var(--hover); opacity: 1; }
    .btn.quiet { background: transparent; color: var(--text-2); padding: 0 10px; }
    .btn.quiet:hover { background: var(--hover); color: var(--text); opacity: 1; }
    .btn.danger { background: var(--danger); color: #fff; }
    .btn.danger-text { color: var(--danger); }
    .btn.danger-text:hover { background: var(--danger-soft); color: var(--danger); }
    .btn.sm { height: 28px; padding: 0 10px; font-size: 12.5px; border-radius: 6px; }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .btn[aria-busy="true"] { opacity: 0.6; cursor: progress; }

    /* Switch & tags */
    .switch {
      appearance: none; -webkit-appearance: none;
      position: relative; flex: none; margin: 0;
      width: 36px; height: 20px; border-radius: 10px;
      background: var(--line-strong); cursor: pointer;
      transition: background 0.18s ease;
    }
    .switch::after {
      content: ""; position: absolute; top: 2px; left: 2px;
      width: 16px; height: 16px; border-radius: 8px;
      background: var(--knob); box-shadow: 0 1px 2px rgba(0, 0, 0, 0.25);
      transition: transform 0.18s ease;
    }
    .switch:checked { background: var(--accent); }
    .switch:checked::after { transform: translateX(16px); }
    .switch.warn:checked { background: var(--danger); }
    .switch:disabled { opacity: 0.4; cursor: not-allowed; }
    .tag {
      display: inline-flex; align-items: center; height: 20px; padding: 0 7px;
      border-radius: 999px; background: var(--sunken); color: var(--text-2);
      font-size: 12px; font-weight: 500; line-height: 1; white-space: nowrap;
      font-variant-numeric: tabular-nums;
    }
    .tag.accent { background: var(--accent-soft); color: var(--accent); }
    .tag.ok { background: var(--ok-soft); color: var(--ok); }
    .tag.warn { background: var(--danger-soft); color: var(--danger); }
    .tag.amber { background: var(--amber-soft); color: var(--amber); }
    .token { font-size: 11.5px; font-weight: 450; color: var(--muted); background: var(--sunken); padding: 1px 6px; border-radius: 4px; }
    .token.warn { color: var(--danger); background: var(--danger-soft); }

    /* Setting rows */
    .rows { border-top: 1px solid var(--line); }
    .row { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 14px 0; border-bottom: 1px solid var(--line); }
    .row-main { min-width: 0; flex: 1 1 auto; }
    .row-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 14px; font-weight: 550; color: var(--text); cursor: pointer; }
    span.row-title { cursor: default; }
    .row-desc { margin-top: 2px; font-size: 13px; color: var(--text-2); }
    .row.is-locked .row-main { opacity: 0.55; }
    .row.is-locked .row-title::after { content: "已由管理员锁定"; font-size: 12px; font-weight: 500; color: var(--muted); }

    /* API key & code */
    .key-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .key-row input { flex: 1 1 260px; font-family: var(--mono); font-size: 13px; letter-spacing: 0.01em; }
    .key-actions { display: flex; gap: 6px; flex: none; }
    .key-state { margin-top: 8px; }
    .code { margin-top: 14px; background: var(--sunken); border-radius: 10px; min-width: 0; }
    .code pre {
      margin: 0; padding: 14px 16px; overflow-x: auto;
      font-size: 12.5px; line-height: 1.65; white-space: pre; color: var(--text);
      overscroll-behavior-x: contain; border-radius: 10px;
    }
    .tabs { display: flex; flex-wrap: wrap; gap: 0 4px; border-bottom: 1px solid var(--line); }
    .tab {
      appearance: none; background: none; border: 0; cursor: pointer;
      font: inherit; font-size: 13.5px; color: var(--text-2);
      padding: 8px 8px 9px; margin-bottom: -1px; border-bottom: 2px solid transparent;
      white-space: nowrap; transition: color 0.15s ease, border-color 0.15s ease;
    }
    .tab:hover { color: var(--text); }
    .tab[aria-selected="true"] { color: var(--accent); border-bottom-color: currentColor; font-weight: 600; }
    .tab:focus-visible { outline-offset: -2px; border-radius: 6px 6px 0 0; }
    .mcp-hint { margin-top: 10px; }
    .connection, .view .mcp-block {
      padding: clamp(16px, 3vw, 26px); margin-bottom: 18px;
      background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius);
    }
    .connection { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; }
    .connection > div { flex: 1 1 260px; }
    .connection svg, #oauthBlock svg { flex: none; color: var(--accent); }
    .connection .btn, #view-mcp .btn { min-height: 38px; }
    #view-mcp .block-head { gap: 12px; margin-bottom: 14px; }
    #view-mcp .block-head h2 { display: flex; gap: 9px; align-items: center; flex-wrap: wrap; }
    .oauth-url { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; padding: 8px 8px 8px 16px; background: var(--sunken); border-radius: var(--control); }
    .oauth-url code { flex: 1 1 180px; overflow-wrap: anywhere; font-size: 14px; user-select: all; }
    .oauth-access { display: grid; gap: 10px; margin: 18px 0; }
    .oauth-access div { display: flex; gap: 10px; align-items: flex-start; font-size: 13.5px; color: var(--text-2); }
    .oauth-access dt { white-space: nowrap; color: var(--text); font-weight: 550; }
    .oauth-actions { border-top: 1px solid var(--line); padding-top: 10px; display: flex; align-items: center; gap: 6px 16px; flex-wrap: wrap; justify-content: space-between; }
    #checkAddresses { color: var(--accent); }
    .oauth-actions .btn { padding: 0; }
    .sidenav a, .btn, .btn.sm, .code, .code pre, input:not(.switch), textarea, select { border-radius: var(--control); }
    [data-edition="editorial"] .topbar { border-color: var(--line-strong); }
    [data-edition="editorial"] .view-head { border-top: 2px solid; padding-top: 16px; }
    [data-edition="editorial"] .view-head h1 { font-size: clamp(26px, 4vw, 34px); }
    [data-edition="editorial"] .sidenav a[aria-current] { box-shadow: inset 3px 0 var(--vermilion); }
    [data-edition="editorial"] .mcp-block h2 { font-size: 19px; }
    [data-edition="editorial"] .mcp-block .block-head { border-bottom: 1px solid var(--line-strong); padding-bottom: 14px; }
    [data-edition="apple"] .topbar { background: var(--toolbar); }
    [data-edition="apple"] .glass { box-shadow: 0 6px 24px #1520600a; }
    [data-edition="apple"] .tabs { background: var(--sunken); border: 0; padding: 3px; border-radius: var(--control); }
    [data-edition="apple"] .tab { flex: 1; margin: 0; border: 0; border-radius: 9px; }
    [data-edition="apple"] .tab[aria-selected="true"] { background: var(--surface); color: var(--text); box-shadow: 0 1px 4px #0002; }
    [data-edition="decode"] .view-head h1::before { content: ""; display: inline-block; width: .28em; height: .9em; background: var(--signal); margin-right: .4em; }

    /* Toolbar & lists */
    .toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
    .toolbar .search { flex: 1 1 240px; }
    .toolbar select { width: auto; flex: 0 1 220px; }
    .toolbar .meta { margin-left: auto; padding-left: 4px; white-space: nowrap; }
    .list { border-top: 1px solid var(--line); }
    .item {
      display: grid; align-items: center; gap: 8px 24px;
      padding: 16px 0; border-bottom: 1px solid var(--line);
    }
    .item > * { min-width: 0; }
    .item.is-dim .who, .item.is-dim .item-info { opacity: 0.6; }
    .item-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
    .item-title .name { font-weight: 600; font-size: 14.5px; overflow-wrap: anywhere; min-width: 0; }
    .addr { font-family: var(--mono); font-size: 13.5px; overflow-wrap: anywhere; min-width: 0; }
    .item-main { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
    .item-info { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
    .actions { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
    .who { display: flex; align-items: center; gap: 12px; min-width: 0; }
    .who-main { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
    .members .item { grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr) 156px; }
    .hist .item { grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) 196px; }
    .hist .item.no-actions { grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); }
    .mbx .item { grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr) minmax(0, 0.95fr) 92px; }
    .times { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 2px 12px; font-size: 12.5px; align-items: center; }
    .times dt { color: var(--muted); }
    .times dd { color: var(--text-2); font-variant-numeric: tabular-nums; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
    .expiry { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; font-size: 13px; color: var(--text-2); }
    .owner-select { height: 32px; font-size: 13.5px; max-width: 260px; }
    .empty { padding: 44px 0; text-align: center; }
    .empty-title { font-size: 14.5px; font-weight: 550; color: var(--text); }
    .empty-text { margin-top: 4px; font-size: 13.5px; color: var(--muted); }
    .seg { display: inline-flex; flex: none; padding: 2px; gap: 2px; border-radius: 8px; background: var(--sunken); max-width: 100%; }
    .seg label { position: relative; display: block; }
    .seg input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
    .seg span { display: block; padding: 5px 11px; border-radius: 6px; font-size: 12.5px; line-height: 1.4; color: var(--text-2); white-space: nowrap; transition: background 0.15s ease, color 0.15s ease; }
    .seg input:checked + span { background: var(--surface); color: var(--text); font-weight: 600; box-shadow: 0 1px 2px rgba(0, 0, 0, 0.1); }
    .seg input:focus-visible + span { outline: 2px solid var(--accent); outline-offset: 1px; }
    .seg input:disabled { cursor: not-allowed; }
    .seg input:disabled + span { opacity: 0.5; }

    /* One-time secret notice */
    .notice {
      display: flex; align-items: center; justify-content: space-between; gap: 12px 20px; flex-wrap: wrap;
      padding: 14px 16px; margin-bottom: 20px; border-radius: 12px;
      background: var(--ok-soft);
    }
    .notice-main { min-width: 0; flex: 1 1 280px; }
    .notice-title { font-weight: 600; font-size: 14px; color: var(--ok); }
    .notice-text { font-size: 13px; color: var(--text-2); margin-top: 2px; }
    .secret {
      display: inline-block; margin-top: 8px; padding: 4px 8px; border-radius: 6px;
      background: var(--surface); color: var(--text);
      font-size: 14.5px; font-weight: 600; letter-spacing: 0.02em;
      user-select: all; -webkit-user-select: all; overflow-wrap: anywhere;
    }
    .notice-actions { display: flex; gap: 6px; flex: none; }

    /* Create mailbox disclosure */
    .create { border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); margin-bottom: 24px; }
    .create summary {
      list-style: none; cursor: pointer; padding: 14px 0;
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
      font-size: 14.5px; font-weight: 600;
    }
    .create summary::-webkit-details-marker { display: none; }
    .create summary::after { content: "+"; font-size: 18px; font-weight: 400; color: var(--muted); line-height: 1; }
    .create[open] summary::after { content: "\2212"; }
    .create summary .hint { font-weight: 400; margin-left: 8px; }
    .create form { padding: 4px 0 22px; }
    .inline-switch { display: flex; align-items: center; gap: 10px; min-height: 36px; font-size: 14px; cursor: pointer; }

    /* Dialogs */
    dialog {
      padding: 0; border: 0; color: var(--text); background: var(--surface);
      box-shadow: var(--shadow); overscroll-behavior: contain;
    }
    dialog::backdrop { background: rgba(8, 8, 12, 0.42); }
    .dlg { width: min(440px, calc(100vw - 32px)); max-height: calc(100dvh - 32px); border-radius: 14px; overflow-y: auto; }
    .dlg-body { padding: 22px 22px 6px; display: flex; flex-direction: column; gap: 14px; }
    .dlg-text { color: var(--text-2); font-size: 14px; margin-top: -6px; overflow-wrap: anywhere; }
    .dlg-foot { display: flex; justify-content: flex-end; gap: 8px; padding: 16px 22px 20px; }
    dialog.drawer {
      margin: 0 0 0 auto; width: min(580px, 100vw); height: 100dvh; max-height: 100dvh; max-width: 100vw;
      border-radius: 14px 0 0 14px;
    }
    dialog.drawer[open] { display: flex; }
    .drawer-form { display: flex; flex-direction: column; width: 100%; min-height: 0; }
    .drawer-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; padding: 20px 24px 16px; border-bottom: 1px solid var(--line); }
    .drawer-head > div { min-width: 0; }
    .drawer-head .sub { margin-top: 2px; }
    .drawer-body { flex: 1 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 0 24px 24px; }
    .drawer-foot { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex-wrap: wrap; padding: 14px 24px calc(16px + env(safe-area-inset-bottom)); border-top: 1px solid var(--line); }
    .dsec { padding: 22px 0 4px; }
    .dsec + .dsec { border-top: 1px solid var(--line); margin-top: 18px; }
    .dsec > h3 { margin-bottom: 4px; }
    .dsec > .hint { margin-bottom: 12px; }
    .dsec .rows { margin-top: 10px; }
    .admin-note { margin-top: 18px; padding: 12px 14px; border-radius: 10px; background: var(--accent-soft); color: var(--text-2); font-size: 13.5px; }
    .grants { border-top: 1px solid var(--line); margin-top: 10px; }
    .grant { padding: 12px 0; border-bottom: 1px solid var(--line); }
    .grant-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .grant-name { font-family: var(--mono); font-size: 13.5px; min-width: 0; overflow-wrap: anywhere; cursor: pointer; }
    .grant-body { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 10px; }
    .grant-body input[type="text"] { flex: 1 1 160px; width: auto; height: 32px; }
    .grant-preview { flex-basis: 100%; font-family: var(--mono); font-size: 12px; }
    .danger-zone .row-title { cursor: default; }

    /* Toast */
    .toast {
      position: fixed; left: 50%; bottom: calc(24px + env(safe-area-inset-bottom)); z-index: 100;
      max-width: calc(100vw - 32px); padding: 10px 16px; border-radius: 10px;
      background: var(--btn-bg); color: var(--btn-ink); box-shadow: var(--shadow);
      font-size: 13.5px; line-height: 1.45; overflow-wrap: anywhere;
      opacity: 0; transform: translate(-50%, 8px); pointer-events: none;
      transition: opacity 0.2s ease, transform 0.2s ease;
    }
    .toast.show { opacity: 1; transform: translate(-50%, 0); }
    .toast.err { background: var(--danger); color: #fff; }

    @media (max-width: 900px) {
      .shell { grid-template-columns: minmax(0, 1fr); gap: 0; padding: 0 20px 96px; }
      .sidenav {
        top: var(--topbar-h); z-index: 20;
        flex-direction: row; gap: 4px; overflow-x: auto; scrollbar-width: none;
        margin: 0 -20px; padding: 8px 20px;
        background: var(--bg-glass);
        -webkit-backdrop-filter: saturate(1.6) blur(14px);
        backdrop-filter: saturate(1.6) blur(14px);
        border-bottom: 1px solid var(--line);
        overscroll-behavior-x: contain;
      }
      .sidenav::-webkit-scrollbar { display: none; }
      .sidenav a { flex: none; padding: 6px 12px; }
      .sidenav .nav-sep { display: none; }
      main { padding-top: 28px; }
    }
    @media (max-width: 760px) {
      .item { grid-template-columns: minmax(0, 1fr) auto !important; gap: 10px 16px; }
      .item > .item-main, .item > .who { grid-column: 1; grid-row: 1; }
      .item > .actions { grid-column: 2; grid-row: 1; align-self: start; }
      .item > :not(.item-main):not(.who):not(.actions) { grid-column: 1 / -1; }
      .owner-select { max-width: 100%; }
    }
    @media (max-width: 640px) {
      .connection .btn, #view-mcp .btn, #view-mcp .tab { min-height: 44px; }
      .connection .btn { width: 100%; }
      .oauth-url { padding: 12px; }
      .oauth-url .btn { width: 100%; }
      #view-mcp .block-head > div { flex-basis: 100%; }
      #view-mcp .tabs { overflow-x: auto; flex-wrap: nowrap; }
      #view-mcp .tab { flex: none; }
      #view-mcp .code pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 12px; }
      .oauth-access div { display: block; }
      .oauth-access dt { margin-bottom: 3px; }
      .fields { grid-template-columns: minmax(0, 1fr); }
      .brand-sub, .user-chip-name, .hide-sm { display: none; }
      .view-head h1 { font-size: 23px; }
      .profile-facts { gap: 20px; }
      input[type="text"], input[type="password"], input[type="email"], input[type="number"], input[type="search"], select, textarea { font-size: 16px; }
      .owner-select { font-size: 16px; }
      .toolbar .meta { margin-left: 0; flex-basis: 100%; padding-left: 0; }
      .toolbar select { flex: 1 1 160px; }
      dialog.drawer { border-radius: 0; width: 100vw; }
      .drawer-head, .drawer-foot { padding-left: 18px; padding-right: 18px; }
      .drawer-body { padding: 0 18px 24px; }
      .row { gap: 14px; }
    }
    @media (max-width: 480px) {
      .item { grid-template-columns: minmax(0, 1fr) !important; }
      .item > .actions { grid-column: 1; grid-row: auto; justify-content: flex-start; }
      .key-actions { flex: 1 1 100%; }
      .key-actions .btn { flex: 1 1 0; }
      .topbar { gap: 6px; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { transition: none !important; scroll-behavior: auto !important; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <a class="brand" href="/" aria-label="返回 PrismMail 邮局">
      <span class="wordmark" aria-hidden="true">__WORDMARK__</span>
      <span class="brand-sub">控制台</span>
    </a>
    <div class="topbar-spacer"></div>
    <nav class="topbar-links" aria-label="快捷链接">
      <a class="btn quiet sm" href="/">返回邮局</a>
      <a class="btn quiet sm hide-sm" href="/ui">界面主题</a>
      <a class="user-chip" href="#account" title="账户与 MCP">
        <span class="avatar" id="topAvatar" aria-hidden="true"></span>
        <span class="user-chip-name" id="topName"></span>
      </a>
      <button type="button" class="btn quiet sm" id="logoutBtn">退出</button>
    </nav>
  </header>

  <div class="shell">
    <nav class="sidenav" aria-label="控制台分区">
      <a href="#account" data-nav="account">账户设置</a>
      <a href="#mcp" data-nav="mcp">MCP 接入</a>
      <a href="#history" data-nav="history">历史临时邮箱 <span class="count" data-count="history"></span></a>
      <div class="nav-sep" data-admin-only hidden></div>
      <a href="#members" data-nav="members" data-admin-only hidden>成员管理 <span class="count" data-count="members"></span></a>
      <a href="#mailboxes" data-nav="mailboxes" data-admin-only hidden>邮箱分配 <span class="count" data-count="mailboxes"></span></a>
    </nav>

    <main id="main">
      <p class="boot" id="boot" role="status">正在载入账户信息…</p>

      <!-- Account & MCP -->
      <section class="view" id="view-account" data-view="account" hidden>
        <header class="view-head">
          <h1>账户设置</h1>
          <p>管理登录凭据、邮件权限和应用连接。</p>
        </header>

        <div class="profile">
          <span class="avatar lg" id="meAvatar" aria-hidden="true"></span>
          <div class="profile-main">
            <div class="profile-name"><span id="meName"></span><span class="tag" id="meRole"></span></div>
            <div class="sub" id="meHandle"></div>
          </div>
          <dl class="profile-facts" id="meFacts"></dl>
        </div>

        <section class="connection glass" aria-labelledby="h-connect">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7 .5l3-3a5 5 0 1 0-7-7l-2 2M14 11a5 5 0 0 0-7-.5l-3 3a5 5 0 1 0 7 7l2-2"/></svg>
          <div>
            <h2 id="h-connect">MCP 接入</h2>
            <p class="lede">连接 AI 客户端，管理授权、API 密钥和邮箱白名单。</p>
          </div>
          <a href="#mcp" class="btn">管理连接</a>
        </section>

        <section class="block" aria-labelledby="h-cred">
          <div class="block-head">
            <div>
              <h2 id="h-cred">登录凭据</h2>
              <p class="lede">修改用户名或密码后，其他设备上的登录状态会立即失效。</p>
            </div>
          </div>
          <form id="pwForm" class="fields">
            <div class="field">
              <label for="accUser">用户名</label>
              <input type="text" id="accUser" autocomplete="username" spellcheck="false" required />
            </div>
            <div class="field">
              <label for="curPw">当前密码</label>
              <input type="password" id="curPw" autocomplete="current-password" required />
            </div>
            <div class="field span-2">
              <label for="newPw">新密码</label>
              <input type="password" id="newPw" autocomplete="new-password" minlength="10" placeholder="至少 10 位" required />
            </div>
            <div class="form-actions span-2">
              <button type="submit" class="btn" id="pwSubmit">更新凭据</button>
            </div>
          </form>
        </section>

      </section>

      <section class="view" id="view-mcp" data-view="mcp" hidden>
        <header class="view-head">
          <h1>MCP 接入</h1>
          <p>选择客户端支持的连接方式，按需开放邮箱权限。</p>
        </header>

        <section class="block mcp-block glass" id="oauthBlock" aria-labelledby="h-oauth" hidden>
          <div class="block-head">
            <div>
              <h2 id="h-oauth">通过 OAuth 连接 <span class="tag accent">默认只读</span></h2>
              <p class="lede">将下方地址粘贴到支持 OAuth 的客户端，回到邮局核对授权。无需提供 API 密钥。</p>
            </div>
          </div>
          <div class="oauth-url">
            <code id="oauthResource" dir="ltr"></code>
            <button type="button" class="btn" id="copyOAuthBtn">复制地址</button>
          </div>
          <dl class="oauth-access">
            <div><dt>读取邮件</dt><dd>应用可列出邮箱、搜索和阅读邮件，包括验证码和登录链接。访问范围受邮箱白名单限制。</dd></div>
            <div><dt>直接发信</dt><dd id="geminiSendHint">此账号暂未开放 Gemini 直发。</dd></div>
          </dl>
          <div class="oauth-actions">
            <button type="button" class="btn quiet" id="checkAddresses">检查邮箱白名单</button>
            <button type="button" class="btn quiet danger-text" id="revokeOAuthBtn">撤销全部 MCP 授权</button>
          </div>
        </section>

        <section class="block mcp-block glass" aria-labelledby="h-key">
          <div class="block-head">
            <div>
              <h2 id="h-key">API 密钥</h2>
              <p class="lede">调用 MCP（/mcp）或自动化 REST 接口时，在 Authorization 请求头中以 Bearer 方式携带。默认脱敏显示，验证密码后可查看完整密钥。</p>
            </div>
          </div>
          <div class="key-row">
            <input type="text" id="apiKeyInput" readonly spellcheck="false" aria-label="API 密钥" aria-describedby="keyState" />
            <div class="key-actions">
              <button type="button" class="btn ghost" id="revealKeyBtn">查看</button>
              <button type="button" class="btn ghost" id="copyKeyBtn">复制</button>
              <button type="button" class="btn quiet danger-text" id="rotateKeyBtn">重置</button>
            </div>
          </div>
          <p class="hint key-state" id="keyState"></p>
          <div class="code"><pre id="curlPreview" tabindex="0" aria-label="curl 调用示例"></pre></div>
        </section>

        <section class="block mcp-block glass" aria-labelledby="h-mcp">
          <div class="block-head">
            <div>
              <h2 id="h-mcp">使用 API 密钥连接</h2>
              <p class="lede">选择客户端复制配置模板。查看密钥后，配置中会包含完整密钥，请勿分享。</p>
            </div>
            <button type="button" class="btn ghost sm" id="copyMcpBtn">复制配置</button>
          </div>
          <div class="tabs" id="mcpTabs" role="tablist" aria-label="MCP 客户端">
            <button type="button" class="tab" role="tab" data-tab="claude-code" aria-selected="true" aria-controls="mcpSnippet">Claude Code</button>
            <button type="button" class="tab" role="tab" data-tab="cursor" aria-selected="false" aria-controls="mcpSnippet" tabindex="-1">Cursor</button>
            <button type="button" class="tab" role="tab" data-tab="antigravity" aria-selected="false" aria-controls="mcpSnippet" tabindex="-1">Antigravity</button>
            <button type="button" class="tab" role="tab" data-tab="gui" aria-selected="false" aria-controls="mcpSnippet" tabindex="-1">Cherry / Dify / n8n</button>
            <button type="button" class="tab" role="tab" data-tab="openclaw" aria-selected="false" aria-controls="mcpSnippet" tabindex="-1">OpenClaw / Hermes</button>
            <button type="button" class="tab" role="tab" data-tab="claude-desktop" aria-selected="false" aria-controls="mcpSnippet" tabindex="-1">Claude Desktop</button>
          </div>
          <div class="code"><pre id="mcpSnippet" role="tabpanel" tabindex="0" aria-label="MCP 配置"></pre></div>
          <p class="hint mcp-hint" id="mcpHint"></p>
        </section>

        <section class="block mcp-block glass" aria-labelledby="h-policy">
          <div class="block-head">
            <div>
              <h2 id="h-policy">AI Agent 权限策略</h2>
              <p class="lede" id="policyDesc">细粒度控制 Bearer API Key 通过 MCP 与 /api/agent/* 访问邮局时的能力边界。</p>
            </div>
          </div>
          <form id="policyForm">
            <div class="rows">
              <div class="row" id="rowPolTriage">
                <div class="row-main">
                  <label class="row-title" for="polAllowTriage">整理邮件与创建草稿 <code class="token">allow_triage</code></label>
                  <p class="row-desc">标记已读、归档、加标签、写摘要，以及在草稿箱创建待审草稿（不会真实外发）。</p>
                </div>
                <input type="checkbox" class="switch" role="switch" id="polAllowTriage" />
              </div>
              <div class="row" id="rowPolSync">
                <div class="row-main">
                  <label class="row-title" for="polAllowSync">触发外部邮箱同步 <code class="token">allow_sync</code></label>
                  <p class="row-desc">等待验证码或检索邮件时，定向触发已接入外部 IMAP 邮箱的实时同步。</p>
                </div>
                <input type="checkbox" class="switch" role="switch" id="polAllowSync" />
              </div>
              <div class="row" id="rowPolProvision">
                <div class="row-main">
                  <label class="row-title" for="polAllowProvision">开通临时别名邮箱 <code class="token">allow_provision</code></label>
                  <p class="row-desc">允许 Agent 在已授权的域名下自动创建新的临时邮箱。</p>
                </div>
                <input type="checkbox" class="switch" role="switch" id="polAllowProvision" />
              </div>
              <div class="row" id="rowPolSend">
                <div class="row-main">
                  <label class="row-title" for="polAllowSend">允许 REST 接口直接外发 <code class="token warn">allow_send</code></label>
                  <p class="row-desc">允许 API 密钥通过 /api/agent/send 与 /reply 直接发信。Gemini 直发在 OAuth 授权页单独选择。</p>
                </div>
                <input type="checkbox" class="switch warn" role="switch" id="polAllowSend" />
              </div>
            </div>
            <div class="field mt">
              <label for="polAllowedAddresses">邮箱白名单</label>
              <textarea id="polAllowedAddresses" rows="3" spellcheck="false" placeholder="verify@example.com&#10;bot@example.com"></textarea>
              <span class="hint">逗号或换行分隔；留空表示可访问本人名下的全部邮箱。</span>
            </div>
            <div class="form-actions mt">
              <button type="submit" class="btn" id="savePolicyBtn">保存策略</button>
            </div>
          </form>
        </section>
      </section>

      <!-- Temp mailbox history -->
      <section class="view" id="view-history" data-view="history" hidden>
        <header class="view-head">
          <h1>历史临时邮箱</h1>
          <p id="historyLede">已过期或已删除的临时邮箱会保留地址与用途备注（不保留邮件正文）。需要重新启用时，可请管理员一键重建。</p>
        </header>
        <div class="toolbar">
          <input type="search" id="historySearch" class="search" placeholder="搜索地址或备注" aria-label="搜索历史临时邮箱" autocomplete="off" spellcheck="false" />
          <select id="historyUser" aria-label="按成员筛选" data-admin-only hidden></select>
          <span class="meta" id="historyCount" aria-live="polite"></span>
        </div>
        <div class="list hist" id="historyList"><div class="empty"><p class="empty-text">正在加载…</p></div></div>
      </section>

      <!-- Members (admin) -->
      <section class="view" id="view-members" data-view="members" hidden>
        <header class="view-head with-action">
          <div>
            <h1>成员管理</h1>
            <p>邀请朋友加入，分配可用域名与前缀规则，并为每位成员设定权限上限。</p>
            <p class="stats" id="adminStats"></p>
          </div>
          <button type="button" class="btn" id="openCreateUserBtn">新建成员</button>
        </header>
        <div class="notice" id="secretNotice" role="status" hidden></div>
        <div class="toolbar">
          <input type="search" id="memberSearch" class="search" placeholder="搜索用户名、显示名或邮箱" aria-label="搜索成员" autocomplete="off" spellcheck="false" />
          <span class="meta" id="memberCount"></span>
        </div>
        <div class="list members" id="usersList"><div class="empty"><p class="empty-text">正在加载…</p></div></div>
      </section>

      <!-- Mailbox assignment (admin) -->
      <section class="view" id="view-mailboxes" data-view="mailboxes" hidden>
        <header class="view-head">
          <h1>邮箱分配</h1>
          <p>调整每个邮箱的归属成员，把仍在使用的临时邮箱转为持久邮箱，或直接为成员开通新邮箱。</p>
        </header>

        <details class="create" id="createMbDetails">
          <summary><span>新建并分配邮箱<span class="hint">管理员可自定义任意前缀</span></span></summary>
          <form id="adminCreateMbForm" class="fields">
            <div class="field">
              <label for="ambPrefix">邮箱前缀</label>
              <input type="text" id="ambPrefix" placeholder="如 alice" autocomplete="off" spellcheck="false" required />
            </div>
            <div class="field">
              <label for="ambDomain">域名</label>
              <select id="ambDomain" required></select>
            </div>
            <div class="field">
              <label for="ambOwner">分配给</label>
              <select id="ambOwner" required></select>
            </div>
            <div class="field">
              <label for="ambName">用途备注</label>
              <input type="text" id="ambName" placeholder="选填，如 Alice 常用邮箱" maxlength="100" />
            </div>
            <div class="field">
              <label class="inline-switch" for="ambTemp"><input type="checkbox" class="switch" role="switch" id="ambTemp" /> 作为临时邮箱开通</label>
            </div>
            <div class="field" id="ambTtlField" hidden>
              <label for="ambTtl">有效期（小时）</label>
              <input type="number" id="ambTtl" min="1" max="8760" value="168" />
            </div>
            <div class="form-actions span-2">
              <button type="submit" class="btn" id="ambSubmit">创建并分配</button>
              <span class="meta" id="ambPreview"></span>
            </div>
          </form>
        </details>

        <div class="toolbar">
          <input type="search" id="mbSearch" class="search" placeholder="搜索地址、备注或成员" aria-label="搜索邮箱" autocomplete="off" spellcheck="false" />
          <select id="mbFilterOwner" aria-label="按归属成员筛选"></select>
          <div class="seg" role="radiogroup" aria-label="邮箱类型" id="mbType">
            <label><input type="radio" name="mbType" value="" checked /><span>全部</span></label>
            <label><input type="radio" name="mbType" value="temp" /><span>临时</span></label>
            <label><input type="radio" name="mbType" value="permanent" /><span>持久</span></label>
            <label><input type="radio" name="mbType" value="external" /><span>外部</span></label>
          </div>
          <span class="meta" id="mbCount" aria-live="polite"></span>
        </div>
        <div class="list mbx" id="mbList"><div class="empty"><p class="empty-text">正在加载…</p></div></div>
      </section>
    </main>
  </div>

  <!-- Member editor drawer -->
  <dialog class="drawer" id="memberDrawer" aria-labelledby="drawerTitle">
    <form class="drawer-form" id="memberForm">
      <header class="drawer-head">
        <div>
          <h2 id="drawerTitle">新建成员</h2>
          <p class="sub" id="drawerSub"></p>
        </div>
        <button type="button" class="btn quiet sm" id="drawerClose">关闭</button>
      </header>
      <div class="drawer-body" id="drawerBody">
        <section class="dsec">
          <h3>基本资料</h3>
          <div class="fields mt">
            <div class="field" id="mfUsernameField">
              <label for="mfUsername">用户名</label>
              <input type="text" id="mfUsername" autocomplete="off" spellcheck="false" minlength="2" maxlength="49" required />
              <span class="hint">字母、数字或 . _ -，创建后不可修改</span>
            </div>
            <div class="field">
              <label for="mfDisplayName">显示名称</label>
              <input type="text" id="mfDisplayName" maxlength="100" placeholder="如 Alice" />
            </div>
            <div class="field">
              <label for="mfEmail">联系邮箱</label>
              <input type="email" id="mfEmail" maxlength="100" placeholder="选填" spellcheck="false" />
            </div>
            <div class="field" id="mfPasswordField">
              <label for="mfPassword">初始密码</label>
              <input type="text" id="mfPassword" autocomplete="new-password" spellcheck="false" maxlength="200" placeholder="留空则自动生成" />
            </div>
          </div>
          <div class="rows mt">
            <div class="row">
              <div class="row-main">
                <span class="row-title" id="mfRoleLabel">角色</span>
                <p class="row-desc">管理员拥有全部权限，并可管理成员、域名与邮箱。</p>
              </div>
              <div class="seg" role="radiogroup" aria-labelledby="mfRoleLabel">
                <label><input type="radio" name="mfRole" value="member" checked /><span>成员</span></label>
                <label><input type="radio" name="mfRole" value="admin" /><span>管理员</span></label>
              </div>
            </div>
            <div class="row" id="mfActiveRow">
              <div class="row-main">
                <label class="row-title" for="mfActive">账号启用</label>
                <p class="row-desc">停用后该成员无法登录，现有会话立即失效。</p>
              </div>
              <input type="checkbox" class="switch" role="switch" id="mfActive" />
            </div>
          </div>
        </section>

        <p class="admin-note" id="mfAdminNote" hidden>管理员不受下列权限上限约束，可在所有本地域名下创建邮箱。</p>

        <section class="dsec member-only">
          <h3>网页端权限</h3>
          <div class="rows">
            <div class="row">
              <div class="row-main">
                <label class="row-title" for="mfCanSend">写信与回复</label>
                <p class="row-desc">关闭后成员只能收信，无法在网页端发出邮件。</p>
              </div>
              <input type="checkbox" class="switch" role="switch" id="mfCanSend" />
            </div>
            <div class="row">
              <div class="row-main">
                <label class="row-title" for="mfCanExt">绑定外部邮箱</label>
                <p class="row-desc">允许接入 Gmail、Outlook 等第三方 IMAP 邮箱。</p>
              </div>
              <input type="checkbox" class="switch" role="switch" id="mfCanExt" />
            </div>
          </div>
        </section>

        <section class="dsec member-only">
          <h3>临时邮箱</h3>
          <div class="rows">
            <div class="row">
              <div class="row-main">
                <label class="row-title" for="mfAllowTemp">允许创建临时邮箱</label>
                <p class="row-desc">同时作为 Agent 开通临时邮箱（allow_provision）的上限。</p>
              </div>
              <input type="checkbox" class="switch" role="switch" id="mfAllowTemp" />
            </div>
          </div>
          <div class="fields mt">
            <div class="field">
              <label for="mfQuota">同时有效上限</label>
              <input type="number" id="mfQuota" min="0" max="500" inputmode="numeric" />
            </div>
            <div class="field">
              <label for="mfRate">每小时创建上限</label>
              <input type="number" id="mfRate" min="0" max="100" inputmode="numeric" />
            </div>
            <div class="field">
              <label for="mfDefTtl">默认有效期（小时）</label>
              <input type="number" id="mfDefTtl" min="1" max="8760" inputmode="numeric" />
            </div>
            <div class="field">
              <label for="mfMaxTtl">最长有效期（小时）</label>
              <input type="number" id="mfMaxTtl" min="1" max="8760" inputmode="numeric" />
            </div>
          </div>
          <h4 class="mt">可用域名与前缀规则</h4>
          <p class="hint">「仅随机」由系统生成不可猜测的前缀；「命名空间」允许成员在自己的命名空间下自定义标签。</p>
          <div class="grants" id="mfGrants"></div>
        </section>

        <section class="dsec member-only">
          <h3>AI Agent 权限上限</h3>
          <p class="hint">成员只能在这些上限之内，为自己的 API Key 进一步收紧权限。</p>
          <div class="rows">
            <div class="row">
              <div class="row-main">
                <label class="row-title" for="mfAgentTriage">整理邮件与草稿 <code class="token">allow_triage</code></label>
              </div>
              <input type="checkbox" class="switch" role="switch" id="mfAgentTriage" />
            </div>
            <div class="row">
              <div class="row-main">
                <label class="row-title" for="mfAgentSync">外部邮箱同步 <code class="token">allow_sync</code></label>
              </div>
              <input type="checkbox" class="switch" role="switch" id="mfAgentSync" />
            </div>
            <div class="row">
              <div class="row-main">
                <label class="row-title" for="mfAgentSend">允许 Agent 发信 <code class="token warn">allow_agent_send</code></label>
                <p class="row-desc">还需开启「写信与回复」。成员可分别授权 REST 直发和站点已启用的 Gemini 直发。</p>
              </div>
              <input type="checkbox" class="switch warn" role="switch" id="mfAgentSend" />
            </div>
          </div>
        </section>

        <section class="dsec danger-zone" id="mfDanger">
          <h3>账号操作</h3>
          <div class="rows">
            <div class="row">
              <div class="row-main">
                <span class="row-title">重置密码</span>
                <p class="row-desc">生成新的随机密码并显示一次，旧会话全部失效。</p>
              </div>
              <button type="button" class="btn ghost sm" id="mfResetBtn">重置密码</button>
            </div>
            <div class="row">
              <div class="row-main">
                <span class="row-title">删除成员</span>
                <p class="row-desc">持久邮箱转交给你，临时与外部邮箱会被移除。</p>
              </div>
              <button type="button" class="btn ghost sm danger-text" id="mfDeleteBtn">删除成员</button>
            </div>
          </div>
        </section>
      </div>
      <footer class="drawer-foot">
        <p class="form-err" id="mfErr" role="alert"></p>
        <button type="button" class="btn ghost" id="drawerCancel">取消</button>
        <button type="submit" class="btn" id="drawerSave">保存</button>
      </footer>
    </form>
  </dialog>

  <div class="toast" id="toast" role="status" aria-live="polite"></div>

  <script>
  (() => {
    'use strict';

    const CSRF_HDR = { 'X-Requested-With': 'PrismMail' };
    const $ = (id) => document.getElementById(id);
    const toastEl = $('toast');

    const VIEWS = { account: '账户设置', mcp: 'MCP 接入', history: '历史临时邮箱', members: '成员管理', mailboxes: '邮箱分配' };
    const ADMIN_VIEWS = new Set(['members', 'mailboxes']);
    const DEFAULT_CAP = {
      can_send: true, can_add_external: true, allow_temp_provision: true,
      allow_agent_send: false, allow_agent_sync: true, allow_agent_triage: true,
      temp_quota: 20, temp_rate_per_hour: 10, default_temp_ttl_hours: 168, max_temp_ttl_hours: 720
    };
    const MCP_HINTS = {
      'claude-code': '在终端执行上面的命令即可注册 Streamable HTTP MCP 服务；建议搭配仓库内 skills/prism-mail/SKILL.md 使用。',
      'cursor': '粘贴到项目根目录 .cursor/mcp.json 或全局 ~/.cursor/mcp.json，重载 Cursor 后生效。',
      'antigravity': '粘贴到 Antigravity 的 mcp_config.json（通过 serverUrl + headers 直连原生 /mcp）。',
      'gui': '在 Cherry Studio / Dify / n8n 的 MCP 设置中选择 Streamable HTTP，按以上字段填入端点与认证头。',
      'openclaw': '把上面的 MCP 配置加入 OpenClaw / Hermes，并加载 skills/prism-mail/SKILL.md 工作流指引。',
      'claude-desktop': '粘贴到 claude_desktop_config.json；通过 mcp-remote 桥接原生 /mcp 端点。'
    };

    const state = {
      me: null,
      keyValue: '',
      keyRevealed: false,
      mcpTab: 'claude-code',
      domains: [],
      users: [],
      overview: null,
      history: [],
      historyTotal: 0,
      histRequested: false,
      histSeq: 0,
      mailboxes: [],
      mbLoaded: false,
      mbSeq: 0,
      adminReady: null,
      activeView: null,
      drawerUser: null
    };

    /* ---------- DOM helpers (createElement + textContent only) ---------- */
    function h(tag, props, ...kids) {
      const node = document.createElement(tag);
      if (props) {
        for (const [k, v] of Object.entries(props)) {
          if (v === null || v === undefined || v === false) continue;
          if (k === 'class') node.className = v;
          else if (k === 'text') node.textContent = String(v);
          else if (k === 'dataset') Object.assign(node.dataset, v);
          else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
          else if (v === true) node.setAttribute(k, '');
          else node.setAttribute(k, String(v));
        }
      }
      appendKids(node, kids);
      return node;
    }
    function appendKids(node, kids) {
      for (const kid of kids) {
        if (kid === null || kid === undefined || kid === false) continue;
        if (Array.isArray(kid)) appendKids(node, kid);
        else if (kid instanceof Node) node.appendChild(kid);
        else node.appendChild(document.createTextNode(String(kid)));
      }
    }
    function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
    function emptyState(title, text) {
      return h('div', { class: 'empty' }, h('p', { class: 'empty-title', text: title }), text ? h('p', { class: 'empty-text', text }) : null);
    }
    function initial(name) {
      const s = String(name || '?').trim();
      return (Array.from(s)[0] || '?').toUpperCase();
    }
    function userLabel(u) {
      const dn = u.display_name && u.display_name !== u.username ? u.display_name : '';
      return dn ? `${dn} · @${u.username}` : `@${u.username}`;
    }
    function clampInt(raw, lo, hi, fallback) {
      const n = parseInt(String(raw), 10);
      if (Number.isNaN(n)) return fallback;
      return Math.max(lo, Math.min(hi, n));
    }
    function isAdmin() { return Boolean(state.me && state.me.is_admin); }

    /* ---------- Network ---------- */
    function formatErr(detail, fallback) {
      if (typeof detail === 'string' && detail) return detail;
      if (Array.isArray(detail) && detail.length) return (detail[0] && detail[0].msg) || fallback;
      return fallback;
    }
    async function api(url, opts) {
      const o = opts || {};
      const headers = Object.assign({ Accept: 'application/json' }, CSRF_HDR);
      const init = { method: o.method || 'GET', headers, credentials: 'same-origin' };
      if (o.body !== undefined) {
        headers['Content-Type'] = 'application/json';
        init.body = JSON.stringify(o.body);
      }
      let res;
      try {
        res = await fetch(url, init);
      } catch (e) {
        throw new Error('网络连接失败，请稍后重试');
      }
      if (res.status === 401) {
        window.location.href = '/login?next=/account';
        throw new Error('登录已失效，正在跳转…');
      }
      let data = null;
      try { data = await res.json(); } catch (e) { data = null; }
      if (!res.ok) throw new Error(formatErr(data && data.detail, `请求失败（${res.status}）`));
      return data || {};
    }
    async function withBusy(btn, fn) {
      if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }
      try { return await fn(); }
      finally { if (btn) { btn.disabled = false; btn.removeAttribute('aria-busy'); } }
    }

    /* ---------- Feedback ---------- */
    let toastTimer = 0;
    function toast(msg, kind) {
      const open = document.querySelectorAll('dialog[open]');
      const host = open.length ? open[open.length - 1] : document.body;
      if (toastEl.parentNode !== host) host.appendChild(toastEl);
      toastEl.textContent = msg;
      toastEl.classList.toggle('err', kind === 'err');
      toastEl.classList.add('show');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => toastEl.classList.remove('show'), kind === 'err' ? 4600 : 2600);
    }
    function releaseToast(dlg) {
      if (toastEl.parentNode === dlg) document.body.appendChild(toastEl);
    }
    async function copyText(text, okMsg) {
      const done = okMsg || '已复制';
      try {
        await navigator.clipboard.writeText(text);
        toast(done);
        return;
      } catch (e) { /* fall back below for non-secure contexts */ }
      const ta = h('textarea', { class: 'sr-only', readonly: true, 'aria-hidden': 'true' });
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
      if (ok) toast(done); else toast('复制失败，请手动选中后复制', 'err');
    }

    /* Modal dialog: confirm / prompt with optional async submit that keeps the dialog open on error. */
    function openDialog(opts) {
      const fields = opts.fields || [];
      return new Promise((resolve) => {
        const dlg = h('dialog', { class: 'dlg', 'aria-labelledby': 'dlgTitle' });
        const form = h('form', { novalidate: false });
        const bodyEl = h('div', { class: 'dlg-body' }, h('h2', { id: 'dlgTitle', text: opts.title }));
        if (opts.body) bodyEl.appendChild(h('p', { class: 'dlg-text', text: opts.body }));
        const inputs = {};
        fields.forEach((f, i) => {
          const id = `dlgField${i}`;
          let ctl;
          if (f.type === 'select') {
            ctl = h('select', { id });
            (f.options || []).forEach((o) => ctl.appendChild(h('option', { value: String(o.value), text: o.label })));
          } else {
            ctl = h('input', {
              id, type: f.type || 'text', placeholder: f.placeholder, autocomplete: f.autocomplete || 'off',
              min: f.min, max: f.max, required: f.required, spellcheck: 'false', maxlength: f.maxlength
            });
          }
          if (f.value !== undefined && f.value !== null) ctl.value = String(f.value);
          inputs[f.name] = ctl;
          bodyEl.appendChild(h('div', { class: 'field' },
            h('label', { for: id, text: f.label }), ctl, f.hint ? h('span', { class: 'hint', text: f.hint }) : null));
        });
        const err = h('p', { class: 'form-err', role: 'alert' });
        bodyEl.appendChild(err);
        const cancelBtn = h('button', { type: 'button', class: 'btn ghost', text: opts.cancelText || '取消' });
        const okBtn = h('button', { type: 'submit', class: opts.danger ? 'btn danger' : 'btn', text: opts.confirmText || '确定' });
        form.append(bodyEl, h('div', { class: 'dlg-foot' }, cancelBtn, okBtn));
        dlg.appendChild(form);
        document.body.appendChild(dlg);

        let result = null;
        let busy = false;
        const setBusy = (on) => {
          busy = on;
          okBtn.disabled = on;
          cancelBtn.disabled = on;
          if (on) okBtn.setAttribute('aria-busy', 'true'); else okBtn.removeAttribute('aria-busy');
        };
        cancelBtn.addEventListener('click', () => dlg.close());
        dlg.addEventListener('cancel', (e) => { if (busy) e.preventDefault(); });
        dlg.addEventListener('mousedown', (e) => { if (e.target === dlg && !busy) dlg.close(); });
        form.addEventListener('submit', async (e) => {
          e.preventDefault();
          if (busy) return;
          const vals = {};
          Object.keys(inputs).forEach((k) => { vals[k] = inputs[k].value; });
          if (opts.validate) {
            const msg = opts.validate(vals);
            if (msg) { err.textContent = msg; return; }
          }
          err.textContent = '';
          if (opts.onSubmit) {
            setBusy(true);
            try {
              const out = await opts.onSubmit(vals);
              result = out === undefined || out === null ? true : out;
            } catch (ex) {
              err.textContent = (ex && ex.message) || '操作失败';
              setBusy(false);
              return;
            }
            setBusy(false);
          } else {
            result = vals;
          }
          dlg.close();
        });
        dlg.addEventListener('close', () => {
          releaseToast(dlg);
          dlg.remove();
          resolve(result);
        });
        dlg.showModal();
        const first = fields.length ? inputs[fields[0].name] : (opts.danger ? cancelBtn : okBtn);
        first.focus();
      });
    }

    /* ---------- Time ---------- */
    const dtf = new Intl.DateTimeFormat('zh-CN', {
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false
    });
    function parseTime(iso) {
      if (!iso) return null;
      const d = new Date(iso);
      return Number.isNaN(d.getTime()) ? null : d;
    }
    function fmtTime(iso) {
      const d = parseTime(iso);
      return d ? dtf.format(d) : '—';
    }
    function remaining(iso) {
      const d = parseTime(iso);
      if (!d) return null;
      const ms = d.getTime() - Date.now();
      if (ms <= 0) return { text: '已到期', tone: 'warn' };
      const hrs = ms / 3600000;
      if (hrs < 1) return { text: `剩 ${Math.max(1, Math.round(ms / 60000))} 分钟`, tone: 'amber' };
      if (hrs < 24) return { text: `剩 ${Math.floor(hrs)} 小时`, tone: 'amber' };
      return { text: `剩 ${Math.floor(hrs / 24)} 天`, tone: '' };
    }
    function reasonText(r) {
      if (r === 'expired') return '到期清理';
      if (r === 'user_deleted') return '成员删除';
      if (r === 'admin_deleted') return '管理员删除';
      return r || '—';
    }
    function setNavCount(name, n) {
      const el = document.querySelector(`.sidenav [data-count="${name}"]`);
      if (el) el.textContent = n === null || n === undefined ? '' : String(n);
    }

    /* ---------- Account & MCP ---------- */
    function maskKey(k) {
      if (!k) return '';
      if (k.length <= 16) return k.slice(0, 4) + '••••••••';
      return k.slice(0, 12) + '••••••••••••' + k.slice(-4);
    }
    function buildMcpSnippet(tabId) {
      const mcpUrl = `${window.location.origin}/mcp`;
      const token = state.keyRevealed && state.keyValue ? state.keyValue : '<YOUR_API_KEY>';
      if (tabId === 'claude-code') {
        return `claude mcp add --transport http prism-mail "${mcpUrl}" \\` + '\n' + `  --header "Authorization: Bearer ${token}"`;
      }
      if (tabId === 'cursor') {
        return JSON.stringify({ mcpServers: { 'prism-mail': { url: mcpUrl, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);
      }
      if (tabId === 'antigravity') {
        return JSON.stringify({ mcpServers: { 'prism-mail': { serverUrl: mcpUrl, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);
      }
      if (tabId === 'gui') {
        return ['Transport:    Streamable HTTP', `Endpoint URL: ${mcpUrl}`, 'Header Name:  Authorization', `Header Value: Bearer ${token}`].join('\n');
      }
      if (tabId === 'openclaw') {
        return JSON.stringify({ mcpServers: { 'prism-mail': { transport: 'streamable-http', url: mcpUrl, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);
      }
      return JSON.stringify({ mcpServers: { 'prism-mail': { command: 'npx', args: ['-y', 'mcp-remote', mcpUrl, '--transport', 'http-only', '--header', `Authorization:Bearer ${token}`] } } }, null, 2);
    }
    function renderMcp() {
      $('mcpSnippet').textContent = buildMcpSnippet(state.mcpTab);
      $('mcpHint').textContent = MCP_HINTS[state.mcpTab] || '';
      document.querySelectorAll('#mcpTabs [data-tab]').forEach((b) => {
        const on = b.dataset.tab === state.mcpTab;
        b.setAttribute('aria-selected', on ? 'true' : 'false');
        b.tabIndex = on ? 0 : -1;
      });
    }
    function setKey(k, revealed) {
      state.keyRevealed = Boolean(revealed && k);
      state.keyValue = k || '';
      $('apiKeyInput').value = state.keyRevealed ? state.keyValue : (state.keyValue ? (state.keyValue.includes('•') || state.keyValue.includes('*') ? state.keyValue : maskKey(state.keyValue)) : '尚未生成');
      $('keyState').textContent = state.keyRevealed
        ? '完整密钥已解锁，仅在当前页面可见；刷新后恢复脱敏。'
        : '当前为脱敏显示。点击「查看」验证密码后即可复制完整密钥。';
      $('revealKeyBtn').textContent = state.keyRevealed ? '隐藏' : '查看';
      const token = state.keyRevealed ? state.keyValue : '<YOUR_API_KEY>';
      const addr = (state.me && state.me.email) || 'you@example.com';
      $('curlPreview').textContent =
        `curl -s -H "Authorization: Bearer ${token}" \\` + '\n' + `  "${window.location.origin}/api/agent/code?address=${addr}"`;
      renderMcp();
    }
    function applyPolicy(pol, cap, admin) {
      const p = pol && typeof pol === 'object' ? pol : {};
      const c = cap && typeof cap === 'object' ? cap : {};
      const setRow = (inputId, rowId, checked, allowed) => {
        const inp = $(inputId);
        inp.checked = Boolean(checked) && allowed;
        inp.disabled = !allowed;
        $(rowId).classList.toggle('is-locked', !allowed);
      };
      setRow('polAllowTriage', 'rowPolTriage', p.allow_triage !== false, admin || c.allow_agent_triage !== false);
      setRow('polAllowSync', 'rowPolSync', p.allow_sync !== false, admin || c.allow_agent_sync !== false);
      setRow('polAllowProvision', 'rowPolProvision', p.allow_provision, admin || Boolean(c.allow_temp_provision));
      setRow('polAllowSend', 'rowPolSend', p.allow_send, admin || (Boolean(c.can_send) && Boolean(c.allow_agent_send)));
      const addrs = Array.isArray(p.allowed_addresses) ? p.allowed_addresses : [];
      $('polAllowedAddresses').value = addrs.join('\n');
      if (!admin) {
        $('policyDesc').textContent = '你可以在管理员授予的上限之内，进一步收紧 API Key 的能力；灰显的开关已被管理员锁定。';
      }
    }
    function renderIdentity() {
      const me = state.me;
      const name = me.display_name || me.username;
      $('meAvatar').textContent = initial(name);
      $('topAvatar').textContent = initial(name);
      $('topName').textContent = name;
      $('meName').textContent = name;
      const role = $('meRole');
      role.textContent = me.is_admin ? '管理员' : '成员';
      role.className = me.is_admin ? 'tag accent' : 'tag';
      $('meHandle').textContent = `@${me.username}` + (me.email ? ` · ${me.email}` : '');
      const facts = $('meFacts');
      clear(facts);
      const caps = me.capabilities || {};
      const fact = (k, v, muted) => facts.appendChild(h('div', { class: 'fact' }, h('dt', { text: k }), h('dd', { class: muted ? 'muted' : null, text: v })));
      if (me.is_admin) {
        fact('临时邮箱', '不限配额');
      } else {
        const u = me.temp_usage || {};
        fact('临时邮箱', `${u.active_count || 0} / ${u.quota || 0}`);
      }
      fact('网页发信', caps.can_send ? '已开启' : '未开放', !caps.can_send);
      fact('外部邮箱', caps.can_add_external ? '已开启' : '未开放', !caps.can_add_external);
    }
    function renderMe() {
      const me = state.me;
      renderIdentity();
      $('accUser').value = me.username;
      setKey(me.api_key || me.api_key_masked || '', Boolean(me.api_key));
      applyPolicy(me.agent_policy, me.admin_cap, Boolean(me.is_admin));
      document.querySelectorAll('[data-admin-only]').forEach((n) => { n.hidden = !me.is_admin; });
      if (me.is_admin) {
        $('historyLede').textContent = '所有成员已过期或已删除的临时邮箱。可按成员筛选，并一键重建为持久或临时邮箱。';
      }
    }

    async function revealKey() {
      return openDialog({
        title: '查看完整 API 密钥',
        body: '为保护密钥安全，请先验证当前登录密码。',
        fields: [{ name: 'pw', label: '当前密码', type: 'password', autocomplete: 'current-password', required: true }],
        confirmText: '验证并查看',
        onSubmit: async (v) => {
          const d = await api('/api/auth/reveal-api-key', { method: 'POST', body: { current_password: v.pw } });
          setKey(d.api_key, true);
          return true;
        }
      });
    }

    /* ---------- History ---------- */
    let histTimer = 0;
    function scheduleHistory() {
      clearTimeout(histTimer);
      histTimer = setTimeout(loadHistory, 280);
    }
    async function loadHistory() {
      state.histRequested = true;
      const seq = ++state.histSeq;
      const q = $('historySearch').value.trim();
      const params = new URLSearchParams();
      if (q) params.set('q', q);
      let url = '/api/mailbox-history';
      let uid = '';
      if (isAdmin()) {
        url = '/api/admin/mailbox-history';
        uid = $('historyUser').value;
        if (uid) params.set('user_id', uid);
      }
      const qs = params.toString();
      try {
        const d = await api(url + (qs ? `?${qs}` : ''));
        if (seq !== state.histSeq) return;
        state.history = d.items || [];
        state.historyTotal = typeof d.total === 'number' ? d.total : state.history.length;
        if (!q && !uid) setNavCount('history', state.historyTotal);
        renderHistory(Boolean(q || uid));
      } catch (e) {
        if (seq !== state.histSeq) return;
        const list = $('historyList');
        clear(list);
        list.appendChild(emptyState('加载失败', e.message));
      }
    }
    function renderHistory(filtered) {
      const list = $('historyList');
      clear(list);
      const items = state.history;
      $('historyCount').textContent = state.historyTotal > items.length
        ? `显示 ${items.length} / ${state.historyTotal} 条`
        : `${state.historyTotal} 条`;
      if (!items.length) {
        list.appendChild(filtered
          ? emptyState('没有匹配的记录', '换个关键词或成员试试。')
          : emptyState('还没有历史临时邮箱', '临时邮箱到期或被删除后，地址与备注会保留在这里。'));
        return;
      }
      const frag = document.createDocumentFragment();
      items.forEach((it) => frag.appendChild(historyItem(it)));
      list.appendChild(frag);
    }
    function historyItem(it) {
      const title = h('div', { class: 'item-title' },
        h('span', { class: 'addr', text: it.address }),
        it.restored_at ? h('span', { class: 'tag ok', text: '已重建' }) : null,
        it.is_temp ? null : h('span', { class: 'tag', text: '原为持久' }));
      const main = h('div', { class: 'item-main' }, title, h('div', { class: it.name ? 'sub' : 'sub muted', text: it.name || '无备注' }));
      if (isAdmin()) {
        const who = it.username_snapshot ? `原属 @${it.username_snapshot}` + (it.user_id ? '' : '（已删除）') : '原属成员已删除';
        main.appendChild(h('div', { class: 'meta', text: who }));
      }
      const reasonTone = it.end_reason === 'expired' ? 'tag' : 'tag warn';
      const times = h('dl', { class: 'times' },
        h('dt', { text: '创建' }), h('dd', { text: fmtTime(it.created_at) }),
        h('dt', { text: '到期' }), h('dd', { text: fmtTime(it.expires_at) }),
        h('dt', { text: '结束' }), h('dd', null, fmtTime(it.ended_at), h('span', { class: reasonTone, text: reasonText(it.end_reason) })));
      const row = h('div', { class: 'item' }, main, times);
      if (isAdmin()) {
        row.appendChild(h('div', { class: 'actions' },
          h('button', { type: 'button', class: 'btn ghost sm', text: '重建为持久', onclick: () => restoreHistory(it, false) }),
          h('button', { type: 'button', class: 'btn ghost sm', text: '重建为临时', onclick: () => restoreHistory(it, true) })));
      } else {
        row.appendChild(h('div', { class: 'actions' },
          h('button', { type: 'button', class: 'btn ghost sm', text: '复制地址', onclick: () => copyText(it.address, '已复制历史地址，可发给管理员重建') })));
      }
      return row;
    }
    async function restoreHistory(it, asTemp) {
      try { await ensureAdmin(); } catch (e) { return; }
      const owners = state.users.map((u) => ({ value: u.id, label: userLabel(u) }));
      const defOwner = it.user_id && state.users.some((u) => u.id === it.user_id) ? it.user_id : state.me.id;
      const fields = [
        { name: 'owner', label: '归属成员', type: 'select', options: owners, value: defOwner },
        { name: 'name', label: '用途备注', value: it.name || '', placeholder: '选填', maxlength: 100 }
      ];
      if (asTemp) fields.push({ name: 'ttl', label: '有效期（小时）', type: 'number', min: 1, max: 8760, value: 168, required: true, hint: '168 小时 = 7 天，720 小时 = 30 天' });
      const res = await openDialog({
        title: asTemp ? '重建为临时邮箱' : '重建为持久邮箱',
        body: `将重新开通 ${it.address}。旧邮件不会恢复，新邮件从现在开始投递。`,
        fields,
        confirmText: '重建',
        onSubmit: (v) => {
          const body = { owner_id: Number(v.owner), as_temp: asTemp };
          if (v.name.trim()) body.name = v.name.trim();
          if (asTemp) body.ttl_hours = clampInt(v.ttl, 1, 8760, 168);
          return api(`/api/admin/mailbox-history/${it.id}/restore`, { method: 'POST', body });
        }
      });
      if (!res) return;
      toast(`已重建 ${res.address || it.address}`);
      loadHistory();
      refreshAdmin();
    }

    /* ---------- Admin data ---------- */
    async function loadOverview() {
      const d = await api('/api/admin/overview');
      state.overview = d;
      state.domains = d.local_domains || [];
      renderStats();
      fillDomainSelect();
    }
    async function loadUsers() {
      const d = await api('/api/admin/users');
      state.users = d.items || [];
      setNavCount('members', state.users.length);
      renderUsers();
      fillUserSelects();
    }
    function ensureAdmin() {
      if (!isAdmin()) return Promise.reject(new Error('需要管理员权限'));
      if (!state.adminReady) {
        state.adminReady = Promise.all([loadOverview(), loadUsers()]).catch((e) => {
          state.adminReady = null;
          toast(e.message, 'err');
          throw e;
        });
      }
      return state.adminReady;
    }
    function refreshAdmin() {
      const jobs = [loadOverview(), loadUsers()];
      if (state.mbLoaded) jobs.push(loadMailboxes());
      return Promise.all(jobs).catch((e) => toast(e.message, 'err'));
    }
    function renderStats() {
      const s = (state.overview && state.overview.stats) || {};
      const box = $('adminStats');
      clear(box);
      const parts = [
        [s.users, '位成员'], [s.local_domains, '个本地域名'],
        [s.active_temp_mailboxes, '个活跃临时邮箱'], [s.history_records, '条历史记录']
      ];
      parts.forEach(([n, label], i) => {
        if (i) box.appendChild(document.createTextNode(' · '));
        box.appendChild(h('span', { class: 'num', text: n === undefined ? '—' : n }));
        box.appendChild(document.createTextNode(` ${label}`));
      });
    }
    function fillSelect(sel, items, allLabel, fallbackValue) {
      const prev = sel.value;
      clear(sel);
      if (allLabel) sel.appendChild(h('option', { value: '', text: allLabel }));
      items.forEach((u) => sel.appendChild(h('option', { value: String(u.id), text: userLabel(u) })));
      const values = Array.from(sel.options).map((o) => o.value);
      if (prev && values.includes(prev)) sel.value = prev;
      else if (fallbackValue !== undefined && values.includes(String(fallbackValue))) sel.value = String(fallbackValue);
    }
    function fillUserSelects() {
      fillSelect($('historyUser'), state.users, '全部成员');
      fillSelect($('mbFilterOwner'), state.users, '全部归属');
      fillSelect($('ambOwner'), state.users, '', state.me.id);
      updateAmbPreview();
    }
    function fillDomainSelect() {
      const sel = $('ambDomain');
      const prev = sel.value;
      clear(sel);
      state.domains.forEach((d) => sel.appendChild(h('option', { value: String(d.id), text: `@${d.name}` })));
      if (prev && Array.from(sel.options).some((o) => o.value === prev)) sel.value = prev;
      $('ambSubmit').disabled = !state.domains.length;
      updateAmbPreview();
    }

    /* ---------- Members ---------- */
    function renderUsers() {
      const list = $('usersList');
      clear(list);
      const q = $('memberSearch').value.trim().toLowerCase();
      const items = state.users.filter((u) => !q || [u.username, u.display_name, u.email].some((s) => String(s || '').toLowerCase().includes(q)));
      $('memberCount').textContent = q ? `${items.length} / ${state.users.length} 位` : `${state.users.length} 位`;
      if (!items.length) {
        list.appendChild(q ? emptyState('没有匹配的成员', '换个关键词试试。') : emptyState('还没有成员', '点击「新建成员」邀请第一位朋友。'));
        return;
      }
      const frag = document.createDocumentFragment();
      items.forEach((u) => frag.appendChild(userItem(u)));
      list.appendChild(frag);
    }
    function userItem(u) {
      const self = u.id === state.me.id;
      const name = u.display_name || u.username;
      const title = h('div', { class: 'item-title' },
        h('span', { class: 'name', text: name }),
        u.is_admin ? h('span', { class: 'tag accent', text: '管理员' }) : null,
        u.is_active ? null : h('span', { class: 'tag warn', text: '已停用' }),
        self ? h('span', { class: 'tag', text: '你' }) : null);
      const who = h('div', { class: 'who' },
        h('span', { class: 'avatar', 'aria-hidden': 'true', text: initial(name) }),
        h('div', { class: 'who-main' }, title, h('div', { class: 'sub', text: `@${u.username}` + (u.email ? ` · ${u.email}` : '') })));
      const c = u.mailbox_counts || {};
      let grants;
      if (u.is_admin) grants = '全部本地域名';
      else if ((u.temp_grants || []).length) grants = u.temp_grants.map((g) => `${g.domain_name}（${g.prefix_mode === 'namespaced_custom' ? '命名空间' : '仅随机'}）`).join('、');
      else grants = '未授权临时邮箱域名';
      const info = h('div', { class: 'item-info' },
        h('div', { class: 'sub num', text: `${c.permanent || 0} 持久 · ${c.temp || 0} 临时 · ${c.external || 0} 外部` }),
        h('div', { class: 'meta', text: grants }));
      const actions = h('div', { class: 'actions' },
        h('button', { type: 'button', class: 'btn ghost sm', text: '编辑', 'aria-label': `编辑 ${name}`, onclick: () => openMemberDrawer(u) }));
      if (!self) actions.appendChild(h('button', { type: 'button', class: 'btn quiet sm', text: '重置密码', 'aria-label': `重置 ${name} 的密码`, onclick: () => resetPassword(u) }));
      return h('div', { class: u.is_active ? 'item' : 'item is-dim' }, who, info, actions);
    }
    function showSecret(title, label, secret) {
      const n = $('secretNotice');
      clear(n);
      const copyBtn = h('button', { type: 'button', class: 'btn sm', text: '复制密码', onclick: () => copyText(secret, '已复制密码') });
      n.append(
        h('div', { class: 'notice-main' },
          h('p', { class: 'notice-title', text: title }),
          h('p', { class: 'notice-text', text: `${label}只显示这一次，请立即复制并安全地转交。` }),
          h('code', { class: 'secret', text: secret })),
        h('div', { class: 'notice-actions' }, copyBtn,
          h('button', { type: 'button', class: 'btn quiet sm', text: '我已保存', onclick: () => { n.hidden = true; clear(n); } })));
      n.hidden = false;
      n.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      copyBtn.focus({ preventScroll: true });
    }
    async function resetPassword(u) {
      const name = u.display_name || u.username;
      const d = await openDialog({
        title: `重置 ${name} 的密码？`,
        body: '系统会生成新的随机密码，并让该成员所有已登录的会话立即失效。',
        confirmText: '重置密码',
        danger: true,
        onSubmit: () => api(`/api/admin/users/${u.id}/reset-password`, { method: 'POST', body: {} })
      });
      if (!d) return;
      if ($('memberDrawer').open) $('memberDrawer').close();
      showSecret(`已重置 @${u.username} 的密码`, '新密码', d.new_password);
    }
    async function deleteUser(u) {
      const d = await openDialog({
        title: `删除成员 @${u.username}？`,
        body: '其持久邮箱将转交给你；临时邮箱与外部邮箱会被移除（临时地址仍保留在历史记录中）。此操作无法撤销。',
        fields: [{ name: 'confirm', label: `输入 ${u.username} 以确认`, placeholder: u.username, required: true }],
        confirmText: '永久删除',
        danger: true,
        validate: (v) => (v.confirm.trim() === u.username ? '' : '输入的用户名不一致'),
        onSubmit: () => api(`/api/admin/users/${u.id}?reassign_to_admin=true`, { method: 'DELETE' })
      });
      if (!d) return;
      if ($('memberDrawer').open) $('memberDrawer').close();
      toast(`已删除成员 @${u.username}`);
      refreshAdmin();
      if (state.histRequested) loadHistory();
    }

    /* Member drawer */
    function currentRole() {
      const r = document.querySelector('input[name="mfRole"]:checked');
      return r ? r.value : 'member';
    }
    function setRole(role) {
      document.querySelectorAll('input[name="mfRole"]').forEach((r) => { r.checked = r.value === role; });
      syncRoleUI();
    }
    function syncRoleUI() {
      const admin = currentRole() === 'admin';
      document.querySelectorAll('#memberDrawer .member-only').forEach((s) => { s.hidden = admin; });
      $('mfAdminNote').hidden = !admin;
    }
    function normNs(raw) {
      return String(raw || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 20);
    }
    function grantUsername() {
      return state.drawerUser ? state.drawerUser.username : $('mfUsername').value;
    }
    function segmented(name, options, value, label) {
      const seg = h('div', { class: 'seg', role: 'radiogroup', 'aria-label': label });
      options.forEach(([val, text]) => {
        seg.appendChild(h('label', null,
          h('input', { type: 'radio', name, value: val, class: 'g-mode', checked: val === value }),
          h('span', { text })));
      });
      return seg;
    }
    function renderGrants(grants) {
      const box = $('mfGrants');
      clear(box);
      if (!state.domains.length) {
        box.appendChild(h('p', { class: 'hint', text: '还没有本地域名。添加域名后即可在这里授权。' }));
        return;
      }
      const map = {};
      (grants || []).forEach((g) => { map[g.domain_id] = g; });
      state.domains.forEach((dom) => {
        const g = map[dom.id];
        const swId = `grantOn${dom.id}`;
        const sw = h('input', { type: 'checkbox', class: 'switch g-on', role: 'switch', id: swId, checked: Boolean(g && g.allow_temp !== false) });
        const seg = segmented(`grantMode${dom.id}`, [['random_only', '仅随机'], ['namespaced_custom', '命名空间 + 自定义']],
          g && g.prefix_mode === 'namespaced_custom' ? 'namespaced_custom' : 'random_only', `@${dom.name} 前缀规则`);
        const ns = h('input', { type: 'text', class: 'g-ns', maxlength: 20, spellcheck: 'false', autocomplete: 'off', placeholder: '命名空间，默认取用户名', 'aria-label': `@${dom.name} 命名空间` });
        ns.value = g && g.namespace ? g.namespace : '';
        const preview = h('div', { class: 'meta grant-preview' });
        const body = h('div', { class: 'grant-body' }, seg, ns, preview);
        const update = () => {
          const mode = (seg.querySelector('input:checked') || {}).value || 'random_only';
          body.hidden = !sw.checked;
          ns.hidden = mode !== 'namespaced_custom';
          if (mode === 'namespaced_custom') {
            const space = normNs(ns.value) || normNs(grantUsername()) || '用户名';
            preview.textContent = `${space}-{标签}-xxxx@${dom.name}`;
          } else {
            preview.textContent = `t-••••••••••@${dom.name}`;
          }
        };
        sw.addEventListener('change', update);
        seg.addEventListener('change', update);
        ns.addEventListener('input', update);
        const row = h('div', { class: 'grant', dataset: { domainId: String(dom.id) } },
          h('div', { class: 'grant-head' }, h('label', { class: 'grant-name', for: swId, text: `@${dom.name}` }), sw),
          body);
        row.refresh = update;
        update();
        box.appendChild(row);
      });
    }
    function refreshGrantPreviews() {
      document.querySelectorAll('#mfGrants .grant').forEach((row) => { if (row.refresh) row.refresh(); });
    }
    function collectGrants() {
      return Array.from(document.querySelectorAll('#mfGrants .grant'))
        .filter((row) => row.querySelector('.g-on').checked)
        .map((row) => ({
          domain_id: Number(row.dataset.domainId),
          allow_temp: true,
          prefix_mode: (row.querySelector('.g-mode:checked') || {}).value || 'random_only',
          namespace: row.querySelector('.g-ns').value.trim()
        }));
    }
    async function openMemberDrawer(u) {
      try { await ensureAdmin(); } catch (e) { return; }
      state.drawerUser = u || null;
      const isEdit = Boolean(u);
      const self = isEdit && u.id === state.me.id;
      $('drawerTitle').textContent = isEdit ? `编辑 ${u.display_name || u.username}` : '新建成员';
      $('drawerSub').textContent = isEdit ? `@${u.username}` : '创建后会显示一次性初始密码，请转交给对方。';
      $('mfUsernameField').hidden = isEdit;
      $('mfUsername').disabled = isEdit;
      $('mfUsername').value = isEdit ? u.username : '';
      $('mfPasswordField').hidden = isEdit;
      $('mfPassword').disabled = isEdit;
      $('mfPassword').value = '';
      $('mfDisplayName').value = isEdit ? (u.display_name || '') : '';
      $('mfEmail').value = isEdit ? (u.email || '') : '';
      setRole(isEdit && (u.is_admin || u.role === 'admin') ? 'admin' : 'member');
      document.querySelectorAll('input[name="mfRole"]').forEach((r) => { r.disabled = self; });
      $('mfActiveRow').hidden = !isEdit || self;
      $('mfActive').checked = isEdit ? Boolean(u.is_active) : true;
      const cap = Object.assign({}, DEFAULT_CAP, (isEdit && u.admin_cap) || {});
      $('mfCanSend').checked = Boolean(cap.can_send);
      $('mfCanExt').checked = Boolean(cap.can_add_external);
      $('mfAllowTemp').checked = Boolean(cap.allow_temp_provision);
      $('mfAgentTriage').checked = Boolean(cap.allow_agent_triage);
      $('mfAgentSync').checked = Boolean(cap.allow_agent_sync);
      $('mfAgentSend').checked = Boolean(cap.allow_agent_send);
      $('mfQuota').value = cap.temp_quota;
      $('mfRate').value = cap.temp_rate_per_hour;
      $('mfDefTtl').value = cap.default_temp_ttl_hours;
      $('mfMaxTtl').value = cap.max_temp_ttl_hours;
      $('mfDanger').hidden = !isEdit || self;
      renderGrants(isEdit ? u.temp_grants : []);
      $('mfErr').textContent = '';
      const drawer = $('memberDrawer');
      if (!drawer.open) drawer.showModal();
      $('drawerBody').scrollTop = 0;
      (isEdit ? $('mfDisplayName') : $('mfUsername')).focus();
    }
    function closeDrawer() { $('memberDrawer').close(); }

    async function submitMember(e) {
      e.preventDefault();
      const err = $('mfErr');
      err.textContent = '';
      const u = state.drawerUser;
      const isEdit = Boolean(u);
      const role = currentRole();
      const payload = {
        display_name: $('mfDisplayName').value.trim(),
        email: $('mfEmail').value.trim(),
        role
      };
      if (payload.email && !$('mfEmail').checkValidity()) { err.textContent = '联系邮箱格式不正确'; $('mfEmail').focus(); return; }
      if (role === 'member') {
        const maxTtl = clampInt($('mfMaxTtl').value, 1, 8760, 720);
        const defTtl = clampInt($('mfDefTtl').value, 1, 8760, 168);
        if (defTtl > maxTtl) { err.textContent = '默认有效期不能超过最长有效期'; $('mfDefTtl').focus(); return; }
        payload.admin_cap = {
          can_send: $('mfCanSend').checked,
          can_add_external: $('mfCanExt').checked,
          allow_temp_provision: $('mfAllowTemp').checked,
          allow_agent_triage: $('mfAgentTriage').checked,
          allow_agent_sync: $('mfAgentSync').checked,
          allow_agent_send: $('mfAgentSend').checked,
          temp_quota: clampInt($('mfQuota').value, 0, 500, 20),
          temp_rate_per_hour: clampInt($('mfRate').value, 0, 100, 10),
          default_temp_ttl_hours: defTtl,
          max_temp_ttl_hours: maxTtl
        };
        payload.temp_grants = collectGrants();
      }
      if (isEdit && !$('mfActiveRow').hidden) payload.is_active = $('mfActive').checked;
      if (!isEdit) {
        const un = $('mfUsername').value.trim();
        if (un.length < 2) { err.textContent = '用户名至少 2 位'; $('mfUsername').focus(); return; }
        payload.username = un;
        const pw = $('mfPassword').value.trim();
        if (pw) {
          if (pw.length < 10) { err.textContent = '初始密码至少 10 位，或留空自动生成'; $('mfPassword').focus(); return; }
          payload.password = pw;
        }
      }
      await withBusy($('drawerSave'), async () => {
        try {
          const d = isEdit
            ? await api(`/api/admin/users/${u.id}`, { method: 'PATCH', body: payload })
            : await api('/api/admin/users', { method: 'POST', body: payload });
          closeDrawer();
          if (!isEdit && d.initial_password) {
            showSecret(`已创建成员 @${(d.user && d.user.username) || payload.username}`, '初始密码', d.initial_password);
          } else {
            toast('成员信息已保存');
          }
          refreshAdmin();
        } catch (ex) {
          err.textContent = ex.message;
        }
      });
    }

    /* ---------- Mailboxes ---------- */
    function mbType() {
      const r = document.querySelector('input[name="mbType"]:checked');
      return r ? r.value : '';
    }
    async function loadMailboxes() {
      const seq = ++state.mbSeq;
      const params = new URLSearchParams();
      const oid = $('mbFilterOwner').value;
      if (oid) params.set('owner_id', oid);
      const type = mbType();
      if (type === 'temp') params.set('is_temp', 'true');
      else if (type === 'permanent') params.set('is_temp', 'false');
      const qs = params.toString();
      try {
        const d = await api('/api/admin/mailboxes' + (qs ? `?${qs}` : ''));
        if (seq !== state.mbSeq) return;
        state.mailboxes = d.items || [];
        state.mbLoaded = true;
        if (!oid && !type) setNavCount('mailboxes', state.mailboxes.length);
        renderMailboxes();
      } catch (e) {
        if (seq !== state.mbSeq) return;
        const list = $('mbList');
        clear(list);
        list.appendChild(emptyState('加载失败', e.message));
      }
    }
    function renderMailboxes() {
      const list = $('mbList');
      clear(list);
      const type = mbType();
      const q = $('mbSearch').value.trim().toLowerCase();
      const items = state.mailboxes.filter((mb) => {
        if (type === 'external' && !mb.is_external) return false;
        if (type === 'permanent' && (mb.is_external || mb.is_temp)) return false;
        if (type === 'temp' && (!mb.is_temp || mb.is_external)) return false;
        if (!q) return true;
        return [mb.address, mb.name, mb.owner_username].some((s) => String(s || '').toLowerCase().includes(q));
      });
      const tempN = items.filter((mb) => mb.is_temp && !mb.is_external).length;
      $('mbCount').textContent = `${items.length} 个邮箱` + (tempN ? ` · ${tempN} 个临时` : '');
      if (!items.length) {
        list.appendChild(q || type || $('mbFilterOwner').value
          ? emptyState('没有匹配的邮箱', '调整筛选条件试试。')
          : emptyState('还没有邮箱', '展开上方「新建并分配邮箱」为成员开通。'));
        return;
      }
      const frag = document.createDocumentFragment();
      items.forEach((mb) => frag.appendChild(mbItem(mb)));
      list.appendChild(frag);
    }
    function mbItem(mb) {
      const temp = mb.is_temp && !mb.is_external;
      const typeTag = mb.is_external
        ? h('span', { class: 'tag', text: '外部' })
        : (temp ? h('span', { class: 'tag amber', text: '临时' }) : h('span', { class: 'tag ok', text: '持久' }));
      const main = h('div', { class: 'item-main' },
        h('div', { class: 'item-title' }, h('span', { class: 'addr', text: mb.address }), typeTag),
        h('div', { class: mb.name ? 'sub' : 'sub muted', text: mb.name || '无备注' }));
      const sel = h('select', { class: 'owner-select', 'aria-label': `${mb.address} 的归属成员`, disabled: Boolean(mb.is_external) });
      state.users.forEach((u) => sel.appendChild(h('option', { value: String(u.id), text: userLabel(u) })));
      if (mb.owner_id !== null && mb.owner_id !== undefined && !state.users.some((u) => u.id === mb.owner_id)) {
        sel.appendChild(h('option', { value: String(mb.owner_id), text: mb.owner_username ? `@${mb.owner_username}` : '未知成员' }));
      }
      sel.value = mb.owner_id === null || mb.owner_id === undefined ? '' : String(mb.owner_id);
      sel.addEventListener('change', () => assignMailbox(mb, sel));
      const owner = h('div', { class: 'item-info' }, sel, mb.is_external ? h('span', { class: 'meta', text: '外部邮箱不可转移' }) : null);
      let expiry;
      if (temp) {
        const r = remaining(mb.expires_at);
        expiry = h('div', { class: 'expiry' },
          h('span', { class: 'num', text: fmtTime(mb.expires_at) }),
          r ? h('span', { class: r.tone ? `tag ${r.tone}` : 'tag', text: r.text }) : null);
      } else {
        expiry = h('div', { class: 'expiry' }, h('span', { class: 'meta', text: mb.is_external ? '外部同步' : '长期有效' }));
      }
      const actions = h('div', { class: 'actions' });
      if (temp) actions.appendChild(h('button', { type: 'button', class: 'btn ghost sm', text: '转为持久', onclick: () => promoteMailbox(mb) }));
      return h('div', { class: 'item' }, main, owner, expiry, actions);
    }
    async function assignMailbox(mb, sel) {
      const prev = mb.owner_id === null || mb.owner_id === undefined ? '' : String(mb.owner_id);
      const target = state.users.find((u) => String(u.id) === sel.value);
      const ok = await openDialog({
        title: '变更邮箱归属？',
        body: `${mb.address} 及其中的邮件将归入 ${target ? userLabel(target) : '所选成员'} 名下。`,
        confirmText: '确认转移',
        onSubmit: () => api(`/api/admin/mailboxes/${mb.id}/assign`, { method: 'POST', body: { owner_id: Number(sel.value) } })
      });
      if (!ok) { sel.value = prev; return; }
      mb.owner_id = Number(sel.value);
      mb.owner_username = target ? target.username : '';
      toast(`已将 ${mb.address} 转给 ${target ? '@' + target.username : '所选成员'}`);
      loadUsers().catch(() => {});
      if ($('mbFilterOwner').value) loadMailboxes();
    }
    async function promoteMailbox(mb) {
      const ok = await openDialog({
        title: '转为持久邮箱？',
        body: `${mb.address} 将不再自动过期，并计入持久邮箱。`,
        confirmText: '转为持久',
        onSubmit: () => api(`/api/admin/mailboxes/${mb.id}/promote`, { method: 'POST' })
      });
      if (!ok) return;
      toast(`${mb.address} 已转为持久邮箱`);
      refreshAdmin();
    }
    function updateAmbPreview() {
      const dSel = $('ambDomain');
      const opt = dSel.options[dSel.selectedIndex];
      const domain = opt ? opt.textContent : '@域名';
      const prefix = $('ambPrefix').value.trim().toLowerCase() || '前缀';
      const temp = $('ambTemp').checked;
      $('ambTtlField').hidden = !temp;
      $('ambPreview').textContent = state.domains.length
        ? `将创建 ${prefix}${domain}` + (temp ? `，${clampInt($('ambTtl').value, 1, 8760, 168)} 小时后到期` : '')
        : '还没有本地域名';
    }

    /* ---------- Routing ---------- */
    function currentView() {
      const v = window.location.hash.replace(/^#/, '');
      if (!Object.prototype.hasOwnProperty.call(VIEWS, v)) return 'account';
      if (ADMIN_VIEWS.has(v) && !isAdmin()) return 'account';
      return v;
    }
    function route() {
      if (!state.me) return;
      const v = currentView();
      const raw = window.location.hash.replace(/^#/, '');
      if (raw && raw !== v) history.replaceState(null, '', `#${v}`);
      document.querySelectorAll('.view').forEach((s) => { s.hidden = s.dataset.view !== v; });
      document.querySelectorAll('.sidenav a[data-nav]').forEach((a) => {
        if (a.dataset.nav === v) a.setAttribute('aria-current', 'page');
        else a.removeAttribute('aria-current');
      });
      document.title = `${VIEWS[v]} · PrismMail`;
      const changed = state.activeView !== null && state.activeView !== v;
      if (changed && state.activeView === 'mcp' && state.keyRevealed) {
        setKey(maskKey(state.keyValue), false);
      }
      state.activeView = v;
      if (changed) window.scrollTo(0, 0);
      if (window.matchMedia('(max-width: 900px)').matches) {
        const link = document.querySelector(`.sidenav a[data-nav="${v}"]`);
        const nav = link && link.parentElement;
        if (nav) nav.scrollLeft = Math.max(0, link.offsetLeft - 20);
      }
      if (v === 'history' && !state.histRequested) loadHistory();
      if (v === 'members') ensureAdmin().catch(() => {});
      if (v === 'mailboxes') ensureAdmin().then(() => { if (!state.mbLoaded) loadMailboxes(); }).catch(() => {});
    }

    /* ---------- Wiring ---------- */
    window.addEventListener('hashchange', route);

    $('logoutBtn').addEventListener('click', async () => {
      try { await api('/api/auth/logout', { method: 'POST' }); } catch (e) { /* ignore */ }
      window.location.href = '/login';
    });

    $('checkAddresses').addEventListener('click', () => {
      $('polAllowedAddresses').focus({ preventScroll: true });
      $('polAllowedAddresses').scrollIntoView({ block: 'center' });
    });
    $('mcpTabs').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-tab]');
      if (!btn) return;
      state.mcpTab = btn.dataset.tab;
      renderMcp();
    });
    $('mcpTabs').addEventListener('keydown', (e) => {
      const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End'];
      if (!keys.includes(e.key)) return;
      const tabs = Array.from(document.querySelectorAll('#mcpTabs [data-tab]'));
      let i = tabs.findIndex((t) => t.dataset.tab === state.mcpTab);
      if (e.key === 'ArrowLeft') i = (i - 1 + tabs.length) % tabs.length;
      else if (e.key === 'ArrowRight') i = (i + 1) % tabs.length;
      else if (e.key === 'Home') i = 0;
      else i = tabs.length - 1;
      state.mcpTab = tabs[i].dataset.tab;
      renderMcp();
      tabs[i].focus();
      e.preventDefault();
    });
    $('copyMcpBtn').addEventListener('click', () => {
      copyText($('mcpSnippet').textContent || '', state.keyRevealed ? '已复制含完整 API Key 的 MCP 配置' : '已复制配置模板；查看密钥后可复制完整版本');
    });

    $('pwForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      await withBusy($('pwSubmit'), async () => {
        try {
          const d = await api('/api/auth/password', {
            method: 'POST',
            body: {
              new_username: $('accUser').value.trim(),
              current_password: $('curPw').value,
              new_password: $('newPw').value
            }
          });
          $('curPw').value = '';
          $('newPw').value = '';
          if (d.username && state.me) { state.me.username = d.username; renderIdentity(); }
          toast('凭据已更新，其他设备的登录已失效');
        } catch (ex) {
          toast(ex.message, 'err');
        }
      });
    });

    $('revealKeyBtn').addEventListener('click', () => {
      if (state.keyRevealed) { setKey(maskKey(state.keyValue), false); return; }
      revealKey().then((ok) => { if (ok) toast('已解锁完整 API Key'); });
    });
    $('copyKeyBtn').addEventListener('click', async () => {
      if (!state.keyRevealed) {
        const ok = await revealKey();
        if (!ok) return;
      }
      copyText(state.keyValue, '已复制 API Key');
    });
    $('copyOAuthBtn').addEventListener('click', () => {
      copyText($('oauthResource').textContent, '已复制 MCP 地址');
    });
    $('revokeOAuthBtn').addEventListener('click', async () => {
      const ok = await openDialog({
        title: '撤销全部 MCP 授权？',
        body: '所有通过 OAuth 连接的客户端都需要重新授权。现有 API 密钥保持有效。',
        confirmText: '全部撤销',
        danger: true,
        onSubmit: () => api('/api/auth/revoke-mcp-oauth', { method: 'POST' })
      });
      if (ok) toast('已撤销全部 MCP 授权');
    });
    $('rotateKeyBtn').addEventListener('click', async () => {
      const ok = await openDialog({
        title: '重置 API 密钥？',
        body: '旧密钥会立即失效，所有使用它的 Agent 与脚本都需要更新配置。通过 OAuth 连接的客户端也需要重新授权。',
        confirmText: '重置密钥',
        danger: true,
        onSubmit: async () => {
          const d = await api('/api/auth/rotate-api-key', { method: 'POST' });
          setKey(d.api_key, true);
          return true;
        }
      });
      if (ok) toast('已生成新密钥，旧密钥已作废');
    });

    $('policyForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const raw = $('polAllowedAddresses').value || '';
      const allowed = Array.from(new Set(raw.split(/[\r\n,;]+/).map((s) => s.trim().toLowerCase()).filter(Boolean)));
      const policy = {
        allow_triage: $('polAllowTriage').checked,
        allow_provision: $('polAllowProvision').checked,
        allow_sync: $('polAllowSync').checked,
        allow_send: $('polAllowSend').checked,
        allowed_addresses: allowed
      };
      await withBusy($('savePolicyBtn'), async () => {
        try {
          await api('/api/user/settings', { method: 'PATCH', body: { settings: { agent_policy: policy } } });
          $('polAllowedAddresses').value = allowed.join('\n');
          if (state.me) state.me.agent_policy = policy;
          toast('AI Agent 权限策略已保存');
        } catch (ex) {
          toast(ex.message, 'err');
        }
      });
    });

    $('historySearch').addEventListener('input', scheduleHistory);
    $('historySearch').addEventListener('keydown', (e) => { if (e.key === 'Enter') { clearTimeout(histTimer); loadHistory(); } });
    $('historyUser').addEventListener('change', loadHistory);

    $('memberSearch').addEventListener('input', renderUsers);
    $('openCreateUserBtn').addEventListener('click', () => openMemberDrawer(null));
    $('memberForm').addEventListener('submit', submitMember);
    $('drawerClose').addEventListener('click', closeDrawer);
    $('drawerCancel').addEventListener('click', closeDrawer);
    $('memberDrawer').addEventListener('mousedown', (e) => { if (e.target === $('memberDrawer')) closeDrawer(); });
    $('memberDrawer').addEventListener('close', () => releaseToast($('memberDrawer')));
    document.querySelectorAll('input[name="mfRole"]').forEach((r) => r.addEventListener('change', syncRoleUI));
    $('mfUsername').addEventListener('input', refreshGrantPreviews);
    $('mfResetBtn').addEventListener('click', () => { if (state.drawerUser) resetPassword(state.drawerUser); });
    $('mfDeleteBtn').addEventListener('click', () => { if (state.drawerUser) deleteUser(state.drawerUser); });

    $('mbSearch').addEventListener('input', renderMailboxes);
    $('mbFilterOwner').addEventListener('change', loadMailboxes);
    $('mbType').addEventListener('change', loadMailboxes);
    ['ambPrefix', 'ambTtl'].forEach((id) => $(id).addEventListener('input', updateAmbPreview));
    ['ambDomain', 'ambTemp'].forEach((id) => $(id).addEventListener('change', updateAmbPreview));
    $('adminCreateMbForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const temp = $('ambTemp').checked;
      const body = {
        domain_id: Number($('ambDomain').value),
        prefix: $('ambPrefix').value.trim(),
        owner_id: Number($('ambOwner').value),
        name: $('ambName').value.trim(),
        is_temp: temp
      };
      if (temp) body.ttl_hours = clampInt($('ambTtl').value, 1, 8760, 168);
      await withBusy($('ambSubmit'), async () => {
        try {
          const d = await api('/api/admin/mailboxes', { method: 'POST', body });
          $('ambPrefix').value = '';
          $('ambName').value = '';
          updateAmbPreview();
          toast(`已创建并分配 ${d.address}`);
          state.mbLoaded = true;
          refreshAdmin();
        } catch (ex) {
          toast(ex.message, 'err');
        }
      });
    });

    /* ---------- Boot ---------- */
    renderMcp();
    (async () => {
      try {
        state.me = await api('/api/auth/me');
        if (state.me.mcp_oauth_resource) {
          $('oauthResource').textContent = state.me.mcp_oauth_resource;
          if (state.me.gemini_send_available) {
            $('geminiSendHint').textContent = '在 Gemini 连接时可单独勾选直发。已有只读连接需重新授权。请在 Gemini 逐封确认，邮局接到有效请求后会立即发送。';
          }
          $('oauthBlock').hidden = false;
        }
      } catch (e) {
        $('boot').textContent = e.message || '加载失败，请刷新重试';
        return;
      }
      renderMe();
      $('boot').hidden = true;
      route();
      if (!state.histRequested) loadHistory();
      if (isAdmin()) ensureAdmin().catch(() => {});
    })();
  })();
  </script>
</body>
</html>
"""
