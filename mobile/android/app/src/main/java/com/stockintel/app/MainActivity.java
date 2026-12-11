package com.stockintel.app;

import android.os.Bundle;
import android.webkit.JavascriptInterface;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.CapConfig;
import org.json.JSONObject;

/**
 * Loads the bundled setup page until the user saves a server address; after that the
 * WebView opens that server directly (same origin, so the site's cookie login just works)
 * and the Capacitor bridge is injected there, so the site can use LocalNotifications.
 */
public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(ServerConfigPlugin.class);
        String url = ServerConfigPlugin.savedUrl(this);
        if (url != null) {
            JSONObject plugins = new JSONObject();
            try {
                plugins.put("LocalNotifications", new JSONObject().put("iconColor", "#22d3ee"));
            } catch (Exception ignored) {
            }
            config = new CapConfig.Builder(this)
                .setServerUrl(url)
                .setErrorPath("error.html")
                .setAllowMixedContent(true)
                .setBackgroundColor("#07090c")
                .setAppendedUserAgentString("StockIntelApp/0.2")
                .setPluginsConfiguration(plugins)
                .create();
        }
        super.onCreate(savedInstanceState);
        if (bridge != null) {
            // The local error page is not served through the Capacitor bridge, so it gets a
            // tiny plain JS interface instead (read the address, retry, or forget it).
            bridge.getWebView().addJavascriptInterface(new NativeShell(), "StockIntelShell");
        }
    }

    private class NativeShell {
        @JavascriptInterface
        public String serverUrl() {
            String url = ServerConfigPlugin.savedUrl(MainActivity.this);
            return url == null ? "" : url;
        }

        @JavascriptInterface
        public void retry() {
            runOnUiThread(MainActivity.this::recreate);
        }

        @JavascriptInterface
        public void changeServer() {
            ServerConfigPlugin.forget(MainActivity.this);
            runOnUiThread(MainActivity.this::recreate);
        }
    }
}
