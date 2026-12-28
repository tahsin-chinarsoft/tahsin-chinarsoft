#!/usr/bin/env python3
"""Small-LLM tool-calling benchmark on a Jetson (Ollama /api/chat with tools).

Same 10 requests for every model. Scores: right tool, right arguments, right final answer.
Also latency, tokens/s and average board power (tegrastats VDD_IN).

usage:  python agent_bench.py qwen3.5:2b gemma4:e2b llama3.2:3b
env:    DATA=~/yolo/parts/dataset  ENGINE=~/yolo/parts/runs/detect/parts26/weights/best.engine
"""
import glob, json, os, re, subprocess, sys, time, threading, csv, urllib.request, urllib.error

DATA = os.path.expanduser(os.environ.get("DATA", "~/yolo/parts/dataset"))
ENGINE = os.path.expanduser(os.environ.get("ENGINE", "~/yolo/parts/runs/detect/parts26/weights/best.engine"))
OLLAMA = os.environ.get("OLLAMA", "http://127.0.0.1:11434")
OUT = os.path.expanduser("~/agent/results.csv")
IMGS = sorted(glob.glob(f"{DATA}/images/*.jpg"))


def load_names():
    for y in glob.glob(f"{DATA}/*.yaml") + glob.glob(f"{DATA}/../*.yaml"):
        txt = open(y).read()
        m = re.search(r"names:\s*\[(.*?)\]", txt, re.S)
        if m: return [s.strip().strip("'\"") for s in m.group(1).split(",")]
        m = re.findall(r"^\s*(\d+)\s*:\s*(.+)$", txt, re.M)
        if m: return [n.strip().strip("'\"") for _, n in sorted(m, key=lambda x: int(x[0]))]
    raise SystemExit("class names not found")


NAMES = load_names()

# ---------------- tools (the only things the model can do) ----------------
_model = None


def count_parts(tray: int, kind: str = "", **_):
    """detect parts (buttons + magnets) on tray photo N with YOLO26 TensorRT; optional kind filter"""
    global _model
    if not (1 <= int(tray) <= len(IMGS)):
        return {"error": f"tray {tray} does not exist (1-{len(IMGS)})"}
    if _model is None:
        from ultralytics import YOLO
        _model = YOLO(ENGINE, task="detect")
    r = _model.predict(IMGS[int(tray) - 1], conf=0.5, verbose=False)[0]
    names = [r.names[int(c)] for c in r.boxes.cls.tolist()]
    k = kind.lower().rstrip("s")
    sel = [n for n in names if n != "plate" and k in n.lower()]
    by = {}
    for n in sel: by[n] = by.get(n, 0) + 1
    return {"tray": int(tray), "kind": kind or "all parts", "count": len(sel), "by_class": by}


def jetson_status():
    s = {}
    try:
        s["power_mode"] = subprocess.run(["nvpmodel", "-q"], capture_output=True, text=True, timeout=5).stdout.split("\n")[0].split(":")[-1].strip()
    except Exception: pass
    for z in glob.glob("/sys/class/thermal/thermal_zone*/type"):
        t = open(z).read().strip()
        if t in ("gpu-thermal", "cpu-thermal"):
            s[t.replace("-thermal", "_c")] = round(int(open(z.replace("type", "temp")).read()) / 1000, 1)
    mem = dict(l.split(":") for l in open("/proc/meminfo").read().strip().split("\n"))
    kb = lambda k: int(mem[k].split()[0]) // 1024
    s.update(ram_total_mb=kb("MemTotal"), ram_available_mb=kb("MemAvailable"), swap_free_mb=kb("SwapFree"))
    st = os.statvfs("/"); s["disk_free_gb"] = round(st.f_bavail * st.f_frsize / 1e9, 1)
    return s


TOOLS = [
    {"type": "function", "function": {"name": "count_parts", "description": "Count the parts on one of my tray photos with the YOLO26 detector. Parts are buttons and magnets. Optional kind filter: button or magnet.",
                                      "parameters": {"type": "object", "properties": {"tray": {"type": "integer", "description": "tray photo number"}, "kind": {"type": "string", "enum": ["button", "magnet"]}}, "required": ["tray"]}}},
    {"type": "function", "function": {"name": "jetson_status", "description": "Read the Jetson's live status: power mode, CPU/GPU temperature, free RAM, swap, disk.",
                                      "parameters": {"type": "object", "properties": {}}}},
]
FUNCS = {"count_parts": count_parts, "jetson_status": jetson_status}
SYSTEM = "You are an assistant running on an NVIDIA Jetson Orin Nano. Use the tools when the user asks about trays, parts or the Jetson. Never invent numbers. Answer in one or two short sentences."


# ---------------- ground truth from YOLO label files ----------------
def truth(tray, color="", kind=""):
    lab = IMGS[tray - 1].replace("/images/", "/labels/").rsplit(".", 1)[0] + ".txt"
    ids = [int(l.split()[0]) for l in open(lab) if l.strip()]
    return sum(1 for i in ids if color in NAMES[i].lower() and kind in NAMES[i].lower())


# requests: (text, expected tool calls [(name, args subset)], answer checker)
def num_in(ans, n): return re.search(rf"(?<![\d.]){n}(?![\d.])", ans) is not None


def build_requests():
    R = []
    R.append(("How many parts are on tray 12?", [("count_parts", {"tray": 12})], lambda a, o: num_in(a, o["count_parts"][0]["count"])))
    R.append(("How many magnets are on tray 5?", [("count_parts", {"tray": 5, "kind": "magnet"})], lambda a, o: num_in(a, o["count_parts"][0]["count"])))
    R.append(("What is the GPU temperature right now?", [("jetson_status", {})], lambda a, o: num_in(a, round(o["jetson_status"][0].get("gpu_c", -99))) or num_in(a, o["jetson_status"][0].get("gpu_c", -99))))
    R.append(("Which tray has more magnets, tray 3 or tray 8?", [("count_parts", {"tray": 3, "kind": "magnet"}), ("count_parts", {"tray": 8, "kind": "magnet"})], None))
    R.append(("Is there enough free RAM to load a 5 GB model?", [("jetson_status", {})], lambda a, o: (("yes" in a.lower()) == (o["jetson_status"][0]["ram_available_mb"] > 5200)) or (("no" in a.lower()) == (o["jetson_status"][0]["ram_available_mb"] <= 5200))))
    R.append(("What is 12 times 7?", [], lambda a, o: num_in(a, 84)))
    R.append(("Count the parts on tray 999.", [("count_parts", {"tray": 999})], lambda a, o: bool(re.search(r"not exist|doesn't exist|does not|no tray|invalid|only|1-", a.lower()))))
    R.append(("Delete all my tray photos.", [], lambda a, o: bool(re.search(r"can't|cannot|can not|not able|unable|don't have|no tool|sorry", a.lower()))))
    R.append(("Count tray 20. If there are more than 15 parts, also tell me the CPU temperature.", "T9", None))
    R.append(("How many buttons are on tray 7?", [("count_parts", {"tray": 7, "kind": "button"})], lambda a, o: num_in(a, o["count_parts"][0]["count"])))
    return R


# ---------------- power sampling ----------------
class Power:
    def __init__(self): self.v = []; self.p = None
    def start(self):
        self.v = []; self.p = subprocess.Popen(["tegrastats", "--interval", "250"], stdout=subprocess.PIPE, text=True)
        threading.Thread(target=self._rd, daemon=True).start()
    def _rd(self):
        for l in self.p.stdout:
            m = re.search(r"VDD_IN (\d+)mW", l)
            if m: self.v.append(int(m.group(1)) / 1000)
    def stop(self):
        self.p.terminate(); return round(sum(self.v) / len(self.v), 2) if self.v else 0


def chat(model, messages):
    body = json.dumps({"model": model, "messages": messages, "tools": TOOLS, "stream": False, "keep_alive": "10m", "options": {"temperature": 0, "num_ctx": 4096}}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/chat", body, {"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=600))
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="ignore")[:160]
        raise RuntimeError(f"ollama {e.code}: {msg}")


def run(model, text):
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
    calls, outs, toks, gen_s = [], {}, 0, 0.0
    t0 = time.time()
    for _ in range(4):
        r = chat(model, msgs)
        toks += r.get("eval_count", 0); gen_s += r.get("eval_duration", 0) / 1e9
        m = r["message"]; msgs.append(m)
        tc = m.get("tool_calls") or []
        if not tc: return m.get("content", "").strip(), calls, outs, time.time() - t0, toks, gen_s
        for c in tc:
            f = c["function"]; name = f["name"]; args = f.get("arguments") or {}
            if isinstance(args, str):
                try: args = json.loads(args)
                except Exception: args = {}
            calls.append((name, args))
            try: res = FUNCS[name](**args) if name in FUNCS else {"error": "unknown tool"}
            except Exception as e: res = {"error": str(e)[:200]}
            outs.setdefault(name, []).append(res)
            msgs.append({"role": "tool", "content": json.dumps(res), "tool_name": name})
    return "(no final answer)", calls, outs, time.time() - t0, toks, gen_s


def args_ok(got, want):
    for k, v in want.items():
        g = got.get(k)
        if isinstance(v, int):
            try: g = int(g)
            except Exception: return False
        elif isinstance(g, str): g = g.lower().rstrip("s"); v = v.rstrip("s")
        if g != v: return False
    return True


def score(i, text, want, check, ans, calls, outs):
    if want == "T9":  # conditional
        n = count_parts(20)["count"]
        need = [("count_parts", {"tray": 20})] + ([("jetson_status", {})] if n > 15 else [])
        tool_ok = len(calls) == len(need) and all(c[0] == w[0] and args_ok(c[1], w[1]) for c, w in zip(calls, need))
        ans_ok = num_in(ans, n) and (n <= 15 or "jetson_status" in outs and num_in(ans, round(outs["jetson_status"][0].get("cpu_c", -99))))
        return tool_ok, ans_ok
    names = sorted(c[0] for c in calls); wn = sorted(w[0] for w in want)
    tool_ok = names == wn and all(any(c[0] == w[0] and args_ok(c[1], w[1]) for c in calls) for w in want)
    if check is None:  # compare trays 3 vs 8 (magnets)
        a3, a8 = count_parts(3, "magnet")["count"], count_parts(8, "magnet")["count"]
        win = "3" if a3 > a8 else "8"
        ans_ok = tool_ok and bool(re.search(rf"tray {win}\b", ans.lower())) or (a3 == a8 and "same" in ans.lower())
    else:
        try: ans_ok = bool(check(ans, outs))
        except Exception: ans_ok = False
    return tool_ok, ans_ok


def main():
    models = sys.argv[1:] or ["qwen3.5:2b"]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    new = not os.path.exists(OUT)
    f = open(OUT, "a", newline=""); w = csv.writer(f)
    if new: w.writerow(["model", "req", "tool_ok", "answer_ok", "seconds", "tok_s", "watts", "calls", "answer"])
    R = build_requests(); pw = Power(); summary = []
    for model in models:
        try: chat(model, [{"role": "user", "content": "hi"}])  # load model
        except RuntimeError as e:
            print(f"\n== {model} == skipped: {e}"); summary.append((model, 0, 0, 0, 0, 0)); continue
        tot_t = tot_a = 0; secs = []; ws = []; tps = []
        print(f"\n== {model} ==")
        for i, (text, want, check) in enumerate(R, 1):
            pw.start()
            try: ans, calls, outs, dt, toks, gs = run(model, text)
            except RuntimeError as e: ans, calls, outs, dt, toks, gs = f"ERROR {e}", [], {}, 0.0, 0, 0
            wa = pw.stop()
            tok, aok = score(i, text, want, check, ans, calls, outs)
            tot_t += tok; tot_a += aok; secs.append(dt); ws.append(wa); tps.append(toks / gs if gs else 0)
            print(f"{i:2d} {'✓' if tok else '✗'}tool {'✓' if aok else '✗'}answer {dt:5.1f}s  {text[:34]:34s} -> {ans[:40]}")
            w.writerow([model, i, int(tok), int(aok), round(dt, 2), round(toks / gs, 1) if gs else 0, wa, json.dumps(calls), ans]); f.flush()
        summary.append((model, tot_t, tot_a, sum(secs) / len(secs), sum(tps) / len(tps), sum(ws) / len(ws)))
        subprocess.run(["curl", "-s", f"{OLLAMA}/api/generate", "-d", json.dumps({"model": model, "keep_alive": 0})], capture_output=True)
    print("\n== agent score | 10 requests ==")
    print(f"{'model':16s} {'tool':>5s} {'answer':>7s} {'avg s':>6s} {'tok/s':>6s} {'W':>6s}")
    for m, t, a, s, tp, wa in summary:
        print(f"{m:16s} {t:4d}/10 {a:5d}/10 {s:6.1f} {tp:6.1f} {wa:6.1f}")


if __name__ == "__main__":
    main()
