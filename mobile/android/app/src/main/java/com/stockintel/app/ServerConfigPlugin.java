package com.stockintel.app;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Stores the server address and restarts the activity so MainActivity picks it up.
 * Every save goes through {@link ServerAddress#normalize} (http only for private addresses)
 * and {@link ServerAddress#verify} (GET /api/app/info must say app == "stock-intel").
 */
@CapacitorPlugin(name = "ServerConfig")
public class ServerConfigPlugin extends Plugin {

    static final String PREFS = "stockintel";
    static final String KEY = "server_url";

    static String savedUrl(Context ctx) {
        String url = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, null);
        return url == null || url.trim().isEmpty() ? null : url.trim();
    }

    static void save(Context ctx, String url) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, url).commit();
    }

    static void forget(Context ctx) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().remove(KEY).commit();
    }

    private SharedPreferences prefs() {
        return getContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private void restart() {
        Activity a = getActivity();
        a.runOnUiThread(a::recreate);
    }

    /**
     * set/pair may only be called by the bundled setup page (www/index.html). That page is
     * shown only while no server is saved; once one is, the bridge runs on the remote site,
     * whose JS must not be able to switch servers silently (that would bypass the native
     * confirmation that stockintel:// links get). The site only needs get/reset/reload.
     */
    private boolean calledFromRemoteSite(PluginCall call) {
        if (getBridge().getServerUrl() == null) return false;
        call.reject("只能在 App 的服务器设置页里修改地址", "FORBIDDEN");
        return true;
    }

    @PluginMethod
    public void get(PluginCall call) {
        JSObject r = new JSObject();
        r.put("url", savedUrl(getContext()) == null ? "" : savedUrl(getContext()));
        call.resolve(r);
    }

    /**
     * No network: normalizes an address and says whether it is plain http (the page shows
     * the amber hint). Rejects with a readable message when the address is not allowed.
     */
    @PluginMethod
    public void check(PluginCall call) {
        try {
            String url = ServerAddress.normalize(call.getString("url", ""));
            JSObject r = new JSObject();
            r.put("url", url);
            r.put("cleartext", ServerAddress.isCleartext(url));
            call.resolve(r);
        } catch (ServerAddress.Invalid e) {
            call.reject(e.getMessage());
        }
    }

    /** No network: splits a pasted link into {server, code, cleartext}. */
    @PluginMethod
    public void parseLink(PluginCall call) {
        try {
            ServerAddress.Link l = ServerAddress.parseLink(call.getString("link", ""));
            JSObject r = new JSObject();
            r.put("server", l.server);
            r.put("code", l.code == null ? "" : l.code);
            r.put("cleartext", ServerAddress.isCleartext(l.server));
            call.resolve(r);
        } catch (ServerAddress.Invalid e) {
            call.reject(e.getMessage());
        }
    }

    /** Checks the address, confirms it is a stock-intel server, saves it and reopens. */
    @PluginMethod
    public void set(PluginCall call) {
        if (calledFromRemoteSite(call)) return;
        final String url;
        try {
            url = ServerAddress.normalize(call.getString("url", ""));
        } catch (ServerAddress.Invalid e) {
            call.reject(e.getMessage());
            return;
        }
        new Thread(() -> {
            try {
                ServerAddress.verify(url);
            } catch (ServerAddress.Invalid e) {
                call.reject(e.getMessage());
                return;
            }
            prefs().edit().putString(KEY, url).commit();
            call.resolve();
            restart();
        }, "stockintel-verify").start();
    }

    /**
     * A pasted connection link: like set(), and when the link carries a one-time code the
     * WebView then opens <server>/pair#c=<code> so the site redeems it.
     */
    @PluginMethod
    public void pair(PluginCall call) {
        if (calledFromRemoteSite(call)) return;
        final ServerAddress.Link link;
        try {
            link = ServerAddress.parseLink(call.getString("link", ""));
        } catch (ServerAddress.Invalid e) {
            call.reject(e.getMessage());
            return;
        }
        new Thread(() -> {
            try {
                ServerAddress.verify(link.server);
            } catch (ServerAddress.Invalid e) {
                call.reject(e.getMessage());
                return;
            }
            prefs().edit().putString(KEY, link.server).commit();
            if (link.code != null) MainActivity.pendingStartUrl = ServerAddress.pairUrl(link.server, link.code);
            call.resolve();
            restart();
        }, "stockintel-verify").start();
    }

    /** Forget the address and show the setup page again. */
    @PluginMethod
    public void reset(PluginCall call) {
        prefs().edit().remove(KEY).commit();
        call.resolve();
        restart();
    }

    /** Reload the saved server (used by the error page's retry button). */
    @PluginMethod
    public void reload(PluginCall call) {
        call.resolve();
        restart();
    }
}
