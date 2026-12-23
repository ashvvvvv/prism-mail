# PrismMail Android 客户端

基于 Vue 3、Pinia、Capacitor 9.2.1 的 PrismMail 原生 Android 客户端。邮件业务接口复用现有 FastAPI 服务端，无需修改现有数据库或 Web 前端。

## 已实现

- 自建服务器地址配置、登录、30 天/12 小时会话恢复、退出登录和更换服务器。
- 多域名/多邮箱、分组、文件夹、未读筛选、搜索、星标、批量已读与删除。
- 邮件阅读、验证码复制、回复、写信、草稿续写、附件下载与系统分享。
- 外部邮箱同步、临时邮箱、域名与邮箱管理（由服务端账户权限决定）。
- 修改用户名/密码、API Key 二次解锁/复制/轮换。
- 浅色、深色、跟随系统；Android 返回键、应用恢复刷新、离线提示和状态栏联动。
- 邮件 HTTP 外链通过系统浏览器打开，HTML 继续使用 DOMPurify 和 Shadow DOM 隔离。

## 数据与安全边界

- 仅持久化服务器 origin，不保存用户名、密码或 API Key。
- 登录会话由服务端 `HttpOnly` Cookie 和 Android CookieManager 管理；应用退到后台时主动 flush。
- 请求自动携带 `X-Requested-With: PrismMail`，兼容服务端现有 CSRF 校验。
- 仅申请 `INTERNET` 和 `ACCESS_NETWORK_STATE`，禁用 Android 自动备份。
- Release 禁止明文 HTTP，仅信任系统 CA，不信任用户 CA，不绕过 TLS 校验。
- Debug 允许 HTTP 仅供本地/局域网开发；Debug 同样不绕过 HTTPS 证书校验。
- 不请求远程 Google Fonts，应用 HTML/CSS/JS 均打包进 APK。

## 环境

- Node.js 24（Node 18+ 可尝试，但本项目使用 Node 24 验证）
- JDK 21
- Android SDK Platform 37、Build Tools、Platform Tools
- Capacitor CLI 9.2.1（已列入 devDependencies）

本次验证环境入口：

```bash
source /home/user/.config/android-dev/env.sh
```

通用环境可设置 `JAVA_HOME`、`ANDROID_HOME`、`ANDROID_SDK_ROOT`。

## 安装与测试

```bash
cd frontend-mobile
npm ci
npm test
npm run build
```

Vite Web 开发模式默认代理 `127.0.0.1:8000`：

```bash
npm run dev
```

如果 Web 开发模式直接连接另一台服务器，服务端需把开发源加入 `PRISM_CORS_ORIGINS`。Android 原生请求走 Capacitor 原生 HTTP，不依赖浏览器跨域放行。

## Android 构建

```bash
source /home/user/.config/android-dev/env.sh   # 本次验证环境
cd frontend-mobile
npx cap sync android
cd android
./gradlew assembleDebug assembleRelease
```

也可使用 npm 脚本：

```bash
npm run android:debug
npm run android:release
```

产物：

- Debug：`android/app/build/outputs/apk/debug/app-debug.apk`，由 Android 默认调试密钥签名，可直接安装测试。
- Release：`android/app/build/outputs/apk/release/app-release.apk`，未注入签名时为未签名包，不用于直接安装或上架。

## Release 签名

设置以下环境变量后重新执行 `assembleRelease`：

```bash
export PRISM_ANDROID_KEYSTORE=/absolute/path/release.jks
export PRISM_ANDROID_KEY_ALIAS=prism
export PRISM_ANDROID_KEYSTORE_PASSWORD='replace-me'
export PRISM_ANDROID_KEY_PASSWORD='replace-me'
```

四个变量均有效且 keystore 存在时，Gradle 自动启用 Release 签名。不要将 keystore 或密码提交到仓库。正式升级安装必须持续使用同一签名密钥。

更多原生配置见 `android/PRISM_ANDROID.md`。

## 服务器地址要求

- 输入 `mail.example.com` 时默认补为 `https://mail.example.com`。
- 只接受 HTTP/HTTPS 根地址，不接受账号密码、查询串、锚点或子路径。
- 正式 Release 请部署有效公开 CA 或企业系统 CA 签发的 HTTPS 证书；自签证书默认不受信任。
- 局域网 HTTP 仅用于 Debug 测试，登录凭据会明文传输，不应在不可信网络使用。

## 当前范围

- 当前版本为在线客户端，不包含离线邮件数据库；断网时已有界面保留，但新请求需要网络恢复。
- 不包含 FCM 后台新邮件推送；回到应用时会自动刷新邮件和未读数。
- 附件通过系统分享面板交给其他应用打开或保存，客户端自身不申请全盘存储权限。
- Android 8.0（API 26）及以上；应用 ID `com.prismmail.client`，版本 `1.0.0`。
