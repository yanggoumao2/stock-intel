"use strict";
/**
 * 股票情报 Windows shell. The window opens the configured server's website directly (same
 * origin, so the site's HttpOnly cookie login works unchanged); the shell adds a server
 * setup page, an error page, a tray icon, background alert notifications, single instance,
 * window memory, optional start-at-login and a "new version" hint. Security: the remote site
 * runs sandboxed and context-isolated, may only navigate within the configured origin, and
 * gets a handful of harmless bridge functions (see preload.js).
 */
const fs = require("fs");
const path = require("path");
const { pathToFileURL } = require("url");
const {
  app, BrowserWindow, Menu, Notification, Tray, dialog, ipcMain, nativeImage, net, screen, session, shell,
} = require("electron");
const { Store } = require("./store");
const { Poller, compareVersions } = require("./poller");
const { checkServerUrl, sameOrigin, isLegacyMe } = require("./urlpolicy");

const APP_ID = "com.stockintel.desktop";
const VERSION = app.getVersion();
const PAGES_DIR = path.join(__dirname, "pages");
const PAGES_PREFIX = pathToFileURL(PAGES_DIR).href + "/";
const ASSETS = path.join(__dirname, "..", "assets");
const REQUEST_TIMEOUT_MS = 15_000;
const UPDATE_EVERY_MS = 24 * 3600_000;
const START_HIDDEN = process.argv.includes("--hidden");

app.setAppUserModelId(APP_ID); // Windows only shows notifications for an app with this id
app.userAgentFallback = `${app.userAgentFallback} StockIntelDesktop/${VERSION}`;

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => showWindow());
  app.whenReady().then(boot);
}

/** @type {Store} */ let store;
/** @type {BrowserWindow | null} */ let win = null;
/** @type {Tray | null} */ let tray = null;
/** @type {Poller | null} */ let poller = null;
let quitting = false;
let navReady = false;           // the loaded site registered onNavigate (newer web builds)
let lastPath = "/";             // where to return after an error
let lastError = null;           // { reason, code, desc, url } shown by error.html
let alertState = { state: "unknown", unread: 0 };
let updateInfo = null;          // { current, latest, url, newer }
const liveNotes = new Set();    // keep Notification objects alive until clicked / closed

const icon = (name) => nativeImage.createFromPath(path.join(ASSETS, name));
/** Windows toasts need a real file, not one inside app.asar: prefer the unpacked copy. */
function toastIcon() {
  const unpacked = path.join(process.resourcesPath || "", "icon.png");
  return app.isPackaged && fs.existsSync(unpacked) ? unpacked : path.join(ASSETS, "icon.png");
}

// ---------------------------------------------------------------- server requests

function origin() { return store.get("server"); }

/** GET a path on the configured server with its cookies; never follows a redirect. */
function getJson(base, p) {
  return new Promise((resolve, reject) => {
    const url = new URL(p, base).href;
    if (!sameOrigin(url, base)) { reject(new Error("refusing a request outside the server")); return; }
    session.defaultSession.cookies.get({ url: base }).then((cookies) => {
      const req = net.request({ method: "GET", url, redirect: "error", useSessionCookies: false, cache: "no-cache" });
      req.setHeader("Accept", "application/json");
      if (cookies.length) req.setHeader("Cookie", cookies.map((c) => `${c.name}=${c.value}`).join("; "));
      const timer = setTimeout(() => { req.abort(); reject(new Error("timeout")); }, REQUEST_TIMEOUT_MS);
      req.on("response", (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () => {
          clearTimeout(timer);
          let body = null;
          try { body = JSON.parse(Buffer.concat(chunks).toString("utf8")); } catch { /* not JSON */ }
          resolve({ status: res.statusCode, body });
        });
        res.on("error", (e) => { clearTimeout(timer); reject(e); });
      });
      req.on("error", (e) => { clearTimeout(timer); reject(e); });
      req.end();
    }, reject);
  });
}

/**
 * Is `base` a reachable 股票情报 server? → { ok, info } or { ok: false, reason, detail }.
 * reason: unreachable | cert | offline (reachable, but the site behind it answers 5xx) | notours.
 * Servers from before /api/app/info existed are recognised by /api/me answering 200/401.
 */
async function probe(base) {
  let r;
  try {
    r = await getJson(base, "/api/app/info");
  } catch (e) {
    const msg = String(e && e.message || e);
    return { ok: false, reason: /CERT|SSL/i.test(msg) ? "cert" : "unreachable", detail: msg };
  }
  if (r.status >= 500) return { ok: false, reason: "offline", detail: `HTTP ${r.status}` };
  if (r.status === 200 && r.body && r.body.app === "stock-intel") return { ok: true, info: r.body };
  if (r.status === 404) {
    try {
      if (await isLegacyServer(base)) return { ok: true, info: null };
    } catch { /* fall through */ }
  }
  return { ok: false, reason: "notours", detail: `HTTP ${r.status}` };
}

/**
 * A 股票情报 server from before /api/app/info (deployed until the 2026-12 release): its PWA
 * manifest is named "股票情报" and /api/me answers like ours (200 with a username, or 401
 * {"detail": "未登录"}). Both must hold, so an arbitrary site is not accepted.
 */
async function isLegacyServer(base) {
  const m = await getJson(base, "/manifest.webmanifest");
  if (m.status !== 200 || !m.body || m.body.name !== "股票情报") return false;
  const me = await getJson(base, "/api/me");
  return isLegacyMe(me);
}

// ---------------------------------------------------------------- window

function savedBounds() {
  const w = store.get("window");
  const size = { width: 1360, height: 840 };
  if (!w || !w.width || !w.height) return size;
  const visible = screen.getAllDisplays().some(({ workArea: a }) =>
    w.x < a.x + a.width - 80 && w.x + w.width > a.x + 80 && w.y >= a.y - 20 && w.y < a.y + a.height - 80);
  return visible ? { x: w.x, y: w.y, width: Math.max(w.width, 1024), height: Math.max(w.height, 640) } : size;
}

function rememberBounds() {
  if (!win || win.isDestroyed() || win.isMinimized()) return;
  const b = win.isMaximized() ? win.getNormalBounds() : win.getBounds();
  store.set("window", { x: b.x, y: b.y, width: b.width, height: b.height, maximized: win.isMaximized() });
}

function createWindow() {
  win = new BrowserWindow({
    ...savedBounds(),
    minWidth: 1024,
    minHeight: 640,
    show: false,
    title: "股票情报",
    backgroundColor: "#05060d",
    icon: path.join(ASSETS, "icon.png"),
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      webSecurity: true,
      spellcheck: false,
      webviewTag: false,
    },
  });
  if (store.get("window")?.maximized) win.maximize();

  const wc = win.webContents;
  wc.setWindowOpenHandler(({ url }) => { openExternalSafe(url); return { action: "deny" }; });
  // Electron passes the URL on the event (newer) and as an argument (older, deprecated).
  wc.on("will-navigate", (e, url) => {
    const target = e.url || url;
    // The bundled pages (which get the StockIntelShell bridge) are opened only by the main
    // process (loadFile) or from each other, never by the remote site.
    const fromRemote = !wc.getURL().startsWith(PAGES_PREFIX);
    if (target.startsWith(PAGES_PREFIX) && fromRemote) { e.preventDefault(); return; }
    if (!allowedInWindow(target)) { e.preventDefault(); openExternalSafe(target); }
  });
  wc.on("will-redirect", (e, url) => { if (!allowedInWindow(e.url || url)) e.preventDefault(); });
  wc.on("will-attach-webview", (e) => e.preventDefault());
  wc.on("did-start-navigation", (details) => { if (details.isMainFrame && !details.isSameDocument) navReady = false; });
  wc.on("did-fail-load", (_e, code, desc, url, isMainFrame) => {
    if (!isMainFrame || code === -3) return; // -3 = aborted (we navigated elsewhere)
    showError(code <= -200 && code > -300 ? "cert" : "unreachable", { code, desc, url });
  });
  wc.on("did-navigate", (_e, url, status) => {
    if (sameOrigin(url, origin())) {
      lastPath = new URL(url).pathname + new URL(url).search;
      if (status >= 500) showError("offline", { code: status, desc: `HTTP ${status}`, url });
    }
  });
  wc.on("did-navigate-in-page", (_e, url, isMainFrame) => {
    if (isMainFrame && sameOrigin(url, origin())) lastPath = new URL(url).pathname + new URL(url).search;
  });
  wc.on("did-finish-load", () => wc.setZoomFactor(store.get("zoom") || 1));
  wc.on("before-input-event", (e, input) => {
    if (input.type !== "keyDown") return;
    const k = input.key;
    if (input.control && (k === "=" || k === "+")) { setZoom(+0.1); e.preventDefault(); }
    else if (input.control && k === "-") { setZoom(-0.1); e.preventDefault(); }
    else if (input.control && k === "0") { setZoom(null); e.preventDefault(); }
    else if (k === "F11") { e.preventDefault(); win.setFullScreen(!win.isFullScreen()); }
    else if (k === "Escape" && win.isFullScreen()) { win.setFullScreen(false); }
    else if (k === "F5" || (input.control && k.toLowerCase() === "r")) { e.preventDefault(); reloadCurrent(); }
  });

  let saveTimer = null;
  const later = () => { clearTimeout(saveTimer); saveTimer = setTimeout(rememberBounds, 500); };
  win.on("resize", later);
  win.on("move", later);
  win.on("show", () => poller?.poke());
  win.on("close", (e) => {
    rememberBounds();
    if (quitting) return;
    e.preventDefault();
    win.hide();
    if (!store.get("closeHintShown") && tray) {
      tray.displayBalloon({ iconType: "info", title: "股票情报仍在后台运行", content: "提醒会照常弹出。要完全退出，请右键托盘图标选“退出”。" });
      store.set("closeHintShown", true);
    }
  });
  win.once("ready-to-show", () => { if (!START_HIDDEN || !origin()) win.show(); });
}

function setZoom(delta) {
  const z = delta == null ? 1 : Math.min(2, Math.max(0.6, Math.round(((store.get("zoom") || 1) + delta) * 10) / 10));
  store.set("zoom", z);
  win?.webContents.setZoomFactor(z);
}

function showWindow() {
  if (!win || win.isDestroyed()) createWindow();
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

function allowedInWindow(url) {
  return url.startsWith(PAGES_PREFIX) || (origin() && sameOrigin(url, origin()));
}

function openExternalSafe(url) {
  try {
    const u = new URL(url);
    if (u.protocol === "https:" || u.protocol === "http:") shell.openExternal(u.href);
  } catch { /* ignore malformed links */ }
}

// ---------------------------------------------------------------- pages

function showSetup() {
  lastError = null;
  win.loadFile(path.join(PAGES_DIR, "setup.html"));
}

function showError(reason, detail = {}) {
  lastError = { reason, code: detail.code ?? null, desc: detail.desc ?? "", url: detail.url ?? "" };
  win.loadFile(path.join(PAGES_DIR, "error.html"));
}

/** Open the site (after checking it answers), at `p` or where the user last was. */
async function openServer(p = lastPath) {
  const base = origin();
  if (!base) { showSetup(); return; }
  const r = await probe(base);
  if (!r.ok) { showError(r.reason, { desc: r.detail, url: base }); return; }
  noteServerInfo(base, r.info);
  lastError = null;
  win.loadURL(new URL(p || "/", base).href);
}

function reloadCurrent() {
  const url = win.webContents.getURL();
  if (url.startsWith(PAGES_PREFIX)) { if (lastError) openServer(); else win.webContents.reload(); }
  else win.webContents.reload();
}

/** Go to a path inside the site: in-app routing if the page supports it, else a load. */
function navigate(p) {
  showWindow();
  const cur = win.webContents.getURL();
  if (navReady && origin() && sameOrigin(cur, origin())) win.webContents.send("si:navigate", p);
  else openServer(p);
}

// ---------------------------------------------------------------- alerts, tray, updates

function startPoller() {
  poller?.stop();
  poller = null;
  const base = origin();
  if (!base) return;
  poller = new Poller({
    getJson: (p) => getJson(base, p),
    loadSeen: (user) => store.seenFor(base, user),
    saveSeen: (user, id) => store.setSeen(base, user, id),
    notify: (n, p) => showNote(n.title || "股票情报提醒", n.body || "", () => navigate(p)),
    onState: (s) => { alertState = s; refreshTray(); },
  });
  poller.start();
}

function showNote(title, body, onClick) {
  if (!Notification.isSupported()) return;
  const n = new Notification({ title, body, icon: toastIcon() });
  liveNotes.add(n);
  n.on("click", () => { liveNotes.delete(n); onClick(); });
  n.on("close", () => liveNotes.delete(n));
  n.show();
}

/** Remember the server's shell version and say so once per new version. */
function noteServerInfo(base, info) {
  const d = info && info.desktop;
  if (!d || !d.version) { updateInfo = null; return; }
  let url = null;
  try {
    const u = new URL(d.url || "/download", base);
    if (u.protocol === "https:" || sameOrigin(u.href, base)) url = u.href;
  } catch { /* ignore */ }
  const newer = compareVersions(d.version, VERSION) > 0;
  updateInfo = { current: VERSION, latest: String(d.version), url, newer };
  if (newer && store.get("updateNotified") !== d.version) {
    store.set("updateNotified", d.version);
    showNote("电脑版有新版本", `新版本 ${d.version}（当前 ${VERSION}）。点这里打开下载页，下载后直接安装即可覆盖旧版。`,
      () => url && openExternalSafe(url));
  }
  refreshTray();
}

async function checkUpdate() {
  const base = origin();
  if (!base) return;
  const r = await probe(base);
  if (r.ok) noteServerInfo(base, r.info);
}

function trayTip() {
  const { state, unread } = alertState;
  if (state === "loggedOut") return "股票情报 · 未登录";
  if (state === "offline") return "股票情报 · 暂时连不上服务器";
  return unread > 0 ? `股票情报 · ${unread} 条未读提醒` : "股票情报";
}

function hostLabel(o) {
  try { const u = new URL(o); return u.protocol === "http:" ? `${u.host}（未加密）` : u.host; } catch { return o; }
}

function refreshTray() {
  if (!tray) return;
  const unread = alertState.state === "ok" ? alertState.unread : 0;
  tray.setImage(icon(unread > 0 ? "tray-unread.png" : "tray.png"));
  tray.setToolTip(trayTip());
  if (win && !win.isDestroyed()) {
    win.setOverlayIcon(unread > 0 ? icon("overlay-dot.png") : null, unread > 0 ? `${unread} 条未读提醒` : "");
  }
  const cur = origin();
  const autoStart = app.getLoginItemSettings({ args: ["--hidden"] }).openAtLogin;
  const servers = (store.get("recent") || []).map((o) => ({
    label: hostLabel(o), type: "radio", checked: o === cur,
    click: () => { if (o !== cur) useServer(o); else showWindow(); },
  }));
  const template = [
    { label: "打开股票情报", click: () => showWindow() },
    ...(unread > 0 ? [{ label: `查看 ${unread} 条未读提醒`, click: () => navigate("/alerts") }] : []),
    ...(alertState.state === "loggedOut" ? [{ label: "未登录（打开后登录）", click: () => navigate("/") }] : []),
    ...(updateInfo?.newer && updateInfo.url ? [{ label: `下载新版本 ${updateInfo.latest}`, click: () => openExternalSafe(updateInfo.url) }] : []),
    { type: "separator" },
    { label: "连接手机…", enabled: Boolean(cur), click: () => navigate("/connect-phone") },
    {
      label: "切换服务器",
      submenu: [...servers, ...(servers.length ? [{ type: "separator" }] : []),
        { label: "添加或修改服务器…", click: () => { showWindow(); showSetup(); } }],
    },
    { label: "开机时启动（只在托盘）", type: "checkbox", checked: autoStart, click: (item) => setAutoStart(item.checked) },
    { label: "关于", click: (_i, _w, ev) => about(ev && ev.shiftKey) },
    { type: "separator" },
    { label: "退出", click: () => { quitting = true; app.quit(); } },
  ];
  tray.setContextMenu(Menu.buildFromTemplate(template));
}

function setAutoStart(on) {
  app.setLoginItemSettings({ openAtLogin: on, args: ["--hidden"] });
  refreshTray();
}

function about(withDevTools) {
  if (withDevTools) { showWindow(); win.webContents.openDevTools({ mode: "detach" }); return; }
  const cur = origin();
  dialog.showMessageBox({
    type: "info", title: "关于股票情报", buttons: ["好"],
    message: `股票情报 电脑版 ${VERSION}`,
    detail: `服务器：${cur || "未设置"}\n\n电脑版只是外壳：界面、登录和数据都来自上面的服务器，网站更新后不需要重装。`
      + (updateInfo?.newer ? `\n\n有新版本 ${updateInfo.latest}，可在托盘菜单里下载。` : ""),
  });
}

function useServer(o) {
  store.useServer(o);
  lastPath = "/";
  navReady = false;
  startPoller();
  refreshTray();
  showWindow();
  openServer("/");
}

// ---------------------------------------------------------------- IPC

const fromSite = (e) => win && e.sender === win.webContents && origin() && sameOrigin(e.senderFrame?.url || "", origin());
const fromPages = (e) => win && e.sender === win.webContents && (e.senderFrame?.url || "").startsWith(PAGES_PREFIX);

function registerIpc() {
  ipcMain.on("si:config", (e) => { e.returnValue = { origin: origin() || null, version: VERSION }; });

  // website → shell
  ipcMain.on("si:switch-server", (e) => { if (fromSite(e)) showSetup(); });
  ipcMain.on("si:poke", (e) => { if (fromSite(e)) poller?.poke(); });
  ipcMain.on("si:open-external", (e, url) => { if (fromSite(e)) openExternalSafe(url); });
  ipcMain.on("si:nav-ready", (e, ready) => { if (fromSite(e)) navReady = Boolean(ready); });
  ipcMain.handle("si:update-info", (e) => (fromSite(e) ? updateInfo : null));

  // bundled pages → shell
  ipcMain.handle("si:pages-info", (e) => {
    if (!fromPages(e)) return null;
    return { server: origin() || "", recent: store.get("recent") || [], version: VERSION, error: lastError };
  });
  ipcMain.handle("si:check", async (e, raw) => {
    if (!fromPages(e)) return null;
    const c = checkServerUrl(raw);
    if (!c.ok) return { ok: false, reason: "invalid", error: c.error };
    const r = await probe(c.origin);
    return r.ok ? { ok: true, origin: c.origin, insecure: c.insecure } : { ok: false, origin: c.origin, reason: r.reason, detail: r.detail };
  });
  ipcMain.handle("si:connect", (e, raw) => {
    if (!fromPages(e)) return false;
    const c = checkServerUrl(raw);
    if (!c.ok) return false;
    useServer(c.origin);
    return true;
  });
  ipcMain.handle("si:retry", (e) => { if (fromPages(e)) openServer(); });
  ipcMain.handle("si:forget", (e, o) => { if (fromPages(e)) store.forgetRecent(o); return store.get("recent"); });
  ipcMain.handle("si:back", (e) => { if (fromPages(e) && origin()) openServer(); });
}

// ---------------------------------------------------------------- boot

function lockDownSession() {
  const ses = session.defaultSession;
  // Only two harmless permissions, and only for the configured server: copying text, and the
  // site's full-screen button.
  const okPerm = (perm, url) => (perm === "clipboard-sanitized-write" || perm === "fullscreen") && origin() && sameOrigin(url || "", origin());
  ses.setPermissionRequestHandler((_wc, perm, cb, details) => cb(Boolean(okPerm(perm, details.requestingUrl))));
  ses.setPermissionCheckHandler((_wc, perm, requestingOrigin) => Boolean(okPerm(perm, requestingOrigin)));
  ses.on("will-download", (e, item) => {
    // Files from the site (e.g. an exported list) go through the normal Save dialog; anything
    // from elsewhere is cancelled.
    if (!origin() || !sameOrigin(item.getURL(), origin())) e.preventDefault();
  });
}

function boot() {
  store = new Store(app.getPath("userData"));
  Menu.setApplicationMenu(null);
  lockDownSession();
  registerIpc();
  tray = new Tray(icon("tray.png"));
  tray.setToolTip("股票情报");
  tray.on("click", () => showWindow());
  createWindow();
  refreshTray();
  if (origin()) { startPoller(); openServer("/"); } else showSetup();
  setInterval(checkUpdate, UPDATE_EVERY_MS);
}

app.on("before-quit", () => { quitting = true; });
app.on("window-all-closed", () => { /* stay in the tray */ });
app.on("web-contents-created", (_e, wc) => {
  wc.setWindowOpenHandler(({ url }) => { openExternalSafe(url); return { action: "deny" }; });
});
