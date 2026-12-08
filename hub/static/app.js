"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtBytes = n => { if (n == null) return "-"; const u = ["B","KB","MB","GB","TB"]; let i = 0; while (n >= 1024 && i < 4) { n /= 1024; i++; } return n.toFixed(i ? 1 : 0) + u[i]; };
const host = location.hostname;
const ICONS = {vpn:"🛡", adblock:"🚫", nas:"🗄", tv:"📺", media:"🎞", cloud:"☁", radio:"📻", game:"🎮", tunnel:"🌐", ddns:"🔁"};
let STATUS = null;

async function api(path, opt = {}) {
  const o = {method: opt.method || "GET", headers: {"X-MFS": "1"}, credentials: "same-origin"};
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
async function boot() {
  const me = await api("/api/me");
  pickLang(me.lang);
  $("#ver").textContent = "Multi Frost Server v" + (me.kit || "?") + " — © compact";
  if (me.logged_in) {
    $("#auth").classList.add("hidden"); $("#main").classList.remove("hidden"); $("#tabs").classList.remove("hidden"); refresh();
    const jid = new URLSearchParams(location.search).get("job"); if (jid) showJob(jid);
    return;
  }
  $("#main").classList.add("hidden"); $("#tabs").classList.add("hidden"); $("#auth").classList.remove("hidden");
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
document.querySelectorAll("#tabs button").forEach(b => b.onclick = () => {
  document.querySelectorAll("#tabs button").forEach(x => x.classList.toggle("on", x === b));
  document.querySelectorAll("[data-page]").forEach(p => p.classList.toggle("hidden", p.dataset.page !== b.dataset.tab));
  if (b.dataset.tab === "radio") loadRadio(); else { clearInterval(piTimer); clearInterval(gameTimer); }
  if (b.dataset.tab === "storage") { loadStorageFeatures(); loadStorage(); loadCloud(); }
  if (b.dataset.tab === "settings") { loadIp(); loadDns(); loadWifi(); loadUpdate(); if (!window._conInit) { window._conInit = true; initTerm(); } }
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
  $("#job-close").onclick = () => { clearTimeout(timer); $("#job").classList.add("hidden"); refresh(); };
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
    <div><span>${t("sys_mem")}</span><b>${memPct}%</b><div class="bar-meter"><i style="width:${memPct}%"></i></div></div>
    <div><span>${t("sys_disk")} (${esc(STATUS.data_root)})</span><b>${fmtBytes(s.disk_total - s.disk_used)}</b><div class="bar-meter"><i style="width:${diskPct}%"></i></div></div>
    <div><span>${t("sys_ip")}</span><b style="font-size:14px">${esc((s.ips || []).slice(0, 2).join(" "))}</b></div>
    ${s.boot_sd ? `<div style="grid-column:1/-1" class="muted">⚠ ${t("sd_warn")}</div>` : ""}`;
  $("#mods").innerHTML = STATUS.modules.map(cardHtml).join("");
  STATUS.modules.forEach(bindCard);
  $("#root-path").value = STATUS.data_root;
}

function link(port, path = "") { return `${location.protocol}//${host}:${port}${path}`; }

function cardHtml(m) {
  const running = (m.containers || []).filter(c => c.state === "running").length;
  const total = (m.containers || []).length;
  let chip = m.enabled ? `<span class="chip ok">${t("on")}</span>` : `<span class="chip">${t("off")}</span>`;
  if (m.enabled && total && running < total) chip = `<span class="chip warn">${running}/${total}</span>`;
  const open = m.enabled && m.port ? `<a href="${link(m.port, m.path || "")}" target="_blank" rel="noopener">${t("open")} ↗</a>` : "";
  const kind = m.kind === "compose"
    ? `<span class="chip kind docker" title="${t("kind_docker_d")}">Docker</span>`
    : `<span class="chip kind system" title="${t("kind_system_d")}">System</span>`;
  return `<div class="panel card" id="card-${m.id}">${kind}
    <div class="head"><div class="ico">${ICONS[m.id]}</div>
      <div class="title"><b>${t("m_" + m.id)}</b><span>${t("m_" + m.id + "_d")}</span></div>
      ${chip}<label class="switch"><input type="checkbox" ${m.enabled ? "checked" : ""}><span></span></label></div>
    <div class="body">${t("howto_" + m.id) !== "howto_" + m.id ? `<details class="howto"><summary>${t("howto")}</summary><div>${t("howto_" + m.id)}</div></details>` : ""}${cardBody(m)}${m.data_root ? `<p class="muted" style="margin:6px 0 0">${t("sf_label")}: <code>${esc(m.data_root)}</code>${m.data_custom ? "" : " (" + t("sf_common") + ")"}</p>` : ""}</div>
    <div class="row">${open}</div></div>`;
}

function cardBody(m) {
  const S = m.settings || {};
  switch (m.id) {
  case "vpn":
    return m.installed ? `<p>${t("vpn_ok")} <a href="https://${host}:${esc(m.ui_port)}" target="_blank">${t("vpn_ui")} ↗</a></p>` : `<p class="muted">${t("vpn_none")}</p>`;
  case "nas":
    return `<p class="muted">${m.installed ? t("nas_note") : t("nas_first")}</p>
      ${m.installed ? `<p>${t("nas_ports")}: ${esc((m.web_ports || []).join(", ") || "—")}</p>` : ""}
      ${m.needs_fix ? `<p class="err">⚠ ${t("nas_fix_d")}</p><button data-act="nas-fix">${t("nas_fix")}</button>` : ""}`;
  case "tv": {
    const c = m.check || {};
    const ok = b => `<span class="chip ${b ? "ok" : "ng"}">${b ? "OK" : "—"}</span>`;
    return `<table>
      <tr><td>${t("tv_tuner")}</td><td>${ok(c.tuner && c.dvb)}</td></tr>
      <tr><td>${t("tv_fw")}</td><td>${ok(c.firmware)} <button data-act="fw-fetch">${t("tv_fw_fetch")}</button>
        <button data-act="fw-file">${t("tv_fw_upload")}</button><input type="file" class="hidden" data-fw></td></tr>
      <tr><td>${t("tv_reader")}</td><td>${ok(c.reader)}</td></tr>
      <tr><td>${t("tv_enc")}</td><td>${c.model === "Pi 5" ? t("enc_sw") : t("enc_hw")}</td></tr></table>
      <p class="muted">${t("tv_help")}</p>
      ${m.enabled ? `<button data-act="scan">${t("tv_scan")}</button>` : ""}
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
      <label class="row" style="margin:6px 0"><input type="checkbox" data-k="firebog" style="width:auto;flex:none;min-width:0" ${S.firebog === false ? "" : "checked"}> ${t("ab_firebog")}</label>
      <label>${t("ab_custom_lists")}<textarea data-k="custom_lists" rows="3" placeholder="https://...">${esc(S.custom_lists)}</textarea></label>
      <div class="row"><button data-act="save">${t("save")}</button>${m.enabled ? `<button data-act="ab-apply">${t("ab_apply")}</button>` : ""}</div>
      <p class="muted">${t("ab_notes")}</p></details>`;
    return h;
  }
  case "media":
    return `<p class="muted">Kodi: 「Jellyfin for Kodi」 / WebDAV: Nextcloud</p>`;
  case "game": return gameBody(m);
  case "radio":
    return `<p class="muted">${t("tab_radio")} → ${t("radio_live")} / ${t("radio_guide")} / ${t("radio_res")}</p>`;
  case "tunnel":
    return `<details><summary>${t("settings")}</summary>
      <label>${t("tunnel_token")}<textarea data-k="token" rows="3">${esc(S.token)}</textarea></label>
      <button data-act="save">${t("save")}</button>
      <p class="muted">${t("tunnel_map")}</p>
      <table><tr><th>例</th><th>Service</th></tr>
        <tr><td>home.example.com</td><td><code>http://localhost:80</code></td></tr>
        <tr><td>cloud.example.com</td><td><code>http://localhost:8081</code></td></tr>
        <tr><td>tv.example.com</td><td><code>http://localhost:8888</code></td></tr>
        <tr><td>nas.example.com</td><td><code>http://localhost:8080</code></td></tr></table>
      <p class="muted">⚠ ${t("tunnel_warn")}</p></details>`;
  case "ddns":
    return `<details><summary>${t("settings")}</summary>
      <label>${t("ddns_id")}<input data-k="mydns_id" value="${esc(S.mydns_id)}"></label>
      <label>${t("ddns_pw")}<input data-k="mydns_password" type="password" value="${esc(S.mydns_password)}"></label>
      <label><input type="checkbox" data-k="mydns_ipv6" style="width:auto" ${S.mydns_ipv6 ? "checked" : ""}> ${t("ddns_v6")}</label>
      <label>${t("ddns_urls")}<textarea data-k="custom_urls" rows="2">${esc(S.custom_urls)}</textarea></label>
      <label>${t("ddns_int")}<input data-k="interval_min" type="number" min="10" value="${esc(S.interval_min || 60)}"></label>
      <div class="row"><button data-act="save">${t("save")}</button><button data-act="ddns-test">${t("ddns_test")}</button></div>
      <pre data-ddns class="hidden"></pre></details>`;
  }
  return "";
}

const HOWTO_OPEN = new Set();
function bindCard(m) {
  const card = $("#card-" + m.id);
  card.querySelector(".switch input").onchange = async e => {
    const on = e.target.checked;
    if (!on && !confirm(t(m.id === "adblock" ? "ab_confirm_off" : m.id === "game" ? "gm_confirm_off" : "confirm_off"))) { e.target.checked = true; return; }
    try {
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
  act("save", async () => {
    const body = {};
    card.querySelectorAll("[data-k]").forEach(i => body[i.dataset.k] = i.type === "checkbox" ? i.checked : i.value);
    try { await post(`/api/module/${m.id}/settings`, body); toast(t("saved")); } catch (e) { toast(e.message); }
  });
  act("ddns-test", async () => {
    const r = await post("/api/ddns/test"); const pre = card.querySelector("[data-ddns]");
    pre.classList.remove("hidden"); pre.textContent = (r.result || []).join("\n");
  });
  act("ab-pause", async () => { try { await post("/api/adblock/pause", {seconds: 300}); refresh(); } catch (e) { toast(e.message); } });
  act("ab-resume", async () => { try { await post("/api/adblock/pause", {seconds: 0}); refresh(); } catch (e) { toast(e.message); } });
  act("ab-lists", async () => { const r = await post("/api/adblock/update"); showJob(r.job); });
  act("ab-apply", async () => {
    const body = {}; card.querySelectorAll("[data-k]").forEach(i => body[i.dataset.k] = i.type === "checkbox" ? i.checked : i.value);
    await post(`/api/module/${m.id}/settings`, body); const r = await post("/api/adblock/apply"); showJob(r.job);
  });
  if (m.id === "game") bindGame(card, m);
  if (m.id === "cloud") bindNc(card, m);
  act("nas-fix", async () => { const r = await post("/api/nas/fix"); showJob(r.job); });
  act("fw-fetch", async () => { const r = await post("/api/tv/firmware/fetch"); showJob(r.job); });
  act("fw-file", () => card.querySelector("[data-fw]").click());
  const fw = card.querySelector("[data-fw]");
  if (fw) fw.onchange = async () => {
    const f = fw.files[0]; if (!f) return;
    const r = await api("/api/tv/firmware", {method: "POST", raw: true, body: await f.arrayBuffer()}); showJob(r.job);
  };
  act("scan", async () => { const r = await post("/api/tv/scan"); showJob(r.job); });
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
      <p class="muted">${t("gm_rom_note")}</p></details>
    <details><summary>${t("settings")}</summary>
      <label>${t("gm_audio")}<select data-k="audio_device"><option value="">${t("gm_audio_auto")}</option>
        ${(m.audio_devices || []).map(d => `<option value="${esc(d.id)}" ${S.audio_device === d.id ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select></label>
      <button data-act="save">${t("save")}</button></details>
    <p class="muted">${t("gm_help")}</p>`;
}
function bindGame(card, m) {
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
      sessionStorage.setItem("mfs_gsys", id); refresh();
    });
  };
  sel.value = sessionStorage.getItem("mfs_gsys") || sel.value;
  if (sessionStorage.getItem("mfs_gsys")) card.querySelector("[data-groms]").open = true;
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
    prog.textContent = ""; fi.value = ""; sessionStorage.setItem("mfs_gsys", id); refresh();
  };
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
    $("#pi-vol").onchange = () => { store.set("mfs_vol", $("#pi-vol").value); const w = piState && piState.what; if (piState && piState.playing && w) piPlay(w.kind, w.target); };
    $("#pi-dev").onchange = () => { store.set("mfs_dev", $("#pi-dev").value); const w = piState && piState.what; if (piState && piState.playing && w) piPlay(w.kind, w.target); };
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
  loadPrograms(); loadRes(); loadRecs(); loadDrive();
  $("#radio-log").textContent = (await api("/api/radio/log")).join("\n");
}

async function loadPrograms() {
  const list = await api(`/api/radio/programs?station=${encodeURIComponent($("#pg-station").value)}&date=${$("#pg-date").value}`);
  $("#programs").innerHTML = list.map((p, i) =>
    `<div class="item"><div class="t"><b>${esc(p.title)}</b><span>${fmtT(p.ft)}–${p.to.slice(8, 10)}:${p.to.slice(10, 12)} ${esc(p.pfm)}</span></div>
     <button data-i="${i}">${t("reserve")}</button></div>`).join("");
  $("#programs").querySelectorAll("button").forEach(b => b.onclick = async () => {
    try { await post("/api/radio/reservations", list[+b.dataset.i]); b.disabled = true; loadRes(); } catch (e) { toast(e.message); }
  });
}

async function loadRes() {
  const res = await api("/api/radio/reservations");
  $("#reservations").innerHTML = res.map(r =>
    `<div class="item"><div class="t"><b>${esc(r.title)}</b><span>${fmtT(r.ft)} ${esc(r.station)} ${r.source === "keyword" ? "🔑" : ""}</span></div>
     <span class="chip ${r.state === "done" ? "ok" : r.state === "failed" || r.state === "missed" ? "ng" : r.state === "recording" ? "warn" : ""}">${t("st_" + r.state)}</span>
     ${r.state === "waiting" ? `<button data-id="${esc(r.id)}">${t("del")}</button>` : ""}</div>`).join("");
  $("#reservations").querySelectorAll("button").forEach(b => b.onclick = async () => {
    await api("/api/radio/reservations", {method: "DELETE", body: {id: b.dataset.id}}); loadRes();
  });
}

async function loadRecs() {
  const recs = await api("/api/radio/recordings");
  $("#recordings").innerHTML = recs.map((r, i) =>
    `<div class="item"><div class="t"><b>${esc(r.name)}</b><span>${fmtBytes(r.size)}</span></div>
     <button data-a="play" data-i="${i}">${t("play")}</button>
     <a href="/api/radio/file/${encodeURIComponent(r.name)}?dl=1"><button>${t("dl")}</button></a>
     <button data-a="drive" data-i="${i}">${t("upload_drive")}</button>
     <button data-a="del" data-i="${i}" class="danger">${t("del")}</button></div>`).join("");
  $("#recordings").querySelectorAll("button[data-a]").forEach(b => b.onclick = async () => {
    const r = recs[+b.dataset.i];
    if (b.dataset.a === "play") {
      if (outMode() === "pi") { await piPlay("file", r.name); return; }
      const p = $("#player"); p.src = "/api/radio/file/" + encodeURIComponent(r.name); p.play().catch(() => {});
    }
    if (b.dataset.a === "drive") { try { const j = await post("/api/radio/upload", {name: r.name}); showJob(j.job); } catch (e) { toast(e.message); } }
    if (b.dataset.a === "del" && confirm(t("confirm_del"))) { await api("/api/radio/recordings", {method: "DELETE", body: {name: r.name}}); loadRecs(); }
  });
}

async function loadDrive() {
  const d = await api("/api/drive");
  const S = (STATUS.modules.find(m => m.id === "radio").settings) || {};
  let h = `<h3 style="margin-top:12px">${t("drive")}</h3>`;
  if (!d.configured) h += `<p class="muted">${t("drive_cfg_missing")}</p>`;
  else if (d.connected) h += `<p><span class="chip ok">${t("drive_connected")}</span> <button id="dr-unlink">${t("drive_unlink")}</button></p>`;
  else if (d.pending) h += `<p>${t("drive_code")} <b style="font-size:20px;letter-spacing:.1em">${esc(d.pending.user_code)}</b><br>
      <a href="${esc(d.pending.url)}" target="_blank" rel="noopener">${esc(d.pending.url)}</a></p>`;
  else h += `<button id="dr-link">${t("drive_link")}</button>`;
  h += `<label><input type="checkbox" id="dr-auto" style="width:auto" ${S.drive_upload ? "checked" : ""}> ${t("drive_auto")}</label>
        <label><input type="checkbox" id="dr-del" style="width:auto" ${S.drive_delete_local ? "checked" : ""}> ${t("drive_del")}</label>
        <label>${t("drive_folder")}<input id="dr-folder" value="${esc(S.drive_folder || "Radi Frost")}"></label>
        <button id="dr-save">${t("save")}</button>`;
  $("#drive-box").innerHTML = h;
  const b = (id, fn) => { const el = $(id); if (el) el.onclick = fn; };
  b("#dr-link", async () => { try { await post("/api/drive/link"); loadDrive(); pollDrive(); } catch (e) { toast(e.message); } });
  b("#dr-unlink", async () => { await post("/api/drive/disconnect"); loadDrive(); });
  b("#dr-save", async () => { await post("/api/module/radio/settings", {drive_upload: $("#dr-auto").checked,
    drive_delete_local: $("#dr-del").checked, drive_folder: $("#dr-folder").value}); await refresh(); toast(t("saved")); });
}
function pollDrive() { let n = 0; const iv = setInterval(async () => {
  const d = await api("/api/drive"); if (!d.pending || ++n > 360) { clearInterval(iv); loadDrive(); } }, 5000); }

// ------------------------------------------------------------ クラウドストレージ
let CL = null;
const CL_FIELD = {
  url: () => `<label><span>${t("cl_url")}</span><input data-f="url" autocapitalize="off" placeholder="https://"></label>`,
  user: (p) => `<label><span>${t(["mega", "filen"].includes(p) ? "cl_email" : "cl_user")}</span><input data-f="user" autocapitalize="off" autocomplete="off"></label>`,
  password: () => `<label><span>${t("cl_pw")}</span><input data-f="password" type="password" autocomplete="new-password"></label>`,
  twofa: () => `<label><span>${t("cl_twofa")}</span><input data-f="twofa" inputmode="numeric" autocomplete="one-time-code"></label>`,
  api_key: () => `<details><summary class="muted">${t("cl_apikey")}</summary><input data-f="api_key" type="password" autocomplete="off"></details>`,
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
        <span class="chip ${e.mounted ? "ok" : "ng"}">${t(e.mounted ? "cl_mounted" : "cl_unmounted")}</span></b>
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
    $("#cl-form").open = true; $("#cl-hint").textContent += " " + t("cl_keep_pw");
  });
}
function clFields() {
  const id = $("#cl-provider").value, p = CL.providers.find(x => x.id === id);
  if (!p) return;
  const oauth = p.auth === "oauth";
  $("#cl-fields").innerHTML = p.fields.map(f => CL_FIELD[f](id)).join("");
  $("#cl-oauth").classList.toggle("hidden", !oauth);
  $("#cl-oauth-link").innerHTML = ""; $("#cl-oauth-url").value = "";
  $("#cl-name").placeholder = id + "-1";
  $("#cl-hint").textContent = t(oauth ? "cl_hint_oauth" : "cl_hint_" + id);
}
$("#cl-provider").onchange = clFields;
$("#cl-oauth-start").onclick = async () => {
  $("#cl-oauth-link").textContent = "…";
  try {
    const r = await post("/api/cloud/oauth/start", {provider: $("#cl-provider").value});
    $("#cl-oauth-link").innerHTML = `<a href="${esc(r.auth_url)}" target="_blank" rel="noopener">${t("cl_oauth_open")}</a>`;
  } catch (e) { $("#cl-oauth-link").textContent = ""; toast(e.message); }
};
$("#cl-save").onclick = async () => {
  const body = {provider: $("#cl-provider").value, name: $("#cl-name").value, cache_gb: +$("#cl-cache").value,
                readonly: $("#cl-ro").checked, oauth_url: $("#cl-oauth-url").value};
  $("#cl-fields").querySelectorAll("[data-f]").forEach(i => body[i.dataset.f] = i.value);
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
  $("#sf-list").innerHTML = d.rows.map(r => {
    const opts = [`<option value="" ${r.custom ? "" : "selected"}>${t("sf_common")} (${esc(d.common)})</option>`]
      .concat(d.candidates.map(c => `<option value="${esc(c.path)}" ${r.custom && r.path === c.path ? "selected" : ""}>${esc(c.label)} — ${esc(c.path)} (${free(c)})</option>`));
    if (r.custom && !d.candidates.some(c => c.path === r.path)) opts.push(`<option value="${esc(r.path)}" selected>${esc(r.path)}</option>`);
    return `<div class="item" style="flex-wrap:wrap"><div class="t" style="min-width:180px"><b>${t("m_" + r.id)}</b>
        <span><code>${esc(r.folder)}</code> · ${free(r)}</span></div>
      <select data-sf="${r.id}" style="width:auto;flex:1;min-width:220px">${opts.join("")}</select>
      <label class="row" style="flex:none;margin:0"><input type="checkbox" data-sfmove="${r.id}" checked style="width:auto;flex:none;min-width:0"> ${t("sf_move")}</label>
      <button data-sfgo="${r.id}">${t("sf_change")}</button></div>`;
  }).join("");
  $("#sf-list").querySelectorAll("[data-sfgo]").forEach(b => b.onclick = async () => {
    const id = b.dataset.sfgo, move = $(`[data-sfmove="${id}"]`).checked;
    if (!confirm(t(move ? "sf_confirm_move" : "sf_confirm_nomove"))) return;
    try { const r = await post("/api/storage", {module: id, path: $(`[data-sf="${id}"]`).value, move}); showJob(r.job, loadStorageFeatures); }
    catch (e) { toast(e.message); }
  });
}

// ------------------------------------------------------------ 保存先
async function loadStorage() {
  const disks = await api("/api/disks");
  $("#disks").innerHTML = disks.map((d, i) =>
    `<div class="item"><div class="t"><b>${esc(d.label || d.path)} <span class="muted">${esc(d.model || "")}</span></b>
      <span>${esc(d.path)} · ${esc(d.fstype || "-")} · ${fmtBytes(d.size)} ${d.mount ? "· " + esc(d.mount) : ""}</span></div>
      ${d.system ? `<span class="chip">${t("system")}</span>` : d.mount
        ? `<button data-use="${esc(d.mount)}">${t("use_here")}</button>` : `<button data-m="${i}">${t("mount")}</button>`}</div>`).join("");
  $("#disks").querySelectorAll("[data-m]").forEach(b => b.onclick = async () => {
    if (!confirm(t("confirm_mount"))) return;
    try { const r = await post("/api/disks/mount", {path: disks[+b.dataset.m].path}); showJob(r.job, loadStorage); } catch (e) { toast(e.message); }
  });
  $("#disks").querySelectorAll("[data-use]").forEach(b => b.onclick = () => { $("#root-path").value = b.dataset.use + "/multi-frost-server"; });
}
$("#root-save").onclick = async () => {
  try { const r = await post("/api/data_root", {path: $("#root-path").value}); toast(r.note); refresh(); } catch (e) { toast(e.message); }
};

// ------------------------------------------------------------ IP アドレス(DHCP / 固定)
let ipTimer = null;
async function loadIp() {
  const d = await api("/api/net");
  $("#ipcfg").innerHTML = d.connections.map((c, i) => `
    <div class="item" style="flex-direction:column;align-items:stretch">
      <div class="row"><b>${t(c.type === "wifi" ? "ip_wifi" : "ip_wired")}</b><span class="muted">${esc(c.name)} · ${t("ip_now")} ${esc(c.address)}/${c.prefix}</span></div>
      <label>${t("ip_mode")}<select data-ip="mode" data-i2="${i}"><option value="auto" ${c.method === "auto" ? "selected" : ""}>${t("ip_auto")}</option>
        <option value="manual" ${c.method === "manual" ? "selected" : ""}>${t("ip_manual")}</option></select></label>
      <div data-ipman="${i}" class="${c.method === "manual" ? "" : "hidden"}">
        <div class="ipgrid"><label>${t("ip_addr")}<input data-ip="address" value="${esc(c.address)}" inputmode="decimal"></label>
          <label>${t("ip_prefix")}<input data-ip="prefix" value="${c.prefix}" inputmode="numeric"></label>
          <label>${t("ip_gw")}<input data-ip="gateway" value="${esc(c.gateway)}" inputmode="decimal"></label>
          <label>${t("ip_dns")}<input data-ip="dns" value="${esc(c.dns.filter(x => !["1.1.1.1", "8.8.8.8"].includes(x)).join(" "))}"></label></div>
      </div>
      <div class="row"><button data-ipgo="${i}">${t("ip_apply")}</button></div></div>`).join("") +
    `<p class="muted">${t("ip_hint")}</p><div id="ip-pending"></div>`;
  $("#ipcfg").querySelectorAll("[data-ip=mode]").forEach(sel => sel.onchange = () =>
    $(`[data-ipman="${sel.dataset.i2}"]`).classList.toggle("hidden", sel.value !== "manual"));
  $("#ipcfg").querySelectorAll("[data-ipgo]").forEach(b => b.onclick = async () => {
    const box = b.closest(".item"), c = d.connections[+b.dataset.ipgo];
    const v = k => box.querySelector(`[data-ip="${k}"]`).value;
    if (!confirm(t("ip_confirm"))) return;
    try {
      const r = await post("/api/net/apply", {name: c.name, mode: v("mode"), address: v("address"), prefix: +v("prefix"), gateway: v("gateway"), dns: v("dns")});
      const urls = [r.address ? `http://${r.address}/?netconfirm=${r.token}` : null, `http://${r.host}/?netconfirm=${r.token}`].filter(Boolean);
      let left = r.seconds;
      const draw = () => { $("#ip-pending").innerHTML = `<p class="err">${t("ip_pending")} (${t("ip_left")} ${left}${t("ip_sec")})</p>` +
        urls.map(u => `<p><a href="${esc(u)}" target="_blank" rel="noopener">${t("ip_open")} ${esc(u.split("/?")[0])}</a></p>`).join(""); };
      draw(); clearInterval(ipTimer); ipTimer = setInterval(() => { left--; if (left <= 0) clearInterval(ipTimer); draw(); }, 1000);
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
    <div class="row"><label class="switch"><input type="checkbox" id="dns-fb" ${d.fallback ? "checked" : ""}><span></span></label> ${t("dns_fb")}</div>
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
    ${w.wired ? `<p class="muted">${t("wf_wired")}</p>` : ""}
    <table><tr><td>${t("wf_conn")}</td><td>${esc(w.ssid || "—")} ${w.security ? `<span class="chip">${esc(w.security)}</span>` : ""}</td></tr>
      <tr><td>${t("wf_signal")}</td><td>${esc(w.signal ?? "—")}</td></tr>
      <tr><td>${t("wf_ps")}</td><td>${esc(w.powersave || "—")}</td></tr>
      <tr><td>${t("wf_counts")}</td><td>${c.reconnects || 0} / ${c.nm_restarts || 0} / ${c.driver_reloads || 0} ${c.last_time ? "(" + esc(c.last_action) + " " + esc(c.last_time) + ")" : ""}</td></tr></table>
    ${w.rej16 >= 3 ? `<p class="err">⚠ ${t("wf_rej").replace("%n", w.rej16)}</p>` : ""}
    <div class="row"><label class="switch"><input type="checkbox" id="wf-guard" ${w.guard ? "checked" : ""}><span></span></label> ${t("wf_guard")}</div>
    <p class="muted">${t("wf_guard_d")}</p>
    <div class="row"><label class="switch"><input type="checkbox" id="wf-chip" ${w.chip_fix.length ? "checked" : ""}><span></span></label> ${t("wf_chip")}</div>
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
  $("#pi-now").textContent = piState.playing ? `${t("pi_playing")} ${w.kind === "live" ? w.target : w.target}` : t("pi_idle");
  $("#stations").querySelectorAll("button").forEach(b => b.classList.toggle("on", !!(piState.playing && w.kind === "live" && w.target === b.dataset.sid)));
}
async function piPlay(kind, target) {
  $("#play-err").textContent = "";
  try { await post("/api/radio/local", {kind, target, device: $("#pi-dev").value, volume: +$("#pi-vol").value}); }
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
    TERM.onResize(({cols, rows}) => { if (TWS && TWS.readyState === 1) TWS.send(JSON.stringify({t: "resize", cols, rows})); });
    new ResizeObserver(() => { try { FIT.fit(); } catch (e) { /* 非表示中 */ } }).observe($("#term"));
  }
  TERM.reset(); FIT.fit();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/api/term/ws?token=${encodeURIComponent(tok)}&cols=${TERM.cols}&rows=${TERM.rows}`);
  ws.binaryType = "arraybuffer"; TWS = ws;
  ws.onopen = () => { termState(true); TERM.focus(); };
  ws.onmessage = e => {
    if (typeof e.data === "string") { try { if (JSON.parse(e.data).t === "exit") ws.close(); } catch (x) { /* 無視 */ } return; }
    TERM.write(new Uint8Array(e.data));
  };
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
