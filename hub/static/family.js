"use strict";
// 家族向けのページ:家族が普段使う画面への入り口と、ラジオ・テレビ(Pi)・ゲームの電源・Bluetooth のペアリングだけ。
const EN = !/^ja/i.test(navigator.language || "ja");
const W = {
  load_err: ["読み込めませんでした", "Could not load"],
  tv: ["テレビ・録画", "TV & recordings"], tv_open: ["この端末で見る", "Watch on this device"],
  tv_d: ["番組表・放送・録画を、この端末で見ます(EPGStation)。", "Watch the guide, live TV and recordings on this device (EPGStation)."],
  pitv: ["{pi}のディスプレイで見る", "Watch on {pi}'s display"], pitv_ch: ["放送中", "Live"], pitv_rec: ["録画", "Recordings"],
  pitv_now: ["{pi}のディスプレイで再生中", "Playing on {pi}'s display"], stop: ["止める", "Stop"], pause: ["一時停止 / 再開", "Pause / resume"],
  back: ["◀ 30 秒", "◀ 30 s"], fwd: ["30 秒 ▶", "30 s ▶"], vol: ["音量", "Volume"],
  media: ["動画", "Videos"], media_d: ["NAS の動画を見ます(Jellyfin)。スマホ・テレビの Jellyfin アプリでも見られます。",
    "Watch videos from the NAS (Jellyfin). The Jellyfin app works on phones and TVs too."],
  media_open: ["Jellyfin を開く", "Open Jellyfin"], media_shim: ["Jellyfin アプリの再生ボタンの横にある「再生先」(キャストのマーク)で「%s」を選ぶと、{pi}のディスプレイに映ります。",
    "In the Jellyfin app, choose \"%s\" as the playback device (cast icon) to play on {pi}'s display."],
  app_dl: ["アプリを入れる", "Get the app"],
  radio: ["ラジオ", "Radio"], here: ["この端末で聴く", "Listen here"], onpi: ["{pi}のスピーカーで鳴らす", "Play on {pi}'s speaker"],
  pi_now: ["{pi}のスピーカーで再生中", "Playing on {pi}'s speaker"], here_now: ["この端末で再生中", "Playing on this device"], recs: ["録音した番組", "Recordings"], guide: ["今日の番組表", "Today's guide"],
  reserve: ["録音を予約", "Record"], reserved: ["予約しました", "Scheduled"], no_recs: ["まだありません", "None yet"],
  pick_station: ["放送局を選んでください", "Choose a station"],
  guide_any: ["番組表(過去 7 日のタイムフリーも)", "Program guide (incl. time-free, past 7 days)"],
  tf: ["タイムフリー", "Time-free"], tf_here: ["タイムフリーで聴く(この端末)", "Listen time-free (here)"], tf_pi: ["タイムフリーで聴く({pi})", "Listen time-free ({pi})"], tf_save: ["保存", "Save"],
  live_here: ["リアルタイムで聴く(この端末)", "Listen live (here)"], live_pi: ["リアルタイムで聴く({pi})", "Listen live ({pi})"], onair: ["放送中", "On air"], wait: ["準備中…", "Preparing…"],
  tf_saving: ["保存を始めました。終わると「録音した番組」に入ります", "Saving started. It appears in Recordings when done"],
  tf_ng: ["タイムフリー対象外", "Not available (time-free)"], tf_note: ["終わった番組は、放送から 7 日までタイムフリーで聴けます(住んでいるエリアの局だけ。無料で聴ける時間に上限があります)。",
    "Finished programs can be heard as time-free for 7 days (local stations only; the free plan has a listening-time limit)."],
  saves: ["タイムフリーの保存", "Time-free saves"], st_waiting: ["待機", "Waiting"], st_recording: ["保存中", "Saving"], st_done: ["完了", "Done"], st_failed: ["失敗", "Failed"],
  kw: ["キーワード予約", "Keyword recording"], kw_d: ["1 行に 1 つ。番組名・出演者に含まれる番組を自動で予約します(管理画面と同じ一覧です)。",
    "One per line. Programs whose title or cast contains a keyword are recorded automatically (same list as the admin page)."],
  kw_save: ["保存", "Save"], kw_saved: ["保存しました", "Saved"],
  kw_res: ["予約済みの番組", "Scheduled recordings"], kw_res_none: ["予約済みの番組はありません", "No scheduled recordings"],
  kw_res_mark: ["🔑 はキーワード予約、🏠 は家族向けのページから入れた予約です。", "🔑 = keyword, 🏠 = from this page."], rec_now: ["録音中", "Recording"],
  music: ["音楽", "Music"], music_d: ["NAS の曲を聴きます(Music Assistant)。画面の下で、聴く場所(この端末 / {pi}のスピーカー)を選べます。",
    "Listen to music from the NAS (Music Assistant). Choose where to play (this device / {pi}'s speaker) at the bottom of its screen."],
  music_open: ["Music Assistant を開く", "Open Music Assistant"],
  photos: ["写真のバックアップ", "Photo backup"], photos_d: ["スマホの写真・動画を自動でバックアップして、Google フォトのように見たり探したりできます(Immich)。スマホには Immich のアプリを入れ、サーバーのアドレスにこのページの下のアドレスを入れます。はじめは管理者に自分のアカウントを作ってもらいます。",
    "Back up your phone's photos and videos automatically and browse or search them like Google Photos (Immich). Install the Immich app and enter the address below as the server. Ask the admin to create your account first."],
  photos_open: ["Immich を開く", "Open Immich"],
  mail: ["迷惑メール監視", "Spam monitor"], mail_d: ["自分のメールアドレスとパスワードで入ると、数分おきにメールボックスを監視して迷惑メールを片付けます。メールソフトやスマホの設定は変えなくてかまいません。Gmail はアプリパスワードで入ります(作り方は画面に出ます)。",
    "Sign in with your own mail address and password; your mailbox is checked every few minutes and spam is cleaned up. No changes to your mail apps are needed. Gmail uses an app password (instructions on screen)."],
  mail_open: ["迷惑メール監視の画面を開く", "Open spam monitor"],
  speaker: ["{pi}のスピーカーで鳴らす", "Play on {pi}'s speaker"],
  speaker_d: ["スマホ・PC のアプリで再生している音を、{pi}のスピーカーから鳴らせます。", "Play the sound from apps on your phone or PC through {pi}'s speaker."],
  airplay: ["iPhone・iPad・Mac:コントロールセンター(またはアプリ)の AirPlay のマークから「%s」を選びます。",
    "iPhone, iPad, Mac: choose \"%s\" from the AirPlay icon (Control Center or the app)."],
  bt: ["Android・iPhone・PC:Bluetooth の設定で「%s」を選びます。初めての端末は、先に下のボタンを押してから選びます(2 分間)。",
    "Android, iPhone, PC: pick \"%s\" in Bluetooth settings. For a new device, press the button below first (2 minutes)."],
  pair: ["ペアリングを受け付ける(2 分間)", "Accept pairing (2 minutes)"], pairing: ["受け付け中(あと %s 秒)", "Accepting (%s s left)"],
  game: ["レトロゲーム", "Retro games"], game_on: ["電源を入れる({pi}のディスプレイに映す)", "Turn on (show on {pi}'s display)"], game_off: ["電源を切る", "Turn off"],
  game_d: ["コントローラーの START と SELECT を同時に押すとメニューが開きます。", "Press START and SELECT together for the menu."],
  game_state_on: ["電源 ON", "ON"], game_state_off: ["電源 OFF", "OFF"],
  cloud: ["写真・ファイル", "Photos & files"], cloud_d: ["スマホの写真のバックアップや、ファイルの置き場です(Nextcloud)。", "Phone photo backup and file storage (Nextcloud)."],
  cloud_open: ["Nextcloud を開く", "Open Nextcloud"],
  nas: ["NAS(共有フォルダー)", "NAS (shared folders)"], nas_d: ["アドレスをコピーして、端末のファイルの画面で開きます。ユーザー名とパスワードは、家の管理者に聞いてください。",
    "Copy the address and open it in your device's file manager. Ask the home admin for the user name and password."],
  nas_how: ["開き方", "How to open"],
  nas_how_body: ["<b>Windows</b>:エクスプローラーのアドレス欄に \\\\ で始まるアドレスを貼る<br><b>Mac</b>:Finder の「移動」→「サーバへ接続」に smb:// のアドレスを入れる<br><b>iPhone・iPad</b>:「ファイル」アプリ →「…」→「サーバへ接続」に smb:// のアドレス<br><b>Android</b>:SMB に対応したファイルアプリ(例:CX ファイルエクスプローラー)で「ネットワーク」から追加",
    "<b>Windows</b>: paste the \\\\ address into File Explorer<br><b>Mac</b>: Finder → Go → Connect to Server, enter the smb:// address<br><b>iPhone/iPad</b>: Files app → … → Connect to Server<br><b>Android</b>: use a file manager with SMB support"],
  adblock: ["広告ブロック", "Ad blocking"],
  ab_d: ["見たいページが開かない・ボタンが押せないときは、広告ブロックを少しのあいだ止めると開けることがあります。家中の端末で止まります。",
    "If a page does not open or a button does not work, pausing ad blocking for a moment may help. It pauses for every device at home."],
  ab_on: ["動いています", "Running"], ab_off: ["止めています", "Paused"], ab_left: ["あと %s 分で戻ります", "Resumes in %s min"],
  ab_pause: ["5 分止める", "Pause 5 min"], ab_resume: ["今すぐ戻す", "Resume now"],
  busy_game: ["レトロゲームが{pi}のディスプレイを使っています。", "Retro games are using {pi}'s display."],
  busy_pitv: ["地デジ・録画を{pi}のディスプレイで再生しています。", "TV or a recording is playing on {pi}'s display."],
  busy_jellyfin: ["Jellyfin の動画を{pi}のディスプレイで再生しています。", "A Jellyfin video is playing on {pi}'s display."],
  free_game: ["レトロゲームの電源を切る", "Turn off retro games"], free_play: ["その再生を止める", "Stop that playback"],
  free_q: ["ほかの人が使っているかもしれません。止めますか?", "Someone may be using it. Stop it?"],
  rb_soon: ["{pi}を再起動します", "{pi} will restart"],
  rb_wait: ["%s が終わったら再起動します", "It will restart after %s"],
  rb_until: ["(遅くとも %s)", " (by %s at the latest)"],
  rb_w_recording: ["いまの録画", "the current recording"], rb_w_pitv: ["テレビでの再生", "TV playback"], rb_w_game: ["レトロゲーム", "retro games"],
  copy: ["コピー", "Copy"], copied: ["コピーしました", "Copied"], busy: ["使用中", "In use"], none: ["今使える機能はありません。家の管理者に聞いてください。", "Nothing is available right now. Ask the home admin."],
};
// 「Pi」と書くところは、Pi の音声出力のカードで決めた名前(未設定ならこの機械の名前)にする
function piName() {
  const n = (STATE && STATE.name) || "Multi Frost Server";
  return EN || !/[\x21-\x7e]$/.test(n) ? n : n + " ";   // 英数字で終わる名前は「の」の前を空ける
}
const t = (k, ...a) => { let s = (W[k] || [k, k])[EN ? 1 : 0]; a.forEach(x => s = s.replace("%s", x)); return s.replaceAll("{pi}", piName()); };
// 管理画面と共通のエラーの文に出る「Pi」も、名前にする
const piMsg = m => String(m || "").replace(/Pi(?: 本体)? ?(?=[でにのは、])/g, () => piName());
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
let toastT = null;
function toast(msg) { const el = $("#toast"); el.textContent = piMsg(msg); el.classList.remove("hidden"); clearTimeout(toastT); toastT = setTimeout(() => el.classList.add("hidden"), 3500); }
async function get(u) { const r = await fetch(u, {cache: "no-store"}); const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || r.statusText); return j; }
async function post(u, body) {
  const r = await fetch(u, {method: "POST", cache: "no-store", headers: {"X-MFS": "1", "Content-Type": "application/json"}, body: JSON.stringify(body || {})});
  const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || r.statusText); return j;
}
function copy(s) { try { navigator.clipboard.writeText(s); } catch (e) { /* 古いブラウザ */ } toast(t("copied")); }

const ICO = {tv: "📺", media: "🎞", radio: "📻", music: "🎵", speaker: "🔊", game: "🎮", adblock: "🚫", cloud: "☁", nas: "🗄", mail: "📮", photos: "🖼"};
// テレビ(HDMI)を何が使っているかと、それを止めるボタン
function busyHtml(b) {
  if (!b) return "";
  return `<div class="fbusy"><p>${t("busy_" + b)}</p><div class="fbtns"><button data-free="${esc(b)}">${t(b === "game" ? "free_game" : "free_play")}</button></div></div>`;
}
const card = (id, title, body) => `<section class="fcard" id="f-${id}"><h2><span class="ico">${ICO[id]}</span>${esc(title)}</h2>${body}</section>`;
let STATE = null;

async function load() {
  try { STATE = await get("/api/family/state"); } catch (e) { $("#fam").innerHTML = `<p class="err">${t("load_err")}: ${esc(e.message)}</p>`; return; }
  $("#fam-name").textContent = STATE.name;
  document.title = STATE.name;
  const by = Object.fromEntries(STATE.items.map(x => [x.id, x]));
  let h = "";
  if (by.tv) h += card("tv", t("tv"), `<p class="muted">${t("tv_d")}</p>
    <div class="fbtns"><a class="primary" href="${esc(by.tv.url)}" target="_blank" rel="noopener">${t("tv_open")}</a></div>
    ${by.tv.pitv ? `<h3 style="margin:10px 0 0;font-size:15px">${t("pitv")}</h3><div id="pitv"></div>` : ""}`);
  if (by.media) h += card("media", t("media"), `<p class="muted">${t("media_d")}</p>
    <div class="fbtns"><a class="primary" href="${esc(by.media.url)}" target="_blank" rel="noopener">${t("media_open")}</a>
      <a href="https://jellyfin.org/downloads/" target="_blank" rel="noopener">${t("app_dl")}</a></div>
    ${by.media.shim ? `<p class="muted">📺 ${t("media_shim", esc(STATE.name))}</p>` : ""}`);
  if (by.radio) h += card("radio", t("radio"), `<div id="radio">…</div>`);
  if (by.photos) h += card("photos", t("photos"), `<p class="muted">${t("photos_d")}</p>
    <p><code>${esc(by.photos.url)}</code></p>
    <div class="fbtns"><a class="primary" href="${esc(by.photos.url)}" target="_blank" rel="noopener">${t("photos_open")}</a></div>`);
  if (by.mail) h += card("mail", t("mail"), `<p class="muted">${t("mail_d")}</p>
    <div class="fbtns"><a class="primary" href="${esc(by.mail.url)}" target="_blank" rel="noopener">${t("mail_open")}</a></div>`);
  if (by.music) h += card("music", t("music"), `<p class="muted">${t("music_d")}</p>
    <div class="fbtns"><a class="primary" href="${esc(by.music.url)}" target="_blank" rel="noopener">${t("music_open")}</a></div>`);
  if (by.speaker) {
    const s = by.speaker;
    h += card("speaker", t("speaker"), `<p class="muted">${t("speaker_d")}</p>
      ${s.airplay ? `<p>${t("airplay", esc(s.name))}</p>` : ""}
      ${s.bluetooth ? `<p>${t("bt", esc(s.name))}</p>${s.pair ? `<div class="fbtns"><button data-pair>${s.pairing_left ? t("pairing", s.pairing_left) : t("pair")}</button></div>` : ""}` : ""}`);
  }
  if (by.game) h += card("game", t("game"), `<p><span class="chip ${by.game.on ? "ok" : ""}">${t(by.game.on ? "game_state_on" : "game_state_off")}</span></p>
    ${!by.game.on && by.game.busy ? busyHtml(by.game.busy) : ""}
    <div class="fbtns">${by.game.on ? `<button data-game="0">${t("game_off")}</button>` : `<button class="primary" data-game="1" ${by.game.busy ? "disabled" : ""}>${t("game_on")}</button>`}</div>
    <p class="muted">${t("game_d")}</p>`);
  if (by.adblock) {
    const a = by.adblock, left = a.timer ? Math.max(1, Math.ceil(a.timer / 60)) : 0;
    h += card("adblock", t("adblock"), `<p><span class="chip ${a.blocking ? "ok" : ""}">${t(a.blocking ? "ab_on" : "ab_off")}</span>
        ${!a.blocking && left ? `<span class="muted">${t("ab_left", left)}</span>` : ""}</p>
      <div class="fbtns">${a.blocking ? `<button data-ab="1">${t("ab_pause")}</button>` : `<button class="primary" data-ab="0">${t("ab_resume")}</button>`}</div>
      <p class="muted">${t("ab_d")}</p>`);
  }
  if (by.cloud) h += card("cloud", t("cloud"), `<p class="muted">${t("cloud_d")}</p>
    <div class="fbtns"><a class="primary" href="${esc(by.cloud.url)}" target="_blank" rel="noopener">${t("cloud_open")}</a>
      <a href="https://nextcloud.com/install/#install-clients" target="_blank" rel="noopener">${t("app_dl")}</a></div>`);
  if (by.nas) h += card("nas", t("nas"), `<p class="muted">${t("nas_d")}</p>
    ${by.nas.shares.map(n => { const w = `\\\\${by.nas.ip}\\${n}`, u = `smb://${by.nas.ip}/${n}`;
      return `<p style="margin:10px 0 0"><b>${esc(n)}</b></p><div class="fcode"><code>${esc(w)}</code><button data-copy="${esc(w)}">${t("copy")}</button></div>
        <div class="fcode"><code>${esc(u)}</code><button data-copy="${esc(u)}">${t("copy")}</button></div>`; }).join("")}
    <details class="fhow"><summary>${t("nas_how")}</summary><p class="muted">${t("nas_how_body")}</p></details>`);
  const rb = STATE.reboot;
  if (rb) {
    const until = rb.until ? new Date(rb.until * 1000) : null;
    h = `<div class="fbusy"><p><b>⏳ ${t("rb_soon")}</b>(${esc(rb.text || "")})</p>
      ${rb.waiting_for ? `<p>${t("rb_wait", t("rb_w_" + rb.waiting_for))}${until ? t("rb_until", until.getHours() + ":" + String(until.getMinutes()).padStart(2, "0")) : ""}</p>` : ""}</div>` + h;
  }
  $("#fam").innerHTML = h || `<p class="muted center">${t("none")}</p>`;
  // 管理画面の「家族向けのページ」で決めた順に並べ直す(state の items はその順)
  STATE.items.forEach(x => { const el = document.getElementById("f-" + x.id); if (el) $("#fam").appendChild(el); });
  bind(by);
}

function bind(by) {
  document.querySelectorAll("[data-copy]").forEach(b => b.onclick = () => copy(b.dataset.copy));
  const pb = $("[data-pair]");
  if (pb) pb.onclick = async () => { pb.disabled = true; try { await post("/api/family/pair"); load(); } catch (e) { toast(e.message); pb.disabled = false; } };
  document.querySelectorAll("[data-ab]").forEach(b => b.onclick = async () => {
    b.disabled = true; try { await post("/api/family/adblock", {pause: b.dataset.ab === "1"}); } catch (e) { toast(e.message); } load();
  });
  bindFree(document);
  document.querySelectorAll("[data-game]").forEach(b => b.onclick = async () => {
    b.disabled = true; try { await post("/api/family/game", {on: b.dataset.game === "1"}); } catch (e) { toast(e.message); } load();
  });
  if (by.radio) radioUi(by.radio);
  if (by.tv && by.tv.pitv) pitvUi();
}

// ------------------------------------------------------------ ラジオ
const R = {station: null, tab: "live"};
async function radioUi(info) {
  info = R.info = info || R.info || {};
  const box = $("#radio");
  let st;
  try { st = await get("/api/family/radio/stations"); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const loc = await get("/api/family/radio/local").catch(() => ({}));
  const first = !Object.keys(P.names).length;
  st.stations.forEach(x => P.names[x.id] = x.name);
  if (first) piNow();   // 上の表示を局名で出し直す
  const name = id => (st.stations.find(s => s.id === id) || {}).name || id;
  const wname = w => !w ? "" : w.kind === "live" ? name(w.target) : w.kind === "timefree" ? `${t("tf")} ${w.title || ""}` : (w.target || "");
  box.innerHTML = `${loc.playing ? `<div class="fnow">🔊 ${t("pi_now")}: <b>${esc(wname(loc.what))}</b>
      <div class="fbtns"><button data-rstop>${t("stop")}</button></div>
      <div class="fvol">${t("vol")}<input type="range" min="0" max="150" value="${loc.volume || 80}" data-rvol></div></div>` : ""}
    <div class="ftabs"><button data-rt="live" class="${R.tab === "live" ? "on" : ""}">${t("radio")}</button><button data-rt="recs" class="${R.tab === "recs" ? "on" : ""}">${t("recs")}</button>${info.reserve ? `<button data-rt="kw" class="${R.tab === "kw" ? "on" : ""}">${t("kw")}</button>` : ""}</div>
    <div data-rbody></div>`;
  box.querySelectorAll("[data-rt]").forEach(b => b.onclick = () => { R.tab = b.dataset.rt; radioUi(info); });
  const stop = box.querySelector("[data-rstop]");
  if (stop) stop.onclick = stopPi;
  const vol = box.querySelector("[data-rvol]");
  if (vol) vol.onchange = async () => { if (loc.what.kind === "timefree") return;   // タイムフリーは頭からになるので、次の再生から
    await post("/api/family/radio/local", {kind: loc.what.kind, target: loc.what.target, volume: +vol.value}).catch(e => toast(e.message)); };
  const body = box.querySelector("[data-rbody]");
  if (R.tab === "kw" && info.reserve) {
    const kws = await get("/api/family/radio/keywords").catch(() => []);
    body.innerHTML = `<p class="muted">${t("kw_d")}</p><textarea data-kw rows="4" style="width:100%">${esc((kws || []).join("\n"))}</textarea>
      <div class="fbtns"><button class="primary" data-kwsave>${t("kw_save")}</button></div>`;
    body.querySelector("[data-kwsave]").onclick = async () => {
      try { await post("/api/family/radio/keywords", {keywords: body.querySelector("[data-kw]").value.split("\n")}); toast(t("kw_saved"));
        setTimeout(() => { if (R.tab === "kw") radioUi(info); }, 3000);   // キーワードで入った予約を一覧に出す
      } catch (x) { toast(x.message); }
    };
    // 予約済みの一覧(キーワード予約で入ったものも、手で入れたものも)
    const rs = await get("/api/family/radio/reserved").catch(() => []);
    const stamp = d => `${d.slice(4, 6)}/${d.slice(6, 8)} ${d.slice(8, 10)}:${d.slice(10, 12)}`;
    const box2 = document.createElement("div");
    box2.innerHTML = `<p class="muted" style="margin-top:14px"><b>${t("kw_res")}</b>${rs.length ? `<br>${t("kw_res_mark")}` : ""}</p>`
      + (rs.length ? `<div class="flist">${rs.map(r => `<div class="fnow" style="border-color:var(--line);background:transparent">
          <b>${stamp(r.ft)}–${stamp(r.to).slice(6)}</b> ${r.source === "keyword" ? "🔑 " : r.source === "family" ? "🏠 " : ""}${esc(r.title)}
          <span class="sub muted">${esc(name(r.station))}${r.state === "recording" ? ` — 🔴 ${t("rec_now")}` : ""}</span></div>`).join("")}</div>`
        : `<p class="muted">${t("kw_res_none")}</p>`);
    body.appendChild(box2);
    return;
  }
  if (R.tab === "recs") {
    const recs = await get("/api/family/radio/recordings").catch(() => []);
    const saves = await get("/api/family/radio/saves").catch(() => []);
    const list = (Array.isArray(recs) ? recs : recs.recordings || []);
    const sv = (saves || []).filter(x => x.state !== "done").slice(0, 10);
    body.innerHTML = (sv.length ? `<p class="muted">${t("saves")}</p><div class="flist">${sv.map(x => `<div class="fnow" style="border-color:var(--line);background:transparent">${esc(x.title)} <span class="sub muted">${t("st_" + x.state) || esc(x.state)}${x.state === "recording" && x.progress != null ? ` ${x.progress}%` : ""}${x.error ? " — " + esc(x.error) : ""}</span></div>`).join("")}</div>` : "")
      + (list.length ? `<div class="flist">${list.slice(0, 50).map(r => `<button data-rec="${esc(r.name)}">${esc(r.name.replace(/\.[^.]+$/, ""))}</button>`).join("")}</div>`
      : `<p class="muted">${t("no_recs")}</p>`);
    body.querySelectorAll("[data-rec]").forEach(b => b.onclick = () => playHere("/api/family/radio/file/" + encodeURIComponent(b.dataset.rec), b.dataset.rec.replace(/\.[^.]+$/, "")));
    return;
  }
  body.innerHTML = `<div class="flist">${st.stations.map(s => `<button data-st="${esc(s.id)}" class="${R.station === s.id ? "on" : ""}">${esc(s.name)}</button>`).join("")}</div>
    <div data-ract></div>`;
  body.querySelectorAll("[data-st]").forEach(b => b.onclick = () => { R.station = b.dataset.st; radioUi(info); });
  const act = body.querySelector("[data-ract]");
  if (!R.station) { act.innerHTML = `<p class="muted">${t("pick_station")}</p>`; return; }
  act.innerHTML = `<div class="fbtns"><button class="primary" data-here>${t("here")}</button><button data-pi>${t("onpi")}</button></div>
    <details class="fhow"><summary>${t("guide_any")}</summary><select data-gdate style="margin:6px 0"></select><div data-guide>…</div></details>`;
  act.querySelector("[data-here]").onclick = () => playHere("/api/family/radio/live/" + R.station + "?fmt=mp3", name(R.station));
  act.querySelector("[data-pi]").onclick = async () => {
    try { await post("/api/family/radio/local", {kind: "live", target: R.station}); radioUi(info); piNow(); } catch (e) { toast(e.message); }
  };
  // 日付:過去 7 日(タイムフリー)から今日まで。radiko の 1 日は朝 5 時から
  const ymd = d => d.getFullYear() + String(d.getMonth() + 1).padStart(2, "0") + String(d.getDate()).padStart(2, "0");
  const base = new Date(); if (base.getHours() < 5) base.setDate(base.getDate() - 1);
  const dsel = act.querySelector("[data-gdate]");
  for (let i = -7; i <= 1; i++) { const d = new Date(base); d.setDate(d.getDate() + i);
    dsel.insertAdjacentHTML("beforeend", `<option value="${ymd(d)}" ${i === 0 ? "selected" : ""}>${d.getMonth() + 1}/${d.getDate()}</option>`); }
  if (R.date) dsel.value = R.date;
  const loadGuide = async () => {
    const g = act.querySelector("[data-guide]");
    R.date = dsel.value;
    let ps;
    try { ps = await get("/api/family/radio/programs?station=" + encodeURIComponent(R.station) + "&date=" + dsel.value); } catch (x) { g.textContent = x.message; return; }
    const now = new Date(), stamp = d => `${d.slice(4, 6)}/${d.slice(6, 8)} ${d.slice(8, 10)}:${d.slice(10, 12)}`;
    const ts = d => d.getFullYear() + [d.getMonth() + 1, d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds()].map(x => String(x).padStart(2, "0")).join("");
    const nowS = ts(now), week = ts(new Date(Date.now() - 7 * 86400000));
    g.innerHTML = `<p class="muted">${t("tf_note")}</p><div class="flist">${ps.map((p, i) => {
      const onair = p.ft <= nowS && p.to > nowS, past = p.to <= nowS, inweek = past && p.ft >= week;
      if (past && !inweek) return "";
      let btns = "";
      if (onair) btns = `<button class="primary" data-live="${i}">▶ ${t("live_here")}</button><button data-livepi="${i}">▶ ${t("live_pi")}</button>${info.reserve ? `<button data-res="${i}">${t("reserve")}</button>` : ""}`;
      else if (!past) btns = info.reserve ? `<button data-res="${i}">${t("reserve")}</button>` : "";
      else if (!p.tf_ng) btns = `<button class="primary" data-tfh="${i}">⏪ ${t("tf_here")}</button><button data-tfp="${i}">⏪ ${t("tf_pi")}</button>${info.reserve ? `<button data-tfs="${i}">${t("tf_save")}</button>` : ""}`;
      else btns = `<button disabled>${t("tf_ng")}</button>`;
      return `<div class="fnow" style="border-color:var(--line);background:transparent">
        <b>${onair ? `🔴 ${t("onair")} ` : ""}${stamp(p.ft)}–${stamp(p.to).slice(6)}</b> ${esc(p.title)}<span class="sub muted">${esc(p.pfm)}</span>
        ${btns ? `<div class="fbtns">${btns}</div>` : ""}</div>`;
    }).join("")}</div>`;
    const target = p => `${p.station}:${p.ft}:${p.to}`;
    // 押してから始まるまで「準備中…」を出す(反応が遅いのか、だめなのかが分かるように)
    const busy = (sel, fn) => g.querySelectorAll(sel).forEach(b => b.onclick = async () => {
      const label = b.textContent; b.disabled = true; b.textContent = t("wait");
      try { await fn(ps[+Object.values(b.dataset)[0]], b); } catch (x) { toast(x.message); }
      b.disabled = false; b.textContent = label;
    });
    const waitHere = () => new Promise(ok => { const a = $("#fam-audio");
      const done = () => { a.removeEventListener("playing", done); a.removeEventListener("error", done); clearTimeout(tm); ok(); };
      const tm = setTimeout(done, 30000); a.addEventListener("playing", done); a.addEventListener("error", done); });
    busy("[data-res]", async p => { await post("/api/family/radio/reserve", p); toast(t("reserved")); });
    busy("[data-live]", async p => { playHere("/api/family/radio/live/" + p.station + "?fmt=mp3", name(p.station)); await waitHere(); });
    busy("[data-livepi]", async p => { await post("/api/family/radio/local", {kind: "live", target: p.station}); radioUi(info); piNow(); });
    // タイムフリーは先に radiko に確かめる。配信されていない番組なら、その場で押せないボタンに変える
    const tfOk = async (p, b) => {
      const r = await post("/api/family/radio/tf-check", {target: target(p)});
      if (r.ok) return true;
      const row = b && b.closest(".fbtns");
      if (r.ng && row) row.innerHTML = `<button disabled title="${esc(r.error)}">${t("tf_ng")}</button>`;
      toast(r.error);
      return false;
    };
    busy("[data-tfh]", async (p, b) => {
      if (!(await tfOk(p, b))) return;
      playHere("/api/family/radio/tf?fmt=mp3&target=" + encodeURIComponent(target(p)), `${t("tf")} ${p.title}`);
      await waitHere();
    });
    busy("[data-tfp]", async (p, b) => { if (!(await tfOk(p, b))) return; await post("/api/family/radio/local", {kind: "timefree", target: target(p), title: p.title}); radioUi(info); piNow(); });
    busy("[data-tfs]", async (p, b) => { if (!(await tfOk(p, b))) return; await post("/api/family/radio/tf-save", p); toast(t("tf_saving")); });
  };
  dsel.onchange = loadGuide;
  act.querySelector("details").addEventListener("toggle", e => { if (e.target.open) loadGuide(); });
}
// ------------------------------------------------------------ 再生中の表示(画面の上に出したまま)
function playHere(url, title) {
  const a = $("#fam-audio");
  a.src = url; a.play().catch(() => {});
  $("#fam-here-t").textContent = `${t("here_now")}: ${title || ""}`;
  $("#fam-here").classList.remove("hidden");
}
function stopHere() {
  const a = $("#fam-audio");
  a.pause(); a.removeAttribute("src"); a.load();   // 生放送は src を外さないと受け取り続ける
  $("#fam-here").classList.add("hidden");
}
const P = {timer: null, names: {}};
async function piNow() {
  clearTimeout(P.timer);
  if (!STATE || !STATE.items.some(x => x.id === "radio")) return;
  let loc = {};
  try { loc = await get("/api/family/radio/local"); } catch (e) { /* 次の確認で */ }
  const row = $("#fam-pi");
  if (loc.playing) {
    const w = loc.what || {};
    $("#fam-pi-t").textContent = `${t("pi_now")}: ${w.kind === "live" ? (P.names[w.target] || w.target || "") : w.kind === "timefree" ? `${t("tf")} ${w.title || ""}` : (w.target || "").replace(/\.[^.]+$/, "")}`;
    row.classList.remove("hidden");
  } else row.classList.add("hidden");
  P.timer = setTimeout(piNow, loc.playing ? 10000 : 30000);
}
async function stopPi() {
  const b = $("#fam-pi-stop"); b.disabled = true;
  try { await post("/api/family/radio/local", {action: "stop"}); } catch (e) { toast(e.message); }
  b.disabled = false;
  piNow();
  if ($("#radio")) radioUi();
}

function bindFree(root) {
  root.querySelectorAll("[data-free]").forEach(b => b.onclick = async () => {
    if (!confirm(t("free_q"))) return;
    b.disabled = true;
    try { await post("/api/family/hdmi-free", {what: b.dataset.free}); } catch (e) { toast(e.message); }
    setTimeout(() => { load(); }, 1500);
  });
}

// ------------------------------------------------------------ Pi のテレビで見る(地デジ・録画)
const T = {tab: "live", timer: null};
async function pitvUi() {
  const box = $("#pitv");
  if (!box) return;
  let st;
  try { st = await get("/api/family/pitv"); } catch (e) { box.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  box.innerHTML = `${st.playing ? `<div class="fnow">📺 ${t("pitv_now")}: <b>${esc((st.what || {}).title || "")}</b>
      <div class="fbtns"><button data-tc="pause">${t("pause")}</button>${st.what.kind === "recorded" ? `<button data-tc="back">${t("back")}</button><button data-tc="fwd">${t("fwd")}</button>` : ""}<button data-tc="stop">${t("stop")}</button></div>
      <div class="fvol">${t("vol")}<input type="range" min="0" max="130" value="${Math.round(st.volume || 100)}" data-tvol></div></div>`
      : busyHtml(st.busy)}
    <div class="ftabs"><button data-tt="live" class="${T.tab === "live" ? "on" : ""}">${t("pitv_ch")}</button><button data-tt="rec" class="${T.tab === "rec" ? "on" : ""}">${t("pitv_rec")}</button></div>
    <div data-tbody>…</div>`;
  box.querySelectorAll("[data-tt]").forEach(b => b.onclick = () => { T.tab = b.dataset.tt; pitvUi(); });
  bindFree(box);
  box.querySelectorAll("[data-tc]").forEach(b => b.onclick = async () => {
    const a = b.dataset.tc;
    try {
      if (a === "stop") await post("/api/family/pitv", {action: "stop"});
      else if (a === "pause") await post("/api/family/pitv", {action: "pause"});
      else await post("/api/family/pitv", {action: "seek", value: a === "back" ? -30 : 30});
    } catch (e) { toast(e.message); }
    pitvUi();
  });
  const vol = box.querySelector("[data-tvol]");
  if (vol) vol.onchange = () => post("/api/family/pitv", {action: "volume", value: +vol.value}).catch(e => toast(e.message));
  const body = box.querySelector("[data-tbody]");
  try {
    const list = T.tab === "live" ? await get("/api/family/pitv/channels") : await get("/api/family/pitv/recorded");
    body.innerHTML = `<div class="flist">${list.map((x, i) => `<button data-tp="${i}">${esc(x.name)}${x.startAt ? `<span class="sub">${new Date(x.startAt).toLocaleString()}</span>` : ""}</button>`).join("")}</div>`;
    body.querySelectorAll("[data-tp]").forEach(b => b.onclick = async () => {
      const x = list[+b.dataset.tp];
      b.disabled = true;
      try { await post("/api/family/pitv", {action: "play", kind: T.tab === "live" ? "live" : "recorded", id: x.id, title: x.name}); } catch (e) { toast(e.message); }
      pitvUi();
    });
  } catch (e) { body.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  clearTimeout(T.timer);
  if (st.playing) T.timer = setTimeout(pitvUi, 15000);
}

const fitPlay = () => { $("#fam-play").style.top = ($(".bar") || {}).offsetHeight + "px"; };
fitPlay(); addEventListener("resize", fitPlay);
$("#fam-here-stop").textContent = t("stop");
$("#fam-pi-stop").textContent = t("stop");
$("#fam-here-stop").onclick = stopHere;
$("#fam-pi-stop").onclick = stopPi;
// 生放送が切れたり、ほかの端末で止めたりしたとき
$("#fam-audio").addEventListener("ended", stopHere);
document.addEventListener("visibilitychange", () => { if (!document.hidden) piNow(); });
load().then(piNow);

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
  window.addEventListener("mfs-theme", () => { sel.value = mfsTheme.get(); });
  const names = EN ? {std: "Standard", auto: "Auto", dark: "Dark", light: "Light"} : {std: "標準", auto: "自動", dark: "ダーク", light: "ライト"};
  mfsTheme.bindButton(document.getElementById("fam-theme"), names, EN ? "Theme" : "画面の色");
})();
