// ダウンロードのボタンを、GitHub の最新のリリースに合わせる。
// ボタンのリンクは最初から「最新のリリースのページ」(releases/latest)なので、
// ここが動かなくても(GitHub に届かない・回数の上限など)最新版にはたどり着ける。
(function () {
  var REPO = "compact-git/multi-frost-server";
  var KEY = "mfs-latest-release-v2";
  // data-dl の値でキットを選ぶ(空は Multi)。リリースには Multi・IRL・MC・Patrol の準備ツールが並ぶ
  var PREFIX = { "": "multi-frost-server", multi: "multi-frost-server", irl: "irl-frost-server",
    mc: "mc-frost-server", patrol: "patrol-frost-server" };

  function apply(r) {
    if (!r || !r.tag || !r.urls) return;
    document.querySelectorAll("[data-dl]").forEach(function (a) {
      var u = r.urls[PREFIX[a.getAttribute("data-dl") || ""] || "multi-frost-server"];
      if (u) a.href = u;
    });
    document.querySelectorAll("[data-ver]").forEach(function (e) { e.textContent = r.tag; });
    document.querySelectorAll("[data-dlinfo]").forEach(function (e) {
      e.textContent = "最新版 " + r.tag;
    });
  }

  var cached = null;
  try { cached = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { cached = null; }
  if (cached) apply(cached);
  if (cached && Date.now() - cached.t < 30 * 60 * 1000) return;   // 30 分は聞き直さない

  fetch("https://api.github.com/repos/" + REPO + "/releases/latest", { headers: { Accept: "application/vnd.github+json" } })
    .then(function (res) { if (!res.ok) throw new Error(res.status); return res.json(); })
    .then(function (j) {
      var urls = {};
      (j.assets || []).forEach(function (a) {
        var m = /^([a-z]+-frost-server)-sd-setup.*\.zip$/i.exec(a.name);
        if (m) urls[m[1].toLowerCase()] = a.browser_download_url;
      });
      var r = { tag: j.tag_name, date: j.published_at, urls: urls, t: Date.now() };
      try { localStorage.setItem(KEY, JSON.stringify(r)); } catch (e) { /* 保存できなくてもよい */ }
      apply(r);
    })
    .catch(function () { /* releases/latest のリンクのまま */ });
})();

// コマンドをワンボタンでコピーする(data-copy="コピーする要素の id")
(function () {
  function fallback(text) {
    var t = document.createElement("textarea");
    t.value = text; t.setAttribute("readonly", ""); t.style.position = "fixed"; t.style.opacity = "0";
    document.body.appendChild(t); t.select();
    try { document.execCommand("copy"); } catch (e) { /* 選んだ状態のまま。手でコピーできる */ }
    document.body.removeChild(t);
  }
  document.querySelectorAll("[data-copy]").forEach(function (b) {
    b.addEventListener("click", function () {
      var el = document.getElementById(b.getAttribute("data-copy"));
      if (!el) return;
      var text = el.textContent.trim();
      var done = function () {
        var m = b.parentNode.querySelector("[data-copied]");
        if (m) { m.hidden = false; setTimeout(function () { m.hidden = true; }, 2000); }
      };
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, function () { fallback(text); done(); });
      else { fallback(text); done(); }
    });
  });
})();
