package com.stockintel.app;

import android.net.Uri;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.regex.Pattern;
import org.json.JSONObject;

/**
 * Address rules shared by the setup page, pasted links and the stockintel:// deep link.
 * Plain http is only allowed for private LAN / loopback / Tailscale (100.64.0.0/10) IPs;
 * every other server must use https. Before saving, the address must answer
 * GET /api/app/info with app == "stock-intel".
 */
final class ServerAddress {

    /** One-time pair codes are base64url (43 chars for 32 bytes); accept a sane range. */
    private static final Pattern CODE = Pattern.compile("^[A-Za-z0-9_-]{16,128}$");

    private ServerAddress() {}

    /** Thrown with a message that can be shown to the user as-is. */
    static final class Invalid extends Exception {
        Invalid(String msg) {
            super(msg);
        }
    }

    /** Server address plus an optional one-time code, taken from a link. */
    static final class Link {
        final String server;
        final String code; // null when the link carries no code

        Link(String server, String code) {
            this.server = server;
            this.code = code;
        }
    }

    /** "scheme://host[:port][/base]" without trailing slash; rejects anything else. */
    static String normalize(String raw) throws Invalid {
        String s = raw == null ? "" : raw.trim();
        while (s.endsWith("/")) s = s.substring(0, s.length() - 1);
        if (s.isEmpty()) throw new Invalid("请填写服务器地址");
        Uri u = Uri.parse(s);
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase();
        String host = u.getHost();
        if (!(scheme.equals("http") || scheme.equals("https")) || host == null || host.isEmpty()) {
            throw new Invalid("地址格式不对，应类似 https://stock.example.com");
        }
        if (u.getUserInfo() != null) throw new Invalid("地址里不能带用户名或密码");
        String path = u.getPath() == null ? "" : u.getPath();
        while (path.endsWith("/")) path = path.substring(0, path.length() - 1);
        String port = u.getPort() == -1 ? "" : ":" + u.getPort();
        String out = scheme + "://" + host.toLowerCase() + port + path;
        if (scheme.equals("http") && !isPrivateHost(host)) {
            throw new Invalid("公网地址必须用 https://；http 只允许局域网、本机或 Tailscale（100.64.x.x）地址");
        }
        return out;
    }

    static boolean isCleartext(String normalized) {
        return normalized.startsWith("http://");
    }

    /** Private IPv4 ranges, loopback, Tailscale CGNAT range, localhost. IP literals only. */
    static boolean isPrivateHost(String host) {
        String h = host.toLowerCase();
        if (h.equals("localhost")) return true;
        if (h.equals("[::1]") || h.equals("::1")) return true;
        String[] p = h.split("\\.");
        if (p.length != 4) return false;
        int[] b = new int[4];
        for (int i = 0; i < 4; i++) {
            if (!p[i].matches("\\d{1,3}")) return false;
            b[i] = Integer.parseInt(p[i]);
            if (b[i] > 255) return false;
        }
        if (b[0] == 10 || b[0] == 127) return true;
        if (b[0] == 172 && b[1] >= 16 && b[1] <= 31) return true;
        if (b[0] == 192 && b[1] == 168) return true;
        return b[0] == 100 && b[1] >= 64 && b[1] <= 127;
    }

    /** Pair code from a link, or null if it has none; rejects malformed codes. */
    private static String checkCode(String c) throws Invalid {
        if (c == null || c.isEmpty()) return null;
        if (!CODE.matcher(c).matches()) throw new Invalid("链接里的连接码不完整，请重新复制");
        return c;
    }

    /**
     * Parses stockintel://pair?s=<server>&c=<code>, https://host/pair#c=<code>,
     * https://host/pair or a bare server address.
     */
    static Link parseLink(String raw) throws Invalid {
        String s = raw == null ? "" : raw.trim();
        if (s.isEmpty()) throw new Invalid("请粘贴连接链接");
        Uri u = Uri.parse(s);
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase();
        if (scheme.equals("stockintel")) {
            if (!"pair".equals(u.getHost())) throw new Invalid("不认识的链接：" + s);
            String server = u.getQueryParameter("s");
            if (server == null || server.isEmpty()) throw new Invalid("链接里缺少服务器地址");
            return new Link(normalize(server), checkCode(u.getQueryParameter("c")));
        }
        if (scheme.equals("http") || scheme.equals("https")) {
            String code = null;
            String frag = u.getEncodedFragment();
            if (frag != null) {
                for (String kv : frag.split("&")) {
                    if (kv.startsWith("c=")) code = Uri.decode(kv.substring(2));
                }
            }
            String noFrag = s.contains("#") ? s.substring(0, s.indexOf('#')) : s;
            if (noFrag.contains("?")) noFrag = noFrag.substring(0, noFrag.indexOf('?'));
            while (noFrag.endsWith("/")) noFrag = noFrag.substring(0, noFrag.length() - 1);
            if (noFrag.endsWith("/pair")) noFrag = noFrag.substring(0, noFrag.length() - "/pair".length());
            return new Link(normalize(noFrag), checkCode(code));
        }
        throw new Invalid("链接应以 https:// 或 stockintel:// 开头");
    }

    /**
     * The server's /pair page redeems the code by itself only inside the app and only with
     * from=app (the user already confirmed the server natively); otherwise it goes to "/".
     */
    static String pairUrl(String server, String code) {
        return server + "/pair#c=" + Uri.encode(code) + "&from=app";
    }

    /**
     * Blocking: GET <server>/api/app/info and require app == "stock-intel".
     * Call off the UI thread. Does not follow redirects (a redirect to another host is
     * not the server the user confirmed).
     */
    static void verify(String server) throws Invalid {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(server + "/api/app/info").openConnection();
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(8000);
            c.setReadTimeout(8000);
            c.setRequestProperty("Accept", "application/json");
            int code = c.getResponseCode();
            if (code >= 500) throw new Invalid("服务器暂时离线（" + code + "），请稍后再试");
            if (code != 200) throw new Invalid("这个地址不是股票情报服务器（HTTP " + code + "）");
            InputStream in = c.getInputStream();
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int n;
            while ((n = in.read(chunk)) != -1 && buf.size() < 256 * 1024) buf.write(chunk, 0, n);
            JSONObject info = new JSONObject(buf.toString("UTF-8"));
            if (!"stock-intel".equals(info.optString("app"))) {
                throw new Invalid("这个地址不是股票情报服务器");
            }
        } catch (Invalid e) {
            throw e;
        } catch (javax.net.ssl.SSLException e) {
            throw new Invalid("https 证书无效，连不上（不支持自签证书）");
        } catch (org.json.JSONException e) {
            throw new Invalid("这个地址不是股票情报服务器");
        } catch (Exception e) {
            throw new Invalid("连不上这个地址，请确认手机能访问它、服务器正在运行");
        } finally {
            if (c != null) c.disconnect();
        }
    }
}
