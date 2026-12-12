// QA screenshots via Chrome DevTools Protocol (no playwright needed): node e2e/shoot.mjs <outdir> <shots.json>
// shots.json: [{ name, url, sizes?: [[w,h],...], click?: [cssSelector|text:...], wait?: ms, full?: bool }]
import { spawn } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [outDir, shotsFile] = process.argv.slice(2);
mkdirSync(outDir, { recursive: true });
const shots = JSON.parse(readFileSync(shotsFile, "utf8"));
const SIZES = [[1360, 840], [1024, 640], [390, 844]];
const port = 9333;
const prof = mkdtempSync(join(process.env.QA_TMP || tmpdir(), "qa-chrome-"));
const chrome = spawn(process.env.CHROME || "/usr/bin/chromium", ["--headless=new", `--remote-debugging-port=${port}`,
  `--user-data-dir=${prof}`, "--no-first-run", "--hide-scrollbars", "--lang=zh-CN", "--force-device-scale-factor=1", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

let wsUrl;
for (let i = 0; i < 50 && !wsUrl; i++) {
  await sleep(200);
  try { const t = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); wsUrl = t.find((x) => x.type === "page")?.webSocketDebuggerUrl; } catch {}
}
const ws = new WebSocket(wsUrl);
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pending = new Map();
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((res) => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
await send("Page.enable"); await send("Runtime.enable");
// entry animations (opacity 0 → 1, fill "both") can stall in a headless batch and leave pages faded; the
// site honours prefers-reduced-motion, so screenshots show the settled layout
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: process.env.QA_MOTION || "reduce" }] });
const evalJs = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;

const report = [];
for (const s of shots) {
  for (const [w, h] of s.sizes || SIZES) {
    await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: w < 500 });
    await send("Emulation.setUserAgentOverride", { userAgent: w < 500
      ? "Mozilla/5.0 (Linux; Android 14; HUAWEI-X) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36"
      : "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36" });
    if (s.pre) { await send("Page.navigate", { url: "about:blank" }); }
    await send("Page.navigate", { url: s.url });
    await sleep(s.wait ?? 3500);
    if (s.eval) { await evalJs(s.eval); await sleep(700); }
    for (const c of s.click || []) {
      const ok = await evalJs(`(() => { const t=${JSON.stringify(c)}; let el;
        if (t.startsWith('text:')) { const want=t.slice(5); el=[...document.querySelectorAll('button,a,label,summary,[role=button]')].find(e=>e.textContent.trim().includes(want)); }
        else el=document.querySelector(t);
        if (!el) return false; el.scrollIntoView({block:'center'}); el.click(); return true; })()`);
      if (!ok) report.push(`${s.name}@${w}x${h}: click target not found: ${c}`);
      await sleep(s.clickWait ?? 700);
    }
    if (s.scroll) { await evalJs(`window.scrollTo(0, ${s.scroll})`); await sleep(300); }
    // overflow probe: anything wider than the viewport
    const of = await evalJs(`(() => { const W=document.documentElement.clientWidth; const out=[];
      if (document.documentElement.scrollWidth > W+1) out.push('page scrollWidth '+document.documentElement.scrollWidth+'>'+W);
      for (const e of document.querySelectorAll('body *')) { const r=e.getBoundingClientRect(); if (r.width>0 && r.right>W+1 && getComputedStyle(e).position!=='fixed') { let p=e.parentElement, clipped=false; while(p){const o=getComputedStyle(p).overflowX; if(o==='auto'||o==='scroll'||o==='hidden'){clipped=true;break;} p=p.parentElement;} if(!clipped) out.push((e.className||e.tagName)+' right='+Math.round(r.right)); } if (out.length>6) break; }
      return out; })()`);
    if (of && of.length) report.push(`${s.name}@${w}x${h}: overflow: ${of.join(" | ")}`);
    const shot = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: Boolean(s.full) });
    const file = join(outDir, `${s.name}-${w}x${h}.png`);
    writeFileSync(file, Buffer.from(shot.result.data, "base64"));
    console.log("saved", file);
  }
}
writeFileSync(join(outDir, "overflow-report.txt"), report.join("\n") + "\n");
console.log(report.join("\n") || "no overflow");
ws.close(); chrome.kill();
