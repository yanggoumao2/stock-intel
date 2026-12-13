"use strict";
(function () {
  var S = window.StockIntelShell;
  var $ = function (id) { return document.getElementById(id); };
  var EVERY = 15;
  var TEXT = {
    offline: {
      title: "服务器暂时不可用",
      why: []
    },
    cert: {
      title: "证书无效，已停止连接",
      why: []
    },
    unreachable: {
      title: "连接失败",
      why: ["请检查网络和服务器地址"]
    }
  };
  if (!S) { $("title").textContent = "内部错误，请重新打开软件"; return; }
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
