"use strict";
(function () {
  var S = window.StockIntelShell;
  var $ = function (id) { return document.getElementById(id); };
  var EVERY = 15;
  var TEXT = {
    offline: {
      title: "服务器暂时不可用",
      why: ["服务器能连上，但后面的数据服务器可能在休眠或重启。", "通常过一会儿会自己恢复，这里会自动重试。"]
    },
    cert: {
      title: "安全证书无效，已停止连接",
      why: ["这个地址的 https 证书无效或已过期。为了保护你的账号，软件不会继续连接。", "请联系给你软件的人确认地址，或点“换服务器”。"]
    },
    unreachable: {
      title: "暂时连不上服务器",
      why: ["服务器那台电脑休眠或关机了。", "这台电脑的网络断了。", "服务器地址换了（点“换服务器”修改）。"]
    }
  };
  if (!S) { $("title").textContent = "内部错误：外壳接口不可用，请重新打开软件"; return; }
  var left = EVERY;
  var timer = null;
  function tick() {
    left -= 1;
    if (left <= 0) { stop(); $("countdown").textContent = "正在重试 …"; S.retry(); return; }
    $("countdown").textContent = left + " 秒后自动重试";
  }
  function stop() { if (timer) { clearInterval(timer); timer = null; } }
  S.info().then(function (i) {
    if (!i) return;
    var e = i.error || { reason: "unreachable" };
    var t = TEXT[e.reason] || TEXT.unreachable;
    $("title").textContent = t.title;
    document.title = "股票情报 · " + t.title;
    $("cur").textContent = i.server || "未设置";
    $("why").innerHTML = "";
    t.why.forEach(function (w) { var li = document.createElement("li"); li.textContent = w; $("why").appendChild(li); });
    var d = [e.code != null ? "代码 " + e.code : "", e.desc || "", e.url || ""].filter(Boolean).join("  ");
    $("more").hidden = !d;
    $("detail").textContent = d;
    if (e.reason !== "cert") {
      $("countdown").textContent = left + " 秒后自动重试";
      timer = setInterval(tick, 1000);
    }
  });
  $("retry").addEventListener("click", function () { stop(); $("countdown").textContent = "正在重试 …"; S.retry(); });
  $("change").addEventListener("click", function () { stop(); location.href = "setup.html"; });
})();
