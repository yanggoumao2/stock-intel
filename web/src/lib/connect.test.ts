import { describe, expect, it } from "vitest";
import { ago, candidateAddrs, canCarryCode, classify, fmtCountdown, pairLink, parseServerTime, secondsLeft } from "./connect";

describe("classify", () => {
  it("drops loopback addresses", () => {
    expect(classify("http://127.0.0.1:8600")).toBeNull();
    expect(classify("http://localhost:5173")).toBeNull();
    expect(classify("http://[::1]:8600")).toBeNull();
  });
  it("https on the internet is public, Tailscale / LAN https is private", () => {
    expect(classify("https://47.1.2.3/")?.cls).toBe("public");
    expect(classify("https://stock.example.com")?.cls).toBe("public");
    expect(classify("https://my-pc.example-tailnet.ts.net:8600")?.cls).toBe("private");
    expect(classify("https://100.101.102.103:8600")?.cls).toBe("private");
    expect(classify("https://192.168.1.20")?.cls).toBe("private");
    expect(classify("https://172.20.0.1")?.cls).toBe("private");
    expect(classify("https://172.32.0.1")?.cls).toBe("public");
    expect(classify("https://100.128.0.1")?.cls).toBe("public");
  });
  it("any plain http is flagged, even on a LAN", () => {
    expect(classify("http://192.168.1.20:8600")?.cls).toBe("plain");
    expect(classify("http://47.1.2.3")?.cls).toBe("plain");
  });
  it("rejects non-web and credential URLs", () => {
    expect(classify("javascript:alert(1)")).toBeNull();
    expect(classify("https://a:b@evil.com")).toBeNull();
    expect(classify("not a url")).toBeNull();
  });
  it("normalises trailing slashes", () => {
    expect(classify("https://x.example.com/si/")?.url).toBe("https://x.example.com/si");
  });
});

describe("candidateAddrs", () => {
  it("merges config and origin, dedupes, sorts public first", () => {
    const r = candidateAddrs(
      ["http://192.168.1.5:8600", "https://my-pc.example-tailnet.ts.net:8600", "https://47.1.2.3"],
      "https://my-pc.example-tailnet.ts.net:8600/",
    );
    expect(r.map((a) => a.url)).toEqual([
      "https://47.1.2.3", "https://my-pc.example-tailnet.ts.net:8600", "http://192.168.1.5:8600",
    ]);
  });
  it("is empty when only loopback is known (not logged-in config, local tunnel)", () => {
    expect(candidateAddrs(undefined, "http://127.0.0.1:8600")).toEqual([]);
  });
  it("plain http cannot carry a code", () => {
    expect(canCarryCode(classify("http://192.168.1.5")!)).toBe(false);
    expect(canCarryCode(classify("https://47.1.2.3")!)).toBe(true);
    expect(canCarryCode(undefined)).toBe(false);
  });
});

describe("pairLink", () => {
  it("puts the code only in the fragment", () => {
    expect(pairLink("https://a.b/", null)).toBe("https://a.b/pair");
    expect(pairLink("https://a.b", "abc-_123")).toBe("https://a.b/pair#c=abc-_123");
  });
});

describe("countdown", () => {
  it("formats m:ss and clamps at zero", () => {
    expect(fmtCountdown(292)).toBe("4:52");
    expect(fmtCountdown(300)).toBe("5:00");
    expect(fmtCountdown(9)).toBe("0:09");
    expect(fmtCountdown(-3)).toBe("0:00");
  });
  it("reads naive server time as UTC and rounds seconds up", () => {
    const exp = parseServerTime("2026-12-11T08:05:00");
    expect(exp).toBe(Date.UTC(2026, 11, 11, 8, 5, 0));
    expect(parseServerTime("2026-12-11T08:05:00+00:00")).toBe(exp);
    expect(secondsLeft(exp, exp - 1500)).toBe(2);
    expect(secondsLeft(exp, exp + 10_000)).toBe(0);
  });
  it("ago", () => {
    const now = Date.UTC(2026, 11, 11, 9, 0, 0);
    expect(ago("2026-12-11T08:57:00", now)).toBe("3 分钟前");
    expect(ago("2026-12-11T08:59:40", now)).toBe("刚刚");
    expect(ago("2026-12-11T06:00:00", now)).toBe("3 小时前");
  });
});
