#!/usr/bin/env python3
"""ChinarSoft — plate counting station (YOLO26 + colour by HSV) on Jetson.

Live view:  http://<jetson-ip>:8097      (boxes + colour labels + counts)
Logs:       runs_demo/<session>/frames/NNNNNN.jpg   raw 1920x1080 camera frames
            runs_demo/<session>/frames.jsonl        per-frame detections, colours, state, inference ms
            runs_demo/<session>/plates.csv          one row per locked plate
Terminal:   q + Enter = stop.   English output only.
"""
import cv2, json, math, os, sys, threading, time
from collections import Counter, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

MODEL = os.environ.get("MODEL", "runs/detect/parts26/weights/best.engine")
SOURCE = os.environ.get("SOURCE", "0")
PORT = int(os.environ.get("PORT", 8097))
FPS = float(os.environ.get("FPS", 15))
CONF = float(os.environ.get("CONF", 0.35))
SAVE = os.environ.get("SAVE", "1") == "1"
CALIB = os.environ.get("CALIB", "colors.json")

# HSV centroids (OpenCV H 0-180), one or more per colour. colors.json (calibrated before each session) overrides.
COLORS = {
    "button": {"blue": (114, 255, 70), "yellow": (22, 150, 124), "green": (68, 110, 34), "pink": (155, 73, 117),
               "orange": (3, 205, 137), "dark pink": (168, 255, 90), "red": (179, 255, 86)},
    "magnet": {"blue": (115, 255, 68), "green": (96, 252, 42), "yellow": (15, 193, 133)},
}
if os.path.exists(CALIB):
    COLORS = json.load(open(CALIB))
NAMES = {0: "button", 1: "magnet", 2: "plate"}
STABLE_FRAMES = int(FPS * 1.0)      # counts unchanged + no motion for ~1 s -> lock
GONE_FRAMES = int(FPS * 0.7)        # no plate for ~0.7 s -> plate left
MOTION_TH = 4.0                     # mean abs diff on 160x90 gray


def hue_dist(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


def colour_of(hsv_crop, kind):
    h, w = hsv_crop.shape[:2]
    yy, xx = np.mgrid[:h, :w]
    r = min(h, w) / 2
    d = np.hypot(xx - w / 2, yy - h / 2)
    a, b = (0.35, 0.8) if kind == "button" else (0.55, 0.85)
    m = (d > a * r) & (d < b * r)
    m &= ~((hsv_crop[:, :, 2] > 225) & (hsv_crop[:, :, 1] < 70))          # drop glare
    if m.sum() < 20:
        return "?", 0.0, (0, 0, 0)
    hh = hsv_crop[:, :, 0][m].astype(np.float32) * math.pi / 90
    H = (math.degrees(math.atan2(np.sin(hh).mean(), np.cos(hh).mean())) / 2) % 180
    S = float(np.median(hsv_crop[:, :, 1][m])); V = float(np.median(hsv_crop[:, :, 2][m]))
    best, bd = "?", 1e9
    for name, cents in COLORS[kind].items():
        for ch, cs, cv in (cents if isinstance(cents[0], (list, tuple)) else [cents]):
            dd = (hue_dist(H, ch) / 90 * 2.0) ** 2 + ((S - cs) / 255 * 1.2) ** 2 + ((V - cv) / 255 * 0.6) ** 2
            if dd < bd:
                best, bd = name, dd
    return best, math.sqrt(bd), (round(H), round(S), round(V))


class Camera:
    def __init__(self):
        self.frame, self.n, self.lock = None, 0, threading.Lock()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        if SOURCE.isdigit():
            cap = cv2.VideoCapture(int(SOURCE), cv2.CAP_V4L2)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            cap.set(3, 1920); cap.set(4, 1080); cap.set(cv2.CAP_PROP_FPS, 30)
            while True:
                ok, f = cap.read()
                if not ok:
                    print(time.strftime("%H:%M:%S"), "camera read FAILED", flush=True); time.sleep(0.2); continue
                with self.lock: self.frame, self.n = f, self.n + 1
        else:  # test: folder of images or one image, played in a loop
            files = sorted(os.path.join(SOURCE, x) for x in os.listdir(SOURCE)) if os.path.isdir(SOURCE) else [SOURCE]
            i = 0
            while True:
                f = cv2.imread(files[i % len(files)]); i += 1
                for _ in range(int(FPS * 2)):
                    with self.lock: self.frame, self.n = f, self.n + 1
                    time.sleep(1 / FPS)

    def get(self):
        with self.lock:
            return (None if self.frame is None else self.frame.copy()), self.n


def load_detector():
    if os.environ.get("MOCK") == "1":     # cloud test without a model: Hough circles
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from prelabel import detect

        def det(img):
            t = time.time(); objs, plates = detect(img); ms = (time.time() - t) * 1000
            out = [(c, x - r, y - r, x + r, y + r, 0.9) for x, y, r, c in objs]
            out += [("plate", x - r, y - r, x + r, y + r, 0.9) for x, y, r in plates]
            return out, ms
        return det
    from ultralytics import YOLO
    model = YOLO(MODEL, task="detect")

    def det(img):
        r = model(img, device=0, conf=CONF, verbose=False)[0]
        out = [(NAMES[int(c)], *map(float, b), float(s)) for b, c, s in
               zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(), r.boxes.conf.tolist())]
        return out, r.speed["inference"]
    return det


def analyse(img, dets):
    hsv = None
    plates = [d for d in dets if d[0] == "plate"]
    objs = []
    for kind, x0, y0, x1, y1, s in dets:
        if kind == "plate":
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        pi = next((i for i, p in enumerate(plates) if p[1] <= cx <= p[3] and p[2] <= cy <= p[4]), -1)
        if plates and pi < 0:
            continue                                   # count only parts on a plate
        if hsv is None:
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        crop = hsv[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
        col, dist, hsvv = colour_of(crop, kind) if crop.size else ("?", 0, (0, 0, 0))
        objs.append({"kind": kind, "color": col, "box": [round(x0), round(y0), round(x1), round(y1)],
                     "conf": round(s, 3), "plate": pi, "hsv": hsvv, "cdist": round(dist, 3)})
    return objs, [[round(v) for v in p[1:5]] for p in plates]


def counts_of(objs):
    return Counter(f"{o['color']} {o['kind']}" for o in objs)


# ---------------- live view ----------------
live = {"jpg": None}
live_lock = threading.Lock()
PALETTE = {"blue": (255, 120, 0), "yellow": (0, 220, 255), "green": (60, 180, 60), "pink": (203, 160, 255),
           "orange": (0, 140, 255), "dark pink": (140, 40, 220), "red": (40, 40, 230), "?": (200, 200, 200)}


def draw_live(img, objs, plates, state, plate_no, counts, ms, history):
    v = cv2.resize(img, (960, 540)); k = 0.5
    for p in plates:
        cv2.rectangle(v, (int(p[0] * k), int(p[1] * k)), (int(p[2] * k), int(p[3] * k)), (255, 0, 255), 2)
    for o in objs:
        x0, y0, x1, y1 = [int(c * k) for c in o["box"]]
        col = PALETTE.get(o["color"], (255, 255, 255))
        cv2.rectangle(v, (x0, y0), (x1, y1), col, 2)
        cv2.putText(v, o["color"], (x0, y0 - 4), 0, 0.45, col, 1, cv2.LINE_AA)
    panel = np.full((540, 360, 3), 20, np.uint8)
    cv2.putText(panel, f"PLATE #{plate_no}", (16, 40), 0, 1.0, (0, 160, 255), 2, cv2.LINE_AA)
    cv2.putText(panel, state, (16, 72), 0, 0.7, (0, 255, 0) if state == "LOCKED" else (200, 200, 200), 2, cv2.LINE_AA)
    y = 110
    for name, n in sorted(counts.items(), key=lambda t: (t[0].split()[-1], t[0])):
        cv2.putText(panel, f"{n:2d}  {name}", (16, y), 0, 0.65, PALETTE.get(name.rsplit(' ', 1)[0], (255, 255, 255)), 2, cv2.LINE_AA); y += 30
    cv2.putText(panel, f"total {sum(counts.values())}", (16, y + 10), 0, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(panel, f"{ms:.1f} ms inference", (16, 520), 0, 0.6, (180, 180, 180), 1, cv2.LINE_AA)
    out = np.hstack([v, panel])
    hist = "   ".join(f"#{h['plate']}: {h['total']}" for h in history[-6:])
    cv2.putText(out, hist, (10, 530), 0, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
    _, j = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 80])
    with live_lock: live["jpg"] = j.tobytes()


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame"); self.end_headers()
        try:
            while True:
                with live_lock: j = live["jpg"]
                if j:
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(j)).encode()
                                     + b"\r\n\r\n" + j + b"\r\n"); self.wfile.flush()
                time.sleep(0.07)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *a): pass


def main():
    session = time.strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join("runs_demo", session); fdir = os.path.join(out_dir, "frames")
    if SAVE: os.makedirs(fdir, exist_ok=True)
    jl = open(os.path.join(out_dir, "frames.jsonl"), "w") if SAVE else None
    pc = open(os.path.join(out_dir, "plates.csv"), "w") if SAVE else None
    if pc: pc.write("plate,time,total,counts\n")
    cam = Camera(); det = load_detector()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=lambda: [stop.set() for l in sys.stdin if l.strip().lower() == "q"], daemon=True).start()
    print(f"Plate counter | model {MODEL} | live http://<jetson-ip>:{PORT} | log {out_dir} | q + Enter = stop", flush=True)

    state, plate_no, history = "WAITING", 1, []
    sig_hist, prev_small, gone, locked = deque(maxlen=STABLE_FRAMES), None, 0, None
    idx, last_n, t_next = 0, -1, time.time()
    while not stop.is_set():
        now = time.time()
        if now < t_next: time.sleep(t_next - now)
        t_next += 1 / FPS
        img, n = cam.get()
        if img is None or n == last_n: continue
        last_n = n
        dets, ms = det(img)
        objs, plates = analyse(img, dets)
        small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (160, 90)).astype(np.float32)
        motion = 0.0 if prev_small is None else float(np.abs(small - prev_small).mean()); prev_small = small
        counts = counts_of(objs); sig = tuple(sorted(counts.items()))
        if plates:
            gone = 0
            sig_hist.append((sig, motion < MOTION_TH))
            stable = len(sig_hist) == STABLE_FRAMES and all(s == sig and q for s, q in sig_hist)
            if state in ("WAITING", "ARRIVING"):
                state = "ARRIVING"
                if stable and sum(counts.values()) > 0:
                    state, locked = "LOCKED", {"plate": plate_no, "time": time.strftime("%H:%M:%S"),
                                               "total": sum(counts.values()), "counts": dict(counts), "frame": idx}
                    print(f"{locked['time']}  PLATE #{plate_no}  total {locked['total']:2d}  " +
                          ", ".join(f"{v} {k}" for k, v in sorted(counts.items())), flush=True)
                    if pc: pc.write(f"{plate_no},{locked['time']},{locked['total']},\"{json.dumps(dict(counts))}\"\n"); pc.flush()
            elif state == "LOCKED" and motion >= MOTION_TH * 2:
                state = "LEAVING"
        else:
            sig_hist.clear(); gone += 1
            if gone >= GONE_FRAMES and state != "WAITING":
                if locked: history.append(locked); plate_no += 1
                state, locked = "WAITING", None
        shown = locked["counts"] if state in ("LOCKED", "LEAVING") and locked else dict(counts)
        draw_live(img, objs, plates, state, plate_no, Counter(shown), ms, history)
        if SAVE:
            cv2.imwrite(os.path.join(fdir, f"{idx:06d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 90])
            jl.write(json.dumps({"i": idx, "t": round(time.time(), 3), "ms": round(ms, 2), "motion": round(motion, 2),
                                 "state": state, "plate_no": plate_no, "plates": plates, "objs": objs,
                                 "locked": locked}) + "\n")
        idx += 1
        if idx % int(FPS * 10) == 0:
            print(f"{time.strftime('%H:%M:%S')}  frames {idx}  state {state}  {ms:.1f} ms", flush=True)
    srv.shutdown()
    if jl: jl.close()
    if pc: pc.close()
    print(f"Stopped. {idx} frames, {len(history)} plates. Log: {out_dir}", flush=True)


if __name__ == "__main__":
    main()
