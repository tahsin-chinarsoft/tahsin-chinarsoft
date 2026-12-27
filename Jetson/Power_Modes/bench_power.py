#!/usr/bin/env python3
"""ChinarSoft Y3: one power mode, same tests. Usage: python3 bench_power.py <TAG>
YOLO26 (TensorRT) on 300 real tray photos + Ollama llama3.2:3b (256 tokens x3),
tegrastats running during each test -> average/peak VDD_IN watts and max temps.
Appends one row to ~/power/results.csv and prints it."""
import csv, glob, json, os, re, subprocess, sys, time, urllib.request

TAG = sys.argv[1] if len(sys.argv) > 1 else "mode"
OUT = os.path.expanduser("~/power"); os.makedirs(OUT, exist_ok=True)
ENGINE = os.environ.get("ENGINE") or next(iter(sorted(glob.glob(os.path.expanduser("~/**/parts26/weights/best.engine"), recursive=True))), None)
IMGS = sorted(glob.glob(os.path.expanduser(os.environ.get("IMGS", "~/**/dataset/*.jpg")), recursive=True))[:160]
LLM = os.environ.get("LLM", "llama3.2:3b")
PROMPT = "Explain in simple words how a PLC scan cycle works, step by step."


def mode_name():
    r = subprocess.run(["nvpmodel", "-q"], capture_output=True, text=True)
    m = re.search(r"NV Power Mode:\s*(\S+)", r.stdout)
    return m.group(1) if m else "?"


class Tegra:
    def __init__(self, name):
        self.log = f"/tmp/tg_{TAG}_{name}.log"
        if os.path.exists(self.log): os.remove(self.log)
    def __enter__(self):
        self.p = subprocess.Popen(["tegrastats", "--interval", "250", "--logfile", self.log]); time.sleep(0.6); return self
    def __exit__(self, *a):
        subprocess.run(["tegrastats", "--stop"], capture_output=True); self.p.wait(timeout=5)
        txt = open(self.log).read() if os.path.exists(self.log) else ""
        w = [int(x) for x in re.findall(r"VDD_IN (\d+)mW", txt)]
        t = {}
        for k, v in re.findall(r"(cpu|gpu|soc\d?|tj)@([\d.]+)C", txt, re.I):
            t[k.lower()] = max(t.get(k.lower(), 0), float(v))
        self.avg_w = round(sum(w) / len(w) / 1000, 2) if w else None
        self.peak_w = round(max(w) / 1000, 2) if w else None
        self.temp = t


def yolo():
    from ultralytics import YOLO
    m = YOLO(ENGINE, task="detect")
    for p in IMGS[:20]: m.predict(p, verbose=False)            # warm-up
    ms = []
    t0 = time.time()
    with Tegra("yolo") as tg:
        for i in range(300):
            r = m.predict(IMGS[i % len(IMGS)], verbose=False)[0]
            ms.append(r.speed["inference"])
    ms.sort()
    return dict(yolo_ms=round(sum(ms) / len(ms), 2), yolo_ms_p50=round(ms[len(ms) // 2], 2),
                yolo_fps=round(1000 / (sum(ms) / len(ms)), 1), yolo_w=tg.avg_w, yolo_peak_w=tg.peak_w,
                yolo_temp=tg.temp, yolo_wall_s=round(time.time() - t0, 1))


def gen():
    body = json.dumps({"model": LLM, "prompt": PROMPT, "stream": False,
                       "options": {"num_predict": 256, "temperature": 0, "seed": 1}}).encode()
    req = urllib.request.Request("http://localhost:11434/api/generate", body, {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=600))


def llm():
    gen()                                                       # warm-up / load
    runs = []
    with Tegra("llm") as tg:
        for _ in range(3):
            r = gen(); runs.append(r["eval_count"] / (r["eval_duration"] / 1e9))
    return dict(llm_tok_s=round(sum(runs) / len(runs), 1), llm_runs=[round(x, 1) for x in runs],
                llm_w=tg.avg_w, llm_peak_w=tg.peak_w, llm_temp=tg.temp)


def idle():
    with Tegra("idle") as tg:
        time.sleep(15)
    return dict(idle_w=tg.avg_w, idle_temp=tg.temp)


if __name__ == "__main__":
    if not ENGINE or not IMGS:
        sys.exit(f"engine={ENGINE} images={len(IMGS)}: set ENGINE / IMGS")
    row = dict(tag=TAG, mode=mode_name(), time=time.strftime("%H:%M:%S"), engine=os.path.basename(os.path.dirname(os.path.dirname(ENGINE))), images=len(IMGS))
    print(f"== {TAG} | {row['mode']} | {len(IMGS)} real tray photos | {LLM}", flush=True)
    row.update(idle());  print(f"idle      {row['idle_w']} W", flush=True)
    row.update(yolo());  print(f"YOLO26    {row['yolo_ms']} ms  ({row['yolo_fps']} FPS)   {row['yolo_w']} W avg / {row['yolo_peak_w']} W peak", flush=True)
    row.update(llm());   print(f"LLM       {row['llm_tok_s']} tok/s {row['llm_runs']}   {row['llm_w']} W avg / {row['llm_peak_w']} W peak", flush=True)
    row["fps_per_w"] = round(row["yolo_fps"] / row["yolo_w"], 1) if row["yolo_w"] else None
    row["tok_per_j"] = round(row["llm_tok_s"] / row["llm_w"], 2) if row["llm_w"] else None
    print(f"per watt  {row['fps_per_w']} FPS/W   {row['tok_per_j']} tokens/joule", flush=True)
    f = f"{OUT}/results.csv"; new = not os.path.exists(f)
    with open(f, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row)); new and w.writeheader(); w.writerow({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in row.items()})
    print("saved", f)
