/* Max on your phone: talks to PC Max's phone link (see CONTRACT.md). Nothing about him is stored here:
   only the pairing token (and whether you want to hear him on the phone). */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const bridge = window.MaxPhone || null;
  const TOKEN_KEY = "maxphone.token", HEAR_KEY = "maxphone.hear";
  const PAGES = [["stats", "Stats"], ["personality", "Personality"], ["timeline", "Timeline"], ["people", "People"],
    ["topics", "Topics"], ["today", "Today"], ["privacy", "Privacy"], ["calendar", "Calendar"], ["music", "Music"],
    ["whats_new", "What's new"]];
  const MOOD_WORDS = { calm: "calm", happy: "happy", excited: "excited", love: "feeling the love", sad: "a bit sad",
    surprised: "surprised", confused: "confused", annoyed: "a little annoyed", mad: "grumpy", smug: "feeling smug" };

  const S = {
    token: "", seq: 0, name: "Max", user: "", mood: "calm", busy: false, speaking: false, asleep: false,
    listening: false, connected: false, polling: false, pollId: 0, hear: true, maxBubble: null,
    recentMine: new Map(), audioQ: [], playing: false, confirm: null, tab: "chat", memCat: "", memItems: [],
    brainView: "", stickToBottom: true, lastReminders: 0, recording: false,
  };
  let face = null, pairFace = null;

  // ------------------------------------------------------------ storage
  function getToken() {
    try { if (bridge && bridge.getToken) return bridge.getToken() || ""; } catch (e) { /* bridge gone */ }
    try { return localStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; }
  }
  function setToken(t) {
    try { if (bridge && bridge.setToken) { bridge.setToken(t || ""); return; } } catch (e) { /* fall through */ }
    try { if (t) localStorage.setItem(TOKEN_KEY, t); else localStorage.removeItem(TOKEN_KEY); } catch (e) { /* private mode */ }
  }
  function loadHear() {
    try { const v = localStorage.getItem(HEAR_KEY); return v === null ? true : v === "1"; } catch (e) { return true; }
  }
  function saveHear(v) { try { localStorage.setItem(HEAR_KEY, v ? "1" : "0"); } catch (e) { /* ignore */ } }

  // ------------------------------------------------------------ talking to the PC
  class Unpaired extends Error {}
  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (S.token) headers.Authorization = "Bearer " + S.token;
    let body = opts.body;
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.json); }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), opts.timeout || 15000);
    let r;
    try {
      r = await fetch(path, { method: opts.method || (body !== undefined ? "POST" : "GET"), headers, body, signal: ctrl.signal, cache: "no-store" });
    } finally { clearTimeout(timer); }
    if (r.status === 401) { forgetPairing(); throw new Unpaired("unpaired"); }
    if (opts.raw) { if (!r.ok) throw new Error("HTTP " + r.status); return r; }
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) { const err = new Error((data && data.error) || ("HTTP " + r.status)); err.status = r.status; throw err; }
    return data || {};
  }

  function forgetPairing() {
    S.token = ""; setToken("");
    S.pollId++; S.polling = false;
    showPair("This phone isn't paired anymore. Get a new code from your PC.");
  }

  // ------------------------------------------------------------ screens
  function showPair(msg) {
    $("app").hidden = true; $("pair").hidden = false; $("banner").hidden = true;
    $("pairMsg").textContent = msg || "";
    if (!pairFace) { pairFace = new window.MaxFace($("pairFace")); pairFace.setState("listening"); pairFace.setMood("happy"); }
    pairFace.resize(); pairFace.start();
    setTimeout(() => { try { $("code").focus(); } catch (e) { /* ignore */ } }, 200);
  }
  function showApp() {
    $("pair").hidden = true; $("app").hidden = false;
    if (!face) face = new window.MaxFace($("face"));
    face.resize(); face.start();
  }

  async function pair(ev) {
    ev.preventDefault();
    const code = $("code").value.replace(/\D/g, "");
    if (code.length !== 6) { $("pairMsg").textContent = "The code has 6 digits."; return; }
    $("pairBtn").disabled = true; $("pairMsg").textContent = "";
    try {
      const r = await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, device: deviceName() }) });
      const data = await r.json().catch(() => ({}));
      if (r.status === 429) throw new Error("Too many tries. Wait a few minutes, then get a new code.");
      if (!r.ok || !data.token) throw new Error(data.error === "wrong code" ? "That code didn't work. Check it on your PC (codes last 5 minutes)." : (data.error || "Pairing didn't work."));
      S.token = data.token; setToken(data.token);
      if (data.name) S.name = data.name;
      if (data.user) S.user = data.user;
      $("code").value = "";
      boot();
    } catch (e) {
      $("pairMsg").textContent = e.message && e.message !== "Failed to fetch" ? e.message : "Can't reach your PC. Is Max running with phone link on?";
    } finally { $("pairBtn").disabled = false; }
  }
  function deviceName() {
    const ua = navigator.userAgent || "";
    const m = ua.match(/Android [\d.]+; ([^;)]+?)(?: Build|\))/);
    if (m && m[1] && m[1].trim() !== "K") return m[1].trim().slice(0, 40);
    if (/iPhone/.test(ua)) return "iPhone";
    if (/Android/.test(ua)) return "Android phone";
    return "Phone";
  }

  // ------------------------------------------------------------ state
  async function loadState() {
    const s = await api("/api/state");
    S.name = s.name || S.name; S.user = s.user || S.user;
    $("name").textContent = S.name;
    document.title = S.name;
    S.mood = s.mood || "calm"; face.setMood(S.mood);
    S.busy = !!s.busy; S.asleep = !!s.asleep;
    S.speaking = s.state === "speaking"; S.listening = s.state === "listening";
    face.setFace(s.face || {});
    face.setFeelings(s.feelings || null);
    if (s.thought && !S.thought) showThought(s.thought, 6);
    setModes(s.modes || []);
    setConfirm(s.confirm || null);
    if (typeof s.seq === "number") S.seq = s.seq;
    updateState();
    $("info").textContent = `Connected to ${S.name} on your PC` + (bridge && bridge.getAddress ? ` (${safe(() => bridge.getAddress())})` : "") + ".";
    return s;
  }
  function safe(fn) { try { return fn() || ""; } catch (e) { return ""; } }

  function setModes(modes) {
    const box = $("modes"); box.textContent = "";
    for (const m of modes) { const s = document.createElement("span"); s.className = "mode"; s.textContent = m; box.appendChild(s); }
  }

  function faceState() {
    if (S.asleep) return "sleeping";
    if (S.speaking || S.playing) return "speaking";
    if (S.busy) return "thinking";
    if (S.listening) return "listening";
    return "idle";
  }
  function updateState() {
    const st = faceState();
    if (face) face.setState(st);
    const line = $("stateLine");
    const mood = MOOD_WORDS[S.mood] || S.mood;
    let html;
    if (!S.connected) html = "Connecting to your PC...";
    else if (S.recording) html = "<b>Listening...</b>";
    else if (S.thought && Date.now() < S.thoughtUntil && (st === "idle" || st === "listening" || st === "sleeping"))
      html = `<span class="thinks">💭 ${esc(S.thought)}</span>`;
    else if (st === "sleeping") html = "<b>Asleep</b> · say something to wake him";
    else if (st === "speaking") html = "<b>Talking</b>";
    else if (st === "thinking") html = "<b>Thinking...</b>";
    else if (st === "listening") html = `<b>Listening</b> on your PC · ${esc(mood)}`;
    else html = `Feeling <b>${esc(mood)}</b>`;
    line.innerHTML = html;
    $("stop").hidden = !(S.busy || S.speaking || S.playing);
    const dot = $("dot"); dot.classList.toggle("ok", S.connected); dot.classList.toggle("bad", !S.connected);
  }
  function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

  // ------------------------------------------------------------ chat
  const chat = () => $("chat");
  function nearBottom() { const c = chat(); return c.scrollHeight - c.scrollTop - c.clientHeight < 60; }
  function scrollDown(force) {
    const c = chat();
    if (force || S.stickToBottom) { c.scrollTop = c.scrollHeight; $("jump").hidden = true; }
    else $("jump").hidden = false;
  }
  function addRow(cls, text) {
    const stick = nearBottom();
    const row = document.createElement("div");
    row.className = "msg-row " + cls;
    const b = document.createElement("div"); b.className = "bubble"; b.textContent = text;
    row.appendChild(b); chat().appendChild(row);
    trimChat();
    S.stickToBottom = stick || cls === "you"; scrollDown(cls === "you");
    return b;
  }
  function addLine(cls, text) {
    const stick = nearBottom();
    const d = document.createElement("div"); d.className = cls; d.textContent = text;
    chat().appendChild(d); trimChat();
    S.stickToBottom = stick; scrollDown();
  }
  function trimChat() { const c = chat(); while (c.childElementCount > 300) c.removeChild(c.firstElementChild); }
  function addYou(text) { S.maxBubble = null; addRow("you", text); }
  function norm(t) { return String(t || "").trim().replace(/\s+/g, " ").toLowerCase(); }
  function rememberMine(text) {
    const k = norm(text), now = Date.now();
    S.recentMine.set(k, now);
    for (const [key, t] of S.recentMine) if (now - t > 90000) S.recentMine.delete(key);
  }
  function isMine(text) { const t = S.recentMine.get(norm(text)); return t && Date.now() - t < 90000; }

  function maxPiece(text) {
    if (!S.maxBubble) S.maxBubble = addRow("max", "");
    const stick = nearBottom();
    S.maxBubble.textContent += text;
    S.stickToBottom = stick; scrollDown();
    if (!S.hear) face.talkText(Math.min(3, 0.6 + text.length / 25));   // text only: his mouth moves with the words
  }

  async function send(ev) {
    ev.preventDefault();
    const input = $("msg"); const text = input.value.trim();
    if (!text) return;
    input.value = "";
    unlockAudio();
    rememberMine(text); addYou(text);
    try { await api("/api/say", { json: { text, audio: S.hear } }); }
    catch (e) { if (!(e instanceof Unpaired)) { addLine("line-note", "That didn't reach your PC. Try again in a moment."); input.value = text; } }
  }

  // ------------------------------------------------------------ voice (only in the app)
  function setupMic() {
    if (!bridge || !bridge.startRecording) return;
    const mic = $("mic"); mic.hidden = false;
    const start = (e) => {
      e.preventDefault();
      if (S.recording || mic.classList.contains("busy")) return;
      unlockAudio();
      try { bridge.startRecording(); } catch (err) { hint("The mic didn't start."); return; }
      S.recording = true; mic.classList.add("rec"); hint("Listening... let go to send"); updateState();
      try { if (bridge.vibrate) bridge.vibrate(20); } catch (err) { /* fine */ }
      try { mic.setPointerCapture(e.pointerId); } catch (err) { /* fine */ }
    };
    const stop = (e) => {
      if (e) e.preventDefault();
      if (!S.recording) return;
      S.recording = false; mic.classList.remove("rec"); mic.classList.add("busy"); hint("Sending..."); updateState();
      try { bridge.stopRecording(!!S.hear); } catch (err) { mic.classList.remove("busy"); hint("The mic didn't work."); }
      setTimeout(() => { if (mic.classList.contains("busy")) { mic.classList.remove("busy"); hint(""); } }, 30000);
    };
    mic.addEventListener("pointerdown", start);
    mic.addEventListener("pointerup", stop);
    mic.addEventListener("pointercancel", stop);
    mic.addEventListener("contextmenu", (e) => e.preventDefault());
  }
  function hint(t) { $("micHint").textContent = t || ""; }
  window.maxVoiceResult = function (json) {
    $("mic").classList.remove("busy");
    let r = {};
    try { r = typeof json === "string" ? JSON.parse(json) : (json || {}); } catch (e) { r = { error: "bad answer" }; }
    if (r.error) { hint(r.error === "unpaired" ? "" : "Voice didn't work: " + r.error); if (r.error === "unpaired") forgetPairing(); return; }
    const text = (r.text || "").trim();
    if (!text) { hint("I didn't catch that. Try again?"); setTimeout(() => hint(""), 3000); return; }
    hint("");
    if (!isMine(text)) { rememberMine(text); addYou(text); }
  };

  // ------------------------------------------------------------ audio
  let audioUnlocked = false;
  function unlockAudio() {
    if (audioUnlocked) return;
    audioUnlocked = true;
    const p = $("player");
    try {   // a tiny silent clip, so the browser allows his voice later
      p.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
      const pr = p.play(); if (pr && pr.catch) pr.catch(() => { /* fine */ });
    } catch (e) { /* fine */ }
  }
  function queueAudio(clip) {
    if (!S.hear) return;
    S.audioQ.push(clip);
    if (!S.playing) playNext();
  }
  async function playNext() {
    const clip = S.audioQ.shift();
    if (!clip) { S.playing = false; face.stopAudio(); updateState(); return; }
    S.playing = true; updateState();
    const player = $("player");
    let url = "";
    try {
      const r = await api("/api/audio/" + encodeURIComponent(clip.id), { raw: true, timeout: 20000 });
      const blob = await r.blob();
      url = URL.createObjectURL(blob);
      player.src = url;
      face.playAudio(player, clip.levels || [], clip.step || 0.03, clip.text || "");
      await new Promise((resolve) => {
        const done = () => { player.onended = player.onerror = null; resolve(); };
        player.onended = done; player.onerror = done;
        const p = player.play();
        if (p && p.catch) p.catch(() => { if (!S._soundNote) { S._soundNote = true; addLine("line-note", "Tap anywhere to let his voice play."); } done(); });
      });
    } catch (e) { /* skip this clip */ }
    finally { if (url) URL.revokeObjectURL(url); }
    face.stopAudio();
    playNext();
  }
  function stopAudio() {
    S.audioQ = [];
    const p = $("player");
    try { p.pause(); p.dispatchEvent(new Event("ended")); } catch (e) { /* fine */ }
  }

  // ------------------------------------------------------------ confirm, thoughts, toasts
  function setConfirm(q) {
    S.confirm = q || null;
    $("confirm").hidden = !q;
    $("confirmQ").textContent = q || "";
    if (q) scrollDown(true);
  }
  async function answer(yes) {
    setConfirm(null);
    try { await api("/api/answer", { json: { yes } }); } catch (e) { /* the PC will ask again */ }
  }
  let thoughtTimer = 0;
  function showThought(text, secs) {     // the thought cloud on his face, and the words under it
    secs = secs || 7;
    face.think(text, secs);
    S.thought = String(text); S.thoughtUntil = Date.now() + secs * 1000;
    updateState();
    clearTimeout(thoughtTimer); thoughtTimer = setTimeout(updateState, secs * 1000 + 50);
  }
  let toastTimer = 0;
  function toast(text, secs) {
    const el = $("toast"); el.textContent = text; el.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, (secs || 6) * 1000);
  }

  // ------------------------------------------------------------ events
  function handle(ev) {
    const d = ev.data;
    switch (ev.kind) {
      case "you":
      case "transcript":
        if (isMine(d)) break;
        rememberMine(d); addYou(d); break;
      case "max_piece": maxPiece(String(d || "")); break;
      case "max_break": S.maxBubble = null; break;
      case "tool": S.maxBubble = null; addLine("line-tool", String(d)); break;
      case "note": S.maxBubble = null; addLine("line-note", String(d)); break;
      case "chapter": { S.maxBubble = null; const c = document.createElement("div"); c.className = "chapter"; c.textContent = String(d); chat().appendChild(c); scrollDown(); break; }
      case "mood": S.mood = String(d || "calm"); face.setMood(S.mood); updateState(); break;
      case "busy": S.busy = !!d; updateState(); break;
      case "speaking": S.speaking = !!d; updateState(); break;
      case "asleep": S.asleep = !!d; updateState(); break;
      case "listening": S.listening = !!d; updateState(); break;
      case "thought_bubble": if (d) showThought(String(d), 7); break;
      case "saving": face.flashSave(); break;
      case "express": if (Array.isArray(d)) face.express(d[0], d[1]); else face.express(d, 3); break;
      case "confirm": setConfirm(String(d)); break;
      case "confirm_done": setConfirm(null); break;
      case "reminder_fired": reminderFired(d || {}); break;
      case "setting_changed": settingChanged(d); break;
      case "earned": toast(`🏅 ${S.name} earned: ${String(d).replace(/_/g, " ")}`); face.express("celebrate", 3); break;
      case "audio": if (d && d.id) queueAudio(d); break;
      default: break;
    }
  }
  function reminderFired(r) {
    const label = r.kind === "timer" ? "Timer" : r.kind === "alarm" ? "Alarm" : "Reminder";
    const text = `${label}: ${r.text || ""}`;
    toast("⏰ " + text, 8);
    try { if (bridge && bridge.vibrate) bridge.vibrate(300); } catch (e) { /* fine */ }
    if (document.hidden && bridge && bridge.notify) { try { bridge.notify(S.name, text); } catch (e) { /* fine */ } }
    refreshReminders(true);
  }
  let stateTimer = 0;
  function settingChanged(d) {
    const key = Array.isArray(d) ? d[0] : "";
    if (/ACCESSORY|EYE_COLOR|HEAD_STYLE|FACE_COLOR|NIGHT_DIM|PRIVATE_MODE|GUEST_MODE|KID_SAFE|SAFE_MODE|FOCUS_MODE|LOCK_MIND/.test(String(key))) {
      clearTimeout(stateTimer); stateTimer = setTimeout(() => loadState().catch(() => {}), 400);
    }
  }

  async function pollLoop() {
    const myId = ++S.pollId;
    S.polling = true;
    let backoff = 1;
    while (S.polling && myId === S.pollId) {
      try {
        if (!S.connected) await loadState();
        S.connected = true; $("banner").hidden = true; updateState();
        const r = await api(`/api/events?since=${S.seq}&wait=25`, { timeout: 40000 });
        if (myId !== S.pollId) return;
        if (r.reset) { await loadState(); continue; }
        for (const ev of r.events || []) { try { handle(ev); } catch (e) { console.warn("event", ev.kind, e); } }
        if (typeof r.seq === "number") S.seq = r.seq;
        backoff = 1;
      } catch (e) {
        if (e instanceof Unpaired) return;
        if (myId !== S.pollId) return;
        S.connected = false; updateState();
        $("banner").hidden = false;
        await sleep(backoff * 1000);
        backoff = Math.min(30, backoff * 2);
      }
    }
  }
  function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

  // ------------------------------------------------------------ reminders -> phone notifications
  async function refreshReminders(force) {
    if (!bridge || !bridge.scheduleReminders || !S.token) return;
    if (!force && Date.now() - S.lastReminders < 9.5 * 60000) return;
    S.lastReminders = Date.now();
    try {
      const data = await api("/api/reminders");
      bridge.scheduleReminders(JSON.stringify(data));
    } catch (e) { /* next time */ }
  }

  // ------------------------------------------------------------ tabs
  function setTab(tab) {
    S.tab = tab;
    for (const b of document.querySelectorAll(".tab")) {
      const on = b.dataset.tab === tab; b.classList.toggle("on", on); b.setAttribute("aria-selected", on ? "true" : "false");
    }
    for (const [t, id] of [["chat", "p-chat"], ["mind", "p-mind"], ["mem", "p-mem"], ["brain", "p-brain"], ["more", "p-more"]]) $(id).hidden = t !== tab;
    $("app").classList.toggle("compact", tab !== "chat");
    setTimeout(() => face && face.resize(), 280);
    if (tab === "mind") loadMind();
    if (tab === "mem" && !S.memItems.length) loadMemories("");
    if (tab === "brain" && S.brainView !== $("brainView").value) loadBrain();
    if (tab === "chat") scrollDown(true);
  }

  // ------------------------------------------------------------ mind
  function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function when(t) {
    if (!t) return "";
    const d = typeof t === "number" ? new Date(t * 1000) : new Date(t);
    if (isNaN(d)) return String(t);
    const today = new Date();
    const same = d.toDateString() === today.toDateString();
    return same ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : d.toLocaleDateString([], { month: "short", day: "numeric" });
  }
  function card(title) { const c = el("div", "card"); c.appendChild(el("h3", "", title)); return c; }
  function bar(v, color) { const b = el("div", "bar"); const i = el("i"); i.style.width = Math.round(Math.max(0, Math.min(1, v)) * 100) + "%"; if (color) i.style.background = color; b.appendChild(i); return b; }
  async function loadMind() {
    const box = $("mind");
    if (!box.childElementCount) box.appendChild(el("p", "muted", "Loading..."));
    let m;
    try { m = await api("/api/mind"); } catch (e) { if (!(e instanceof Unpaired)) { box.textContent = ""; box.appendChild(el("p", "locked", "Couldn't load his mind. Is your PC on?")); } return; }
    box.textContent = "";
    if (m.locked) { box.appendChild(el("p", "locked", "🔒 His mind is locked with your PIN — open it on the PC.")); return; }
    if (m.guest) { box.appendChild(el("p", "locked", "Guest mode is on, so his mind stays private right now.")); return; }
    if (m.age_days !== undefined || m.stage) box.appendChild(el("p", "muted small", `${S.name} is ${m.age_days || "?"} days old${m.stage ? " · " + m.stage : ""}.`));
    const f = m.feelings || {};
    if (Object.keys(f).length) {
      const c = card("How he feels"); const g = el("div", "bars");
      const colors = { happiness: "#FFD166", energy: "#FF8A3D", loneliness: "#7A9CC6", irritation: "#FF6B6B", curiosity: "#B892FF", affection: "#FF7FA8" };
      for (const [k, v] of Object.entries(f)) { if (typeof v !== "number") continue; g.appendChild(el("span", "", k)); g.appendChild(bar(v, colors[k])); }
      c.appendChild(g); box.appendChild(c);
    }
    const lists = [["thoughts", "What he's been thinking", (x) => [x.text, when(x.time) + (x.kind ? " · " + x.kind : "")]],
      ["journal", "His journal", (x) => [(x.title ? x.title + ": " : "") + (x.text || ""), x.date || ""]],
      ["dreams", "Dreams", (x) => [(x.title ? x.title + ": " : "") + (x.text || ""), when(x.time)]]];
    if (m.about_me) { const c = card("About me (in his words)"); c.appendChild(el("p", "", m.about_me)); box.appendChild(c); }
    for (const [key, title, fn] of lists) {
      const items = m[key] || [];
      if (!items.length) continue;
      const c = card(title); const ul = el("ul", "list");
      for (const x of items.slice(0, 40)) {
        const [text, meta] = fn(x); const li = el("li");
        if (meta) li.appendChild(el("span", "when", meta));
        li.appendChild(document.createTextNode(text));
        ul.appendChild(li);
      }
      c.appendChild(ul); box.appendChild(c);
    }
    if ((m.goals || []).length) {
      const c = card("His goals"); const ul = el("ul", "list");
      for (const gl of m.goals) {
        const li = el("li", "goal"); li.appendChild(el("span", "", gl.text || ""));
        if (typeof gl.progress === "number") li.appendChild(bar(gl.progress > 1 ? gl.progress / 100 : gl.progress));
        ul.appendChild(li);
      }
      c.appendChild(ul); box.appendChild(c);
    }
    if ((m.wonders || []).length) {
      const c = card("Things he wonders about"); const ul = el("ul", "list");
      for (const w of m.wonders) ul.appendChild(el("li", "", "? " + w));
      c.appendChild(ul); box.appendChild(c);
    }
    if (box.childElementCount === 0) box.appendChild(el("p", "locked", "Nothing in his mind to show yet."));
  }

  // ------------------------------------------------------------ memories
  async function loadMemories(q) {
    const list = $("memList");
    list.textContent = ""; list.appendChild(el("li", "muted", "Loading..."));
    let r;
    try { r = await api("/api/memories?limit=200&q=" + encodeURIComponent(q || "")); }
    catch (e) { if (!(e instanceof Unpaired)) { list.textContent = ""; list.appendChild(el("li", "", "Couldn't load his memories.")); } return; }
    list.textContent = "";
    if (r.locked) { list.appendChild(el("li", "", "🔒 His memories are locked with your PIN — open them on the PC.")); $("memCount").textContent = ""; return; }
    if (r.guest) { list.appendChild(el("li", "", "Guest mode is on, so his memories stay private right now.")); $("memCount").textContent = ""; return; }
    S.memItems = r.memories || [];
    $("memCount").textContent = `${r.count != null ? r.count : S.memItems.length} memories`;
    renderMemChips(); renderMemList();
  }
  function renderMemChips() {
    const box = $("memChips"); box.textContent = "";
    const cats = [...new Set(S.memItems.map((m) => m.category).filter(Boolean))];
    if (cats.length < 2) return;
    for (const c of ["", ...cats]) {
      const b = el("button", "chip" + (S.memCat === c ? " on" : ""), c ? c.replace(/_/g, " ") : "All");
      b.type = "button"; b.setAttribute("aria-pressed", S.memCat === c ? "true" : "false");
      b.onclick = () => { S.memCat = c; renderMemChips(); renderMemList(); };
      box.appendChild(b);
    }
  }
  function renderMemList() {
    const list = $("memList"); list.textContent = "";
    const items = S.memItems.filter((m) => !S.memCat || m.category === S.memCat);
    if (!items.length) { list.appendChild(el("li", "", "Nothing found.")); return; }
    for (const m of items) {
      const li = el("li"); li.appendChild(el("div", "", m.note || ""));
      const meta = el("div", "mem-meta");
      if (m.category) meta.appendChild(el("span", "cat", m.category.replace(/_/g, " ")));
      if (m.date) meta.appendChild(el("span", "", m.date));
      if (typeof m.strength === "number") {
        const s = el("span", "strength"); s.title = `How strong: ${Math.round(m.strength * 100)}%`;
        const i = el("i"); i.style.width = Math.round(Math.max(0, Math.min(1, m.strength)) * 100) + "%"; s.appendChild(i);
        meta.appendChild(s);
      }
      li.appendChild(meta); list.appendChild(li);
    }
  }

  // ------------------------------------------------------------ brain and pages (HTML from the PC, in a sandbox)
  async function loadBrain() {
    const view = $("brainView").value; S.brainView = view;
    const msg = $("brainMsg"); msg.hidden = false; msg.textContent = "Loading his brain...";
    try {
      const r = await api("/api/brain?view=" + encodeURIComponent(view), { raw: true, timeout: 30000 });
      const html = await r.text();
      if (html.trim().startsWith("{")) {
        const j = JSON.parse(html);
        msg.textContent = j.locked ? "🔒 His brain is locked with your PIN — open it on the PC." : j.guest ? "Guest mode is on, so his brain stays private." : "Couldn't load his brain.";
        $("brainFrame").srcdoc = ""; return;
      }
      $("brainFrame").srcdoc = html; msg.hidden = true;
    } catch (e) { if (!(e instanceof Unpaired)) msg.textContent = "Couldn't load his brain. Is your PC on?"; S.brainView = ""; }
  }
  function buildPages() {
    const box = $("pageList");
    for (const [key, label] of PAGES) {
      const b = el("button", "", label); b.type = "button"; b.onclick = () => openPage(key, label); box.appendChild(b);
    }
  }
  async function openPage(key, label) {
    $("moreHome").hidden = true; $("pageView").hidden = false; $("p-more").classList.add("viewing");
    $("pageTitle").textContent = label;
    const msg = $("pageMsg"); msg.hidden = false; msg.textContent = "Loading...";
    $("pageFrame").srcdoc = "";
    try {
      const r = await api("/api/page/" + encodeURIComponent(key), { raw: true, timeout: 30000 });
      let html = await r.text();
      if (html.trim().startsWith("{")) {
        const j = JSON.parse(html);
        msg.textContent = j.locked ? "🔒 Locked with your PIN — open it on the PC." : j.guest ? "Guest mode is on, so this stays private." : "Couldn't load this page.";
        return;
      }
      html = html.replace(/<nav>[\s\S]*?<\/nav>/i, "");      // its links point at other files on the PC
      $("pageFrame").srcdoc = html; msg.hidden = true;
    } catch (e) { if (!(e instanceof Unpaired)) msg.textContent = "Couldn't load this page. Is your PC on?"; }
  }
  function closePage() { $("pageView").hidden = true; $("moreHome").hidden = false; $("p-more").classList.remove("viewing"); $("pageFrame").srcdoc = ""; }

  // ------------------------------------------------------------ settings
  function setHear(v) {
    S.hear = !!v; saveHear(S.hear);
    $("hear").setAttribute("aria-pressed", S.hear ? "true" : "false");
    $("hear").textContent = S.hear ? "🔊 Hear him on this phone" : "🔇 Text only";
    $("hear2").checked = S.hear;
    if (!S.hear) stopAudio();
  }
  async function unpair() {
    try { await api("/api/unpair", { method: "POST", json: {} }); } catch (e) { /* forget it anyway */ }
    S.token = ""; setToken(""); S.pollId++; S.polling = false;
    showPair("Unpaired. Get a new code from your PC to pair again.");
  }

  // ------------------------------------------------------------ start
  async function boot() {
    showApp();
    S.connected = false; updateState();
    if (!chat().childElementCount) addLine("line-note", `Connected to ${S.name} on your PC. Everything he remembers stays there.`);
    pollLoop();
    refreshReminders(true);
  }

  function wire() {
    $("pairForm").addEventListener("submit", pair);
    $("code").addEventListener("input", (e) => { e.target.value = e.target.value.replace(/\D/g, "").slice(0, 6); if (e.target.value.length === 6) $("pairBtn").focus(); });
    $("sendForm").addEventListener("submit", send);
    $("yes").onclick = () => answer(true);
    $("no").onclick = () => answer(false);
    $("stop").onclick = async () => { stopAudio(); try { await api("/api/stop", { method: "POST", json: {} }); } catch (e) { /* fine */ } };
    $("hear").onclick = () => setHear(!S.hear);
    $("hear2").onchange = (e) => setHear(e.target.checked);
    $("jump").onclick = () => { S.stickToBottom = true; scrollDown(true); };
    chat().addEventListener("scroll", () => { S.stickToBottom = nearBottom(); if (S.stickToBottom) $("jump").hidden = true; });
    for (const b of document.querySelectorAll(".tab")) b.onclick = () => setTab(b.dataset.tab);
    $("mindRefresh").onclick = loadMind;
    $("memForm").addEventListener("submit", (e) => { e.preventDefault(); S.memCat = ""; loadMemories($("memQ").value.trim()); });
    $("brainView").onchange = loadBrain;
    $("pageBack").onclick = closePage;
    $("unpair").onclick = unpair;
    $("testNotify").onclick = () => {
      if (bridge && bridge.notify) { try { bridge.notify(S.name, "This is how his reminders will look."); toast("Sent a test notification."); } catch (e) { toast("Notifications didn't work."); } }
      else toast("Notifications only work in the Max app (not in a browser).");
    };
    const canChange = !!(bridge && bridge.changeAddress);
    $("changeAddr").hidden = !canChange; $("changeAddr2").hidden = !canChange;
    const change = () => { try { bridge.changeAddress(); } catch (e) { /* fine */ } };
    $("changeAddr").onclick = change; $("changeAddr2").onclick = change;
    document.addEventListener("pointerdown", unlockAudio, { once: true });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { refreshReminders(false); if (face) face.start(); } });
    setInterval(() => refreshReminders(false), 10 * 60000);
    buildPages();
    setupMic();
    setHear(loadHear());
  }

  wire();
  S.token = getToken();
  if (S.token) boot(); else showPair("");
})();
