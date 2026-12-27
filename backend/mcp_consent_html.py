"""MCP consent uses only local artwork, plain form controls and escaped text."""

from html import escape

from portal_theme import PortalTheme


_STYLE = """
* { box-sizing: border-box; }
body {
  margin: 0; min-height: 100vh; min-height: 100svh;
  display: grid; place-items: center; background: var(--bg); color: var(--text);
  padding: max(24px, env(safe-area-inset-top)) max(16px, env(safe-area-inset-right))
           max(24px, env(safe-area-inset-bottom)) max(16px, env(safe-area-inset-left));
  font: 14px/1.6 var(--sans); -webkit-font-smoothing: antialiased;
}
main {
  min-width: 0; width: min(100%, 488px); padding: clamp(20px, 5vw, 34px);
  border: 1px solid var(--line); border-radius: var(--radius);
  background: var(--surface); box-shadow: var(--shadow);
}
header { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding-bottom: 20px; border-bottom: 1px solid var(--line); }
header small { font: 12px var(--mono); color: var(--muted); letter-spacing: .04em; }
h1 { font: 650 23px/1.3 var(--display); margin: 22px 0 6px; letter-spacing: -.02em; text-wrap: balance; }
p { margin: 0; color: var(--text-2); overflow-wrap: anywhere; }
bdi, strong { color: var(--text); font-weight: 600; }
.access, .optional { display: flex; gap: 11px; align-items: flex-start; }
.access { margin: 20px 0; }
.access svg { flex: none; color: var(--accent); margin-top: 2px; }
.access strong, .optional strong { display: block; margin-bottom: 3px; }
.optional {
  margin: 0 0 18px; padding: 14px; background: var(--accent-soft); color: var(--text-2);
  border: 1px solid var(--line); border-radius: var(--control); cursor: pointer;
}
.optional input { margin: 2px 0 0; width: 18px; height: 18px; flex: none; accent-color: var(--accent); }
.callback { padding-top: 16px; border-top: 1px solid var(--line); font-size: 13px; }
code { display: block; margin: 7px 0 12px; padding: 10px 12px; overflow-wrap: anywhere; white-space: pre-wrap;
       background: var(--sunken); font: 12.5px/1.55 var(--mono); border-radius: var(--control); }
.note { color: var(--muted); font-size: 13px; }
.actions { margin-top: 22px; display: flex; gap: 12px; }
button {
  min-height: 46px; flex: 1; padding: 10px; background: transparent; color: var(--text);
  font: 550 15px/1.35 var(--sans); cursor: pointer;
  border-radius: var(--control); border: 1px solid var(--line-strong);
}
button[value=allow] { flex: 2; background: var(--btn-bg); color: var(--btn-ink); border-color: transparent; }
button:hover { opacity: .84; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
[data-edition="v2"] body::before {
  content: ""; position: fixed; inset: 0; pointer-events: none;
  background-image: linear-gradient(to right, var(--grid-line) 1px, transparent 1px),
                    linear-gradient(to bottom, var(--grid-line) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: radial-gradient(circle at 50% 45%, black 25%, transparent 80%);
}
[data-edition="v2"] main { position: relative; }
[data-edition="editorial"] main { border-top: 3px solid var(--text); box-shadow: none; }
[data-edition="editorial"] header { border-bottom: 3px double var(--line-strong); }
[data-edition="editorial"] header small { color: var(--accent); }
[data-edition="editorial"] .optional { border-left: 3px solid var(--vermilion); }
[data-edition="apple"] button { border-radius: 999px; }
[data-edition="decode"] main { border-top: 3px solid var(--signal); }
[data-edition="decode"] header small { padding: 4px 8px; color: var(--accent); background: var(--accent-soft); }
@media (max-width: 420px) {
  h1 { margin-top: 16px; font-size: 21px; }
  header { padding-bottom: 16px; }
  .access { margin: 16px 0; }
  .actions { gap: 8px; margin-top: 16px; }
}
"""


def render_consent(theme: PortalTheme, name: str, callback: str, ticket: str,
                   approve_path: str, offer_send: bool) -> str:
    send_option = """
<label class="optional">
  <input type="checkbox" name="send" value="1" autocomplete="off">
  <span><strong>同时允许 Gemini 直接发信</strong>
  勾选后，Gemini 可使用白名单内的邮箱向任意地址发信。请在 Gemini 逐封核对并确认。邮局收到有效请求就会发送，无法验证你是否点击过确认。</span>
</label>""" if offer_send else ""
    return f"""<!doctype html>
<html lang="zh-CN" data-edition="{theme.edition}" data-theme="{theme.mode}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
  <meta name="color-scheme" content="light dark">
  <title>MCP 授权 · PrismMail</title>
  <style>{theme.css}{_STYLE}</style>
</head>
<body><main class="glass">
  <header><span class="wordmark">{theme.wordmark}</span><small>MCP 授权</small></header>
  <h1>{"允许 Gemini 访问邮件吗？" if offer_send else "允许此应用读取邮件吗？"}</h1>
  <p>当前账号 <bdi>@{escape(name)}</bdi>，访问范围受邮箱白名单限制。</p>
  <div class="access">
    <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">
      <rect x="2" y="4" width="20" height="16" rx="3"/><path d="m3 6 9 7 9-7"/>
    </svg>
    <p><strong>默认只读</strong>应用可列出邮箱、搜索和阅读邮件，包括验证码和登录链接。无法修改已有邮件、开通邮箱或触发外部同步。</p>
  </div>
  <form method="post" action="{escape(approve_path)}">
    <input type="hidden" name="ticket" value="{escape(ticket)}">
    {send_option}
    <p class="callback">请核对回调地址，确认这是你发起的连接</p>
    <code dir="ltr">{escape(callback)}</code>
    <p class="note">授权最长 30 天有效，可在「账户设置 → MCP 接入」中提前撤销。</p>
    <div class="actions">
      <button name="decision" value="deny">拒绝</button>
      <button name="decision" value="allow">{"允许所选权限" if offer_send else "允许只读访问"}</button>
    </div>
  </form>
</main></body></html>"""
