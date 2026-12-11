// ダウンロードのボタンを、GitHub の最新のリリースに合わせる。
// ボタンのリンクは最初から「最新のリリースのページ」(releases/latest)なので、
// ここが動かなくても(GitHub に届かない・回数の上限など)最新版にはたどり着ける。
(function () {
  var REPO = "compact-git/multi-frost-server";
  var KEY = "mfs-latest-release";

  function apply(r) {
    if (!r || !r.tag) return;
    document.querySelectorAll("[data-dl]").forEach(function (a) { if (r.url) a.href = r.url; });
    document.querySelectorAll("[data-ver]").forEach(function (e) { e.textContent = r.tag; });
    document.querySelectorAll("[data-dlinfo]").forEach(function (e) {
      var d = r.date ? new Date(r.date) : null;
      e.textContent = "最新版 " + r.tag + (d ? "(" + d.getFullYear() + "年" + (d.getMonth() + 1) + "月" + d.getDate() + "日)" : "")
        + (r.name ? " ・ " + r.name : "");
    });
  }

  var cached = null;
  try { cached = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { cached = null; }
  if (cached) apply(cached);
  if (cached && Date.now() - cached.t < 30 * 60 * 1000) return;   // 30 分は聞き直さない

  fetch("https://api.github.com/repos/" + REPO + "/releases/latest", { headers: { Accept: "application/vnd.github+json" } })
    .then(function (res) { if (!res.ok) throw new Error(res.status); return res.json(); })
    .then(function (j) {
      var asset = (j.assets || []).filter(function (a) { return /sd-setup.*\.zip$/i.test(a.name); })[0];
      var r = { tag: j.tag_name, date: j.published_at, url: asset ? asset.browser_download_url : "",
        name: asset ? asset.name : "", t: Date.now() };
      try { localStorage.setItem(KEY, JSON.stringify(r)); } catch (e) { /* 保存できなくてもよい */ }
      apply(r);
    })
    .catch(function () { /* releases/latest のリンクのまま */ });
})();
