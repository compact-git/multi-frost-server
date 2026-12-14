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
const FAMILY_FEATURES = ["tv", "media", "radio", "music", "speaker", "game", "adblock", "cloud", "nas"];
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
    "mfs-music-assistant": "pn_ma", "mfs-mirakurun": "pn_mirakurun"};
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
