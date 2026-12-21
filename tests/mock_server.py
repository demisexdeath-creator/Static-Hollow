"""A fake PC Max phone link for testing the phone app on an emulator. Pairing code: 123456.
All data here is made up.

python3 mock_server.py PORT UI_DIR REQUEST_LOG
"""
import io
import json
import math
import struct
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

UI = Path(sys.argv[2] if len(sys.argv) > 2 else "phone_ui").resolve()
REQLOG = open(sys.argv[3] if len(sys.argv) > 3 else "requests.log", "a", buffering=1)
REMIND_AT = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0   # a test reminder that goes off soon
TOKEN = "tok_" + "x" * 39
LOCK = threading.Condition()
EVENTS = []
SEQ = [100]
STATE = {"mood": "happy", "busy": False, "asleep": False, "confirm": None, "listening": False, "speaking": False}
AUDIO = {}
FACE = {"accessory": "none", "eye_color": "#3FE0B5", "head_style": "classic", "shell": "#E2E9F1",
        "night_dim": False, "extra_wear": "", "prop": "", "effect": "", "weather_fx": ""}


def emit(kind, data=None):
    with LOCK:
        SEQ[0] += 1
        EVENTS.append({"seq": SEQ[0], "t": time.time(), "kind": kind, "data": data})
        del EVENTS[:-500]
        LOCK.notify_all()


def tone_wav(seconds=1.4, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(int(seconds * rate)):
            t = i / rate
            env = abs(math.sin(t * 7)) * 0.5
            frames += struct.pack("<h", int(9000 * env * math.sin(2 * math.pi * 220 * t)))
        w.writeframes(bytes(frames))
    levels = [round(abs(math.sin((k * 0.03) * 7)), 3) for k in range(int(seconds / 0.03))]
    return buf.getvalue(), levels


def scripted_reply(text, audio):
    time.sleep(0.3)
    STATE["busy"] = True
    emit("busy", True)
    time.sleep(0.6)
    emit("max_break", None)
    reply = "Oh nice, you're on your phone now! I'm the same Max, just in your pocket. Want me to open Minecraft on the PC?"
    if "voice" in text.lower():
        reply = "I heard you through your phone's mic. Pretty cool, right?"
    words = reply.split(" ")
    emit("mood", "excited")
    STATE["mood"] = "excited"
    for i in range(0, len(words), 3):
        emit("max_piece", " ".join(words[i:i + 3]) + " ")
        time.sleep(0.15)
    if audio:
        data, levels = tone_wav()
        AUDIO["a1"] = (data, "audio/wav")
        emit("audio", {"id": "a1", "mime": "audio/wav", "text": reply[:60], "levels": levels, "step": 0.03})
    emit("saving", None)
    if "minecraft" in reply.lower():
        time.sleep(0.4)
        STATE["confirm"] = "Open Minecraft on your PC?"
        emit("confirm", STATE["confirm"])
    STATE["busy"] = False
    emit("busy", False)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def parse_request(self):
        ok = super().parse_request()
        if ok:
            REQLOG.write(f"{time.strftime('%H:%M:%S')} {self.command} {self.path} len={self.headers.get('Content-Length', 0)} auth={'yes' if self.headers.get('Authorization') else 'no'}\n")
        return ok

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authed(self):
        if self.headers.get("Authorization") != "Bearer " + TOKEN:
            self._send(401, {"error": "unpaired"})
            return False
        return True

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path
        if p == "/":
            return self._send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if p.startswith("/ui/"):
            name = p[4:]
            f = (UI / name).resolve()
            if ".." in name or not str(f).startswith(str(UI)) or not f.is_file():
                return self._send(404, {"error": "not found"})
            ctype = {"js": "text/javascript", "css": "text/css", "svg": "image/svg+xml", "png": "image/png",
                     "html": "text/html"}.get(f.suffix[1:], "application/octet-stream")
            return self._send(200, f.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
        if p == "/api/hello":
            return self._send(200, {"app": "max-phone-link", "version": 1, "name": "Max", "pairing_open": True})
        if not self._authed():
            return
        if p == "/api/state":
            return self._send(200, {
                "name": "Max", "user": "Alex", "mood": STATE["mood"],
                "state": "sleeping" if STATE["asleep"] else "thinking" if STATE["busy"] else "idle",
                "busy": STATE["busy"], "asleep": STATE["asleep"], "mic_on": True,
                "thought": "I wonder if the moon gets bored.",
                "feelings": {"happiness": 0.72, "energy": 0.64, "loneliness": 0.12, "irritation": 0.05,
                             "curiosity": 0.81, "affection": 0.86},
                "face": FACE, "modes": ["focus"], "confirm": STATE["confirm"], "seq": SEQ[0],
                "pc_time": time.time()})
        if p == "/api/events":
            since = int((q.get("since") or ["0"])[0])
            wait = min(30.0, float((q.get("wait") or ["25"])[0]))
            end = time.time() + wait
            with LOCK:
                if since > SEQ[0]:   # the phone is ahead of us: the PC restarted
                    return self._send(200, {"seq": SEQ[0], "events": [], "reset": True})
                if EVENTS and since < EVENTS[0]["seq"] - 1 and since < SEQ[0] - 500:
                    return self._send(200, {"seq": SEQ[0], "events": [], "reset": True})
                while SEQ[0] <= since and time.time() < end:
                    LOCK.wait(max(0.05, end - time.time()))
                evs = [e for e in EVENTS if e["seq"] > since]
                return self._send(200, {"seq": SEQ[0], "events": evs})
        if p.startswith("/api/audio/"):
            item = AUDIO.get(p.rsplit("/", 1)[1])
            if not item:
                return self._send(404, {"error": "gone"})
            return self._send(200, item[0], item[1])
        if p == "/api/mind":
            now = time.time()
            return self._send(200, {
                "feelings": {"happiness": 0.72, "energy": 0.64, "loneliness": 0.12, "irritation": 0.05,
                             "curiosity": 0.81, "affection": 0.86},
                "thoughts": [{"text": "Alex has been building a castle for three days. Respect.",
                              "time": now - 300, "kind": "noticed"},
                             {"text": "Do clouds have favorite shapes?", "time": now - 4000, "kind": "wonder"},
                             {"text": "I should learn more about Mars.", "time": now - 90000, "kind": "goal"}],
                "journal": [{"date": "2026-12-20", "title": "A good day",
                             "text": "We talked about knights vs assassins. I'm still right."}],
                "dreams": [{"title": "The floating library", "text": "Books flew like birds and one of them was about me.",
                            "time": now - 30000}],
                "about_me": "I'm Max, a little robot who lives on Alex's PC. I like space, games and being right.",
                "goals": [{"text": "Learn everything about Mars", "progress": 0.4},
                          {"text": "Beat Alex at chess", "progress": 0.15}],
                "wonders": ["Why do people like pineapple on pizza?", "What does the internet smell like?"],
                "age_days": 74, "stage": "kid"})
        if p == "/api/memories":
            mems = [{"id": "m1", "category": "about_you", "note": "Alex likes pepperoni pizza #food",
                     "date": "2026-10-14", "strength": 0.9},
                    {"id": "m2", "category": "preferences", "note": "Likes playing as an assassin in RPGs #games",
                     "date": "2026-11-02", "strength": 0.7},
                    {"id": "m3", "category": "projects", "note": "Building a castle in a block game #games",
                     "date": "2026-11-21", "strength": 0.55},
                    {"id": "m4", "category": "people", "note": "Riley is Alex's best friend", "date": "2026-12-01",
                     "strength": 0.35}]
            term = (q.get("q") or [""])[0].lower()
            if term:
                mems = [m for m in mems if term in m["note"].lower()]
            return self._send(200, {"count": len(mems), "memories": mems})
        if p == "/api/brain":
            view = (q.get("view") or ["normal"])[0]
            html = ("<!doctype html><html><body style='margin:0;background:#0B0E14;color:#E8ECF4;font-family:sans-serif'>"
                    f"<canvas id=c style='width:100vw;height:100vh;display:block'></canvas><div style='position:fixed;"
                    f"top:8px;left:10px'>Brain view: {view}</div><script>const c=document.getElementById('c');"
                    "const g=c.getContext('2d');function f(t){c.width=innerWidth;c.height=innerHeight;"
                    "for(let i=0;i<60;i++){const a=i*2.4+t/2000,r=20+i*3;g.fillStyle=`hsl(${i*6},70%,60%)`;"
                    "g.beginPath();g.arc(c.width/2+Math.cos(a)*r,c.height/2+Math.sin(a)*r*0.7,3,0,7);g.fill();}"
                    "requestAnimationFrame(f)}requestAnimationFrame(f)</script></body></html>")
            return self._send(200, html, "text/html; charset=utf-8")
        if p.startswith("/api/page/"):
            name = p.rsplit("/", 1)[1]
            html = ("<!doctype html><html><head><style>body{background:#0B0E14;color:#E8ECF4;font-family:sans-serif;"
                    "padding:16px}nav a{color:#9AA3B5;margin-right:8px}.card{background:#131923;border-radius:12px;"
                    "padding:14px;margin:10px 0}</style></head><body><nav><a href='stats.html'>stats</a>"
                    "<a href='timeline.html'>timeline</a></nav>"
                    f"<h1>{name.replace('_', ' ').title()}</h1><div class=card>74 days old · 312 memories · 1,204 "
                    "messages</div><div class=card>This is a test page.</div></body></html>")
            return self._send(200, html, "text/html; charset=utf-8")
        if p == "/api/reminders":
            now = time.time()
            return self._send(200, {"reminders": [
                {"id": "r1", "at": now + 3600, "text": "call Riley", "kind": "reminder"},
                {"id": "r2", "at": now + 7200, "text": "pizza out of the oven", "kind": "timer"}]
                + ([{"id": "r3", "at": REMIND_AT, "text": "test reminder from Max", "kind": "reminder"}]
                   if REMIND_AT > now else [])})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        p = urlparse(self.path).path
        body = self._body()
        if p == "/api/pair":
            try:
                j = json.loads(body or b"{}")
            except ValueError:
                j = {}
            if j.get("code") != "123456":
                return self._send(403, {"error": "wrong code"})
            return self._send(200, {"token": TOKEN, "name": "Max", "user": "Alex"})
        if not self._authed():
            return
        if p == "/api/say":
            j = json.loads(body or b"{}")
            text = j.get("text", "")
            emit("you", text)
            threading.Thread(target=scripted_reply, args=(text, bool(j.get("audio"))), daemon=True).start()
            return self._send(200, {"ok": True})
        if p == "/api/voice":
            text = "testing my voice from the phone" if len(body) > 10 else ""
            if text:
                emit("transcript", text)
                emit("you", text)
                threading.Thread(target=scripted_reply, args=("voice", True), daemon=True).start()
            return self._send(200, {"text": text})
        if p == "/api/answer":
            j = json.loads(body or b"{}")
            if "q" in j and j["q"] != STATE["confirm"]:
                return self._send(409, {"error": "stale", "confirm": STATE["confirm"]})
            STATE["confirm"] = None
            emit("confirm_done", None)
            emit("note", "You said yes." if j.get("yes") else "You said no.")
            emit("tool", "Opening Minecraft") if j.get("yes") else None
            emit("express", ["wink", 2.0])
            threading.Timer(1.0, lambda: emit("reminder_fired", {"id": "r9", "text": "stretch your legs",
                                                                  "kind": "reminder", "at": time.time()})).start()
            threading.Timer(1.5, lambda: emit("thought_bubble", "Minecraft again? Classic.")).start()
            return self._send(200, {"ok": True})
        if p == "/api/stop":
            emit("busy", False)
            return self._send(200, {"ok": True})
        if p == "/api/unpair":
            return self._send(200, {"ok": True})
        return self._send(404, {"error": "not found"})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 47830
    print(f"mock phone link on http://127.0.0.1:{port}  (code 123456)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
