package com.stockintel.app;

import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.Toast;
import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.CapConfig;
import org.json.JSONObject;

/**
 * Loads the bundled setup page until the user saves a server address; after that the
 * WebView opens that server directly (same origin, so the site's cookie login just works)
 * and the Capacitor bridge is injected there, so the site can use LocalNotifications.
 */
public class MainActivity extends BridgeActivity {

    /**
     * Page to open once after the next (re)create, e.g. <server>/pair#c=<code>. Static
     * because recreate() builds a new instance; never persisted, so a one-time code is not
     * written to disk.
     */
    static volatile String pendingStartUrl;

    private AlertDialog pairDialog;

    private String userAgentVersion() {
        try {
            String v = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
            return v == null ? "0.3" : v;
        } catch (Exception e) {
            return "0.3";
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(ServerConfigPlugin.class);
        String url = ServerConfigPlugin.savedUrl(this);
        if (url != null) {
            // Addresses saved by older versions must still follow today's rules
            // (http only for private / Tailscale addresses); otherwise ask again.
            try {
                url = ServerAddress.normalize(url);
            } catch (ServerAddress.Invalid e) {
                ServerConfigPlugin.forget(this);
                url = null;
                pendingStartUrl = null;
            }
        }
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
                .setBackgroundColor("#05060d")
                .setAppendedUserAgentString("StockIntelApp/" + userAgentVersion())
                .setPluginsConfiguration(plugins)
                .create();
        }
        super.onCreate(savedInstanceState);
        if (bridge != null) {
            // The local error page is not served through the Capacitor bridge, so it gets a
            // tiny plain JS interface instead (read the address, retry, or forget it).
            bridge.getWebView().addJavascriptInterface(new NativeShell(), "StockIntelShell");
            String start = pendingStartUrl;
            pendingStartUrl = null;
            if (start != null && url != null && start.startsWith(url + "/")) {
                bridge.getWebView().loadUrl(start);
            }
        }
        // Back key / edge-swipe: go back inside the site first. Without @capacitor/app nothing
        // handles it, so Android finished the activity and the whole app closed.
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            private long lastPress;

            @Override
            public void handleOnBackPressed() {
                WebView web = bridge == null ? null : bridge.getWebView();
                if (web != null && web.canGoBack()) {
                    web.goBack();
                    return;
                }
                long now = SystemClock.elapsedRealtime();
                if (now - lastPress < 2000) {
                    finish();
                } else {
                    lastPress = now;
                    Toast.makeText(MainActivity.this, "再按一次退出", Toast.LENGTH_SHORT).show();
                }
            }
        });
    }

    /**
     * Cold start (BridgeActivity.load() calls this with getIntent()) and a link arriving
     * while the app is already running (launchMode singleTask).
     */
    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (intent == null) return;
        Uri data = intent.getData();
        if (data == null || !"stockintel".equalsIgnoreCase(data.getScheme())) return;
        // Consume the link so recreate() / rotation does not ask again.
        setIntent(new Intent(Intent.ACTION_MAIN));
        final ServerAddress.Link link;
        try {
            link = ServerAddress.parseLink(data.toString());
        } catch (ServerAddress.Invalid e) {
            showMessage("无法使用这个链接", e.getMessage());
            return;
        }
        confirmPair(link);
    }

    /**
     * A web page can open stockintel:// links at will, so switching servers always needs
     * the user's explicit yes in a native dialog that the page cannot draw or click.
     */
    private void confirmPair(ServerAddress.Link link) {
        if (isFinishing() || isDestroyed()) return;
        if (pairDialog != null && pairDialog.isShowing()) pairDialog.dismiss();
        Uri u = Uri.parse(link.server);
        String host = u.getHost() + (u.getPort() == -1 ? "" : ":" + u.getPort());
        String current = ServerConfigPlugin.savedUrl(this);
        StringBuilder msg = new StringBuilder();
        msg.append("服务器地址：").append(link.server);
        if (current != null && !current.equals(link.server)) {
            msg.append("\n\n当前连接的是：").append(current).append("\n确认后会切换过去。");
        }
        if (ServerAddress.isCleartext(link.server)) {
            msg.append("\n\n注意：这是明文 http 连接，只应在局域网或 Tailscale 里使用。");
        }
        msg.append("\n\n如果这不是你自己刚扫的码或点的链接，请选“取消”。");
        pairDialog = new AlertDialog.Builder(this)
            .setTitle("要连接到 " + host + " 吗？")
            .setMessage(msg.toString())
            .setNegativeButton("取消", null)
            .setPositiveButton("连接", (d, w) -> connect(link))
            .show();
    }

    private void connect(ServerAddress.Link link) {
        Toast.makeText(this, "正在确认服务器…", Toast.LENGTH_SHORT).show();
        new Thread(() -> {
            try {
                ServerAddress.verify(link.server);
            } catch (ServerAddress.Invalid e) {
                runOnUiThread(() -> showMessage("连接失败", e.getMessage()));
                return;
            }
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) return;
                String current = ServerConfigPlugin.savedUrl(this);
                String target = link.code == null ? null : ServerAddress.pairUrl(link.server, link.code);
                if (link.server.equals(current) && bridge != null && bridge.getWebView() != null) {
                    // Same server already loaded: no need to rebuild the bridge.
                    bridge.getWebView().loadUrl(target != null ? target : link.server);
                    return;
                }
                ServerConfigPlugin.save(this, link.server);
                pendingStartUrl = target;
                recreate();
            });
        }, "stockintel-verify").start();
    }

    private void showMessage(String title, String message) {
        if (isFinishing() || isDestroyed()) return;
        new AlertDialog.Builder(this).setTitle(title).setMessage(message).setPositiveButton("知道了", null).show();
    }

    @Override
    public void onDestroy() {
        if (pairDialog != null && pairDialog.isShowing()) pairDialog.dismiss();
        super.onDestroy();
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
