# PrismMail MCP Client Setup (<60s)

PrismMail exposes a native, stateless **Streamable HTTP** MCP server directly at:

```text
https://mail.example.com/mcp
```

*(For local development: `http://127.0.0.1:8000/mcp`. Always use the exact `/mcp` path with no trailing slash.)*

## Gemini web and other OAuth clients

Ask your administrator to enable [MCP OAuth](../../../AGENT_API.md#oauth-mcp).
Open **MCP 接入** (`/account#mcp`) to check your mailbox allowlist and copy the OAuth address.
You can also copy the address from **设置 → MCP 接入** on Android. In Gemini's **Connectors → Custom**,
enter only the MCP URL, then review the account and callback on PrismMail's
consent page. The default is read-only. For Gemini direct send, the site and
account must permit it and you must explicitly check the send option when
linking. Existing grants remain read-only. Review the exact sender, recipient,
subject and body in Gemini for every email. The server cannot verify a click
and sends immediately on an authorized call. Revoke OAuth access from `/account#mcp`.

## Prerequisites for API key clients

1. Log in to your PrismMail Web UI and open **MCP 接入** (`/account#mcp`).
2. Review your **AI Agent 权限策略** toggles (`allow_triage`, `allow_provision`, `allow_sync`, `allowed_addresses`).
3. Copy your API key (`pm_live_...`).
4. Send `Authorization: Bearer <API_KEY>`. Session cookies and `X-API-Key` alone are rejected with `401`.

> **Security Note:** Never commit API keys to Git repositories or paste them into chat prompts or `SKILL.md`.

---

## 1. Claude Code

Run one command in your terminal:

```bash
claude mcp add --transport http prism-mail https://mail.example.com/mcp \
  --header "Authorization: Bearer YOUR_PRISM_API_KEY"
```

Verify connection:

```bash
claude mcp list
```

---

## 2. Cursor

Add to `.cursor/mcp.json` (project) or `~/.cursor/mcp.json` (global):

```json
{
  "mcpServers": {
    "prism-mail": {
      "url": "https://mail.example.com/mcp",
      "headers": {
        "Authorization": "Bearer ${env:PRISM_API_KEY}"
      }
    }
  }
}
```

Set `PRISM_API_KEY` in your shell environment, then reload Cursor MCP servers.

---

## 3. Antigravity

Add to `~/.gemini/config/mcp_config.json` (use `serverUrl` + `headers`):

```json
{
  "mcpServers": {
    "prism-mail": {
      "serverUrl": "https://mail.example.com/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_PRISM_API_KEY"
      }
    }
  }
}
```

*(Note: Antigravity does not expand `${ENV}` variables inside `mcp_config.json`; keep `~/.gemini/config/mcp_config.json` user-readable only (`0600`).)*

To install the PrismMail Skill alongside MCP, copy `skills/prism-mail/` into `~/.gemini/config/skills/prism-mail/` or register it in `.agents/skills.json`.

---

## 4. Cherry Studio

1. Open **Settings → MCP Servers → Add Server**.
2. Configure:
   - **Name**: `prism-mail`
   - **Type**: `Streamable HTTP`
   - **URL**: `https://mail.example.com/mcp`
   - **Headers**: `Authorization: Bearer YOUR_PRISM_API_KEY`
3. Click **Save** and toggle the server on.

---

## 5. Dify / n8n

- **Dify** (**Tools → MCP → Add MCP Server**):
  - **Endpoint URL**: `https://mail.example.com/mcp`
  - **Transport**: `Streamable HTTP`
  - **Header**: `Authorization: Bearer YOUR_PRISM_API_KEY`
- **n8n** (**MCP Client Tool** node):
  - **Endpoint**: `https://mail.example.com/mcp`
  - **Transport**: `HTTP Streamable`
  - **Authentication**: `Header Auth` → Header Name `Authorization`, Value `Bearer YOUR_PRISM_API_KEY`

---

## 6. OpenClaw / Hermes

Configure the remote MCP server and install the portable `skills/prism-mail/` folder:

```bash
# OpenClaw MCP configuration (keep PRISM_API_KEY in your local secrets/.env)
openclaw config set mcp.servers.prism-mail.url "https://mail.example.com/mcp"
openclaw config set mcp.servers.prism-mail.headers.Authorization "Bearer \${PRISM_API_KEY}"

# Install the Agent Skill (works across Codex / OpenClaw / Hermes)
npx skills add ashvvvvv/prism-mail --skill prism-mail
```

For Hermes Agent, place `skills/prism-mail/` in your configured skills directory (or run `/skills install` / `/reload-skills`) and register `https://mail.example.com/mcp` with `Authorization: Bearer <API_KEY>` in your MCP server config.

---

## 7. Claude Desktop (via `mcp-remote`)

Claude Desktop's GUI custom connector requires OAuth 2.1, so self-hosted Bearer-token instances connect cleanly through `mcp-remote` in `claude_desktop_config.json`:

- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "prism-mail": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://mail.example.com/mcp",
        "--transport",
        "http-only",
        "--header",
        "Authorization:${PRISM_AUTH}"
      ],
      "env": {
        "PRISM_AUTH": "Bearer YOUR_PRISM_API_KEY"
      }
    }
  }
}
```

> **Windows Tip:** Notice there is **no space** between `Authorization:` and `${PRISM_AUTH}` inside the `--header` argument; `mcp-remote` splits on the first colon, preventing Windows argument-splitting issues.

---

## Smoke Test

Once connected, ask your agent:

> "List my PrismMail mailboxes and show unread counts."

You should see `list_mailboxes` execute and return your `local_domains` and mailbox list.
