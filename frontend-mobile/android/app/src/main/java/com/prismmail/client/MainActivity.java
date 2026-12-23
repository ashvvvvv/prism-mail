package com.prismmail.client;

import android.os.Bundle;
import android.webkit.CookieManager;
import androidx.activity.EdgeToEdge;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
    }

    @Override
    public void onPause() {
        super.onPause();
        flushCookies();
    }

    @Override
    public void onStop() {
        super.onStop();
        flushCookies();
    }

    /**
     * Persist WebView cookies (login session) to disk before the app goes to
     * the background, so the session is not lost if the process is reclaimed.
     * No JavaScript interface is registered here.
     */
    private void flushCookies() {
        CookieManager.getInstance().flush();
    }
}
