"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtBytes = n => { if (n == null) return "-"; const u = ["B","KB","MB","GB","TB"]; let i = 0; while (n >= 1024 && i < 4) { n /= 1024; i++; } return n.toFixed(i ? 1 : 0) + u[i]; };
const host = location.hostname;
const ICONS = {vpn:"🛡", adblock:"🚫", nas:"🗄", tv:"📺", media:"🎞", cloud:"☁", radio:"📻", game:"🎮", audio:"🔊", music:"🎵", irl:"📡", patrol:"📮", immich:"🖼", assistant:"🤖", minecraft:"⛏", tunnel:"🌐", ddns:"🔁"};
let STATUS = null;

async function api(path, opt = {}) {
  const o = {method: opt.method || "GET", headers: {"X-MFS": "1"}, credentials: "same-origin", cache: "no-store"};
  if (opt.body !== undefined) {
    if (opt.raw) { o.body = opt.body; o.headers["Content-Type"] = "application/octet-stream"; }
    else { o.body = JSON.stringify(opt.body); o.headers["Content-Type"] = "application/json"; }
    if (o.method === "GET") o.method = "POST";
  }
  const r = await fetch(path, o);
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 && !path.startsWith("/api/login")) { boot(); throw new Error("login"); }
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
const post = (p, b = {}) => api(p, {method: "POST", body: b});
function toast(msg) { alert(msg); }

// ------------------------------------------------------------ 認証
// ネットワーク設定の確定待ち(ログイン前の画面にも出す。新しいアドレスで開けた画面から確定する)
let netbarTimer = null;
function showNetBar(np) {
  const bar = $("#netbar");
  clearInterval(netbarTimer);
  if (!np || !np.pending) { bar.classList.add("hidden"); return; }
  let left = np.left;
  const draw = () => {
    if (left <= 0) { bar.classList.add("hidden"); clearInterval(netbarTimer); return; }
    bar.classList.remove("hidden");
    bar.innerHTML = `<div><b>${t("nb_title")}</b> <span>(${t("ip_left")} ${left}${t("ip_sec")})</span><br><span>${t("nb_desc")}</span></div>
      <button id="nb-go">${t("nb_confirm")}</button>`;
    $("#nb-go").onclick = async () => {
      try { await post("/api/net/confirm", {}); clearInterval(netbarTimer); bar.classList.add("hidden"); toast(t("ip_confirmed")); }
      catch (e) { toast(e.message); }
    };
  };
  draw(); netbarTimer = setInterval(() => { left--; draw(); }, 1000);
}

async function boot() {
  const me = await api("/api/me");
  pickLang(me.lang);
  if (!new URLSearchParams(location.search).get("netconfirm")) showNetBar(me.net_pending);
  $("#ver").textContent = (me.kit_name || window.MFS_NAME || "Multi Frost Server") + " v" + (me.kit || "?") + " — © compact";
  BOOT_KIT = BOOT_KIT || me.kit;
  if (me.logged_in) {
    $("#auth").classList.add("hidden"); $("#main").classList.remove("hidden"); $("#tabs").classList.remove("hidden"); $("#hd-family").classList.remove("hidden");
    await refresh(); startActivity(); if (location.hash === "#radio") showPage("radio");
    const jid = new URLSearchParams(location.search).get("job"); if (jid) showJob(jid);
    return;
  }
  $("#main").classList.add("hidden"); $("#tabs").classList.add("hidden"); $("#hd-family").classList.add("hidden"); $("#auth").classList.remove("hidden");
  const setup = me.setup;
  $("#auth-title").textContent = t(setup ? "setup_title" : "login_title");
  $("#auth-desc").textContent = t(setup ? "setup_desc" : "login_desc");
  $("#auth-pw").placeholder = t("pw"); $("#auth-pw2").placeholder = t("pw2");
  $("#auth-pw2").classList.toggle("hidden", !setup);
  $("#auth-go").textContent = t("go");
  $("#auth-go").onclick = async () => {
    $("#auth-err").textContent = "";
    const pw = $("#auth-pw").value;
    try {
      if (setup) {
        if (pw !== $("#auth-pw2").value) { $("#auth-err").textContent = t("pw_mismatch"); return; }
        await post("/api/setup", {password: pw});
      } else await post("/api/login", {password: pw});
      $("#auth-pw").value = $("#auth-pw2").value = "";
      boot();
    } catch (e) { $("#auth-err").textContent = e.message; }
  };
  $("#auth-pw").onkeydown = e => { if (e.key === "Enter" && !setup) $("#auth-go").click(); };
}

// ------------------------------------------------------------ タブ
// ラジオはタブではなく、ホームのラジオのカードの「開く」から開く(#radio で直接開ける)
function showPage(name) {
  document.querySelectorAll("#tabs button[data-tab]").forEach(x => x.classList.toggle("on", x.dataset.tab === name));
  document.querySelectorAll("[data-page]").forEach(p => p.classList.toggle("hidden", p.dataset.page !== name));
  if (name === "radio") { if (location.hash !== "#radio") history.replaceState(null, "", "#radio"); loadRadio(); window.scrollTo(0, 0); }
  else { clearInterval(piTimer); clearInterval(gameTimer); if (location.hash === "#radio") history.replaceState(null, "", location.pathname + location.search); }
}
$("#radio-back").onclick = () => showPage("home");
window.addEventListener("hashchange", () => { if (location.hash === "#radio") showPage("radio"); });
let BOOT_KIT = null;
// タブを開くたびに、最新の状態で描き直す(キットが更新されていたら、画面のファイルごと読み直す)
async function freshTab(name) {
  try {
    const me = await api("/api/me");
    if (BOOT_KIT && me.kit && me.kit !== BOOT_KIT) { location.reload(); return false; }
  } catch (e) { /* そのまま */ }
  if (name === "home") refresh().catch(() => {});
  return true;
}
document.querySelectorAll("#tabs button[data-tab]").forEach(b => b.onclick = async () => {
  showPage(b.dataset.tab);
  if (!(await freshTab(b.dataset.tab))) return;
  const PI = (window.MFS_PLAT || "pi") === "pi", MULTI = (window.MFS_ED || "multi") === "multi";
  if (b.dataset.tab === "storage") { if (PI) loadMigrate(); loadStorageFeatures(); loadStorage(); if (MULTI) loadCloud(); }
  if (b.dataset.tab === "settings") { if (PI) { loadLink(); loadIp(); loadDns(); loadWifi(); loadHealth(); } loadUpdate(); if (MULTI) { loadFamilySet(); loadOutside(); } if (!window._conInit) { window._conInit = true; initTerm(); } }
});

// ------------------------------------------------------------ ジョブ
function showJob(id, after) {
  $("#job").classList.remove("hidden");
  $("#job-log").textContent = "";
  let timer;
  const tick = async () => {
    try {
      const j = await api("/api/jobs/" + id);
      $("#job-title").textContent = j.title;
      $("#job-state").textContent = t(j.state === "running" ? "running" : j.state === "done" ? "done" : "error");
      $("#job-state").className = "chip " + (j.state === "done" ? "ok" : j.state === "error" ? "ng" : "warn");
      const pre = $("#job-log"); const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 20;
      pre.textContent = j.log.join("\n"); if (atEnd) pre.scrollTop = pre.scrollHeight;
      if (j.state === "running") timer = setTimeout(tick, 1500); else { refresh(); after && after(j); }
    } catch (e) { timer = setTimeout(tick, 3000); }
  };
  $("#job-close").onclick = () => { clearTimeout(timer); $("#job").classList.add("hidden"); refresh(); refreshActivity(); };
  tick();
}

// ------------------------------------------------------------ ホーム
async function refresh() {
  STATUS = await api("/api/status");
  const s = STATUS.system;
  const memPct = s.mem_total ? Math.round(s.mem_used / s.mem_total * 100) : 0;
  const diskPct = s.disk_total ? Math.round(s.disk_used / s.disk_total * 100) : 0;
  $("#sys").innerHTML = `
    <div><span>${t("sys_model")}</span><b style="font-size:14px">${esc(s.model)}</b></div>
    <div><span>${t("sys_temp")}</span><b>${s.temp ?? "-"}℃</b></div>
    <div><span>${t("sys_load")}</span><b>${s.load != null ? s.load.toFixed(2) : "-"}</b></div>
    <div><span>${t("sys_mem")}</span><b>${gb(s.mem_used)} / ${gb(s.mem_total)} GB</b> <small class="muted">(${memPct}%)</small><div class="bar-meter"><i style="width:${memPct}%"></i></div></div>
    <div><span>${t("sys_disk")} (${esc(STATUS.data_root)})</span><b>${fmtBytes(s.disk_total - s.disk_used)}</b><div class="bar-meter"><i style="width:${diskPct}%"></i></div></div>
    <div><span>${t("sys_ip")}</span><b style="font-size:14px">${esc((s.ips || []).slice(0, 2).join(" "))}</b></div>
    ${s.boot_sd ? `<div style="grid-column:1/-1" class="muted">⚠ ${t("sd_warn")} <a href="#" data-gomig>${t("mg_go")}</a></div>` : ""}
    ${healthNote(STATUS.health)}`;
  UI = Object.assign({packed: true, fold_off: false, order: [], hidden: []}, STATUS.ui || {});
  const mods = sortedModules();
  // 描き直しても、保存していない変更があるカードはそのまま残し、ほかのカードは開いていた欄を開いたままにする
  const keep = {}, opens = {};
  document.querySelectorAll("#mods .card").forEach(c => {
    if (c.querySelector(".dirtybar")) keep[c.dataset.id] = c;
    else opens[c.dataset.id] = [...c.querySelectorAll("details")].map(d => d.open);
  });
  const items = layoutItems(REORDER);
  $("#mods").innerHTML = items.map((x, i) => isHead(x) ? headHtml(x, i)
    : cardHtml(STATUS.modules.find(m => m.id === x)).replace('class="panel card ', `data-pos="${i}" class="panel card `)).join("");
  if (REORDER) document.querySelectorAll("#mods .grp-h").forEach(bindHead);
  updateHiddenCount();
  mods.forEach(m => {
    if (!$("#card-" + m.id)) return;   // 隠しているカード
    if (keep[m.id]) { keep[m.id].dataset.pos = $("#card-" + m.id).dataset.pos; $("#card-" + m.id).replaceWith(keep[m.id]); return; }
    bindCard(m);
    const o = opens[m.id], ds = [...$("#card-" + m.id).querySelectorAll("details")];
    if (o && o.length === ds.length) ds.forEach((d, i) => { if (o[i] && !d.open) d.open = true; });
  });
  $("#ui-packed").checked = !!UI.packed; $("#ui-fold").checked = !!UI.fold_off;
  applyCardLayout();
  $("#root-path").value = STATUS.data_root;
}

const gb = n => n == null ? "-" : (n / 1073741824).toFixed(1);   // GB(小数 1 桁)
function link(port, path = "") { return `${location.protocol}//${host}:${port}${path}`; }
// 開き方の判断:IP アドレスや .local で開いているときは「家の中」、ドメイン名(Cloudflare Tunnel など)のときは「外から」
const IS_LAN_HOST = /^(\d{1,3}(\.\d{1,3}){3}|\[?[0-9a-f:]+\]?|localhost|[^.]+|.+\.local|.+\.lan|.+\.home\.arpa)$/i.test(host);
const MOD_TARGET = {cloud: "cloud", media: "media", tv: "tv"};   // 機能 → Tunnel の行き先
function lanIp() {
  const ips = ((STATUS && STATUS.system && STATUS.system.ips) || []).filter(x => /^\d+\.\d+\.\d+\.\d+$/.test(x));
  return ips.find(x => /^(192\.168|10)\./.test(x)) || ips.find(x => !/^172\.(1[6-9]|2\d|3[01])\./.test(x)) || ips[0] || "";
}
// 家族向けのページのアドレス:Pi の IP アドレスで作る(ホスト名 ○○.local は VPN 越しの Android などで引けないため)
function famUrl() {
  const ip = lanIp();
  const port = location.port && IS_LAN_HOST ? ":" + location.port : "";
  return ip ? `http://${ip}${port}/family` : IS_LAN_HOST ? `${location.protocol}//${location.host}/family` : `http://${location.hostname}/family`;
}
function tunnelHostFor(mid) {
  const tn = STATUS && STATUS.modules.find(x => x.id === "tunnel");
  const rows = (tn && tn.settings && Array.isArray(tn.settings.hosts)) ? tn.settings.hosts : [];
  const r = rows.find(x => x.target === MOD_TARGET[mid]);
  return r ? r.host : "";
}
// カードの「開く」:家の中では IP:ポート、外からは Tunnel の公開ホスト名。外から開けない機能は押せない表示にして、家の中用のリンクを添える
function openLinks(m) {
  if (!m.enabled || !m.port) return "";
  const path = m.path || "";
  if (IS_LAN_HOST) return `<a href="${link(m.port, path)}" target="_blank" rel="noopener">${t("open")} ↗</a>`;
  const th = tunnelHostFor(m.id), ip = lanIp();
  const home = ip ? `<a href="http://${ip}:${m.port}${path}" target="_blank" rel="noopener" class="muted" title="${t("open_home_d")}">${t("open_home")} ↗</a>` : "";
  const video = ["media", "tv"].includes(m.id);   // 動画は Cloudflare の規約で制限があるので、外からは VPN をすすめる
  const note = txt => `<span class="muted" style="font-size:12px;flex-basis:100%">${txt}</span>`;
  if (th) return `<a href="https://${th}${path}" target="_blank" rel="noopener">${t("open")} ↗</a>${home}${video ? note(t("open_video_vpn")) : ""}`;
  const why = t(video ? "open_video_out" : MOD_TARGET[m.id] ? "open_no_tunnel" : "open_lan_only");
  return `<button disabled title="${esc(why)}">${t("open")}</button>${home}${note(why)}`;
}

// ------------------------------------------------------------ カードの並び順・詰め方
let UI = {packed: true, fold_off: false, order: [], hidden: []};
let REORDER = false;
const UNFOLD = new Set();   // たたんだカードのうち、一時的に開いたもの
// 見出し(グループ)つきの初期の並び。"h:@キー" は決まった見出し(言語に合わせて出す)、"h:文字" は利用者が付けた見出し
const DEFAULT_LAYOUT = ["h:@g_storage", "nas", "vpn",
  "h:@g_enjoy", "music", "media", "immich", "cloud",
  "h:@g_broadcast", "radio", "tv",
  "h:@g_protect", "adblock", "patrol",
  "h:@g_play", "game", "minecraft", "irl",
  "h:@g_addon", "audio", "assistant",
  "h:@g_backstage", "tunnel"];
const isHead = x => typeof x === "string" && x.startsWith("h:");
const headText = x => x.startsWith("h:@") ? t(x.slice(3)) : x.slice(2);
// 並び(カードと見出し)。並べ替えていなければ、Multi は見出しつきの初期の並び
function layoutItems(all) {
  const ids = STATUS.modules.map(m => m.id);
  let base = (UI.order && UI.order.length) ? UI.order : ((window.MFS_ED || "multi") === "multi" ? DEFAULT_LAYOUT : []);
  base = base.filter(x => isHead(x) || ids.includes(x));
  const items = base.concat(ids.filter(id => !base.includes(id)));
  if (all) return items;
  // 並べ替えのとき以外は、隠したカード・見出しを出さず、下にカードがない見出しも出さない
  const vis = items.filter(x => !isHidden(x));
  return vis.filter((x, i) => !isHead(x) || (i + 1 < vis.length && !isHead(vis[i + 1])));
}
// 隠す:並びの中の場所は覚えたまま、ホームに出さない(機能は止めない)。並べ替えのときは薄く出して、また表示できる
const isHidden = x => (UI.hidden || []).includes(x);
function setHidden(key, on) {
  const h = (UI.hidden || []).filter(x => x !== key);
  if (on) h.push(key);
  // 初期の並びのままでも、隠したものの場所を覚えるため、いまの並びを保存する
  saveUi({hidden: h, order: layoutItems(true)}); redrawCards();
}
function hiddenCounts() {
  const items = layoutItems(true);
  return {cards: items.filter(x => !isHead(x) && isHidden(x)).length, heads: items.filter(x => isHead(x) && isHidden(x)).length};
}
function updateHiddenCount() {
  const el = $("#ui-hidden"); if (!el) return;
  const c = hiddenCounts();
  el.classList.toggle("hidden", REORDER || !(c.cards + c.heads));
  el.textContent = t("ui_hidden_n").replace("{n}", c.cards) + (c.heads ? t("ui_hidden_h").replace("{n}", c.heads) : "");
}
const hideBtn = key => `<button data-hide title="${t(isHidden(key) ? "ui_show" : "ui_hide")}" class="${isHidden(key) ? "hideon" : ""}">${isHidden(key) ? t("ui_show_b") : t("ui_hide_b")}</button>`;
function sortedModules() {
  return layoutItems(true).filter(x => !isHead(x)).map(id => STATUS.modules.find(m => m.id === id));
}
function saveUi(part) { Object.assign(UI, part); post("/api/ui", part).catch(e => toast(e.message)); }
function cardFolded(m) { return REORDER || (UI.fold_off && !m.enabled && !UNFOLD.has(m.id)); }
// 詰めて並べる: カードを、いちばん短い列へ順に入れていく(左上から読む順は保つ)
function applyCardLayout() {
  // 並べ直すとブラウザは入力中の欄からフォーカスを外すので、覚えておいて戻す
  const fe = document.activeElement, inMods = fe && fe.closest && fe.closest("#mods");
  let sel = null;
  try { if (inMods && fe.selectionStart != null) sel = [fe.selectionStart, fe.selectionEnd]; } catch (e) { /* 選択のない欄 */ }
  layoutCards();
  if (inMods && document.activeElement !== fe) {
    fe.focus({preventScroll: true});
    try { if (sel) fe.setSelectionRange(sel[0], sel[1]); } catch (e) { /* 同上 */ }
  }
}
function layoutCards() {
  const box = $("#mods");
  LAST_COLS = colCount();
  // 並び順どおり(見出しとカード)に平らに並べ直してから、詰めるときは見出しごとに列を作る
  const items = [...box.querySelectorAll(".card, .grp-h")].sort((a, b) => (+a.dataset.pos) - (+b.dataset.pos));
  box.querySelectorAll(".mseg").forEach(c => c.remove());
  items.forEach(c => box.appendChild(c));
  const packed = UI.packed && !REORDER && LAST_COLS > 1;
  box.classList.toggle("packed", packed);
  if (!packed) return;
  const n = LAST_COLS;
  let cols = null;
  items.forEach(el => {
    if (el.classList.contains("grp-h")) { box.appendChild(el); cols = null; return; }
    if (!cols) {
      const seg = document.createElement("div"); seg.className = "mseg"; box.appendChild(seg);
      cols = Array.from({length: n}, () => { const d = document.createElement("div"); d.className = "mcol"; seg.appendChild(d); return d; });
    }
    cols.reduce((a, b) => (b.offsetHeight < a.offsetHeight ? b : a)).appendChild(el);
  });
}
let layoutTimer = null;
// 幅が変わって列の数が変わるときだけ並べ直す(スマホでキーボードが出たときなどは並べ直さない)
const colCount = () => Math.max(1, Math.floor(($("#mods").clientWidth + 16) / (320 + 16)));
let LAST_COLS = 0;
window.addEventListener("resize", () => { clearTimeout(layoutTimer); layoutTimer = setTimeout(() => { if (colCount() !== LAST_COLS) applyCardLayout(); }, 200); });
// カードも見出しも、並びの中の 1 つとして動かす(見出しをまたぐと、となりのグループに移る)
function moveItem(key, delta) {
  const order = layoutItems(true);
  const i = order.indexOf(key), j = i + delta;
  if (i < 0 || j < 0 || j >= order.length) return;
  [order[i], order[j]] = [order[j], order[i]];
  saveUi({order}); redrawCards();
}
const moveCard = moveItem;
// 外から使うことの多い機能で、外から使う道(VPN・Cloudflare Tunnel)がまだないとき、案内を 1 行出す
function outsideHint(m) {
  const o = m.outside;
  if (!o || !m.enabled || o.vpn || (o.tunnel || []).length) return "";
  return `<p class="outside-hint">🌐 ${t("oh_line")} <a href="#" data-goto="vpn">VPN</a>(${t("oh_rec")}) / <a href="#" data-goto="tunnel">Cloudflare Tunnel</a></p>`;
}
document.addEventListener("click", e => {
  const a = e.target.closest("[data-goto]");
  if (!a) return;
  e.preventDefault();
  const id = a.dataset.goto;
  if (id === "outside") { document.querySelector('#tabs button[data-tab="settings"]').click(); setTimeout(() => $("#outside-panel").scrollIntoView({behavior: "smooth"}), 100); return; }
  document.querySelector('#tabs button[data-tab="home"]').click();
  const c = $("#card-" + id);
  if (!c) { toast(t("ui_goto_hidden")); return; }
  if (c) { c.scrollIntoView({behavior: "smooth", block: "start"}); c.classList.add("flash"); setTimeout(() => c.classList.remove("flash"), 1600); }
});
// 設定タブの「家の外から使う」:VPN・Cloudflare Tunnel・公開しているもの をまとめて見せる
function loadOutside() {
  const box = $("#outside");
  if (!box || !STATUS) return;
  const get = id => STATUS.modules.find(m => m.id === id) || {};
  const vpn = get("vpn"), tun = get("tunnel"), mc = get("minecraft");
  const hosts = ((tun.settings || {}).hosts || []);
  const row = (ok, name, desc, goto) => `<tr><td>${ok ? "✅" : "—"}</td><td><a href="#" data-goto="${goto}">${name}</a></td><td class="muted">${desc}</td></tr>`;
  box.innerHTML = `<p class="muted">${t("os_main")}</p>
    <table class="ostable"><tr><th></th><th>${t("os_way")}</th><th>${t("os_what")}</th></tr>
    ${row(vpn.enabled, "VPN(VPN Frost SE)", t("os_vpn"), "vpn")}
    ${row(tun.enabled, "Cloudflare Tunnel", tun.enabled && hosts.length ? t("os_tun_on").replace("{h}", hosts.map(h => esc(h.host)).join("、")) : t("os_tun"), "tunnel")}
    ${mc.id ? row(mc.enabled && ((mc.settings || {}).publish || "playit") !== "lan", t("os_mc"), t("os_mc_d"), "minecraft") : ""}</table>
    <p class="muted">${t("os_more")}</p>`;
}
function headHtml(h, pos) {
  const ctl = REORDER ? `<span class="reorder"><span class="grip" title="${t("ui_drag")}">⠿</span>
      <button data-hmv="-1" title="${t("ui_prev")}">◀</button><button data-hmv="1" title="${t("ui_next")}">▶</button>
      <button data-hren title="${t("ui_h_rename")}">✎</button>${hideBtn(h)}<button data-hdel title="${t("ui_h_del")}">✕</button></span>` : "";
  return `<div class="grp-h ${REORDER ? "reordering" : ""} ${REORDER && isHidden(h) ? "is-hidden" : ""}" data-pos="${pos}" data-key="${esc(h)}" ${REORDER ? 'draggable="true"' : ""}><span>${esc(headText(h))}</span>${ctl}</div>`;
}
function redrawCards() {
  const items = layoutItems(REORDER);
  $("#mods").innerHTML = items.map((x, i) => isHead(x) ? headHtml(x, i)
    : cardHtml(STATUS.modules.find(m => m.id === x)).replace('class="panel card ', `data-pos="${i}" class="panel card `)).join("");
  items.forEach(x => { if (!isHead(x)) bindCard(STATUS.modules.find(m => m.id === x)); });
  if (REORDER) document.querySelectorAll("#mods .grp-h").forEach(bindHead);
  $("#ui-h-tools").classList.toggle("hidden", !REORDER);
  updateHiddenCount();
  applyCardLayout();
}
function dropTo(fromKey, toKey) {
  const cur = layoutItems(true);
  const from = cur.indexOf(fromKey), to = cur.indexOf(toKey);
  if (from < 0 || to < 0 || from === to) return;
  const order = cur.filter(x => x !== fromKey);
  order.splice(order.indexOf(toKey) + (from < to ? 1 : 0), 0, fromKey);
  saveUi({order}); redrawCards();
}
function bindHead(el) {
  const key = el.dataset.key;
  el.querySelectorAll("[data-hmv]").forEach(b => b.onclick = () => moveItem(key, +b.dataset.hmv));
  el.querySelector("[data-hren]").onclick = () => {
    const v = prompt(t("ui_h_rename_q"), headText(key));
    if (v === null || !v.trim()) return;
    const nk = "h:" + v.trim().slice(0, 40);
    const order = layoutItems(true).map(x => x === key ? nk : x);
    saveUi({order, hidden: (UI.hidden || []).map(x => x === key ? nk : x)}); redrawCards();
  };
  el.querySelector("[data-hdel]").onclick = () => {
    saveUi({order: layoutItems(true).filter(x => x !== key), hidden: (UI.hidden || []).filter(x => x !== key)}); redrawCards();
  };
  el.querySelector("[data-hide]").onclick = () => setHidden(key, !isHidden(key));
  el.ondragstart = e => { DRAG_ID = key; el.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", key); };
  el.ondragend = () => { el.classList.remove("dragging"); document.querySelectorAll(".dropto").forEach(c => c.classList.remove("dropto")); };
  el.ondragover = e => { if (DRAG_ID && DRAG_ID !== key) { e.preventDefault(); el.classList.add("dropto"); } };
  el.ondragleave = () => el.classList.remove("dropto");
  el.ondrop = e => { e.preventDefault(); const f = DRAG_ID; DRAG_ID = null; dropTo(f, key); };
}
$("#ui-h-add").onclick = () => {
  const v = prompt(t("ui_h_add_q"), "");
  if (v === null || !v.trim()) return;
  saveUi({order: ["h:" + v.trim().slice(0, 40)].concat(layoutItems(true))}); redrawCards();
};
$("#ui-h-reset").onclick = () => {
  if (!confirm(t("ui_h_reset_q"))) return;
  saveUi({order: []}); redrawCards();
};
$("#ui-packed").onchange = e => { saveUi({packed: e.target.checked}); applyCardLayout(); };
$("#ui-fold").onchange = e => { UNFOLD.clear(); saveUi({fold_off: e.target.checked}); redrawCards(); };
$("#ui-hidden").onclick = () => { if (!REORDER) $("#ui-order").click(); };
$("#ui-order").onclick = () => {
  REORDER = !REORDER;
  $("#ui-order").textContent = t(REORDER ? "ui_order_done" : "ui_order");
  $("#ui-order").classList.toggle("on", REORDER);
  $("#ui-order-hint").classList.toggle("hidden", !REORDER);
  redrawCards();
};

// カードの高さをそろえる:長いカードは途中までにして「すべて表示」で 1 枚ずつ広げる(広げるのは同時に 1 枚だけ)
let EXPANDED = null;
const CLAMP_PX = 300;   // 広げたカードを「長い」とみなす本文の高さ(カードの高さは CSS の --cardh)
const clampObs = new ResizeObserver(ents => ents.forEach(e => updateClamp(e.target.closest(".card"))));
function updateClamp(card) {
  if (!card) return;
  const body = card.querySelector(".body"), btn = card.querySelector("[data-more]");
  if (!body || !btn) return;
  const exp = EXPANDED === card.dataset.id, bin = body.querySelector(".bin");
  // 先に広げる/たたむを切り替えてから測る(広げたままの高さで測ると、たたんだあとに「すべて表示」が出なくなる)
  card.classList.toggle("expanded", exp);
  if (!exp) card.dataset.bodyh = body.clientHeight;          // ふつうの大きさのときの本文の高さを覚える
  const std = +card.dataset.bodyh || CLAMP_PX;
  const long = exp ? bin.scrollHeight > std + 4 : bin.scrollHeight > body.clientHeight + 4;
  if (exp && !long) {
    // 欄を閉じるなどして、ふつうの大きさに収まるようになった → ふつうの大きさに戻す(ボタンは出さない)
    EXPANDED = null;
    return updateClamp(card);
  }
  card.classList.toggle("clampable", long && !REORDER);
  btn.classList.toggle("hidden", !long || REORDER || card.classList.contains("folded"));
  btn.textContent = exp ? "▴ " + t("card_less") : "▾ " + t("card_more");
}
function setExpanded(id) {
  EXPANDED = id;
  document.querySelectorAll("#mods .card").forEach(updateClamp);
}
function bindClamp(card) {
  const id = card.dataset.id, btn = card.querySelector("[data-more]");
  if (!btn) return;
  btn.onclick = () => {
    const was = EXPANDED === id;
    setExpanded(was ? null : id);
    if (was) card.scrollIntoView({block: "nearest"});
  };
  // たたんだカードの中で欄を開いたり、入力欄に移ったりしたら、そのカードを広げる
  // (描いたときに最初から開いている欄では広げない。押して開いたときだけ)
  card.addEventListener("click", e => {
    const sum = e.target.closest("summary"), d = sum && sum.parentElement;
    if (!d || d.open || EXPANDED === id) return;
    // 開いた結果、決まった高さに入りきらなくなったら、そのカードを広げる
    setTimeout(() => {
      const body = card.querySelector(".body");
      if (d.open && body.querySelector(".bin").scrollHeight > body.clientHeight + 4) setExpanded(id);
    }, 0);
  });
  // (キーボードで移ったときだけ。マウスで押した瞬間に広げると、押した場所がずれて開けなくなる)
  card.addEventListener("focusin", e => {
    let kb = true; try { kb = e.target.matches(":focus-visible"); } catch (x) { /* 古いブラウザ */ }
    if (kb && card.classList.contains("clampable") && EXPANDED !== id && e.target.closest(".body")) setExpanded(id);
  });
  clampObs.observe(card.querySelector(".bin"));
  clampObs.observe(card.querySelector(".body"));   // 窓の幅が変わったときなど
  updateClamp(card);
}

function cardHtml(m) {
  const running = (m.containers || []).filter(c => c.state === "running").length;
  const total = (m.containers || []).length;
  let chip = m.enabled ? `<span class="chip ok">${t("on")}</span>` : `<span class="chip">${t("off")}</span>`;
  if (m.enabled && total && running < total) chip = `<span class="chip warn">${running}/${total}</span>`;
  const open = m.id === "radio" ? (m.enabled ? `<button data-act="radio-open" class="primary">${t("open")}</button>` : "")
    : openLinks(m);
  const kind = m.kind === "compose"
    ? `<span class="chip kind docker" title="${t("kind_docker_d")}">Docker</span>`
    : `<span class="chip kind system" title="${t("kind_system_d")}">System</span>`;
  const folded = cardFolded(m);
  const ctl = REORDER ? `<span class="reorder"><span class="grip" title="${t("ui_drag")}">⠿</span>
      <button data-mv="-1" title="${t("ui_prev")}">◀</button><button data-mv="1" title="${t("ui_next")}">▶</button>${hideBtn(m.id)}</span>`
    : (UI.fold_off && !m.enabled ? `<button class="fold" data-fold title="${t(folded ? "ui_unfold" : "ui_refold")}">${folded ? "▸" : "▾"}</button>` : "");
  return `<div class="panel card ${folded ? "folded" : ""} ${REORDER ? "reordering" : ""} ${REORDER && isHidden(m.id) ? "is-hidden" : ""} ${EXPANDED === m.id ? "expanded" : ""}" id="card-${m.id}" data-id="${m.id}" ${REORDER ? 'draggable="true"' : ""}>${kind}
    <div class="head"><div class="ico">${ICONS[m.id]}</div>
      <div class="title"><b>${t("m_" + m.id)}</b><span>${t("m_" + m.id + "_d")}</span></div>
      ${REORDER ? ctl : `${ctl}${chip}<label class="switch"><input type="checkbox" ${m.enabled ? "checked" : ""}><span></span></label>`}</div>
    <div class="body"><div class="bin">${outsideHint(m)}${t("howto_" + m.id) !== "howto_" + m.id ? `<details class="howto"><summary>${t("howto")}</summary><div>${t("howto_" + m.id)}</div></details>` : ""}${["tunnel", "vpn", "minecraft"].includes(m.id) ? mcExplain() : ""}${cardBody(m)}${m.data_root ? `<p class="muted" style="margin:6px 0 0">${t("sf_label")}: <code>${esc(m.data_root)}</code>${m.data_custom ? "" : " (" + t("sf_common") + ")"}</p>` : ""}<details class="uninst"><summary>🗑 ${t("un_title")}</summary><div data-uninst></div></details></div></div>
    <button class="more hidden" data-more></button>
    <div class="row">${open}${m.kind === "compose" && m.enabled ? `<span style="flex:1"></span><button data-act="clogs" class="${total && running < total ? "warn" : ""}">${t("c_logs")}</button>` : ""}</div>
    <pre data-clogs class="hidden clogs"></pre></div>`;
}

function cardBody(m) {
  const S = m.settings || {};
  switch (m.id) {
  case "vpn":
    return vpnBody(m);
  case "nas":
    return `${!m.installed ? `<p class="muted">${t("nas_first")}</p>`
        : m.default_pw === "default" ? `<p class="err">⚠ ${t("nas_pw_default")}</p>`
        : m.default_pw === "changed" ? `<p><span class="chip ok">✓ ${t("nas_pw_changed")}</span></p>`
        : `<p class="muted">${t("nas_note")}</p>`}
      ${m.installed ? `<p>${t("nas_ports")}: ${esc((m.web_ports || []).join(", ") || "—")}</p>` : ""}
      ${m.needs_fix ? `<p class="err">⚠ ${t("nas_fix_d")}</p><button data-act="nas-fix">${t("nas_fix")}</button>` : ""}
      ${m.host && !m.host.smb_ok ? `<p class="err">⚠ ${t("nas_host_long").replace("%s", esc(m.host.omv_name && m.host.omv_name.length > m.host.max ? m.host.omv_name : m.host.name)).replace("%n", m.host.max)}</p>
        <p class="row"><input data-hostname value="${esc(m.host.suggest)}" maxlength="${m.host.max}" autocapitalize="off" spellcheck="false" style="max-width:14em">
        <button data-act="host-rename">${t("host_rename")}</button></p>
        <p class="muted">${t("host_rename_d")}</p>` : ""}`;
  case "tv": {
    const c = m.check || {};
    const ok = b => `<span class="chip ${b ? "ok" : "ng"}">${b ? "OK" : "—"}</span>`;
    return `<table>
      <tr><td>${t("tv_tuner")}</td><td>${ok(c.tuner && c.dvb)}${c.tuner ? ` <button data-act="tv-reconnect">${t("tv_reconnect")}</button>` : ""}
        ${c.stuck ? `<div class="tip warn">${t("tv_stuck")}</div>` : ""}</td></tr>
      <tr><td>${t("tv_fw")}</td><td>${ok(c.firmware)} <button data-act="fw-fetch">${t("tv_fw_fetch")}</button>
        <button data-act="fw-file">${t("tv_fw_upload")}</button><input type="file" class="hidden" data-fw></td></tr>
      <tr><td>${t("tv_reader")}</td><td>${ok(c.reader)} ${m.enabled ? `<button data-act="tv-card">${t("tv_cardtest")}</button>` : ""}<div data-tvcard class="muted"></div></td></tr>
      <tr><td>${t("tv_enc")}</td><td>${c.model === "Pi 5" ? t("enc_sw") : t("enc_hw")}</td></tr></table>
      <p class="muted">${t("tv_help")}</p>
      ${m.enabled ? `<button data-act="scan">${t("tv_scan")}</button>` : ""}
      <details><summary>${t("tv_watch")}</summary>
        <p class="muted">${t("tv_watch_d")}</p>
        <label class="chk"><input type="checkbox" data-k="encode_mp4" ${S.encode_mp4 ? "checked" : ""}><span>${t("tv_enc_mp4")}</span></label>
        <p class="muted">${t(c.model === "Pi 5" ? "tv_enc_mp4_d5" : "tv_enc_mp4_d4")}</p>
        <label class="chk"><input type="checkbox" data-k="encode_delete_ts" ${S.encode_delete_ts ? "checked" : ""}><span>${t("tv_enc_del")}</span></label>
        <p class="muted">${t("tv_enc_del_d")}</p>
        <button data-act="save">${t("save")}</button></details>
      ${m.enabled ? `<details data-tvorder><summary>${t("tv_order")}</summary><p class="muted">${t("tv_order_d")}</p><div data-tvchs class="muted">…</div></details>` : ""}
      ${tvPitvSection(m)}
      <details><summary>${t("tv_vlc")}</summary><div class="muted">${t("tv_vlc_d")}</div>
        <a class="btnlink" href="/api/tv/vlc-windows.zip" download>⬇ ${t("tv_vlc_win")}</a></details>
      <details data-adv><summary>${t("tv_adv")}</summary>
        <p class="muted">tuners.yml</p><textarea rows="8" data-f="tuners.yml"></textarea>
        <p class="muted">channels.yml</p><textarea rows="8" data-f="channels.yml"></textarea>
        <button data-act="tvfiles">${t("save")}</button></details>`;
  }
  case "cloud":
    return (m.enabled && m.mobile ? ncMobile(m) : "") + `<details><summary>${t("settings")}</summary>
      <label>${t("cloud_user")}<input data-k="admin_user" value="${esc(S.admin_user)}"></label>
      <label>${t("cloud_pw")}<input data-k="admin_password" type="password" value="${esc(S.admin_password)}"></label>
      <label>${t("cloud_host")}<input data-k="public_host" placeholder="cloud.example.com" value="${esc(S.public_host)}"></label>
      <label class="chk"><input type="checkbox" data-k="show_clouds" ${S.show_clouds === false ? "" : "checked"}><span>${t("cloud_show_clouds")}</span></label>
      <p class="muted">${t("cloud_show_clouds_d")}</p>
      <p class="muted">${t("cloud_note")}</p><button data-act="save">${t("save")}</button></details>`;
  case "adblock": {
    const st = m.stats || {};
    const ups = [["google", "Google"], ["cloudflare", "Cloudflare"], ["quad9", "Quad9"], ["custom", t("ab_custom")]];
    let h = "";
    if (m.enabled && st.running && st.total != null) {
      const paused = st.blocking && st.blocking !== "enabled";
      h += `<table><tr><td>${t("ab_queries")}</td><td>${Number(st.total).toLocaleString()}</td></tr>
        <tr><td>${t("ab_blocked")}</td><td>${Number(st.blocked).toLocaleString()} (${(st.percent || 0).toFixed(1)}%)</td></tr>
        <tr><td>${t("ab_domains")}</td><td>${Number(st.domains || 0).toLocaleString()}</td></tr>
        <tr><td>${t("ab_state")}</td><td><span class="chip ${paused ? "warn" : "ok"}">${t(paused ? "ab_paused" : "ab_on")}</span>${paused && st.timer ? " " + Math.ceil(st.timer / 60) + t("ab_min") : ""}</td></tr></table>
        <div class="row">${paused ? `<button data-act="ab-resume">${t("ab_resume")}</button>` : `<button data-act="ab-pause">${t("ab_pause5")}</button>`}
          <button data-act="ab-lists">${t("ab_update")}</button></div>
        <p class="muted">${t("ab_router").replace("%ip", esc((st.ips || [])[0] || "?"))}</p>`;
    } else if (m.enabled && st.error) {
      h += `<p class="err">${esc(st.error)}</p>`;
    } else if (!m.enabled) {
      h += `<p class="muted">${t("ab_intro")}</p>`;
    }
    if (st.port53 && st.port53.length) h += `<p class="err">${t("ab_port53")}: ${esc(st.port53.join(", "))}</p>`;
    h += `<details><summary>${t("settings")}</summary>
      <label>${t("ab_pw")}<input data-k="password" type="password" value="${esc(S.password)}"></label>
      <label>${t("ab_upstream")}<select data-k="upstream">${ups.map(([v, l]) => `<option value="${v}" ${(S.upstream || "google") === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <label>${t("ab_upstream_custom")}<input data-k="upstream_custom" placeholder="1.1.1.1;8.8.8.8" value="${esc(S.upstream_custom)}"></label>
      <label>${t("ab_firebog")}<select data-k="firebog">${(() => {
        const cur = S.firebog === false || S.firebog === "off" ? "off" : (["tick", "nocross", "all"].includes(S.firebog) ? S.firebog : "tick");
        return [["tick", t("ab_fb_tick")], ["nocross", t("ab_fb_nocross")], ["all", t("ab_fb_all")], ["off", t("ab_fb_off")]]
          .map(([v, l]) => `<option value="${v}" ${cur === v ? "selected" : ""}>${l}</option>`).join(""); })()}</select></label>
      <p class="muted">${t("ab_fb_d")}</p>
      <label>${t("ab_hz")}<select data-k="hagezi">${(() => { const cur = S.hagezi === undefined ? "pro" : (S.hagezi || "off");
        return ["light", "multi", "pro", "pro.plus", "ultimate", "off"].map(v => `<option value="${v}" ${cur === v ? "selected" : ""}>${t("ab_hz_" + v.replace(".", "_"))}</option>`).join(""); })()}</select></label>
      <p class="muted">${t("ab_hz_d")}</p>
      <label>${t("ab_tif")}<select data-k="hagezi_tif">${(() => { const cur = S.hagezi_tif === undefined ? "medium" : (S.hagezi_tif || "off");
        return ["mini", "medium", "full", "off"].map(v => `<option value="${v}" ${cur === v ? "selected" : ""}>${t("ab_tif_" + v)}</option>`).join(""); })()}</select></label>
      <p class="muted">${t("ab_tif_d")}</p>
      <label class="chk"><input type="checkbox" data-k="hagezi_popupads" ${S.hagezi_popupads === true ? "checked" : ""}><span>${t("ab_popup")}</span></label>
      <label class="chk"><input type="checkbox" data-k="hagezi_fake" ${S.hagezi_fake === true ? "checked" : ""}><span>${t("ab_fake")}</span></label>
      <details><summary>${t("ab_native")}</summary><p class="muted">${t("ab_native_d")}</p>
        ${[["amazon", "Amazon(Fire TV・Echo・Kindle)"], ["apple", "Apple(iPhone・Mac)"], ["samsung", "Samsung"], ["winoffice", "Windows・Office"], ["lgwebos", "LG のテレビ(webOS)"], ["xiaomi", "Xiaomi"], ["tiktok", "TikTok"], ["huawei", "Huawei"], ["roku", "Roku"], ["vivo", "vivo"], ["oppo", "OPPO・realme"]]
          .map(([k, l]) => `<label class="chk"><input type="checkbox" data-k="native_${k}" ${S["native_" + k] === true ? "checked" : ""}><span>${esc(l)}</span></label>`).join("")}</details>
      <label>${t("ab_custom_lists")}<textarea data-k="custom_lists" rows="3" placeholder="https://...">${esc(S.custom_lists)}</textarea></label>
      <div class="row"><button data-act="save">${t("save")}</button>${m.enabled ? `<button data-act="ab-apply">${t("ab_apply")}</button>` : ""}</div>
      <p class="muted">${t("ab_notes")}</p></details>`;
    return h;
  }
  case "media": return mediaBody(m);
  case "audio": return audioBody(m);
  case "music": return musicBody(m);
  case "patrol": return patrolBody(m);
  case "immich": return immichBody(m);
  case "irl": return irlBody(m);
  case "game": return gameBody(m);
  case "assistant": return aiBody(m);
  case "minecraft": return mcBody(m);
  case "radio":
    return `<p class="muted">${t("tab_radio")} → ${t("radio_live")} / ${t("radio_guide")} / ${t("radio_res")}</p>`;
  case "tunnel":
    return `<details><summary>${t("settings")}</summary>
      <label>${t("tunnel_token")}<textarea data-k="token" rows="3">${esc(S.token)}</textarea></label>
      <h4 style="margin:12px 0 4px">${t("tn_hosts")}</h4>
      <p class="muted">${t("tn_hosts_d")}</p>
      <div data-tnrows></div>
      <input type="hidden" data-k="hosts_json" value="${esc(JSON.stringify(S.hosts || []))}">
      <div class="row"><button data-act="tn-add">＋ ${t("tn_add")}</button><span style="flex:1"></span><button data-act="save">${t("save")}</button></div>
      <p class="muted">⚠ ${t("tunnel_warn")}</p></details>`;
  }
  return "";
}

const HOWTO_OPEN = new Set();
let DRAG_ID = null;
// 保存していない変更を取り消す:保存済みの値でカードを描き直す(開いていた欄は開いたまま)
function resetCard(id) {
  const m = STATUS.modules.find(x => x.id === id), old = $("#card-" + id);
  if (!m || !old) return;
  const open = [...old.querySelectorAll("details")].map(d => d.open);
  const tmp = document.createElement("div"); tmp.innerHTML = cardHtml(m);
  old.replaceWith(tmp.firstElementChild);
  bindCard(m);
  $("#card-" + id).querySelectorAll("details").forEach((d, i) => { if (open[i]) d.open = true; });
  applyCardLayout();
  toast(t("discarded"));
}
// アンインストール:開いたときに、ほかの機能への影響と消すものを調べて出す
function bindUninstall(card, m) {
  const d = card.querySelector("details.uninst");
  if (!d) return;
  d.addEventListener("toggle", async () => {
    if (!d.open) return;
    const box = d.querySelector("[data-uninst]");
    box.innerHTML = `<p class="muted">${t("un_checking")}</p>`;
    let c;
    try { c = await api(`/api/module/${m.id}/uninstall`); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    const imp = c.impacts.map(x => `<li>${x.module ? `<b>${t("m_" + x.module)}</b>: ` : ""}${t(x.key)}${x.detail ? ` <code>${esc(x.detail)}</code>` : ""}</li>`).join("");
    const list = a => a.map(x => `<li><code>${esc(x)}</code></li>`).join("");
    const dataLabel = m.id === "vpn" ? t("un_data_vpn") : t("un_data");
    box.innerHTML = `<p class="muted">${t("un_d")}</p>
      ${imp ? `<div class="pwarn"><b>⚠ ${t("un_imp")}</b><ul>${imp}</ul></div>` : `<p class="muted">${t("un_imp_none")}</p>`}
      ${c.note ? `<p class="muted">${t(c.note)}</p>` : ""}
      ${c.state.length ? `<p class="muted">${t("un_state")}</p><ul class="muted">${list(c.state)}</ul>` : ""}
      ${c.data.length || m.id === "vpn" ? `<label class="chk"><input type="checkbox" data-un-data><span>${dataLabel}</span></label>
        ${c.data.length ? `<ul class="muted">${list(c.data)}</ul>` : ""}` : ""}
      <div class="row"><button class="warn" data-un-go>${t("un_btn")}</button></div>`;
    box.querySelector("[data-un-go]").onclick = async () => {
      const withData = !!(box.querySelector("[data-un-data]") || {}).checked;
      const impTxt = c.impacts.length ? "\n\n" + t("un_imp") + ":\n" + c.impacts.map(x => "・" + (x.module ? t("m_" + x.module) + ": " : "") + t(x.key) + (x.detail ? " " + x.detail : "")).join("\n") : "";
      if (!confirm(t(withData ? "un_q_data" : "un_q").replace("%s", t("m_" + m.id)) + impTxt)) return;
      try { const r = await post(`/api/module/${m.id}/uninstall`, {data: withData}); showJob(r.job, refresh); } catch (e) { toast(e.message); }
    };
  });
}

function bindCard(m) {
  const card = $("#card-" + m.id);
  bindClamp(card);
  bindUninstall(card, m);
  if (REORDER) {
    card.querySelectorAll("[data-mv]").forEach(b => b.onclick = () => moveCard(m.id, +b.dataset.mv));
    card.querySelector("[data-hide]").onclick = () => setHidden(m.id, !isHidden(m.id));
    card.ondragstart = e => { DRAG_ID = m.id; card.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", m.id); };
    card.ondragend = () => { card.classList.remove("dragging"); document.querySelectorAll(".dropto").forEach(c => c.classList.remove("dropto")); };
    card.ondragover = e => { if (DRAG_ID && DRAG_ID !== m.id) { e.preventDefault(); card.classList.add("dropto"); } };
    card.ondragleave = () => card.classList.remove("dropto");
    card.ondrop = e => { e.preventDefault(); const f = DRAG_ID; DRAG_ID = null; dropTo(f, m.id); };
    return;
  }
  const cl = card.querySelector('[data-act="clogs"]');
  if (cl) cl.onclick = async () => {
    const pre = card.querySelector("[data-clogs]");
    if (!pre.classList.contains("hidden")) { pre.classList.add("hidden"); return; }
    pre.textContent = "…"; pre.classList.remove("hidden");
    try {
      const r = await api(`/api/module/${m.id}/logs`);
      pre.textContent = r.map(c => `■ ${c.name} (${c.status})\n${c.log.join("\n")}`).join("\n\n") || t("c_nologs");
      pre.scrollTop = pre.scrollHeight;
    } catch (e) { pre.textContent = e.message; }
  };
  if (m.id === "tunnel") bindTunnelHosts(card, m);
  const fb = card.querySelector("[data-fold]");
  if (fb) fb.onclick = () => { UNFOLD.has(m.id) ? UNFOLD.delete(m.id) : UNFOLD.add(m.id); redrawCards(); };
  card.querySelector(".switch input").onchange = async e => {
    const on = e.target.checked;
    if (!on && !confirm(t(m.id === "adblock" ? "ab_confirm_off" : m.id === "game" ? "gm_confirm_off" : m.id === "assistant" ? "ai_confirm_off" : "confirm_off"))) { e.target.checked = true; return; }
    if (on && m.id === "vpn") {   // マイクラのダイナミック DNS を使っていたら、VPN Frost SE に移ることを知らせる
      try { const dd = await api("/api/mc/ddns"); if (dd.configured && dd.service !== "none" && !dd.blocked && !confirm(t("dd_to_vfse"))) { e.target.checked = false; return; } } catch (x) { /* そのまま */ }
    }
    try {
      // ON にするときは、カードの「設定」に入れたまま保存していない内容も先に保存する
      if (on) {
        const inputs = card.querySelectorAll("[data-k]");
        if (inputs.length) {
          const body = {}; inputs.forEach(i => body[i.dataset.k] = i.type === "checkbox" ? i.checked : i.value);
          await post(`/api/module/${m.id}/settings`, body);
          if (card._setDirty) card._setDirty(false);
        }
      }
      const r = await post(`/api/module/${m.id}/${on ? "enable" : "disable"}`);
      // NAS の初回導入中は 80 番を OMV に明け渡すので、予備ポートへ移って経過を表示
      if (m.id === "nas" && on && !m.installed && location.port !== "8090") { location.href = `${location.protocol}//${host}:8090/?job=${r.job}`; return; }
      showJob(r.job);
    }
    catch (err) { e.target.checked = !on; toast(err.message); }
  };
  const how = card.querySelector(".howto");   // 画面を描き直しても「使い方」を開いたままにする
  if (how) { how.open = HOWTO_OPEN.has(m.id); how.ontoggle = () => how.open ? HOWTO_OPEN.add(m.id) : HOWTO_OPEN.delete(m.id); }
  const act = (name, fn) => { const b = card.querySelector(`[data-act="${name}"]`); if (b) b.onclick = fn; };
  // 設定を変えたら、カード下部に「未保存」の帯と保存ボタンを出す(設定が長くても画面下に張り付く)
  const saveBtns = [...card.querySelectorAll('[data-act="save"]')];
  let bar = null;
  const doSave = async () => {
    const body = {};
    card.querySelectorAll("[data-k]").forEach(i => body[i.dataset.k] = i.type === "checkbox" ? i.checked : i.value);
    try { const r = await post(`/api/module/${m.id}/settings`, body); toast(t("saved")); setDirty(false); if (r && r.job) showJob(r.job); }
    catch (e) { toast(e.message); return; }
    refresh().catch(() => {});   // 参加アドレスなど、保存した値から作る表示を描き直す
  };
  const setDirty = d => {
    saveBtns.forEach(b => b.classList.toggle("dirty", d));
    if (d && !bar) {
      bar = document.createElement("div"); bar.className = "dirtybar";
      bar.innerHTML = `<span>⚠ ${t("unsaved")}</span><button data-dbcancel>${t("discard")}</button><button data-dbsave>${t("save")}</button>`;
      bar.querySelector("[data-dbsave]").onclick = doSave;
      bar.querySelector("[data-dbcancel]").onclick = () => { if (confirm(t("discard_q"))) resetCard(m.id); };
      card.appendChild(bar);   // 並べ直さない(入力中の欄からフォーカスが外れるため)
    } else if (!d && bar) { bar.remove(); bar = null; }
  };
  card._setDirty = setDirty;
  if (saveBtns.length) {
    const mark = e => {
      const el = e.target;
      if (el.matches("[data-k]") || el.closest("[data-tnrows]") || el.matches('[data-act="tn-add"]')) setDirty(true);
    };
    card.addEventListener("input", mark); card.addEventListener("change", mark);
    card.addEventListener("click", e => { if (e.target.matches('[data-tnx], [data-act="tn-add"]')) setDirty(true); });
  }
  saveBtns.forEach(b => b.onclick = doSave);
  act("radio-open", () => showPage("radio"));
  act("gm-cores", async () => {
    try { const r = await post("/api/game/cores"); showJob(r.job); } catch (e) { toast(e.message); }
  });
  act("ab-pause", async () => { try { await post("/api/adblock/pause", {seconds: 300}); refresh(); } catch (e) { toast(e.message); } });
  act("ab-resume", async () => { try { await post("/api/adblock/pause", {seconds: 0}); refresh(); } catch (e) { toast(e.message); } });
  act("ab-lists", async () => { const r = await post("/api/adblock/update"); showJob(r.job); });
  act("ab-apply", async () => {
    const body = {}; card.querySelectorAll("[data-k]").forEach(i => body[i.dataset.k] = i.type === "checkbox" ? i.checked : i.value);
    await post(`/api/module/${m.id}/settings`, body); const r = await post("/api/adblock/apply"); showJob(r.job);
  });
  if (m.id === "game") bindGame(card, m);
  if (m.id === "assistant") bindAi(card, m);
  if (m.id === "audio") bindAudio(card, m);
  if (m.id === "music") bindMusic(card, m);
  if (m.id === "irl") bindIrl(card, m);
  if (m.id === "media") bindMedia(card, m);
  if (m.id === "vpn") bindVpn(card, m);
  if (m.id === "minecraft") bindMc(card, m);
  if (m.id === "cloud") bindNc(card, m);
  act("nas-fix", async () => { const r = await post("/api/nas/fix"); showJob(r.job); });
  act("host-rename", async () => {
    const name = (card.querySelector("[data-hostname]").value || "").trim().toLowerCase();
    if (!name || !confirm(t("host_confirm").replaceAll("%s", name))) return;
    try {
      const r = await post("/api/system/hostname", {name});
      // 古い「名前.local」で開いていたら、終わったあと新しい名前で開き直す(IP アドレスで開いていればそのまま)
      showJob(r.job, j => {
        if (j.state === "done" && host.endsWith(".local") && host !== `${name}.local`)
          setTimeout(() => { location.href = `${location.protocol}//${name}.local${location.port ? ":" + location.port : ""}/`; }, 3000);
      });
    } catch (e) { toast(e.message); }
  });
  act("tv-reconnect", async () => { const r = await post("/api/tv/reconnect"); showJob(r.job); });
  act("fw-fetch", async () => { const r = await post("/api/tv/firmware/fetch"); showJob(r.job); });
  act("fw-file", () => card.querySelector("[data-fw]").click());
  const fw = card.querySelector("[data-fw]");
  if (fw) fw.onchange = async () => {
    const f = fw.files[0]; if (!f) return;
    const r = await api("/api/tv/firmware", {method: "POST", raw: true, body: await f.arrayBuffer()}); showJob(r.job);
  };
  act("scan", async () => { const r = await post("/api/tv/scan"); showJob(r.job); });
  const tvo = card.querySelector("[data-tvorder]");
  if (tvo) tvo.addEventListener("toggle", () => { if (tvo.open) tvOrderLoad(card); });
  act("tv-pitv", async () => { try { const r = await post("/api/tv/pitv-install"); showJob(r.job); } catch (e) { toast(e.message); } });
  act("tv-card", async e => {
    const out = card.querySelector("[data-tvcard]"), b = e.target;
    b.disabled = true; out.className = "muted"; out.textContent = t("tv_cardtest_now");
    try {
      const r = await post("/api/tv/cardtest");
      out.className = r.result === "ok" ? "ok" : r.result === "other" ? "warn" : "err";
      out.textContent = t("tv_card_" + r.result) + (r.readers && r.readers.length ? `\n${t("tv_card_reader")}: ${r.readers.join(" / ")}` : "")
        + (r.atr ? `\nATR: ${r.atr}` : "");
      out.style.whiteSpace = "pre-wrap";
    } catch (x) { out.className = "err"; out.textContent = x.message; }
    b.disabled = false;
  });
  const adv = card.querySelector("[data-adv]");
  if (adv) adv.ontoggle = async () => {
    if (!adv.open) return;
    const f = await api("/api/tv/files");
    adv.querySelectorAll("[data-f]").forEach(ta => ta.value = f[ta.dataset.f] || "");
  };
  act("tvfiles", async () => {
    const body = {}; adv.querySelectorAll("[data-f]").forEach(ta => body[ta.dataset.f] = ta.value);
    await post("/api/tv/files", body); toast(t("saved"));
  });
}

// ------------------------------------------------------------ レトロゲーム
let GAME_BT_OPEN = false;
function gameBody(m) {
  if (!m.enabled || !m.installed) return `<p class="muted">${t("gm_intro")}</p>`;
  const S = m.settings || {};
  const sys = m.systems || [];
  const count = sys.reduce((a, s) => a + s.files.length, 0);
  return `<div class="row"><b>${t("gm_power")}</b>
      <label class="switch power"><input type="checkbox" data-gpower ${m.power ? "checked" : ""}><span></span></label>
      <span class="chip ${m.power ? "ok" : ""}">${m.power ? t("gm_on") : t("gm_off")}</span>
      <button data-act="gm-log">${t("gm_log")}</button></div>
    <p class="muted">${t(m.power ? "gm_on_d" : "gm_off_d")}</p>
    <pre data-glog class="hidden"></pre>
    <details data-groms><summary>${t("gm_roms")} (${count})</summary>
      <div class="row"><select data-gsys>${sys.map(s => `<option value="${s.id}">${esc(s.label)}${s.core ? "" : " — " + t("gm_nocore")}</option>`).join("")}
        <option value="bios">BIOS</option></select>
        <button data-act="gm-add">${t("gm_add")}</button><input type="file" multiple class="hidden" data-gfile></div>
      <p class="muted" data-gexts></p><div data-glist></div><p data-gprog class="muted"></p>
      <p class="muted">${t("gm_rom_note")}</p>
      <div class="row"><button data-act="gm-cores">${t("gm_cores")}</button></div>
      <p class="muted">${t("gm_cores_d")}</p></details>
    <details data-gbt><summary>${t("gm_bt")}</summary><div data-gbtbody class="muted">…</div></details>
    <details><summary>${t("settings")}</summary>
      <label>${t("gm_audio")}<select data-k="audio_device"><option value="">${t("gm_audio_auto")}</option>
        ${(m.audio_devices || []).map(d => `<option value="${esc(d.id)}" ${S.audio_device === d.id ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select></label>
      <button data-act="save">${t("save")}</button></details>
    <p class="muted">${t("gm_help")}</p>`;
}
// 番組表のチャンネル順(▲▼ かドラッグで並べ替えて保存。EPGStation の config.yml の channelOrder になる)
async function tvOrderLoad(card) {
  const box = card.querySelector("[data-tvchs]");
  let r;
  try { r = await api("/api/tv/channels"); } catch (e) { box.textContent = e.message; return; }
  if (!r.channels.length) { box.textContent = t("tv_order_none"); return; }
  box.classList.remove("muted");
  const typeName = {GR: t("tv_gr"), BS: "BS", CS: "CS", SKY: "SKY"};
  box.innerHTML = `<ol class="tvorder">${r.channels.map(c => `<li draggable="true" data-id="${c.id}">
      <span class="grip">⋮⋮</span><span class="nm">${esc(c.name)}</span>
      <span class="muted">${esc(typeName[c.type] || c.type || "")}${c.key ? " " + c.key : ""}</span>
      <button data-up title="▲">▲</button><button data-down title="▼">▼</button></li>`).join("")}</ol>
    <div class="row"><button class="primary" data-tvsave>${t("tv_order_save")}</button>
      <button data-tvreset ${r.custom ? "" : "disabled"}>${t("tv_order_reset")}</button></div>`;
  const ol = box.querySelector("ol");
  ol.addEventListener("click", e => {
    const li = e.target.closest("li"); if (!li) return;
    if (e.target.matches("[data-up]") && li.previousElementSibling) ol.insertBefore(li, li.previousElementSibling);
    if (e.target.matches("[data-down]") && li.nextElementSibling) ol.insertBefore(li.nextElementSibling, li);
  });
  let drag = null;
  ol.addEventListener("dragstart", e => { drag = e.target.closest("li"); drag.classList.add("dragging"); });
  ol.addEventListener("dragend", () => { if (drag) drag.classList.remove("dragging"); drag = null; });
  ol.addEventListener("dragover", e => {
    e.preventDefault();
    const over = e.target.closest("li"); if (!drag || !over || over === drag) return;
    const r2 = over.getBoundingClientRect();
    ol.insertBefore(drag, e.clientY > r2.top + r2.height / 2 ? over.nextElementSibling : over);
  });
  const send = async order => {
    try { const j = await post("/api/tv/channel-order", {order}); showJob(j.job); } catch (e) { toast(e.message); }
  };
  box.querySelector("[data-tvsave]").onclick = () => send([...ol.children].map(li => +li.dataset.id));
  box.querySelector("[data-tvreset]").onclick = () => { if (confirm(t("tv_order_reset_q"))) send([]); };
}

// Bluetooth の登録(レトロゲームのコントローラーと AI アシスタントのヘッドセットで共通。表示する言葉だけ分ける)
async function gameBt(card, kind = "controller", after) {
  const box = card.querySelector("[data-gbtbody]");
  const hs = kind === "headset", k = x => t((hs ? "ai_bt_" : "gm_bt_") + x);
  const ico = d => hs ? (d.audio ? "🎧 " : d.gamepad ? "🎮 " : "") : (d.gamepad ? "🎮 " : d.audio ? "🎧 " : "");
  let st;
  try { st = await api("/api/game/bt"); } catch (e) { box.textContent = e.message; return; }
  if (!st.available) { box.textContent = t("gm_bt_none"); return; }
  box.classList.remove("muted");
  box.innerHTML = `<table>${st.devices.map(d => `<tr><td>${ico(d)}${esc(d.name)}</td>
      <td><span class="chip ${d.connected ? "ok" : ""}">${t(d.connected ? "gm_bt_on" : "gm_bt_off")}</span></td>
      <td>${d.connected ? "" : `<button data-btc="${d.mac}">${t("gm_bt_connect")}</button>`} <button data-btr="${d.mac}">${t("gm_del")}</button></td></tr>`).join("")
      || `<tr><td class="muted">${t("gm_bt_empty")}</td></tr>`}</table>
    <div class="row"><button data-act="bt-scan">${k("scan")}</button></div><div data-btfound></div>
    <p class="muted">${k("d")}</p><p class="muted">${t(hs ? "ai_bt_shared" : "gm_bt_shared")}</p>`;
  const run = async (body, btn) => { if (btn) { btn.disabled = true; btn.textContent = "…"; }
    try { return await post("/api/game/bt", {...body, kind}); } catch (e) { toast(e.message); } finally { gameBt(card, kind, after); } };
  box.querySelectorAll("[data-btc]").forEach(b => b.onclick = async () => { await run({action: "connect", mac: b.dataset.btc}, b); after && after(); });
  box.querySelectorAll("[data-btr]").forEach(b => b.onclick = () => { if (confirm(k("rm_q"))) run({action: "remove", mac: b.dataset.btr}, b); });
  box.querySelector('[data-act="bt-scan"]').onclick = async e => {
    const btn = e.target, out = box.querySelector("[data-btfound]");
    btn.disabled = true; out.innerHTML = `<p class="muted">${t("gm_bt_scanning")}</p>`;
    let r;
    try { r = await post("/api/game/bt", {action: "scan", kind}); } catch (x) { out.innerHTML = `<p class="err">${esc(x.message)}</p>`; btn.disabled = false; return; }
    btn.disabled = false;
    out.innerHTML = `<table>${r.found.map(d => `<tr><td>${ico(d)}${esc(d.name)} <span class="muted">${d.mac}</span></td>
      <td><button data-btp="${d.mac}">${t("gm_bt_pair")}</button></td></tr>`).join("") || `<tr><td class="muted">${k("nofound")}</td></tr>`}</table>`;
    out.querySelectorAll("[data-btp]").forEach(b => b.onclick = async () => {
      b.disabled = true; b.textContent = t("gm_bt_pairing");
      const d = await run({action: "pair", mac: b.dataset.btp});
      if (d && d.paired) { toast(`${d.name}: ${t("gm_bt_paired")}${hs ? "\n" + t("ai_bt_after") : ""}`); after && after(); }
    });
  };
}
function bindGame(card, m) {
  const bt = card.querySelector("[data-gbt]");
  if (bt) { bt.ontoggle = () => { if (bt.open) gameBt(card, "controller"); }; if (GAME_BT_OPEN) { bt.open = true; } bt.addEventListener("toggle", () => GAME_BT_OPEN = bt.open); }
  const pw = card.querySelector("[data-gpower]");
  if (!pw) return;
  pw.onchange = async () => {
    pw.disabled = true;
    try { await post("/api/game/power", {on: pw.checked}); }
    catch (e) { toast(e.message); }
    refresh();
  };
  card.querySelector('[data-act="gm-log"]').onclick = async () => {
    const pre = card.querySelector("[data-glog]"); pre.classList.toggle("hidden");
    pre.textContent = (await api("/api/game/log")).join("\n") || "—";
  };
  const sel = card.querySelector("[data-gsys]"), list = card.querySelector("[data-glist]");
  const draw = () => {
    const id = sel.value;
    const files = id === "bios" ? (m.bios || []).map(n => ({name: n})) : (m.systems.find(s => s.id === id) || {files: []}).files;
    const s = m.systems.find(x => x.id === id);
    card.querySelector("[data-gexts]").textContent = s ? `${t("gm_exts")}: ${s.exts} / ${t("gm_folder")}: game/roms/${s.id}` : t("gm_bios_d") + ` / ${t("gm_folder")}: game/bios`;
    list.innerHTML = files.length ? `<table>${files.map(f => `<tr><td>${esc(f.name)}</td><td>${f.size != null ? fmtBytes(f.size) : ""}</td>
      <td><button data-gdel="${esc(f.name)}">${t("gm_del")}</button></td></tr>`).join("")}</table>` : `<p class="muted">${t("gm_empty")}</p>`;
    list.querySelectorAll("[data-gdel]").forEach(b => b.onclick = async () => {
      if (!confirm(t("gm_del_q").replace("%s", b.dataset.gdel))) return;
      await api(`/api/game/rom?sys=${encodeURIComponent(id)}&name=${encodeURIComponent(b.dataset.gdel)}`, {method: "DELETE"});
      sessionStorage.setItem("mfs_gsys", id); sessionStorage.setItem("mfs_gopen", "1"); refresh();
    });
  };
  sel.value = sessionStorage.getItem("mfs_gsys") || sel.value;
  // 開いたままにするのは、追加・削除の直後に描き直すときだけ(閉じたら閉じたまま)
  const roms = card.querySelector("[data-groms]");
  if (sessionStorage.getItem("mfs_gopen")) { roms.open = true; sessionStorage.removeItem("mfs_gopen"); }
  sel.onchange = draw; draw();
  const fi = card.querySelector("[data-gfile]");
  card.querySelector('[data-act="gm-add"]').onclick = () => fi.click();
  fi.onchange = async () => {
    const prog = card.querySelector("[data-gprog]"), id = sel.value, files = [...fi.files];
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      prog.textContent = `${t("gm_uploading")} ${i + 1}/${files.length}: ${f.name} (${fmtBytes(f.size)})`;
      try { await api(`/api/game/rom?sys=${encodeURIComponent(id)}&name=${encodeURIComponent(f.name)}`, {method: "POST", raw: true, body: f}); }
      catch (e) { toast(`${f.name}: ${e.message}`); }
    }
    prog.textContent = ""; fi.value = ""; sessionStorage.setItem("mfs_gsys", id); sessionStorage.setItem("mfs_gopen", "1"); refresh();
  };
}

// ------------------------------------------------------------ マイクラサーバー
const MC_OPEN = new Set();   // 描き直しても開いていた欄を保つ
function mcSettings(m) {
  const S = m.settings || {}, mc = m.mc || {};
  const v = (k, d) => S[k] != null && S[k] !== "" ? S[k] : d;
  const opt = (k, list, d) => list.map(([val, lab]) => `<option value="${val}" ${String(v(k, d)) === String(val) ? "selected" : ""}>${esc(lab)}</option>`).join("");
  const chk = (k, d) => (S[k] === undefined ? d : S[k]) ? "checked" : "";
  return `<details data-mcsec="set" ${m.enabled ? "" : "open"}><summary>${t("settings")}</summary>
    <label class="chk"><input type="checkbox" data-k="eula" ${chk("eula", false)}><span><span>${t("mc_eula")} <a href="https://www.minecraft.net/eula" target="_blank" rel="noopener">EULA ↗</a></span></span></label>
    <label>${t("mc_publish")}<select data-k="publish" data-mcpub>${opt("publish", [["playit", t("mc_pub_playit")], ["port", t("mc_pub_port")], ["lan", t("mc_pub_lan")]], "playit")}</select></label>
    <div data-pub="playit"><label>${t("mc_playit_key")}<input data-k="playit_key" type="password" value="${esc(S.playit_key || "")}" placeholder="SECRET_KEY"></label>
      <label>${t("mc_playit_geyser")}<textarea data-k="playit_geyser" rows="4" spellcheck="false" placeholder="bedrock:&#10;  transport: nethernet&#10;  …">${esc(S.playit_geyser || "")}</textarea></label>
      <p class="muted">${t("mc_playit_geyser_note")}</p>
      ${m.enabled && mc.geyser_join ? `<div class="row"><span>${t("mc_geyser_reg")}: <code>${esc(mc.geyser_join.host)}</code></span><button data-act="mc-nxs">${t("mc_nxs_reset")}</button></div>
        <p class="muted">${t("mc_nxs_d")}</p>` : ""}
      <label>${t("mc_addr_java")}<input data-k="addr_java" value="${esc(S.addr_java || "")}" placeholder="xxx.tun.ply.gg"></label>
      <label>${t("mc_addr_bedrock")}<input data-k="addr_bedrock" value="${esc(S.addr_bedrock || "")}" placeholder="xxx.tun.ply.gg:19132"></label>
      <p class="muted">${t("mc_addr_note")}</p></div>
    <div data-pub="port"><label>${t("mc_public_name")}<input data-k="public_name" value="${esc(S.public_name || "")}" placeholder="myhome.mydns.jp"></label>
      <p class="muted">${t("mc_port_note")}</p>
      <div class="ddbox" data-mcddns><p class="muted">…</p></div></div>
    <label class="chk"><input type="checkbox" data-k="bedrock" ${chk("bedrock", true)}><span>${t("mc_bedrock")}</span></label>
    <label class="chk"><input type="checkbox" data-k="via" ${chk("via", true)}><span>${t("mc_via")}</span></label>
    <p class="muted">${t("mc_via_d")}</p>
    ${(() => { const ver = v("version", "LATEST"), auto = !ver || ver.toUpperCase() === "LATEST";
      return `<label class="chk"><input type="checkbox" data-mcauto ${auto ? "checked" : ""}><span>${t("mc_auto_update")}</span></label>
      <div data-mcpin class="${auto ? "hidden" : ""}"><label>${t("mc_pin_version")}<input data-k="version" value="${esc(auto ? (mc.version || "") : ver)}" placeholder="26.3"></label></div>
      <p class="muted">${t("mc_ver_now")}: <b>${esc(mc.version || "—")}</b>。${t(auto ? "mc_auto_note" : "mc_pin_note")}</p>`; })()}
    <label>${t("mc_motd")}<input data-k="motd" value="${esc(v("motd", "Multi Frost Server"))}"></label>
    <div class="mcgrid">
      ${(() => { const r = mc.memory_range || {min: 2, max: 6, recommended: 4};
        const cur = parseInt(String(S.memory || "").replace(/[^0-9.]/g, ""), 10);
        const val = cur >= r.min && cur <= r.max ? cur : r.recommended;
        return `<label>${t("mc_memory")} (GB)<div class="row" style="margin:0"><input data-k="memory" type="number" min="${r.min}" max="${r.max}" step="1" value="${val}" style="flex:1"><span class="muted" style="flex:none">GB</span></div>
          <span class="muted">${t("mc_mem_range").replace("{min}", r.min).replace("{max}", r.max).replace("{rec}", r.recommended)}</span></label>`; })()}
      <label>${t("mc_max")}<input data-k="max_players" type="number" min="1" max="50" value="${esc(v("max_players", 10))}"></label>
      <label>${t("mc_mode")}<select data-k="gamemode">${opt("gamemode", [["survival", t("mc_survival")], ["creative", t("mc_creative")], ["adventure", t("mc_adventure")]], "survival")}</select></label>
      <label>${t("mc_diff")}<select data-k="difficulty">${opt("difficulty", [["peaceful", t("mc_peaceful")], ["easy", t("mc_easy")], ["normal", t("mc_normal")], ["hard", t("mc_hard")]], "normal")}</select></label>
      <label>${t("mc_view")}<input data-k="view_distance" type="number" min="3" max="32" value="${esc(v("view_distance", 6))}"></label>
      <label>${t("mc_sim")}<input data-k="sim_distance" type="number" min="3" max="32" value="${esc(v("sim_distance", 4))}"></label>
      <label>${t("mc_keep")}<input data-k="backup_keep" type="number" min="1" max="60" value="${esc(v("backup_keep", 7))}"></label>
    </div>
    <p class="muted">${t("mc_dist_note")}</p>
    <label class="chk"><input type="checkbox" data-k="pregen" ${chk("pregen", true)}><span>${t("mc_pregen")}</span></label>
    <label>${t("mc_pregen_r")}<select data-k="pregen_radius">${opt("pregen_radius", [2000, 3000, 4000, 6000, 8000].map(r => [r, t("mc_pregen_rv").replace("{r}", r.toLocaleString()).replace("{w}", (r * 2).toLocaleString())]), 4000)}</select></label>
    <label class="chk"><input type="checkbox" data-k="border" ${chk("border", false)}><span>${t("mc_border")}</span></label>
    <p class="muted">${t("mc_pregen_d")}</p>
    <label class="chk"><input type="checkbox" data-k="backup_daily" ${chk("backup_daily", true)}><span>${t("mc_daily")}</span></label>
    <div class="row"><button data-act="save">${t("save")}</button>${m.enabled ? `<button data-act="mc-apply">${t("mc_apply")}</button>` : ""}</div>
    <p class="muted">${t("mc_set_note")}</p></details>`;
}
function mcBody(m) {
  const mc = m.mc || {}, a = mc.addresses || {}, o = mc.online, r = mc.recruit || {};
  const S = m.settings || {};
  if (!m.enabled) return `<p class="muted">${t("mc_intro")}</p>${mcSettings(m)}`;
  // 統合版はアドレスとポートを別の欄に入れるので、コピーはアドレスだけにしてポートは横に添える
  const addr = (label, val, port) => val ? `<tr><td>${label}</td><td><code>${esc(val)}</code>${port ? `<br><span class="muted">${t("mc_port")} <code>${esc(port)}</code></span>` : ""}</td><td><button data-copy="${esc(val)}">${t("mc_copy")}</button></td></tr>` : "";
  const pubJ = a.public_java || (S.publish === "lan" ? "" : t("mc_addr_unset"));
  const net = mc.playit_net || {};
  let pwarn = "";
  if (mc.playit === "resting") pwarn = `<div class="lockbar">⚠ ${t("mc_playit_resting_d").replace("{min}", Math.ceil((mc.playit_rest || 0) / 60))}</div>`;
  else if (mc.playit === "offline") {
    const why = net.kind === "home" ? t("mc_net_home") + (net.wifi ? " " + t("mc_net_wifi") : "")
      : net.kind === "internet" ? t("mc_net_internet") : t("mc_playit_offline_d");
    pwarn = `<div class="lockbar">⚠ ${why}</div>`;
  }
  const gj = mc.geyser_join;
  if (gj && mc.geyser_mismatch) pwarn += `<div class="lockbar">⚠ ${t("mc_geyser_mismatch").replace("{name}", esc(gj.host))} <button data-act="mc-nxs">${t("mc_nxs_reset")}</button></div>`;
  let h = pwarn + `<table>
      <tr><td>${t("mc_state")}</td><td colspan="2">${o ? `<span class="chip ok">${t("mc_running")}</span> ${o.count}/${o.max} ${t("mc_people")}` : `<span class="chip warn">${t("mc_stopped")}</span>`}${mc.version ? ` · ${esc(mc.version)}` : ""}</td></tr>
      ${mc.playit ? `<tr><td>playit.gg</td><td colspan="2"><span class="chip ${mc.playit === "ok" ? "ok" : "warn"}">${t("mc_playit_" + mc.playit)}</span></td></tr>` : ""}
      ${S.publish !== "lan" && !a.public_java ? `<tr><td>${t("mc_pub_java")}</td><td colspan="2"><span class="muted">${esc(pubJ)}</span></td></tr>` : ""}
      ${addr(t("mc_pub_java"), a.public_java)}${addr(t("mc_pub_bedrock"), a.public_bedrock, a.public_bedrock_port)}
      ${addr(t("mc_lan_java"), a.lan_java)}${(S.bedrock === undefined || S.bedrock) ? addr(t("mc_lan_bedrock"), a.lan_bedrock, a.lan_bedrock_port) : ""}</table>`;
  // 事前生成
  const pg = mc.pregen;
  if (pg && pg.on) {
    const ph = pg.phase || "todo";
    let txt = t("mc_pg_" + ph);
    if (ph === "running") txt += ` ${Number(pg.pct || 0).toFixed(1)}%${pg.eta ? ` · ${t("mc_pg_eta")} ${esc(pg.eta)}` : ""}`;
    if (ph === "done") txt = t("mc_pg_done").replace("{r}", Number(pg.done_radius || pg.radius).toLocaleString());
    h += `<div class="row"><b>${t("mc_pg")}</b><span class="chip ${ph === "done" ? "ok" : ph === "no_plugin" ? "warn" : ""}">${txt}</span>
      <span class="muted">${t("mc_pg_r").replace("{r}", Number(pg.want || pg.radius).toLocaleString())}${pg.border ? " · " + t("mc_pg_border") : ""}</span></div>`;
    if (pg.outside) h += `<p class="muted">⚠ ${t("mc_pg_outside").replace("{far}", Number(pg.outside.far || 0).toLocaleString()).replace("{r}", Number(pg.outside.grow_to || 0).toLocaleString())}</p>`;
    if (pg.beyond_max) h += `<p class="muted">⚠ ${t("mc_pg_beyond").replace("{max}", Number(pg.max_radius).toLocaleString())}</p>`;
  }
  // 参加者受付
  h += `<div class="mc-recruit ${r.open ? "on" : ""}">
    <div class="row"><b>${t("mc_recruit")}</b><span class="chip ${r.open ? "warn" : ""}">${r.open ? t("mc_rec_open") : t("mc_rec_closed")}</span>
      ${r.open && r.left != null ? `<span class="muted">${t("mc_rec_left")} ${Math.ceil(r.left / 60)}${t("mc_min")}</span>` : ""}</div>
    ${r.open ? `<p class="muted">${t("mc_rec_joined")}: ${r.joined.length ? esc(r.joined.join(", ")) : "—"}</p>
      <button data-act="mc-rclose" class="danger">${t("mc_rec_stop")}</button>`
    : `<div class="row"><select data-mcmin><option value="30">30${t("mc_min")}</option><option value="60" selected>60${t("mc_min")}</option><option value="120">120${t("mc_min")}</option><option value="0">${t("mc_rec_manual")}</option></select>
      <label class="row" style="flex:none;margin:0"><input type="checkbox" data-mcauto checked style="width:auto;flex:none;min-width:0"> ${t("mc_rec_auto")}</label>
      <button data-act="mc-ropen">${t("mc_rec_start")}</button></div>`}
    <p class="muted">${t("mc_rec_d")}</p></div>`;
  // 参加中の人
  if (o && o.players.length) h += `<table>${o.players.map(n => `<tr><td>${esc(n)}${n.startsWith(".") ? ` <span class="chip">${t("mc_be")}</span>` : ""}</td>
      <td><button data-mcp="kick" data-n="${esc(n)}">${t("mc_kick")}</button> <button data-mcp="ban" data-n="${esc(n)}" class="danger">BAN</button></td></tr>`).join("")}</table>`;
  // ホワイトリスト
  h += `<details data-mcsec="wl"><summary>${t("mc_wl")} (${(mc.whitelist || []).length})</summary>
    <div class="row"><input data-mcwl placeholder="${esc(t("mc_wl_name"))}"><select data-mcwle style="flex:none;min-width:110px"><option value="java">Java</option><option value="be">${t("mc_be")}</option></select>
      <button data-act="mc-wladd">${t("mc_add")}</button></div>
    <table>${(mc.whitelist || []).map(n => `<tr><td>${esc(n)}</td><td><button data-mcwlrm="${esc(n)}">${t("gm_del")}</button></td></tr>`).join("") || `<tr><td class="muted">${t("gm_empty")}</td></tr>`}</table>
    <p class="muted">${t("mc_wl_d")}</p></details>`;
  // プラグイン
  h += `<details data-mcsec="pl" data-mcpl><summary>${t("mc_plugins")}</summary><div data-mcplbody class="muted">…</div></details>`;
  // コンソール
  h += `<details data-mcsec="con"><summary>${t("mc_console")}</summary>
    <div class="row"><input data-mccmd placeholder="say こんにちは / op 名前 / time set day"><button data-act="mc-cmd">${t("mc_run")}</button><button data-act="mc-logs">${t("gm_log")}</button></div>
    <pre data-mcout class="hidden"></pre></details>`;
  // バックアップ
  h += `<details data-mcsec="bk" data-mcbk><summary>${t("mc_backup")}</summary><div class="row"><button data-act="mc-backup">${t("mc_backup_now")}</button>
    <button data-act="mc-restart">${t("mc_restart")}</button></div><div data-mcbkbody></div></details>`;
  return h + mcSettings(m);
}
// マイクラのダイナミック DNS(ポート開放で公開するとき専用。VPN Frost SE が入っているときは VPN Frost SE の受け持ち)
async function mcDdns(card) {
  const box = card.querySelector("[data-mcddns]");
  if (!box) return;
  let d;
  try { d = await api("/api/mc/ddns"); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const ago = st => { if (!st || !st.time) return t("dd_never"); const m = Math.max(0, Math.round((Date.now() - Date.parse(st.time)) / 60000));
    return t("dd_ago").replace("%s", m < 60 ? m + t("dd_min") : Math.round(m / 60) + t("dd_hour")); };
  const stLine = st => st && st.time ? `<p class="muted">${t("dd_last")}: ${ago(st)} / IP: <code>${esc(st.ip || "—")}</code>${st.ip6 ? ` <code>${esc(st.ip6)}</code>` : ""}
    <span class="chip ${st.ok ? "ok" : "ng"}">${st.ok ? "OK" : "NG"}</span>${st.ok && st.results && Object.values(st.results).some(x => /proxy-off/.test(x)) ? ` <span class="muted">${t("dd_cf_proxyoff")}</span>` : ""}${!st.ok && st.results ? ` <span class="muted">${esc(Object.values(st.results).join(" / "))}</span>` : ""}</p>` : `<p class="muted">${t("dd_last")}: ${t("dd_never")}</p>`;
  if (d.blocked === "vfse") {
    const vui = `https://${IS_LAN_HOST ? host : (lanIp() || host)}:9443/`;
    const vd = d.vfse_ddns || {};
    box.innerHTML = `<div class="lockbar">🔒 <b>${t("dd_vfse_t")}</b> ${t("dd_vfse").replace("%s", esc(d.vfse_fqdn || t("dd_vfse_noname")))}
      ${vd.status && vd.status.time ? `<br><span class="muted">${t("dd_vfse_st").replace("%s", esc(t("dd_s_" + (vd.service || "none")))).replace("%t", ago(vd.status))}</span>` : ""}
      <div class="row" style="margin-top:6px"><a class="btnlink" href="${esc(vui)}" target="_blank" rel="noopener">${t("ddns_vfse_open")} ↗</a></div></div>`;
    return;
  }
  const svc = d.service !== "none" ? d.service : (d.guess || "none");
  const pw = has => has ? t("dd_pw_set") : "";
  const sel = ["mydns", "duckdns", "cloudflare", "dyndns2", "url", "none"].map(x => `<option value="${x}" ${x === svc ? "selected" : ""}>${t("dd_s_" + x)}</option>`).join("");
  const preset = d.dyndns2_server === "api.dynu.com" ? "dynu" : d.dyndns2_server === "dynupdate.no-ip.com" || !d.dyndns2_server ? "noip" : "other";
  box.innerHTML = `<h4 style="margin:12px 0 4px">${t("dd_title")}</h4>
    <p class="muted">${t("dd_d")}</p>
    ${d.migrated_urls ? `<p class="pwarn">${t("dd_migrated")}</p>` : ""}
    <label>${t("dd_service")}<select data-dd="service">${sel}</select></label>
    <p class="muted" data-dd-hint></p>
    <div data-dds="mydns"><label>${t("dd_mydns_id")}<input data-dd="mydns_id" value="${esc(d.mydns_id)}"></label>
      <label>${t("dd_mydns_pw")}<input data-dd="mydns_password" type="password" placeholder="${esc(pw(d.mydns_has_password))}"></label></div>
    <div data-dds="duckdns"><label>${t("dd_duck_token")}<input data-dd="duckdns_token" type="password" placeholder="${esc(pw(d.duckdns_has_token))}"></label></div>
    <div data-dds="cloudflare"><label>${t("dd_cf_token")}<input data-dd="cloudflare_token" type="password" autocomplete="off" placeholder="${esc(pw(d.cloudflare_has_token))}"></label></div>
    <div data-dds="dyndns2"><label>${t("dd_dyn_server")}<select data-dd-preset><option value="noip" ${preset === "noip" ? "selected" : ""}>No-IP(dynupdate.no-ip.com)</option>
        <option value="dynu" ${preset === "dynu" ? "selected" : ""}>Dynu(api.dynu.com)</option><option value="other" ${preset === "other" ? "selected" : ""}>${t("dd_other")}</option></select></label>
      <label data-dd-other class="${preset === "other" ? "" : "hidden"}">${t("dd_dyn_host")}<input data-dd="dyndns2_server" value="${esc(d.dyndns2_server)}"></label>
      <label>${t("dd_dyn_user")}<input data-dd="dyndns2_user" value="${esc(d.dyndns2_user)}"></label>
      <label>${t("dd_dyn_pw")}<input data-dd="dyndns2_password" type="password" placeholder="${esc(pw(d.dyndns2_has_password))}"></label></div>
    <div data-dds="url"><label>${t("dd_url4")}<textarea data-dd="url4" rows="2" spellcheck="false" placeholder="https://example.com/update?token=…&ip={ip}">${esc(d.url4)}</textarea></label></div>
    <label class="chk" data-dd-v6wrap><input type="checkbox" data-dd="ipv6" ${d.ipv6 ? "checked" : ""}><span>${t("dd_v6")}</span></label>
    <div data-dd-url6><label>${t("dd_url6")}<input data-dd="url6" value="${esc(d.url6)}" spellcheck="false" placeholder="https://…{ipv6}"></label></div>
    ${stLine(d.status)}
    <div class="row"><button data-dd-save>${t("save")}</button><button data-dd-now>${t("dd_now")}</button></div>
    <p class="muted">${t(d.active ? "dd_active" : "dd_inactive")}</p>`;
  const q = k => box.querySelector(`[data-dd="${k}"]`);
  const sync = () => {
    const v = q("service").value;
    box.querySelectorAll("[data-dds]").forEach(x => x.classList.toggle("hidden", x.dataset.dds !== v));
    box.querySelector("[data-dd-v6wrap]").classList.toggle("hidden", !["mydns", "duckdns", "cloudflare", "url"].includes(v));
    box.querySelector("[data-dd-url6]").classList.toggle("hidden", !(v === "url" && q("ipv6").checked));
    box.querySelector("[data-dd-hint]").textContent = t("dd_h_" + v);
  };
  q("service").onchange = sync; q("ipv6").onchange = sync; sync();
  const ps = box.querySelector("[data-dd-preset]");
  ps.onchange = () => { box.querySelector("[data-dd-other]").classList.toggle("hidden", ps.value !== "other");
    if (ps.value !== "other") q("dyndns2_server").value = ps.value === "dynu" ? "api.dynu.com" : "dynupdate.no-ip.com"; };
  box.querySelector("[data-dd-save]").onclick = async () => {
    const o = {}; box.querySelectorAll("[data-dd]").forEach(i => o[i.dataset.dd] = i.type === "checkbox" ? i.checked : i.value);
    try { await post("/api/mc/ddns", o); toast(t("saved")); mcDdns(card); } catch (e) { toast(e.message); }
  };
  box.querySelector("[data-dd-now]").onclick = async () => {
    try { await post("/api/mc/ddns/notify"); mcDdns(card); } catch (e) { toast(e.message); }
  };
}
function mcExplain() { return `<details class="howto"><summary>${t("net_explain")}</summary><div>${t("goal_table")}${t("net_table")}</div></details>`; }
async function mcPlugins(card) {
  const box = card.querySelector("[data-mcplbody]");
  let d;
  try { d = await api("/api/mc/plugins"); } catch (e) { box.textContent = e.message; return; }
  const have = d.plugins.map(p => p.name.toLowerCase());
  box.classList.remove("muted");
  box.innerHTML = `<p class="muted">${t("mc_pl_ver")}: ${esc(d.version || "—")}</p>
    <table>${d.plugins.map(p => `<tr><td>${esc(p.name)}</td><td>${fmtBytes(p.size)}</td><td>${p.managed ? `<span class="chip" title="${esc(t(p.managed === "via" ? "mc_pl_auto_via" : "mc_pl_auto_d"))}">${t("mc_pl_auto")}</span>` : `<button data-mcpldel="${esc(p.name)}">${t("gm_del")}</button>`}</td></tr>`).join("") || `<tr><td class="muted">${t("gm_empty")}</td></tr>`}</table>
    <p><b>${t("mc_pl_rec")}</b></p>
    <div class="row">${d.recommended.map(([slug, name, desc]) => `<button data-mcins="${slug}" ${have.some(n => n.startsWith(slug)) ? "disabled" : ""} title="${esc(desc)}">＋ ${esc(name)}(${esc(desc)})</button>`).join("")}</div>
    <div class="row"><input data-mcq placeholder="${esc(t("mc_pl_search"))}"><button data-act="mc-search">${t("mc_search")}</button>
      <button data-act="mc-upload">${t("mc_pl_upload")}</button><input type="file" accept=".jar" multiple class="hidden" data-mcfile></div>
    <div data-mcres></div>
    <div class="row"><button data-act="mc-restart2">${t("mc_restart")}</button><span class="muted">${t("mc_pl_restart")}</span></div>`;
  const reload = () => mcPlugins(card);
  box.querySelectorAll("[data-mcpldel]").forEach(b => b.onclick = async () => {
    if (!confirm(t("gm_del_q").replace("%s", b.dataset.mcpldel))) return;
    await api(`/api/mc/plugin?name=${encodeURIComponent(b.dataset.mcpldel)}`, {method: "DELETE"}); reload(); });
  const install = async slug => { try { const r = await post("/api/mc/modrinth", {slug}); toast(`${r.file} ${t("mc_pl_added")}`); reload(); } catch (e) { toast(e.message); } };
  box.querySelectorAll("[data-mcins]").forEach(b => b.onclick = () => install(b.dataset.mcins));
  const search = async () => {
    const res = box.querySelector("[data-mcres]"); res.textContent = "…";
    try {
      const r = await api("/api/mc/modrinth?q=" + encodeURIComponent(box.querySelector("[data-mcq]").value));
      res.innerHTML = `<table>${r.hits.map(h => `<tr><td><b>${esc(h.title)}</b><br><span class="muted">${esc(h.desc)}</span></td>
        <td><button data-mcins2="${esc(h.slug)}">${t("mc_add")}</button></td></tr>`).join("") || `<tr><td class="muted">${t("gm_empty")}</td></tr>`}</table>`;
      res.querySelectorAll("[data-mcins2]").forEach(b => b.onclick = () => install(b.dataset.mcins2));
    } catch (e) { res.textContent = e.message; }
  };
  box.querySelector('[data-act="mc-search"]').onclick = search;
  box.querySelector("[data-mcq]").onkeydown = e => { if (e.key === "Enter") search(); };
  const fi = box.querySelector("[data-mcfile]");
  box.querySelector('[data-act="mc-upload"]').onclick = () => fi.click();
  fi.onchange = async () => {
    for (const f of fi.files) {
      try { await api(`/api/mc/plugin?name=${encodeURIComponent(f.name)}`, {method: "POST", raw: true, body: f}); }
      catch (e) { toast(`${f.name}: ${e.message}`); }
    }
    fi.value = ""; reload();
  };
  box.querySelector('[data-act="mc-restart2"]').onclick = async () => { const r = await post("/api/mc/restart"); showJob(r.job); };
}
async function mcBackups(card) {
  const box = card.querySelector("[data-mcbkbody]");
  const b = await api("/api/mc/backups");
  box.innerHTML = `<table>${b.map(x => `<tr><td>${esc(x.name)}</td><td>${fmtBytes(x.size)}</td><td><button data-mcrestore="${esc(x.name)}">${t("mc_restore")}</button></td></tr>`).join("") || `<tr><td class="muted">${t("gm_empty")}</td></tr>`}</table>
    <p class="muted">${t("mc_backup_d")}</p><p class="muted">${t("mc_restore_d")}</p>`;
  box.querySelectorAll("[data-mcrestore]").forEach(btn => btn.onclick = async () => {
    if (!confirm(t("mc_restore_confirm").replace("{name}", btn.dataset.mcrestore))) return;
    try { const r = await post("/api/mc/restore", {name: btn.dataset.mcrestore}); showJob(r.job, () => mcBackups(card)); }
    catch (e) { toast(e.message); }
  });
}
function bindMc(card, m) {
  const auto = card.querySelector("[data-mcauto]");
  if (auto) auto.onchange = () => {
    const pin = card.querySelector("[data-mcpin]"), inp = pin.querySelector("[data-k=version]");
    pin.classList.toggle("hidden", auto.checked);
    // 自動なら LATEST、止めるなら今の版をそのまま入れておく
    inp.value = auto.checked ? "LATEST" : ((m.mc && m.mc.version) || "");
    if (card._setDirty) card._setDirty(true);
  };
  if (auto && auto.checked) card.querySelector("[data-mcpin] [data-k=version]").value = "LATEST";
  card.querySelectorAll("[data-mcsec]").forEach(d => {
    if (MC_OPEN.has(d.dataset.mcsec)) d.open = true;
    d.addEventListener("toggle", () => { d.open ? MC_OPEN.add(d.dataset.mcsec) : MC_OPEN.delete(d.dataset.mcsec);
      if (d.open && d.hasAttribute("data-mcpl")) mcPlugins(card);
      if (d.open && d.hasAttribute("data-mcbk")) mcBackups(card); });
    if (d.open && d.hasAttribute("data-mcpl")) mcPlugins(card);
    if (d.open && d.hasAttribute("data-mcbk")) mcBackups(card);
  });
  const pub = card.querySelector("[data-mcpub]");
  const showPub = () => card.querySelectorAll("[data-pub]").forEach(x => x.classList.toggle("hidden", x.dataset.pub !== pub.value));
  pub.onchange = () => { showPub(); if (pub.value === "port") mcDdns(card); }; showPub();
  if (pub.value === "port") mcDdns(card);
  const act = (n, fn) => { const b = card.querySelector(`[data-act="${n}"]`); if (b) b.onclick = async () => { try { await fn(); } catch (e) { toast(e.message); } }; };
  const body = () => { const o = {}; card.querySelectorAll("[data-k]").forEach(i => o[i.dataset.k] = i.type === "checkbox" ? i.checked : i.value); return o; };
  act("mc-apply", async () => { await post("/api/module/minecraft/settings", body()); const r = await post("/api/module/minecraft/enable"); showJob(r.job); });
  act("mc-ropen", async () => { await post("/api/mc/recruit", {open: true, minutes: +card.querySelector("[data-mcmin]").value, autoadd: card.querySelector("[data-mcauto]").checked}); refresh(); });
  act("mc-rclose", async () => { const r = await post("/api/mc/recruit", {open: false});
    if (r.added && r.added.length) toast(t("mc_rec_added") + ": " + r.added.join(", "));
    if (r.failed && r.failed.length) toast(t("mc_rec_failed") + ": " + r.failed.join(", "));
    refresh(); });
  act("mc-wladd", async () => { const r = await post("/api/mc/whitelist", {name: card.querySelector("[data-mcwl]").value, bedrock: card.querySelector("[data-mcwle]").value === "be"}); if (r && r.result) toast(r.result); setTimeout(refresh, 800); });
  card.querySelectorAll("[data-mcwlrm]").forEach(b => b.onclick = async () => {
    if (!confirm(t("gm_del_q").replace("%s", b.dataset.mcwlrm))) return;
    try { await post("/api/mc/whitelist", {action: "remove", name: b.dataset.mcwlrm}); setTimeout(refresh, 800); } catch (e) { toast(e.message); } });
  card.querySelectorAll("[data-mcp]").forEach(b => b.onclick = async () => {
    const n = b.dataset.n, ban = b.dataset.mcp === "ban";
    if (!confirm((ban ? t("mc_ban_q") : t("mc_kick_q")).replace("%s", n))) return;
    try { await post("/api/mc/cmd", {command: `${ban ? "ban" : "kick"} ${n}`}); setTimeout(refresh, 800); } catch (e) { toast(e.message); } });
  card.querySelectorAll("[data-copy]").forEach(b => b.onclick = () => {
    // http では navigator.clipboard が使えないので copyText(予備の方法つき)で写す。✓ は少しだけ出して元に戻す
    const label = b.dataset.label || (b.dataset.label = b.textContent);
    copyText(b.dataset.copy).then(() => { toast(t("term_copied")); b.textContent = "✓"; })
      .catch(() => { toast(t("copy_ng")); })
      .finally(() => { clearTimeout(b._tm); b._tm = setTimeout(() => { b.textContent = label; }, 1500); });
  });
  const out = card.querySelector("[data-mcout]");
  act("mc-cmd", async () => { const r = await post("/api/mc/cmd", {command: card.querySelector("[data-mccmd]").value}); out.classList.remove("hidden"); out.textContent = r.result || "(OK)"; });
  const cmdIn = card.querySelector("[data-mccmd]"); if (cmdIn) cmdIn.onkeydown = e => { if (e.key === "Enter") card.querySelector('[data-act="mc-cmd"]').click(); };
  act("mc-logs", async () => { out.classList.remove("hidden"); out.textContent = (await api("/api/mc/logs")).join("\n"); out.scrollTop = out.scrollHeight; });
  act("mc-backup", async () => { const r = await post("/api/mc/backup"); showJob(r.job, () => mcBackups(card)); });
  act("mc-restart", async () => { const r = await post("/api/mc/restart"); showJob(r.job); });
  card.querySelectorAll('[data-act="mc-nxs"]').forEach(b => b.onclick = async () => {
    if (!confirm(t("mc_nxs_q"))) return;
    try { const r = await post("/api/mc/nxs-reset"); showJob(r.job); } catch (e) { toast(e.message); } });
}

// ------------------------------------------------------------ Cloudflare Tunnel の公開ホスト名
const TN_TARGETS = [["dash", 80], ["cloud", 8081], ["patrol", 8585], ["media", 8096], ["tv", 8888], ["other", null]];
// 地デジ・メディアサーバーは動画を見る画面と分けられないので、Tunnel の行き先には新しく選べないようにする(前に選んだ行は注意付きで残す)
const TN_VIDEO = ["media", "tv"];
function bindTunnelHosts(card, m) {
  const box = card.querySelector("[data-tnrows]"), hidden = card.querySelector('[data-k="hosts_json"]');
  if (!box) return;
  let rows = (m.settings && Array.isArray(m.settings.hosts)) ? m.settings.hosts.map(r => ({...r, host: String(r.host || "").replace(/^[a-z]+:\/\//i, "").split("/")[0]})) : [];
  const sync = () => { hidden.value = JSON.stringify(rows.filter(r => r.host.trim())); };
  const draw = () => {
    box.innerHTML = rows.length ? `${rows.map((r, i) => {
      const port = (TN_TARGETS.find(x => x[0] === r.target) || [0, null])[1];
      return `<div class="tnrow"><div class="row"><input data-tnh="${i}" value="${esc(r.host)}" placeholder="multi-cloud.example.com" autocomplete="off">
          <button data-tnx="${i}" title="${t("gm_del")}">×</button></div>
        <div class="row"><select data-tnt="${i}" style="flex:none;width:auto">${TN_TARGETS.filter(([v]) => !TN_VIDEO.includes(v) || r.target === v).map(([v]) => `<option value="${v}" ${r.target === v ? "selected" : ""}>${t("tn_t_" + v)}</option>`).join("")}</select>
          <span class="muted">${port ? `Service: <code>http://localhost:${port}</code>` : t("tn_t_other_d")}</span></div>${TN_VIDEO.includes(r.target) ? `<p class="err">⚠ ${t("tn_t_video_warn")}</p>` : ""}</div>`; }).join("")}` : `<p class="muted">${t("tn_none")}</p>`;
    // https:// や末尾の / を付けて貼られても、名前だけに直す(保存される形と同じにする)
    const norm = v => v.trim().toLowerCase().replace(/^[a-z]+:\/\//, "").split("/")[0];
    box.querySelectorAll("[data-tnh]").forEach(i => {
      i.oninput = () => { rows[+i.dataset.tnh].host = norm(i.value); sync(); };
      i.onchange = () => { const v = norm(i.value); if (v !== i.value) { i.value = v; rows[+i.dataset.tnh].host = v; sync(); } };
    });
    box.querySelectorAll("[data-tnt]").forEach(s => s.onchange = () => { rows[+s.dataset.tnt].target = s.value; sync(); draw(); });
    box.querySelectorAll("[data-tnx]").forEach(b => b.onclick = () => { rows.splice(+b.dataset.tnx, 1); sync(); draw(); });
  };
  card.querySelector('[data-act="tn-add"]').onclick = () => { rows.push({host: "", target: "cloud"}); sync(); draw(); };
  draw();
}

// ------------------------------------------------------------ Nextcloud のスマホアプリ
function qrSvg(text) { const q = qrcode(0, "M"); q.addData(text); q.make(); return q.createSvgTag({cellSize: 4, margin: 4, scalable: true}); }
function ncMobile(m) {
  const urls = m.mobile.urls || [];
  return `<details data-ncm><summary>${t("nc_mobile")}</summary>
    <p class="muted">${t("nc_mobile_d")}</p>
    <table>${urls.map((u, i) => `<tr><td><code>${esc(u)}</code></td><td><button data-ncqr="${i}">QR</button></td></tr>`).join("")}</table>
    <div data-ncqrbox class="qr hidden"></div>
    <h4>${t("nc_login")}</h4><p class="muted">${t("nc_login_d")}</p>
    <label>${t("nc_server")}<select data-ncs>${urls.map(u => `<option>${esc(u)}</option>`).join("")}</select></label>
    <label>${t("nc_user")}<input data-ncu value="${esc(m.mobile.user || "")}"></label>
    <label>${t("nc_user_pw")}<input data-ncp type="password" placeholder="${esc(t("nc_user_pw_ph"))}"></label>
    <button data-act="nc-login">${t("nc_make")}</button>
    <div data-nclogin class="hidden"></div></details>`;
}
function bindNc(card, m) {
  const box = card.querySelector("[data-ncqrbox]");
  if (!box) return;
  card.querySelectorAll("[data-ncqr]").forEach(b => b.onclick = () => {
    const u = m.mobile.urls[+b.dataset.ncqr];
    box.innerHTML = qrSvg(u) + `<p><code>${esc(u)}</code></p>`; box.classList.remove("hidden");
  });
  card.querySelector('[data-act="nc-login"]').onclick = async () => {
    const out = card.querySelector("[data-nclogin]");
    try {
      const r = await post("/api/cloud/applogin", {server: card.querySelector("[data-ncs]").value,
        user: card.querySelector("[data-ncu]").value, password: card.querySelector("[data-ncp]").value});
      out.innerHTML = `<div class="qr">${qrSvg(r.login)}</div><p class="err">${t("nc_login_warn")}</p>
        <p class="muted">${t("nc_manual")}: ${esc(r.server)} / ${esc(r.user)} / <code>${esc(r.token)}</code></p>`;
      out.classList.remove("hidden");
    } catch (e) { toast(e.message); }
  };
}

// ------------------------------------------------------------ ラジオ
let radioLoaded = false;
const fmtT = s => `${s.slice(4, 6)}/${s.slice(6, 8)} ${s.slice(8, 10)}:${s.slice(10, 12)}`;

async function loadRadio() {
  const mod = STATUS && STATUS.modules.find(m => m.id === "radio");
  const on = mod && mod.enabled;
  $("#radio-off").classList.toggle("hidden", on); $("#radio-on").classList.toggle("hidden", !on);
  if (!on) return;
  if (!radioLoaded) {
    radioLoaded = true;
    const st = await api("/api/radio/stations");
    $("#radio-area").textContent = st.area;
    $("#stations").innerHTML = st.stations.map(s =>
      `<button data-sid="${esc(s.id)}">${s.logo ? `<img src="${esc(s.logo)}" alt="" loading="lazy">` : ""}${esc(s.name)}</button>`).join("");
    $("#stations").querySelectorAll("button").forEach(b => b.onclick = async () => {
      const playing = b.classList.contains("on");
      $("#stations").querySelectorAll("button").forEach(x => x.classList.remove("on"));
      $("#play-err").textContent = "";
      if (outMode() === "pi") {
        if (playing) { await piStop(); return; }
        b.classList.add("on"); await piPlay("live", b.dataset.sid); return;
      }
      const p = $("#player");
      if (playing) { p.pause(); p.removeAttribute("src"); p.load(); return; }
      b.classList.add("on");
      p.src = `/api/radio/live/${b.dataset.sid}?fmt=${$("#out-fmt").value}&t=${Date.now()}`;
      p.play().catch(() => {});
    });
    $("#player").onerror = async () => {
      if (!$("#player").getAttribute("src")) return;
      $("#play-err").textContent = t("play_fail");
      $("#radio-log").textContent = (await api("/api/radio/log")).join("\n");
    };
    $("#out").value = store.get("mfs_out", "browser");
    $("#out-fmt").value = store.get("mfs_fmt", "mp3");
    $("#out").onchange = () => { store.set("mfs_out", $("#out").value); applyOut(); };
    $("#out-fmt").onchange = () => store.set("mfs_fmt", $("#out-fmt").value);
    $("#pi-stop").onclick = piStop;
    $("#pi-vol").onchange = () => { store.set("mfs_vol", $("#pi-vol").value); const w = piState && piState.what; if (piState && piState.playing && w && w.kind !== "timefree") piPlay(w.kind, w.target, w.title); };
    $("#pi-dev").onchange = () => { store.set("mfs_dev", $("#pi-dev").value); const w = piState && piState.what; if (piState && piState.playing && w && w.kind !== "timefree") piPlay(w.kind, w.target, w.title); };
    $("#pi-vol").value = store.get("mfs_vol", "80");
    applyOut();
    $("#pg-station").innerHTML = st.stations.map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
    const days = []; const now = new Date(); if (now.getHours() < 5) now.setDate(now.getDate() - 1);
    for (let i = -7; i <= 6; i++) { const d = new Date(now); d.setDate(d.getDate() + i);
      const v = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
      days.push(`<option value="${v}" ${i === 0 ? "selected" : ""}>${d.getMonth() + 1}/${d.getDate()}</option>`); }
    $("#pg-date").innerHTML = days.join("");
    $("#pg-station").onchange = $("#pg-date").onchange = loadPrograms;
    $("#kw-save").onclick = async () => { await post("/api/radio/keywords", {keywords: $("#kw").value.split("\n")}); toast(t("saved")); setTimeout(loadRes, 3000); };
    $("#r-buffer").onchange = () => post("/api/module/radio/settings", {buffer_sec: $("#r-buffer").value});
  }
  applyOut();
  checkGame(); clearInterval(gameTimer); gameTimer = setInterval(checkGame, 5000);
  $("#r-buffer").value = String((mod.settings || {}).buffer_sec || 30);
  $("#kw").value = (await api("/api/radio/keywords")).join("\n");
  loadPrograms(); loadRes(); loadRecs(); loadRecDest();
  $("#radio-log").textContent = (await api("/api/radio/log")).join("\n");
}

// 番組表のボタン:放送中は「リアルタイムで聴く」、終わった番組(7 日以内・タイムフリー対応)は「タイムフリーで聴く」「保存」、
// タイムフリーの対象外は押せないボタン、まだの番組は「予約」
const ymdhms = d => d.getFullYear() + [d.getMonth() + 1, d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds()].map(x => String(x).padStart(2, "0")).join("");
const tfTarget = p => `${p.station}:${p.ft}:${p.to}`;
// 押してから始まるまでのあいだ、ボタンに「準備中…」を出す(反応が遅いのか、だめなのかが分かるように)
async function busyBtn(b, fn) {
  const label = b.textContent; b.disabled = true; b.textContent = t("tf_wait");
  try { await fn(); } finally { b.disabled = false; b.textContent = label; }
}
function playerWait() {   // ブラウザの再生が始まる(または失敗する)まで待つ
  const pl = $("#player");
  return new Promise(ok => {
    const done = () => { pl.removeEventListener("playing", done); pl.removeEventListener("error", done); clearTimeout(tm); ok(); };
    const tm = setTimeout(done, 30000);
    pl.addEventListener("playing", done); pl.addEventListener("error", done);
  });
}
async function tfOk(p, b) {
  const r = await post("/api/radio/tf-check", {target: tfTarget(p)});
  if (r.ok) return true;
  const row = b.closest(".item");
  if (r.ng && row) {
    row.querySelectorAll('button[data-a="tfplay"],button[data-a="tfsave"]').forEach(x => x.remove());
    const d = document.createElement("button"); d.disabled = true; d.title = r.error; d.textContent = t("tf_ng");
    row.appendChild(d);
  }
  toast(r.error);
  return false;
}
async function loadPrograms() {
  const list = await api(`/api/radio/programs?station=${encodeURIComponent($("#pg-station").value)}&date=${$("#pg-date").value}`);
  const now = ymdhms(new Date()), week = ymdhms(new Date(Date.now() - 7 * 86400000));
  $("#programs").innerHTML = list.map((p, i) => {
    const onair = p.ft <= now && p.to > now, past = p.to <= now, inweek = past && p.ft >= week;
    let btns = "";
    if (onair) btns = `<button data-a="live" data-i="${i}" class="primary">▶ ${t("tf_live")}</button><button data-a="res" data-i="${i}">${t("reserve")}</button>`;
    else if (!past) btns = `<button data-a="res" data-i="${i}">${t("reserve")}</button>`;
    else if (inweek && !p.tf_ng) btns = `<button data-a="tfplay" data-i="${i}" class="primary">⏪ ${t("tf_play")}</button><button data-a="tfsave" data-i="${i}">${t("tf_save")}</button>`;
    else if (inweek) btns = `<button disabled title="${esc(t(p.tf_ng_kind === "part" ? "tf_ng_part" : "tf_ng_d"))}">${t("tf_ng")}</button>`;
    return `<div class="item"><div class="t"><b>${onair ? `<span class="chip ok">${t("tf_onair")}</span> ` : ""}${esc(p.title)}</b><span>${fmtT(p.ft)}–${p.to.slice(8, 10)}:${p.to.slice(10, 12)} ${esc(p.pfm)}</span></div>${btns}</div>`;
  }).join("");
  $("#programs").querySelectorAll("button[data-a]").forEach(b => b.onclick = () => busyBtn(b, async () => {
    const p = list[+b.dataset.i];
    try {
      if (b.dataset.a === "res") { await post("/api/radio/reservations", p); loadRes(); toast(t("reserved_ok")); }
      // タイムフリーは先に radiko に確かめる。配信されていない番組なら、その場で押せないボタンに変える
      if ((b.dataset.a === "tfsave" || b.dataset.a === "tfplay") && !(await tfOk(p, b))) return;
      if (b.dataset.a === "tfsave") { await post("/api/radio/timefree", p); toast(t("tf_saving")); loadRes(); }
      if (b.dataset.a === "live" || b.dataset.a === "tfplay") {
        const tf = b.dataset.a === "tfplay";
        $("#play-err").textContent = "";
        if (outMode() === "pi") { await piPlay(tf ? "timefree" : "live", tf ? tfTarget(p) : p.station, p.title); return; }
        const pl = $("#player");
        pl.src = tf ? `/api/radio/tf?target=${encodeURIComponent(tfTarget(p))}&fmt=${$("#out-fmt").value}&t=${Date.now()}`
                    : `/api/radio/live/${p.station}?fmt=${$("#out-fmt").value}&t=${Date.now()}`;
        pl.play().catch(() => {});
        await playerWait();
      }
    } catch (e) { toast(e.message); }
  }));
}

async function loadRes() {
  const res = await api("/api/radio/reservations");
  $("#reservations").innerHTML = res.map(r =>
    `<div class="item"><div class="t"><b>${esc(r.title)}</b><span>${fmtT(r.ft)} ${esc(r.station)} ${r.source === "keyword" ? "🔑" : ""}${r.source === "family" ? "🏠" : ""}${r.kind === "timefree" ? ` <span class="chip">${t("tf")}</span>` : ""}${r.error ? `<br><span class="err">${esc(r.error)}</span>` : ""}</span></div>
     <span class="chip ${r.state === "done" ? "ok" : r.state === "failed" || r.state === "missed" ? "ng" : r.state === "recording" ? "warn" : ""}">${t(r.kind === "timefree" && r.state === "recording" ? "st_saving" : "st_" + r.state)}${r.kind === "timefree" && r.state === "recording" && r.progress != null ? ` ${r.progress}%` : ""}</span>
     ${r.state === "waiting" ? `<button data-id="${esc(r.id)}">${t("del")}</button>` : ""}</div>`).join("");
  $("#reservations").querySelectorAll("button").forEach(b => b.onclick = async () => {
    await api("/api/radio/reservations", {method: "DELETE", body: {id: b.dataset.id}}); loadRes();
  });
}

async function loadRecs() {
  const recs = await api("/api/radio/recordings");
  $("#recordings").innerHTML = recs.map((r, i) =>
    `<div class="item"><div class="t"><b>${esc(r.name)}</b><span>${fmtBytes(r.size)} · ${r.where === "dest" ? "📁 " + esc(r.dest || "") : t("rd_on_pi")}${r.pending ? ` <span class="chip warn">${t("rd_pending")}</span>` : ""}</span></div>
     <button data-a="play" data-i="${i}">${t("play")}</button>
     <a href="/api/radio/file/${encodeURIComponent(r.name)}?dl=1"><button>${t("dl")}</button></a>
     <button data-a="del" data-i="${i}" class="danger">${t("del")}</button></div>`).join("");
  $("#recordings").querySelectorAll("button[data-a]").forEach(b => b.onclick = async () => {
    const r = recs[+b.dataset.i];
    if (b.dataset.a === "play") {
      if (outMode() === "pi") { await piPlay("file", r.name); return; }
      const p = $("#player"); p.src = "/api/radio/file/" + encodeURIComponent(r.name); p.play().catch(() => {});
    }
    if (b.dataset.a === "del" && confirm(t("confirm_del"))) { await api("/api/radio/recordings", {method: "DELETE", body: {name: r.name}}); loadRecs(); }
  });
}

async function loadRecDest() {
  const d = await api("/api/radio/dest");
  $("#rec-dest-box").innerHTML = `<h3 style="margin-top:12px">${t("rd_dest")}</h3>
    <p class="muted">${t("rd_dest_moved")}</p>
    ${d.remote ? `<p class="muted">${t(d.tmp_local ? "rd_dest_tmp" : "rd_dest_direct_net")}</p>` : ""}
    ${d.pending ? `<p class="muted">⚠ ${t("rd_pending_n").replace("%n", d.pending)}</p>` : ""}
    ${d.legacy ? `<p class="pwarn">${t("rd_legacy").replace("%s", esc(d.legacy))}</p><div class="row"><button id="rd-legacy-off">${t("rd_legacy_off")}</button></div>` : ""}`;
  if ($("#rd-legacy-off")) $("#rd-legacy-off").onclick = async () => {
    if (!confirm(t("rd_legacy_q"))) return;
    try { await post("/api/radio/dest", {dest: ""}); toast(t("saved")); loadRecDest(); loadRecs(); } catch (e) { toast(e.message); }
  };
}

// ------------------------------------------------------------ クラウドストレージ
let CL = null;
const CL_FIELD = {
  host: () => `<label><span>${t("cl_host")}</span><input data-f="host" autocapitalize="off" autocomplete="off" placeholder="192.168.1.20"></label>`,
  share: () => `<label><span>${t("cl_share")}</span><input data-f="share" autocapitalize="off" autocomplete="off" placeholder="${t("cl_share_ph")}"></label>`,
  smb1: () => `<label class="chk"><input type="checkbox" data-f="smb1"><span>${t("cl_smb1")}</span></label><p class="muted">${t("cl_smb1_d")}</p>`,
  domain: () => `<details><summary class="muted">${t("cl_domain")}</summary><input data-f="domain" autocapitalize="off" autocomplete="off" placeholder="WORKGROUP"></details>`,
  url: () => `<label><span>${t("cl_url")}</span><input data-f="url" autocapitalize="off" placeholder="https://"></label>`,
  user: (p) => `<label><span>${t(["mega", "filen"].includes(p) ? "cl_email" : "cl_user")}</span><input data-f="user" autocapitalize="off" autocomplete="off"></label>`,
  password: () => `<label><span>${t("cl_pw")}</span><input data-f="password" type="password" autocomplete="new-password"></label>`,
  twofa: () => `<label><span>${t("cl_twofa")}</span><input data-f="twofa" inputmode="numeric" autocomplete="one-time-code"></label>`,
  api_key: () => `<details><summary class="muted">${t("cl_apikey")}</summary><input data-f="api_key" type="password" autocomplete="off"></details>`,
  gclient: () => `<details><summary class="muted">${t("cl_gclient")}</summary>
    <p class="muted">${t("cl_gclient_d")}</p>
    <label><span>${t("cl_gclient_id")}</span><input data-f="client_id" autocapitalize="off" autocomplete="off" placeholder="123456-abc.apps.googleusercontent.com"></label>
    <label><span>${t("cl_gclient_secret")}</span><input data-f="client_secret" type="password" autocomplete="off" placeholder="GOCSPX-…"></label></details>`,
  region: () => `<label><span>${t("cl_region")}</span><select data-f="region"><option value="us">${t("cl_region_us")}</option><option value="eu">${t("cl_region_eu")}</option></select></label>`,
};
async function loadCloud() {
  CL = await api("/api/cloud");
  $("#cl-warn").textContent = CL.rclone ? "" : t("cl_old_rclone");
  $("#cl-warn").classList.toggle("hidden", CL.rclone);
  const sel = $("#cl-provider"), cur = sel.value;
  sel.innerHTML = CL.providers.map(p => `<option value="${p.id}">${esc(p.label)}</option>`).join("");
  if (cur && CL.providers.some(p => p.id === cur)) sel.value = cur;
  clFields();
  $("#cl-list").innerHTML = CL.entries.length ? CL.entries.map(e => `
    <div class="item"><div class="t"><b>${esc(e.name)} <span class="muted">${esc(e.label)}${e.summary ? " · " + esc(e.summary) : ""}</span>
        <span class="chip ${e.mounted ? "ok" : "ng"}">${t(e.mounted ? "cl_mounted" : "cl_unmounted")}</span>${e.leftover ? ` <span class="chip warn" title="${esc(t("cl_leftover_d"))}">${t("cl_leftover").replace("%s", e.leftover)}</span>` : ""}</b>
      <span>${t("cl_jf")} <code>${esc(e.jellyfin)}</code></span></div>
      <label class="row" style="flex:none;margin:0"><label class="switch"><input type="checkbox" data-rw="${esc(e.name)}" ${e.readonly ? "" : "checked"}><span></span></label>
        <span class="muted">${t(e.readonly ? "cl_ro_short" : "cl_rw")}</span></label>
      <button data-edit="${esc(e.name)}">${t("cl_edit")}</button>
      <button data-rm="${esc(e.name)}" class="danger">${t("cl_remove")}</button></div>`).join("")
    : `<p class="muted">${t("cl_none")}</p>`;
  $("#cl-list").querySelectorAll("[data-rw]").forEach(c => c.onchange = async () => {
    if (c.checked && !confirm(t("cl_confirm_rw"))) { c.checked = false; return; }
    const r = await post("/api/cloud/mode", {name: c.dataset.rw, readonly: !c.checked}); showJob(r.job, loadCloud);
  });
  $("#cl-list").querySelectorAll("[data-rm]").forEach(b => b.onclick = async () => {
    if (!confirm(t("cl_confirm_rm"))) return;
    const r = await api("/api/cloud", {method: "DELETE", body: {name: b.dataset.rm}}); showJob(r.job, loadCloud);
  });
  $("#cl-list").querySelectorAll("[data-edit]").forEach(b => b.onclick = () => {
    const e = CL.entries.find(x => x.name === b.dataset.edit);
    $("#cl-provider").value = e.provider; clFields();
    $("#cl-name").value = e.name; $("#cl-cache").value = e.cache_gb; $("#cl-ro").checked = e.readonly;
    const s1 = $("#cl-fields").querySelector('[data-f="smb1"]'); if (s1) s1.checked = !!e.smb1;
    $("#cl-form").open = true; $("#cl-hint").textContent += " " + t("cl_keep_pw");
  });
}
function clFields() {
  const id = $("#cl-provider").value, p = CL.providers.find(x => x.id === id);
  if (!p) return;
  const oauth = p.auth === "oauth";
  $("#cl-fields").innerHTML = p.fields.filter(f => CL_FIELD[f]).map(f => CL_FIELD[f](id)).join("");
  $("#cl-oauth").classList.toggle("hidden", !oauth);
  $("#cl-oauth-link").innerHTML = ""; $("#cl-oauth-url").value = "";
  $("#cl-name").placeholder = id + "-1";
  $("#cl-hint").textContent = t(oauth ? "cl_hint_oauth" : "cl_hint_" + id);
}
$("#cl-provider").onchange = clFields;
$("#cl-oauth-start").onclick = async () => {
  $("#cl-oauth-link").textContent = "…";
  try {
    const f = k => { const i = $("#cl-fields").querySelector(`[data-f="${k}"]`); return i ? i.value : ""; };
    const r = await post("/api/cloud/oauth/start", {provider: $("#cl-provider").value, client_id: f("client_id"), client_secret: f("client_secret")});
    $("#cl-oauth-link").innerHTML = `<a href="${esc(r.auth_url)}" target="_blank" rel="noopener">${t("cl_oauth_open")}</a>`;
  } catch (e) { $("#cl-oauth-link").textContent = ""; toast(e.message); }
};
// 貼り付けたアドレスを確かめる(許可前のリンクや、別のページのアドレスを貼る間違いが多いため)
function clCheckOauth(v, quiet) {
  v = (v || "").trim();
  if (!v) return t("cl_oauth_empty");
  if (/127\.0\.0\.1:53682\/auth/.test(v)) return t("cl_oauth_before");
  if (/^http:\/\/(127\.0\.0\.1|localhost):53682\//.test(v)) return /[?&]code=/.test(v) ? "" : t("cl_oauth_nocode");
  if (/--->[\s\S]*<---/.test(v)) return "";                       // rclone authorize の出力(手動)
  if (/accounts\.google\.com\/signin\/oauth\/error/.test(v)) {   // Google が rclone 共用の入口を混雑で止めた
    return t("cl_oauth_ratelimit");
  }
  if (/accounts\.google|login\.microsoftonline|login\.live|dropbox\.com\/oauth|account\.box\.com|pcloud\.com/.test(v)) return t("cl_oauth_before");
  return t("cl_oauth_wrong");
}
$("#cl-oauth-url").addEventListener("change", e => {
  const msg = e.target.value.trim() ? clCheckOauth(e.target.value) : "";
  e.target.classList.toggle("bad", !!msg);
  if (msg) toast(msg);
});
$("#cl-save").onclick = async () => {
  const pr = CL.providers.find(x => x.id === $("#cl-provider").value);
  if (pr && pr.auth === "oauth") {
    const msg = clCheckOauth($("#cl-oauth-url").value);
    if (msg) { toast(msg); $("#cl-oauth-url").focus(); return; }
  }
  const body = {provider: $("#cl-provider").value, name: $("#cl-name").value, cache_gb: +$("#cl-cache").value,
                readonly: $("#cl-ro").checked, oauth_url: $("#cl-oauth-url").value};
  $("#cl-fields").querySelectorAll("[data-f]").forEach(i => body[i.dataset.f] = i.type === "checkbox" ? i.checked : i.value);
  try {
    const r = await post("/api/cloud", body);
    $("#cl-fields").querySelectorAll("input[type=password]").forEach(i => i.value = "");
    $("#cl-oauth-url").value = ""; $("#cl-oauth-link").innerHTML = "";
    showJob(r.job, loadCloud);
  } catch (e) { toast(e.message); }
};

// ------------------------------------------------------------ 機能ごとの保存先
async function loadStorageFeatures() {
  const d = await api("/api/storage");
  const free = u => u && u.free != null ? `${t("sf_free")} ${fmtBytes(u.free)}` : "";
  const kindChip = k => k === "net" ? `<span class="chip warn">${t("pl_net")}</span>` : `<span class="chip">${t("pl_local")}</span>`;
  const fragile = new Set(d.fragile || []);
  $("#sf-list").innerHTML = d.rows.map(r => {
    const opts = [`<option value="" ${r.custom ? "" : "selected"}>${t("sf_common")} (${esc(d.common)})</option>`]
      .concat(d.candidates.map(c => `<option value="${esc(c.path)}" data-kind="${c.kind}" ${r.custom && r.path === c.path ? "selected" : ""}>${esc(c.label)} — ${esc(c.path)}${c.kind === "net" ? " ☁" : ""} (${free(c)})</option>`));
    if (r.custom && !d.candidates.some(c => c.path === r.path)) opts.push(`<option value="${esc(r.path)}" data-kind="${r.kind}" selected>${esc(r.path)}</option>`);
    const warn = r.custom && r.kind === "net" && fragile.has(r.id) ? `<p class="err" style="flex-basis:100%;margin:4px 0 0">⚠ ${t("pl_fragile")}</p>` : "";
    return `<div class="item" style="flex-wrap:wrap"><div class="t" style="min-width:180px"><b>${t("m_" + r.id)}</b>
        <span><code>${esc(r.folder)}</code> · ${free(r)}</span></div>
      <select data-sf="${r.id}" style="width:auto;flex:1;min-width:220px">${opts.join("")}</select>
      <label class="row" style="flex:none;margin:0"><input type="checkbox" data-sfmove="${r.id}" checked style="width:auto;flex:none;min-width:0"> ${t("sf_move")}</label>
      <button data-sfgo="${r.id}">${t("sf_change")}</button>${warn}
      ${r.id === "radio" ? `<div id="sf-radio-tmp" style="flex-basis:100%"></div>` : ""}</div>`;
  }).join("");
  const rrow = d.rows.find(r => r.id === "radio");
  if (rrow) radioTmpUi(d, rrow);
  $("#sf-list").querySelectorAll("[data-sfgo]").forEach(b => b.onclick = async () => {
    const id = b.dataset.sfgo, move = $(`[data-sfmove="${id}"]`).checked, sel = $(`[data-sf="${id}"]`);
    const kind = sel.selectedOptions[0] && sel.selectedOptions[0].dataset.kind;
    // クラウドやキット外の NAS は、切れると壊れやすい機能では注意を出す
    if (kind === "net" && fragile.has(id) && !confirm(t("pl_fragile_q").replace("%s", t("m_" + id)))) return;
    if (!confirm(t(move ? "sf_confirm_move" : "sf_confirm_nomove"))) return;
    try { const r = await post("/api/storage", {module: id, path: sel.value, move}); showJob(r.job, loadStorageFeatures); }
    catch (e) { toast(e.message); }
  });
  // 保存先の候補
  $("#pl-list").innerHTML = d.candidates.length ? d.candidates.map(c => `
    <div class="item"><div class="t"><b>${esc(c.label)} ${kindChip(c.kind)}</b><span><code>${esc(c.path)}</code> · ${free(c)}</span></div>
      <button data-plrm="${esc(c.path)}" class="danger">${t("del")}</button></div>`).join("")
    : `<p class="muted">${t("pl_none")}</p>`;
  $("#pl-list").querySelectorAll("[data-plrm]").forEach(b => b.onclick = async () => {
    if (!confirm(t("pl_rm_q"))) return;
    try { await post("/api/storage/places", {action: "remove", path: b.dataset.plrm}); loadStorageFeatures(); } catch (e) { toast(e.message); }
  });
}
$("#pl-add").onclick = () => plBrowse("");

// ラジオ:保存先がクラウド・キット外の NAS のときの「ローカルの一時保存」
async function radioTmpUi(d, row) {
  const box = $("#sf-radio-tmp");
  if (!box) return;
  let r;
  try { r = await api("/api/radio/dest"); } catch (e) { return; }
  if (!r.remote) { box.innerHTML = `<p class="muted" style="margin:4px 0 0">${t("rt_direct")}</p>`; return; }
  const free = r.tmp_free != null ? fmtBytes(r.tmp_free) : "-";
  const low = r.tmp_free != null && r.tmp_free < 2e9;
  const local = d.candidates.filter(c => c.kind === "local");
  const opts = [`<option value="" ${r.tmp_root_set ? "" : "selected"}>${t("rt_auto")} (${esc(r.tmp_root_set ? "" : r.tmp_root)})</option>`]
    .concat(local.map(c => `<option value="${esc(c.path)}" ${r.tmp_root_set === c.path ? "selected" : ""}>${esc(c.label)} — ${esc(c.path)}</option>`));
  box.innerHTML = `<div class="row" style="margin-top:6px"><label class="switch"><input type="checkbox" id="rt-on" ${r.tmp_local ? "checked" : ""}><span></span></label> ${t("rt_on")}</div>
    ${r.tmp_local ? `<label>${t("rt_where")}<select id="rt-root">${opts.join("")}</select></label>
      <label>${t("rt_keep")}<select id="rt-keep"><option value="0" ${r.tmp_keep ? "" : "selected"}>${t("rt_keep_del")}</option>
        <option value="1" ${r.tmp_keep ? "selected" : ""}>${t("rt_keep_keep")}</option></select></label>
      <p class="muted">${t(r.tmp_keep ? "rt_keep_d1" : "rt_keep_d0")}</p>
      <p class="muted">${t("rt_note")}</p>
      ${r.tmp_sd ? `<p class="pwarn">⚠ ${t("rt_sd")}</p>` : ""}
      <p class="${low ? "pwarn" : "muted"}">${t("rt_free").replace("%s", free)}${r.pending ? " · " + t("rd_pending_n").replace("%n", r.pending) : ""}${low ? " — " + t("rt_low") : ""}</p>`
    : `<p class="err">⚠ ${t("rt_off_warn")}</p>`}
    <div class="row"><button id="rt-save">${t("save")}</button></div>`;
  $("#rt-on").onchange = () => { if (!$("#rt-on").checked && !confirm(t("rt_off_warn"))) $("#rt-on").checked = true; };
  $("#rt-save").onclick = async () => {
    try { await post("/api/radio/tmp", {on: $("#rt-on").checked, root: $("#rt-root") ? $("#rt-root").value : r.tmp_root_set, keep: $("#rt-keep") ? $("#rt-keep").value === "1" : r.tmp_keep});
      toast(t("saved")); radioTmpUi(d, row); } catch (e) { toast(e.message); }
  };
}

// フォルダを選ぶ画面(/srv・/mnt・/media の中だけ。新しいフォルダも作れる)
async function plBrowse(path) {
  const box = $("#pl-browser");
  let d;
  try { d = await api("/api/storage/browse?path=" + encodeURIComponent(path)); } catch (e) { toast(e.message); return; }
  box.classList.remove("hidden");
  box.innerHTML = `<div class="item" style="flex-direction:column;align-items:stretch">
    <div class="row"><b style="flex:1">${d.path ? `<code>${esc(d.path)}</code>` : t("pl_pick")}</b>
      ${d.path ? `<button data-plup>${t("pl_up")}</button>` : ""}<button data-plclose>${t("close")}</button></div>
    ${d.path && d.kind === "net" ? `<p class="muted">☁ ${t("pl_net_d")}</p>` : ""}
    <div class="list pl-dirs">${d.dirs.map((x, i) => `<button class="pl-dir" data-pli="${i}">📁 ${esc(x.name)}</button>`).join("") || `<p class="muted">${t("pl_empty")}</p>`}</div>
    ${d.can_create ? `<div class="row"><input data-plnew placeholder="${t("pl_new_ph")}"><button data-plmk>${t("pl_mkdir")}</button></div>` : ""}
    ${d.path ? `<div class="row"><input data-plname placeholder="${t("pl_name_ph")}" value="${esc(d.path.split("/").pop())}"><button data-pluse class="primary">${t("pl_use")}</button></div>` : ""}
  </div>`;
  box.querySelectorAll("[data-pli]").forEach(b => b.onclick = () => plBrowse(d.dirs[+b.dataset.pli].path));
  const q = s => box.querySelector(s);
  if (q("[data-plup]")) q("[data-plup]").onclick = () => plBrowse(d.parent || "");
  q("[data-plclose]").onclick = () => { box.classList.add("hidden"); box.innerHTML = ""; };
  if (q("[data-plmk]")) q("[data-plmk]").onclick = async () => {
    const name = q("[data-plnew]").value.trim(); if (!name) return;
    try { await post("/api/storage/mkdir", {path: d.path, name}); plBrowse(d.path + "/" + name); } catch (e) { toast(e.message); }
  };
  if (q("[data-pluse]")) q("[data-pluse]").onclick = async () => {
    try { await post("/api/storage/places", {path: d.path, name: q("[data-plname]").value}); box.classList.add("hidden"); box.innerHTML = "";
      toast(t("saved")); loadStorageFeatures(); } catch (e) { toast(e.message); }
  };
}

// ------------------------------------------------------------ 保存先
// SSD への引っ越し(microSD で動いている環境を、USB / NVMe の SSD に OS ごと移す)
async function loadMigrate() {
  const panel = $("#migrate-panel"), box = $("#migrate");
  let st;
  try { st = await api("/api/migrate"); } catch (e) { panel.classList.add("hidden"); return; }
  panel.classList.remove("hidden");
  const gb = n => (n / 1e9).toFixed(n < 1e11 ? 1 : 0) + " GB";
  const L = st.last;
  const lastHtml = L ? `<div class="${L.state === "done" || L.state === "booted" ? "" : "pwarn"}" style="margin-bottom:8px"><b>${t("mg_last")}</b>: ${t("mg_st_" + L.state)}
      <span class="muted">(${new Date((L.ended || L.started) * 1000).toLocaleString()}${L.target ? "、" + esc(L.target) : ""})</span>
      ${L.error ? `<br>${esc(L.error)}` : ""}${st.running ? ` <a href="#" id="mg-follow">${t("mg_follow")}</a>` : ""}
      ${(L.log || []).length ? `<details><summary>${t("mg_log")}</summary><pre class="log">${esc(L.log.join("\n"))}</pre></details>` : ""}</div>` : "";
  // 起動の順番:いまの設定を読んで、押すと逆にする(SSD が先 ⇔ microSD が先)
  const boLine = st.boot_order ? `<p>${t("mg_bo_now")}: <b>${esc(st.boot_order_text)}</b> <span class="muted">(BOOT_ORDER=${esc(st.boot_order)})</span></p>` : "";
  const boBtn = st.boot_order ? `<div class="row"><button id="mg-bo" data-first="${st.sd_first ? "ssd" : "sd"}">${t(st.sd_first ? "mg_bo_ssd" : "mg_bo_sd")}</button></div>` : "";
  const boHtml = L && L.state === "done" && st.from_sd ? `<div class="pwarn">${t(st.sd_first ? "mg_still_sd" : "mg_still_sd2")}${boLine}${boBtn}</div>` : "";
  const bindBo = () => { const b = $("#mg-bo"); if (b) b.onclick = async () => {
    try { const r = await post("/api/migrate/bootorder", {first: b.dataset.first}); showJob(r.job, loadMigrate); } catch (e) { toast(e.message); } }; };
  if (!st.from_sd) { box.innerHTML = lastHtml + `<p class="muted">${t("mg_done").replace("%s", esc(st.boot_disk || st.root))}</p>` + (st.boot_order ? `<div>${boLine}${boBtn}<p class="muted">${t("mg_bo_note")}</p></div>` : ""); bindBo(); return; }
  if (st.running) { box.innerHTML = lastHtml; const f = $("#mg-follow");
    if (f) f.onclick = async e => { e.preventDefault(); const a = await api("/api/activity"); const j = a.find(x => x.title === "外付けのディスクへの引っ越し" || x.title === "SSD への引っ越し"); if (j) showJob(j.id, loadMigrate); };
    return; }
  const ok = st.targets.filter(x => !x.busy.length && x.enough);
  const opt = st.targets.map(x => `<option value="${esc(x.path)}" ${!x.busy.length && x.enough ? "" : "disabled"}>${esc(x.path)} — ${esc(x.model || "?")}(${x.kind ? t("mg_k_" + x.kind) + "、" : ""}${gb(x.size)}${x.tran ? "、" + esc(x.tran.toUpperCase()) : ""})${x.busy.length ? " — " + t("mg_busy") : !x.enough ? " — " + t("mg_small") : ""}</option>`).join("");
  const redo = !!boHtml;   // 引っ越しは済んでいる:やり直しは畳んでおく(ふだんは「起動の順番」だけ押せばよい)
  box.innerHTML = lastHtml + boHtml + (redo ? `<details class="mgredo"><summary>${t("mg_redo")}</summary>` : "") + `<p class="muted">${t("mg_d").replace("%s", gb(st.used))}</p>
    ${st.targets.length ? `<label>${t("mg_target")}<select id="mg-dev">${opt}</select></label>
      <div id="mg-parts" class="muted"></div>
      <div id="mg-speed"></div>
      <label class="chk"><input type="checkbox" id="mg-order" checked><span>${t("mg_order")}</span></label>
      <div class="pwarn">${t("mg_warn")}</div>
      <div class="row"><button class="warn" id="mg-go" ${ok.length ? "" : "disabled"}>${t("mg_btn")}</button></div>` : `<p>${t("mg_none")}</p>`}
    <div class="row"><button id="mg-reload">${t("mg_reload")}</button></div>` + (redo ? "</details>" : "");
  $("#mg-reload").onclick = loadMigrate;
  bindBo();
  const sel = $("#mg-dev");
  if (!sel) return;
  const first = ok.find(x => x.kind !== "rm") || ok[0]; if (first) sel.value = first.path;   // 取り外しできるメディアは後回し
  const parts = () => { const x = st.targets.find(y => y.path === sel.value);
    $("#mg-parts").innerHTML = x && x.parts.length ? t("mg_parts") + " " + x.parts.map(p => `<code>${esc(p.path)}</code> ${esc(p.label || p.fstype || "")} ${gb(p.size)}`).join("、") : "";
    $("#mg-speed").innerHTML = (x && x.kind === "rm" ? `<p class="pwarn">${t("mg_w_rm")}</p>` : "")
      + (x && x.kind === "hdd" ? `<p class="muted">${t("mg_w_hdd")}</p>` : "")
      + (x && x.usb_speed && +x.usb_speed < 5000 ? `<p class="pwarn">${t("mg_slow").replace("%s", esc(x.usb_speed))}</p>` : ""); };
  sel.onchange = parts; parts();
  $("#mg-go").onclick = async () => {
    const x = st.targets.find(y => y.path === sel.value);
    if (!x) return;
    const word = prompt(t("mg_q").replace("%s", `${x.path} — ${x.model || "?"}(${gb(x.size)})`));
    if (word === null) return;
    if (word.trim() !== t("mg_word")) { toast(t("mg_word_ng")); return; }
    try { const r = await post("/api/migrate", {target: x.path, boot_order: $("#mg-order").checked}); showJob(r.job, loadMigrate); } catch (e) { toast(e.message); }
  };
}
document.addEventListener("click", e => { const a = e.target.closest("[data-gomig]"); if (!a) return; e.preventDefault();
  const b = document.querySelector('#tabs button[data-tab="storage"]'); if (b) b.click(); });

async function loadStorage() {
  const disks = (await api("/api/disks")).filter(d => !d.hidden);
  $("#disks").innerHTML = disks.map((d, i) =>
    `<div class="item"><div class="t"><b>${esc(d.label || d.path)} <span class="muted">${esc(d.model || "")}</span></b>
      <span>${esc(d.path)} · ${esc(d.fstype || "-")} · ${fmtBytes(d.size)} ${d.mount ? "· " + esc(d.mount) : ""}</span></div>
      ${d.system ? `<span class="chip">${t("system")}</span>` : d.mount
        ? `<button data-pladd="${esc(d.mount)}">${t("pl_add_here")}</button><button data-use="${esc(d.mount)}">${t("use_here")}</button>` : `<button data-m="${i}">${t("mount")}</button>`}</div>`).join("");
  $("#disks").querySelectorAll("[data-pladd]").forEach(b => b.onclick = () => { plBrowse(b.dataset.pladd); $("#pl-browser").scrollIntoView({behavior: "smooth", block: "center"}); });
  $("#disks").querySelectorAll("[data-m]").forEach(b => b.onclick = async () => {
    if (!confirm(t("confirm_mount"))) return;
    try { const r = await post("/api/disks/mount", {path: disks[+b.dataset.m].path}); showJob(r.job, loadStorage); } catch (e) { toast(e.message); }
  });
  $("#disks").querySelectorAll("[data-use]").forEach(b => b.onclick = () => { $("#root-path").value = b.dataset.use + "/multi-frost-server"; });
}
$("#root-save").onclick = async () => {
  try { const r = await post("/api/data_root", {path: $("#root-path").value}); toast(r.note); refresh(); } catch (e) { toast(e.message); }
};

// ------------------------------------------------------------ 仮の変更(2分以内に新しいアドレスで確定)
let ipTimer = null;
function showPending(r, box) {
  const port = location.port && !["80", ""].includes(location.port) ? ":" + location.port : "";
  const urls = [r.address ? `http://${r.address}${port}/?netconfirm=${r.token}` : null, `http://${r.host}${port}/?netconfirm=${r.token}`].filter(Boolean);
  let left = r.seconds;
  const draw = () => { $(box).innerHTML = left > 0 ? `<p class="err">${t("ip_pending")} (${t("ip_left")} ${left}${t("ip_sec")})</p>` +
    urls.map(u => `<p><a href="${esc(u)}" target="_blank" rel="noopener">${t("ip_open")} ${esc(u.split("/?")[0])}</a></p>`).join("")
    : `<p class="muted">${t("ip_timeout")}</p>`; };
  draw(); clearInterval(ipTimer); ipTimer = setInterval(() => { left--; if (left <= 0) clearInterval(ipTimer); draw(); }, 1000);
}

// ------------------------------------------------------------ 有線 LAN / Wi-Fi の使い分けと Wi-Fi の接続先
async function loadLink() {
  let d;
  try { d = await api("/api/link"); } catch (e) { $("#link").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const eth = d.devices.eth, wifi = d.devices.wifi;
  const st = (x, k) => !x ? `<span class="muted">${t("ln_none")}</span>`
    : x.ip ? `<span class="chip ok">${t("ln_on")}</span>`
    : `<span class="chip">${k === "eth" && !x.carrier ? t("ln_nocable") : t("ln_off")}</span>`;
  const modes = [["auto", t("ln_auto"), t("ln_auto_d")], ["wired", t("ln_wired"), t("ln_wired_d")], ["wifi", t("ln_wifi"), t("ln_wifi_d")]];
  // アダプタごとのカードの見出し(状態)
  const sig = JSON.stringify([eth && eth.ip, wifi && wifi.ip]);   // つながり方が変わったら IP アドレスの欄も読み直す
  if (window._lnSig !== undefined && window._lnSig !== sig) loadIp();
  window._lnSig = sig;
  $("#nic-eth-st").innerHTML = st(eth, "eth");
  $("#nic-wifi-st").innerHTML = st(wifi, "wifi") + (wifi && !d.radio ? ` <span class="chip">${t("ln_radio_off")}</span>` : "");
  $("#nic-wifi").classList.toggle("nicoff", !wifi);
  $("#nic-eth").classList.toggle("nicoff", !eth);
  $("#link").innerHTML = `
    <div class="ln-modes">${modes.map(([v, l, h]) => `<label class="ln-mode ${d.mode === v ? "on" : ""}"><input type="radio" name="lnmode" value="${v}" ${d.mode === v ? "checked" : ""}>
      <b>${l}</b><span class="muted">${h}</span></label>`).join("")}</div>
    <div class="row"><button id="ln-apply">${t("ip_apply")}</button></div>
    ${d.last_error ? `<p class="err">${esc(d.last_error)}</p>` : ""}<div id="ln-pending"></div>`;
  document.querySelectorAll("[name=lnmode]").forEach(r => r.onchange = () =>
    document.querySelectorAll(".ln-mode").forEach(l => l.classList.toggle("on", l.contains(r) ? r.checked : false)));
  $("#ln-apply").onclick = async () => {
    const m = document.querySelector("[name=lnmode]:checked").value;
    if (m === d.mode) return;
    if (!confirm(t("ip_confirm"))) return;
    try { showPending(await post("/api/link/mode", {mode: m}), "#ln-pending"); } catch (e) { toast(e.message); }
  };
  // Wi-Fi の接続先
  if (!wifi) { $("#wlist").innerHTML = `<p class="muted">${t("ln_none")}</p>`; return; }
  const saved = d.profiles.filter(p => p.type === "wifi");
  $("#wlist").innerHTML = `
    <table>${saved.map(p => `<tr><td>${p.active ? "✓ " : ""}<b>${esc(p.ssid || p.name)}</b> <span class="muted">${esc(p.name)}</span></td>
      <td>${p.active ? `<span class="chip ok">${t("ln_on")}</span>` : `<button data-lnup="${esc(p.ssid)}">${t("ln_use")}</button>`}
      <button data-lnrm="${esc(p.name)}">${t("gm_del")}</button></td></tr>`).join("") || `<tr><td class="muted">${t("gm_empty")}</td></tr>`}</table>
    <div class="row"><button id="ln-scan">${t("ln_scan")}</button><button id="ln-hidden">${t("ln_hidden")}</button></div>
    <div id="ln-scanres"></div><div id="ln-form"></div><div id="ln-wpending"></div>
    <p class="muted">${t("ln_wl_d")}</p>`;
  const form = (ssid, security, hidden) => {
    $("#ln-form").innerHTML = `<div class="item" style="flex-direction:column;align-items:stretch">
      ${hidden ? `<label>${t("ln_ssid")}<input id="ln-ssid"></label>` : `<b>${esc(ssid)}</b>`}
      ${security || hidden ? `<label>${t("ln_pw")}<input id="ln-pw" type="password" autocomplete="off"></label>` : `<p class="muted">${t("ln_open")}</p>`}
      <div class="row"><button id="ln-go">${t("ln_connect")}</button></div></div>`;
    $("#ln-go").onclick = async () => {
      const s = hidden ? $("#ln-ssid").value : ssid;
      if (!confirm(t("ip_confirm"))) return;
      try { showPending(await post("/api/link/connect", {ssid: s, password: ($("#ln-pw") || {}).value || "", hidden, security: security || ""}), "#ln-wpending"); $("#ln-form").innerHTML = ""; }
      catch (e) { toast(e.message); }
    };
  };
  document.querySelectorAll("[data-lnup]").forEach(b => b.onclick = async () => {
    if (!confirm(t("ip_confirm"))) return;
    try { showPending(await post("/api/link/connect", {ssid: b.dataset.lnup}), "#ln-wpending"); } catch (e) { toast(e.message); } });
  document.querySelectorAll("[data-lnrm]").forEach(b => b.onclick = async () => {
    if (!confirm(t("gm_del_q").replace("%s", b.dataset.lnrm))) return;
    try { await post("/api/link/forget", {name: b.dataset.lnrm}); loadLink(); } catch (e) { toast(e.message); } });
  $("#ln-hidden").onclick = () => form("", "WPA2", true);
  $("#ln-scan").onclick = async () => {
    $("#ln-scanres").innerHTML = `<p class="muted">${t("ln_scanning")}</p>`;
    let r;
    try { r = await api("/api/link/scan"); } catch (e) { $("#ln-scanres").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    $("#ln-scanres").innerHTML = `<table>${r.map((n, i) => `<tr><td>${n.in_use ? "✓ " : ""}<b>${esc(n.ssid)}</b> ${n.security ? "🔒" : ""}
      <span class="muted">${n.band} · ${t("wf_signal")} ${n.signal}</span>${n.saved ? ` <span class="chip">${t("ln_saved")}</span>` : ""}</td>
      <td>${n.in_use ? "" : `<button data-lnpick="${i}">${t("ln_choose")}</button>`}</td></tr>`).join("") || `<tr><td class="muted">${t("gm_empty")}</td></tr>`}</table>`;
    document.querySelectorAll("[data-lnpick]").forEach(b => b.onclick = () => {
      const n = r[+b.dataset.lnpick];
      if (n.saved) { const btn = document.querySelector(`[data-lnup="${CSS.escape(n.ssid)}"]`); if (btn) { btn.click(); return; } }
      form(n.ssid, n.security, false);
    });
  };
}

// ------------------------------------------------------------ IP アドレス(DHCP / 固定)
document.querySelectorAll('details[data-nicsec$="-ip"]').forEach(dt => dt.addEventListener("toggle", () => { if (dt.open) loadIp(); }));
async function loadIp() {
  const box = {wired: $("#ipcfg-eth"), wifi: $("#ipcfg-wifi")};
  const sum = {wired: $("#nic-eth-sum"), wifi: $("#nic-wifi-sum")};
  // 取得には数秒かかる。ケーブルを挿した直後などで失敗したら、理由と「読み込み直す」を出す(空のままにしない)
  for (const k of ["wired", "wifi"]) if (!box[k].innerHTML.trim()) box[k].innerHTML = `<p class="muted">${t("ip_loading")}</p>`;
  let d;
  try { d = await api("/api/net"); } catch (e) {
    for (const k of ["wired", "wifi"]) box[k].innerHTML = `<p class="err">${esc(e.message)}</p><div class="row"><button data-ipreload>${t("ip_reload")}</button></div>`;
    document.querySelectorAll("[data-ipreload]").forEach(b => b.onclick = loadIp);
    return;
  }
  for (const k of ["wired", "wifi"]) { box[k].innerHTML = `<p class="muted">${t("ad_ip_none")}</p>`; sum[k].innerHTML = ""; }
  d.connections.forEach((c, i) => {
    const k = c.type === "wifi" ? "wifi" : "wired";
    sum[k].innerHTML = `<code>${esc(c.address)}/${c.prefix}</code> <span class="chip">${t(c.method === "manual" ? "ip_manual" : "ip_auto")}</span>
      <span class="muted">${esc(c.name)}${c.gateway ? " · GW " + esc(c.gateway) : ""}</span>`;
    box[k].innerHTML = `<div data-ipbox="${i}">
      <label>${t("ip_mode")}<select data-ip="mode" data-i2="${i}"><option value="auto" ${c.method === "auto" ? "selected" : ""}>${t("ip_auto")}</option>
        <option value="manual" ${c.method === "manual" ? "selected" : ""}>${t("ip_manual")}</option></select></label>
      <div data-ipman="${i}" class="${c.method === "manual" ? "" : "hidden"}">
        <div class="ipgrid"><label>${t("ip_addr")}<input data-ip="address" value="${esc(c.address)}" inputmode="decimal" autocomplete="off"></label>
          <label>${t("ip_prefix")}<input data-ip="prefix" value="${c.prefix}" inputmode="numeric"></label>
          <label>${t("ip_gw")}<input data-ip="gateway" value="${esc(c.gateway)}" inputmode="decimal" autocomplete="off"></label>
          <label>${t("ip_dns")}<input data-ip="dns" value="${esc(c.dns.filter(x => !["1.1.1.1", "8.8.8.8"].includes(x)).join(" "))}"></label></div>
      </div>
      <div class="row"><button data-ipgo="${i}">${t("ip_apply")}</button></div></div>`;
  });
  document.querySelectorAll("[data-ip=mode]").forEach(sel => sel.onchange = () =>
    $(`[data-ipman="${sel.dataset.i2}"]`).classList.toggle("hidden", sel.value !== "manual"));
  document.querySelectorAll("[data-ipgo]").forEach(b => b.onclick = async () => {
    const box = b.closest("[data-ipbox]"), c = d.connections[+b.dataset.ipgo];
    const v = k => box.querySelector(`[data-ip="${k}"]`).value;
    if (!confirm(t("ip_confirm"))) return;
    try {
      const r = await post("/api/net/apply", {name: c.name, mode: v("mode"), address: v("address"), prefix: +v("prefix"), gateway: v("gateway"), dns: v("dns")});
      showPending(r, "#ip-pending");
    } catch (e) { toast(e.message); }
  });
}
// 新しいアドレスで開かれたとき(?netconfirm=…)は確定する
(async () => {
  const tok = new URLSearchParams(location.search).get("netconfirm");
  if (!tok) return;
  try { await post("/api/net/confirm", {token: tok}); toast(t("ip_confirmed")); }
  catch (e) { toast(e.message); }
  history.replaceState(null, "", location.pathname);
})();

// ------------------------------------------------------------ DNS
async function loadDns() {
  const d = await api("/api/dns");
  const ng = Object.values(d.tests).some(v => !v);
  $("#dns").innerHTML = `
    <table><tr><td>${t("dns_servers")}</td><td>${esc(d.servers.join(", ") || "—")}</td></tr>
      ${Object.entries(d.tests).map(([h, ok]) => `<tr><td>${t("dns_test")}: ${esc(h)}</td><td><span class="chip ${ok ? "ok" : "ng"}">${ok ? "OK" : "NG"}</span></td></tr>`).join("")}</table>
    ${ng ? `<p class="err">⚠ ${t("dns_ng")}</p>` : ""}
    <div class="row"><label class="switch"><input type="checkbox" id="dns-fb" ${d.fallback ? "checked" : ""}><span></span></label> ${t("dns_fb")}
      ${d.fallback ? `<span class="chip ${d.fallback_active ? "warn" : "ok"}">${t(d.fallback_active ? "dns_fb_using" : "dns_fb_idle")}</span>` : ""}</div>
    <p class="muted">${t("dns_fb_d")}</p>`;
  $("#dns-fb").onchange = async e => {
    try { await post("/api/dns", {fallback: e.target.checked}); } catch (err) { toast(err.message); }
    setTimeout(loadDns, 3000);
  };
}

// ------------------------------------------------------------ Wi-Fi
async function loadWifi() {
  const w = await api("/api/wifi");
  if (!w.iface) { $("#wifi").innerHTML = `<p class="muted">${t("wf_none")}</p>`; return; }

  const c = w.counts || {};
  $("#wifi").innerHTML = `
    ${w.wired ? `<p class="muted">${t("wf_wired")}</p>` : `<p class="pwarn">${t("wf_lan_rec")}</p>`}
    ${c.deferred ? `<p class="muted">${t("wf_deferred").replace("%s", esc(c.deferred))}</p>` : ""}
    <table class="compact"><tr><td>${t("wf_conn")}</td><td>${esc(w.ssid || "—")} ${w.security ? `<span class="chip">${esc(w.security)}</span>` : ""}</td></tr>
      <tr><td>${t("wf_signal")}</td><td>${esc(w.signal ?? "—")}</td></tr>
      <tr><td>${t("wf_ps")}</td><td>${esc(w.powersave || "—")}</td></tr>
      <tr><td>${t("wf_counts")}</td><td>${c.reconnects || 0} / ${c.nm_restarts || 0} / ${c.driver_reloads || 0} ${c.last_time ? "(" + esc(c.last_action) + " " + esc(c.last_time) + ")" : ""}</td></tr></table>
    ${w.rej16 >= 3 ? `<p class="err">⚠ ${t("wf_rej").replace("%n", w.rej16)}</p>` : ""}
    <div class="row"><label class="switch"><input type="checkbox" id="wf-guard" ${w.guard ? "checked" : ""} ${w.guard_locked ? "disabled" : ""}><span></span></label> ${t("wf_guard")}</div>
    ${w.guard_locked ? `<p class="lockbar">🔒 ${t("wf_guard_locked")}</p>` : ""}
    <p class="muted">${t("wf_guard_d")}</p>
    <div class="row"><label class="switch"><input type="checkbox" id="wf-chip" ${w.chip_fix.length ? "checked" : ""}><span></span></label> ${t("wf_chip")}${w.chip_auto ? ` <span class="chip">${t("wf_chip_auto")}</span>` : ""}</div>
    <p class="muted">${t("wf_chip_d")}</p>`;
  $("#wf-guard").onchange = e => post("/api/wifi", {guard: e.target.checked}).then(loadWifi);
  $("#wf-chip").onchange = async e => {
    await post("/api/wifi", {chip_fix: e.target.checked});
    if (confirm(t("wf_reboot"))) post("/api/system/reboot"); else loadWifi();
  };
}

// ------------------------------------------------------------ 小さな保存(ブラウザごと)
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} },
};

// ------------------------------------------------------------ レトロゲーム使用中はブラウザで再生
let gameTimer = null;
async function checkGame() {
  let on = false;
  try { on = (await api("/api/game/power")).on; } catch (e) { /* 未導入など */ }
  const sel = $("#out");
  sel.querySelector('option[value="pi"]').disabled = on;
  $("#radio-game").classList.toggle("hidden", !on);
  const v = on ? "browser" : store.get("mfs_out", "browser");   // 電源 OFF で元の再生先に戻す
  if (sel.value !== v) { sel.value = v; applyOut(); }
}

// ------------------------------------------------------------ ラジオの再生先
let piState = null, piTimer = null;
const outMode = () => $("#out").value;
function applyOut() {
  const pi = outMode() === "pi";
  document.querySelectorAll(".out-p").forEach(e => e.classList.toggle("hidden", !pi));
  document.querySelectorAll(".out-b").forEach(e => e.classList.toggle("hidden", pi));
  if (pi) { const p = $("#player"); p.pause(); refreshPi(); clearInterval(piTimer); piTimer = setInterval(refreshPi, 5000); }
  else clearInterval(piTimer);
}
async function refreshPi() {
  piState = await api("/api/radio/local");
  const sel = $("#pi-dev");
  const want = piState.playing ? piState.device : store.get("mfs_dev", "");
  sel.innerHTML = piState.devices.length ? piState.devices.map(d => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join("")
                                         : `<option value="">${t("pi_nodev")}</option>`;
  if (want && piState.devices.some(d => d.id === want)) sel.value = want;
  const w = piState.what;
  $("#pi-now").textContent = piState.playing ? `${t("pi_playing")} ${w.kind === "timefree" ? `${t("tf")} ${w.title || w.target}` : w.target}` : t("pi_idle");
  $("#stations").querySelectorAll("button").forEach(b => b.classList.toggle("on", !!(piState.playing && w.kind === "live" && w.target === b.dataset.sid)));
}
async function piPlay(kind, target, title) {
  $("#play-err").textContent = "";
  try { await post("/api/radio/local", {kind, target, title, device: $("#pi-dev").value, volume: +$("#pi-vol").value}); }
  catch (e) { $("#play-err").textContent = e.message; $("#radio-log").textContent = (await api("/api/radio/log")).join("\n"); }
  refreshPi();
}
async function piStop() { await post("/api/radio/local", {action: "stop"}); refreshPi(); }

// ------------------------------------------------------------ ターミナル(SSH の代わり)
let TERM = null, FIT = null, TWS = null;
function loadAsset(src) {
  return new Promise((ok, ng) => {
    if (document.querySelector(`[data-asset="${src}"]`)) return ok();
    const el = src.endsWith(".css") ? Object.assign(document.createElement("link"), {rel: "stylesheet", href: src})
                                    : Object.assign(document.createElement("script"), {src});
    el.dataset.asset = src; el.onload = ok; el.onerror = ng; document.head.appendChild(el);
  });
}
// クリップボード: http(暗号化なし)の画面ではブラウザの新しいクリップボード機能が使えないため、古い方法も使う
function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
  return new Promise((ok, ng) => {
    const ta = Object.assign(document.createElement("textarea"), {value: text});
    ta.style.cssText = "position:fixed;left:-9999px;top:0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy") ? ok() : ng(new Error("copy")); } catch (e) { ng(e); }
    ta.remove();
  });
}
function termCopy() {
  if (!TERM || !TERM.hasSelection()) { toast(t("term_nosel")); return; }
  const text = TERM.getSelection();
  copyText(text).then(() => { toast(t("term_copied")); TERM.clearSelection(); TERM.focus(); })
    .catch(() => { toast(t("term_copy_ng")); });
}
async function termPasteButton() {
  if (navigator.clipboard && navigator.clipboard.readText && window.isSecureContext) {
    try { const txt = await navigator.clipboard.readText(); if (txt) { TERM.paste(txt); TERM.focus(); return; } } catch (e) { /* 許可されないときは下へ */ }
  }
  // 読めない場合は、貼り付け用の欄を出す(長押しや Ctrl+V で貼り付けて「送る」)
  $("#term-pastebox").classList.remove("hidden"); $("#term-pastetext").value = ""; $("#term-pastetext").focus();
}
const termSend = d => { if (TWS && TWS.readyState === 1) TWS.send(JSON.stringify({t: "in", d})); };
function termState(on, msg) {
  $("#term-state").className = "chip " + (on ? "ok" : "");
  $("#term-state").textContent = msg || t(on ? "term_on" : "term_off");
  $("#term-login").classList.toggle("hidden", on);
  $("#term-disc").disabled = !on;
}
async function termConnect() {
  try {
    await loadAsset("/static/term/xterm.css"); await loadAsset("/static/term/xterm.js"); await loadAsset("/static/term/addon-fit.js");
  } catch (e) { toast("xterm.js"); return; }
  let tok;
  try { tok = (await post("/api/term/open", {password: $("#term-pw").value, user: $("#term-user").value})).token; }
  catch (e) { toast(e.message); return; }
  $("#term-pw").value = "";
  $("#term-wrap").classList.remove("hidden");
  if (!TERM) {
    TERM = new Terminal({fontSize: 14, cursorBlink: true, scrollback: 5000, convertEol: false,
      fontFamily: '"Cascadia Mono","Noto Sans Mono CJK JP","BIZ UDGothic","MS Gothic",Menlo,Consolas,monospace',
      theme: {background: "#0b1620", foreground: "#e8f2fa", cursor: "#7fd3ff"}});
    FIT = new FitAddon.FitAddon(); TERM.loadAddon(FIT); TERM.open($("#term"));
    TERM.onData(termSend);
    // コピー・貼り付けのキー:
    //   Ctrl+C … 文字を選んでいればコピー(選んでいなければ、これまでどおり中断)
    //   Ctrl+Shift+C … コピー / Ctrl+V・Ctrl+Shift+V・Shift+Insert … 貼り付け(ブラウザの貼り付けに任せる)
    TERM.attachCustomKeyEventHandler(e => {
      if (e.type !== "keydown") return true;
      const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
      if (mod && k === "c" && (e.shiftKey || TERM.hasSelection())) { termCopy(); e.preventDefault(); return false; }
      if ((mod && k === "v") || (e.shiftKey && k === "insert")) return false;   // 貼り付けの処理はブラウザ → xterm.js
      return true;
    });
    // 右クリック: 選んでいればコピー
    $("#term").addEventListener("contextmenu", e => { if (TERM.hasSelection()) { e.preventDefault(); termCopy(); } });
    TERM.onResize(({cols, rows}) => { if (TWS && TWS.readyState === 1) TWS.send(JSON.stringify({t: "resize", cols, rows})); });
    new ResizeObserver(() => { try { FIT.fit(); } catch (e) { /* 非表示中 */ } }).observe($("#term"));
  }
  TERM.reset(); FIT.fit();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/api/term/ws?token=${encodeURIComponent(tok)}&cols=${TERM.cols}&rows=${TERM.rows}`);
  ws.binaryType = "arraybuffer"; TWS = ws;
  ws.onopen = () => { termState(true); TERM.focus(); };
  ws.onmessage = e => {
    if (typeof e.data === "string") {
      try {
        const msg = JSON.parse(e.data);
        if (msg.t === "error") { TERM.write("\r\n\x1b[31m" + msg.msg + "\x1b[0m\r\n"); toast(msg.msg); }
        if (msg.t === "info") TERM.write("\r\n\x1b[33m" + msg.msg + "\x1b[0m\r\n");
        if (msg.t === "exit" || msg.t === "error") ws.close();
      } catch (x) { /* 無視 */ }
      return;
    }
    TERM.write(new Uint8Array(e.data));
  };
  ws.onerror = () => { if (TWS === ws) TERM.write("\r\n\x1b[31m" + t("term_ws_ng") + "\x1b[0m\r\n"); };
  ws.onclose = () => { if (TWS === ws) { TWS = null; termState(false, t("term_closed")); TERM.write("\r\n\x1b[33m[" + t("term_closed") + "]\x1b[0m\r\n"); } };
}
async function initTerm() {
  $("#term-pw").placeholder = t("con_pw");
  try {
    const u = (await api("/api/term/users")).users;
    $("#term-user").innerHTML = u.map(n => `<option>${esc(n)}</option>`).join("") || `<option value="">—</option>`;
  } catch (e) { /* 無視 */ }
  $("#term-go").onclick = termConnect;
  $("#term-pw").onkeydown = e => { if (e.key === "Enter") termConnect(); };
  $("#term-pastetext").placeholder = t("term_paste_ph");
  $("#term-copy").onclick = termCopy;
  $("#term-paste").onclick = termPasteButton;
  $("#term-pastego").onclick = () => {
    const v = $("#term-pastetext").value;
    $("#term-pastebox").classList.add("hidden");
    if (v && TERM) { TERM.paste(v); TERM.focus(); }
  };
  $("#term-pastecancel").onclick = () => $("#term-pastebox").classList.add("hidden");
  $("#term-disc").onclick = () => { if (TWS) TWS.close(); };
  $("#term-full").onclick = () => { const w = $("#term-wrap"); (document.fullscreenElement ? document.exitFullscreen() : w.requestFullscreen()).catch(() => {}); };
  const KEYS = {esc: "\x1b", tab: "\t", up: "\x1b[A", down: "\x1b[B", right: "\x1b[C", left: "\x1b[D", cc: "\x03", cd: "\x04", cz: "\x1a"};
  document.querySelectorAll("[data-tk]").forEach(b => b.onclick = () => { termSend(KEYS[b.dataset.tk]); TERM && TERM.focus(); });
  termState(false);
}

// ------------------------------------------------------------ キットの更新
async function loadUpdate() {
  let u;
  try { u = await api("/api/system/latest"); } catch (e) { $("#update").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const tag = u.newer ? u.latest : u.current;
  $("#update").innerHTML = `
    <table><tr><td>${t("upd_cur")}</td><td>${esc(u.current)}</td></tr><tr><td>${t("upd_latest")}</td><td>${esc(u.latest || "—")}</td></tr></table>
    ${u.docker ? "" : `<p class="err">⚠ ${t("upd_nodocker")}</p>`}
    ${u.newer ? "" : `<p class="muted">${t("upd_none")}</p>`}
    ${u.newer && u.affects === false ? `<p class="muted">${t("upd_noaffect").replace("{name}", esc(u.kit_name || ""))}</p>` : ""}
    ${u.newer && u.affects === true ? `<p class="muted">${t("upd_affect").replace("{name}", esc(u.kit_name || ""))}</p>` : ""}
    <button id="upd-go">${u.newer ? t("upd_btn") : t("upd_redo")}</button>`;
  $("#upd-go").onclick = async () => {
    if (!confirm(t("upd_confirm"))) return;
    try { await post("/api/system/update", {tag}); toast(t("upd_started")); } catch (e) { toast(e.message); }
  };
}

// ------------------------------------------------------------ 設定
$("#lang").onchange = async () => { await post("/api/lang", {lang: $("#lang").value}); pickLang($("#lang").value); refresh(); };
$("#pw-save").onclick = async () => {
  try { await post("/api/password", {old: $("#pw-old").value, new: $("#pw-new").value}); $("#pw-old").value = $("#pw-new").value = ""; toast(t("saved")); }
  catch (e) { toast(e.message); }
};
$("#reboot").onclick = () => confirm(t("confirm_reboot")) && post("/api/system/reboot");
$("#shutdown").onclick = () => confirm(t("confirm_shutdown")) && post("/api/system/shutdown");
$("#logout").onclick = async () => { await post("/api/logout"); boot(); };

// 入力中・設定を開いている間は再描画しない
setInterval(() => {
  const busy = document.querySelector("#mods details[open]") || (document.activeElement && document.activeElement.closest && document.activeElement.closest("#mods"));
  if (!busy && !$("#main").classList.contains("hidden") && $("#job").classList.contains("hidden")) refresh().catch(() => {});
}, 15000);
boot().then(() => api("/api/me").then(me => { $("#lang").value = me.lang || "auto"; $("#pw-old").placeholder = t("pw_old"); $("#pw-new").placeholder = t("pw_new"); }));

// ------------------------------------------------------------ タイトルの横:家族向けのページ(アドレス・QR)と、画面の色の切り替え
async function famPop() {
  let s = {};
  try { s = await api("/api/family-settings"); } catch (e) { toast(e.message); return; }
  const url = famUrl();
  const pop = document.createElement("div");
  pop.className = "hdpop";
  pop.innerHTML = `<div><h3 style="margin-top:0">👥 ${t("hd_family")}</h3>
    ${s.enabled ? `<div class="qr">${qrSvg(url)}</div>
      <div class="row"><code style="flex:1;word-break:break-all">${esc(url)}</code></div>
      <div class="row"><button data-hcopy>${t("mc_copy")}</button><a class="btnlink" href="${esc(url)}" target="_blank" rel="noopener">${t("open")} ↗</a></div>
      <p class="muted">${t("fa_lan")} ${t("fa_ip_note")}</p>`
    : `<p>${t("hd_family_off")}</p>`}
    <div class="row"><button data-hclose>${t("close")}</button></div></div>`;
  document.body.appendChild(pop);
  const close = () => pop.remove();
  pop.onclick = e => { if (e.target === pop) close(); };
  pop.querySelector("[data-hclose]").onclick = close;
  const c = pop.querySelector("[data-hcopy]");
  if (c) c.onclick = () => copyText(url).then(() => toast(t("term_copied"))).catch(() => toast(t("copy_ng")));
}
$("#hd-family").onclick = famPop;
// ブースター:ワンボタンでメモリを空けて、いらないファイルを片づける(結果は作業の窓に出す)
$("#hd-boost").title = t("boost_t");
$("#hd-boost").onclick = async () => {
  const b = $("#hd-boost");
  if (b.disabled) return;
  b.disabled = true; b.classList.add("run");
  try { const r = await post("/api/boost"); showJob(r.job, () => { b.disabled = false; b.classList.remove("run"); refresh().catch(() => {}); }); }
  catch (e) { toast(e.message); b.disabled = false; b.classList.remove("run"); }
};
$("#hd-family").title = t("hd_family");
if (window.mfsTheme) mfsTheme.bindButton($("#hd-theme"), {std: t("th_std"), auto: t("th_auto"), dark: t("th_dark"), light: t("th_light")}, t("th_title"));
