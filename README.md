<div align="center">

<img src="./frontend-editorial/public/favicon.svg" width="72" height="72" alt="PrismMail Logo" />

# PrismMail · 棱镜邮局

**专为个人多域名资产与 AI Agent 打造的自建邮局工作台 & 邮件自动化中枢**  
*Self-Hosted Multi-Domain Mail Workstation & AI-Agent-Native Email Hub*

[![Backend Tests](https://github.com/ashvvvvv/prism-mail/actions/workflows/backend-tests.yml/badge.svg)](https://github.com/ashvvvvv/prism-mail/actions/workflows/backend-tests.yml)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-009688?logo=fastapi&logoColor=white)
![Vue 3](https://img.shields.io/badge/Vue-3.5-4FC08D?logo=vuedotjs&logoColor=white)
![Memory ~60MB](https://img.shields.io/badge/Memory-~60MB-C84B31)

[为什么做 PrismMail](#-为什么做-prismmail) · [核心亮点](#-核心亮点) · [三套设计语言](#-三套原生界面主题) · [AI Agent 接口](#-30-秒接入-ai-agent) · [安全与可靠性](#-安全与工程细节) · [快速部署](#-快速开始) · [Agent API 手册](./AGENT_API.md)

</div>

---

## 💡 为什么做 PrismMail？

如果你手里有几个自己的域名，或者正在折腾 AI Agent 与自动化工作流，大概率遇到过这三个痛点：

1. **传统自建邮局要么太重，要么太丑**：Mailcow 等全套容器动辄吃掉 3～4 GB 内存，小配置 VPS 根本跑不动；而轻量 Webmail（Roundcube 等）界面还停留在十年前。
2. **自建域名邮箱与主力邮箱割裂**：自有域名用来做产品发信、独立站客服、服务注册隔离，同时日常又离不开 Gmail、QQ 邮箱、163、iCloud，每天在五六个标签页之间来回切换。
3. **AI Agent 缺少顺手的「邮件感官」**：想让 Agent 自动注册服务、提取短信/邮件验证码、点击 Magic Link 激活链接、解析 PDF 账单附件或代发通知，自己手写 IMAP 轮询、处理 MIME 编码与 HTML 垃圾噪音极其痛苦。

**PrismMail（棱镜邮局）** 把这三件事合二为一：
- 后端单进程内存占用仅 **~60 MB**，在小内存云主机上即可驱动 **Postfix + Dovecot 多域名真邮局**；
- 原生桥接 **Gmail / QQ / 163 / 126 / iCloud / 企业 IMAP+SMTP**，所有信箱聚合在同一套多标签矩阵中收发自如；
- 内置专为 **AI Agent、MCP Server 与自动化脚本** 设计的 REST API——一行请求直接拿到最新验证码、可信激活链接、清洗后的纯文本正文与 PDF 附件内容。

---

## ✨ 核心亮点

### 1. 多域名自建邮局 + 外部邮箱无缝桥接
- **多域名资产管理**：支持绑定任意数量的自定义域名，自动生成 `MX`、`SPF`、`DKIM`、`DMARC` 标准解析记录卡片，一键复制配好 DNS。
- **秒级事务化开箱**：Web 界面或 API 一键创建新邮箱（如 `billing@yourdomain.com`、`bot-01@yourdomain.com`），底层事务化联动 `SQLite + /var/vmail + Postfix + Dovecot`，异常自动回滚、删箱自动归档防复活。
- **主流外部邮箱直连**：内置 Gmail、QQ 邮箱、网易 163/126/yeah、iCloud 与自定义 IMAP/SMTP 预设；支持直接使用外部邮箱地址在工作台或 API 中回信、发信。
- **双通道智能 IMAP 同步**：独创 **「最新邮件实时优先 + 历史游标后台回填」** 机制——即使首次接入存有数千封历史邮件的 Gmail 老号，刚收到的最新验证码也会第一时间入库，绝不被历史积压阻塞，同时后台游标保证历史信件一封不落。

### 2. AI Agent First 原生自动化中枢
- **一步提取验证码与 Magic Link**（`GET /api/agent/code`）：同时识别 **4～8 位动态验证码** 与 **OAuth / Magic Link 登录确认链接**，自动跳过无验证语义的营销邮件与新闻周刊。
- **真实收信时间窗防干扰**：基于服务端真实收信时间（Maildir `mtime` / IMAP `INTERNALDATE`）执行默认 30 分钟有效窗过滤，并自动钳制伪造的未来 `Date` 邮件头，彻底杜绝过期验证码误匹配或发件方时钟偏差漏检。
- **靶向极速轮询**：Agent 指定邮箱轮询时，仅定向扫描目标本地 Maildir 或单路外部 IMAP（带冷却保护），不触发全库全目录扫描，高频轮询依然毫秒级响应。
- **富媒体附件直读**：无需额外解析库，API 直接提取 PDF、TXT、CSV、JSON、HTML 附件中的纯文本供大模型阅读，同时支持 Base64 内联与 RFC5987 流式下载。
- **细粒度 Agent 权限沙盒**：支持配置「只读密钥（禁止发信/改状态）」、「外部同步开关」与「允许访问的邮箱地址白名单」，放心把 API Key 交给外部 Agent。

### 3. 多标签分组矩阵与高效阅读体验
- **超越传统文件夹的多重归属**：同一邮箱可同时挂载多个业务分组标签，支持桌面端**拖拽排序分组**、将邮箱拖拽至任意分组（移动或多组共存）以及 **VIP 重点信箱**标记。
- **收件流一秒提码**：邮件列表自动识别验证码并渲染独立徽章，阅读页顶部提取票根式验证码卡片，一键点击即可复制。
- **全键盘流操作**：全局 `⌘K / Ctrl+K` 唤起命令面板秒切任意邮箱或动作，`J / K` 上下切信，`C` 写信，`R` 快速回复，`/` 聚焦搜索，`⌘,` 打开设置。

---

## 🎨 三套原生界面主题

PrismMail 不是简单的「换个配色」，而是内置了 **三套独立设计的完整前端工作台与同款登录门户**，全部原生支持 **浅色 / 深色 / 跟随系统** 以及 **桌面端可拖拽三栏 + 手机端抽屉单栏自适应**，可在设置页或 `/ui` 随时一键热切换：

| 主题代号 | 路由入口 | 设计风格与适用场景 |
| :--- | :--- | :--- |
| **纸墨 · Editorial** | `/editorial/` | 灵感源自 *Kinfolk*、*Monocle* 与纸质出版物：温润亚麻纸底色（`Paper`）/ 浓缩咖啡深色（`Espresso`）、衬线标题、朱砂印记与票根式验证码栏，适合深度沉浸阅读。 |
| **清透 · Cupertino** | `/apple/` | 致敬 macOS Sequoia 原生邮件体验：高饱和半透毛玻璃侧栏、0.5px 视网膜发丝分割线与圆润交互控件，果粉与桌面端重度用户首选。 |
| **曜石 · Obsidian** | `/v2/` | 现代高对比极简工作台（`Obsidian` 暗黑 / `Porcelain` 白瓷），紧凑信息密度与悬浮式画布，专为开发者与多屏监控场景打造。 |

---

## 🏗️ 系统架构

```mermaid
flowchart LR
    subgraph Inbound["邮件收发源"]
        SMTP_IN["自有域名收发<br/>Postfix + Dovecot Maildir"]
        EXT_IMAP["第三方外部邮箱<br/>Gmail / QQ / 163 / iCloud"]
    end

    subgraph Core["PrismMail 核心引擎 (FastAPI · ~60MB RAM)"]
        SYNC["靶向 Maildir 扫描 &<br/>双优先级 IMAP 同步器"]
        DB[("SQLite WAL 数据库<br/>Fernet 凭据加密存储")]
        AUTH["PBKDF2 会话门户 &<br/>Agent 权限策略沙盒"]
    end

    subgraph Clients["多端工作台与智能体接入"]
        UI["三套自适应 Web 工作台<br/>纸墨 · 清透 · 曜石"]
        AGENT["AI Agent / MCP / 自动化脚本<br/>Bearer API_KEY"]
    end

    SMTP_IN <--> SYNC
    EXT_IMAP <--> SYNC
    SYNC <--> DB
    DB <--> AUTH
    AUTH <--> UI
    AUTH <--> AGENT
```

---

## 🤖 30 秒接入 AI Agent

登录工作台后在 **「设置 → API 密钥」** 中复制 `pm_live_...` 密钥，即可让任何 Agent 或脚本接管邮件收发（完整规范见 [AGENT_API.md](./AGENT_API.md)，也可访问运行实例的 `/docs` 或 `GET /api/agent/spec`）：

### 1. 一键获取最新验证码或 Magic Link 登录链接

```bash
curl -s -H "Authorization: Bearer pm_live_xxx" \
  "https://mail.yourdomain.com/api/agent/code?address=verify@yourdomain.com&within_minutes=15"
```

```json
{
  "found": true,
  "verification_code": "845926",
  "verification_codes": ["845926"],
  "links": ["https://auth.service.example/magic/verify?token=..."],
  "mail": {
    "id": 128,
    "mailbox_address": "verify@yourdomain.com",
    "sender": "Auth <noreply@service.example>",
    "subject": "Your verification code is 845926",
    "body_text": "Use code 845926 to sign in..."
  }
}
```

### 2. 为 Agent 动态开通专属接码 / 业务邮箱

```bash
curl -s -X POST "https://mail.yourdomain.com/api/agent/mailboxes" \
  -H "Authorization: Bearer pm_live_xxx" \
  -H "Content-Type: application/json" \
  -d '{"address": "agent-01@yourdomain.com", "name": "自动注册节点 01", "role": "bot"}'
```

### 3. 提取邮件 PDF 附件纯文本 / 自动发信回信

```bash
# 直接提取邮件内 PDF / CSV / TXT 附件文本供 LLM 分析
curl -s -H "Authorization: Bearer pm_live_xxx" \
  "https://mail.yourdomain.com/api/agent/mails/128/attachments?extract_text=true"

# 使用自有域名邮箱或已绑定的 Gmail 发信（支持携带 Base64 附件）
curl -s -X POST "https://mail.yourdomain.com/api/agent/send" \
  -H "Authorization: Bearer pm_live_xxx" \
  -H "Content-Type: application/json" \
  -d '{
    "from_address": "agent-01@yourdomain.com",
    "to": "notify@example.org",
    "subject": "日报已生成",
    "text": "今日自动化任务已全部完成。"
  }'
```

---

## 🛡️ 安全与工程细节

公开部署在公网的邮局必须经得起安全审视，PrismMail 默认启用全链路安全防护：

- **零明文敏感凭据**：管理员口令采用 `PBKDF2-HMAC-SHA256`（310,000 轮哈希 + 常量时间防时序比对）；外部邮箱 IMAP/SMTP 授权码全程通过 `Fernet (AES-128-CBC + HMAC-SHA256)` 落盘加密，接口绝不回显明文密码。
- **严格的会话吊销与防爆破**：Web 端采用 `HttpOnly + SameSite=Lax` 签名 Cookie，配合独立 WAL SQLite 吊销表（点击退出登录立即作废服务端会话，重启进程不失效）；所有会话态写操作强制校验 `X-Requested-With: PrismMail` 防御 CSRF，登录与敏感接口内置滑动窗口速率限制。
- **反 SSRF 与邮件内容净化**：外部邮箱连接前严格校验目标域名公网解析 IP 并直连已验证地址（拦截私网、回环、云元数据地址与 DNS Rebinding 攻击）；前端渲染第三方 HTML 邮件前剥离恶意脚本与事件注入。
- **幂等并发与无损数据迁移**：SQLite 默认开启 `WAL` 高并发模式与复合唯一索引 `uq_mails_mailbox_maildir_key`，多进程/多协程并发同步绝不重复导信；内置 36 项自动化安全与回归测试（每次提交由 GitHub Actions 自动验证）。

---

## 🚀 快速开始

### 方式一：本地快速体验（免装 Postfix，支持 Windows / macOS / Linux）

无需配置底层邮件服务器，2 分钟即可在本地跑起完整三套 UI，并直接接入 Gmail / QQ / 163 外部邮箱进行收发测试：

```bash
# 1. 克隆仓库
git clone https://github.com/ashvvvvv/prism-mail.git
cd prism-mail

# 2. 构建三套前端静态产物（Node.js 18+）
for ui in frontend-editorial frontend-apple frontend-v2; do
  npm --prefix "$ui" install
  npm --prefix "$ui" run build
done

# 3. 安装后端依赖并启动（Python 3.10+）
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 设置初始管理员密码并开启本地免 Maildir 模式
export PRISM_INIT_PASSWORD="ChangeMe#2026"
export PRISM_DEV_ALLOW_NO_VMAIL="1"
export PRISM_DEV_ALLOW_LOCAL_SAVE="1"
uvicorn main:app --host 127.0.0.1 --port 8000
```

浏览器打开 `http://127.0.0.1:8000`，使用账号 `admin` 与刚才设置的密码登录即可体验（若未设置 `PRISM_INIT_PASSWORD`，首次启动会自动生成随机强密码并保存在 `backend/.initial_admin_credentials` 文件中）。

### 方式二：Linux 云服务器生产部署（自建多域名邮局）

在已配置 **Postfix + Dovecot**（虚拟邮箱目录默认 `/var/vmail/<domain>/<prefix>/Maildir`）的 Ubuntu / Debian 服务器上：

1. 将项目部署至 `/opt/prism-mail`，按上方步骤完成前端构建与 `backend/.venv` 安装。
2. 配置 `systemd` 守护进程（如 `/etc/systemd/system/prism-mail.service`）运行 `uvicorn main:app --host 127.0.0.1 --port 8000`。
3. 使用 Caddy 或 Nginx 反向代理 `https://mail.yourdomain.com -> 127.0.0.1:8000`（自动签发 HTTPS 证书）。
4. 登录后台添加你的域名，按弹窗提示将 `MX / SPF / DKIM / DMARC` 解析填入 DNS 服务商（如 Cloudflare），即可拥有无限别名与多域名自建邮局。

### 常用环境变量说明

| 环境变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `PRISM_INIT_PASSWORD` | 自动随机生成 | 首次初始化 `admin` 账户的登录密码（仅首次建库生效） |
| `PRISM_DATA_DIR` | `backend/` | SQLite 数据库、加密主密钥 `.master_key` 与会话吊销库存放目录 |
| `PRISM_MASTER_KEY` | 自动生成并持久化 | 用于加密外部邮箱授权码的主密钥材料 |
| `PRISM_VMAIL_DIR` | `/var/vmail` | 本地虚拟邮箱 Maildir 根目录 |
| `PRISM_POSTFIX_VMAILBOX` | `/etc/postfix/vmailbox` | Postfix 虚拟邮箱映射表路径 |
| `PRISM_DOVECOT_USERS` | `/etc/dovecot/users` | Dovecot 用户路由表路径 |
| `PRISM_TRUSTED_PROXIES` | `127.0.0.1,::1` | 受信任反向代理 IP 列表（用于准确识别真实客户端 IP 与 HTTPS 状态） |

---

## ⌨️ 全局快捷键速查

| 快捷键 | 功能 | 快捷键 | 功能 |
| :--- | :--- | :--- | :--- |
| `⌘K` / `Ctrl+K` | 全局命令面板（秒切邮箱/主题/动作） | `C` | 撰写新邮件 |
| `J` / `↓` | 下一封邮件 | `R` | 回复当前邮件 |
| `K` / `↑` | 上一封邮件 | `/` | 聚焦搜索框 |
| `⌘,` / `Ctrl+,` | 打开设置面板 | `Esc` | 关闭弹窗或收起侧栏 |

---

## 📂 目录结构

```text
prism-mail/
├── backend/                  # FastAPI 核心后端与安全门户
│   ├── main.py               # 邮件收发、Maildir 靶向扫描、双通道 IMAP/SMTP 引擎与 Agent API
│   ├── auth_portal.py        # PBKDF2 认证、签名会话、WAL 吊销库与账户/主题管理接口
│   ├── login_themes.py       # 与三套工作台视觉一致的原生登录页渲染器
│   ├── ui_showcase.html      # /ui 三套主题交互预览与切换中心
│   ├── database.py           # SQLAlchemy 模型、Fernet 凭据加密与幂等迁移
│   └── tests/                # 36 项安全、并发、同步与 Agent 契约回归测试
├── frontend-editorial/       # 「纸墨」主题前端 (Vue 3 + Pinia + Tailwind + Vite)
├── frontend-apple/           # 「清透」主题前端 (Vue 3 + Pinia + Tailwind + Vite)
├── frontend-v2/              # 「曜石」主题前端 (Vue 3 + Pinia + Tailwind + Vite)
└── AGENT_API.md              # AI Agent / 自动化脚本完整 REST API 手册
```

---

## ⭐ 支持与交流

如果 **PrismMail · 棱镜邮局** 对你的个人域名管理或 AI Agent 自动化工作流有帮助，欢迎点亮右上角的 **Star ⭐** 支持项目持续迭代，也欢迎提交 Issue 与 Pull Request！
