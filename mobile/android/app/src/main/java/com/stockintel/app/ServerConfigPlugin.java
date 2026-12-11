package com.stockintel.app;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** Stores the server address and restarts the activity so MainActivity picks it up. */
@CapacitorPlugin(name = "ServerConfig")
public class ServerConfigPlugin extends Plugin {

    static final String PREFS = "stockintel";
    static final String KEY = "server_url";

    static String savedUrl(Context ctx) {
        String url = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, null);
        return url == null || url.trim().isEmpty() ? null : url.trim();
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

    @PluginMethod
    public void get(PluginCall call) {
        JSObject r = new JSObject();
        r.put("url", savedUrl(getContext()) == null ? "" : savedUrl(getContext()));
        call.resolve(r);
    }

    @PluginMethod
    public void set(PluginCall call) {
        String url = call.getString("url", "");
        if (url == null || !(url.startsWith("http://") || url.startsWith("https://"))) {
            call.reject("地址必须以 http:// 或 https:// 开头");
            return;
        }
        prefs().edit().putString(KEY, url).commit();
        call.resolve();
        restart();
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
