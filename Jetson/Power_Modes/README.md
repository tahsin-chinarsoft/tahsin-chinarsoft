# Jetson Orin Nano Super: 15W vs 25W vs MAXN_SUPER

The same three tests, run in all three power modes on one 8 GB Orin Nano Super (JetPack 7.2, desktop on).
Power is the whole board (`VDD_IN` from `tegrastats --interval 250`).

| Mode | Idle W | LLM tok/s | LLM W | Pure GPU FPS | GPU W | FPS/W | Photo pipeline FPS | Photo W | Max GPU °C (LLM) |
|---|---|---|---|---|---|---|---|---|---|
| MAXN_SUPER | 6.56 | 20.8 | 20.8 | 241.5 (4.14 ms) | 15.8 | 15.3 | 108.1 | 8.3 | 71.0 |
| 25W | 6.28 | 20.3 | 19.6 | 226.9 (4.41 ms) | 14.7 | 15.5 | 90.4 | 7.5 | 71.3 |
| 15W | 6.43 | 14.3 | 13.6 | 155.7 (6.42 ms) | 11.3 | 13.8 | 99.4 | 8.0 | 67.3 |

Tokens per joule: 1.00 / 1.03 / 1.05.

## Switch modes (Orin Nano Super)
```
grep "POWER_MODEL ID" /etc/nvpmodel.conf   # 0 = 15W, 1 = 25W, 2 = MAXN_SUPER
sudo nvpmodel -m 1
sudo nvpmodel -q
```

## Scripts
- `bench_power.py`: idle 15 s, YOLO26 TensorRT on 300 predictions of real photos (`IMGS` glob), Ollama `llama3.2:3b` 256 tokens × 3 (temperature 0). Appends to `~/power/results.csv`.
- `gpu_bench.py`: loads an Ultralytics `.engine` directly with the TensorRT runtime (skips the JSON header), 100 warm-up + 1000 `execute_async_v3` calls on GPU buffers. Appends to `~/power/gpu.csv`.

```
IMGS='~/yolo/parts/dataset/images/*.jpg' python bench_power.py
python gpu_bench.py
```

Video: ChinarSoft on YouTube.
