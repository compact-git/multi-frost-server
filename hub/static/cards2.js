"use strict";
// ------------------------------------------------------------ Pi の音声出力・音楽・家族向けのページ(管理画面)

// Pi の音声出力(標準の音声出力先・AirPlay・Bluetooth)
function audioBody(m) {
  const S = m.settings || {}, st = m.audio || {};
  if (!m.enabled || !st.settings) return `<p class="muted">${t("au_intro")}</p>`;
  const s = st.settings;
  const chip = (on, label) => `<span class="chip ${on ? "ok" : ""}">${label}: ${t(on ? "au_on" : "au_off")}</span>`;
  const devOpts = [`<option value="" ${!S.device ? "selected" : ""}>${t("au_auto")}</option>`]
    .concat((st.devices || []).map(d => `<option value="${esc(d.id)}" ${S.device === d.id ? "selected" : ""}>${esc(d.name)}</option>`)).join("");
  const used = (st.devices || []).find(d => d.id === st.device_used);
  const left = st.pairing_left || 0;
  return `<div class="row">${chip(st.airplay_active, "AirPlay")}${chip(st.bt_active, "Bluetooth")}</div>
    <details><summary>${t("au_speaker")}</summary>
      <label>${t("au_device")}<select data-k="device">${devOpts}</select></label>
      ${!S.device && used ? `<p class="muted">${t("au_auto_now")}: ${esc(used.name)}</p>` : ""}
      <p class="muted">${t("au_device_d")}</p>
      <label>${t("au_name")}<input data-k="name" value="${esc(s.name)}" maxlength="40"></label>
      <p class="muted">${t("au_name_d")}</p>
      <label>${t("au_tv")}<select data-k="tv_audio">
        <option value="hdmi" ${s.tv_audio !== "speaker" ? "selected" : ""}>${t("au_tv_hdmi")}</option>
        <option value="speaker" ${s.tv_audio === "speaker" ? "selected" : ""}>${t("au_tv_spk")}</option></select></label>
      <label>${t("vol_dev")} <span data-volpct></span><input type="range" min="5" max="100" step="5" data-vol disabled></label>
      <p class="muted" data-volnote></p>
      <div class="row"><button data-act="au-test">${t("au_test")}</button><button data-act="save">${t("save")}</button></div>
    </details>
    <details><summary>AirPlay</summary>
      <label class="chk"><input type="checkbox" data-k="airplay" ${s.airplay ? "checked" : ""}><span>${t("au_airplay")}</span></label>
      <p class="muted">${t("au_airplay_d")}</p>
      <button data-act="save">${t("save")}</button>
    </details>
    <details><summary>Bluetooth</summary>
      ${st.bt_ok ? "" : `<p class="err">${t("au_bt_missing")}</p>`}
      <label class="chk"><input type="checkbox" data-k="bluetooth" ${s.bluetooth ? "checked" : ""}><span>${t("au_bt")}</span></label>
      <p class="muted">${t("au_bt_d")}</p>
      <div class="row"><button data-act="au-pair" ${s.bluetooth && st.bt_active ? "" : "disabled"}>${left ? t("au_pairing").replace("%s", left) : t("au_pair")}</button></div>
      <table>${(st.bt_devices || []).map(d => `<tr><td>${d.audio ? "🎧 " : "📱 "}${esc(d.name)}</td>
        <td><span class="chip ${d.connected ? "ok" : ""}">${t(d.connected ? "gm_bt_on" : "gm_bt_off")}</span></td>
        <td><button data-aurm="${esc(d.mac)}">${t("gm_del")}</button></td></tr>`).join("") || `<tr><td class="muted">${t("au_bt_none")}</td></tr>`}</table>
      <p class="muted">${t("au_bt_shared")}</p>
      <button data-act="save">${t("save")}</button>
    </details>
    <details><summary>${t("au_mix")}</summary><div class="muted">${t("au_mix_d")}</div></details>`;
}

function bindAudio(card, m) {
  const act = (n, fn) => { const b = card.querySelector(`[data-act="${n}"]`); if (b) b.onclick = fn; };
  if (window.volBind) volBind(card, () => (card.querySelector('[data-k="device"]') || {}).value || "mfs_out");
  act("au-test", async e => { e.target.disabled = true; try { await post("/api/audio/test"); } catch (x) { toast(x.message); } e.target.disabled = false; });
  act("au-pair", async e => {
    try { await post("/api/audio/pair"); toast(t("au_pair_started")); refresh(); } catch (x) { toast(x.message); }
  });
  card.querySelectorAll("[data-aurm]").forEach(b => b.onclick = async () => {
    if (!confirm(t("gm_bt_rm_q"))) return;
    try { await post("/api/audio/bt-remove", {mac: b.dataset.aurm}); refresh(); } catch (x) { toast(x.message); }
  });
}

// 音楽(Music Assistant)
// クラウドストレージ(rclone / WebDAV)の下は、曲の読み込みで詰まりやすい
const isCloudPath = p => /^\/srv\/mfs-(cloud|webdav)(\/|$)/.test(p || "");
function musicBody(m) {
  const st = m.music || {}, dirs = (m.settings || {}).dirs || st.dirs || [];
  return `<p class="muted">${t("mu_main")}</p>
    ${m.enabled ? `<div class="row"><span class="chip ${st.speaker_active ? "ok" : ""}">${t("mu_speaker")}: ${t(st.speaker_active ? "au_on" : "au_off")}</span></div>` : ""}
    <details><summary>${t("mu_dirs")} (${dirs.length})</summary>
      <p class="muted">${t("mu_dirs_d")}</p>
      <input type="hidden" data-k="dirs" value="${esc(JSON.stringify(dirs))}">
      <div data-mudirs>${dirs.map((d, i) => `<div class="row"><code style="flex:1;word-break:break-all">${esc(d)}</code>${isCloudPath(d) ? `<span class="chip warn">${t("mu_cloud")}</span>` : ""}
        <button data-mucopy="${i}">${t("mc_copy")}</button><button data-murm="${i}">${t("del")}</button></div>`).join("") || `<p class="muted">${t("mu_dirs_none")}</p>`}</div>
      <button data-act="mu-add">＋ ${t("mu_add")}</button>
      <div data-mubrowse class="hidden"></div>
      <p class="muted">${t("mu_dirs_d2")}</p>
      <button data-act="save">${t("save")}</button>
    </details>`;
}

function bindMusic(card, m) {
  const hid = card.querySelector('[data-k="dirs"]');
  if (!hid) return;
  const list = () => { try { return JSON.parse(hid.value || "[]"); } catch (e) { return []; } };
  const setList = l => { hid.value = JSON.stringify(l); hid.dispatchEvent(new Event("input", {bubbles: true}));
    const box = card.querySelector("[data-mudirs]");
    box.innerHTML = l.map((d, i) => `<div class="row"><code style="flex:1;word-break:break-all">${esc(d)}</code>${isCloudPath(d) ? `<span class="chip warn">${t("mu_cloud")}</span>` : ""}
      <button data-mucopy="${i}">${t("mc_copy")}</button><button data-murm="${i}">${t("del")}</button></div>`).join("") || `<p class="muted">${t("mu_dirs_none")}</p>`;
    bindRows(); };
  const bindRows = () => {
    card.querySelectorAll("[data-murm]").forEach(b => b.onclick = () => { const l = list(); l.splice(+b.dataset.murm, 1); setList(l); });
    card.querySelectorAll("[data-mucopy]").forEach(b => b.onclick = () => { copyText(list()[+b.dataset.mucopy]); toast(t("copied")); });
  };
  bindRows();
  const box = card.querySelector("[data-mubrowse]");
  const browse = async path => {
    let d;
    try { d = await api("/api/storage/browse?path=" + encodeURIComponent(path)); } catch (e) { toast(e.message); return; }
    box.classList.remove("hidden");
    box.innerHTML = `<div class="item" style="flex-direction:column;align-items:stretch">
      <div class="row"><b style="flex:1">${d.path ? `<code>${esc(d.path)}</code>` : t("pl_pick")}</b>
        ${d.path ? `<button data-up>${t("pl_up")}</button>` : ""}<button data-close>${t("close")}</button></div>
      <div class="list pl-dirs">${d.dirs.map((x, i) => `<button class="pl-dir" data-i="${i}">📁 ${esc(x.name)}</button>`).join("") || `<p class="muted">${t("pl_empty")}</p>`}</div>
      ${d.path ? `<button class="primary" data-use>${t("mu_use")}</button>` : ""}</div>`;
    box.querySelectorAll("[data-i]").forEach(b => b.onclick = () => browse(d.dirs[+b.dataset.i].path));
    const q = s => box.querySelector(s);
    if (q("[data-up]")) q("[data-up]").onclick = () => browse(d.parent || "");
    q("[data-close]").onclick = () => { box.classList.add("hidden"); box.innerHTML = ""; };
    if (q("[data-use]")) q("[data-use]").onclick = () => {
      if (isCloudPath(d.path) && !confirm(t("mu_cloud_warn"))) return;
      const l = list(); if (!l.includes(d.path)) l.push(d.path); setList(l); box.classList.add("hidden"); box.innerHTML = "";
    };
  };
  const add = card.querySelector('[data-act="mu-add"]');
  if (add) add.onclick = () => browse("");
}

function copyText(s) {
  try { navigator.clipboard.writeText(s); } catch (e) {
    const ta = document.createElement("textarea"); ta.value = s; document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); } catch (x) { /* 古いブラウザ */ } ta.remove();
  }
}

// メディアサーバー(Jellyfin):Pi のテレビを「再生先」にする
function mediaBody(m) {
  const sh = m.shim || {};
  return `<p class="muted">${t("media_main")}</p><p class="muted">${t("media_kodi")}</p>
    ${m.enabled ? `<details><summary>${t("md_pitv")} ${sh.active ? `<span class="chip ok">${t("au_on")}</span>` : ""}</summary>
      <p class="muted">${t("md_pitv_d")}</p>
      ${sh.active ? `<p>${t("md_pitv_on")}</p><button data-act="md-off" class="danger">${t("md_pitv_off")}</button>`
        : `<label>${t("md_user")}<input data-mduser autocomplete="off"></label>
           <label>${t("md_pass")}<input data-mdpass type="password" autocomplete="new-password"></label>
           <p class="muted">${t("md_user_d")}</p>
           <button data-act="md-setup" class="primary">${t("md_setup")}</button>`}
    </details>` : ""}`;
}

function bindMedia(card, m) {
  const act = (n, fn) => { const b = card.querySelector(`[data-act="${n}"]`); if (b) b.onclick = fn; };
  act("md-setup", async () => {
    const u = card.querySelector("[data-mduser]").value.trim(), pw = card.querySelector("[data-mdpass]").value;
    try { const r = await post("/api/media/shim", {username: u, password: pw}); showJob(r.job); } catch (e) { toast(e.message); }
  });
  act("md-off", async () => { if (!confirm(t("md_pitv_off_q"))) return; await post("/api/media/shim", {action: "off"}); refresh(); });
}

// 地デジ:Pi のテレビで見る(家族向けのページから)
function tvPitvSection(m) {
  if (!m.enabled) return "";
  const inst = (m.pitv || {}).installed;
  return `<details><summary>${t("tv_pitv")} ${inst ? `<span class="chip ok">${t("au_on")}</span>` : ""}</summary>
    <p class="muted">${t("tv_pitv_d")}</p>
    ${inst ? `<p class="muted">${t("tv_pitv_ok")}</p>` : `<button data-act="tv-pitv">${t("tv_pitv_install")}</button>`}</details>`;
}

// 家族向けのページの設定(設定タブ)
const FAMILY_FEATURES = ["tv", "media", "radio", "music", "photos", "speaker", "game", "adblock", "cloud", "nas", "mail"];
async function loadFamilySet() {
  const box = document.getElementById("family-set");
  if (!box) return;
  let s;
  try { s = await api("/api/family-settings"); } catch (e) { box.textContent = e.message; return; }
  // 外(Tunnel)から開いているときも、家族に教えるのは家の中のアドレス
  const url = famUrl();
  box.innerHTML = `<p class="muted">${t("fa_d")}</p>
    <label class="chk"><input type="checkbox" data-fa="enabled" ${s.enabled ? "checked" : ""}><span>${t("fa_enable")}</span></label>
    <div class="row"><code style="flex:1;word-break:break-all">${esc(url)}</code><button data-facopy>${t("mc_copy")}</button><a class="btnlink" href="${esc(url)}" target="_blank" rel="noopener">${t("open")} ↗</a></div>
    <p class="muted">${t("fa_lan")} ${t("fa_ip_note")}</p>
    <h4 style="margin:10px 0 4px">${t("fa_show")}</h4>
    <p class="muted">${t("fa_order_d")}</p>
    <ol class="faorder">${(s.order || FAMILY_FEATURES).map(f => `<li data-faf="${f}"><label class="chk"><input type="checkbox" data-fashow="${f}" ${s.hide.includes(f) ? "" : "checked"}><span>${t("fa_f_" + f)}</span></label>
      <button data-faup title="${t("ui_prev")}" aria-label="${t("ui_prev")}">▲</button><button data-fadown title="${t("ui_next")}" aria-label="${t("ui_next")}">▼</button></li>`).join("")}</ol>
    <p class="muted">${t("fa_show_d")}</p>
    <h4 style="margin:10px 0 4px">${t("fa_ops")}</h4>
    <label class="chk"><input type="checkbox" data-fa="radio_reserve" ${s.radio_reserve ? "checked" : ""}><span>${t("fa_reserve")}</span></label>
    <label class="chk"><input type="checkbox" data-fa="bt_pair" ${s.bt_pair ? "checked" : ""}><span>${t("fa_pair")}</span></label>
    <button data-fasave class="primary">${t("save")}</button>`;
  box.querySelector("[data-facopy]").onclick = () => { copyText(url); toast(t("copied")); };
  // 並べ替え(▲▼で 1 つずつ動かす。保存で家族向けのページの並びになる)
  box.querySelectorAll("[data-faup],[data-fadown]").forEach(b => b.onclick = () => {
    const li = b.closest("li"), up = b.hasAttribute("data-faup");
    const to = up ? li.previousElementSibling : li.nextElementSibling;
    if (to) to.insertAdjacentElement(up ? "beforebegin" : "afterend", li);
    b.focus();
  });
  box.querySelector("[data-fasave]").onclick = async () => {
    const body = {hide: [...box.querySelectorAll("[data-fashow]")].filter(c => !c.checked).map(c => c.dataset.fashow),
      order: [...box.querySelectorAll("[data-faf]")].map(li => li.dataset.faf)};
    box.querySelectorAll("[data-fa]").forEach(c => body[c.dataset.fa] = c.checked);
    try { await post("/api/family-settings", body); toast(t("saved")); } catch (e) { toast(e.message); }
  };
}

// ------------------------------------------------------------ VPN(VPN Frost SE)
function vpnBody(m) {
  const h = IS_LAN_HOST ? host : (m.lan_ip || host);     // 管理画面は家の中(LAN・VPN)からだけ開ける
  const ui = `https://${h}:${esc(m.ui_port)}/`;
  if (!m.installed) {
    return `<p class="muted">${t("vpn_none")}</p>`;
  }
  if (m.waiting) {
    const urls = (m.setup_urls && m.setup_urls.length ? m.setup_urls : [ui]);
    return `<div class="vpnsetup">
      <p><b>${t("vpn_wait")}</b></p>
      <p>1. ${t("vpn_wait_open")}</p>
      <p>${urls.map(u => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(u)} ↗</a>`).join("<br>")}</p>
      <p class="muted">${t("vpn_cert_warn")}</p>
      <p>2. ${t("vpn_wait_code")}</p>
      ${m.setup_code ? `<div class="vpncode">${esc(m.setup_code)}</div>` : `<p class="pwarn">${t("vpn_code_lost")}</p>`}
      <div class="row"><button data-act="vpn-code">${t("vpn_code_again")}</button></div>
      <p class="muted">${t("vpn_code_again_d")}</p></div>`;
  }
  const rows = [];
  if (m.version) rows.push(`${t("vpn_ver")}: ${esc(m.version)}`);
  if (m.fqdn) rows.push(`${t("vpn_fqdn")}: <code>${esc(m.fqdn)}</code>`);
  if (m.cert_mode) rows.push(`${t("vpn_cert")}: ${m.cert_mode === "letsencrypt" ? "Let's Encrypt" : t("vpn_ownca")}${m.cert_days != null ? ` (${t("vpn_days").replace("%s", esc(m.cert_days))})` : ""}`);
  if (m.sessions != null) rows.push(`${t("vpn_sessions")}: ${esc(m.sessions)}`);
  return `<p>${m.running ? t("vpn_running") : `<span class="pwarn">${t("vpn_stopped")}</span>`}
      <a href="${esc(ui)}" target="_blank" rel="noopener">${t("vpn_ui")} ↗</a></p>
    ${rows.length ? `<p class="muted">${rows.join("<br>")}</p>` : ""}
    ${m.mydns ? `<p class="muted">${t("vpn_mydns")}</p>` : ""}
    ${m.dns_hint ? `<p class="pwarn">${t("vpn_dns_hint").replace("%s", esc(m.lan_ip))}</p>` : ""}
    <p class="muted">${t("vpn_net_note")}</p>
`;   // 取り外しは、カードの下の「アンインストール」にまとめた
}
function bindVpn(card, m) {
  const b = card.querySelector('[data-act="vpn-code"]');
  if (b) b.onclick = async () => {
    try { const r = await post("/api/vpn/code"); showJob(r.job, refresh); } catch (e) { toast(e.message); }
  };
  const rm = card.querySelector('[data-act="vpn-rm"]');
  if (rm) rm.onclick = async () => {
    const purge = card.querySelector("[data-vpn-purge]").checked;
    if (!confirm(t(purge ? "vpn_rm_q_purge" : "vpn_rm_q"))) return;
    try { const r = await post("/api/vpn/uninstall", {purge}); showJob(r.job, refresh); } catch (e) { toast(e.message); }
  };
}

// ------------------------------------------------------------ ライセンス(画面の片隅。開いたときだけ読む)
function bindLicenses() {
  const d = document.querySelector("details.lic");
  if (!d) return;
  d.addEventListener("toggle", async () => {
    const box = document.getElementById("lic-list");
    if (!d.open || box.dataset.done) return;
    try {
      const l = await (await fetch("/static/licenses.json")).json();
      box.innerHTML = `<table class="lictbl">${l.map(x => `<tr><td>${esc(x.name)}</td><td>${esc(x.license)}</td><td>${esc(x.use)}</td></tr>`).join("")}</table>`;
      box.dataset.done = "1";
    } catch (e) { box.textContent = String(e); }
  });
}
bindLicenses();

// 画面の色の切り替え
(function () {
  const sel = document.getElementById("theme-sel");
  if (!sel || !window.mfsTheme) return;
  sel.value = mfsTheme.get();
  sel.onchange = () => mfsTheme.set(sel.value);
  window.addEventListener("mfs-theme", () => { sel.value = mfsTheme.get(); });   // タイトルの横のボタンで変えたとき
})();

// ------------------------------------------------------------ フリーズの見張り
const HWAIT = {recording: "hw_w_rec", pitv: "hw_w_pitv", game: "hw_w_game"};
function hhmm(sec) { const d = new Date(sec * 1000); return `${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`; }
function healthNote(h) {
  if (!h) return "";
  let out = "";
  if (h.pending) {
    const p = h.pending;
    out += `<div style="grid-column:1/-1" class="lockbar">⏳ ${t("hw_pending").replace("%s", esc(p.text))}
      ${p.waiting_for ? t("hw_waiting").replace("%s", t(HWAIT[p.waiting_for] || p.waiting_for)) + (p.until ? t("hw_until").replace("%s", hhmm(p.until)) : "") : ""}</div>`;
  }
  if (h.last) out += `<div style="grid-column:1/-1" class="muted">↻ ${t("hw_last").replace("%t", esc(h.last.time)).replace("%s", esc(h.last.text))}</div>`;
  if (h.unclean) out += `<div style="grid-column:1/-1" class="muted">⚠ ${hwUnclean(h.unclean)}</div>`;
  if ((h.reboot_needed || []).length) out += `<div style="grid-column:1/-1" class="lockbar">↻ ${t("hw_reboot_cg")}</div>`;
  return out;
}
// 前回、正常に終わらずに再起動したとき(固まって watchdog がリセット・電源が落ちたなど)の直前の状態
// メモリを使っているものの名前を、どの機能のものか分かる書き方に(docker:mfs-nextcloud → クラウド(Nextcloud 本体))
function procName(n, mod) {
  const svc = {"mfs-assistant.service": "m_assistant", "mfs-hub.service": "pn_hub", "mfs-health.service": "pn_health",
    "docker.service": "pn_docker", "containerd.service": "pn_docker", "mfs-wifi-guard.service": "pn_wifi",
    "shairport-sync.service": "pn_airplay", "bluealsa.service": "pn_bt", "bluetooth.service": "pn_bt",
    "openmediavault-engined.service": "m_nas", "smbd.service": "m_nas", "nginx.service": "pn_nginx",
    "vpnserver.service": "m_vpn", "strongswan.service": "m_vpn", "strongswan-starter.service": "m_vpn"};
  const ctr = {"mfs-nextcloud": "pn_nc_app", "mfs-nc-db": "pn_nc_db", "mfs-nc-redis": "pn_nc_redis", "mfs-nc-cron": "pn_nc_cron",
    "mfs-pihole": "pn_pihole", "mfs-jellyfin": "pn_jellyfin", "mfs-minecraft": "pn_mc", "mfs-cloudflared": "pn_cloudflared",
    "mfs-music-assistant": "pn_ma", "mfs-mirakurun": "pn_mirakurun", "mfs-music-pot": "pn_pot", "mfs-irl-mediamtx": "pn_mediamtx", "mfs-irl-srtla": "pn_srtla", "mfs-patrol-app": "pn_patrol_app", "mfs-patrol-filter": "pn_patrol_filter", "mfs-immich-server": "pn_im_server", "mfs-immich-ml": "pn_im_ml", "mfs-immich-postgres": "pn_im_db", "mfs-immich-redis": "pn_im_redis"};
  if (n.startsWith("docker:")) {
    const c = n.slice(7);
    const what = ctr[c] ? t(ctr[c]) : c;
    if (mod) return `${t("m_" + mod)}(${what})`;
    if (/^[0-9a-f]{12}$/.test(c)) return `${t("pn_ctr_unknown")}(${c})`;
    return what;
  }
  let m = n.match(/^mfs-(cloud|cifs)@(.+)\.service$/);
  if (m) return t("pn_mount").replace("%s", m[2]);
  if (svc[n]) return t(svc[n]);
  return n.replace(/\.service$/, "");
}
function hwUnclean(u) {
  const s = u.snap || {}, top = (s.top || []).slice(0, 3).map(([n, mb, mod]) => `${esc(procName(n, mod))} ${mb}MB`).join("、");
  return t("hw_unclean").replace("%t", esc(u.time || "—"))
    + ` ${t("hw_unclean_d").replace("%a", s.avail_mb ?? "—").replace("%w", s.swap_used_mb ?? "—").replace("%c", s.temp ?? "—")}`
    + (s.throttled && s.throttled !== "0x0" ? ` ${t("hw_unclean_thr").replace("%s", esc(s.throttled))}` : "")
    + (top ? ` ${t("hw_unclean_top")}: ${top}` : "");
}
async function loadHealth() {
  const box = document.getElementById("health");
  if (!box) return;
  let h;
  try { h = await api("/api/health"); } catch (e) { box.textContent = e.message; return; }
  box.innerHTML = `<div class="row"><label class="switch"><input type="checkbox" id="hw-on" ${h.enabled ? "checked" : ""}><span></span></label> ${t("hw_switch")}
      <span class="chip ${h.active && h.enabled ? "ok" : ""}">${t(h.enabled ? (h.active ? "hw_on" : "hw_starting") : "hw_off")}</span></div>
    <p class="muted">${t("hw_d")}</p>
    <table>
      <tr><td>${t("hw_hw")}</td><td>${h.hw_watchdog ? `<span class="chip ok">${esc(h.hw_watchdog_value)}</span>` : `<span class="chip">${t("hw_off")}</span>`}</td></tr>
      <tr><td>${t("hw_today")}</td><td>${esc(h.today)} / 3</td></tr>
      <tr><td>${t("hw_last_t")}</td><td>${h.last ? `${esc(h.last.time)}(${esc(h.last.text)})` : "—"}</td></tr>
      ${h.unclean ? `<tr><td>${t("hw_unclean_t")}</td><td>${hwUnclean(h.unclean)}</td></tr>` : ""}
      <tr><td>${t("hw_cg")}</td><td>${h.memory_cgroup ? `<span class="chip ok">${t("hw_on")}</span>` : `<span class="chip warn">${t("hw_off")}</span>`}</td></tr>
    </table>
    ${(h.reboot_needed || []).length ? `<p class="lockbar">↻ ${t("hw_reboot_cg")}</p>` : ""}
    ${h.pending ? `<p class="lockbar">⏳ ${t("hw_pending").replace("%s", esc(h.pending.text))}</p>` : ""}`;
  document.getElementById("hw-on").onchange = async e => {
    try { await post("/api/health", {enabled: e.target.checked}); } catch (err) { toast(err.message); }
    loadHealth();
  };
}


// 写真・動画のバックアップ(Immich)
function immichBody(m) {
  const st = m.immich || {}, S = m.settings || {};
  const url = `http://${location.hostname}:${st.port || 2283}/`;
  const mlNow = st.ml ? t("im_ml_on") : t("im_ml_off");
  return `<p class="muted">${t("im_main")}</p>
    ${m.enabled ? `<p>${t("im_app")}<br><code>${esc(url)}</code></p>
      <p class="muted">${t("im_first")}</p>` : ""}
    <div class="row"><span class="chip ${st.ml ? "ok" : ""}">AI: ${mlNow}</span><span class="chip">${t("im_mem").replace("{gb}", ((st.mem_mb || 0) / 1024).toFixed(1))}</span>${st.version ? `<span class="chip">${esc(st.version)}</span>` : ""}</div>
    ${!st.ml && !st.ml_default && S.ml !== "on" ? `<p class="muted">${t("im_ml_small")}</p>` : ""}
    <details><summary>${t("pt_set")}</summary>
      <label>${t("im_ml")}<select data-k="ml">${[["", t("im_ml_auto").replace("{d}", st.ml_default ? t("im_ml_on") : t("im_ml_off"))], ["on", t("im_ml_on")], ["off", t("im_ml_off")]].map(([v, l]) => `<option value="${v}" ${(S.ml || "") === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <p class="muted">${t("im_ml_d")}</p>
      <label>${t("im_ext")}<input data-k="external" value="${esc(S.external || "")}" placeholder="/srv/dev-disk-by-uuid-…/写真"></label>
      <p class="muted">${t("im_ext_d")}</p>
      <button data-act="save">${t("save")}</button>
    </details>
    <p class="muted">${t("im_where").replace("{p}", esc(st.upload || ""))}</p>`;
}

// 迷惑メール監視(Patrol Frost Server)
function patrolBody(m) {
  const st = m.patrol || {}, S = m.settings || {};
  const base = `http://${location.hostname}:${st.port || 8585}`;
  return `<p class="muted">${t("pt_main")}</p>
    ${m.enabled ? `<div class="row"><a class="btnlink" href="${esc(base)}/" target="_blank" rel="noopener">${t("pt_user")} ↗</a>
      <a class="btnlink" href="${esc(base)}/admin" target="_blank" rel="noopener">${t("pt_admin")} ↗</a></div>
      <p class="muted">${t("pt_first")}</p>
      <div class="row"><span class="chip">${t("pt_ver")}: ${esc(st.installed_tag || "—")}</span>${st.follow ? `<span class="chip ok">${t("pt_follow")}</span>` : ""}${st.tag && st.installed_tag && st.tag !== st.installed_tag ? `<span class="chip warn">${t("pt_newver").replace("{v}", esc(st.tag))}</span>` : ""}<span class="chip">${t("pt_mem")}: ${esc(t("pt_prof_" + (st.profile || "standard")))}</span>${st.ai ? `<span class="chip ok">${t("pt_ai_chip")}</span>` : ""}${st.trust_proxy ? `<span class="chip ok">${t("pt_tunnel")}</span>` : ""}</div>` : ""}
    <details><summary>${t("pt_set")}</summary>
      <label>${t("pt_dns")}<input data-k="dns_forward" value="${esc(S.dns_forward || "")}" placeholder="${t("pt_dns_ph")}"></label>
      <p class="muted">${t("pt_dns_d")}</p>
      <label>${t("pt_ai")}<select data-k="ai">${["", "on"].map(v => `<option value="${v}" ${(S.ai || "") === v ? "selected" : ""} ${v === "on" && !st.ai_ok ? "disabled" : ""}>${t(v ? "pt_ai_on" : "pt_ai_off")}</option>`).join("")}</select></label>
      <p class="muted">${t(st.ai_ok ? "pt_ai_d" : "pt_ai_small")}${st.installed_tag && !st.ai_supported ? " " + t("pt_ai_old") : ""}</p>
      <label>${t("pt_prof")}<select data-k="profile">${["", "standard", "lite"].map(v => `<option value="${v}" ${(S.profile || "") === v ? "selected" : ""}>${t("pt_prof_" + (v || "auto"))}</option>`).join("")}</select></label>
      <button data-act="save">${t("save")}</button>
    </details>`;
}

// IRL 配信の中継(MediaMTX)と、電波が切れたときの場面の自動切り替え
function irlBody(m) {
  const st = m.irl || {}, S = m.settings || {}, U = st.urls;
  const cp = (v, label) => v ? `<div class="row"><span class="muted" style="min-width:9em">${label}</span><code style="flex:1;word-break:break-all">${esc(v)}</code><button data-irlcopy="${esc(v)}">${t("mc_copy")}</button></div>` : "";
  const stChip = {live: ["ok", "LIVE"], low: ["warn", "LOW"], brb: ["ng", "BRB"], off: ["", "—"]}[st.state || "off"] || ["", "—"];
  const obsChip = {ok: ["ok", t("irl_obs_ok")], idle: ["", t("irl_obs_idle")], ng: ["ng", t("irl_obs_ng")], manual: ["", t("irl_obs_manual")]}[st.obs] || ["", t("irl_obs_none")];
  const send = (u, title, note) => u ? `<h4 style="margin:10px 0 4px">${title}</h4>${note ? `<p class="muted">${note}</p>` : ""}
      ${cp(u.rtmp_server, t("irl_rtmp_server"))}${cp(u.rtmp_key, t("irl_rtmp_key"))}${cp(u.srt, "SRT")}${cp(u.srtla, "SRTLA")}` : "";
  const num = (k, def) => `<input data-k="${k}" type="number" min="0" style="width:6em" value="${esc(S[k] ?? def)}">`;
  let h = `<p class="muted">${t("irl_main")}</p>`;
  if (m.enabled) {
    h += `<div class="row"><span class="chip ${st.online ? "ok" : ""}">${t(st.online ? "irl_in_on" : "irl_in_off")}</span>
      ${st.online ? `<span>${Math.round(st.kbps || 0)} kbps</span>` : ""}
      <span class="chip ${stChip[0]}" title="${esc(t("irl_state_d"))}">${stChip[1]}</span>
      <span class="chip ${obsChip[0]}">OBS: ${obsChip[1]}</span>${st.scene ? `<span class="muted">${esc(st.scene)}</span>` : ""}</div>
      ${st.obs === "ng" && st.obs_error ? `<p class="err">${esc(st.obs_error)}</p>` : ""}
      ${st.last_switch ? `<p class="muted">${t("irl_last")}: ${esc(st.last_switch)}</p>` : ""}
      ${(st.tracks || []).length ? `<p class="muted">${t("irl_tracks")}: ${esc(st.tracks.map(x => x.codec + (x.sampleRate ? " " + x.sampleRate + "Hz" : "")).join(" / "))}</p>` : ""}`;
    if (U) {
      h += `<details open><summary>📱 ${t("irl_send")}</summary>
        <p class="muted">${t("irl_send_d")}</p>
        ${send(U.public, t("irl_from_out").replace("%s", esc(U.public_host || "")), t("irl_from_out_d").replace("%p", `TCP ${U.ports.rtmp} / UDP ${U.ports.srt}${U.ports.srtla ? " / UDP " + U.ports.srtla : ""}`))}
        ${!U.public ? `<p class="muted">${t("irl_no_public")}</p>` : ""}
        ${send(U.lan, t("irl_from_lan"), t("irl_from_lan_d"))}
        <p class="muted">${t("irl_apps")}</p>
        <button data-act="irl-regen">${t("irl_regen")}</button></details>
      <details><summary>🎥 ${t("irl_obs_recv")}</summary>
        <p class="muted">${t("irl_obs_recv_d")}</p>
        ${cp(U.obs.srt, "SRT (" + t("irl_rec") + ")")}${cp(U.obs.rtmp, "RTMP")}${cp(U.obs.webrtc, "WebRTC")}${cp(U.obs.hls, "HLS")}
        <p class="muted">${t("irl_obs_recv_d2")}</p></details>`;
    }
  } else {
    h += `<p class="muted">${t("irl_intro")}</p>`;
  }
  h += `<details><summary>${t("settings")}</summary>
    <h4 style="margin:8px 0 4px">${t("irl_s_send")}</h4>
    <label>${t("irl_public_host")}<input data-k="public_host" placeholder="${esc(t("irl_public_host_ph"))}" value="${esc(S.public_host)}"></label>
    <label class="chk"><input type="checkbox" data-k="srtla" ${S.srtla ? "checked" : ""}><span>${t("irl_srtla")}</span></label>
    <p class="muted">${t("irl_srtla_d")}</p>
    <h4 style="margin:12px 0 4px">${t("irl_s_obs")}</h4>
    <p class="muted">${t("irl_s_obs_d")}</p>
    <label>${t("irl_obs_host")}<input data-k="obs_host" placeholder="192.168.5.20" value="${esc(S.obs_host)}"></label>
    <label>${t("irl_obs_port")}<input data-k="obs_port" type="number" value="${esc(S.obs_port || 4455)}"></label>
    <label>${t("irl_obs_pw")}<input data-k="obs_password" type="password" value="${esc(S.obs_password)}"></label>
    <div class="row"><button data-act="irl-test">${t("irl_test")}</button></div><div data-irltest></div>
    <h4 style="margin:12px 0 4px">${t("irl_s_switch")}</h4>
    <label class="chk"><input type="checkbox" data-k="auto_switch" ${S.auto_switch === false ? "" : "checked"}><span>${t("irl_auto")}</span></label>
    <label class="chk"><input type="checkbox" data-k="only_streaming" ${S.only_streaming === false ? "" : "checked"}><span>${t("irl_only_streaming")}</span></label>
    <label>${t("irl_scene_live")}<input data-k="scene_live" list="irl-scenes" value="${esc(S.scene_live ?? "IRL LIVE")}"></label>
    <label>${t("irl_scene_low")}<input data-k="scene_low" list="irl-scenes" value="${esc(S.scene_low ?? "IRL LOW")}"></label>
    <label>${t("irl_scene_brb")}<input data-k="scene_brb" list="irl-scenes" value="${esc(S.scene_brb ?? "IRL BRB")}"></label>
    <datalist id="irl-scenes"></datalist>
    <p class="muted">${t("irl_scenes_d")}</p>
    <div class="row" style="flex-wrap:wrap;gap:8px">
      <label>${t("irl_low_kbps")} ${num("low_kbps", 800)} kbps</label>
      <label>${t("irl_low_sec")} ${num("low_sec", 3)} ${t("irl_sec")}</label>
      <label>${t("irl_brb_sec")} ${num("brb_sec", 3)} ${t("irl_sec")}</label>
      <label>${t("irl_back_sec")} ${num("back_sec", 5)} ${t("irl_sec")}</label></div>
    <label>${t("irl_media")}<input data-k="media_source" list="irl-media" placeholder="${esc(t("irl_media_ph"))}" value="${esc(S.media_source)}"></label>
    <datalist id="irl-media"></datalist>
    <p class="muted">${t("irl_cast")}</p>
    <button data-act="save">${t("save")}</button></details>`;
  return h;
}

function bindIrl(card, m) {
  card.querySelectorAll("[data-irlcopy]").forEach(b => b.onclick = () => { copyText(b.dataset.irlcopy); toast(t("copied")); });
  const q = s => card.querySelector(s);
  const b = q('[data-act="irl-regen"]');
  if (b) b.onclick = async () => { if (!confirm(t("irl_regen_q"))) return; try { await post("/api/irl/regen"); refresh(); } catch (e) { toast(e.message); } };
  const tb = q('[data-act="irl-test"]');
  if (tb) tb.onclick = async () => {
    const box = q("[data-irltest]");
    const body = {obs_host: q('[data-k="obs_host"]').value, obs_port: q('[data-k="obs_port"]').value, obs_password: q('[data-k="obs_password"]').value};
    box.innerHTML = `<p class="muted">${t("irl_testing")}</p>`;
    try {
      const r = await post("/api/irl/obs_test", body);
      card.querySelector("#irl-scenes").innerHTML = r.scenes.map(x => `<option value="${esc(x)}">`).join("");
      card.querySelector("#irl-media").innerHTML = r.media.map(x => `<option value="${esc(x)}">`).join("");
      const S = m.settings || {};
      const miss = [S.scene_live || "IRL LIVE", S.scene_low || "IRL LOW", S.scene_brb || "IRL BRB"].filter(x => !r.scenes.includes(x));
      box.innerHTML = `<p><span class="chip ok">OK</span> OBS ${esc(r.obs || "")} / WebSocket ${esc(r.ws || "")}</p>
        <p class="muted">${t("irl_scenes_found")}: ${esc(r.scenes.join("、"))}</p>
        ${miss.length ? `<p class="pwarn">${t("irl_scenes_missing").replace("%s", esc(miss.join("、")))}</p>` : ""}`;
    } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  };
}
