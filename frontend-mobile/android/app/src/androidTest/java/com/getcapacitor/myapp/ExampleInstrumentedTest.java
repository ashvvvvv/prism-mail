package com.getcapacitor.myapp;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.content.Intent;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import com.prismmail.client.MainActivity;
import java.io.InputStream;
import org.junit.Test;
import org.junit.runner.RunWith;

/** Verify the installed shell and first-paint assets without logging in. */
@RunWith(AndroidJUnit4.class)
public class ExampleInstrumentedTest {

    @Test
    public void launchesPrismMail() {
        Context app = InstrumentationRegistry.getInstrumentation().getTargetContext();
        assertEquals("com.prismmail.client", app.getPackageName());
        Intent launch = app.getPackageManager().getLaunchIntentForPackage(app.getPackageName());
        assertNotNull(launch);
        assertNotNull(launch.getComponent());
        assertEquals(MainActivity.class.getName(), launch.getComponent().getClassName());
    }

    @Test
    public void packagesWebEntryAndThemeBootstrap() throws Exception {
        Context app = InstrumentationRegistry.getInstrumentation().getTargetContext();
        for (String asset : new String[] { "public/index.html", "public/theme-init.js" }) {
            try (InputStream stream = app.getAssets().open(asset)) {
                assertTrue(asset, stream.read() != -1);
            }
        }
    }
}
