# PrismMail Android 原生配置说明

适用工程：`frontend-mobile/android`（Capacitor 9.2.1）
- applicationId：`com.prismmail.client`
- 应用显示名：`PrismMail`（见 `app/src/main/res/values/strings.xml`）
- versionCode：`1`，versionName：`1.0.0`

## 1. SDK 等级（`variables.gradle`）

| 项 | 值 | 说明 |
| --- | --- | --- |
| minSdkVersion | 26 | Android 8.0（API 26），满足 8.0+ 要求；Capacitor 默认未要求更高，保持该值 |
| compileSdkVersion | 37 | Android 16 |
| targetSdkVersion | 37 | Android 16；边到边（edge-to-edge）行为按 API 35+ 强制规则处理 |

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
- 仅 Debug 构建放行明文 HTTP，便于连接本地或局域网开发服务器；生产 Release 使用独立配置，仍全面禁止明文。
- 信任锚点仅包含系统 CA 库，不信任用户手动安装的 CA。
- 调试场景同样**不放松证书校验**：自签证书仍不被信任。

### 混合内容
`capacitor.config.ts` 中 `allowMixedContent: false`，未改动。

## 5. 边到边显示

`MainActivity.onCreate()` 调用 `androidx.activity.EdgeToEdge.enable(this)`，适配 Android 15/16 的边到边规则；内容内边距由 AndroidX insets 分派给 WebView 层级。状态栏行为由 StatusBar 插件配置（`overlaysWebView: false`）控制。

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
- 环境入口：`source /home/user/.config/android-dev/env.sh`。

## 8. 本次修改 / 新增文件

修改：
- `android/app/src/main/AndroidManifest.xml`（权限、备份关闭、NSC 引用）
- `android/app/build.gradle`（版本号、签名注入、release/debug buildType、targetSdk）
- `android/app/src/main/java/com/prismmail/client/MainActivity.java`（Cookie flush、边到边保留）
- `android/app/src/main/res/xml/file_paths.xml`（补齐可分享目录）
- `android/.gitignore`（忽略 keystore 文件）

新增：
- `android/app/src/release/res/xml/network_security_config.xml`
- `android/app/src/debug/res/xml/network_security_config.xml`
- `android/app/src/main/res/values/colors.xml`（补齐主题引用的颜色资源，消除资源链接缺失风险）
- `android/PRISM_ANDROID.md`（本说明）

未改动：`capacitor.config.ts`、`src/`、`package.json`、lockfile。

## 9. 风险与限制

- 未执行 Gradle 构建（按要求由主代理统一构建）；以上为静态配置审查与 XML/Groovy 静态检查结果。
- `cap sync` 后才会生成 `android/app/capacitor.build.gradle`、`android/capacitor.settings.gradle` 及 `assets/public` 等产物；首次构建前需先完成 `cap sync`。
- Debug 允许明文 HTTP 仅用于开发调试，不应作为正式分发版本；Release 全程要求 HTTPS。
- Release 未配置签名时产物为未签名 APK，不能直接上架；正式发布前需注入签名变量并验证 v2/v3 签名。
- 测试 / androidTest 源码包名仍为模板默认的 `com.getcapacitor.myapp`，不影响 release APK 构建；如需跑仪器测试后续再对齐包名。
