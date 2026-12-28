#!/usr/bin/env python3
"""Same model, three engines on a Jetson Orin Nano (OpenAI-compatible /v1/chat/completions).
usage: python -u engine_bench.py LABEL BASE_URL MODEL
Measures: time to first token, generation tok/s, RAM used, board watts (tegrastats VDD_IN).
1 warm-up + 3 runs, temperature 0, max 256 tokens, thinking off (/no_think)."""
import csv, json, os, re, subprocess, sys, threading, time, urllib.request

PROMPT = "Explain in simple words how a conveyor belt sensor counts boxes in a factory. /no_think"
OUT = os.path.expanduser("~/engines/results.csv")
RUNS, MAXTOK = 3, 256
THINK = [0]


def mem_free():
    m = dict(l.split(":") for l in open("/proc/meminfo").read().strip().split("\n"))
    return int(m["MemAvailable"].split()[0]) // 1024


class Power:
    def start(self):
        self.v = []; self.minfree = 99999
        self.p = subprocess.Popen(["tegrastats", "--interval", "250"], stdout=subprocess.PIPE, text=True)
        threading.Thread(target=self._rd, daemon=True).start()
    def _rd(self):
        for l in self.p.stdout:
            m = re.search(r"VDD_IN (\d+)mW", l)
            if m: self.v.append(int(m.group(1)) / 1000)
            self.minfree = min(self.minfree, mem_free())
    def stop(self):
        self.p.terminate(); return round(sum(self.v) / len(self.v), 1) if self.v else 0


def run_ollama(base, model):
    """Ollama native API, so thinking can be switched off (think: false)."""
    body = {"model": model, "messages": [{"role": "user", "content": PROMPT}], "stream": True, "think": False,
            "options": {"temperature": 0, "num_predict": MAXTOK, "num_ctx": 2048}}
    req = urllib.request.Request(base.replace("/v1", "") + "/api/chat", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    t0 = time.time(); tf = None; text = ""; toks = 0; t1 = None
    with urllib.request.urlopen(req, timeout=900) as r:
        for raw in r:
            ev = json.loads(raw)
            piece = (ev.get("message") or {}).get("content") or ""
            th = (ev.get("message") or {}).get("thinking") or ""
            if th: THINK[0] += 1
            if (piece or th) and tf is None: tf = time.time()
            text += piece
            if ev.get("done"):
                toks = ev.get("eval_count", 0); t1 = time.time()
    rate = (toks - 1) / (t1 - tf) if tf and t1 and t1 > tf and toks > 1 else 0
    return (tf - t0) if tf else 0, rate, toks, text


def run(base, model):
    if ":11434" in base: return run_ollama(base, model)
    body = {"model": model, "messages": [{"role": "user", "content": PROMPT}], "temperature": 0,
            "max_tokens": MAXTOK, "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    t0 = time.time(); tf = None; n = 0; usage = None; text = ""
    with urllib.request.urlopen(req, timeout=900) as r:
        for raw in r:
            line = raw.decode(errors="ignore").strip()
            if not line.startswith("data:"): continue
            data = line[5:].strip()
            if data == "[DONE]": break
            ev = json.loads(data)
            if ev.get("usage"): usage = ev["usage"]
            for ch in ev.get("choices") or []:
                dl = ch.get("delta") or {}
                piece = dl.get("content") or ""
                think = dl.get("reasoning_content") or dl.get("reasoning") or ""
                if think:
                    if tf is None: tf = time.time()
                    n += 1; THINK[0] += 1
                if piece:
                    if tf is None: tf = time.time()
                    n += 1; text += piece
    t1 = time.time()
    toks = (usage or {}).get("completion_tokens") or n
    rate = (toks - 1) / (t1 - tf) if tf and t1 > tf and toks > 1 else 0
    return (tf - t0) if tf else 0, rate, toks, text


def main():
    label, base, model = sys.argv[1:4]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    new = not os.path.exists(OUT)
    f = open(OUT, "a", newline=""); w = csv.writer(f)
    if new: w.writerow(["engine", "model", "ttft_ms", "tok_s", "tokens", "ram_used_mb", "watts"])
    free0 = mem_free()
    print(f"== {label} | {model} | free RAM before: {free0} MB", flush=True)
    run(base, model)  # warm-up (also loads the model if needed)
    pw = Power(); pw.start()
    res = []
    for i in range(RUNS):
        ttft, rate, toks, text = run(base, model)
        res.append((ttft, rate, toks))
        print(f"   run {i+1}: first token {ttft*1000:6.0f} ms | {rate:5.1f} tok/s | {toks} tokens", flush=True)
    watts = pw.stop()
    ttft = sum(r[0] for r in res) / RUNS * 1000; rate = sum(r[1] for r in res) / RUNS
    toks = round(sum(r[2] for r in res) / RUNS)
    used = max(0, int(os.environ.get("FREE_IDLE", free0)) - pw.minfree)
    print(f"   {label}: {rate:.1f} tok/s, first token {ttft:.0f} ms, RAM used {used} MB, {watts} W", flush=True)
    if THINK[0]: print(f"   WARNING: {THINK[0]} thinking tokens seen", flush=True)
    print("   answer: " + text.strip().replace("\n", " ")[:110] + "...", flush=True)
    w.writerow([label, model, round(ttft), round(rate, 1), toks, used, watts]); f.close()


if __name__ == "__main__":
    main()
