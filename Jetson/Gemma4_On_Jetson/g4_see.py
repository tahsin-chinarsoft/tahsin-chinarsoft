import base64, json, sys, time, urllib.request
img, q = sys.argv[1], sys.argv[2]
url = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8000"
b64 = base64.b64encode(open(img, "rb").read()).decode()
msg = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                                     {"type": "text", "text": q}]}]
body = json.dumps({"model": "gemma", "messages": msg, "max_tokens": 1500, "chat_template_kwargs": {"enable_thinking": False}, "temperature": 0}).encode()
t = time.time()
r = json.load(urllib.request.urlopen(urllib.request.Request(url + "/v1/chat/completions", body, {"Content-Type": "application/json"})))
print(r["choices"][0]["message"]["content"]); print(f"\n[{time.time()-t:.1f} s]")
