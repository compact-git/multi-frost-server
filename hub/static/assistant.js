"use strict";
// ------------------------------------------------------------ AI アシスタント(オマケ機能)
// 会話はメモリーの中だけ(Pi を再起動すると消えます)。残すのは「文字で保存」を押したときだけ。
const AI_OPEN = new Set();
const AI_VOICES_JA = [["ja-JP-NanamiNeural", "Nanami(女性)"], ["ja-JP-KeitaNeural", "Keita(男性)"]];
const AI_VOICES_EN = [["en-US-JennyNeural", "Jenny (US)"], ["en-US-AriaNeural", "Aria (US)"], ["en-US-GuyNeural", "Guy (US)"],
  ["en-US-AvaMultilingualNeural", "Ava (US)"], ["en-US-AndrewMultilingualNeural", "Andrew (US)"], ["en-GB-SoniaNeural", "Sonia (UK)"], ["en-GB-RyanNeural", "Ryan (UK)"]];
const AI_LIMITS = {stt: 2000, llm: 250};   // Groq の無料枠の目安(1 日あたり。変わることがあります)
let AI_TIMER = null;

function aiSecure() { return location.protocol === "https:" && !!(navigator.mediaDevices && window.MediaRecorder); }

function aiStateChip(st) {
  if (!st.active) return `<span class="chip ng">${t("ai_st_stopped")}</span>`;
  const map = {idle: ["ok", "ai_st_idle"], listening: ["warn", "ai_st_listen"], thinking: ["warn", "ai_st_think"],
    speaking: ["warn", "ai_st_speak"], error: ["ng", "ai_st_error"]};
  const [c, k] = map[st.state] || ["", "ai_st_start"];
  return `<span class="chip ${c}">${t(k)}</span>`;
}

function aiTurns(st) {
  const turns = st.turns || [];
  if (!turns.length) return `<p class="muted">${t("ai_conv_empty")}</p>`;
  return turns.map(x => `<div class="aiturn">
      ${x.heard ? `<div class="ai-u">🗣 ${esc(x.heard)}</div>` : ""}
      ${x.reply ? `<div class="ai-a">🤖 ${esc(x.reply)}</div>` : ""}
      ${x.screen ? `<div class="ai-s">${esc(x.screen).replace(/(https?:\/\/[^\s<)]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>')}</div>` : ""}
      ${x.error ? `<div class="err">${esc(x.error)}</div>` : ""}</div>`).join("");
}

function aiBody(m) {
  const S = m.settings || {}, st = m.ai || {};
  const v = (k, d) => S[k] != null && S[k] !== "" ? S[k] : d;
  const opt = (k, list, d) => list.map(([val, lab]) => `<option value="${esc(val)}" ${String(v(k, d)) === String(val) ? "selected" : ""}>${esc(lab)}</option>`).join("");
  const sec = (id, title, body, open) => `<details data-aisec="${id}" ${AI_OPEN.has(id) || open ? "open" : ""}><summary>${title}</summary>${body}</details>`;
  const u = st.usage || {};
  const meter = (k, label) => {
    const n = u[k] || 0, lim = AI_LIMITS[k];
    return `<div class="aimeter"><span>${label}</span><b>${n}${lim ? ` / ${lim}` : ""}</b>${lim ? `<div class="bar-meter"><i style="width:${Math.min(100, n / lim * 100)}%"></i></div>` : ""}</div>`;
  };
  let h = "";
  if (!m.enabled || !st.installed) {
    h += `<p class="muted">${t("ai_intro")}</p>`;
  } else {
    const tr = st.training;
    h += `<div class="row" data-aitop>${aiStateChip(st)}<span class="muted">${t("ai_ww")}: <b>${esc(st.wakeword_label || "—")}</b></span></div>
      ${st.error ? `<p class="err">${esc(st.error)}</p>` : ""}
      ${!st.keys.groq ? `<p class="err">${t("ai_need_key")}</p>` : ""}
      ${tr ? `<p class="muted">🧠 ${t("ai_tr_now").replace("%s", esc(tr.name))} ${tr.running ? `${tr.percent || 0}%${tr.eta ? " / " + t("ai_eta") + " " + esc(tr.eta) : ""}` : t("ai_tr_sched")}</p>` : ""}
      <div class="row">${aiSecure() ? `<button class="primary" data-act="ai-talk">🎙 ${t("ai_talk")}</button>` : `<span class="muted">${t("ai_talk_https")}</span>`}</div>
      <div data-aiconv class="aiconv">${aiTurns(st)}</div>
      <div class="row"><button data-act="ai-save">${t("ai_save_text")}</button><button data-act="ai-clear">${t("ai_clear")}</button></div>
      <p class="muted">${t("ai_conv_note")}</p>
      <div class="aimeters">${meter("stt", t("ai_u_stt"))}${meter("llm", t("ai_u_llm"))}${meter("tts", t("ai_u_tts"))}</div>
      <p class="muted">${t("ai_u_note")}</p>`;
    if (st.data_on_sd) h += `<p class="muted">⚠ ${t("ai_sd_warn")}</p>`;
  }
  // 設定(保存ボタンでまとめて保存)
  h += sec("set", t("settings"), `
    <label>${t("ai_llm")}<select data-k="llm">${opt("llm", [["groq", t("ai_llm_groq")], ["gemini", t("ai_llm_gemini")]], "groq")}</select></label>
    <label>${t("ai_lang_llm")}<select data-k="lang_llm">${opt("lang_llm", [["same", t("ai_lang_same")], ["gemini", "Gemini"], ["groq", "Groq"]], "same")}</select></label>
    <p class="muted">${t("ai_lang_llm_d")}</p>
    <label>Groq API ${t("ai_key")}<input data-k="groq_key" type="password" autocomplete="off" value="${esc(S.groq_key)}"></label>
    <details class="howto"><summary>${t("ai_key_groq_how")}</summary><div>${t("ai_key_groq_steps")}</div></details>
    <label>Gemini API ${t("ai_key")} (${t("ai_optional")})<input data-k="gemini_key" type="password" autocomplete="off" value="${esc(S.gemini_key)}"></label>
    <details class="howto"><summary>${t("ai_key_gemini_how")}</summary><div>${t("ai_key_gemini_steps")}</div></details>
    <div class="row"><button data-act="ai-keys">${t("ai_key_check")}</button><span data-aikeys class="muted"></span></div>
    <label>${t("ai_voice_ja")}<select data-k="voice_ja">${opt("voice_ja", AI_VOICES_JA, "ja-JP-NanamiNeural")}</select></label>
    <label>${t("ai_voice_en")}<select data-k="voice_en">${opt("voice_en", AI_VOICES_EN, "en-US-JennyNeural")}</select></label>
    <details><summary>${t("ai_adv")}</summary>
      <label>${t("ai_groq_model")}<input data-k="groq_model" value="${esc(v("groq_model", "groq/compound"))}"></label>
      <label>${t("ai_gemini_model")}<input data-k="gemini_model" value="${esc(v("gemini_model", "gemini-flash-latest"))}"></label>
      <label>${t("ai_stt_model")}<input data-k="stt_model" value="${esc(v("stt_model", "whisper-large-v3-turbo"))}"></label>
      <label>${t("ai_threshold")}<input data-k="threshold" type="number" min="0.2" max="0.95" step="0.05" value="${esc(v("threshold", 0.6))}"></label>
      <p class="muted">${t("ai_threshold_d")}</p>
      <label class="row" style="margin:6px 0"><input type="checkbox" data-k="duck_radio" ${S.duck_radio === false ? "" : "checked"} style="width:auto;flex:none;min-width:0"> ${t("ai_duck")}</label>
    </details>
    <p class="muted">${t("ai_free_note")}</p>
    <button data-act="save">${t("save")}</button>`);
  // マイク・スピーカー(このカードだけの設定)
  const cur = (k, list) => { const x = S[k] || ""; return x && !list.some(d => d.id === x) ? [{id: x, name: x}].concat(list) : list; };
  const devSel = (k, list) => `<select data-k="${k}" data-aidev="${k}"><option value="">${t("ai_dev_default")}</option>
      ${cur(k, list).map(d => `<option value="${esc(d.id)}" ${S[k] === d.id ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>`;
  h += sec("dev", t("ai_devices"), `
    <p class="muted">${t("ai_devices_d")}</p>
    <label>${t("ai_mic")}${devSel("mic", [])}</label>
    <div class="row"><button data-act="ai-test-mic">${t("ai_test_mic")}</button><span data-aimic class="muted"></span></div>
    <label>${t("ai_speaker")}${devSel("speaker", [])}</label>
    <div class="row"><button data-act="ai-test-spk">${t("ai_test_spk")}</button><button data-act="ai-dev-reload">${t("ai_dev_reload")}</button></div>
    <p class="muted">${t("ai_devices_usb")}</p>
    <button data-act="save">${t("save")}</button>`);
  if (m.enabled && st.installed) {
    h += sec("ww", t("ai_ww_title"), `<div data-aiww class="muted">…</div>`);
    h += sec("bt", t("ai_bt"), `<p class="muted">${t("ai_bt_d")}</p><div data-gbtbody class="muted">…</div>`);
  }
  return h;
}

// ------------------------------------------------------------ 呼びかけ言葉
function aiWwDraw(card, m, st) {
  const box = card.querySelector("[data-aiww]");
  if (!box) return;
  const cur = (m.settings || {}).wakeword || "builtin:hey_jarvis";
  const busy = !!st.training;
  const chip = w => {
    if (w.kind === "builtin") return `<span class="chip ok">${t("ai_ww_ready")}</span>`;
    const map = {ready: ["ok", "ai_ww_ready"], none: ["", "ai_ww_none"], training: ["warn", "ai_ww_training"],
      scheduled: ["warn", "ai_ww_scheduled"], paused: ["warn", "ai_ww_paused"], error: ["ng", "ai_ww_error"]};
    const [c, k] = map[w.state] || ["", "ai_ww_none"];
    return `<span class="chip ${c}">${t(k)}${w.state === "training" ? ` ${w.percent || 0}%` : ""}</span>`;
  };
  box.classList.remove("muted");
  box.innerHTML = `<table class="aiww">${st.wakewords.map(w => {
      const usable = w.kind === "builtin" || w.state === "ready";
      return `<tr><td><label class="row" style="gap:6px;margin:0"><input type="radio" name="aiww" value="${esc(w.id)}" ${cur === w.id ? "checked" : ""} ${usable ? "" : "disabled"} style="width:auto;flex:none;min-width:0">
          <span><b>${esc(w.name)}</b>${w.name !== w.phrase ? ` <span class="muted">「${esc(w.phrase)}」</span>` : ""}${w.kind === "preset" ? ` <span class="muted">(${t("ai_ww_preset")})</span>` : ""}</span></label>
          ${w.state === "training" && w.step ? `<div class="muted">${esc(w.step)}${w.eta ? " / " + t("ai_eta") + " " + esc(w.eta) : ""}</div>` : ""}
          ${w.error ? `<div class="err">${esc(w.error)}</div>` : ""}</td>
        <td>${chip(w)}</td>
        <td>${w.kind === "builtin" ? "" : `<details class="aiwwops"><summary>${t("ai_ww_ops")}</summary>
          ${["training", "scheduled"].includes(w.state) ? `<button data-wwcancel>${t("ai_ww_cancel")}</button>` : `<button data-wwtrain="${esc(w.id)}" ${busy ? "disabled" : ""}>${t(w.state === "ready" ? "ai_ww_retrain" : "ai_ww_train")}</button>`}
          <button data-wwrec="${esc(w.id)}">${t("ai_ww_rec_pi")} (${w.user_samples}/30)</button>
          ${aiSecure() ? `<button data-wwrecb="${esc(w.id)}">${t("ai_ww_rec_br")}</button>` : ""}
          <button data-wwname="${esc(w.id)}" data-cur="${esc(w.name)}">${t("ai_ww_rename")}</button>
          <button data-wwimp="${esc(w.id)}">${t("ai_ww_import")}</button>
          <button data-wwdel="${esc(w.id)}" data-preset="${w.kind === "preset" ? 1 : ""}">${t(w.kind === "preset" ? "ai_ww_del_model" : "ai_ww_del")}</button>
        </details>`}</td></tr>`; }).join("")}</table>
    <input type="file" accept=".npz" class="hidden" data-wwfile>
    <p class="muted">${t("ai_ww_note")}</p>
    <h4 style="margin:12px 0 4px">${t("ai_ww_add")}</h4>
    <label>${t("ai_ww_phrase")}<input data-wwphrase placeholder="${t("ai_ww_phrase_ph")}"></label>
    <label>${t("ai_ww_label")}<input data-wwlabel placeholder="${t("ai_ww_label_ph")}"></label>
    <p class="muted">${t("ai_ww_free_d")}</p>
    <button data-wwadd>＋ ${t("ai_ww_add_btn")}</button>`;
  const reload = () => aiLoad(card, m);
  const run = async (body, btn) => {
    if (btn) btn.disabled = true;
    try { return await post("/api/assistant/ww", body); } catch (e) { toast(e.message); } finally { reload(); }
  };
  box.querySelectorAll('input[name="aiww"]').forEach(r => r.onchange = async () => {
    await run({action: "select", id: r.value}); m.settings.wakeword = r.value; toast(t("ai_ww_selected"));
  });
  box.querySelectorAll("[data-wwname]").forEach(b => b.onclick = () => {
    const n = prompt(t("ai_ww_rename_q"), b.dataset.cur); if (n != null) run({action: "rename", id: b.dataset.wwname, name: n}, b);
  });
  box.querySelectorAll("[data-wwdel]").forEach(b => b.onclick = () => {
    if (confirm(t(b.dataset.preset ? "ai_ww_del_model_q" : "ai_ww_del_q"))) run({action: "remove", id: b.dataset.wwdel}, b);
  });
  box.querySelectorAll("[data-wwcancel]").forEach(b => b.onclick = () => { if (confirm(t("ai_tr_cancel_q"))) run({action: "cancel"}, b); });
  box.querySelectorAll("[data-wwtrain]").forEach(b => b.onclick = () => aiTrainDialog(b.dataset.wwtrain, st, run));
  box.querySelectorAll("[data-wwrec]").forEach(b => b.onclick = async () => {
    if (!confirm(t("ai_ww_rec_pi_q"))) return;
    b.disabled = true; b.textContent = t("ai_ww_rec_now");
    try { await post("/api/assistant/ww", {action: "record", id: b.dataset.wwrec}); toast(t("ai_ww_rec_ok")); } catch (e) { toast(e.message); }
    reload();
  });
  box.querySelectorAll("[data-wwrecb]").forEach(b => b.onclick = async () => {
    b.disabled = true; b.textContent = t("ai_ww_rec_now");
    try {
      const blob = await aiRecord(2200);
      await fetch(`/api/assistant/sample?id=${encodeURIComponent(b.dataset.wwrecb)}`, {method: "POST", credentials: "same-origin",
        headers: {"X-MFS": "1", "Content-Type": blob.type || "audio/webm"}, body: blob}).then(r => r.ok ? r.json() : r.json().then(j => { throw new Error(j.error); }));
      toast(t("ai_ww_rec_ok"));
    } catch (e) { toast(e.message); }
    reload();
  });
  const fi = box.querySelector("[data-wwfile]");
  let impId = "";
  box.querySelectorAll("[data-wwimp]").forEach(b => b.onclick = () => { impId = b.dataset.wwimp; fi.click(); });
  fi.onchange = async () => {
    const f = fi.files[0]; if (!f) return;
    try { await api(`/api/assistant/import?id=${encodeURIComponent(impId)}`, {method: "POST", raw: true, body: f}); toast(t("ai_ww_imported")); }
    catch (e) { toast(e.message); }
    fi.value = ""; reload();
  };
  box.querySelector("[data-wwadd]").onclick = async () => {
    const phrase = box.querySelector("[data-wwphrase]").value.trim(), name = box.querySelector("[data-wwlabel]").value.trim();
    if (!phrase) { toast(t("ai_ww_phrase_need")); return; }
    await run({action: "add", phrase, name});
  };
}

// 学習を始める前の強い警告(時間・容量・負荷)。今すぐ / 夜 1 時から
function aiTrainDialog(id, st, run) {
  const pi5 = /Pi 5/.test((STATUS && STATUS.system && STATUS.system.model) || "");
  const d = document.createElement("div");
  d.className = "modal";
  d.innerHTML = `<div class="panel aiwarn">
    <h3>⚠ ${t("ai_tr_title")}</h3>
    <ul>
      <li><b>${t("ai_tr_time")}</b>: ${t(pi5 ? "ai_tr_time5" : "ai_tr_time4")}</li>
      <li><b>${t("ai_tr_disk")}</b>: ${t("ai_tr_disk_d")} <code>${esc(st.data_dir)}</code>${st.data_on_sd ? `<br><span class="err">${t("ai_tr_sd")}</span>` : ""}</li>
      <li><b>${t("ai_tr_cpu")}</b>: ${t("ai_tr_cpu_d")}</li>
      <li><b>${t("ai_tr_bg")}</b>: ${t("ai_tr_bg_d")}</li>
      <li><b>${t("ai_tr_net")}</b>: ${t("ai_tr_net_d")}</li>
    </ul>
    <div class="row"><button class="primary" data-go="now">${t("ai_tr_now_btn")}</button><button data-go="night">${t("ai_tr_night_btn")}</button>
      <span style="flex:1"></span><button data-go="">${t("cancel")}</button></div></div>`;
  document.body.appendChild(d);
  d.querySelectorAll("[data-go]").forEach(b => b.onclick = async () => {
    d.remove();
    if (b.dataset.go) { await run({action: "start", id, when: b.dataset.go}); refreshActivity(); }
  });
}

// ブラウザで録音(Tunnel = https で開いたときだけ)
async function aiRecord(ms, onStop) {
  const stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true}});
  const rec = new MediaRecorder(stream);
  const chunks = [];
  rec.ondataavailable = e => e.data.size && chunks.push(e.data);
  const done = new Promise(res => rec.onstop = () => { stream.getTracks().forEach(x => x.stop()); res(new Blob(chunks, {type: rec.mimeType})); });
  rec.start();
  if (onStop) onStop(() => rec.state !== "inactive" && rec.stop());
  setTimeout(() => rec.state !== "inactive" && rec.stop(), ms);
  return done;
}

async function aiLoad(card, m) {
  let st;
  try { st = await api("/api/assistant"); } catch (e) { return; }
  aiWwDraw(card, m, st);
  // 機器の一覧を入れ直す(選んでいたものはそのまま)
  ["mic", "speaker"].forEach(k => {
    const sel = card.querySelector(`[data-aidev="${k}"]`); if (!sel) return;
    const list = (st.devices || {})[k === "mic" ? "mics" : "speakers"] || [];
    const val = sel.value;
    const ids = new Set(list.map(d => d.id));
    sel.innerHTML = `<option value="">${t("ai_dev_default")}</option>` + (val && !ids.has(val) ? `<option value="${esc(val)}">${esc(val)} (${t("ai_dev_gone")})</option>` : "")
      + list.map(d => `<option value="${esc(d.id)}">${esc(d.name)}</option>`).join("");
    sel.value = val;
  });
  return st;
}

function bindAi(card, m) {
  card.querySelectorAll("[data-aisec]").forEach(d => d.addEventListener("toggle", () => {
    d.open ? AI_OPEN.add(d.dataset.aisec) : AI_OPEN.delete(d.dataset.aisec);
    if (d.open && ["ww", "dev"].includes(d.dataset.aisec)) aiLoad(card, m);
    if (d.open && d.dataset.aisec === "bt") gameBt(card);
  }));
  if (AI_OPEN.has("ww") || AI_OPEN.has("dev")) aiLoad(card, m);
  if (AI_OPEN.has("bt") && card.querySelector("[data-gbtbody]")) gameBt(card);
  const act = (name, fn) => { const b = card.querySelector(`[data-act="${name}"]`); if (b) b.onclick = fn; };
  act("ai-keys", async () => {
    const out = card.querySelector("[data-aikeys]"); out.textContent = "…";
    const body = {}; card.querySelectorAll('[data-k$="_key"]').forEach(i => body[i.dataset.k] = i.value);
    try {
      const r = await post("/api/assistant/keys", body);
      const lab = x => ({ok: "✅ " + t("ai_key_ok"), bad: "❌ " + t("ai_key_bad"), none: "— " + t("ai_key_none"), net: "⚠ " + t("ai_key_net")}[x] || "⚠ " + x);
      out.textContent = `Groq: ${lab(r.groq)} / Gemini: ${lab(r.gemini)}`;
    } catch (e) { out.textContent = e.message; }
  });
  act("ai-test-mic", async e => {
    const out = card.querySelector("[data-aimic]"), b = e.target; b.disabled = true; out.textContent = t("ai_test_mic_now");
    try {
      const r = await post("/api/assistant/test", {kind: "mic", dev: card.querySelector('[data-aidev="mic"]').value});
      const pct = Math.round(r.peak * 100);
      out.textContent = `${t("ai_test_mic_lv")}: ${pct}% — ${t(pct < 3 ? "ai_test_mic_none" : pct < 15 ? "ai_test_mic_low" : "ai_test_mic_ok")}`;
    } catch (x) { out.textContent = x.message; }
    b.disabled = false;
  });
  act("ai-test-spk", async e => {
    e.target.disabled = true;
    try { await post("/api/assistant/test", {kind: "speaker", dev: card.querySelector('[data-aidev="speaker"]').value}); } catch (x) { toast(x.message); }
    e.target.disabled = false;
  });
  act("ai-dev-reload", () => aiLoad(card, m));
  act("ai-save", async () => { try { const r = await post("/api/assistant/save"); toast(t("ai_saved_to") + "\n" + r.path); } catch (e) { toast(e.message); } });
  act("ai-clear", async () => { if (!confirm(t("ai_clear_q"))) return; await post("/api/assistant/clear"); card.querySelector("[data-aiconv]").innerHTML = aiTurns({turns: []}); });
  act("ai-talk", e => aiTalk(card, e.target));
  // 状態と会話だけ、こまめに描き直す(カード全体は描き直さない)
  clearInterval(AI_TIMER);
  if (m.enabled && (m.ai || {}).installed) AI_TIMER = setInterval(async () => {
    if (!document.body.contains(card)) { clearInterval(AI_TIMER); return; }
    try {
      const st = await api("/api/assistant?lite=1");
      const top = card.querySelector("[data-aitop] .chip"); if (top) top.outerHTML = aiStateChip(st);
      const conv = card.querySelector("[data-aiconv]");
      const html = aiTurns(st); if (conv && conv._h !== html) { conv.innerHTML = html; conv._h = html; conv.scrollTop = conv.scrollHeight; }
    } catch (e) { /* 次で */ }
  }, 4000);
}

// 「話す」:押して話し、もう一度押すと送る(最長 15 秒)
async function aiTalk(card, btn) {
  if (btn._stop) { btn._stop(); return; }
  let blob;
  try {
    btn.textContent = "⏹ " + t("ai_talk_stop"); btn.classList.add("warn");
    blob = await aiRecord(15000, stop => btn._stop = stop);
  } catch (e) { toast(t("ai_mic_denied") + "\n" + e.message); btn._stop = null; btn.textContent = "🎙 " + t("ai_talk"); btn.classList.remove("warn"); return; }
  btn._stop = null; btn.classList.remove("warn"); btn.textContent = "… " + t("ai_st_think"); btn.disabled = true;
  try {
    const r = await fetch("/api/assistant/talk", {method: "POST", credentials: "same-origin", headers: {"X-MFS": "1", "Content-Type": blob.type || "audio/webm"}, body: blob});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.statusText);
    const conv = card.querySelector("[data-aiconv]");
    if (j.heard && conv) { conv.innerHTML += aiTurns({turns: [j]}); conv.scrollTop = conv.scrollHeight; }
    for (const n of j.audio || []) {
      await new Promise(res => { const a = new Audio("/api/assistant/audio/" + n); a.onended = a.onerror = res; a.play().catch(res); });
    }
  } catch (e) { toast(e.message); }
  btn.disabled = false; btn.textContent = "🎙 " + t("ai_talk");
}

// ------------------------------------------------------------ 実行中の作業(画面上部の帯)
let ACT_TIMER = null;
async function refreshActivity() {
  const bar = document.getElementById("activity");
  if (!bar) return;
  let list = [];
  try { list = await api("/api/activity"); } catch (e) { return; }
  if (!list.length) { bar.classList.add("hidden"); bar.innerHTML = ""; return; }
  bar.classList.remove("hidden");
  bar.innerHTML = `<b>⏳ ${t("act_title")}</b>` + list.map(j => j.id === "ww-train"
    ? `<span class="actitem">🧠 ${t("ai_tr_now").replace("%s", esc(j.label))} ${j.scheduled ? t("ai_tr_sched") : `${j.percent || 0}%${j.eta ? " / " + t("ai_eta") + " " + esc(j.eta) : ""}`}
        <button data-actcancel>${t("ai_ww_cancel")}</button></span>`
    : `<span class="actitem"><a href="#" data-actjob="${esc(j.id)}">${esc(j.title || j.name)}</a></span>`).join("");
  bar.querySelectorAll("[data-actjob]").forEach(a => a.onclick = e => { e.preventDefault(); showJob(a.dataset.actjob); });
  const c = bar.querySelector("[data-actcancel]");
  if (c) c.onclick = async () => { if (confirm(t("ai_tr_cancel_q"))) { await post("/api/assistant/ww", {action: "cancel"}).catch(e => toast(e.message)); refreshActivity(); } };
}
function startActivity() { clearInterval(ACT_TIMER); refreshActivity(); ACT_TIMER = setInterval(refreshActivity, 10000); }
