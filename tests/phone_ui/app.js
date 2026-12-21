/* Max on your phone: talks to PC Max's phone link (see CONTRACT.md). Nothing about him is stored here:
   only the pairing token (and whether you want to hear him on the phone). */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const TOKEN_KEY = "maxphone.token", HEAR_KEY = "maxphone.hear";
  const PAGES = [["stats", "Stats"], ["personality", "Personality"], ["timeline", "Timeline"], ["people", "People"],
    ["topics", "Topics"], ["today", "Today"], ["privacy", "Privacy"], ["calendar", "Calendar"], ["music", "Music"],
    ["whats_new", "What's new"]];
  const MOOD_WORDS = { calm: "calm", happy: "happy", excited: "excited", love: "feeling the love", sad: "a bit sad",
    surprised: "surprised", confused: "confused", annoyed: "a little annoyed", mad: "grumpy", smug: "feeling smug" };

  const S = {
    token: "", seq: 0, name: "Max", user: "", mood: "calm", busy: false, speaking: false, asleep: false,
    listening: false, connected: false, polling: false, pollId: 0, pollCtrl: null, needSeq: true, boot: "", hear: true,
    maxBubble: null, echo: new Map(), heard: new Map(), audioQ: [], audioCtrl: null, playing: false, hush: false,
    confirm: null, answering: false, tab: "chat", memCat: "", memItems: [], brainView: "", stickToBottom: true,
    lastReminders: 0, recording: false,
  };
  let face = null, pairFace = null;

  // ------------------------------------------------------------ the Max app's bridge (see BRIDGE_V2.md)
  //  legacy: window.MaxPhone has getToken(), setToken(), ... (old WebViews: addJavascriptInterface)
  //  v2:     window.MaxPhone only has postMessage(); every call is a JSON message, the app answers with "message" events
  //  none:   a plain phone browser (text only, no mic, no notifications)
  const B = (function () {
    const raw = window.MaxPhone || null;
    const mode = !raw ? "none" : typeof raw.getToken === "function" ? "legacy"
      : typeof raw.postMessage === "function" ? "v2" : "none";
    const v2 = mode === "v2", legacy = mode === "legacy";
    const V2_OPS = ["setToken", "changeAddress", "startRecording", "stopRecording", "scheduleReminders", "notify", "vibrate"];
    const waiting = new Map();              // notify id -> function(reply)
    let token = "", address = "", helloDone = !v2, helloWaiter = null, nextId = 0;
    const b = { mode, lateToken: null };

    function post(msg) { try { raw.postMessage(JSON.stringify(msg)); return true; } catch (e) { return false; } }
    function legacyCall(fn) { if (!legacy) return false; try { fn(); return true; } catch (e) { return false; } }
    function onMessage(e) {
      let m = null;
      try { const d = e && typeof e === "object" && "data" in e ? e.data : e; m = typeof d === "string" ? JSON.parse(d) : d; } catch (err) { return; }
      if (!m || typeof m !== "object") return;
      if (m.type === "hello") {
        if (m.address) address = String(m.address);
        const t = typeof m.token === "string" ? m.token : "";
        if (!helloDone) { token = t; helloDone = true; if (helloWaiter) helloWaiter(); }
        else if (t && !token) { token = t; if (b.lateToken) b.lateToken(t); }      // came after we stopped waiting
      } else if (m.type === "notify" && m.id != null) {
        const fn = waiting.get(String(m.id));
        if (fn) { waiting.delete(String(m.id)); fn(m); }
      }
    }
    if (v2) {   // the app may deliver a reply to both of these; handling one twice is harmless
      try { if (typeof raw.addEventListener === "function") raw.addEventListener("message", onMessage); } catch (e) { /* fine */ }
      try { raw.onmessage = onMessage; } catch (e) { /* fine */ }
    }

    b.has = (op) => v2 ? V2_OPS.includes(op) : legacy && typeof raw[op] === "function";
    b.ready = function () {        // v2: ask the app for the saved token and address (up to 2 s)
      if (helloDone) return Promise.resolve();
      return new Promise((resolve) => {
        let timer = 0;
        helloWaiter = () => { helloWaiter = null; helloDone = true; clearTimeout(timer); resolve(); };
        timer = setTimeout(() => { if (helloWaiter) helloWaiter(); }, 2000);
        if (!post({ op: "hello" }) && helloWaiter) helloWaiter();
      });
    };
    b.getToken = function () {     // null: the app doesn't keep it here
      if (v2) return token;
      if (legacy) { try { return raw.getToken() || ""; } catch (e) { return null; } }
      return null;
    };
    b.setToken = function (t) {    // false: the app doesn't keep it here
      t = t || "";
      if (v2) { token = t; post({ op: "setToken", token: t }); return true; }
      return typeof (raw && raw.setToken) === "function" && legacyCall(() => raw.setToken(t));
    };
    b.getAddress = function () {
      if (v2) return address;
      if (legacy && typeof raw.getAddress === "function") { try { return String(raw.getAddress() || ""); } catch (e) { return ""; } }
      return "";
    };
    b.changeAddress = () => v2 ? post({ op: "changeAddress" }) : legacyCall(() => raw.changeAddress());
    b.startRecording = () => v2 ? post({ op: "startRecording" }) : legacyCall(() => raw.startRecording());
    b.stopRecording = (send) => v2 ? post({ op: "stopRecording", send: !!send }) : legacyCall(() => raw.stopRecording(!!send));
    b.scheduleReminders = (json) => v2 ? post({ op: "scheduleReminders", json }) : legacyCall(() => raw.scheduleReminders(json));
    b.vibrate = (ms) => v2 ? post({ op: "vibrate", ms }) : legacyCall(() => raw.vibrate(ms));
    // Resolves to {ok:true} or {ok:false, reason:"off"} (the app's answer, v2 only), {ok:null} (nothing to wait for:
    // legacy, wait=false, or no answer within 3 s), or {ok:false, reason:"error"} (the call itself failed).
    b.notify = function (title, text, wait) {
      title = String(title || ""); text = String(text || "");
      if (!v2) return Promise.resolve(legacyCall(() => raw.notify(title, text)) ? { ok: null } : { ok: false, reason: "error" });
      const id = "n" + (++nextId) + "." + Date.now().toString(36);
      if (!wait) return Promise.resolve(post({ op: "notify", title, text, id }) ? { ok: null } : { ok: false, reason: "error" });
      return new Promise((resolve) => {
        const timer = setTimeout(() => { waiting.delete(id); resolve({ ok: null, reason: "no answer" }); }, 3000);
        waiting.set(id, (m) => { clearTimeout(timer); resolve({ ok: m.ok === true ? true : m.ok === false ? false : null, reason: String(m.reason || "") }); });
        if (!post({ op: "notify", title, text, id })) { clearTimeout(timer); waiting.delete(id); resolve({ ok: false, reason: "error" }); }
      });
    };
    return b;
  })();

  // ------------------------------------------------------------ storage
  function getToken() {
    const t = B.getToken();
    if (t !== null) return t;
    try { return localStorage.getItem(TOKEN_KEY) || ""; } catch (e) { return ""; }
  }
  function setToken(t) {
    if (B.setToken(t)) return;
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
    const token = S.token;
    if (token) headers.Authorization = "Bearer " + token;
    let body = opts.body;
    if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.json); }
    const ctrl = new AbortController();
    if (opts.onCtrl) opts.onCtrl(ctrl);            // lets the caller abort it (the event poll, his voice clips)
    const timer = setTimeout(() => ctrl.abort(), opts.timeout || 15000);
    let r;
    try {
      r = await fetch(path, { method: opts.method || (body !== undefined ? "POST" : "GET"), headers, body, signal: ctrl.signal, cache: "no-store" });
    } finally { clearTimeout(timer); }
    if (r.status === 401) { if (token && token === S.token) forgetPairing(); throw new Unpaired("unpaired"); }   // a late 401 for an old token can't unpair a new one
    if (opts.raw) { if (!r.ok) throw new Error("HTTP " + r.status); return r; }
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) { const err = new Error((data && data.error) || ("HTTP " + r.status)); err.status = r.status; err.data = data; throw err; }
    return data || {};
  }

  function forgetPairing(msg) {
    S.token = ""; setToken("");
    stopPolling();
    stopAudio(); setConfirm(null);
    showPair(msg || "This phone isn't paired anymore. Get a new code from your PC.");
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
    const ctrl = new AbortController(), timer = setTimeout(() => ctrl.abort(), 15000);   // an unreachable PC can hang for minutes
    try {
      const r = await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, device: deviceName() }), signal: ctrl.signal, cache: "no-store" });
      const data = await r.json().catch(() => ({}));
      if (r.status === 429) throw new Error("Too many tries. Wait a few minutes, then get a new code.");
      if (!r.ok || !data.token) throw new Error(data.error === "wrong code" ? "That code didn't work. Check it on your PC (codes last 5 minutes)." : (data.error || "Pairing didn't work."));
      S.token = data.token; setToken(data.token);
      if (data.name) S.name = data.name;
      if (data.user) S.user = data.user;
      $("code").value = "";
      boot();
    } catch (e) {
      $("pairMsg").textContent = e.message && e.message !== "Failed to fetch" && e.name !== "AbortError" && e.name !== "TypeError"
        ? e.message : "Can't reach your PC. Is Max running with phone link on?";
    } finally { clearTimeout(timer); $("pairBtn").disabled = false; }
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
  // takeSeq: start the event feed from the PC's newest event (first load, or after a reset). Otherwise keep our place,
  // so a reconnect replays what was said while we were away.
  async function loadState(takeSeq) {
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
    if (takeSeq) {
      if (typeof s.seq === "number") S.seq = s.seq;
      S.boot = typeof s.boot === "string" ? s.boot : "";    // older PCs don't send it
    }
    updateState();
    const addr = B.getAddress();
    $("info").textContent = `Connected to ${S.name} on your PC` + (addr ? ` (${addr})` : "") + ".";
    return s;
  }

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
  // What you say on the phone is shown right away; the PC then sends it back as a "you" event (and a "transcript" for
  // voice). Each local copy hides exactly one copy from the PC, however late it comes (a reconnect replays the feed),
  // so the same words typed on the PC later still show up.
  const ECHO_MS = 10 * 60000;
  function expectEcho(text, n) {
    const k = norm(text), now = Date.now();
    if (!k) return;
    for (const [key, list] of S.echo) if (!list.length || now - list[list.length - 1] > ECHO_MS) S.echo.delete(key);
    const list = S.echo.get(k) || [];
    for (let i = 0; i < n; i++) list.push(now);
    S.echo.set(k, list);
  }
  function takeEcho(text) {
    const k = norm(text), list = S.echo.get(k), now = Date.now();
    if (!list) return false;
    while (list.length && now - list[0] > ECHO_MS) list.shift();
    const hit = list.length > 0;
    if (hit) list.shift();
    if (!list.length) S.echo.delete(k);
    return hit;
  }
  function heardVoice(text) {        // a "transcript" event: you said this into the phone's mic
    if (takeEcho(text)) return;      // the voice result already showed it
    addYou(text); expectEcho(text, 1);                 // its "you" copy comes next
    const now = Date.now();
    for (const [key, t] of S.heard) if (now - t > ECHO_MS) S.heard.delete(key);
    S.heard.set(norm(text), now);
  }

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
    S.hush = false;
    expectEcho(text, 1); addYou(text);
    try { await api("/api/say", { json: { text, audio: S.hear } }); }
    catch (e) {
      if (e instanceof Unpaired) return;
      takeEcho(text);                                    // the PC didn't get it, so no copy is coming
      addLine("line-note", "That didn't reach your PC. Try again in a moment.");
      if (!input.value) input.value = text;              // (don't overwrite what you typed since)
    }
  }

  // ------------------------------------------------------------ voice (only in the app)
  function setupMic() {
    if (!B.has("startRecording")) return;
    const mic = $("mic"); mic.hidden = false;
    const start = (e) => {
      e.preventDefault();
      if (S.recording || mic.classList.contains("busy")) return;
      unlockAudio();
      if (!B.startRecording()) { hint("The mic didn't start."); return; }
      S.recording = true; S.hush = false; mic.classList.add("rec"); hint("Listening... let go to send"); updateState();
      B.vibrate(20);
      try { mic.setPointerCapture(e.pointerId); } catch (err) { /* fine */ }
    };
    const stop = (e) => {
      if (e) e.preventDefault();
      if (!S.recording) return;
      S.recording = false; mic.classList.remove("rec"); mic.classList.add("busy"); hint("Sending..."); updateState();
      if (!B.stopRecording(!!S.hear)) { mic.classList.remove("busy"); hint("The mic didn't work."); }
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
    const k = norm(text), t = S.heard.get(k);
    if (t && Date.now() - t < ECHO_MS) { S.heard.delete(k); return; }   // its "transcript" event already showed it
    addYou(text); expectEcho(text, 2);                                  // hide the "transcript" and "you" copies
  };

  // ------------------------------------------------------------ audio
  let audioUnlocked = false;
  function unlockAudio() {
    if (audioUnlocked) return;
    audioUnlocked = true;
    if (S.playing) return;             // already allowed (the app needs no tap): don't cut off the clip that's playing
    const p = $("player");
    try {   // a tiny silent clip, so the browser allows his voice later
      p.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
      const pr = p.play(); if (pr && pr.catch) pr.catch(() => { /* fine */ });
    } catch (e) { /* fine */ }
  }
  // S.hush: you tapped Stop. Clips of that reply that are still on their way are dropped too; the PC only sends
  // audio for replies to the phone, so the next thing you say or record on the phone turns it off again.
  let audioGen = 0;                    // bumped by stopAudio(): a clip from an older generation never plays
  function queueAudio(clip) {
    if (!S.hear || S.hush) return;
    S.audioQ.push(clip);
    if (!S.playing) playNext();
  }
  async function playNext() {
    const clip = S.audioQ.shift();
    if (!clip) { S.playing = false; if (face) face.stopAudio(); updateState(); return; }
    const gen = audioGen;
    S.playing = true; updateState();
    const player = $("player");
    let url = "";
    try {
      const r = await api("/api/audio/" + encodeURIComponent(clip.id), { raw: true, timeout: 20000, onCtrl: (c) => { S.audioCtrl = c; } });
      const blob = await r.blob();
      if (gen !== audioGen || !S.hear || S.hush) throw new Error("stopped");     // Stop / Text only while it downloaded
      url = URL.createObjectURL(blob);
      player.src = url;
      face.playAudio(player, clip.levels || [], clip.step || 0.03, clip.text || "");
      await new Promise((resolve) => {
        const done = () => { player.onended = player.onerror = null; resolve(); };
        player.onended = done; player.onerror = done;
        const p = player.play();
        if (p && p.catch) p.catch((err) => {
          if (err && err.name === "NotAllowedError" && !S._soundNote) { S._soundNote = true; addLine("line-note", "Tap anywhere to let his voice play."); }
          done();                      // (an AbortError here just means Stop paused it)
        });
      });
    } catch (e) { /* skip this clip */ }
    finally { S.audioCtrl = null; if (url) URL.revokeObjectURL(url); }
    if (face) face.stopAudio();
    playNext();
  }
  function stopAudio() {
    audioGen++;
    S.audioQ = [];
    const c = S.audioCtrl; S.audioCtrl = null;
    if (c) { try { c.abort(); } catch (e) { /* fine */ } }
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
  // The answer carries the question you saw, so a stale box can't answer a newer question (the PC says 409 "stale").
  // The box only closes once the PC has the answer; if it didn't get there you can tap again.
  async function answer(yes) {
    const q = S.confirm;
    if (!q || S.answering) return;
    S.answering = true; $("yes").disabled = true; $("no").disabled = true;
    try {
      await api("/api/answer", { json: { yes: !!yes, q }, timeout: 15000 });   // (the PC gives up after 10 s with a 503)
      if (S.confirm === q) setConfirm(null);          // (a newer question may have come in meanwhile)
    } catch (e) {
      if (e instanceof Unpaired) return;
      if (e.status === 409) {
        const now = e.data && e.data.confirm ? String(e.data.confirm) : null;
        setConfirm(now);
        addLine("line-note", now ? "That question changed — check it again." : "That question isn't waiting anymore, so nothing was answered.");
      } else {      // network trouble, or 503 (the PC couldn't check in time): nothing was answered
        addLine("line-note", e.status ? "Your PC couldn't take that answer just now. Tap Yes or No again."
          : "Your answer didn't reach your PC. Tap Yes or No again.");
      }
    } finally { S.answering = false; $("yes").disabled = false; $("no").disabled = false; }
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
      case "you": if (d && !takeEcho(d)) addYou(String(d)); break;
      case "transcript": if (d) heardVoice(String(d)); break;
      case "max_piece": maxPiece(String(d || "")); break;
      case "max_break": S.maxBubble = null; break;
      case "tool": S.maxBubble = null; addLine("line-tool", String(d)); break;
      case "note": S.maxBubble = null; addLine("line-note", String(d)); break;
      case "chapter": S.maxBubble = null; addLine("chapter", String(d)); break;
      case "mood": S.mood = String(d || "calm"); face.setMood(S.mood); updateState(); break;
      case "busy": S.busy = !!d; updateState(); break;
      case "speaking": S.speaking = !!d; updateState(); break;
      case "asleep": S.asleep = !!d; updateState(); break;
      case "listening": S.listening = !!d; updateState(); break;
      case "thought_bubble": if (d) showThought(String(d), 7); break;
      case "saving": face.flashSave(); break;
      case "express": if (Array.isArray(d)) face.express(d[0], d[1]); else face.express(d, 3); break;
      case "confirm": setConfirm(d ? String(d) : null); break;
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
    B.vibrate(300);
    if (document.hidden && B.has("notify")) B.notify(S.name, text);   // keep "Reminder: X": the app matches it to its own alarm
    refreshReminders(true);
  }
  let stateTimer = 0;
  function settingChanged(d) {
    const key = Array.isArray(d) ? d[0] : "";
    if (/ACCESSORY|EYE_COLOR|HEAD_STYLE|FACE_COLOR|NIGHT_DIM|PRIVATE_MODE|GUEST_MODE|KID_SAFE|SAFE_MODE|FOCUS_MODE|LOCK_MIND/.test(String(key))) {
      clearTimeout(stateTimer); stateTimer = setTimeout(() => loadState().catch(() => {}), 400);
    }
  }

  // The event feed. S.seq is the last event we handled; it only moves forward by handling events (or on a reset), so a
  // reconnect picks up exactly where we left off and the PC replays the rest. Starting a new loop (pollId) ends the old one.
  async function pollLoop(refresh) {
    const myId = ++S.pollId;
    S.polling = true;
    let backoff = 1;
    const live = () => S.polling && myId === S.pollId;
    while (live()) {
      try {
        if (!S.connected || refresh) {
          await loadState(S.needSeq);
          if (!live()) return;
          S.needSeq = false; refresh = false;
        }
        S.connected = true; $("banner").hidden = true; updateState();
        const since = S.seq;
        const r = await api(`/api/events?since=${since}&wait=25` + (S.boot ? "&boot=" + encodeURIComponent(S.boot) : ""),
          { timeout: 40000, onCtrl: (c) => { S.pollCtrl = c; } });
        if (!live()) return;
        if (r.reset || (typeof r.seq === "number" && r.seq < since)) { await resync(r, since); if (!live()) return; continue; }
        let last = since;
        for (const ev of r.events || []) {
          if (typeof ev.seq === "number") { if (ev.seq <= last) continue; last = ev.seq; }    // never handle one twice
          try { handle(ev); } catch (e) { console.warn("event", ev.kind, e); }
        }
        S.seq = typeof r.seq === "number" ? Math.max(last, r.seq) : last;
        backoff = 1;
      } catch (e) {
        if (e instanceof Unpaired) return;
        if (!live()) return;
        S.connected = false; updateState();
        $("banner").hidden = false;
        await sleep(backoff * 1000);
        backoff = Math.min(30, backoff * 2);
      }
    }
  }
  // {"reset":true}, or the PC's seq went back. If the PC started over (its boot id changed, or its seq is behind ours:
  // Max restarted, or the link was turned off and on), everything it has is new to us, so read its feed from the start.
  // If that is incomplete too, or we were just too far behind, it says reset (again): carry on from its newest event.
  // Either way the half-shown reply is closed: new words go in a new bubble.
  async function resync(r, since) {
    S.maxBubble = null;
    const s = await loadState(false);
    const boot = typeof s.boot === "string" ? s.boot : "";
    const restarted = !!(boot && S.boot && boot !== S.boot) || (typeof r.seq === "number" && r.seq < since);
    S.boot = boot;
    if (restarted) { S.seq = 0; return; }
    if (typeof s.seq === "number") S.seq = s.seq;
    addLine("line-note", "Some of what happened while you were away couldn't be loaded.");
  }
  function stopPolling() {
    S.pollId++; S.polling = false;
    const c = S.pollCtrl; S.pollCtrl = null;
    if (c) { try { c.abort(); } catch (e) { /* fine */ } }
  }
  // Back from the background (the app's onResume, the tab shown again, the network back): the old long-poll may be
  // stuck on a dead socket or in a long backoff sleep, so drop it and ask again right away, with fresh state.
  let lastWake = 0;
  function wake() {
    if (!S.token || $("app").hidden) return;
    const now = Date.now();
    if (now - lastWake < 1000) return;        // onResume and visibilitychange usually come together
    lastWake = now;
    refreshReminders(false);
    if (face) face.start();
    stopPolling();
    pollLoop(true);
  }
  window.maxAppResumed = wake;
  function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

  // ------------------------------------------------------------ reminders -> phone notifications
  async function refreshReminders(force) {
    if (!B.has("scheduleReminders") || !S.token) return;
    if (!force && Date.now() - S.lastReminders < 9.5 * 60000) return;
    S.lastReminders = Date.now();
    try {
      const data = await api("/api/reminders");
      B.scheduleReminders(JSON.stringify(data));
    } catch (e) { S.lastReminders = 0; }      // try again on the next resume / timer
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
    if (!S.hear) { stopAudio(); updateState(); }
  }
  async function unpair() {
    stopPolling();
    try { await api("/api/unpair", { method: "POST", json: {} }); } catch (e) { /* forget it anyway */ }
    forgetPairing("Unpaired. Get a new code from your PC to pair again.");
  }

  // ------------------------------------------------------------ start
  function boot() {
    showApp();
    S.connected = false; S.needSeq = true; S.maxBubble = null; S.hush = false; updateState();
    if (!chat().childElementCount) addLine("line-note", `Connected to ${S.name} on your PC. Everything he remembers stays there.`);
    pollLoop();
    refreshReminders(true);
  }
  async function testNotify() {
    if (!B.has("notify")) { toast("Notifications only work in the Max app (not in a browser)."); return; }
    const btn = $("testNotify");
    if (btn.disabled) return;
    btn.disabled = true;
    try {
      const r = await B.notify(S.name, "This is how his reminders will look.", true);
      if (r.ok === false && r.reason === "error") toast("Notifications didn't work.");
      else if (r.ok === false) toast("Notifications are off for Max. Turn them on in Android Settings > Apps > Max > Notifications.", 9);
      else if (r.ok === null && B.mode === "v2") toast("Sent a test notification. If you don't see it, check that notifications are on for Max in Android settings.", 9);
      else toast("Sent a test notification.");
    } finally { btn.disabled = false; }
  }

  function wire() {
    $("pairForm").addEventListener("submit", pair);
    $("code").addEventListener("input", (e) => { e.target.value = e.target.value.replace(/\D/g, "").slice(0, 6); if (e.target.value.length === 6) $("pairBtn").focus(); });
    $("sendForm").addEventListener("submit", send);
    $("yes").onclick = () => answer(true);
    $("no").onclick = () => answer(false);
    $("stop").onclick = async () => {
      S.hush = true; stopAudio(); updateState();
      try { await api("/api/stop", { method: "POST", json: {} }); } catch (e) { /* fine */ }
    };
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
    $("testNotify").onclick = testNotify;
    const canChange = B.has("changeAddress");
    $("changeAddr").hidden = !canChange; $("changeAddr2").hidden = !canChange;
    const change = () => B.changeAddress();
    $("changeAddr").onclick = change; $("changeAddr2").onclick = change;
    document.addEventListener("pointerdown", unlockAudio, { once: true });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) wake(); });
    window.addEventListener("online", wake);
    setInterval(() => refreshReminders(false), 10 * 60000);
    buildPages();
    setupMic();
    setHear(loadHear());
  }

  wire();
  // v2: the app answers "hello" with the saved token. If it answers after we gave up (2 s), pick the token up then.
  B.lateToken = (t) => { if (!S.token && !$("pair").hidden && !$("pairBtn").disabled) { S.token = t; $("pairMsg").textContent = ""; boot(); } };
  B.ready().then(() => {
    S.token = getToken();
    if (S.token) boot(); else showPair("");
  });
})();
