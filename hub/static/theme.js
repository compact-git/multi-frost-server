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
  var ORDER = ["std", "auto", "dark", "light"], ICON = {std: "🎨", auto: "🌓", dark: "🌙", light: "☀️"};
  function set(v) {
    try { localStorage.setItem(KEY, v); } catch (e) { /* 覚えられなくても、今は当てる */ }
    apply(v);
    try { window.dispatchEvent(new CustomEvent("mfs-theme", {detail: v})); } catch (e) { /* 古いブラウザ */ }
  }
  window.mfsTheme = {
    get: get,
    set: set,
    // ワンボタンで 標準 → 自動 → ダーク → ライト → 標準… と切り替える
    cycle: function () { var v = ORDER[(ORDER.indexOf(get()) + 1) % ORDER.length]; set(v); return v; },
    // ボタンに今の色のアイコンと名前(title)を出し、押すと次へ。names: {std: "標準", ...}
    bindButton: function (btn, names, label) {
      if (!btn) return;
      var show = function () {
        var v = get(), n = (names && names[v]) || v;
        btn.textContent = ICON[v] || "🎨";
        btn.title = (label ? label + ": " : "") + n;
        btn.setAttribute("aria-label", btn.title);
      };
      btn.onclick = function () { window.mfsTheme.cycle(); };
      window.addEventListener("mfs-theme", show);
      show();
    }
  };
  apply(get());
  if (window.matchMedia) {
    var mq = matchMedia("(prefers-color-scheme: light)");
    var re = function () { if (get() === "auto") apply("auto"); };   // 端末の設定が変わったら追いかける
    if (mq.addEventListener) mq.addEventListener("change", re); else if (mq.addListener) mq.addListener(re);
  }
})();
