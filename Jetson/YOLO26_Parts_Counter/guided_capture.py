#!/usr/bin/env python3
"""Guided dataset capture for the ChinarSoft YOLO26 parts video.

Browser (http://<jetson-ip>:8097): live view + big instruction for the next shot + Save/Back buttons.
Terminal: press Enter = save, r = retake previous, q = quit.  Terminal output is English only.
Progress is kept in progress.json, so the session can be stopped and resumed.
"""
import csv, html, json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

PORT = int(os.environ.get("PORT", 8097))
SOURCE = os.environ.get("SOURCE", "0")          # camera index, or an image path for testing
SHOTS = "shots.csv"
OUT_DIR = "dataset/images"
LOG = "captured.csv"
PROG = "progress.json"

os.makedirs(OUT_DIR, exist_ok=True)
shots = list(csv.DictReader(open(SHOTS, encoding="utf-8")))
idx = json.load(open(PROG))["next"] if os.path.exists(PROG) else 0

frame, jpg, lock = None, None, threading.Lock()
flash_until = 0.0


def open_camera():
    if SOURCE.isdigit():
        cap = cv2.VideoCapture(int(SOURCE), cv2.CAP_V4L2)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(3, 1920); cap.set(4, 1080); cap.set(cv2.CAP_PROP_FPS, 30)
        return cap
    return None


def grab():
    global frame, jpg
    cap = open_camera()
    test = None if cap else cv2.imread(SOURCE)
    while True:
        if cap:
            ok, f = cap.read()
            if not ok:
                print(time.strftime("%H:%M:%S"), "camera read FAILED", flush=True)
                time.sleep(0.2); continue
        else:
            f = test.copy(); time.sleep(0.05)
        s = cv2.resize(f, (960, 540)); h, w = s.shape[:2]
        for i in range(1, 4):
            cv2.line(s, (w * i // 4, 0), (w * i // 4, h), (0, 255, 255), 1)
            cv2.line(s, (0, h * i // 4), (w, h * i // 4), (0, 255, 255), 1)
        if time.time() < flash_until:
            cv2.rectangle(s, (0, 0), (w - 1, h - 1), (0, 255, 0), 14)
        _, j = cv2.imencode(".jpg", s, [cv2.IMWRITE_JPEG_QUALITY, 80])
        with lock:
            frame, jpg = f, j.tobytes()


def save_progress():
    json.dump({"next": idx}, open(PROG, "w"))


def do_save():
    global idx, flash_until
    if idx >= len(shots):
        print("All shots done.", flush=True); return
    with lock:
        f = None if frame is None else frame.copy()
    if f is None:
        print("No camera frame yet.", flush=True); return
    s = shots[idx]
    name = f"shot_{int(s['shot']):03d}_{s['block']}.jpg"
    cv2.imwrite(os.path.join(OUT_DIR, name), f, [cv2.IMWRITE_JPEG_QUALITY, 95])
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new: w.writerow(["file", "shot", "time"])
        w.writerow([name, s["shot"], time.strftime("%Y-%m-%d %H:%M:%S")])
    idx += 1; save_progress(); flash_until = time.time() + 0.6
    print(f"{time.strftime('%H:%M:%S')}  saved {name:24s} [{idx:3d}/{len(shots)}]", flush=True)


def do_back():
    global idx
    if idx > 0:
        idx -= 1; save_progress()
        print(f"{time.strftime('%H:%M:%S')}  retake shot {int(shots[idx]['shot']):03d}", flush=True)


def state():
    if idx >= len(shots):
        return {"done": True, "i": idx, "n": len(shots)}
    s = shots[idx]
    nxt = shots[idx + 1] if idx + 1 < len(shots) else None
    return {"done": False, "i": idx + 1, "n": len(shots), "block": s["block"],
            "change": s["change"], "arrange": s["arrange"], "content": s["content"],
            "plate": s["plate"], "next": nxt["change"] if nxt else ""}


PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>ChinarSoft capture</title>
<style>body{margin:0;background:#111;color:#eee;font-family:Segoe UI,Arial;display:flex;flex-wrap:wrap;gap:16px;padding:12px;box-sizing:border-box}
img{width:min(960px,62vw);height:auto;aspect-ratio:16/9;border:1px solid #333;align-self:flex-start}#p{flex:1;min-width:300px}
.n{font-size:28px;color:#f80}.c{font-size:clamp(22px,2.4vw,34px);font-weight:700;margin:14px 0;color:#7cf}
.a{font-size:clamp(18px,2vw,28px);color:#ff6;margin-bottom:14px}.t{font-size:20px;color:#aaa}.x{font-size:16px;color:#777;margin-top:18px}
button{font-size:26px;padding:14px 26px;margin:18px 10px 0 0;border:0;border-radius:8px;cursor:pointer}
#s{background:#2a2;color:#fff}#b{background:#555;color:#fff}</style></head><body>
<img src="/stream"><div id="p"><div class="n" id="n"></div><div class="c" id="c"></div>
<div class="a" id="a"></div><div class="t" id="t"></div>
<button id="s" onclick="post('/save')">Save (Space)</button><button id="b" onclick="post('/back')">Back (B)</button>
<div class="x" id="x"></div></div>
<script>
function post(u){fetch(u,{method:'POST'}).then(load)}
function load(){fetch('/state').then(r=>r.json()).then(s=>{
 if(s.done){n.textContent='DONE: '+s.n+' shots';c.textContent='';a.textContent='';t.textContent='';x.textContent='';return}
 n.textContent='Shot '+s.i+' / '+s.n+'   ·   Block '+s.block+(s.plate=='no'?'   ·   NO PLATE':'');
 c.textContent=s.change; a.textContent='Arrange: '+s.arrange; t.textContent='On the plate: '+s.content;
 x.textContent=s.next?('Next: '+s.next):''})}
document.addEventListener('keydown',e=>{if(e.code=='Space'){e.preventDefault();post('/save')} if(e.key=='b'||e.key=='B')post('/back')});
load();setInterval(load,700);
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def _send(self, code, ctype, body):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache"); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            return self._send(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
        if self.path == "/state":
            return self._send(200, "application/json", json.dumps(state(), ensure_ascii=False).encode("utf-8"))
        if self.path == "/snap":
            with lock: f = frame.copy()
            cv2.imwrite("frame_full.jpg", f)
            return self._send(200, "text/plain", b"saved frame_full.jpg")
        if self.path != "/stream":
            return self._send(404, "text/plain", b"not found")
        self.send_response(200); self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame"); self.end_headers()
        try:
            while True:
                with lock: j = jpg
                if j:
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(j)).encode() + b"\r\n\r\n" + j + b"\r\n")
                    self.wfile.flush()
                time.sleep(0.1)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        if self.path == "/save": do_save()
        elif self.path == "/back": do_back()
        self._send(200, "text/plain", b"ok")

    def log_message(self, *a):
        pass


threading.Thread(target=grab, daemon=True).start()
srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
print(f"Guided capture  |  shots: {len(shots)}  |  next: {idx + 1}  |  browser: http://<jetson-ip>:{PORT}", flush=True)
print("Enter = save   r = retake previous   q = quit", flush=True)
try:
    for line in sys.stdin:
        cmd = line.strip().lower()
        if cmd == "q": break
        elif cmd == "r": do_back()
        else: do_save()
        if idx >= len(shots):
            print("All shots done.", flush=True)
except KeyboardInterrupt:
    pass
srv.shutdown()
print("Stopped. Images in", OUT_DIR, flush=True)
