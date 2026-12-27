package com.prismmail.client;

import android.app.Activity;
import android.graphics.Color;
import android.view.View;
import android.view.Window;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "PrismSystemBars")
public class PrismSystemBarsPlugin extends Plugin {

    @PluginMethod
    public void setAppearance(PluginCall call) {
        final String bgHex = call.getString("backgroundColor", "#0e0e11");
        final boolean isLight = Boolean.TRUE.equals(call.getBoolean("isLight", false));
        final Activity activity = getActivity();
        if (activity == null) {
            call.resolve();
            return;
        }
        final int parsedColor;
        try {
            parsedColor = Color.parseColor(bgHex);
        } catch (IllegalArgumentException ignored) {
            call.reject("Invalid backgroundColor");
            return;
        }
        activity.runOnUiThread(() -> {
            applyToActivity(activity, parsedColor, isLight);
            call.resolve();
        });
    }

    static void applyToActivity(Activity activity, int backgroundColor, boolean isLight) {
        Window window = activity.getWindow();
        if (window == null) {
            return;
        }
        View decor = window.getDecorView();
        decor.setBackgroundColor(backgroundColor);
        View content = activity.findViewById(android.R.id.content);
        if (content != null) {
            content.setBackgroundColor(backgroundColor);
        }
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);
        WindowInsetsControllerCompat controller = WindowCompat.getInsetsController(window, decor);
        if (controller != null) {
            controller.setAppearanceLightStatusBars(isLight);
            controller.setAppearanceLightNavigationBars(isLight);
        }
    }
}
