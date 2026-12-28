#!/bin/bash
# Same model (Qwen3-4B, 4-bit), three engines, one Jetson Orin Nano Super.
cd ~/engines; source ~/edgellm-env/bin/activate; export HF_HOME=~/engines/hf
IMG=ghcr.io/nvidia-ai-iot/llama_cpp:latest-jetson-orin
rm -f results.csv; sleep 3
export FREE_IDLE=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
echo "== Same model, three engines | Qwen3-4B 4-bit | Jetson Orin Nano Super 8 GB =="
echo "idle free RAM: $FREE_IDLE MB"
echo; echo "[1/3] Ollama $(ollama --version | awk '{print $NF}') — qwen3:4b (Q4_K_M)"
python -u engine_bench.py Ollama http://127.0.0.1:11434/v1 qwen3:4b
curl -s localhost:11434/api/generate -d '{"model":"qwen3:4b","keep_alive":0}' >/dev/null; sleep 8
echo; echo "[2/3] llama.cpp (NVIDIA Jetson container) — Qwen3-4B-Q4_K_M.gguf"
sudo docker run -d --rm --name llamacpp --runtime nvidia --network host -v ~/engines/gguf:/models $IMG \
  llama-server -m /models/Qwen3-4B-Q4_K_M.gguf -ngl 99 -c 2048 --port 8081 >/dev/null
until curl -sf localhost:8081/health >/dev/null; do sleep 1; done
python -u engine_bench.py llama.cpp http://127.0.0.1:8081/v1 qwen3-4b
sudo docker stop llamacpp >/dev/null; sleep 8
echo; echo "[3/3] TensorRT Edge-LLM $(trtedge --version 2>/dev/null | awk '{print $NF}') — Qwen3-4B-AWQ (INT4)"
trtedge serve Qwen/Qwen3-4B-AWQ --cache-dir ~/engines/trtcache --max-input-len 512 --max-kv-cache-capacity 1024 --port 8000 > serve.log 2>&1 &
P=$!
until curl -sf localhost:8000/health/ready >/dev/null; do sleep 1; done
python -u engine_bench.py "TensorRT Edge-LLM" http://127.0.0.1:8000/v1 Qwen/Qwen3-4B-AWQ
kill $P; wait $P 2>/dev/null
python show.py
