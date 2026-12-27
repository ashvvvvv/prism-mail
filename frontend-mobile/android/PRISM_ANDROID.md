# PrismMail Android 原生配置说明

适用工程：`frontend-mobile/android`（Capacitor 9.2.1）
- applicationId：`com.prismmail.client`
- 应用显示名：`PrismMail`（见 `app/src/main/res/values/strings.xml`）
- versionCode 为 `2`，versionName 为 `1.0.1`

## 1. SDK 等级（`variables.gradle`）

| 项 | 值 | 说明 |
| --- | --- | --- |
| minSdkVersion | 26 | Android 8.0（API 26），满足 8.0+ 要求；Capacitor 默认未要求更高，保持该值 |
| compileSdkVersion | 37 | Android SDK Platform 37 |
| targetSdkVersion | 37 | 支持边到边布局 |

## 2. 权限（`app/src/main/AndroidManifest.xml`）

仅保留两项网络相关权限，未申请存储、相机、定位、通讯录等无关敏感权限：

- `android.permission.INTERNET`
- `android.permission.ACCESS_NETWORK_STATE`（`@capacitor/network` 插件 manifest 也会合并该权限，此处显式声明以便审计）

## 3. 账号 / Cookie 数据保护

### 自动备份关闭
- `android:allowBackup="false"`
- `android:fullBackupContent="false"`

关闭后，WebView Cookie、登录态及 Preferences 数据不会随系统自动备份迁移到其他设备，避免会话被恢复到非可信环境。

### Release 不可调试
`app/build.gradle` 的 `release` buildType 显式配置：

- `debuggable false`
- `jniDebuggable false`

WebView 远程调试由 `capacitor.config.ts` 的 `android.webContentsDebuggingEnabled: 'none'` 控制（该配置未改动）。

### Cookie 落盘
`MainActivity` 在 `onPause()` / `onStop()` 调用 `CookieManager.getInstance().flush()`，把 WebView Cookie 持久化到磁盘，避免进程被系统回收后登录会话丢失。未注册任何 JavaScript 接口（`addJavascriptInterface`）。

## 4. 明文流量与 TLS 校验（Network Security Config）

按构建变体分别提供配置，Manifest 统一引用 `@xml/network_security_config`：

- Release：`app/src/release/res/xml/network_security_config.xml`
- Debug：`app/src/debug/res/xml/network_security_config.xml`

### Release
- `cleartextTrafficPermitted="false"`：默认禁止明文 HTTP。
- 信任锚点仅包含系统 CA 库（`system`），**不信任用户手动安装的 CA**。
- 未声明 `<debug-overrides>`，TLS 证书校验全程不放松；自签证书不会被接受。

### Debug
- 明文 HTTP 仅允许 `localhost`、`127.0.0.1` 和模拟器宿主机 `10.0.2.2`。其他地址（包括局域网）需使用 HTTPS。真机调试可通过 `adb reverse tcp:8000 tcp:8000` 将设备本地端口映射到开发机。
- 信任锚点仅包含系统 CA 库，不信任用户手动安装的 CA。
- 调试场景同样**不放松证书校验**：自签证书仍不被信任。

### 混合内容
`capacitor.config.ts` 中 `allowMixedContent: false`，未改动。

## 5. 边到边显示

`MainActivity.onCreate()` 调用 `androidx.activity.EdgeToEdge.enable(this)`，适配 边到边布局；内容内边距由 AndroidX insets 分派给 WebView 层级。状态栏行为由 StatusBar 插件配置（`overlaysWebView: false`）控制。

## 6. FileProvider 文件分享

Manifest 保留 Capacitor 默认 provider（authority：`${applicationId}.fileprovider`，`exported="false"`，`grantUriPermissions="true"`），未覆盖插件默认 provider 声明。

`app/src/main/res/xml/file_paths.xml` 在原有 `external-path`、`cache-path` 基础上补齐：

- `files-path`（应用内部文件目录）
- `external-files-path`（外部应用专属文件目录）
- `external-cache-path`（外部缓存目录）

供 `@capacitor/share` 等插件通过 `FileProvider.getUriForFile` 暴露待分享文件。

## 7. Release 签名（环境变量注入，密钥不入库）

`app/build.gradle` 读取以下环境变量；全部就绪且 keystore 文件存在时才启用 release 签名，否则 `assembleRelease` 仍可构建**未签名 APK**：

| 环境变量 | 用途 |
| --- | --- |
| `PRISM_ANDROID_KEYSTORE` | keystore 文件路径（建议绝对路径） |
| `PRISM_ANDROID_KEY_ALIAS` | 密钥别名 |
| `PRISM_ANDROID_KEYSTORE_PASSWORD` | keystore 密码 |
| `PRISM_ANDROID_KEY_PASSWORD` | 密钥密码 |

- 仓库内不存放任何密钥、keystore 或密码；`android/.gitignore` 已忽略 `*.jks`、`*.keystore`。
- 未配置签名变量时，产物为未签名 release APK，需在发布前用正式 keystore 重新签名。
- 构建前请先配置 `JAVA_HOME` 与 `ANDROID_HOME`（或 `ANDROID_SDK_ROOT`）。

## 8. 安装验证

在 `frontend-mobile` 运行 `npm run android:sync` 后进入 `android` 目录。使用专用模拟器运行 `./gradlew connectedDebugAndroidTest`。测试检查包名、启动 Activity、网页入口和首屏主题脚本，不需要登录邮箱。

## 9. 风险与限制

- `cap sync` 后才会生成 `android/app/capacitor.build.gradle`、`android/capacitor.settings.gradle` 及 `assets/public` 等产物；首次构建前需先完成 `cap sync`。
- Debug 仅对上述本地地址允许 HTTP。Release 全程要求 HTTPS。
- Release 未配置签名时产物为未签名 APK，不能直接上架；正式发布前需注入签名变量并验证 v2/v3 签名。
