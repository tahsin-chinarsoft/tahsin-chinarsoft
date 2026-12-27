#!/usr/bin/env python3
"""ChinarSoft Y3: pure GPU test. Same YOLO26 TensorRT engine, no image loading,
1000 back-to-back inferences on one 640x640 input already on the GPU. Prints ms + watts."""
import json, os, re, subprocess, sys, time
import tensorrt as trt, torch

ENG = os.path.expanduser("~/yolo/parts/runs/detect/parts26/weights/best.engine")
raw = open(ENG, "rb").read()
try:                                   # Ultralytics adds a JSON header before the TensorRT plan
    n = int.from_bytes(raw[:4], "little"); json.loads(raw[4:4 + n]); raw = raw[4 + n:]
except Exception:
    pass
eng = trt.Runtime(trt.Logger(trt.Logger.ERROR)).deserialize_cuda_engine(raw)
ctx = eng.create_execution_context()
bufs = {}
for i in range(eng.num_io_tensors):
    name = eng.get_tensor_name(i)
    shape = tuple(ctx.get_tensor_shape(name)); dt = torch.float16 if eng.get_tensor_dtype(name) == trt.DataType.HALF else torch.float32
    bufs[name] = torch.rand(shape, dtype=dt, device="cuda"); ctx.set_tensor_address(name, bufs[name].data_ptr())
s = torch.cuda.Stream()
for _ in range(100): ctx.execute_async_v3(s.cuda_stream)
s.synchronize()
mode = re.search(r"Mode:\s*(\S+)", subprocess.run(["nvpmodel", "-q"], capture_output=True, text=True).stdout).group(1)
log = "/tmp/gpu_tg.log"
if os.path.exists(log): os.remove(log)
tg = subprocess.Popen(["tegrastats", "--interval", "250", "--logfile", log]); time.sleep(0.6)
N = 1000; t0 = time.perf_counter()
for _ in range(N): ctx.execute_async_v3(s.cuda_stream)
s.synchronize(); dt = (time.perf_counter() - t0) / N * 1000
time.sleep(0.3); subprocess.run(["tegrastats", "--stop"]); tg.wait()
w = [int(x) for x in re.findall(r"VDD_IN (\d+)mW", open(log).read())]
avg = sum(w) / len(w) / 1000
print(f"== pure GPU | {mode:<11} | {dt:5.2f} ms  ({1000/dt:6.1f} FPS)  {avg:5.2f} W  -> {1000/dt/avg:5.1f} FPS/W", flush=True)
with open(os.path.expanduser("~/power/gpu.csv"), "a") as f:
    f.write(f"{mode},{dt:.3f},{1000/dt:.1f},{avg:.2f}\n")
