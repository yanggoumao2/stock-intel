import { describe, expect, it, vi } from "vitest";
import { shell, type DesktopBridge } from "./native";

function desktopBridge(over: Partial<DesktopBridge> = {}): DesktopBridge {
  return {
    kind: "desktop", version: "0.1.0", server: "http://127.0.0.1:8600", canSwitchServer: true, notifications: "shell",
    switchServer: vi.fn(), poke: vi.fn(), openExternal: vi.fn(),
    updateInfo: vi.fn(() => Promise.resolve(null)), onNavigate: vi.fn(() => () => undefined),
    ...over,
  };
}

describe("shell()", () => {
  it("plain browser: nothing native, the page never notifies", () => {
    const s = shell({});
    expect(s.kind).toBe("browser");
    expect(s.canSwitchServer).toBe(false);
    expect(s.notifications).toBe("none");
    expect(() => { s.switchServer(); s.poke(); s.onNavigate(() => undefined)(); }).not.toThrow();
  });

  it("Windows app: the shell owns notifications, so the page must not show them too", () => {
    const d = desktopBridge();
    const s = shell({ StockIntelDesktop: d });
    expect(s.kind).toBe("desktop");
    expect(s.notifications).toBe("shell");
    expect(s.version).toBe("0.1.0");
    s.poke();
    s.switchServer();
    s.openExternal("https://example.com/a.pdf");
    expect(d.poke).toHaveBeenCalledOnce();
    expect(d.switchServer).toHaveBeenCalledOnce();
    expect(d.openExternal).toHaveBeenCalledWith("https://example.com/a.pdf");
  });

  it("Windows app wins even if a Capacitor object is also present", () => {
    const s = shell({ StockIntelDesktop: desktopBridge(), Capacitor: { Plugins: { LocalNotifications: {} as never } } });
    expect(s.kind).toBe("desktop");
  });

  it("Android app: the page shows notifications; version comes from the user agent", () => {
    const reset = vi.fn(() => Promise.resolve());
    const s = shell({
      Capacitor: { Plugins: { ServerConfig: { reset, get: () => Promise.resolve({ url: "" }) }, LocalNotifications: {} as never } },
      navigator: { userAgent: "Mozilla/5.0 ... StockIntelApp/0.2" },
    });
    expect(s.kind).toBe("android");
    expect(s.notifications).toBe("page");
    expect(s.version).toBe("0.2");
    expect(s.canSwitchServer).toBe(true);
    s.switchServer();
    expect(reset).toHaveBeenCalledOnce();
  });

  it("Android app without the notification plugin: nobody notifies", () => {
    const s = shell({ Capacitor: { Plugins: { ServerConfig: { reset: () => Promise.resolve(), get: () => Promise.resolve({ url: "" }) } } } });
    expect(s.notifications).toBe("none");
  });

  it("a failing desktop update check resolves to null instead of throwing", async () => {
    const s = shell({ StockIntelDesktop: desktopBridge({ updateInfo: () => Promise.reject(new Error("x")) }) });
    await expect(s.updateInfo()).resolves.toBeNull();
  });

  it("browser openExternal uses a new tab with noopener", () => {
    const open = vi.fn();
    shell({ open }).openExternal("https://example.com");
    expect(open).toHaveBeenCalledWith("https://example.com", "_blank", "noopener");
  });
});
