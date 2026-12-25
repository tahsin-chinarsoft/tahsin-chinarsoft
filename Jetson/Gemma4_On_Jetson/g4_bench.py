import json, sys, time, urllib.request
url, model = sys.argv[1], sys.argv[2]
runs = int(sys.argv[3]) if len(sys.argv) > 3 else 3
PROMPT = "Explain what OEE means in a factory and give one example. Answer in about 150 words."
def call():
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": PROMPT}],
                       "max_tokens": 256, "temperature": 0, "stream": False}).encode()
    req = urllib.request.Request(url + "/v1/chat/completions", body, {"Content-Type": "application/json"})
    t = time.time(); r = json.load(urllib.request.urlopen(req)); dt = time.time() - t
    return r["usage"]["completion_tokens"], dt, r.get("timings", {}).get("predicted_per_second")
print(f"model: {model}  warm-up..."); call()
for i in range(runs):
    n, dt, tps = call()
    print(f"run {i+1}: {n} tokens in {dt:.1f} s -> {n/dt:.1f} tok/s" + (f"  (decode {tps:.1f} tok/s)" if tps else ""))
