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
REMIND_AT = time.time() + 150       # the fake PC's test reminder goes off 2.5 minutes after the test starts
PAIR_XY = None                       # where the pairing code box is on screen (found in the debug run)


def start_pc():
    global MOCK
    MOCK = subprocess.Popen([sys.executable, str(HERE / "mock_server.py"), str(PORT), str(HERE / "phone_ui"),
                             str(OUT / "pc_requests.log"), str(REMIND_AT)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    time.sleep(1.5)


def pc_log():
    f = OUT / "pc_requests.log"
    return f.read_text() if f.exists() else ""


def stop_pc():
    if MOCK:
        MOCK.terminate()
        MOCK.wait(5)


# ------------------------------------------------------------------ native screens (uiautomator)
LAST_DUMP = [""]


def nodes():
    out = ""
    for _ in range(4):
        sh("rm -f /sdcard/ui.xml")
        out = sh("uiautomator dump /sdcard/ui.xml", timeout=40)
        xml = adb("exec-out", "cat", "/sdcard/ui.xml")
        if "<hierarchy" in xml:
            LAST_DUMP[0] = xml
            try:
                found = list(ET.fromstring(xml[xml.index("<hierarchy"):xml.rindex("</hierarchy>") + 12]).iter("node"))
            except (ET.ParseError, ValueError) as e:
                log(f"  (couldn't read the screen dump: {e})")
                found = []
            # a system "isn't responding" box covering the app: press Wait
            for n in found:
                if n.get("resource-id") == "android:id/aerr_wait":
                    log("  (a system 'not responding' box was up; pressed Wait)")
                    sh("input tap %d %d" % center(n))
                    time.sleep(2)
                    break
            else:
                return found
        time.sleep(1.5)
    log("  (uiautomator dump failed: " + out.strip()[:160] + ")")
    return []


def center(n):
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", n.get("bounds", "[0,0][0,0]")))
    return (x1 + x2) // 2, (y1 + y2) // 2


FAILS = [0]


def find_native(res_id, wait=20, quiet=False):
    end = time.time() + wait
    while time.time() < end:
        for n in nodes():
            if n.get("resource-id") in (f"{PKG}:id/{res_id}", res_id):
                return n
        time.sleep(1)
    if not quiet:
        FAILS[0] += 1
        name = f"notfound_{FAILS[0]}_{res_id.split('/')[-1]}"
        (OUT / f"{name}.xml").write_text(LAST_DUMP[0])
        ids = sorted(set(re.findall(r'resource-id="([^"]+)"', LAST_DUMP[0])))
        pk = sorted(set(re.findall(r'package="([^"]+)"', LAST_DUMP[0])))
        log(f"  (no {res_id} on screen; screen shows packages {pk}, ids {ids[:12]})")
        shot(name)
    return None


def native_text(res_id):
    n = find_native(res_id, wait=3, quiet=True)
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
        self.contexts = {}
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
            elif msg.get("method") == "Runtime.executionContextCreated":
                c = msg["params"]["context"]
                self.contexts[c["id"]] = c
            elif msg.get("method") == "Runtime.executionContextDestroyed":
                self.contexts.pop(msg["params"].get("executionContextId"), None)
            elif msg.get("method") == "Runtime.executionContextsCleared":
                self.contexts.clear()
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

    def bridge_in_frames(self):
        """Which frames can see window.MaxPhone (only the PC's own page should)."""
        out = []
        for cid, c in list(self.contexts.items()):
            r = self.call("Runtime.evaluate", {"expression": "typeof window.MaxPhone", "contextId": cid,
                                               "returnByValue": True})
            v = r.get("result", {}).get("result", {}).get("value")
            out.append((c.get("origin") or "?", c.get("name") or "", v))
        return out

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
    global PAIR_XY
    log("=== Debug build: full walk-through ===")
    log(adb("install", "-r", "-g", apk).strip()[-200:])
    sh(f"pm grant {PKG} android.permission.RECORD_AUDIO")
    sh(f"pm grant {PKG} android.permission.POST_NOTIFICATIONS")
    sh(f"appops set {PKG} SCHEDULE_EXACT_ALARM allow")
    adb("logcat", "-c", "-b", "all")
    size = re.search(r"(\d+)x(\d+)", sh("wm size"))
    w, h = int(size.group(1)), int(size.group(2))
    log(f"  screen {w}x{h}")
    sh("am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS")
    sh("input keyevent 82")   # wake/unlock
    sh(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(4)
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
    log("  bridge in page: " + str(page.js("!window.MaxPhone ? 'none' : (typeof window.MaxPhone.getToken === 'function' ? 'legacy' : 'v2 (origin-scoped)')")))
    page.calibrate(w, h)
    PAIR_XY = page.screen_xy("code")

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
        log("  paired")
    hide_keyboard()
    time.sleep(3)
    shot("A_04_chat")

    # typed chat; "hear him on this phone" is on by default, so his voice should play here
    log("  hear him on this phone: " + repr(page.js("document.getElementById('hear').getAttribute('aria-pressed')")))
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
    played = "GET /api/audio/a1" in pc_log()
    log("  his voice clip fetched by the phone: " + str(played))
    if not played:
        problem("his voice clip wasn't fetched for a typed message with 'hear him' on")
    log("  player: " + repr(page.js("(()=>{const p=document.getElementById('player');return p?{src:!!p.src,paused:p.paused,t:p.currentTime,err:p.error&&p.error.code}:null})()")))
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
        m = re.findall(r"POST /api/voice\?audio=(\d) len=(\d+)", pc_log())
        log(f"  voice upload: {m[-1] if m else 'none'}")
        log("  mic hint now: " + repr(page.js("document.getElementById('micHint').innerText")))
        time.sleep(3)
        shot("A_08_voice")
    else:
        problem("the mic button is hidden in the app")

    for tab, name in (("t-mind", "mind"), ("t-mem", "memories"), ("t-brain", "brain"), ("t-more", "more")):
        page.tap(tab)
        time.sleep(3)
        shot(f"A_09_{name}")
        if name == "brain":
            frames = page.bridge_in_frames()
            log(f"  MaxPhone per frame (origin, typeof): {frames}")
            leaks = [f for f in frames if f[0] != f"http://{ADDRESS}" and f[2] not in ("undefined", None)]
            if leaks:
                problem(f"the bridge is visible in other frames: {leaks}")
    page.tap("testNotify")
    time.sleep(2)
    log("  test notification toast: " + repr(page.js("document.getElementById('toast').innerText")))
    notes = sh("dumpsys notification --noredact")
    log("  test notification posted: " + str("This is how his reminders will look" in notes))

    # "Change PC address" and then Back: should come back to Max, still paired
    page.tap("changeAddr2")
    time.sleep(2)
    n = find_native("address", wait=10)
    log("  change address opens setup with the address filled in: " +
        str(n is not None and ADDRESS in (n.get("text") or "")))
    log("  setup status line (should be empty here): " + repr(native_text("status")))
    shot("A_10_change_address")
    sh("input keyevent 4")
    time.sleep(4)
    log("  back from setup returns to Max: " + str("MainActivity" in resumed()))
    page.ws.close()
    page2 = Page()
    if not page2.connect(20):
        problem("no page after Back from setup")
        shot("A_11_back_from_setup")
        return
    page2.wait("!document.getElementById('app').hidden", 15, "still paired after Back")
    page2.off, page2.dpr = page.off, page.dpr
    page2.console = page.console + page2.console
    page = page2
    shot("A_11_back_from_setup")

    # his reminder goes off as a phone notification
    wait = REMIND_AT + 15 - time.time()
    if wait > 0:
        log(f"  waiting {wait:.0f}s for the test reminder")
        time.sleep(wait)
    notes = sh("dumpsys notification --noredact")
    fired = "test reminder from Max" in notes
    log("  reminder went off as a notification: " + str(fired))
    if not fired:
        problem("the test reminder didn't show as a notification")
        (OUT / "alarms.txt").write_text("\n".join(l for l in sh("dumpsys alarm").splitlines() if PKG in l))
    sh("cmd statusbar expand-notifications")
    time.sleep(2)
    shot("A_12_notifications")
    sh("cmd statusbar collapse")
    time.sleep(1)

    # leave the app and come back
    sh("input keyevent 3")
    time.sleep(2)
    sh(f"am start -n {PKG}/.MainActivity")
    time.sleep(4)
    shot("A_13_came_back")
    acts = sh("dumpsys activity activities")
    n_main = len(set(re.findall(r"ActivityRecord\{(\w+) u0 io\.maxbuddy\.phone/\.MainActivity", acts)))
    log(f"  MainActivity windows after coming back: {n_main}")
    if n_main > 1:
        problem(f"{n_main} copies of the main screen are open")
    page.ws.close()
    p_back = Page()
    if p_back.connect(20):
        p_back.off, p_back.dpr = page.off, page.dpr
        p_back.console = page.console + p_back.console
        page = p_back

    # the PC goes away and comes back while the app is open
    stop_pc()
    time.sleep(6)
    shot("A_14_pc_off_in_page")
    start_pc()
    back = page.wait("document.getElementById('banner').hidden && !document.getElementById('app').hidden", 40)
    log("  page reconnected by itself when the PC came back: " + str(back))
    if not back:
        problem("the page didn't reconnect by itself when the PC came back")
    time.sleep(2)
    shot("A_15_pc_back_in_page")
    page.ws.close()
    (OUT / "page_console.txt").write_text("\n".join(page.console))
    expected = ("ERR_CONNECTION_REFUSED", "ERR_EMPTY_RESPONSE", "ERR_CONNECTION_RESET", "/api/pair")  # PC off / wrong code
    bad = [c for c in page.console if c.startswith(("EXCEPTION", "console.error", "log.error"))
           and not any(x in c for x in expected)]
    log(f"  page console: {len(page.console)} lines, {len(bad)} unexpected errors")
    for b in bad[:15]:
        problem("page: " + b[:300])

    # the app is opened while the PC is off: the "PC isn't answering" screen, then Retry
    stop_pc()
    log("  force-stop: " + sh(f"am force-stop {PKG}").strip())
    time.sleep(2)
    log("  start: " + sh(f"am start -W -n {PKG}/.MainActivity").strip().replace("\n", " | ")[:400])
    time.sleep(2)
    shot("A_16_opening_with_pc_off")
    log("  resumed: " + resumed())
    time.sleep(6)
    shot("A_17_offline_screen")
    r = find_native("retry", wait=8)
    log("  offline screen shown: " + str(r is not None))
    if r is None:
        problem("the 'PC isn't answering' screen didn't show when the PC was off")
    start_pc()
    if r is not None:
        x, y = center(r)
        sh(f"input tap {x} {y}")
        time.sleep(6)
    shot("A_18_retry")
    p3 = Page()
    if p3.connect(20):
        log("  after Retry, the page is back and still paired: " +
            str(p3.wait("!document.getElementById('app').hidden", 15)))
        p3.ws.close()
    crash_check("debug")
    (OUT / "logcat_debug.txt").write_text(adb("logcat", "-d", "-v", "time", "-b", "main,system,crash")[-600000:])


def release_test(apk):
    log("=== Release build (the one you install): smoke test ===")
    adb("uninstall", PKG)
    adb("logcat", "-c", "-b", "all")
    log(adb("install", "-r", apk).strip()[-200:])
    sh(f"appops set {PKG} SCHEDULE_EXACT_ALARM allow")
    sh(f"am start -W -n {PKG}/.MainActivity")
    time.sleep(3)
    if find_native("address", wait=25) is None:
        problem(f"[B] setup screen didn't show (resumed: {resumed()})")
        return
    # a wrong address first
    n = find_native("address", wait=5)
    x, y = center(n)
    sh(f"input tap {x} {y}")
    type_text("10.0.2.2:1")
    hide_keyboard()
    c = find_native("connect", wait=5)
    sh("input tap %d %d" % center(c))
    time.sleep(6)
    log("  wrong address says: " + repr(native_text("status")))
    shot("B_01_wrong_address")
    # Find my PC (scans this network for Max)
    f = find_native("find", wait=5)
    sh("input tap %d %d" % center(f))
    time.sleep(1)
    shot("B_02_finding")
    found = None
    end = time.time() + 40
    while time.time() < end and found is None:
        for nd in nodes():
            if nd.get("resource-id", "").endswith(":id/found_list"):
                kids = [k for k in nd.iter("node") if k is not nd and k.get("text")]
                if kids:
                    found = kids[0]
        time.sleep(2)
    log("  Find my PC: " + (repr(found.get("text")) if found is not None else "found nothing") +
        "; status " + repr(native_text("status")))
    shot("B_03_found")
    if found is not None:
        sh("input tap %d %d" % center(found))
        time.sleep(2)
        if "MainActivity" not in resumed() and "Checking" not in native_text("status"):
            fld = find_native("address", wait=3, quiet=True)
            if fld is not None and "47830" not in (fld.get("text") or ""):
                problem("tapping the found PC did nothing the first time")
                sh("input tap %d %d" % center(found))
    else:
        problem("Find my PC didn't find the PC (it may be on another network in the emulator)")
        sh("input tap %d %d" % center(n))
        for _ in range(20):
            sh("input keyevent KEYCODE_DEL")
        type_text(ADDRESS)
        hide_keyboard()
        sh("input tap %d %d" % center(c))
    time.sleep(4)
    allow = find_native("com.android.permissioncontroller:id/permission_allow_button", wait=8, quiet=True)
    if allow is not None:
        shot("B_04_notification_permission")
        sh("input tap %d %d" % center(allow))
        log("  allowed notifications")
        time.sleep(3)
    shot("B_05_pair")
    before = pc_log().count("POST /api/pair")
    if PAIR_XY:
        sh(f"input tap {PAIR_XY[0]} {PAIR_XY[1]}")
        time.sleep(1)
        type_text("123456")
        sh("input keyevent 66")
        time.sleep(5)
        hide_keyboard()
        time.sleep(2)
    paired = pc_log().count("POST /api/pair") > before and pc_log().rstrip().endswith("auth=yes")
    log("  release: paired and talking to the PC: " + str(paired))
    if not paired:
        problem("release build: pairing didn't go through")
    shot("B_06_chat")
    sh("input keyevent 4")
    time.sleep(2)
    log("  Back from chat leaves the app: " + str(PKG not in resumed()))
    sh(f"am start -n {PKG}/.MainActivity")
    time.sleep(6)
    shot("B_07_reopened")
    crash_check("release")


def settle():
    """A fresh emulator is slow for a while (its launcher can show 'not responding'). Wait that out first."""
    sh("settings put global hide_error_dialogs 1")
    sh("settings put secure immersive_mode_confirmations confirmed")
    sh("input keyevent 82")
    sh("input keyevent 3")
    end = time.time() + 120
    calm = 0
    while time.time() < end and calm < 3:
        busy = "Application Not Responding" in sh("dumpsys window windows | grep -i 'not responding'")
        load = sh("cat /proc/loadavg").split()
        calm = calm + 1 if (not busy and load and float(load[0]) < 4.0) else 0
        time.sleep(5)
    log(f"  emulator settled (load {sh('cat /proc/loadavg').split()[:1]})")


def main():
    global REMIND_AT
    debug_apk, release_apk = sys.argv[1], sys.argv[2]
    settle()
    REMIND_AT = time.time() + 150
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
