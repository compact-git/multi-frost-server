// 画面の色(標準 / 自動 / ダーク / ライト。「自動」は端末の設定に合わせてダークかライト)。この端末のブラウザごとに覚える。描く前に当てて、ちらつかないように <head> で読む
(function () {
  var KEY = "mfs-theme";
  function get() { try { return localStorage.getItem(KEY) || "std"; } catch (e) { return "std"; } }
  function apply(v) {
    document.documentElement.setAttribute("data-theme", v);
    var light = v === "light" || (v === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches);
    var m = document.querySelector('meta[name="theme-color"]');
    var dark = v === "dark" || (v === "auto" && !light);
    if (m) m.setAttribute("content", light ? "#eaf1f7" : dark ? "#070f17" : "#0d1b28");
  }
  window.mfsTheme = {
    get: get,
    set: function (v) { try { localStorage.setItem(KEY, v); } catch (e) { /* 覚えられなくても、今は当てる */ } apply(v); }
  };
  apply(get());
  if (window.matchMedia) {
    var mq = matchMedia("(prefers-color-scheme: light)");
    var re = function () { if (get() === "auto") apply("auto"); };   // 端末の設定が変わったら追いかける
    if (mq.addEventListener) mq.addEventListener("change", re); else if (mq.addListener) mq.addListener(re);
  }
})();
