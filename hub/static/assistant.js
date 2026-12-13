"use strict";
// ------------------------------------------------------------ AI アシスタント(オマケ機能)
// 会話はメモリーの中だけ(Pi を再起動すると消えます)。残すのは「文字で保存」を押したときだけ。
const AI_OPEN = new Set();
const AI_VOICES_JA = [["ja-JP-NanamiNeural", "Nanami(女性)"], ["ja-JP-KeitaNeural", "Keita(男性)"]];
const AI_VOICES_EN = [["en-US-JennyNeural", "Jenny (US)"], ["en-US-AriaNeural", "Aria (US)"], ["en-US-GuyNeural", "Guy (US)"],
  ["en-US-AvaMultilingualNeural", "Ava (US)"], ["en-US-AndrewMultilingualNeural", "Andrew (US)"], ["en-GB-SoniaNeural", "Sonia (UK)"], ["en-GB-RyanNeural", "Ryan (UK)"]];
const AI_LIMITS = {stt: 2000, llm: 1000};  // Groq の無料枠の目安(1 日あたり。変わることがあります)
const AI_DEF = {groq_model: "openai/gpt-oss-120b", gemini_model: "gemini-flash-latest", stt_model: "whisper-large-v3-turbo"};
let AI_MODELS = null;   // 各社から取ったモデルの一覧
const AI_TALK = {state: "idle", stop: null, left: 0, audio: null, timer: null};
const AI_LIVE = {on: false, ws: null, rec: null, stream: null, ctx: null, state: "", msg: ""};
let AI_TIMER = null;

function aiSecure() { return location.protocol === "https:" && !!(navigator.mediaDevices && window.MediaRecorder); }

function aiStateChip(st) {
  if (!st.active) return `<span class="chip ng">${t("ai_st_stopped")}</span>`;
  const map = {idle: ["ok", "ai_st_idle"], listening: ["warn", "ai_st_listen"], thinking: ["warn", "ai_st_think"],
    speaking: ["warn", "ai_st_speak"], error: ["ng", "ai_st_error"]};
  const [c, k0] = map[st.state] || ["", "ai_st_start"];
  const k = st.state === "listening" && st.follow ? "ai_st_follow" : k0;
  return `<span class="chip ${c}">${t(k)}</span>`;
}

function aiTurns(st) {
  const turns = st.turns || [];
  if (!turns.length) return `<p class="muted">${t("ai_conv_empty")}</p>`;
  return turns.map(x => `<div class="aiturn">
      ${x.heard ? `<div class="ai-u">🗣 ${esc(x.heard)}</div>` : ""}
      ${x.reply ? `<div class="ai-a">🤖 ${esc(x.reply)}</div>` : ""}
      ${x.screen ? `<div class="ai-s">${esc(x.screen).replace(/(https?:\/\/[^\s<)]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>')}</div>` : ""}
      ${x.mail ? `<div class="ai-m">📧 ${t("ai_mail_sent")}(${t("ai_mail_subject")}: ${esc(x.mail)})</div>` : ""}
      ${x.error ? `<div class="err">${esc(x.error)}</div>` : ""}</div>`).join("");
}

// モデルの選択(自由入力ではなく、使えるものから選ぶ)
function aiModelSel(k, kind, cur) {
  const list = AI_MODELS ? AI_MODELS.models[kind] : [];
  const rec = AI_DEF[k], fromApi = AI_MODELS && AI_MODELS.source[kind === "gemini" ? "gemini" : "groq"] === "api";
  const ids = [...new Set([rec, ...list])];
  const lab = id => id + (id === rec ? ` (${t("ai_recommended")})` : "") + (AI_MODELS && AI_MODELS.search.includes(id) ? ` — ${t("ai_with_search")}` : "");
  let h = ids.map(id => `<option value="${esc(id)}" ${id === cur ? "selected" : ""}>${esc(lab(id))}</option>`).join("");
  if (cur && !ids.includes(cur)) h = `<option value="${esc(cur)}" selected>⚠ ${esc(cur)} (${t(fromApi ? "ai_model_gone" : "ai_model_unknown")})</option>` + h;
  return `<select data-k="${k}" data-aimodel="${kind}">${h}</select>`;
}
async function aiLoadModels(card, m) {
  const out = card && card.querySelector("[data-aimodels]");
  if (out) out.textContent = "…";
  const body = {}; if (card) card.querySelectorAll('[data-k$="_key"]').forEach(i => body[i.dataset.k] = i.value);
  try { AI_MODELS = await post("/api/assistant/models", body); } catch (e) { if (out) out.textContent = e.message; return; }
  if (!card) return;
  card.querySelectorAll("[data-aimodel]").forEach(sel => {
    const cur = sel.value, tmp = document.createElement("div");
    tmp.innerHTML = aiModelSel(sel.dataset.k, sel.dataset.aimodel, cur);
    sel.innerHTML = tmp.firstElementChild.innerHTML; sel.value = cur;
  });
  if (out) out.textContent = t(AI_MODELS.source.groq === "api" ? "ai_models_api" : "ai_models_fb");
}

function aiBody(m) {
  const S = m.settings || {}, st = m.ai || {};
  const v = (k, d) => S[k] != null && S[k] !== "" && !(k === "groq_model" && /^groq\/compound/.test(S[k])) ? S[k] : d;   // 終わったモデルはおすすめに置き換える
  const opt = (k, list, d) => list.map(([val, lab]) => `<option value="${esc(val)}" ${String(v(k, d)) === String(val) ? "selected" : ""}>${esc(lab)}</option>`).join("");
  const sec = (id, title, body, open) => `<details data-aisec="${id}" ${AI_OPEN.has(id) || open ? "open" : ""}><summary>${title}</summary>${body}</details>`;
  const u = st.usage || {};
  const meter = (k, label) => {
    const n = u[k] || 0, lim = AI_LIMITS[k];
    return `<div class="aimeter"><span>${label}</span><b>${n}${lim ? ` / ${lim}` : ""}</b>${lim ? `<div class="bar-meter"><i style="width:${Math.min(100, n / lim * 100)}%"></i></div>` : ""}</div>`;
  };
  let h = "";
  const ready = m.enabled && st.installed;
  if (!ready) h += `<p class="muted">${t("ai_intro")}</p>`;
  else {
    const tr = st.training;
    h += `<div class="row" data-aitop>${aiStateChip(st)}<span class="muted">${t("ai_ww")}: <b>${esc(st.wakeword_label || "—")}</b></span></div>
      ${st.error ? `<p class="err">${esc(st.error)}</p>` : ""}
      ${!st.keys.groq ? `<p class="err">${t("ai_need_key")}</p>` : ""}
      ${tr ? `<p class="muted">🧠 ${t("ai_tr_now").replace("%s", esc(tr.name))} ${tr.running ? `${tr.percent || 0}%${tr.eta ? " / " + t("ai_eta") + " " + esc(tr.eta) : ""}` : t("ai_tr_sched")}</p>` : ""}`;
  }
  // ブラウザで話す(ON にする前や http で開いているときも、押せない表示で理由を出す)
  const why = !ready ? t("ai_talk_need_on") : !aiSecure() ? t("ai_talk_https") : "";
  h += `<div class="aitalk"><button class="primary" data-act="ai-talk" ${why ? "disabled data-why=1" : ""}>${aiTalkLabel()}</button>
      <label class="row ailive"><input type="checkbox" data-ailive ${AI_LIVE.on ? "checked" : ""} ${why ? "disabled" : ""} style="width:auto;flex:none;min-width:0"> ${t("ai_live")}</label>
      <span data-ailivest class="muted">${aiLiveText()}</span></div>
    <p class="muted">${why || t("ai_talk_d")}</p>
    ${why ? "" : `<details class="howto"><summary>${t("ai_live_what")}</summary><div>${t("ai_live_d")}</div></details>`}`;
  if (ready) {
    h += `<div data-aiconv class="aiconv">${aiTurns(st)}</div>
      <div class="row"><button data-act="ai-save">${t("ai_save_text")}</button><button data-act="ai-clear">${t("ai_clear")}</button></div>
      <p class="muted">${t("ai_conv_note")}</p>
      <div class="aimeters">${meter("stt", t("ai_u_stt"))}${meter("llm", t("ai_u_llm"))}${meter("tts", t("ai_u_tts"))}</div>
      <p class="muted">${t("ai_u_note")}</p>`;
    if (st.data_on_sd) h += `<p class="muted">⚠ ${t("ai_sd_warn")}</p>`;
  }
  // 設定(保存ボタンでまとめて保存)
  h += sec("set", t("settings"), `
    <label>${t("ai_lang")}<select data-k="lang">${opt("lang", [["ja", t("ai_lang_ja")], ["en", t("ai_lang_en")]], "ja")}</select></label>
    <p class="muted">${t("ai_lang_d")}</p>
    <label>${t("ai_llm")}<select data-k="llm">${opt("llm", [["groq", t("ai_llm_groq")], ["gemini", t("ai_llm_gemini")]], "groq")}</select></label>
    <label>${t("ai_lang_llm")}<select data-k="lang_llm">${opt("lang_llm", [["same", t("ai_lang_same")], ["gemini", "Gemini"], ["groq", "Groq"]], "same")}</select></label>
    <p class="muted">${t("ai_lang_llm_d")}</p>
    <label>Groq API ${t("ai_key")}<input data-k="groq_key" type="password" autocomplete="off" value="${esc(S.groq_key)}"></label>
    <details class="howto"><summary>${t("ai_key_groq_how")}</summary><div>${t("ai_key_groq_steps")}</div></details>
    <label>Gemini API ${t("ai_key")} (${t("ai_optional")})<input data-k="gemini_key" type="password" autocomplete="off" value="${esc(S.gemini_key)}"></label>
    <details class="howto"><summary>${t("ai_key_gemini_how")}</summary><div>${t("ai_key_gemini_steps")}</div></details>
    <div class="row"><button data-act="ai-keys">${t("ai_key_check")}</button><span data-aikeys class="muted"></span></div>
    <label>${t("ai_web_reply")}<select data-k="web_reply">${opt("web_reply", [["browser", t("ai_wr_browser")], ["pi", t("ai_wr_pi")], ["both", t("ai_wr_both")]], "browser")}</select></label>
    <label>${t("ai_voice_ja")}<select data-k="voice_ja">${opt("voice_ja", AI_VOICES_JA, "ja-JP-NanamiNeural")}</select></label>
    <label>${t("ai_voice_en")}<select data-k="voice_en">${opt("voice_en", AI_VOICES_EN, "en-US-JennyNeural")}</select></label>
    <label>${t("ai_follow")}<select data-k="follow_sec">${[0, 5, 8, 15, 30].map(n => `<option value="${n}" ${+v("follow_sec", 8) === n ? "selected" : ""}>${n ? t("ai_follow_n").replace("{n}", n) : t("ai_follow_off")}</option>`).join("")}</select></label>
    <p class="muted">${t("ai_follow_d")}</p>
    <details><summary>${t("ai_adv")}</summary>
      <label>${t("ai_groq_model")}${aiModelSel("groq_model", "groq_chat", v("groq_model", AI_DEF.groq_model))}</label>
      <label>${t("ai_gemini_model")}${aiModelSel("gemini_model", "gemini", v("gemini_model", AI_DEF.gemini_model))}</label>
      <label>${t("ai_stt_model")}${aiModelSel("stt_model", "groq_stt", v("stt_model", AI_DEF.stt_model))}</label>
      <div class="row"><button data-act="ai-models">${t("ai_models_reload")}</button><span data-aimodels class="muted">${t(AI_MODELS ? (AI_MODELS.source.groq === "api" ? "ai_models_api" : "ai_models_fb") : "ai_models_fb")}</span></div>
      <label>${t("ai_threshold")}<input data-k="threshold" type="number" min="0.2" max="0.95" step="0.05" value="${esc(v("threshold", 0.6))}"></label>
      <p class="muted">${t("ai_threshold_d")}</p>
      <label class="chk"><input type="checkbox" data-k="duck_radio" ${S.duck_radio === false ? "" : "checked"}><span>${t("ai_duck")}</span></label>
    </details>
    <p class="muted">${t("ai_free_note")}</p>
    <button data-act="save">${t("save")}</button>`);
  // メールで送る(送信用のメール = SMTP)
  const mp = v("mail_preset", "gmail");
  h += sec("mail", `📧 ${t("ai_mail")}${st.mail ? ` <span class="chip ok">${t("ai_mail_on")}</span>` : ""}`, `
    <p class="muted">${t("ai_mail_d")}</p>
    <label>${t("ai_mail_preset")}<select data-k="mail_preset" data-mailpreset>${opt("mail_preset", [["gmail", "Gmail"], ["yahoo", "Yahoo!メール"], ["other", t("ai_mail_other")]], "gmail")}</select></label>
    <div data-mailhow="gmail" class="${mp === "gmail" ? "" : "hidden"}"><details class="howto"><summary>${t("ai_mail_gmail_how")}</summary><div>${t("ai_mail_gmail_steps")}</div></details></div>
    <div data-mailhow="yahoo" class="${mp === "yahoo" ? "" : "hidden"}"><details class="howto"><summary>${t("ai_mail_yahoo_how")}</summary><div>${t("ai_mail_yahoo_steps")}</div></details></div>
    <div class="mcgrid">
      <label>${t("ai_mail_host")}<input data-k="smtp_host" value="${esc(S.smtp_host || "")}" placeholder="${mp === "yahoo" ? "smtp.mail.yahoo.co.jp" : mp === "gmail" ? "smtp.gmail.com" : "smtp.example.com"}"></label>
      <label>${t("ai_mail_port")}<input data-k="smtp_port" inputmode="numeric" value="${esc(S.smtp_port || "")}" placeholder="${mp === "yahoo" ? "465" : "587"}"></label>
    </div>
    <p class="muted">${t("ai_mail_host_d")}</p>
    <label>${t("ai_mail_user")}<input data-k="mail_user" type="email" autocomplete="off" value="${esc(S.mail_user || "")}" placeholder="you@gmail.com"></label>
    <label>${t("ai_mail_pass")}<input data-k="mail_pass" type="password" autocomplete="new-password" value="${esc(S.mail_pass || "")}"></label>
    <label>${t("ai_mail_to")}<input data-k="mail_to" type="email" autocomplete="off" value="${esc(S.mail_to || "")}" placeholder="${t("ai_mail_to_ph")}"></label>
    <p class="muted">${t("ai_mail_to_d")}</p>
    ${st.sender ? `<p class="muted">${t("ai_mail_sender")}: <b>${esc(st.sender)}</b></p>` : ""}
    <div class="row"><button data-act="ai-mailtest">${t("ai_mail_test")}</button><span data-aimail class="muted"></span></div>
    <p class="muted">${t("ai_mail_behavior")}</p>
    <button data-act="save">${t("save")}</button>`);
  // マイク・スピーカー(このカードだけの設定)
  const cur = (k, list) => { const x = S[k] || ""; return x && !list.some(d => d.id === x) ? [{id: x, name: x}].concat(list) : list; };
  const devSel = (k, list) => `<select data-k="${k}" data-aidev="${k}"><option value="">${t("ai_dev_default")}</option>
      ${cur(k, list).map(d => `<option value="${esc(d.id)}" ${S[k] === d.id ? "selected" : ""}>${esc(d.name)}</option>`).join("")}</select>`;
  h += sec("dev", t("ai_devices"), `
    <p class="muted">${t("ai_devices_d")}</p><p class="muted">${t("ai_devices_browser")}</p>
    <label>${t("ai_mic")}${devSel("mic", [])}</label>
    <div class="row"><button data-act="ai-test-mic">${t("ai_test_mic")}</button><span data-aimic class="muted"></span></div>
    <label>${t("ai_speaker")}${devSel("speaker", [])}</label>
    <label>${t("vol_dev")} <span data-volpct></span><input type="range" min="5" max="100" step="5" data-vol disabled></label>
    <p class="muted" data-volnote></p>
    <div class="row"><button data-act="ai-test-spk">${t("ai_test_spk")}</button><button data-act="ai-dev-reload">${t("ai_dev_reload")}</button></div>
    <p class="muted">${t("ai_devices_usb")}</p>
    <button data-act="save">${t("save")}</button>`);
  if (ready) h += sec("ww", t("ai_ww_title"), `<div data-aiww class="muted">…</div>`);
  h += sec("bt", t("ai_bt"), ready ? `<div data-gbtbody class="muted">…</div>` : `<p class="muted">${t("ai_bt_need_on")}</p><p class="muted">${t("ai_bt_shared")}</p>`);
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
  volBind(card, () => card.querySelector('[data-aidev="speaker"]').value || "default");
  return st;
}

// 出力先の機器の音量(USB スピーカー・3.5mm。HDMI はテレビ側で)
async function volBind(card, devOf) {
  const r = card.querySelector("[data-vol]"), pct = card.querySelector("[data-volpct]"), note = card.querySelector("[data-volnote]");
  if (!r) return;
  const show = v => { r.disabled = !v.ok; pct.textContent = v.ok ? `${v.pct}%` : ""; if (v.ok) r.value = v.pct;
    note.textContent = v.ok ? "" : t(v.reason === "hdmi" ? "vol_hdmi" : "vol_none"); };
  try { show(await post("/api/audio/volume", {dev: devOf()})); } catch (e) { show({ok: false}); }
  r.oninput = () => { pct.textContent = `${r.value}%`; };
  r.onchange = async () => { try { show(await post("/api/audio/volume", {dev: devOf(), pct: +r.value})); } catch (e) { toast(e.message); } };
  const sel = card.querySelector('[data-aidev="speaker"], [data-k="device"]');
  if (sel && !sel.dataset.volb) { sel.dataset.volb = "1"; sel.addEventListener("change", () => volBind(card, devOf)); }
}
window.volBind = volBind;

function bindAi(card, m) {
  card.querySelectorAll("[data-aisec]").forEach(d => d.addEventListener("toggle", () => {
    d.open ? AI_OPEN.add(d.dataset.aisec) : AI_OPEN.delete(d.dataset.aisec);
    if (d.open && ["ww", "dev"].includes(d.dataset.aisec)) aiLoad(card, m);
    if (d.open && d.dataset.aisec === "bt" && card.querySelector("[data-gbtbody]")) gameBt(card, "headset", () => aiLoad(card, m));
    if (d.open && d.dataset.aisec === "set") aiLoadModels(card, m);
  }));
  if (AI_OPEN.has("ww") || AI_OPEN.has("dev")) aiLoad(card, m);
  if (AI_OPEN.has("bt") && card.querySelector("[data-gbtbody]")) gameBt(card, "headset", () => aiLoad(card, m));
  if (AI_OPEN.has("set")) aiLoadModels(card, m);

  const act = (name, fn) => { const b = card.querySelector(`[data-act="${name}"]`); if (b) b.onclick = fn; };
  act("ai-keys", async () => {
    const out = card.querySelector("[data-aikeys]"); out.textContent = "…";
    const body = {}; card.querySelectorAll('[data-k$="_key"]').forEach(i => body[i.dataset.k] = i.value);
    try {
      const r = await post("/api/assistant/keys", body);
      const lab = x => ({ok: "✅ " + t("ai_key_ok"), bad: "❌ " + t("ai_key_bad"), none: "— " + t("ai_key_none"), net: "⚠ " + t("ai_key_net")}[x] || "⚠ " + x);
      out.textContent = `Groq: ${lab(r.groq)} / Gemini: ${lab(r.gemini)}` + ((r.bad_models || []).length ? `\n⚠ ${t("ai_model_bad")}: ${r.bad_models.join(", ")}` : "");
      out.style.whiteSpace = "pre-wrap";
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
  act("ai-models", () => aiLoadModels(card, m));
  const live = card.querySelector("[data-ailive]");
  if (live) live.onchange = () => live.checked ? aiLiveStart() : aiLiveStop();
  act("ai-talk", () => aiTalk());
  const mpSel = card.querySelector("[data-mailpreset]");
  if (mpSel) mpSel.addEventListener("change", () => {
    card.querySelectorAll("[data-mailhow]").forEach(x => x.classList.toggle("hidden", x.dataset.mailhow !== mpSel.value));
    const h = card.querySelector('[data-k="smtp_host"]'), p = card.querySelector('[data-k="smtp_port"]');
    h.placeholder = {gmail: "smtp.gmail.com", yahoo: "smtp.mail.yahoo.co.jp"}[mpSel.value] || "smtp.example.com";
    p.placeholder = mpSel.value === "yahoo" ? "465" : "587";
    if (mpSel.value !== "other") { h.value = ""; p.value = ""; }   // 空欄 = 選んだメールの決まりの値
  });
  act("ai-mailtest", async e => {
    const out = card.querySelector("[data-aimail]"), b = e.target;
    b.disabled = true; out.className = "muted"; out.textContent = "…";
    const body = {}; card.querySelectorAll('[data-k^="mail_"],[data-k^="smtp_"]').forEach(i => body[i.dataset.k] = i.value);
    try { const r = await post("/api/assistant/mailtest", body); out.className = "ok"; out.textContent = "✓ " + t("ai_mail_test_ok").replace("%s", r.to); }
    catch (x) { out.className = "err"; out.textContent = x.message; }
    b.disabled = false;
  });
  aiTalkUi();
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

// 「ブラウザで話す」:1 回押して話し始め、もう 1 回押すと送る(最長 15 秒で自動で送る)
function aiTalkLabel() {
  switch (AI_TALK.state) {
    case "rec": return `📤 ${t("ai_talk_send")} (${AI_TALK.left}${t("ip_sec")})`;
    case "think": return `… ${t("ai_st_think")}`;
    case "play": return `🔊 ${t("ai_talk_playing")}`;
    default: return `🎙 ${t("ai_talk")}`;
  }
}
function aiTalkUi() {
  const b = document.querySelector('[data-act="ai-talk"]');
  if (!b) return;
  b.textContent = aiTalkLabel();
  b.classList.toggle("recording", AI_TALK.state === "rec");
  if (!b.dataset.why) b.disabled = AI_TALK.state === "think" || (AI_LIVE.on && AI_TALK.state === "idle");
}
async function aiTalk() {
  if (AI_TALK.state === "rec") { AI_TALK.stop && AI_TALK.stop(); return; }
  if (AI_TALK.state === "play") { if (AI_TALK.audio) { AI_TALK.audio.pause(); AI_TALK.audio.onended && AI_TALK.audio.onended(); } AI_TALK.skip = true; return; }
  if (AI_TALK.state !== "idle") return;
  let blob;
  try {
    AI_TALK.state = "rec"; AI_TALK.left = 15; aiTalkUi();
    AI_TALK.timer = setInterval(() => { AI_TALK.left = Math.max(0, AI_TALK.left - 1); aiTalkUi(); }, 1000);
    blob = await aiRecord(15000, stop => AI_TALK.stop = stop);
  } catch (e) {
    toast(t("ai_mic_denied") + "\n" + e.message);
    clearInterval(AI_TALK.timer); AI_TALK.state = "idle"; AI_TALK.stop = null; aiTalkUi(); return;
  }
  clearInterval(AI_TALK.timer); AI_TALK.stop = null; AI_TALK.state = "think"; aiTalkUi();
  try {
    const r = await fetch("/api/assistant/talk", {method: "POST", credentials: "same-origin", headers: {"X-MFS": "1", "Content-Type": blob.type || "audio/webm"}, body: blob});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.statusText);
    await aiShowAndPlay(j);
  } catch (e) { toast(e.message); }
  AI_TALK.state = "idle"; aiTalkUi();
}
// 答えを会話に足して、ブラウザで鳴らす(鳴らす設定のときだけ)
async function aiShowAndPlay(j) {
  const conv = document.querySelector("[data-aiconv]");
  if (j.heard && conv) { conv.innerHTML += aiTurns({turns: [j]}); conv._h = null; conv.scrollTop = conv.scrollHeight; }
  if (j.heard && !j.audio.length && j.pi && !AI_LIVE.on) toast(t("ai_wr_pi_note"));
  AI_TALK.skip = false;
  if ((j.audio || []).length) { AI_TALK.state = "play"; aiTalkUi(); }
  for (const n of j.audio || []) {
    if (AI_TALK.skip) break;
    await new Promise(res => { const a = new Audio("/api/assistant/audio/" + n); AI_TALK.audio = a; a.onended = a.onerror = res; a.play().catch(res); });
  }
  AI_TALK.audio = null;
  if (AI_TALK.state === "play") AI_TALK.state = "idle";
  aiTalkUi();
}

// ------------------------------------------------------------ ブラウザで聞き取りを続ける
// 画面を開いている間だけ、マイクの音を Pi に送り続ける。呼びかけ言葉は Pi の中で聞き取る(AI の無料枠は使わない)
function aiLiveText() {
  if (!AI_LIVE.on) return "";
  return {connecting: t("ai_live_conn"), ready: t("ai_live_ready").replace("%s", AI_LIVE.msg || ""), hit: t("ai_st_listen"),
    think: t("ai_st_think"), play: t("ai_st_speak")}[AI_LIVE.state] || "";
}
function aiLiveUi() {
  const st = document.querySelector("[data-ailivest]"); if (st) st.textContent = aiLiveText();
  const cb = document.querySelector("[data-ailive]"); if (cb) cb.checked = AI_LIVE.on;
  aiTalkUi();
}
function aiBeep() {
  try {
    const c = new (window.AudioContext || window.webkitAudioContext)(), o = c.createOscillator(), g = c.createGain();
    o.frequency.setValueAtTime(880, c.currentTime); o.frequency.setValueAtTime(1320, c.currentTime + 0.12);
    g.gain.value = 0.15; o.connect(g); g.connect(c.destination); o.start(); o.stop(c.currentTime + 0.24); o.onended = () => c.close();
  } catch (e) { /* 音が出せなくても続ける */ }
}
async function aiLiveStart() {
  if (AI_LIVE.on) return;
  AI_LIVE.on = true; AI_LIVE.state = "connecting"; aiLiveUi();
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true}}); }
  catch (e) { toast(t("ai_mic_denied") + "\n" + e.message); AI_LIVE.on = false; aiLiveUi(); return; }
  AI_LIVE.stream = stream;
  const mime = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus"].find(x => window.MediaRecorder && MediaRecorder.isTypeSupported(x));
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/assistant/ws?fmt=${mime ? "webm" : "mulaw"}`);
  ws.binaryType = "arraybuffer";
  AI_LIVE.ws = ws;
  ws.onopen = () => {
    if (mime) {   // Opus で小さくして送る(1 時間で約 20MB)
      const rec = new MediaRecorder(stream, {mimeType: mime, audioBitsPerSecond: 32000});
      rec.ondataavailable = e => { if (e.data.size && ws.readyState === 1) e.data.arrayBuffer().then(b => ws.send(b)); };
      rec.start(250); AI_LIVE.rec = rec;
    } else {      // Opus で録れないブラウザ:16kHz の μ-law で送る(1 時間で約 60MB)
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const src = ctx.createMediaStreamSource(stream), proc = ctx.createScriptProcessor(4096, 1, 1);
      const ratio = ctx.sampleRate / 16000;
      proc.onaudioprocess = e => {
        const x = e.inputBuffer.getChannelData(0), n = Math.floor(x.length / ratio), out = new Uint8Array(n);
        for (let i = 0; i < n; i++) out[i] = aiMulaw(Math.max(-1, Math.min(1, x[Math.floor(i * ratio)])) * 32767);
        if (ws.readyState === 1) ws.send(out.buffer);
      };
      src.connect(proc); proc.connect(ctx.destination); AI_LIVE.ctx = ctx;
    }
  };
  ws.onmessage = async ev => {
    let j; try { j = JSON.parse(ev.data); } catch (e) { return; }
    if (j.t === "ready") { AI_LIVE.state = "ready"; AI_LIVE.msg = j.label; }
    else if (j.t === "hit") { AI_LIVE.state = "hit"; aiBeep(); }
    else if (j.t === "none") AI_LIVE.state = "ready";
    else if (j.t === "think") AI_LIVE.state = "think";
    else if (j.t === "answer") {
      AI_LIVE.state = "play"; aiLiveUi();
      await aiShowAndPlay(j);
      AI_LIVE.state = "ready";
      if (ws.readyState === 1) ws.send("resume");
    } else if (j.t === "error") { toast(j.msg); AI_LIVE.state = "ready"; if (ws.readyState === 1) ws.send("resume"); }
    aiLiveUi();
  };
  ws.onclose = () => { if (AI_LIVE.ws === ws) aiLiveStop(); };
}
function aiMulaw(v) {
  let s = v < 0 ? 0x80 : 0; v = Math.min(32635, Math.abs(v)) + 0x84;
  let e = 7; for (let m = 0x4000; (v & m) === 0 && e > 0; m >>= 1) e--;
  return ~(s | (e << 4) | ((v >> (e + 3)) & 0x0F)) & 0xFF;
}
function aiLiveStop() {
  const L = AI_LIVE;
  L.on = false; L.state = "";
  try { L.rec && L.rec.state !== "inactive" && L.rec.stop(); } catch (e) { /* 止まっている */ }
  try { L.ctx && L.ctx.close(); } catch (e) { /* 同上 */ }
  if (L.stream) L.stream.getTracks().forEach(x => x.stop());
  const ws = L.ws; L.ws = L.rec = L.ctx = L.stream = null;
  try { ws && ws.close(); } catch (e) { /* 同上 */ }
  aiLiveUi();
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
