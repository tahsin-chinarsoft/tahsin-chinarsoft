import glob, json, subprocess, sys, urllib.request
url = "http://localhost:8000"
def get_jetson_status():
    temps = {}
    for z in glob.glob("/sys/class/thermal/thermal_zone*"):
        try: temps[open(z + "/type").read().strip()] = int(open(z + "/temp").read()) / 1000
        except Exception: pass
    mem = subprocess.run(["free", "-m"], capture_output=True, text=True).stdout.split("\n")[1].split()
    mode = subprocess.run(["nvpmodel", "-q"], capture_output=True, text=True).stdout.split("\n")[0]
    return {"temperatures_c": temps, "ram_used_mb": int(mem[2]), "ram_total_mb": int(mem[1]), "power_mode": mode}
TOOLS = [{"type": "function", "function": {"name": "get_jetson_status",
          "description": "Read the Jetson's live temperatures, RAM use and power mode.",
          "parameters": {"type": "object", "properties": {}}}}]
def chat(msgs):
    body = json.dumps({"model": "gemma", "messages": msgs, "tools": TOOLS, "max_tokens": 1500, "chat_template_kwargs": {"enable_thinking": False}, "temperature": 0}).encode()
    return json.load(urllib.request.urlopen(urllib.request.Request(url + "/v1/chat/completions", body, {"Content-Type": "application/json"})))["choices"][0]["message"]
msgs = [{"role": "user", "content": sys.argv[1]}]
m = chat(msgs)
while m.get("tool_calls"):
    msgs.append(m)
    for tc in m["tool_calls"]:
        print(f">> model called: {tc['function']['name']}()")
        res = get_jetson_status(); print(">> result:", json.dumps(res))
        msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(res)})
    m = chat(msgs)
print("\n" + m["content"])
