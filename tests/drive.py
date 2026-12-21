#!/usr/bin/env python3
"""Drives the Max phone app on an Android emulator against the fake PC (mock_server.py).

Real taps and typing go through adb; the page is read through the WebView's DevTools socket
(only open in the debug build). Saves screenshots and report.txt to test-results/.

python3 tests/drive.py DEBUG_APK RELEASE_APK
"""
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import websocket  # pip install websocket-client

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "test-results"
OUT.mkdir(exist_ok=True)
PKG = "io.maxbuddy.phone"
PORT = 47830
ADDRESS = f"10.0.2.2:{PORT}"          # the emulator's name for the computer it runs on
REPORT = []
PROBLEMS = []


def log(msg):
    print(msg, flush=True)
    REPORT.append(str(msg))


def problem(msg):
    log("PROBLEM: " + msg)
    PROBLEMS.append(msg)


def adb(*args, timeout=90):
    try:
        r = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
        return r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
    except subprocess.TimeoutExpired:
        return "TIMEOUT"


def sh(cmd, timeout=90):
    return adb("shell", cmd, timeout=timeout)


def shot(name):
    try:
        data = subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True, timeout=60).stdout
        (OUT / f"{name}.png").write_bytes(data)
        log(f"  screenshot {name}.png")
    except Exception as e:  # noqa: BLE001
        problem(f"screenshot {name} failed: {e}")


# ------------------------------------------------------------------ fake PC
MOCK = None


def start_pc():
    global MOCK
    MOCK = subprocess.Popen([sys.executable, str(HERE / "mock_server.py"), str(PORT), str(HERE / "phone_ui"),
                             str(OUT / "pc_requests.log")], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    time.sleep(1.5)


def stop_pc():
    if MOCK:
        MOCK.terminate()
        MOCK.wait(5)


# ------------------------------------------------------------------ native screens (uiautomator)
def nodes():
    for _ in range(4):
        out = sh("uiautomator dump /sdcard/ui.xml", timeout=40)
        xml = adb("exec-out", "cat", "/sdcard/ui.xml")
        if "<hierarchy" in xml:
            try:
                return list(ET.fromstring(xml[xml.index("<?xml") if "<?xml" in xml else xml.index("<hierarchy"):]).iter("node"))
            except (ET.ParseError, ValueError):
                pass
        time.sleep(1.5)
    log("  (uiautomator dump failed: " + out.strip()[:120] + ")")
    return []


def center(n):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds", "[0,0][0,0]")))
    return (x1 + x2) // 2, (y1 + y2) // 2


def find_native(res_id, wait=20):
    end = time.time() + wait
    while time.time() < end:
        for n in nodes():
            if n.get("resource-id") == f"{PKG}:id/{res_id}":
                return n
        time.sleep(1)
    return None


def native_text(res_id):
    n = find_native(res_id, wait=3)
    return n.get("text", "") if n is not None else ""


def resumed():
    out = sh("dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity'")
    return out.strip()


def keyboard_up():
    return "mInputShown=true" in sh("dumpsys input_method | grep mInputShown")


def hide_keyboard():
    if keyboard_up():
        sh("input keyevent 4")
        time.sleep(0.8)


# ------------------------------------------------------------------ the page (DevTools)
class Page:
    def __init__(self):
        self.ws = None
        self.next_id = 0
        self.replies = {}
        self.cond = threading.Condition()
        self.console = []
        self.dpr = 1.0
        self.off = (0, 0)

    def connect(self, wait=40):
        end = time.time() + wait
        while time.time() < end:
            unix = sh("cat /proc/net/unix | grep webview_devtools_remote")
            m = re.search(r"@?(webview_devtools_remote_\d+)", unix)
            if m:
                adb("forward", "--remove-all")
                adb("forward", "tcp:9222", "localabstract:" + m.group(1))
                try:
                    pages = json.load(urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=5))
                    pages = [p for p in pages if p.get("url", "").startswith(f"http://{ADDRESS}") and p.get("type") == "page"]
                    if pages:
                        self.ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=30,
                                                              suppress_origin=True)
                        threading.Thread(target=self._reader, daemon=True).start()
                        self.call("Runtime.enable")
                        self.call("Log.enable")
                        return True
                except Exception as e:  # noqa: BLE001
                    log(f"  (devtools not ready: {e})")
            time.sleep(1.5)
        return False

    def _reader(self):
        while True:
            try:
                msg = json.loads(self.ws.recv())
            except Exception:  # noqa: BLE001
                return
            if "id" in msg:
                with self.cond:
                    self.replies[msg["id"]] = msg
                    self.cond.notify_all()
            elif msg.get("method") == "Runtime.consoleAPICalled":
                p = msg["params"]
                text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
                self.console.append(f"console.{p.get('type')}: {text}")
            elif msg.get("method") == "Runtime.exceptionThrown":
                d = msg["params"]["exceptionDetails"]
                self.console.append("EXCEPTION: " + (d.get("exception", {}).get("description") or d.get("text", "")))
            elif msg.get("method") == "Log.entryAdded":
                e = msg["params"]["entry"]
                self.console.append(f"log.{e.get('level')}: {e.get('text')} {e.get('url', '')}")

    def call(self, method, params=None, timeout=30):
        self.next_id += 1
        i = self.next_id
        self.ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
        end = time.time() + timeout
        with self.cond:
            while i not in self.replies and time.time() < end:
                self.cond.wait(0.5)
            return self.replies.pop(i, {})

    def js(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        return r.get("result", {}).get("result", {}).get("value")

    def wait(self, expr, timeout=20, what=""):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.js(expr):
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.5)
        if what:
            problem("timed out waiting for " + what)
        return False

    def visible(self, el_id):
        return bool(self.js(f"""(()=>{{const e=document.getElementById({json.dumps(el_id)});
            if(!e) return false; const r=e.getBoundingClientRect(), s=getComputedStyle(e);
            return !e.closest('[hidden]') && s.display!='none' && s.visibility!='hidden' && r.width>0 && r.height>0}})()"""))

    def rect(self, el_id):
        return self.js(f"""(()=>{{const e=document.getElementById({json.dumps(el_id)}); if(!e) return null;
            e.scrollIntoView({{block:'center', inline:'center'}}); const r=e.getBoundingClientRect();
            return [r.left+r.width/2, r.top+r.height/2, r.width, r.height]}})()""")

    def calibrate(self, w, h):
        """Taps once on a harmless spot and asks the page where it landed, to map page points to the screen."""
        self.dpr = float(self.js("devicePixelRatio") or 1)
        self.js("window.__tap=null; addEventListener('pointerdown', e => { window.__tap=[e.clientX, e.clientY] }, {capture:true, once:true})")
        sx, sy = w // 2, int(h * 0.09)
        sh(f"input tap {sx} {sy}")
        time.sleep(0.8)
        got = self.js("window.__tap")
        if got:
            self.off = (sx - got[0] * self.dpr, sy - got[1] * self.dpr)
            log(f"  page scale {self.dpr}, page starts at screen {self.off[0]:.0f},{self.off[1]:.0f}")
        else:
            problem("calibration tap didn't reach the page")
        return bool(got)

    def screen_xy(self, el_id):
        r = self.rect(el_id)
        if not r:
            problem(f"#{el_id} not on the page")
            return None
        time.sleep(0.3)
        r = self.rect(el_id)
        return int(self.off[0] + r[0] * self.dpr), int(self.off[1] + r[1] * self.dpr)

    def tap(self, el_id):
        xy = self.screen_xy(el_id)
        if xy:
            sh(f"input tap {xy[0]} {xy[1]}")
            log(f"  tapped #{el_id}")
            time.sleep(0.6)
        return xy

    def hold(self, el_id, ms):
        xy = self.screen_xy(el_id)
        if xy:
            sh(f"input swipe {xy[0]} {xy[1]} {xy[0]} {xy[1]} {ms}")
            log(f"  held #{el_id} for {ms} ms")
        return xy

    def chat_text(self):
        return self.js("document.getElementById('chat').innerText") or ""


def type_text(t):
    sh("input text '" + t.replace(" ", "%s") + "'")
    time.sleep(0.5)


def crash_check(tag):
    lc = adb("logcat", "-d", "-b", "crash")
    if PKG in lc or "FATAL EXCEPTION" in lc:
        problem(f"app crashed ({tag}):\n" + lc[-3000:])
        return True
    return False


# ------------------------------------------------------------------ the test
def setup_screen(tag):
    """On the native setup screen: type the PC's address and press Connect."""
    n = find_native("address", wait=25)
    if n is None:
        problem(f"[{tag}] setup screen didn't show (resumed: {resumed()})")
        return False
    shot(f"{tag}_01_setup")
    x, y = center(n)
    sh(f"input tap {x} {y}")
    time.sleep(0.5)
    sh("input keyevent KEYCODE_MOVE_END")
    for _ in range(30):
        sh("input keyevent KEYCODE_DEL")
    type_text(ADDRESS)
    hide_keyboard()
    c = find_native("connect", wait=5)
    if c is None:
        problem(f"[{tag}] no Connect button")
        return False
    x, y = center(c)
    sh(f"input tap {x} {y}")
    log(f"  [{tag}] typed {ADDRESS} and pressed Connect")
    end = time.time() + 20
    while time.time() < end:
        if "MainActivity" in resumed():
            return True
        time.sleep(1)
    problem(f"[{tag}] Connect didn't open the main screen; status: {native_text('status')!r}")
    shot(f"{tag}_01b_setup_stuck")
    return False


def full_test(apk):
    log("=== Debug build: full walk-through ===")
    log(adb("install", "-r", "-g", apk).strip()[-200:])
    sh(f"pm grant {PKG} android.permission.RECORD_AUDIO")
    sh(f"pm grant {PKG} android.permission.POST_NOTIFICATIONS")
    sh(f"appops set {PKG} SCHEDULE_EXACT_ALARM allow")
    adb("logcat", "-c", "-b", "all")
    size = re.search(r"(\d+)x(\d+)", sh("wm size"))
    w, h = int(size.group(1)), int(size.group(2))
    log(f"  screen {w}x{h}")
    sh(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    if not setup_screen("A"):
        return
    page = Page()
    if not page.connect():
        problem("couldn't reach the page through DevTools")
        shot("A_02_page")
        return
    if not page.wait("document.readyState=='complete'", 20, "the page to load"):
        return
    time.sleep(2)
    page.wait("!document.getElementById('pair').hidden || !document.getElementById('app').hidden", 15, "pair or app screen")
    shot("A_02_pair")
    log("  bridge present in page: " + str(page.js("!!window.MaxPhone")))
    page.calibrate(w, h)

    # pairing: a wrong code first, then the right one
    page.tap("code")
    type_text("111111")
    sh("input keyevent 66")
    time.sleep(2)
    log("  wrong code message: " + repr(page.js("document.getElementById('pairMsg').innerText")))
    shot("A_03_wrong_code")
    page.js("document.getElementById('code').value=''")
    page.tap("code")
    type_text("123456")
    sh("input keyevent 66")
    if page.wait("!document.getElementById('app').hidden", 15, "the app screen after pairing"):
        log("  paired; token kept by the app: " + str(bool(page.js("window.MaxPhone.getToken()"))))
    hide_keyboard()
    time.sleep(3)
    shot("A_04_chat")

    # typed chat with Max's voice on
    if page.visible("hear"):
        page.tap("hear")
        log("  hear-his-voice now: " + repr(page.js("document.getElementById('hear').getAttribute('aria-pressed') || document.getElementById('hear').className")))
    page.tap("msg")
    type_text("hello max")
    shot("A_05_typing")
    page.tap("send")
    if not page.wait("document.getElementById('chat').innerText.includes('pocket')", 15, "Max's typed reply"):
        sh("input keyevent 66")
    hide_keyboard()
    page.wait("!document.getElementById('confirm').hidden", 8, "the yes/no box")
    time.sleep(1.5)
    shot("A_06_reply_and_confirm")
    page.tap("yes")
    page.wait("document.getElementById('confirm').hidden", 8, "the yes/no box to close")
    time.sleep(3)
    shot("A_07_after_yes")

    # hold-to-talk with the real mic button
    if page.visible("mic"):
        page.hold("mic", 2500)
        time.sleep(1)
        if page.wait("document.getElementById('chat').innerText.toLowerCase().includes('testing my voice')", 15,
                     "the voice transcript"):
            log("  voice: the recording reached the PC and came back as words")
        log("  mic hint now: " + repr(page.js("document.getElementById('micHint').innerText")))
        time.sleep(3)
        shot("A_08_voice")
    else:
        problem("the mic button is hidden in the app")

    for tab, name in (("t-mind", "mind"), ("t-mem", "memories"), ("t-brain", "brain"), ("t-more", "more")):
        page.tap(tab)
        time.sleep(3)
        shot(f"A_09_{name}")
    page.tap("testNotify")
    time.sleep(2)
    notes = sh(f"dumpsys notification --noredact | grep -A3 'pkg={PKG}' | head -20")
    log("  test notification posted: " + str(PKG in notes))
    sh("cmd statusbar expand-notifications")
    time.sleep(2)
    shot("A_10_notification")
    sh("cmd statusbar collapse")
    time.sleep(1)

    alarms = sh(f"dumpsys alarm | grep -c {PKG}")
    log(f"  alarm lines for the app (reminders + sync): {alarms.strip()}")
    pend = sh(f"dumpsys alarm | grep -B1 -A4 'pkg={PKG}\\|{PKG}' | head -40")
    (OUT / "alarms.txt").write_text(pend)

    # back to chat, leave the app and come back
    page.tap("t-chat")
    sh("input keyevent 3")
    time.sleep(2)
    sh(f"am start -n {PKG}/.MainActivity")
    time.sleep(4)
    shot("A_11_came_back")

    # the PC goes away
    stop_pc()
    time.sleep(6)
    shot("A_12_pc_off_in_page")
    sh(f"am force-stop {PKG}")
    sh(f"am start -n {PKG}/.MainActivity")
    time.sleep(8)
    shot("A_13_offline_screen")
    log("  offline screen shown: " + str(find_native("retry", wait=5) is not None))
    start_pc()
    r = find_native("retry", wait=3)
    if r is not None:
        x, y = center(r)
        sh(f"input tap {x} {y}")
        time.sleep(6)
    shot("A_14_back_online")

    if page.ws:
        try:
            page.ws.close()
        except Exception:  # noqa: BLE001
            pass
    p2 = Page()
    if p2.connect(20):
        log("  after restart, still paired: " + str(p2.wait("!document.getElementById('app').hidden", 10)))
        time.sleep(1)
        page.console += p2.console
    (OUT / "page_console.txt").write_text("\n".join(page.console))
    bad = [c for c in page.console if c.startswith(("EXCEPTION", "console.error", "log.error"))]
    log(f"  page console: {len(page.console)} lines, {len(bad)} errors")
    for b in bad[:15]:
        problem("page: " + b[:300])
    crash_check("debug")


def release_test(apk):
    log("=== Release build (the one you install): smoke test ===")
    adb("uninstall", PKG)
    adb("logcat", "-c", "-b", "all")
    log(adb("install", "-r", apk).strip()[-200:])
    sh(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    if setup_screen("B"):
        time.sleep(8)
        shot("B_02_page")
        log("  release: page screen is up: " + str("MainActivity" in resumed()))
    crash_check("release")


def main():
    debug_apk, release_apk = sys.argv[1], sys.argv[2]
    start_pc()
    try:
        full_test(debug_apk)
    except Exception as e:  # noqa: BLE001
        problem(f"test stopped early: {type(e).__name__}: {e}")
        shot("A_99_where_it_stopped")
    try:
        start_pc() if MOCK is None or MOCK.poll() is not None else None
        release_test(release_apk)
    except Exception as e:  # noqa: BLE001
        problem(f"release test stopped early: {type(e).__name__}: {e}")
    finally:
        stop_pc()
    (OUT / "logcat.txt").write_text(adb("logcat", "-d", "-v", "time", "-b", "main,crash")[-400000:])
    log("")
    log(f"PROBLEMS: {len(PROBLEMS)}")
    (OUT / "report.txt").write_text("\n".join(REPORT) + "\n")


if __name__ == "__main__":
    main()
