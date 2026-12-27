import type { CapacitorConfig } from '@capacitor/cli'

const config: CapacitorConfig = {
  appId: 'com.prismmail.client',
  appName: 'PrismMail',
  webDir: 'dist',
  bundledWebRuntime: false,
  android: {
    allowMixedContent: false,
    captureInput: true,
    webContentsDebuggingEnabled: 'none'
  },
  plugins: {
    CapacitorCookies: {
      enabled: true
    },
    CapacitorHttp: {
      enabled: true
    },
    SplashScreen: {
      launchAutoHide: false,
      backgroundColor: '#11110f',
      androidSplashResourceName: 'ic_launcher_foreground',
      androidScaleType: 'CENTER',
      showSpinner: false
    },
    StatusBar: {
      overlaysWebView: false,
      style: 'DARK'
    }
  }
}

export default config
