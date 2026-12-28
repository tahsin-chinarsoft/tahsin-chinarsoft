#!/usr/bin/env python3
"""How big a model fits on an 8 GB Jetson? Same prompt, 256 tokens x2, temperature 0.
Per model: file size, loaded size, CPU/GPU split, free RAM + swap during the run, load time,
generation tok/s, board watts (tegrastats VDD_IN). usage: python -u size_bench.py m1 m2 ..."""
import json, re, subprocess, sys, threading, time, urllib.request, urllib.error, csv, os

OLLAMA = "http://127.0.0.1:11434"
PROMPT = "Explain in simple words how a conveyor belt sensor counts boxes in a factory."
OUT = os.path.expanduser("~/size/results.csv")


def api(path, body=None, timeout=900):
    req = urllib.request.Request(OLLAMA + path, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def mem():
    m = dict(l.split(":") for l in open("/proc/meminfo").read().strip().split("\n"))
    k = lambda x: int(m[x].split()[0]) // 1024
    return k("MemAvailable"), k("SwapTotal") - k("SwapFree")


class Power:
    def start(self):
        self.v = []; self.minfree = 99999; self.maxswap = 0
        self.p = subprocess.Popen(["tegrastats", "--interval", "250"], stdout=subprocess.PIPE, text=True)
        threading.Thread(target=self._rd, daemon=True).start()
    def _rd(self):
        for l in self.p.stdout:
            m = re.search(r"VDD_IN (\d+)mW", l)
            if m: self.v.append(int(m.group(1)) / 1000)
            a, s = mem(); self.minfree = min(self.minfree, a); self.maxswap = max(self.maxswap, s)
    def stop(self):
        self.p.terminate(); return round(sum(self.v) / len(self.v), 1) if self.v else 0


def main():
    models = sys.argv[1:]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tags = {m["name"]: m["size"] for m in api("/api/tags")["models"]}
    new = not os.path.exists(OUT); f = open(OUT, "a", newline=""); w = csv.writer(f)
    if new: w.writerow(["model", "file_gb", "loaded_gb", "gpu_pct", "load_s", "tok_s", "min_free_mb", "max_swap_mb", "watts", "status"])
    a0, s0 = mem()
    print(f"start: free RAM {a0} MB, swap used {s0} MB")
    print(f"{'model':14s} {'file GB':>7s} {'loaded':>7s} {'GPU%':>5s} {'load s':>7s} {'tok/s':>6s} {'free MB':>8s} {'swap MB':>8s} {'W':>5s}")
    for m in models:
        fg = round(tags.get(m, 0) / 1e9, 1)
        pw = Power(); pw.start(); t0 = time.time(); status = "ok"; tok = 0; load = 0; lg = 0; gp = 0
        try:
            api("/api/generate", {"model": m, "prompt": "hi", "stream": False, "keep_alive": "5m", "options": {"num_predict": 1}})
            load = time.time() - t0
            ps = [x for x in api("/api/ps")["models"] if x["name"] == m]
            if ps:
                lg = round(ps[0]["size"] / 1e9, 1); gp = round(100 * ps[0].get("size_vram", 0) / max(1, ps[0]["size"]))
            rates = []
            for _ in range(2):
                r = api("/api/generate", {"model": m, "prompt": PROMPT, "stream": False,
                                          "options": {"temperature": 0, "num_predict": 256, "num_ctx": 2048}})
                rates.append(r["eval_count"] / (r["eval_duration"] / 1e9))
            tok = round(sum(rates) / len(rates), 1)
        except urllib.error.HTTPError as e:
            status = "FAILED: " + e.read().decode(errors="ignore")[:70]
        except Exception as e:
            status = "FAILED: " + str(e)[:70]
        watts = pw.stop()
        line = f"{m:14s} {fg:7.1f} {lg:7.1f} {gp:5d} {load:7.1f} {tok:6.1f} {pw.minfree:8d} {pw.maxswap:8d} {watts:5.1f}"
        print(line if status == "ok" else f"{m:14s} {fg:7.1f}  {status}", flush=True)
        w.writerow([m, fg, lg, gp, round(load, 1), tok, pw.minfree, pw.maxswap, watts, status]); f.flush()
        try: api("/api/generate", {"model": m, "keep_alive": 0})
        except Exception: pass
        time.sleep(5)


if __name__ == "__main__":
    main()
