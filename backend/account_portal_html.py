"""Standalone HTML template for `/account` (Account Security, MCP Setup, Temp History & Admin Console).

Separated from `auth_portal.py` so UI refinements never touch authentication/session middleware.
Security invariant: ZERO `innerHTML` / `outerHTML` / `insertAdjacentHTML` — build all dynamic DOM via
`document.createElement` and `.textContent`.
"""

ACCOUNT_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>账户与成员 · PrismMail</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh;
      background: #09090b;
      color: #f4f4f5;
      font-family: "Inter", "PingFang SC", "HarmonyOS Sans SC", system-ui, sans-serif;
      padding: 40px 20px 72px;
      display: flex;
      justify-content: center;
      -webkit-font-smoothing: antialiased;
      line-height: 1.5;
    }
    .wrap { width: 100%; max-width: 920px; display: flex; flex-direction: column; gap: 22px; }
    .topbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
    .back-links { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .pill {
      padding: 7px 14px; border-radius: 999px; text-decoration: none;
      background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.11);
      color: #e4e4e7; font-size: 12.5px; font-weight: 500; cursor: pointer; transition: all 0.15s ease;
    }
    .pill:hover { background: rgba(255,255,255,0.11); border-color: rgba(255,255,255,0.24); color: #fff; }
    .pill-danger { color: #fda4af; border-color: rgba(244,63,94,0.30); }
    .pill-danger:hover { background: rgba(244,63,94,0.16); border-color: #fb7185; color: #fecdd3; }
    .nav-tabs {
      display: flex; gap: 6px; flex-wrap: wrap;
      border-bottom: 1px solid rgba(255,255,255,0.08);
      padding-bottom: 10px;
    }
    .nav-tab {
      padding: 8px 16px; border-radius: 10px; border: 1px solid transparent;
      background: transparent; color: #a1a1aa; font-size: 13.5px; font-weight: 500;
      cursor: pointer; transition: all 0.15s ease;
    }
    .nav-tab:hover { color: #fafafa; background: rgba(255,255,255,0.04); }
    .nav-tab.active {
      color: #fafafa; background: rgba(255,255,255,0.09);
      border-color: rgba(255,255,255,0.12);
    }
    .section { display: none; flex-direction: column; gap: 20px; }
    .section.active { display: flex; }
    .panel {
      background: #111115; border: 1px solid rgba(255,255,255,0.08);
      border-radius: 16px; padding: 24px;
    }
    h1 { font-size: 22px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.2; }
    h2 { font-size: 16px; font-weight: 600; margin-bottom: 6px; color: #fafafa; line-height: 1.25; }
    h3 { font-size: 14px; font-weight: 600; color: #fafafa; line-height: 1.3; }
    .sub-line { font-size: 13px; color: #a1a1aa; margin-top: 4px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .desc { font-size: 13px; color: #a1a1aa; margin-bottom: 18px; line-height: 1.55; }
    .grid { display: grid; gap: 14px; }
    .grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
    .grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    label { display: block; font-size: 12.5px; font-weight: 500; color: #d4d4d8; margin-bottom: 5px; }
    input[type="text"], input[type="password"], input[type="email"], input[type="number"], select, textarea {
      width: 100%; padding: 0 12px; border-radius: 10px;
      border: 1px solid rgba(255,255,255,0.12); background: #09090b;
      color: #fafafa; font-size: 13.5px; outline: none;
    }
    input[type="text"], input[type="password"], input[type="email"], input[type="number"], select { height: 38px; }
    textarea {
      min-height: 76px; padding: 10px 12px; resize: vertical;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12.5px; line-height: 1.5;
    }
    input:focus, select:focus, textarea:focus { border-color: #3b82f6; }
    .btn {
      height: 36px; padding: 0 16px; border-radius: 10px; border: none;
      background: #f4f4f5; color: #09090b;
      font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap;
      display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    }
    .btn:hover { background: #ffffff; }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .btn-outline {
      height: 36px; padding: 0 13px; border-radius: 10px;
      border: 1px solid rgba(255,255,255,0.16); background: rgba(255,255,255,0.04);
      color: #e4e4e7; font-size: 12.5px; font-weight: 500; cursor: pointer; white-space: nowrap;
      display: inline-flex; align-items: center; justify-content: center; gap: 5px;
    }
    .btn-outline:hover { background: rgba(255,255,255,0.10); border-color: rgba(255,255,255,0.28); }
    .btn-danger-outline {
      color: #fda4af; border-color: rgba(244,63,94,0.32);
    }
    .btn-danger-outline:hover { background: rgba(244,63,94,0.16); border-color: #fb7185; }
    .btn-sm { height: 28px; padding: 0 10px; font-size: 12px; border-radius: 8px; }
    .key-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .key-row input { flex: 1 1 240px; }
    .code-box {
      margin-top: 12px; padding: 12px 14px; border-radius: 10px;
      background: #09090b; border: 1px solid rgba(255,255,255,0.08);
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px; color: #93c5fd; overflow-x: auto; line-height: 1.55;
      white-space: pre;
    }
    .msg { margin-top: 10px; font-size: 12.5px; font-weight: 500; display: none; }
    .mcp-drawer {
      margin-top: 18px; padding-top: 18px;
      border-top: 1px solid rgba(255,255,255,0.08);
    }
    .mcp-header, .panel-head {
      display: flex; align-items: center; justify-content: space-between;
      gap: 10px; flex-wrap: wrap; margin-bottom: 12px;
    }
    .mcp-sub { font-size: 12px; color: #a1a1aa; margin-top: 2px; }
    .mcp-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
    .mcp-tab {
      padding: 6px 11px; border-radius: 8px;
      border: 1px solid rgba(255,255,255,0.11); background: rgba(255,255,255,0.03);
      color: #a1a1aa; font-size: 12px; font-weight: 500; cursor: pointer;
    }
    .mcp-tab:hover { color: #fafafa; border-color: rgba(255,255,255,0.24); }
    .mcp-tab.active {
      background: rgba(59,130,246,0.18); border-color: rgba(96,165,250,0.55);
      color: #dbeafe;
    }
    .mcp-hint { font-size: 12px; color: #a1a1aa; margin-top: 8px; line-height: 1.5; }
    .policy-list { display: flex; flex-direction: column; gap: 10px; margin-bottom: 14px; }
    .policy-item {
      display: flex; align-items: center; justify-content: space-between; gap: 14px;
      padding: 12px 14px; border-radius: 12px;
      background: #09090b; border: 1px solid rgba(255,255,255,0.07);
    }
    .policy-item.warn { border-color: rgba(244,63,94,0.25); }
    .policy-item.locked { opacity: 0.62; }
    .policy-meta { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
    .policy-title { font-size: 13px; font-weight: 600; color: #fafafa; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .policy-desc { font-size: 12px; color: #a1a1aa; line-height: 1.5; }
    .badge {
      font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px;
      background: rgba(59,130,246,0.15); color: #93c5fd; white-space: nowrap;
    }
    .badge-ok { background: rgba(16,185,129,0.15); color: #6ee7b7; }
    .badge-muted { background: rgba(255,255,255,0.08); color: #a1a1aa; }
    .badge-warn { background: rgba(244,63,94,0.16); color: #fda4af; }
    .badge-amber { background: rgba(245,158,11,0.16); color: #fcd34d; }
    .switch { position: relative; display: inline-block; width: 40px; height: 22px; flex-shrink: 0; margin: 0; }
    .switch input { opacity: 0; width: 0; height: 0; position: absolute; }
    .slider {
      position: absolute; cursor: pointer; inset: 0;
      background: rgba(255,255,255,0.14); border-radius: 999px;
      transition: background 0.18s ease;
    }
    .slider::before {
      content: ""; position: absolute; height: 16px; width: 16px;
      left: 3px; top: 3px; border-radius: 50%;
      background: #f4f4f5; transition: transform 0.18s ease;
    }
    .switch input:checked + .slider { background: #3b82f6; }
    .switch input:checked + .slider::before { transform: translateX(18px); }
    .switch.warn input:checked + .slider { background: #e11d48; }
    .switch input:disabled + .slider { cursor: not-allowed; opacity: 0.5; }
    .stat-row { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
    .stat-card {
      background: #111115; border: 1px solid rgba(255,255,255,0.08);
      border-radius: 14px; padding: 14px 16px;
    }
    .stat-label { font-size: 12px; color: #a1a1aa; }
    .stat-val { font-size: 22px; font-weight: 700; margin-top: 4px; font-variant-numeric: tabular-nums; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid rgba(255,255,255,0.07); vertical-align: middle; }
    th { font-size: 12px; color: #a1a1aa; font-weight: 500; white-space: nowrap; }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
    .actions { display: flex; gap: 6px; flex-wrap: wrap; }
    .empty { padding: 28px 12px; text-align: center; color: #71717a; font-size: 13px; }
    .secret-banner {
      margin-top: 12px; padding: 12px 14px; border-radius: 10px;
      background: rgba(16,185,129,0.10); border: 1px solid rgba(16,185,129,0.35);
      color: #d1fae5; font-size: 13px; display: none;
    }
    .grant-row {
      display: grid; grid-template-columns: minmax(140px, 1.4fr) 150px 1fr; gap: 8px;
      align-items: center; padding: 8px 10px; border-radius: 10px;
      background: #09090b; border: 1px solid rgba(255,255,255,0.07);
    }
    .grant-check { display: flex; align-items: center; gap: 8px; margin: 0; cursor: pointer; font-size: 13px; }
    .grant-check input { width: 16px; height: 16px; }
    .check-inline { display: flex; align-items: center; gap: 8px; margin: 0; cursor: pointer; font-size: 13px; }
    .check-inline input { width: 16px; height: 16px; }
    .modal-mask {
      position: fixed; inset: 0; background: rgba(0,0,0,0.72);
      display: none; align-items: center; justify-content: center; padding: 16px; z-index: 50;
    }
    .modal-mask.open { display: flex; }
    .modal-card {
      width: 100%; max-width: 600px; max-height: 90vh; overflow-y: auto;
      background: #141418; border: 1px solid rgba(255,255,255,0.12);
      border-radius: 16px; padding: 22px; display: flex; flex-direction: column; gap: 14px;
    }
    .hidden { display: none !important; }
    @media (max-width: 720px) {
      .grid-2, .grid-3, .stat-row { grid-template-columns: 1fr; }
      .grant-row { grid-template-columns: 1fr; }
      input[type="text"], input[type="password"], input[type="email"], input[type="number"], select, textarea { font-size: 16px; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="topbar">
      <div>
        <h1>账户安全与设置</h1>
        <div class="sub-line">
          <span id="meSubtitle">管理登录凭据、API 密钥与 AI Agent MCP 权限</span>
          <span class="badge hidden" id="roleBadge"></span>
        </div>
      </div>
      <div class="back-links">
        <a class="pill" href="/">返回邮局</a>
        <a class="pill" href="/ui">界面主题</a>
        <button type="button" class="pill pill-danger" id="logoutBtn">退出登录</button>
      </div>
    </div>

    <div class="nav-tabs" id="mainNavTabs" role="tablist">
      <button type="button" class="nav-tab active" data-sec="sec-account">账户与 MCP</button>
      <button type="button" class="nav-tab" data-sec="sec-history">历史临时邮箱</button>
      <button type="button" class="nav-tab hidden" data-sec="sec-admin-users" id="tabAdminUsers">成员管理</button>
      <button type="button" class="nav-tab hidden" data-sec="sec-admin-mailboxes" id="tabAdminMailboxes">邮箱分配</button>
    </div>

    <!-- SECTION: ACCOUNT & MCP -->
    <div class="section active" id="sec-account">
      <div class="panel">
        <h2>登录密码</h2>
        <p class="desc">更新用户名或密码后，其他设备上的登录状态将失效。</p>
        <form id="pwForm" class="grid">
          <div class="grid-2">
            <div>
              <label for="accUser">用户名</label>
              <input type="text" id="accUser" required />
            </div>
            <div>
              <label for="curPw">当前密码</label>
              <input type="password" id="curPw" placeholder="输入当前密码" required />
            </div>
          </div>
          <div>
            <label for="newPw">新密码</label>
            <input type="password" id="newPw" placeholder="至少 10 位" minlength="10" required />
          </div>
          <div>
            <button type="submit" class="btn">保存修改</button>
            <div id="pwMsg" class="msg"></div>
          </div>
        </form>
      </div>

      <div class="panel">
        <h2>API 密钥与 MCP 接入</h2>
        <p class="desc">调用 MCP (/mcp) 或自动化 REST 接口时，请在请求头携带此 Bearer 密钥。默认脱敏显示，可验证密码查看或直接重置。</p>
        <div class="key-row">
          <input type="text" id="apiKeyInput" readonly class="mono" />
          <button type="button" class="btn" id="copyKeyBtn">复制</button>
          <button type="button" class="btn-outline" id="revealKeyBtn">查看</button>
          <button type="button" class="btn-outline" id="rotateKeyBtn">重置</button>
        </div>
        <pre class="code-box" id="curlPreview"></pre>
        <div id="keyMsg" class="msg"></div>

        <div class="mcp-drawer">
          <div class="mcp-header">
            <div>
              <h3>60 秒接入 AI Agent（MCP）</h3>
              <p class="mcp-sub">原生 Remote Streamable HTTP 端点，复制下方配置即可接入任意支持 MCP 的客户端。</p>
            </div>
            <button type="button" class="btn-outline btn-sm" id="copyMcpBtn">复制配置</button>
          </div>
          <div class="mcp-tabs" id="mcpTabs" role="tablist">
            <button type="button" class="mcp-tab active" data-tab="claude-code">Claude Code</button>
            <button type="button" class="mcp-tab" data-tab="cursor">Cursor</button>
            <button type="button" class="mcp-tab" data-tab="antigravity">Antigravity</button>
            <button type="button" class="mcp-tab" data-tab="gui">Cherry / Dify / n8n</button>
            <button type="button" class="mcp-tab" data-tab="openclaw">OpenClaw / Hermes</button>
            <button type="button" class="mcp-tab" data-tab="claude-desktop">Claude Desktop</button>
          </div>
          <pre class="code-box" id="mcpSnippet"></pre>
          <p class="mcp-hint" id="mcpHint"></p>
          <div id="mcpMsg" class="msg"></div>
        </div>
      </div>

      <div class="panel">
        <h2>AI Agent 权限策略</h2>
        <p class="desc" id="policyDesc">细粒度控制 Bearer API Key 通过 MCP 与 /api/agent/* 访问邮局时的能力边界。</p>
        <form id="policyForm" class="grid">
          <div class="policy-list">
            <div class="policy-item" id="rowPolTriage">
              <div class="policy-meta">
                <div class="policy-title">整理邮件与创建草稿 <span class="badge">allow_triage</span></div>
                <div class="policy-desc">允许标记已读、归档、加标签、写摘要以及在草稿箱创建待审草稿（不触发真实外发）。</div>
              </div>
              <label class="switch"><input type="checkbox" id="polAllowTriage" /><span class="slider"></span></label>
            </div>
            <div class="policy-item" id="rowPolSync">
              <div class="policy-meta">
                <div class="policy-title">触发外部邮箱同步 <span class="badge">allow_sync</span></div>
                <div class="policy-desc">允许在等待验证码或检索邮件时触发已接入外部 IMAP 邮箱的定向实时同步。</div>
              </div>
              <label class="switch"><input type="checkbox" id="polAllowSync" /><span class="slider"></span></label>
            </div>
            <div class="policy-item" id="rowPolProvision">
              <div class="policy-meta">
                <div class="policy-title">开通临时别名邮箱 <span class="badge">allow_provision</span></div>
                <div class="policy-desc" id="polProvisionDesc">允许 Agent 在授权域名下自动创建新临时邮箱。</div>
              </div>
              <label class="switch"><input type="checkbox" id="polAllowProvision" /><span class="slider"></span></label>
            </div>
            <div class="policy-item warn" id="rowPolSend">
              <div class="policy-meta">
                <div class="policy-title">允许 REST 接口直接外发 <span class="badge badge-warn">allow_send</span></div>
                <div class="policy-desc">允许 /api/agent/send 与 /reply 直接外发邮件（MCP 默认仅写草稿箱）。</div>
              </div>
              <label class="switch warn"><input type="checkbox" id="polAllowSend" /><span class="slider"></span></label>
            </div>
          </div>

          <div>
            <label for="polAllowedAddresses">允许访问的邮箱白名单（逗号或换行分隔，留空表示不限制本人名下邮箱）</label>
            <textarea id="polAllowedAddresses" placeholder="verify@example.com&#10;bot@example.com"></textarea>
          </div>

          <div>
            <button type="submit" class="btn" id="savePolicyBtn">保存 Agent 策略</button>
            <div id="policyMsg" class="msg"></div>
          </div>
        </form>
      </div>
    </div>

    <!-- SECTION: TEMP MAILBOX HISTORY -->
    <div class="section" id="sec-history">
      <div class="panel">
        <div class="panel-head">
          <div>
            <h2 id="historyTitle">我的历史临时邮箱</h2>
            <p class="desc" style="margin-bottom:0;" id="historyDesc">已过期或已删除的临时邮箱会保留地址与用途备注（不保留旧邮件正文）。如需重新启用，可将地址告知管理员一键重建。</p>
          </div>
          <div class="actions">
            <input type="text" id="historySearch" placeholder="按地址或备注筛选" style="width:200px;height:32px;" />
            <button type="button" class="btn-outline btn-sm" id="refreshHistoryBtn">刷新</button>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>邮箱地址</th>
                <th>用途备注</th>
                <th id="histOwnerCol" class="hidden">原主人</th>
                <th>结束时间</th>
                <th>原因</th>
                <th id="histActionCol" class="hidden">操作</th>
              </tr>
            </thead>
            <tbody id="historyTbody"></tbody>
          </table>
        </div>
        <div id="historyMsg" class="msg"></div>
      </div>
    </div>

    <!-- SECTION: ADMIN USERS -->
    <div class="section" id="sec-admin-users">
      <div class="stat-row" id="adminStats">
        <div class="stat-card"><div class="stat-label">成员总数</div><div class="stat-val" id="stUsers">-</div></div>
        <div class="stat-card"><div class="stat-label">本地域名</div><div class="stat-val" id="stDomains">-</div></div>
        <div class="stat-card"><div class="stat-label">活跃临时邮箱</div><div class="stat-val" id="stTemp">-</div></div>
        <div class="stat-card"><div class="stat-label">历史归档记录</div><div class="stat-val" id="stHist">-</div></div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <div>
            <h2>成员列表</h2>
            <p class="desc" style="margin-bottom:0;">创建受邀朋友账号、配置可建临时邮箱的域名与前缀模式，以及发信和外部邮箱权限上限。</p>
          </div>
          <button type="button" class="btn" id="openCreateUserBtn">新建成员</button>
        </div>
        <div class="secret-banner" id="adminSecretBanner"></div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>用户</th>
                <th>状态</th>
                <th>邮箱数（持久 / 临时 / 外部）</th>
                <th>授权域名</th>
                <th>权限</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody id="usersTbody"></tbody>
          </table>
        </div>
        <div id="usersMsg" class="msg"></div>
      </div>
    </div>

    <!-- SECTION: ADMIN MAILBOXES -->
    <div class="section" id="sec-admin-mailboxes">
      <div class="panel">
        <div class="panel-head">
          <div>
            <h2>创建并分配域名邮箱</h2>
            <p class="desc" style="margin-bottom:0;">为指定成员开通持久或临时域名邮箱（仅管理员可自定义稀有前缀）。</p>
          </div>
        </div>
        <form id="adminCreateMbForm" class="grid">
          <div class="grid-3">
            <div>
              <label for="ambDomain">所属域名</label>
              <select id="ambDomain" required></select>
            </div>
            <div>
              <label for="ambPrefix">邮箱前缀</label>
              <input type="text" id="ambPrefix" placeholder="如 alice" required />
            </div>
            <div>
              <label for="ambOwner">分配给成员</label>
              <select id="ambOwner" required></select>
            </div>
          </div>
          <div class="grid-2">
            <div>
              <label for="ambName">备注名称（选填）</label>
              <input type="text" id="ambName" placeholder="如 Alice 常用邮箱" />
            </div>
            <div style="display:flex;align-items:flex-end;">
              <button type="submit" class="btn">创建并分配</button>
            </div>
          </div>
          <div id="ambMsg" class="msg"></div>
        </form>
      </div>

      <div class="panel">
        <div class="panel-head">
          <div>
            <h2>全部邮箱归属（仅元数据）</h2>
            <p class="desc" style="margin-bottom:0;">可调整邮箱归属人，或将朋友的临时邮箱一键转正为持久邮箱。</p>
          </div>
          <div class="actions">
            <select id="mbFilterOwner" style="width:160px;height:32px;"></select>
            <button type="button" class="btn-outline btn-sm" id="refreshMbBtn">刷新</button>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>邮箱地址</th>
                <th>归属</th>
                <th>类型 / 到期</th>
                <th>备注</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody id="adminMbTbody"></tbody>
          </table>
        </div>
        <div id="adminMbMsg" class="msg"></div>
      </div>
    </div>
  </div>

  <!-- MODAL: CREATE / EDIT USER -->
  <div class="modal-mask" id="userModal">
    <div class="modal-card">
      <div class="panel-head" style="margin-bottom:0;">
        <h2 id="userModalTitle" style="margin:0;">新建成员</h2>
        <button type="button" class="btn-outline btn-sm" id="closeUserModalBtn">关闭</button>
      </div>
      <form id="userModalForm" class="grid">
        <input type="hidden" id="umId" />
        <div class="grid-2">
          <div>
            <label for="umUsername">用户名</label>
            <input type="text" id="umUsername" placeholder="小写字母/数字/下划线" required />
          </div>
          <div>
            <label for="umDisplayName">显示名称</label>
            <input type="text" id="umDisplayName" placeholder="如 Alice" />
          </div>
        </div>
        <div class="grid-2" id="umPasswordRow">
          <div>
            <label for="umPassword">初始密码（留空自动生成）</label>
            <input type="text" id="umPassword" placeholder="至少 10 位或留空" />
          </div>
          <div>
            <label for="umRole">角色</label>
            <select id="umRole">
              <option value="member">普通成员</option>
              <option value="admin">管理员</option>
            </select>
          </div>
        </div>

        <div class="grid-2">
          <label class="check-inline"><input type="checkbox" id="umCanSend" checked /> 允许网页端发信</label>
          <label class="check-inline"><input type="checkbox" id="umCanExt" checked /> 允许绑定外部邮箱</label>
          <label class="check-inline"><input type="checkbox" id="umAllowTemp" checked /> 允许创建临时邮箱</label>
          <label class="check-inline"><input type="checkbox" id="umAllowAgentSend" /> 允许 REST Agent 直发</label>
        </div>

        <div class="grid-2">
          <div>
            <label for="umQuota">活跃临时邮箱配额</label>
            <input type="number" id="umQuota" min="0" max="500" value="20" />
          </div>
          <div>
            <label for="umRate">每小时创建上限</label>
            <input type="number" id="umRate" min="0" max="100" value="10" />
          </div>
          <div>
            <label for="umDefaultTtl">默认有效期（小时）</label>
            <input type="number" id="umDefaultTtl" min="1" max="8760" value="168" />
          </div>
          <div>
            <label for="umMaxTtl">最长有效期（小时）</label>
            <input type="number" id="umMaxTtl" min="1" max="8760" value="720" />
          </div>
        </div>

        <div>
          <label>可创建临时邮箱的域名与前缀模式</label>
          <div id="umGrantsList" class="grid" style="gap:8px;margin-top:6px;"></div>
        </div>

        <div class="actions" style="justify-content:flex-end;">
          <button type="button" class="btn-outline" id="cancelUserModalBtn">取消</button>
          <button type="submit" class="btn" id="saveUserModalBtn">保存</button>
        </div>
        <div id="umMsg" class="msg"></div>
      </form>
    </div>
  </div>

  <script>
    const CSRF_HDR = { 'X-Requested-With': 'PrismMail' };
    let meData = null;
    let currentKeyValue = '';
    let keyRevealed = false;
    let activeMcpTab = 'claude-code';
    let adminDomains = [];
    let adminUsers = [];

    const MCP_HINTS = {
      'claude-code': '在终端执行上述命令即可注册 Streamable HTTP MCP 服务；建议搭配仓库内 skills/prism-mail/SKILL.md 使用。',
      'cursor': '粘贴至项目根目录 .cursor/mcp.json 或全局 ~/.cursor/mcp.json 后重载 Cursor 生效。',
      'antigravity': '粘贴至 Antigravity 的 mcp_config.json（使用 serverUrl + headers 直连原生 /mcp）。',
      'gui': '在 Cherry Studio / Dify / n8n 的 MCP 设置中选择 Streamable HTTP，按以上字段填入端点与认证头即可。',
      'openclaw': '将上述 MCP 配置加入 OpenClaw / Hermes 配置，并加载 skills/prism-mail/SKILL.md 工作流指引。',
      'claude-desktop': '粘贴至 claude_desktop_config.json；通过 mcp-remote 桥接原生 /mcp 端点。'
    };

    function el(tag, attrs, text) {
      const node = document.createElement(tag);
      if (attrs) {
        for (const [k, v] of Object.entries(attrs)) {
          if (v === null || v === undefined) continue;
          if (k === 'className') node.className = v;
          else if (k === 'checked' || k === 'disabled' || k === 'selected' || k === 'value') node[k] = v;
          else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
          else node.setAttribute(k, String(v));
        }
      }
      if (text !== undefined && text !== null) node.textContent = String(text);
      return node;
    }

    function clearEl(node) { while (node.firstChild) node.removeChild(node.firstChild); }

    function formatErr(detail, fallback) {
      if (typeof detail === 'string' && detail) return detail;
      if (Array.isArray(detail) && detail.length) return (detail[0] && detail[0].msg) || fallback;
      return fallback;
    }

    function flash(node, text, ok) {
      node.style.display = 'block';
      node.style.color = ok ? '#34d399' : '#fb7185';
      node.textContent = text;
    }

    function fmtTime(iso) {
      if (!iso) return '-';
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return iso;
      return d.toLocaleString('zh-CN', { hour12: false });
    }

    function reasonText(r) {
      if (r === 'expired') return '到期清理';
      if (r === 'user_deleted') return '用户删除';
      if (r === 'admin_deleted') return '管理员删除';
      return r || '-';
    }

    function buildMcpSnippet(tabId) {
      const mcpUrl = `${window.location.origin}/mcp`;
      const token = keyRevealed && currentKeyValue ? currentKeyValue : '<YOUR_API_KEY>';
      if (tabId === 'claude-code') {
        return `claude mcp add --transport http prism-mail "${mcpUrl}" \\\\` + '\\n' + `  --header "Authorization: Bearer ${token}"`;
      }
      if (tabId === 'cursor') {
        return JSON.stringify({ mcpServers: { 'prism-mail': { url: mcpUrl, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);
      }
      if (tabId === 'antigravity') {
        return JSON.stringify({ mcpServers: { 'prism-mail': { serverUrl: mcpUrl, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);
      }
      if (tabId === 'gui') {
        return ['Transport:    Streamable HTTP', `Endpoint URL: ${mcpUrl}`, 'Header Name:  Authorization', `Header Value: Bearer ${token}`].join('\\n');
      }
      if (tabId === 'openclaw') {
        return JSON.stringify({ mcpServers: { 'prism-mail': { transport: 'streamable-http', url: mcpUrl, headers: { Authorization: `Bearer ${token}` } } } }, null, 2);
      }
      return JSON.stringify({ mcpServers: { 'prism-mail': { command: 'npx', args: ['-y', 'mcp-remote', mcpUrl, '--transport', 'http-only', '--header', `Authorization:Bearer ${token}`] } } }, null, 2);
    }

    function renderMcpDrawer() {
      document.getElementById('mcpSnippet').textContent = buildMcpSnippet(activeMcpTab);
      document.getElementById('mcpHint').textContent = MCP_HINTS[activeMcpTab] || '';
      document.querySelectorAll('#mcpTabs .mcp-tab').forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.tab === activeMcpTab);
      });
    }

    function setKey(k, revealed) {
      keyRevealed = Boolean(revealed);
      currentKeyValue = k || '';
      document.getElementById('apiKeyInput').value = currentKeyValue;
      const previewVal = keyRevealed ? currentKeyValue : '<YOUR_API_KEY>';
      const emailHint = (meData && meData.email) ? meData.email : 'you@example.com';
      document.getElementById('curlPreview').textContent =
        `curl -s -H "Authorization: Bearer ${previewVal}" "${window.location.origin}/api/agent/code?address=${emailHint}"`;
      renderMcpDrawer();
    }

    function applyPolicyToForm(pol, cap, isAdmin) {
      const safePol = (pol && typeof pol === 'object') ? pol : {};
      const safeCap = (cap && typeof cap === 'object') ? cap : {};
      const setRow = (inputId, rowId, checked, allowed) => {
        const inp = document.getElementById(inputId);
        const row = document.getElementById(rowId);
        inp.checked = Boolean(checked) && allowed;
        inp.disabled = !allowed;
        row.classList.toggle('locked', !allowed);
      };
      const allowTriage = isAdmin || safeCap.allow_agent_triage !== false;
      const allowSync = isAdmin || safeCap.allow_agent_sync !== false;
      const allowProv = isAdmin || Boolean(safeCap.allow_temp_provision);
      const allowSend = isAdmin || (Boolean(safeCap.can_send) && Boolean(safeCap.allow_agent_send));

      setRow('polAllowTriage', 'rowPolTriage', safePol.allow_triage !== false, allowTriage);
      setRow('polAllowSync', 'rowPolSync', safePol.allow_sync !== false, allowSync);
      setRow('polAllowProvision', 'rowPolProvision', safePol.allow_provision, allowProv);
      setRow('polAllowSend', 'rowPolSend', safePol.allow_send, allowSend);

      const addrs = Array.isArray(safePol.allowed_addresses) ? safePol.allowed_addresses : [];
      document.getElementById('polAllowedAddresses').value = addrs.join('\\n');
      if (!isAdmin) {
        document.getElementById('policyDesc').textContent =
          '你可以在管理员授予的权限上限内进一步收紧 API Key 能力；灰显开关表示已被管理员锁定关闭。';
      }
    }

    async function loadMe() {
      const res = await fetch('/api/auth/me', { headers: CSRF_HDR });
      if (res.status === 401) { window.location.href = '/login?next=/account'; return; }
      const d = await res.json();
      meData = d;
      document.getElementById('accUser').value = d.username;
      const badge = document.getElementById('roleBadge');
      badge.classList.remove('hidden');
      badge.textContent = d.is_admin ? '管理员' : '受邀成员';
      badge.className = 'badge ' + (d.is_admin ? 'badge-ok' : 'badge-muted');
      if (!d.is_admin && d.temp_usage) {
        document.getElementById('meSubtitle').textContent =
          `${d.display_name || d.username} · 临时邮箱 ${d.temp_usage.active_count} / ${d.temp_usage.quota}`;
      }
      setKey(d.api_key || d.api_key_masked || '', Boolean(d.api_key));
      applyPolicyToForm(d.agent_policy, d.admin_cap, Boolean(d.is_admin));

      if (d.is_admin) {
        document.getElementById('tabAdminUsers').classList.remove('hidden');
        document.getElementById('tabAdminMailboxes').classList.remove('hidden');
        document.getElementById('histOwnerCol').classList.remove('hidden');
        document.getElementById('histActionCol').classList.remove('hidden');
        document.getElementById('historyTitle').textContent = '全局历史临时邮箱';
        document.getElementById('historyDesc').textContent = '查看所有成员已过期或删除的邮箱记录，可一键重建为持久邮箱或临时邮箱。';
      }
    }

    async function loadHistory() {
      if (!meData) return;
      const q = document.getElementById('historySearch').value.trim();
      const url = meData.is_admin
        ? `/api/admin/mailbox-history${q ? '?q=' + encodeURIComponent(q) : ''}`
        : `/api/mailbox-history${q ? '?q=' + encodeURIComponent(q) : ''}`;
      const res = await fetch(url, { headers: CSRF_HDR });
      const tbody = document.getElementById('historyTbody');
      clearEl(tbody);
      if (!res.ok) {
        const tr = el('tr');
        tr.appendChild(el('td', { colspan: meData.is_admin ? 6 : 4, className: 'empty' }, '加载失败'));
        tbody.appendChild(tr);
        return;
      }
      const d = await res.json();
      const items = d.items || [];
      if (!items.length) {
        const tr = el('tr');
        tr.appendChild(el('td', { colspan: meData.is_admin ? 6 : 4, className: 'empty' }, '暂无历史临时邮箱记录'));
        tbody.appendChild(tr);
        return;
      }
      for (const item of items) {
        const tr = el('tr');
        const tdAddr = el('td');
        tdAddr.appendChild(el('div', { className: 'mono' }, item.address));
        if (item.restored_at) {
          tdAddr.appendChild(el('span', { className: 'badge badge-ok' }, '已重建'));
        }
        tr.appendChild(tdAddr);
        tr.appendChild(el('td', null, item.name || '-'));
        if (meData.is_admin) {
          tr.appendChild(el('td', null, item.username_snapshot || '-'));
        }
        tr.appendChild(el('td', null, fmtTime(item.ended_at)));
        tr.appendChild(el('td', null, reasonText(item.end_reason)));
        if (meData.is_admin) {
          const tdAct = el('td');
          const box = el('div', { className: 'actions' });
          box.appendChild(el('button', {
            type: 'button',
            className: 'btn-outline btn-sm',
            onClick: () => restoreHistory(item.id, item.address, false)
          }, '重建为持久'));
          box.appendChild(el('button', {
            type: 'button',
            className: 'btn-outline btn-sm',
            onClick: () => restoreHistory(item.id, item.address, true)
          }, '重建为临时'));
          tdAct.appendChild(box);
          tr.appendChild(tdAct);
        }
        tbody.appendChild(tr);
      }
    }

    async function restoreHistory(id, address, asTemp) {
      const label = asTemp ? '临时邮箱' : '持久邮箱';
      if (!confirm(`确定将 ${address} 重新开通为${label}吗？`)) return;
      const msg = document.getElementById('historyMsg');
      const res = await fetch(`/api/admin/mailbox-history/${id}/restore`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({ as_temp: asTemp })
      });
      const d = await res.json();
      if (!res.ok) { flash(msg, formatErr(d.detail, '重建失败'), false); return; }
      flash(msg, `已成功重建 ${d.address}（${label}）`, true);
      loadHistory();
      loadAdminOverview();
    }

    async function loadAdminOverview() {
      if (!meData || !meData.is_admin) return;
      const res = await fetch('/api/admin/overview', { headers: CSRF_HDR });
      if (!res.ok) return;
      const d = await res.json();
      adminDomains = d.local_domains || [];
      document.getElementById('stUsers').textContent = d.stats.users;
      document.getElementById('stDomains').textContent = d.stats.local_domains;
      document.getElementById('stTemp').textContent = d.stats.active_temp_mailboxes;
      document.getElementById('stHist').textContent = d.stats.history_records;

      const domSel = document.getElementById('ambDomain');
      clearEl(domSel);
      for (const dom of adminDomains) {
        domSel.appendChild(el('option', { value: dom.id }, `@${dom.name}`));
      }
    }

    async function loadAdminUsers() {
      if (!meData || !meData.is_admin) return;
      const res = await fetch('/api/admin/users', { headers: CSRF_HDR });
      if (!res.ok) return;
      const d = await res.json();
      adminUsers = d.items || [];

      const ownerSel = document.getElementById('ambOwner');
      const filterSel = document.getElementById('mbFilterOwner');
      const prevFilter = filterSel.value;
      clearEl(ownerSel);
      clearEl(filterSel);
      filterSel.appendChild(el('option', { value: '' }, '全部成员'));
      for (const u of adminUsers) {
        ownerSel.appendChild(el('option', { value: u.id }, `${u.display_name || u.username} (${u.username})`));
        filterSel.appendChild(el('option', { value: u.id }, `${u.display_name || u.username} (${u.username})`));
      }
      filterSel.value = prevFilter;

      const tbody = document.getElementById('usersTbody');
      clearEl(tbody);
      for (const u of adminUsers) {
        const tr = el('tr');
        const tdU = el('td');
        tdU.appendChild(el('div', { style: 'font-weight:600;' }, u.display_name || u.username));
        tdU.appendChild(el('div', { className: 'mono', style: 'color:#a1a1aa;' }, `@${u.username}` + (u.is_admin ? ' · 管理员' : '')));
        tr.appendChild(tdU);

        const tdS = el('td');
        tdS.appendChild(el('span', { className: 'badge ' + (u.is_active ? 'badge-ok' : 'badge-warn') }, u.is_active ? '正常' : '已禁用'));
        tr.appendChild(tdS);

        const c = u.mailbox_counts || {};
        tr.appendChild(el('td', { style: 'font-variant-numeric:tabular-nums;' }, `${c.permanent || 0} / ${c.temp || 0} / ${c.external || 0}`));

        const tdG = el('td');
        if (u.is_admin) {
          tdG.appendChild(el('span', { className: 'badge badge-muted' }, '全部域名'));
        } else if ((u.temp_grants || []).length) {
          const gWrap = el('div', { className: 'actions' });
          for (const g of u.temp_grants) {
            const modeTxt = g.prefix_mode === 'namespaced_custom' ? '自定义' : '随机';
            gWrap.appendChild(el('span', { className: 'badge' }, `${g.domain_name} (${modeTxt})`));
          }
          tdG.appendChild(gWrap);
        } else {
          tdG.textContent = '未授权';
        }
        tr.appendChild(tdG);

        const tdP = el('td');
        const pWrap = el('div', { className: 'actions' });
        const cap = u.admin_cap || {};
        pWrap.appendChild(el('span', { className: 'badge ' + (u.is_admin || cap.can_send ? 'badge-ok' : 'badge-muted') }, u.is_admin || cap.can_send ? '可发信' : '禁发信'));
        pWrap.appendChild(el('span', { className: 'badge ' + (u.is_admin || cap.can_add_external ? 'badge-ok' : 'badge-muted') }, u.is_admin || cap.can_add_external ? '外部邮箱' : '禁外部'));
        tdP.appendChild(pWrap);
        tr.appendChild(tdP);

        const tdA = el('td');
        const aWrap = el('div', { className: 'actions' });
        aWrap.appendChild(el('button', { type: 'button', className: 'btn-outline btn-sm', onClick: () => openUserModal(u) }, '编辑'));
        if (u.id !== meData.id) {
          aWrap.appendChild(el('button', { type: 'button', className: 'btn-outline btn-sm', onClick: () => resetUserPassword(u) }, '重置密码'));
          aWrap.appendChild(el('button', {
            type: 'button',
            className: 'btn-outline btn-sm ' + (u.is_active ? 'btn-danger-outline' : ''),
            onClick: () => toggleUserActive(u)
          }, u.is_active ? '禁用' : '启用'));
        }
        tdA.appendChild(aWrap);
        tr.appendChild(tdA);
        tbody.appendChild(tr);
      }
    }

    function openUserModal(user) {
      document.getElementById('umMsg').style.display = 'none';
      const isEdit = Boolean(user);
      document.getElementById('userModalTitle').textContent = isEdit ? `编辑成员：${user.username}` : '新建成员';
      document.getElementById('umId').value = isEdit ? user.id : '';
      const uInp = document.getElementById('umUsername');
      uInp.value = isEdit ? user.username : '';
      uInp.disabled = isEdit;
      document.getElementById('umDisplayName').value = isEdit ? (user.display_name || '') : '';
      document.getElementById('umPassword').value = '';
      document.getElementById('umPasswordRow').style.display = isEdit ? 'none' : 'grid';
      document.getElementById('umRole').value = isEdit ? (user.role || 'member') : 'member';

      const cap = (isEdit && user.admin_cap) ? user.admin_cap : {};
      document.getElementById('umCanSend').checked = isEdit ? cap.can_send !== false : true;
      document.getElementById('umCanExt').checked = isEdit ? cap.can_add_external !== false : true;
      document.getElementById('umAllowTemp').checked = isEdit ? cap.allow_temp_provision !== false : true;
      document.getElementById('umAllowAgentSend').checked = Boolean(cap.allow_agent_send);
      document.getElementById('umQuota').value = cap.temp_quota ?? 20;
      document.getElementById('umRate').value = cap.temp_rate_per_hour ?? 10;
      document.getElementById('umDefaultTtl').value = cap.default_temp_ttl_hours ?? 168;
      document.getElementById('umMaxTtl').value = cap.max_temp_ttl_hours ?? 720;

      const grantMap = {};
      if (isEdit && Array.isArray(user.temp_grants)) {
        for (const g of user.temp_grants) grantMap[g.domain_id] = g;
      }
      const gList = document.getElementById('umGrantsList');
      clearEl(gList);
      for (const dom of adminDomains) {
        const g = grantMap[dom.id];
        const row = el('div', { className: 'grant-row', 'data-domain-id': dom.id });
        const lbl = el('label', { className: 'grant-check' });
        lbl.appendChild(el('input', { type: 'checkbox', className: 'g-enable', checked: Boolean(g && g.allow_temp) }));
        lbl.appendChild(el('span', { className: 'mono' }, `@${dom.name}`));
        row.appendChild(lbl);

        const sel = el('select', { className: 'g-mode' });
        sel.appendChild(el('option', { value: 'random_only', selected: !g || g.prefix_mode === 'random_only' }, '仅随机前缀'));
        sel.appendChild(el('option', { value: 'namespaced_custom', selected: g && g.prefix_mode === 'namespaced_custom' }, '命名空间自定义'));
        row.appendChild(sel);

        row.appendChild(el('input', {
          type: 'text',
          className: 'g-ns',
          placeholder: '命名空间（留空用用户名）',
          value: (g && g.namespace) ? g.namespace : ''
        }));
        gList.appendChild(row);
      }
      document.getElementById('userModal').classList.add('open');
    }

    function closeUserModal() { document.getElementById('userModal').classList.remove('open'); }

    async function resetUserPassword(u) {
      if (!confirm(`确定重置 ${u.username} 的登录密码吗？其所有旧会话将立即失效。`)) return;
      const res = await fetch(`/api/admin/users/${u.id}/reset-password`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({})
      });
      const d = await res.json();
      if (!res.ok) { flash(document.getElementById('usersMsg'), formatErr(d.detail, '重置失败'), false); return; }
      const banner = document.getElementById('adminSecretBanner');
      banner.style.display = 'block';
      banner.textContent = `已重置 ${u.username} 的密码（仅显示一次）：${d.new_password}`;
    }

    async function toggleUserActive(u) {
      const nextState = !u.is_active;
      const action = nextState ? '启用' : '禁用';
      if (!confirm(`确定${action}成员 ${u.username} 吗？`)) return;
      const res = await fetch(`/api/admin/users/${u.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({ is_active: nextState })
      });
      const d = await res.json();
      if (!res.ok) { flash(document.getElementById('usersMsg'), formatErr(d.detail, '操作失败'), false); return; }
      flash(document.getElementById('usersMsg'), `已${action}成员 ${u.username}`, true);
      loadAdminUsers();
    }

    async function loadAdminMailboxes() {
      if (!meData || !meData.is_admin) return;
      const oid = document.getElementById('mbFilterOwner').value;
      const url = `/api/admin/mailboxes${oid ? '?owner_id=' + encodeURIComponent(oid) : ''}`;
      const res = await fetch(url, { headers: CSRF_HDR });
      if (!res.ok) return;
      const d = await res.json();
      const tbody = document.getElementById('adminMbTbody');
      clearEl(tbody);
      const items = d.items || [];
      if (!items.length) {
        const tr = el('tr');
        tr.appendChild(el('td', { colspan: 5, className: 'empty' }, '暂无邮箱'));
        tbody.appendChild(tr);
        return;
      }
      for (const mb of items) {
        const tr = el('tr');
        tr.appendChild(el('td', { className: 'mono' }, mb.address));

        const tdOwner = el('td');
        const sel = el('select', { style: 'height:30px;min-width:130px;' });
        for (const u of adminUsers) {
          sel.appendChild(el('option', { value: u.id, selected: u.id === mb.owner_id }, `${u.username}`));
        }
        sel.addEventListener('change', () => assignMailbox(mb.id, Number(sel.value), mb.address));
        tdOwner.appendChild(sel);
        tr.appendChild(tdOwner);

        const tdType = el('td');
        if (mb.is_external) {
          tdType.appendChild(el('span', { className: 'badge badge-muted' }, '外部'));
        } else if (mb.is_temp) {
          tdType.appendChild(el('span', { className: 'badge badge-amber' }, `临时 · ${fmtTime(mb.expires_at)}`));
        } else {
          tdType.appendChild(el('span', { className: 'badge badge-ok' }, '持久'));
        }
        tr.appendChild(tdType);

        tr.appendChild(el('td', null, mb.name || '-'));

        const tdAct = el('td');
        const aWrap = el('div', { className: 'actions' });
        if (mb.is_temp && !mb.is_external) {
          aWrap.appendChild(el('button', {
            type: 'button',
            className: 'btn-outline btn-sm',
            onClick: () => promoteMailbox(mb.id, mb.address)
          }, '转为持久'));
        }
        tdAct.appendChild(aWrap);
        tr.appendChild(tdAct);
        tbody.appendChild(tr);
      }
    }

    async function assignMailbox(mbId, ownerId, address) {
      const res = await fetch(`/api/admin/mailboxes/${mbId}/assign`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({ owner_id: ownerId })
      });
      const d = await res.json();
      if (!res.ok) { flash(document.getElementById('adminMbMsg'), formatErr(d.detail, '分配失败'), false); loadAdminMailboxes(); return; }
      flash(document.getElementById('adminMbMsg'), `已更新 ${address} 归属`, true);
      loadAdminUsers();
    }

    async function promoteMailbox(mbId, address) {
      if (!confirm(`确定将临时邮箱 ${address} 转为持久邮箱吗？`)) return;
      const res = await fetch(`/api/admin/mailboxes/${mbId}/promote`, {
        method: 'POST',
        headers: CSRF_HDR
      });
      const d = await res.json();
      if (!res.ok) { flash(document.getElementById('adminMbMsg'), formatErr(d.detail, '转正失败'), false); return; }
      flash(document.getElementById('adminMbMsg'), `已将 ${address} 转为持久邮箱`, true);
      loadAdminMailboxes();
      loadAdminUsers();
      loadAdminOverview();
    }

    // Event wiring
    document.getElementById('mainNavTabs').addEventListener('click', (e) => {
      const btn = e.target.closest('.nav-tab');
      if (!btn || !btn.dataset.sec) return;
      document.querySelectorAll('#mainNavTabs .nav-tab').forEach((b) => b.classList.toggle('active', b === btn));
      document.querySelectorAll('.section').forEach((s) => s.classList.toggle('active', s.id === btn.dataset.sec));
      if (btn.dataset.sec === 'sec-history') loadHistory();
      if (btn.dataset.sec === 'sec-admin-users') { loadAdminOverview(); loadAdminUsers(); }
      if (btn.dataset.sec === 'sec-admin-mailboxes') { loadAdminOverview().then(loadAdminUsers).then(loadAdminMailboxes); }
    });

    document.getElementById('mcpTabs').addEventListener('click', (e) => {
      const btn = e.target.closest('.mcp-tab');
      if (!btn || !btn.dataset.tab) return;
      activeMcpTab = btn.dataset.tab;
      renderMcpDrawer();
    });

    document.getElementById('copyMcpBtn').addEventListener('click', async () => {
      await navigator.clipboard.writeText(document.getElementById('mcpSnippet').textContent || '');
      flash(document.getElementById('mcpMsg'), keyRevealed ? '已复制含完整 API Key 的 MCP 配置' : '已复制 MCP 配置模板（请先点击「查看」解锁密钥）', true);
    });

    document.getElementById('logoutBtn').addEventListener('click', async () => {
      await fetch('/api/auth/logout', { method: 'POST', headers: CSRF_HDR });
      window.location.href = '/login';
    });

    document.getElementById('pwForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const msg = document.getElementById('pwMsg');
      const res = await fetch('/api/auth/password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({
          new_username: document.getElementById('accUser').value.trim(),
          current_password: document.getElementById('curPw').value,
          new_password: document.getElementById('newPw').value
        })
      });
      const d = await res.json();
      if (!res.ok) { flash(msg, formatErr(d.detail, '修改失败'), false); return; }
      document.getElementById('curPw').value = '';
      document.getElementById('newPw').value = '';
      flash(msg, '密码已更新，其他设备旧会话已强制失效', true);
    });

    document.getElementById('copyKeyBtn').addEventListener('click', async () => {
      if (!keyRevealed) { flash(document.getElementById('keyMsg'), '密钥当前处于脱敏状态，请先点击「查看」验证密码', false); return; }
      await navigator.clipboard.writeText(document.getElementById('apiKeyInput').value);
      flash(document.getElementById('keyMsg'), '已复制 API Key', true);
    });

    document.getElementById('revealKeyBtn').addEventListener('click', async () => {
      const pw = prompt('请输入当前登录密码以查看完整 API Key：');
      if (!pw) return;
      const res = await fetch('/api/auth/reveal-api-key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({ current_password: pw })
      });
      const d = await res.json();
      if (!res.ok) { flash(document.getElementById('keyMsg'), d.detail || '密码验证失败', false); return; }
      setKey(d.api_key, true);
      flash(document.getElementById('keyMsg'), '已解锁完整 API Key', true);
    });

    document.getElementById('rotateKeyBtn').addEventListener('click', async () => {
      if (!confirm('确定重置 API Key 吗？旧密钥将立即失效。')) return;
      const res = await fetch('/api/auth/rotate-api-key', { method: 'POST', headers: CSRF_HDR });
      const d = await res.json();
      if (res.ok) { setKey(d.api_key, true); flash(document.getElementById('keyMsg'), '已生成新 API Key，旧密钥已作废', true); }
    });

    document.getElementById('policyForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const msg = document.getElementById('policyMsg');
      const rawAddrs = document.getElementById('polAllowedAddresses').value || '';
      const allowedAddresses = Array.from(new Set(rawAddrs.split(/[\\r\\n,;]+/).map((s) => s.trim().toLowerCase()).filter(Boolean)));
      const res = await fetch('/api/user/settings', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({
          settings: {
            agent_policy: {
              allow_triage: document.getElementById('polAllowTriage').checked,
              allow_provision: document.getElementById('polAllowProvision').checked,
              allow_sync: document.getElementById('polAllowSync').checked,
              allow_send: document.getElementById('polAllowSend').checked,
              allowed_addresses: allowedAddresses
            }
          }
        })
      });
      const d = await res.json();
      if (!res.ok) { flash(msg, formatErr(d.detail, '保存策略失败'), false); return; }
      document.getElementById('polAllowedAddresses').value = allowedAddresses.join('\\n');
      flash(msg, 'AI Agent 权限策略已保存', true);
    });

    document.getElementById('refreshHistoryBtn').addEventListener('click', loadHistory);
    document.getElementById('historySearch').addEventListener('keydown', (e) => { if (e.key === 'Enter') loadHistory(); });
    document.getElementById('openCreateUserBtn').addEventListener('click', () => openUserModal(null));
    document.getElementById('closeUserModalBtn').addEventListener('click', closeUserModal);
    document.getElementById('cancelUserModalBtn').addEventListener('click', closeUserModal);
    document.getElementById('refreshMbBtn').addEventListener('click', loadAdminMailboxes);
    document.getElementById('mbFilterOwner').addEventListener('change', loadAdminMailboxes);

    document.getElementById('userModalForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const msg = document.getElementById('umMsg');
      const uid = document.getElementById('umId').value;
      const grants = [];
      document.querySelectorAll('#umGrantsList .grant-row').forEach((row) => {
        if (row.querySelector('.g-enable').checked) {
          grants.push({
            domain_id: Number(row.getAttribute('data-domain-id')),
            allow_temp: true,
            prefix_mode: row.querySelector('.g-mode').value,
            namespace: row.querySelector('.g-ns').value.trim()
          });
        }
      });
      const payload = {
        display_name: document.getElementById('umDisplayName').value.trim(),
        role: document.getElementById('umRole').value,
        admin_cap: {
          can_send: document.getElementById('umCanSend').checked,
          can_add_external: document.getElementById('umCanExt').checked,
          allow_temp_provision: document.getElementById('umAllowTemp').checked,
          allow_agent_send: document.getElementById('umAllowAgentSend').checked,
          temp_quota: Number(document.getElementById('umQuota').value || 20),
          temp_rate_per_hour: Number(document.getElementById('umRate').value || 10),
          default_temp_ttl_hours: Number(document.getElementById('umDefaultTtl').value || 168),
          max_temp_ttl_hours: Number(document.getElementById('umMaxTtl').value || 720)
        },
        temp_grants: grants
      };
      let res;
      if (uid) {
        res = await fetch(`/api/admin/users/${uid}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
          body: JSON.stringify(payload)
        });
      } else {
        payload.username = document.getElementById('umUsername').value.trim();
        const pw = document.getElementById('umPassword').value.trim();
        if (pw) payload.password = pw;
        res = await fetch('/api/admin/users', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
          body: JSON.stringify(payload)
        });
      }
      const d = await res.json();
      if (!res.ok) { flash(msg, formatErr(d.detail, '保存失败'), false); return; }
      closeUserModal();
      if (!uid && d.initial_password) {
        const banner = document.getElementById('adminSecretBanner');
        banner.style.display = 'block';
        banner.textContent = `已创建成员 ${d.user.username}，初始密码（仅显示一次）：${d.initial_password}`;
      }
      loadAdminOverview();
      loadAdminUsers();
    });

    document.getElementById('adminCreateMbForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const msg = document.getElementById('ambMsg');
      const res = await fetch('/api/admin/mailboxes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...CSRF_HDR },
        body: JSON.stringify({
          domain_id: Number(document.getElementById('ambDomain').value),
          prefix: document.getElementById('ambPrefix').value.trim(),
          owner_id: Number(document.getElementById('ambOwner').value),
          name: document.getElementById('ambName').value.trim()
        })
      });
      const d = await res.json();
      if (!res.ok) { flash(msg, formatErr(d.detail, '创建失败'), false); return; }
      document.getElementById('ambPrefix').value = '';
      document.getElementById('ambName').value = '';
      flash(msg, `已创建并分配 ${d.address}`, true);
      loadAdminMailboxes();
      loadAdminUsers();
    });

    renderMcpDrawer();
    loadMe().then(() => {
      if (meData && meData.is_admin) { loadAdminOverview(); }
    });
  </script>
</body>
</html>
"""
