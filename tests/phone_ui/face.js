/* Max's face for the phone: a port of the RobotHead drawing from PC Max (assistant/app.py).
   Same shapes, same colors, same expressions, drawn on a <canvas>. Units: u = height / 80 (like the PC). */
(function () {
  "use strict";

  const BG = "#0E1014";
  const STATE_COLOR = {
    listening: "#4F8CFF", hearing: "#86B4FF", thinking: "#A77BFF", speaking: "#2FD3A7",
    sleeping: "#394050", off: "#394050", connecting: "#5F6779", error: "#FF6B6B",
  };
  const MOOD_TINT = {
    happy: ["#7CF2C9", 0.35], excited: ["#FFC233", 0.85], sad: ["#7A9CC6", 0.55],
    love: ["#FF7FA8", 0.8], confused: ["#C6B3FF", 0.35], smug: ["#C6A0FF", 0.55],
  };
  const HEAD = "#E2E9F1", METAL = "#AEBBCB", SCREEN = "#131923", BLUSH = "#FF7FA8", ANGRY = "#FF4747";
  const MUTED = "#8B91A1";
  const SHELLS = {
    white: HEAD, silver: "#C3CCD8", black: "#3A4150", mint: "#BFF5E2", pink: "#FFD3E3",
    sky: "#CFE6FF", gold: "#FFE8A3", lilac: "#E3D7FF",
  };
  const HEAD_STYLES = { classic: [31.0, 24.5, 13.0], round: [29.0, 26.0, 22.0], boxy: [31.5, 24.0, 5.0], tall: [27.5, 27.5, 12.0] };
  const EYE_COLORS = {
    teal: "#2FD3A7", blue: "#5FA8FF", purple: "#B892FF", pink: "#FF7FA8", gold: "#FFC861",
    green: "#6EE07A", red: "#FF6B6B", white: "#F2F5F9",
  };
  const MOODS = ["calm", "happy", "excited", "love", "sad", "surprised", "confused", "annoyed", "mad", "smug"];

  function hex(c) { return [parseInt(c.slice(1, 3), 16), parseInt(c.slice(3, 5), 16), parseInt(c.slice(5, 7), 16)]; }
  function blend(c1, c2, t) {
    t = Math.max(0, Math.min(1, t));
    const a = hex(c1), b = hex(c2);
    return "#" + a.map((x, i) => Math.round(x + (b[i] - x) * t).toString(16).padStart(2, "0")).join("");
  }
  function isHex(c) { return typeof c === "string" && /^#[0-9a-fA-F]{6}$/.test(c); }

  // path helpers ---------------------------------------------------------
  function roundedPath(g, x1, y1, x2, y2, r) {
    r = Math.max(0.5, Math.min(r, (x2 - x1) / 2, (y2 - y1) / 2));
    g.beginPath();
    g.moveTo(x1 + r, y1);
    g.arcTo(x2, y1, x2, y2, r);
    g.arcTo(x2, y2, x1, y2, r);
    g.arcTo(x1, y2, x1, y1, r);
    g.arcTo(x1, y1, x2, y1, r);
    g.closePath();
  }
  function fillRounded(g, x1, y1, x2, y2, r, fill) { roundedPath(g, x1, y1, x2, y2, r); g.fillStyle = fill; g.fill(); }
  function oval(g, x1, y1, x2, y2, fill) {
    const rx = Math.abs(x2 - x1) / 2, ry = Math.abs(y2 - y1) / 2;
    if (rx < 0.05 || ry < 0.05) return;
    g.beginPath();
    g.ellipse((x1 + x2) / 2, (y1 + y2) / 2, rx, ry, 0, 0, Math.PI * 2);
    g.fillStyle = fill; g.fill();
  }
  function ovalStroke(g, x1, y1, x2, y2, stroke, w) {
    const rx = Math.abs(x2 - x1) / 2, ry = Math.abs(y2 - y1) / 2;
    if (rx < 0.05 || ry < 0.05) return;
    g.beginPath();
    g.ellipse((x1 + x2) / 2, (y1 + y2) / 2, rx, ry, 0, 0, Math.PI * 2);
    g.strokeStyle = stroke; g.lineWidth = w; g.stroke();
  }
  // a Tk-style arc: start/extent in degrees, counter-clockwise from 3 o'clock (y up)
  function tkArc(g, x1, y1, x2, y2, start, extent) {
    const rx = Math.abs(x2 - x1) / 2, ry = Math.abs(y2 - y1) / 2;
    if (rx < 0.05 || ry < 0.05) return false;
    const a0 = -(start + extent) * Math.PI / 180, a1 = -start * Math.PI / 180;
    g.beginPath();
    g.ellipse((x1 + x2) / 2, (y1 + y2) / 2, rx, ry, 0, a0, a1, false);
    return true;
  }
  function arcStroke(g, x1, y1, x2, y2, start, extent, stroke, w) {
    if (!tkArc(g, x1, y1, x2, y2, start, extent)) return;
    g.strokeStyle = stroke; g.lineWidth = w; g.lineCap = "round"; g.stroke();
  }
  function poly(g, pts, fill) {
    g.beginPath();
    g.moveTo(pts[0], pts[1]);
    for (let i = 2; i < pts.length; i += 2) g.lineTo(pts[i], pts[i + 1]);
    g.closePath();
    g.fillStyle = fill; g.fill();
  }
  function line(g, pts, stroke, w, smooth) {
    g.beginPath();
    g.moveTo(pts[0], pts[1]);
    if (smooth && pts.length > 4) {
      for (let i = 2; i < pts.length - 2; i += 2) {
        const mx = (pts[i] + pts[i + 2]) / 2, my = (pts[i + 1] + pts[i + 3]) / 2;
        g.quadraticCurveTo(pts[i], pts[i + 1], mx, my);
      }
      g.lineTo(pts[pts.length - 2], pts[pts.length - 1]);
    } else {
      for (let i = 2; i < pts.length; i += 2) g.lineTo(pts[i], pts[i + 1]);
    }
    g.strokeStyle = stroke; g.lineWidth = w; g.lineCap = "round"; g.lineJoin = "round"; g.stroke();
  }
  function heartPts(cx, cy, size) {
    const pts = [];
    for (let k = 0; k < 28; k++) {
      const t = 2 * Math.PI * k / 28;
      const x = 16 * Math.pow(Math.sin(t), 3);
      const y = 13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t);
      pts.push(cx + x * size / 17, cy - y * size / 17);
    }
    return pts;
  }
  function sparklePts(cx, cy, r) {
    const k = 0.26;
    return [cx, cy - r, cx + r * k, cy - r * k, cx + r, cy, cx + r * k, cy + r * k,
      cx, cy + r, cx - r * k, cy + r * k, cx - r, cy, cx - r * k, cy - r * k];
  }
  function tearPts(x, y, r) {
    const pts = [x, y - 2.3 * r];
    for (let k = 0; k < 13; k++) {
      const a = (-30 + 240 * k / 12) * Math.PI / 180;
      pts.push(x + r * Math.cos(a), y + r * Math.sin(a));
    }
    return pts;
  }

  // rough mouth shapes from the words (like voicefx.viseme on the PC)
  function viseme(text, frac) {
    if (!text) return "";
    const letters = text.toLowerCase().replace(/[^a-z]/g, "");
    if (!letters.length) return "";
    const ch = letters[Math.max(0, Math.min(letters.length - 1, Math.floor(frac * letters.length)))];
    if ("ouw".includes(ch)) return "o";
    if ("eiy".includes(ch)) return "e";
    if ("mbp".includes(ch)) return "m";
    return "";
  }

  class MaxFace {
    constructor(canvas) {
      this.canvas = canvas;
      this.g = canvas.getContext("2d");
      this.state = "connecting";      // listening hearing thinking speaking sleeping off connecting error
      this.mood = "calm";
      this.energy = 0.7;
      this.rest = "calm";             // bright, calm, low, sleepy
      this.micLevel = 0;
      this.col = STATE_COLOR.connecting;
      this.open = 0;
      this.lookX = 0; this.lookY = 0; this.eyeScale = 1; this.lookSpeed = 0.12;
      this.nextBlink = now() + 2; this.blinkUntil = 0;
      this.anger = 0;
      this.saccade = [0, 0]; this.nextSaccade = 0;
      this.eyerollStart = -10;
      this.effect = ["", 0, 0];
      this.accessory = "none"; this.extraWear = []; this.eyeColor = ""; this.headStyle = "classic";
      this.shell = ""; this.nightDim = false; this.prop = ""; this.weatherFx = "";
      this.saveFlashUntil = 0;
      this.thoughtUntil = 0; this.thoughtText = "";
      this.talkTextUntil = 0;         // text-only talking (no audio)
      this.audio = null;              // {el: <audio>, levels, step, text}
      this.moodSeen = ""; this.moodSince = 0;
      this.nextYawn = now() + 25 + Math.random() * 45; this.yawnStart = 0;
      this.reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      this.weatherSeed = Array.from({ length: 16 }, () => [Math.random(), Math.random(), 0.6 + Math.random() * 0.8]);
      this.running = false;
      this._last = 0;
      this.inView = null;             // from the IntersectionObserver: false while the canvas isn't on screen
      this.resize();
      // Follow the canvas's own size: window "resize" fires while .face-wrap is still animating its height,
      // which left the bitmap at the old size (a squashed or stretched face) until the next resize.
      if (window.ResizeObserver) {
        new ResizeObserver(() => { this.resize(); if (this.inView === null && this.visible()) this.start(); }).observe(canvas);
      } else {
        window.addEventListener("resize", () => { this.resize(); setTimeout(() => this.resize(), 300); });
      }
      // Stop drawing while the canvas is hidden (the other screen, the face hidden while typing, scrolled away)
      // and start again by itself once it's back.
      if (window.IntersectionObserver) {
        new IntersectionObserver((entries) => {
          this.inView = entries[entries.length - 1].isIntersecting;
          if (this.inView) { this.resize(); this.start(); }
        }).observe(canvas);
      }
      document.addEventListener("visibilitychange", () => { if (!document.hidden) this.start(); });
    }

    resize() {
      const r = this.canvas.getBoundingClientRect();
      const dpr = Math.max(1, Math.min(3, window.devicePixelRatio || 1));
      this.cssW = Math.max(60, r.width || 300);
      this.cssH = Math.max(40, r.height || 220);
      this.dpr = dpr;
      const w = Math.round(this.cssW * dpr), h = Math.round(this.cssH * dpr);
      if (this.canvas.width !== w || this.canvas.height !== h) {   // setting the size clears the bitmap
        this.canvas.width = w; this.canvas.height = h;
        if (this.running) { try { this.draw(); } catch (e) { /* the loop will draw */ } }
      }
    }

    visible() {
      if (document.hidden || !this.canvas.isConnected) return false;
      if (this.inView !== null) return this.inView;
      return this.canvas.offsetParent !== null;     // no IntersectionObserver (yet): is it displayed at all?
    }

    // ---- what the page tells it
    setMood(m) { m = String(m || "calm").toLowerCase(); this.mood = MOODS.includes(m) ? m : "calm"; }
    setState(s) {
      const map = { idle: "listening", listening: "listening", hearing: "hearing", thinking: "thinking",
        speaking: "speaking", sleeping: "sleeping", off: "off", connecting: "connecting", error: "error" };
      this.state = map[s] || "listening";
    }
    setFeelings(f) {
      if (!f) return;
      if (typeof f.energy === "number") this.energy = f.energy;
      const h = typeof f.happiness === "number" ? f.happiness : 0.6;
      this.rest = this.energy < 0.22 ? "sleepy" : h > 0.78 ? "bright" : h < 0.3 ? "low" : "calm";
    }
    setFace(face) {
      if (!face) return;
      if (face.accessory !== undefined) this.accessory = face.accessory || "none";
      if (face.eye_color !== undefined) this.eyeColor = face.eye_color || "";
      if (face.head_style !== undefined) this.headStyle = face.head_style || "classic";
      if (face.shell !== undefined) this.shell = face.shell || "";
      if (face.night_dim !== undefined) this.nightDim = !!face.night_dim;
      if (face.prop !== undefined) this.prop = face.prop || "";
      if (face.weather_fx !== undefined) this.weatherFx = face.weather_fx || "";
      if (face.extra_wear !== undefined) {
        const w = face.extra_wear;
        this.extraWear = Array.isArray(w) ? w : (w ? String(w).split(/[,\s]+/).filter(Boolean) : []);
      }
      if (face.effect) this.express(face.effect, 3);
    }
    express(name, secs) {
      name = String(name || "");
      const t = now();
      if (name === "eyeroll" || name === "eye_roll") { this.eyerollStart = t; return; }
      this.effect = [name, t, t + Math.max(0.5, Math.min(60, Number(secs) || 3))];
    }
    flashSave() { this.saveFlashUntil = now() + 1.2; }
    think(text, secs) { this.thoughtText = text || ""; this.thoughtUntil = now() + (secs || 6); }
    talkText(secs) { this.talkTextUntil = Math.max(this.talkTextUntil, now() + (secs || 1.5)); }
    playAudio(el, levels, step, text) { this.audio = { el, levels: levels || [], step: step || 0.03, text: text || "" }; }
    stopAudio() { this.audio = null; }

    start() {
      if (this.running) return;
      this.running = true;
      const loop = (ms) => {
        if (!this.visible()) { this.running = false; return; }
        if (ms - this._last >= 32) {      // about 30 frames a second
          this._last = ms;
          try { this.draw(); } catch (e) { console.warn("face", e); }
        }
        requestAnimationFrame(loop);
      };
      requestAnimationFrame(loop);
    }

    effectNow(t) { const [n, s, e] = this.effect; return (s <= t && t < e) ? n : ""; }

    talkLevel(t) {
      const a = this.audio;
      if (a && a.el && !a.el.paused && a.levels.length) {
        const i = Math.floor(a.el.currentTime / a.step);
        if (i >= 0 && i < a.levels.length) return Math.min(1, Math.pow(a.levels[i], 0.7) * 1.1);
        return 0;
      }
      if (a && a.el && !a.el.paused) {                 // audio without levels: wobble
        return Math.max(0.08, Math.min(1, Math.abs(Math.sin(t * 9)) * (0.55 + 0.45 * Math.sin(t * 2.7 + 1.3))));
      }
      if (t < this.talkTextUntil) {
        return Math.max(0.08, Math.min(1, Math.abs(Math.sin(t * 9)) * (0.55 + 0.45 * Math.sin(t * 2.7 + 1.3)))) * 0.75;
      }
      return 0;
    }
    isTalking(t) {
      return (this.audio && this.audio.el && !this.audio.el.paused) || t < this.talkTextUntil;
    }
    mouthShape() {
      const a = this.audio;
      if (!a || !a.el || a.el.paused || !a.text) return "";
      const total = a.levels.length * a.step || a.el.duration || 0;
      if (!total) return "";
      return viseme(a.text, a.el.currentTime / total);
    }

    draw() {
      const g = this.g, dpr = this.dpr;
      const W = this.cssW, H = this.cssH;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, W, H);
      const t = now();
      let st = this.state;
      const talking = this.isTalking(t);
      if (talking && st !== "sleeping") st = "speaking";
      let eff = this.effectNow(t);
      if (this.mood !== this.moodSeen) { this.moodSeen = this.mood; this.moodSince = t; }
      const base = Math.min(H / 80, W / 100);
      let zoom = 1;
      if (eff === "zoom") { const p = (t - this.effect[1]) / Math.max(0.01, this.effect[2] - this.effect[1]); zoom = 1 + 0.2 * Math.min(1, p * 5) * Math.min(1, (1 - p) * 5); }
      if (eff === "breathe") zoom = 1 + 0.09 * (0.5 - 0.5 * Math.cos(2 * Math.PI * (t - this.effect[1]) / 8));
      const u = base * zoom;
      const goalAnger = { annoyed: 0.75, mad: 1.0 }[this.mood] || 0;
      this.anger += (goalAnger - this.anger) * 0.08;
      const anger = this.anger > 0.02 ? this.anger : 0;

      // eye color
      let target = blend(STATE_COLOR[st] || STATE_COLOR.listening, "#FFFFFF", 0.2);
      const eyeHex = isHex(this.eyeColor) ? this.eyeColor : EYE_COLORS[this.eyeColor];
      if (anger) target = blend(target, ANGRY, Math.min(1, anger * 1.15));
      else if (MOOD_TINT[this.mood] && ["listening", "speaking", "hearing", "thinking"].includes(st)) {
        const [tint, amt] = MOOD_TINT[this.mood]; target = blend(target, tint, amt);
      } else if (eyeHex && ["listening", "speaking", "hearing", "off"].includes(st)) target = blend(target, eyeHex, 0.65);
      if (eff === "glitch") target = ["#FF4747", "#3FE0B5", "#5FA8FF", target][Math.floor(Math.random() * 4)];
      const hour = new Date().getHours();
      if (this.nightDim && (hour >= 22 || hour < 7) && st !== "speaking") target = blend(target, BG, 0.35);
      this.col = blend(this.col, target, 0.15);
      const col = this.col;
      const speaking = st === "speaking";
      const hearing = st === "listening" || st === "hearing";
      const mic = hearing ? this.micLevel : 0;

      const goal = speaking ? this.talkLevel(t) : 0;
      this.open += (goal - this.open) * 0.6;
      const calmMotion = this.reduced ? 0.3 : 1;

      let expr = (["listening", "speaking", "hearing"].includes(st) && anger < 0.05) ? this.mood : "calm";
      let bob = (Math.sin(t * 1.7) * 0.6 * u + this.open * 0.7 * u) * calmMotion;
      if (expr === "excited") bob -= Math.abs(Math.sin(t * 5.5)) * 1.4 * u * calmMotion;
      let cx = W / 2;
      if (anger > 0.85 && speaking) cx += Math.sin(t * 38) * 0.45 * u;
      if (eff === "shake_head") cx += Math.sin(t * 16) * 2.6 * u;
      else if (eff === "nod") bob += Math.sin(t * 11) * 2.0 * u;
      else if (eff === "dance" || eff === "celebrate") {
        const beat = Math.abs(Math.sin(t * Math.PI * 2));
        bob -= beat * 2.2 * u; cx += Math.sin(t * Math.PI) * 2.4 * u;
      } else if (eff === "glitch") cx += (Math.random() * 3 - 1.5) * u;
      else if (eff === "startle") { const p = (t - this.effect[1]) / 0.8; bob -= 6 * u * Math.pow(Math.max(0, 1 - p * 2.2), 2); }
      const cy = H / 2 + 8 * base + bob;
      const style = HEAD_STYLES[this.headStyle] || HEAD_STYLES.classic;
      const hw = style[0] * u, hh = style[1] * u, hr = style[2] * u;
      const shellColor = isHex(this.shell) ? this.shell : (SHELLS[this.shell] || HEAD);
      const hx1 = cx - hw, hy1 = cy - hh, hx2 = cx + hw, hy2 = cy + hh;

      // a slight head tilt (curious, or the tilt effect)
      let angle = 0;
      if (eff === "tilt") angle = 10 * Math.sin(Math.PI * Math.min(1, (t - this.effect[1]) / Math.max(0.1, this.effect[2] - this.effect[1])));
      else if (this.mood === "confused" && ["listening", "speaking", "hearing"].includes(st) && t - this.moodSince < 3)
        angle = 6 * Math.sin(Math.PI * Math.min(1, (t - this.moodSince) / 3));

      this.drawWeather(g, t, u, W, H);
      g.save();
      if (Math.abs(angle) > 0.3) { g.translate(cx, cy); g.rotate(angle * Math.PI / 180); g.translate(-cx, -cy); }

      // antenna with its light
      const wob = Math.sin(t * 2.3) * 0.8 * u * calmMotion + (speaking ? Math.sin(t * 14) * 0.5 * u : 0);
      const bx = cx + wob, by = hy1 - 11 * u, br = 3.2 * u;
      let pulse;
      if (st === "thinking") pulse = 0.5 + 0.5 * Math.sin(t * 7);
      else if (speaking) pulse = this.open;
      else if (hearing) pulse = Math.min(1, 0.15 + mic * 1.4);
      else pulse = 0.1 + 0.08 * Math.sin(t * 1.5);
      for (let i = 0; i < 3; i++) {
        const k = (2.5 - i * 0.45) * (1 + 0.35 * pulse);
        oval(g, bx - br * k, by - br * k, bx + br * k, by + br * k, blend(col, BG, 0.9 - i * 0.1 - pulse * 0.15));
      }
      line(g, [cx, hy1 + 1 * u, bx, by], METAL, Math.max(2, 1.5 * u));
      oval(g, bx - br, by - br, bx + br, by + br, col);
      oval(g, bx - br * 0.15, by - br * 0.75, bx + br * 0.45, by - br * 0.15, blend(col, "#FFFFFF", 0.7));

      // ears with little lights
      const flash = t < this.saveFlashUntil;
      for (const side of [-1, 1]) {
        const edge = side < 0 ? hx1 : hx2;
        const xs = [edge - side * 1.5 * u, edge + side * 4.6 * u].sort((a, b) => a - b);
        fillRounded(g, xs[0], cy - 7.5 * u, xs[1], cy + 7.5 * u, 2.4 * u, METAL);
        const lx = edge + side * 2.9 * u, lr = 1.25 * u;
        const blink = flash && Math.floor((this.saveFlashUntil - t) * 6) % 2 === 0;
        oval(g, lx - lr, cy - lr, lx + lr, cy + lr, blink ? "#FFFFFF" : blend(col, METAL, 0.25));
      }

      // head, shadow, gloss, screen
      fillRounded(g, hx1, hy1 + 2 * u, hx2, hy2 + 1.6 * u, hr, blend(shellColor, "#000000", 0.15));
      fillRounded(g, hx1, hy1, hx2, hy2, hr, shellColor);
      fillRounded(g, hx1 + 8 * u, hy1 + 2.6 * u, hx1 + 21 * u, hy1 + 4.8 * u, 1.1 * u, "#F7FAFD");
      const sx1 = hx1 + 5.5 * u, sy1 = hy1 + 6 * u, sx2 = hx2 - 5.5 * u, sy2 = hy2 - 5.5 * u;
      fillRounded(g, sx1, sy1, sx2, sy2, Math.max(2.5 * u, hr - 3.5 * u), SCREEN);
      const scy = (sy1 + sy2) / 2;

      // cheeks
      let warm = (speaking || st === "hearing") ? 0.35 : 0.55, big = 1;
      if (eff === "blush") { warm = 0; big = 1.35; }
      for (const side of [-1, 1]) {
        const kx = cx + side * 18.5 * u, ky = scy + 4.2 * u;
        oval(g, kx - 2.9 * u * big, ky - 1.4 * u * big, kx + 2.9 * u * big, ky + 1.4 * u * big, blend(BLUSH, SCREEN, warm));
      }

      // eyes
      const drifting = st === "thinking";
      if (drifting && t >= this.nextSaccade) {
        this.saccade = [(Math.random() * 6.8 - 3.4) * u, (Math.random() * 2.6 - 3.6) * u];
        this.nextSaccade = t + 0.5 + Math.random() * 0.9;
        this.lookSpeed = 0.35;
      }
      let tx, ty, scale;
      if (st === "thinking") { tx = this.saccade[0]; ty = this.saccade[1]; scale = 0.78; }
      else if (st === "hearing") { tx = 0; ty = -0.4 * u; scale = 1.14 + mic * 0.25; }
      else if (st === "listening") { tx = Math.sin(t * 0.45) * 1.8 * u * calmMotion; ty = 0; scale = (1 + mic * 0.2) * (0.68 + 0.42 * Math.min(1, this.energy)); }
      else if (speaking) { tx = Math.sin(t * 0.8) * 1.0 * u; ty = 0; scale = 1; }
      else if (st === "sleeping") { tx = 0; ty = 1.0 * u; scale = 0.13; }
      else if (st === "off") { tx = 0; ty = 0.8 * u; scale = 0.45; }
      else if (st === "connecting") { tx = 0; ty = 0; scale = 0.6 + 0.2 * Math.sin(t * 2.2); }
      else if (st === "error") { tx = 0; ty = 0.6 * u; scale = 0.5; }
      else { tx = 0; ty = 0; scale = 0.9; }
      const roll = (t - this.eyerollStart) / 0.9;
      if (roll >= 0 && roll <= 1 && st !== "sleeping" && st !== "connecting") {
        const a = Math.PI * (1 - roll);
        tx = Math.cos(a) * 3.4 * u; ty = -Math.abs(Math.sin(a)) * 3.8 * u - 0.6 * u; this.lookSpeed = 0.55;
      }
      if (expr === "sad") { ty += 1.2 * u; scale *= 0.82; }
      else if (expr === "surprised") scale *= 1.25;
      if (eff === "proud" && expr === "calm") expr = "happy";
      if ((eff === "wave" || eff === "thumbs_up") && expr === "calm") expr = "happy";
      if ((expr === "happy" || expr === "love") && this.energy < 0.35 && !eff) scale *= 0.8;
      if (eff === "shrug" || eff === "tilt") expr = "confused";
      if (eff === "startle") expr = "surprised";
      if (eff === "facepalm" || eff === "stretch") scale *= 0.3;
      if (eff === "heart_eyes") expr = "love";
      if (eff === "sleepy") scale *= 0.35;
      else if (eff === "thinking_hard") { tx -= 2.2 * u; ty -= 2.4 * u; scale *= 0.55; }
      const resting = expr === "calm" && anger < 0.05 && ["listening", "off", "speaking", "hearing"].includes(st);
      if (resting && this.rest === "sleepy") scale *= 0.62;
      else if (resting && this.rest === "low") ty += 0.7 * u;
      let yawn = 0;
      if (resting && this.rest === "sleepy" && (st === "listening" || st === "off")) {
        if (t >= this.nextYawn && this.yawnStart < t - 3) { this.yawnStart = t; this.nextYawn = t + 35 + Math.random() * 55; }
        const p = (t - this.yawnStart) / 2.4;
        if (p >= 0 && p <= 1) { yawn = Math.sin(Math.PI * p); scale *= 1 - 0.75 * yawn; }
      }
      this.lookX += (tx - this.lookX) * this.lookSpeed;
      this.lookY += (ty - this.lookY) * this.lookSpeed;
      if (this.lookSpeed > 0.12) this.lookSpeed = Math.max(0.12, this.lookSpeed - 0.01);
      this.eyeScale += (scale - this.eyeScale) * 0.2;
      if (t >= this.nextBlink) { this.blinkUntil = t + 0.13; this.nextBlink = t + 2.2 + Math.random() * 3.8; }
      const blinking = t < this.blinkUntil && st !== "sleeping";
      let ew = 9.0 * u * (st === "hearing" ? 1.06 : 1);
      let eh = Math.max(1.3 * u, 11.5 * u * this.eyeScale * (blinking ? 0.1 : 1));
      if (expr === "surprised") { ew = eh = Math.max(ew, eh * 0.95); }
      const w2 = Math.max(2, 1.9 * u);
      for (const side of [-1, 1]) {
        const ex = cx + side * 11.5 * u + this.lookX;
        const ey = scy - 3.6 * u + this.lookY;
        if ((eff === "star_eyes" || eff === "dizzy") && st !== "sleeping") {
          if (eff === "star_eyes") {
            const p = 1 + 0.15 * Math.sin(t * 9);
            poly(g, sparklePts(ex, ey, 6.4 * u * p), "#FFD166");
          } else {
            const a = (t * 540 + (side > 0 ? 180 : 0)) % 360;
            arcStroke(g, ex - 4.6 * u, ey - 4.6 * u, ex + 4.6 * u, ey + 4.6 * u, a, 280, col, w2);
          }
          continue;
        }
        if (eff === "wink" && side > 0 && t - this.effect[1] < 0.7) {
          const h1 = 1.2 * u;
          oval(g, ex - ew / 2, ey - h1 / 2, ex + ew / 2, ey + h1 / 2, col);
          continue;
        }
        const special = ["happy", "excited", "love"].includes(expr) && !blinking;
        const ehi = eh * ((expr === "confused" && side > 0) ? 0.62 : 1);
        if (!special) oval(g, ex - ew / 2, ey - ehi / 2, ex + ew / 2, ey + ehi / 2, col);
        if ((expr === "happy" || expr === "excited") && !blinking) {
          arcStroke(g, ex - ew * 0.55, ey - eh * 0.32, ex + ew * 0.55, ey + eh * 0.62, 20, 140, col, w2);
        }
        if (expr === "love" && !blinking) {
          const beat = 1 + 0.1 * Math.max(0, Math.sin(t * 6));
          poly(g, heartPts(ex, ey, 6.2 * u * beat), col);
        }
        if (special) continue;
        if (ehi > 4 * u) {
          const gr = 1.15 * u, gx = ex + ew * 0.17, gy = ey - ehi * 0.2;
          oval(g, gx - gr, gy - gr, gx + gr, gy + gr, blend(col, "#FFFFFF", 0.8));
        }
        const browW = Math.max(2, 1.6 * u);
        if (anger > 0.05 && eh > 3 * u) {
          const top = ey - eh / 2;
          const outerX = ex + side * (ew / 2 + 1.6 * u), innerX = ex - side * (ew / 2 + 1.6 * u);
          const outerY = top + eh * 0.06 * anger, innerY = top + eh * 0.52 * anger;
          poly(g, [outerX, top - 2 * u, innerX, top - 2 * u, innerX, innerY, outerX, outerY], SCREEN);
          if (anger > 0.3) line(g, [outerX - side * 0.4 * u, outerY - 0.7 * u, innerX + side * 0.6 * u, innerY - 0.7 * u], col, browW);
        } else if (expr === "smug" && eh > 3 * u) {
          const top = ey - eh / 2, x1 = ex - ew / 2 - 1.6 * u, x2 = ex + ew / 2 + 1.6 * u;
          const cut = top + eh * (side < 0 ? 0.38 : 0.3);
          poly(g, [x1, top - 2 * u, x2, top - 2 * u, x2, cut, x1, cut], SCREEN);
          if (side > 0) line(g, [ex - ew * 0.55, top - 1.2 * u, ex + ew * 0.55, top - 2.6 * u], col, browW);
        } else if (expr === "sad" && eh > 3 * u) {
          const top = ey - eh / 2;
          const outerX = ex + side * (ew / 2 + 1.6 * u), innerX = ex - side * (ew / 2 + 1.6 * u);
          const outerY = top + eh * 0.42, innerY = top + eh * 0.04;
          poly(g, [outerX, top - 2 * u, innerX, top - 2 * u, innerX, innerY, outerX, outerY], SCREEN);
          line(g, [outerX, outerY - 0.9 * u, innerX, innerY - 1.6 * u], col, browW);
        } else if ((expr === "surprised" || expr === "confused") && eh > 3 * u) {
          const top = ey - ehi / 2;
          const lift = (expr === "surprised" || side < 0) ? 2.8 * u : 1.4 * u;
          const tilt = expr === "surprised" ? 0 : (side < 0 ? 0.9 * u : 0);
          line(g, [ex - ew * 0.5, top - lift + tilt * side, ex + ew * 0.5, top - lift - tilt * side], col, browW);
        }
      }

      // mouth
      const my = scy + 8 * u;
      const mw2 = Math.max(2, 1.4 * u);
      if (yawn > 0.02) {
        oval(g, cx - (2.4 + 2.2 * yawn) * u, my - 1.6 * u * yawn, cx + (2.4 + 2.2 * yawn) * u, my + (1 + 6.5 * yawn) * u, col);
      } else if (speaking || this.open > 0.04) {
        let mw = 6.5 * u + 3.5 * u * this.open, mh = 1.6 * u + 7.5 * u * this.open;
        const shape = this.mouthShape();
        if (shape === "o") { mw *= 0.62; mh *= 1.12; } else if (shape === "e") { mw *= 1.22; mh *= 0.7; } else if (shape === "m") mh = Math.max(1.4 * u, mh * 0.3);
        oval(g, cx - mw / 2, my - 1.2 * u, cx + mw / 2, my - 1.2 * u + mh, col);
      } else if (st === "thinking" || st === "connecting") {
        for (let i = 0; i < 3; i++) {
          const dx = cx + (i - 1) * 3.4 * u, dr = 1.05 * u;
          const lit = Math.max(0, Math.sin(t * 6 - i * 0.9));
          oval(g, dx - dr, my - dr, dx + dr, my + dr, blend(col, SCREEN, 0.75 - 0.75 * lit));
        }
      } else if (expr === "excited") {
        if (tkArc(g, cx - 5.6 * u, my - 4.4 * u, cx + 5.6 * u, my + 3.6 * u, 180, 180)) { g.closePath(); g.fillStyle = col; g.fill(); }
      } else if (expr === "smug") {
        line(g, [cx - 4.2 * u, my + 0.4 * u, cx - 0.6 * u, my + 1.5 * u, cx + 2.8 * u, my + 0.9 * u, cx + 5.0 * u, my - 1.6 * u], col, mw2, true);
      } else if (expr === "happy" || expr === "love") {
        arcStroke(g, cx - 6.2 * u, my - 6 * u, cx + 6.2 * u, my + 2.2 * u, 200, 140, col, mw2);
      } else if (expr === "sad") {
        arcStroke(g, cx - 3.8 * u, my + 0.4 * u, cx + 3.8 * u, my + 5 * u, 25, 130, col, mw2);
      } else if (expr === "surprised") {
        const r = 2.3 * u; oval(g, cx - r * 0.85, my - r, cx + r * 0.85, my + r, col);
      } else if (expr === "confused") {
        const pts = [];
        for (let k = 0; k < 7; k++) pts.push(cx - 4.2 * u + k * 1.4 * u, my + (k % 2 ? 0.9 * u : -0.9 * u));
        line(g, pts, col, mw2, true);
      } else if (anger > 0.85 && st !== "sleeping") {
        arcStroke(g, cx - 4.6 * u, my - 0.2 * u, cx + 4.6 * u, my + 5.6 * u, 25, 130, col, mw2);
      } else if (anger > 0.4 && st !== "sleeping") {
        oval(g, cx - 3.4 * u, my - 0.6 * u, cx + 3.4 * u, my + 0.6 * u, col);
      } else if (st === "hearing") {
        const r = 1.5 * u + 1.6 * u * Math.min(1, mic * 1.5); oval(g, cx - r, my - r, cx + r, my + r, col);
      } else if (st === "sleeping" || st === "error") {
        oval(g, cx - 2.6 * u, my - 0.6 * u, cx + 2.6 * u, my + 0.6 * u, col);
      } else if (this.rest === "low" && (st === "listening" || st === "off")) {
        oval(g, cx - 3.2 * u, my - 0.45 * u, cx + 3.2 * u, my + 0.45 * u, col);
      } else if (this.rest === "bright" && (st === "listening" || st === "off")) {
        arcStroke(g, cx - 5.8 * u, my - 5.6 * u, cx + 5.8 * u, my + 1.9 * u, 200, 140, col, mw2);
      } else {
        arcStroke(g, cx - 5 * u, my - 5 * u, cx + 5 * u, my + 1.6 * u, 205, 130, col, mw2);
      }

      // a tear when sad
      if (expr === "sad") {
        const p = (t % 4) / 4;
        if (p < 0.75) poly(g, tearPts(cx - 15.5 * u, scy + 1.5 * u + p * 8 * u, 1.15 * u), blend("#8CC8FF", SCREEN, p * 0.9));
      }
      // sparkles when excited (or celebrating)
      if (expr === "excited" || ["sparkles", "celebrate", "fireworks"].includes(eff)) {
        const spots = [[hx1 - 5 * u, hy1 + 3 * u, 0], [hx2 + 6 * u, hy1 + 9 * u, 1.3], [hx1 - 2 * u, hy2 - 1 * u, 2.6]];
        for (const [sx, sy, ph] of spots) {
          const r = (2.4 + 2.0 * Math.max(0, Math.sin(t * 4 + ph))) * u;
          poly(g, sparklePts(sx, sy, r), blend("#FFD166", "#FFFFFF", 0.3));
        }
      }
      if (eff === "fireworks" || eff === "celebrate") this.drawConfetti(g, t, u, W, H);
      // a "?" when confused
      if (expr === "confused") {
        g.fillStyle = blend(col, "#FFFFFF", 0.3);
        g.font = `bold ${Math.max(11, 7 * u)}px ${fontFamily()}`;
        g.textAlign = "center"; g.textBaseline = "middle";
        g.fillText("?", hx2 + 1 * u, hy1 - 2 * u + Math.sin(t * 2.2) * 1.2 * u);
      }
      // zzz while asleep
      if (st === "sleeping") {
        const sizes = [3.0, 3.8, 4.6];
        for (let i = 0; i < 3; i++) {
          const p = (t * 0.33 + i / 3) % 1;
          g.fillStyle = blend(blend(col, "#FFFFFF", 0.4), BG, Math.pow(p, 1.5));
          g.font = `bold ${Math.max(7, sizes[i] * u)}px ${fontFamily()}`;
          g.textAlign = "center"; g.textBaseline = "middle";
          g.fillText("z", hx2 - 3 * u + p * 9 * u, hy1 - 1 * u - p * 15 * u);
        }
      }

      this.drawWear(g, t, st, eff, col, u, cx, cy, hx1, hy1, hx2, hy2, bx, by, scy);
      this.drawArms(g, t, eff, u, cx, cy, hx1, hy1, hx2, hy2, scy, shellColor);
      this.drawProp(g, t, u, cx, cy, hx1, hy1, hx2, hy2);
      g.restore();

      // the little thought cloud
      const cloudOn = t < this.thoughtUntil && !["speaking", "thinking", "connecting"].includes(st);
      if (cloudOn) {
        const fade = t < this.thoughtUntil - 1.2 ? 0 : 1 - (this.thoughtUntil - t) / 1.2;
        const ccol = blend(blend(col, "#FFFFFF", 0.55), BG, 0.25 + 0.75 * Math.max(0, fade));
        const bob2 = Math.sin(t * 1.6) * 0.6 * u;
        const ox = hx2 - 1.5 * u, oy = hy1 - 0.5 * u;
        const ccx = Math.min(W - 8.5 * u, hx2 + 5.2 * u), ccy = Math.max(6.5 * u, hy1 - 10.5 * u) + bob2;
        const puffs = [[ox, oy, 1.2], [ox + (ccx - ox) * 0.45, oy + (ccy - oy) * 0.5, 1.8],
          [ccx - 3.6 * u, ccy + 0.7 * u, 3.6], [ccx + 3.4 * u, ccy + 0.7 * u, 3.6], [ccx, ccy - 1.9 * u, 4.2], [ccx, ccy + 1.6 * u, 3.5]];
        for (const [px, py, r] of puffs) oval(g, px - r * u, py - r * u, px + r * u, py + r * u, ccol);
        for (let i = 0; i < 3; i++) {
          const lit = Math.max(0, Math.sin(t * 5 - i * 0.9));
          const dx = ccx + (i - 1) * 2.4 * u;
          oval(g, dx - 0.75 * u, ccy - 0.75 * u, dx + 0.75 * u, ccy + 0.75 * u, blend(blend(col, SCREEN, 0.3), ccol, 0.65 - 0.65 * lit));
        }
      }
    }

    drawWear(g, t, st, eff, col, u, cx, cy, hx1, hy1, hx2, hy2, bx, by, scy) {
      const wear = new Set();
      const known = ["hat", "crown", "bow", "glasses", "sunglasses", "headphones", "party_hat", "beanie", "cap", "scarf", "medal", "halo"];
      if (known.includes(this.accessory)) wear.add(this.accessory);
      if (!this.accessory || this.accessory === "none") for (const w of this.extraWear) if (known.includes(w)) wear.add(w);
      if (st === "sleeping" && !["hat", "crown", "beanie", "cap", "party_hat"].some((w) => wear.has(w))) wear.add("nightcap");
      const lw = Math.max(2, 1.2 * u);
      const ey = scy - 3.6 * u + this.lookY * 0.2;
      if (wear.has("hat")) {
        const x0 = cx - 26 * u, x1 = cx - 3 * u;
        fillRounded(g, x0 + 3 * u, hy1 - 13 * u, x1 - 3 * u, hy1, 1.6 * u, "#2B2F3A");
        fillRounded(g, x0 - 3 * u, hy1 - 1.2 * u, x1 + 3 * u, hy1 + 1.6 * u, 1.2 * u, "#2B2F3A");
        poly(g, [x0 + 3 * u, hy1 - 3.6 * u, x1 - 3 * u, hy1 - 3.6 * u, x1 - 3 * u, hy1 - 1.4 * u, x0 + 3 * u, hy1 - 1.4 * u], col);
      }
      if (wear.has("crown")) {
        const x0 = cx - 11 * u, x1 = cx + 11 * u, base = hy1 + 1.5 * u, top = hy1 - 8 * u;
        const pts = [x0, base, x0, top];
        for (let k = 1; k < 5; k++) pts.push(x0 + (x1 - x0) * (k - 0.5) / 4, top + 4.5 * u, x0 + (x1 - x0) * k / 4, top);
        pts.push(x1, base);
        poly(g, pts, "#FFC233");
        ["#FF5D8F", "#3FE0B5", "#5FA8FF"].forEach((c, k) => {
          const gx = x0 + (x1 - x0) * (k + 1) / 4;
          oval(g, gx - 1.2 * u, base - 3.4 * u, gx + 1.2 * u, base - 1 * u, c);
        });
      }
      if (wear.has("bow")) {
        const kx = hx2 - 9 * u, ky = hy1 + 1 * u;
        poly(g, [kx, ky, kx - 6 * u, ky - 4 * u, kx - 6 * u, ky + 4 * u], "#FF5D8F");
        poly(g, [kx, ky, kx + 6 * u, ky - 4 * u, kx + 6 * u, ky + 4 * u], "#FF5D8F");
        oval(g, kx - 1.6 * u, ky - 1.6 * u, kx + 1.6 * u, ky + 1.6 * u, "#E04A7A");
      }
      if (wear.has("glasses")) {
        for (const side of [-1, 1]) {
          const ex = cx + side * 11.5 * u + this.lookX * 0.3;
          ovalStroke(g, ex - 7 * u, ey - 6.5 * u, ex + 7 * u, ey + 6.5 * u, METAL, Math.max(2, 1.1 * u));
        }
        line(g, [cx - 4.5 * u, ey - 1 * u, cx + 4.5 * u, ey - 1 * u], METAL, lw);
      }
      if (wear.has("sunglasses")) {
        for (const side of [-1, 1]) {
          const ex = cx + side * 11.5 * u;
          fillRounded(g, ex - 7.5 * u, ey - 5 * u, ex + 7.5 * u, ey + 4.5 * u, 3.2 * u, "#07090D");
          poly(g, [ex - 5 * u, ey - 3.4 * u, ex - 1.5 * u, ey - 3.4 * u, ex - 3 * u, ey - 0.8 * u, ex - 6 * u, ey - 0.8 * u], "#3A4150");
        }
        line(g, [cx - 4 * u, ey - 2.5 * u, cx + 4 * u, ey - 2.5 * u], METAL, lw);
      }
      if (wear.has("headphones")) {
        arcStroke(g, hx1 - 2.5 * u, hy1 - 6 * u, hx2 + 2.5 * u, cy + 10 * u, 0, 180, "#3A4150", Math.max(3, 2.2 * u));
        for (const side of [-1, 1]) {
          const edge = side < 0 ? hx1 : hx2;
          oval(g, edge - 4.6 * u, cy - 7.5 * u, edge + 4.6 * u, cy + 7.5 * u, "#3A4150");
          oval(g, edge - 1.4 * u, cy - 1.4 * u, edge + 1.4 * u, cy + 1.4 * u, col);
        }
      }
      if (wear.has("party_hat")) {
        const px = cx + 9 * u, base = hy1 + 1.5 * u;
        poly(g, [px - 7 * u, base, px + 7 * u, base, px + 1 * u, base - 15 * u], "#FF5D8F");
        poly(g, [px - 4.4 * u, base - 5 * u, px + 4.9 * u, base - 5 * u, px + 3.8 * u, base - 8 * u, px - 2.6 * u, base - 8 * u], "#FFD166");
        oval(g, px - 1.8 * u, base - 18 * u, px + 3.8 * u, base - 12.4 * u, "#FFD166");
      }
      if (wear.has("beanie")) {
        const pts = [], hwb = (hx2 - hx1) / 2 - 2 * u;
        for (let k = 0; k < 13; k++) { const a = Math.PI + Math.PI * k / 12; pts.push(cx + hwb * Math.cos(a), hy1 + 4 * u + 13 * u * Math.sin(a)); }
        poly(g, pts, "#3E6FD8");
        fillRounded(g, hx1 + 1 * u, hy1 + 0.5 * u, hx2 - 1 * u, hy1 + 5 * u, 2 * u, "#2F57B0");
        oval(g, cx - 3 * u, hy1 - 12 * u, cx + 3 * u, hy1 - 6 * u, "#E2E9F1");
      }
      if (wear.has("cap")) {
        const pts = [];
        for (let k = 0; k < 13; k++) { const a = Math.PI + Math.PI * k / 12; pts.push(cx + ((hx2 - hx1) / 2 - 3 * u) * Math.cos(a), hy1 + 3 * u + 10 * u * Math.sin(a)); }
        poly(g, pts, "#E04A5A");
        poly(g, [cx, hy1 + 1 * u, hx2 + 8 * u, hy1 + 1.5 * u, hx2 + 8 * u, hy1 + 4 * u, cx, hy1 + 4 * u], "#B8323F");
      }
      if (wear.has("scarf")) {
        fillRounded(g, hx1 + 3 * u, hy2 - 3 * u, hx2 - 3 * u, hy2 + 3 * u, 2.5 * u, "#E04A5A");
        poly(g, [hx2 - 12 * u, hy2, hx2 - 6 * u, hy2, hx2 - 5 * u, hy2 + 8 * u, hx2 - 11 * u, hy2 + 7 * u], "#C23848");
      }
      if (wear.has("medal")) {
        const m = hy2 + 3.5 * u;
        line(g, [cx - 5 * u, hy2 - 3 * u, cx, m], "#5FA8FF", Math.max(2, 1.1 * u));
        line(g, [cx + 5 * u, hy2 - 3 * u, cx, m], "#5FA8FF", Math.max(2, 1.1 * u));
        oval(g, cx - 3.4 * u, m - 1 * u, cx + 3.4 * u, m + 5.8 * u, "#FFC233");
        oval(g, cx - 1.4 * u, m + 0.4 * u, cx + 0.6 * u, m + 2.4 * u, "#FFE08A");
      }
      if (wear.has("halo")) {
        const hy = hy1 - 15 * u + Math.sin(t * 1.6) * 0.8 * u;
        ovalStroke(g, cx - 11 * u, hy - 2.4 * u, cx + 11 * u, hy + 2.4 * u, "#FFD166", Math.max(2, 1.3 * u));
      }
      if (wear.has("nightcap")) {
        const sway = Math.sin(t * 0.8) * 1.5 * u;
        const tipX = hx2 + 9 * u + sway, tipY = hy1 + 4 * u;
        poly(g, [hx1 + 6 * u, hy1 + 2 * u, hx1 + 9 * u, hy1 - 8 * u, cx - 4 * u, hy1 - 13 * u, cx + 8 * u, hy1 - 13 * u,
          hx2 - 2 * u, hy1 - 8 * u, tipX + 1.5 * u, tipY - 2 * u, tipX - 2 * u, tipY + 0.5 * u, hx2 - 8 * u, hy1 - 2 * u,
          hx2 - 6 * u, hy1 + 2 * u], "#4F8FE8");
        fillRounded(g, hx1 + 4 * u, hy1 - 1.5 * u, hx2 - 4 * u, hy1 + 3.5 * u, 2.2 * u, "#BFD8FF");
        oval(g, tipX - 2.6 * u, tipY - 2.2 * u, tipX + 2.6 * u, tipY + 3 * u, "#FFFFFF");
      }
      if (eff === "sweat") {
        const p = ((t - this.effect[1]) % 1.6) / 1.6;
        poly(g, tearPts(hx2 - 5 * u, hy1 + 5 * u + p * 7 * u, 2.1 * u), "#9CD8FF");
      }
      if (eff === "steam") {
        for (let k = 0; k < 3; k++) {
          const p = (t * 0.9 + k / 3) % 1, r = (1.2 + 2.6 * p) * u;
          const px = bx + Math.sin(p * 6 + k) * 2.5 * u, py = by - 3 * u - p * 12 * u;
          oval(g, px - r, py - r, px + r, py + r, blend("#C9D4E0", BG, p));
        }
      }
    }

    drawArms(g, t, eff, u, cx, cy, hx1, hy1, hx2, hy2, scy, shellColor) {
      if (!["wave", "thumbs_up", "facepalm", "shrug", "stretch"].includes(eff)) return;
      const p = (t - this.effect[1]) / Math.max(0.1, this.effect[2] - this.effect[1]);
      const pop = Math.min(1, p * 6);
      const hands = [null, null];
      let thumb = null;
      if (eff === "wave") hands[1] = [hx2 + 9 * u + 2.2 * u * Math.sin(t * 13), hy1 + 3 * u - 4 * u * pop];
      else if (eff === "thumbs_up") { hands[1] = [hx2 + 8 * u, cy - 2 * u * pop]; thumb = hands[1]; }
      else if (eff === "facepalm") {
        const k = Math.min(1, p * 3);
        hands[1] = [hx2 + 8 * u + (cx + 11.5 * u - hx2 - 8 * u) * k, cy + 7 * u + (scy - 3 * u - cy - 7 * u) * k];
      } else if (eff === "shrug") {
        const lift = 2 * u * Math.abs(Math.sin(t * 5));
        hands[0] = [hx1 - 9 * u, cy - 3 * u - lift]; hands[1] = [hx2 + 9 * u, cy - 3 * u - lift];
      } else if (eff === "stretch") {
        const w = Math.sin(t * 3) * 1.5 * u;
        hands[0] = [hx1 - 4 * u + w, hy1 - 9 * u * pop]; hands[1] = [hx2 + 4 * u - w, hy1 - 9 * u * pop];
      }
      [-1, 1].forEach((side, i) => {
        if (!hands[i]) return;
        const sx = side < 0 ? hx1 + 2 * u : hx2 - 2 * u;
        const [hx, hy] = hands[i];
        line(g, [sx, cy + 10 * u, (sx + hx) / 2 + side * 3 * u, (cy + 10 * u + hy) / 2 + 2 * u, hx, hy], METAL, Math.max(3, 2.1 * u), true);
        const r = 2.8 * u;
        oval(g, hx - r, hy - r, hx + r, hy + r, shellColor);
      });
      if (thumb) line(g, [thumb[0], thumb[1] - 2.4 * u, thumb[0], thumb[1] - 5.6 * u], shellColor, Math.max(2, 1.5 * u));
    }

    drawProp(g, t, u, cx, cy, hx1, hy1, hx2, hy2) {
      if (this.prop === "coffee") {
        const x1 = hx2 + 1 * u, y1 = cy + 5 * u, x2 = hx2 + 8 * u, y2 = cy + 14 * u;
        arcStroke(g, x2 - 2 * u, y1 + 2 * u, x2 + 3 * u, y1 + 6.5 * u, -90, 180, "#E2E9F1", Math.max(2, 0.9 * u));
        fillRounded(g, x1, y1, x2, y2, 1.2 * u, "#E2E9F1");
        poly(g, [x1 + 0.8 * u, y1 + 0.6 * u, x2 - 0.8 * u, y1 + 0.6 * u, x2 - 0.8 * u, y1 + 2 * u, x1 + 0.8 * u, y1 + 2 * u], "#6B4A2E");
        const sw = Math.sin(t * 3) * 1.2 * u, mx = (x1 + x2) / 2;
        line(g, [mx, y1 - 1 * u, mx + sw, y1 - 4 * u, mx - sw, y1 - 7 * u], "#C9D4E0", Math.max(1, 0.6 * u), true);
      } else if (this.prop === "umbrella") {
        const ux = hx2 - 4 * u;
        line(g, [ux, hy1 - 8 * u, ux, cy + 10 * u], "#3A4150", Math.max(2, 0.9 * u));
        if (tkArc(g, ux - 15 * u, hy1 - 18 * u, ux + 15 * u, hy1 + 2 * u, 0, 180)) {
          g.lineTo(ux, hy1 - 8 * u); g.closePath(); g.fillStyle = "#5FA8FF"; g.fill();
        }
      } else if (this.prop === "book") {
        const x = hx1 - 7 * u, y = cy + 4 * u;
        poly(g, [x, y, x + 10 * u, y - 1.5 * u, x + 11 * u, y + 8 * u, x + 1 * u, y + 9.5 * u], "#E04A5A");
        poly(g, [x + 1.2 * u, y + 0.4 * u, x + 9.4 * u, y - 0.8 * u, x + 10.2 * u, y + 7 * u, x + 2 * u, y + 8.2 * u], "#F7F1E3");
      } else if (this.prop === "note") {
        const x = hx2 + 1 * u, y = cy - 4 * u;
        poly(g, [x, y, x + 11 * u, y - 1 * u, x + 12 * u, y + 10 * u, x + 1 * u, y + 11 * u], "#FFE066");
        for (let k = 0; k < 2; k++) { const yy = y + (3 + k * 3) * u; line(g, [x + 2.5 * u, yy, x + 9.5 * u, yy - 0.6 * u], "#9C8A3A", Math.max(1, 0.5 * u)); }
      }
    }

    drawWeather(g, t, u, W, H) {
      const fx = this.weatherFx;
      if (!fx || this.reduced) return;
      for (let k = 0; k < this.weatherSeed.length; k++) {
        const [sx, sy, sp] = this.weatherSeed[k];
        if (fx === "rain" || fx === "storm") {
          const y = (sy * H + t * 90 * u * sp) % (H + 10 * u) - 5 * u;
          const x = ((sx * W - y * 0.25) % W + W) % W;
          line(g, [x, y, x - 1.2 * u, y + 4.5 * u], "#6C8DB5", Math.max(1, 0.5 * u));
        } else if (fx === "snow") {
          const y = (sy * H + t * 9 * u * sp) % (H + 4 * u) - 2 * u;
          const x = ((sx * W + Math.sin(t * sp + k) * 4 * u) % W + W) % W;
          const r = 0.6 * u * sp;
          oval(g, x - r, y - r, x + r, y + r, "#E8F0FA");
        }
      }
    }

    drawConfetti(g, t, u, W, H) {
      if (!this._confetti) {
        const colors = ["#FF5D8F", "#FFD166", "#3FE0B5", "#5FA8FF", "#B892FF", "#FF8A3D"];
        this._confetti = Array.from({ length: 24 }, (_, i) => [colors[i % 6], Math.random(), Math.random(), 0.5 + Math.random() * 0.7, Math.random() * 6.3]);
      }
      const age = t - this.effect[1];
      for (const [c, fx, fy, speed, spin] of this._confetti) {
        const y = (fy * -H) + age * speed * H * 0.45;
        if (y > H + 4 * u || y < -4 * u) continue;
        const x = fx * W + Math.sin(age * 2.2 + spin) * 3 * u;
        const a = age * 4 * speed + spin;
        const w = 1.6 * u, h = 0.8 * u * Math.abs(Math.cos(a)) + 0.2 * u;
        g.save(); g.translate(x, y); g.rotate(a * 0.7); g.fillStyle = c; g.fillRect(-w, -h, 2 * w, 2 * h); g.restore();
      }
    }
  }

  function now() { return performance.now() / 1000; }
  function fontFamily() { return '"Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'; }

  window.MaxFace = MaxFace;
  window.MaxFaceColors = { blend, STATE_COLOR };
})();
