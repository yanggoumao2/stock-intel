// Evaluate an expression in the app's WebView over the DevTools protocol (debug builds only).
const list = await (await fetch("http://127.0.0.1:9222/json")).json();
const page = list.find((p) => p.type === "page");
if (!page) { console.log("no page", JSON.stringify(list)); process.exit(1); }
const ws = new WebSocket(page.webSocketDebuggerUrl);
ws.onopen = () => ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression: process.argv[2], returnByValue: true } }));
ws.onmessage = (m) => { console.log(page.url, "=>", JSON.stringify(JSON.parse(m.data).result?.result?.value)); ws.close(); };
