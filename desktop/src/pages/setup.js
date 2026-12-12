"use strict";
(function () {
  var S = window.StockIntelShell;
  var $ = function (id) { return document.getElementById(id); };
  var REASONS = {
    unreachable: "⚠ 连不上这个地址。请检查地址有没有写错，或者服务器那台电脑有没有开着。",
    offline: "⚠ 服务器能连上，但网站暂时不可用（数据服务器可能在休眠）。可以稍后再试。",
    cert: "⚠ 这个地址的安全证书无效，为了安全不能连接。请向管理员确认地址。",
    notours: "⚠ 这个地址能打开，但它不是股票情报服务器。"
  };
  function status(text, kind) {
    var el = $("status");
    el.textContent = text || "";
    el.className = "status" + (kind ? " " + kind : "");
  }
  function detail(text) {
    $("more").hidden = !text;
    $("detail").textContent = text || "";
  }
  function isHttp(v) { return /^\s*http:\/\//i.test(v); }
  function showInsecure() {
    var v = $("url").value;
    var privateish = /^\s*(http:\/\/)?(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)/i.test(v);
    $("insecure").hidden = !(isHttp(v) || (privateish && !/^\s*https:/i.test(v)));
  }
  function renderRecent(list, current) {
    var ul = $("recent");
    ul.innerHTML = "";
    (list || []).forEach(function (o) {
      var li = document.createElement("li");
      var pick = document.createElement("button");
      pick.type = "button";
      pick.className = "pick";
      pick.textContent = o + (o === current ? "（当前）" : "");
      pick.addEventListener("click", function () { $("url").value = o; showInsecure(); $("url").focus(); });
      var del = document.createElement("button");
      del.type = "button";
      del.className = "del ghost";
      del.title = "从列表中删除";
      del.textContent = "✕";
      del.addEventListener("click", function () { S.forget(o).then(function (l) { renderRecent(l, current); }); });
      li.appendChild(pick);
      li.appendChild(del);
      ul.appendChild(li);
    });
    ul.hidden = !list || list.length === 0;
  }
  if (!S) { status("内部错误：外壳接口不可用，请重新打开软件。", "warn"); return; }
  S.info().then(function (i) {
    if (!i) return;
    $("ver").textContent = " 电脑版 " + i.version;
    if (i.server) {
      $("title").textContent = "切换服务器";
      $("url").value = i.server;
      $("back").hidden = false;
    }
    renderRecent(i.recent, i.server);
    showInsecure();
  });
  $("url").addEventListener("input", showInsecure);
  $("back").addEventListener("click", function () { S.back(); });
  var busy = false;
  $("f").addEventListener("submit", function (e) {
    e.preventDefault();
    if (busy) return;
    busy = true;
    $("go").disabled = true;
    detail("");
    status("正在检查 …", "");
    S.check($("url").value).then(function (r) {
      if (!r) { status("内部错误，请重新打开软件。", "warn"); return; }
      if (!r.ok) {
        status(r.reason === "invalid" ? "⚠ " + r.error : (REASONS[r.reason] || REASONS.unreachable), "warn");
        detail(r.detail ? (r.origin || "") + "  " + r.detail : "");
        return;
      }
      status("✓ 已连上，正在打开 …", "ok");
      return S.connect(r.origin);
    }).catch(function (err) {
      status(REASONS.unreachable, "warn");
      detail(String(err));
    }).then(function () { busy = false; $("go").disabled = false; });
  });
  $("url").focus();
})();
