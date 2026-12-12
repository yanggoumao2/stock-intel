"use strict";
/**
 * Runs before every page in the window (sandboxed, context-isolated). It exposes:
 *  - window.StockIntelDesktop on the configured server's own pages (the website), and
 *  - window.StockIntelShell on the shell's bundled setup / error pages.
 * Any other origin gets nothing. The main process checks the sender again on every call.
 */
const { contextBridge, ipcRenderer } = require("electron");

const cfg = ipcRenderer.sendSync("si:config") || {};

if (location.protocol === "file:") {
  contextBridge.exposeInMainWorld("StockIntelShell", {
    info: () => ipcRenderer.invoke("si:pages-info"),
    check: (raw) => ipcRenderer.invoke("si:check", String(raw ?? "")),
    connect: (origin) => ipcRenderer.invoke("si:connect", String(origin ?? "")),
    retry: () => ipcRenderer.invoke("si:retry"),
    forget: (origin) => ipcRenderer.invoke("si:forget", String(origin ?? "")),
    back: () => ipcRenderer.invoke("si:back"),
  });
} else if (cfg.origin && location.origin === cfg.origin) {
  contextBridge.exposeInMainWorld("StockIntelDesktop", {
    kind: "desktop",
    version: String(cfg.version || ""),
    server: cfg.origin,
    canSwitchServer: true,
    notifications: "shell",
    switchServer: () => ipcRenderer.send("si:switch-server"),
    poke: () => ipcRenderer.send("si:poke"),
    openExternal: (url) => ipcRenderer.send("si:open-external", String(url ?? "")),
    updateInfo: () => ipcRenderer.invoke("si:update-info"),
    onNavigate: (cb) => {
      if (typeof cb !== "function") return () => undefined;
      const h = (_e, path) => { if (typeof path === "string" && path.startsWith("/")) cb(path); };
      ipcRenderer.on("si:navigate", h);
      ipcRenderer.send("si:nav-ready", true);
      return () => { ipcRenderer.removeListener("si:navigate", h); ipcRenderer.send("si:nav-ready", false); };
    },
  });
}
