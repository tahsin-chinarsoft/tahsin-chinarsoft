# Same model, three engines on a Jetson Orin Nano Super (8 GB)

Video: ChinarSoft on YouTube — "Ollama vs llama.cpp vs TensorRT Edge-LLM on Jetson Orin Nano"

Qwen3-4B, 4-bit, one question, 256 tokens max, temperature 0, 1 warm-up + 3 runs, engines run one after another.

| Engine | Model file | tok/s | First token | RAM used | Power |
|---|---|---|---|---|---|
| Ollama 0.40.16 | qwen3:4b (Q4_K_M) | 16.5 | 86 ms | 2654 MB | 20.8 W |
| llama.cpp (ghcr.io/nvidia-ai-iot/llama_cpp:latest-jetson-orin) | Qwen3-4B-Q4_K_M.gguf | 16.6 | 342 ms | 2560 MB | 20.6 W |
| TensorRT Edge-LLM 0.12.2 | Qwen/Qwen3-4B-AWQ (INT4) | 21.7 | 144 ms | 3054 MB | 20.8 W |

JetPack 7.2 (L4T R39.2.2), MAXN_SUPER, desktop on. Edge-LLM engine build: 235 s (one time, cached).
Note: Ollama did not honour `think: false` for this model, so its text began with reasoning; generation speed is unaffected.

## Files
- `engine_bench.py` — OpenAI-compatible streaming benchmark (Ollama native API with `think: false`): first token time, tok/s, RAM, board power (tegrastats VDD_IN).
- `run_all.sh` — runs the three engines one after another.
- `show.py` — final table.

## TensorRT Edge-LLM on a Jetson that has TensorRT 11
The published Orin wheel targets TensorRT 10 (`jetson-orin-jp72-cu13-sm87`). If `runtime.load()` reports
"found 0 ... libnvinfer.so.11", use the TensorRT 10 library that JetPack 7.2 still ships:

```bash
python3 -m venv ~/edgellm-env && source ~/edgellm-env/bin/activate
pip install "tensorrt-cu13-bindings==10.16.1.11" "tensorrt-edgellm[runtime]"
SP=$(python -c "import site;print(site.getsitepackages()[0])")
mkdir -p $SP/tensorrt && printf 'import sys, tensorrt_bindings as _t\nsys.modules[__name__] = _t\n' > $SP/tensorrt/__init__.py
python -c "import tensorrt; from tensorrt_edgellm import runtime; runtime.load(); print('EDGELLM OK')"
export HF_HOME=~/engines/hf
trtedge chat Qwen/Qwen3-4B-AWQ --cache-dir ~/engines/trtcache --max-input-len 512 --max-kv-cache-capacity 1024
```
