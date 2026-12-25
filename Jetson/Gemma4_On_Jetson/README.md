# Gemma 4 on Jetson Orin Nano (8 GB): Ollama vs llama.cpp vs MTP

Video: Gemma 4 on Jetson Orin Nano: NVIDIA Says 25.7 tok/s. I Got 31.7. (ChinarSoft on YouTube)

Measured on 25 Dec 2026: Jetson Orin Nano Super 8 GB, JetPack 7.2 (R39.2.2), MAXN_SUPER, desktop ON, Ollama 0.40.16, Docker 29.10.1, container `ghcr.io/nvidia-ai-iot/llama_cpp:latest-jetson-orin`.

## Results

| Runtime | Model | tok/s |
|---|---|---|
| Ollama (default, thinking on) | gemma4:e4b | 6.0 |
| Ollama | gemma4:e2b | 49.3 |
| llama.cpp (NVIDIA container) | google/gemma-4-E4B-it-qat-q4_0-gguf | 15.6 |
| llama.cpp, no MTP | unsloth/gemma-4-E4B-it-GGUF:Q4_0 | 15.7 |
| llama.cpp + MTP | unsloth/gemma-4-E4B-it-GGUF:Q4_0 + mtp drafter | 31.7 |

Benchmark: same prompt, 256 tokens, temperature 0, 1 warm-up + 3 runs (`g4_bench.py`). Power ~20 W (tegrastats VDD_IN average), GPU 74–76 °C.

Vision (`g4_see.py`, one photo, no camera): Gemma 4 E4B counted 15 buttons in 12.2 s. Truth: 16 buttons + 1 plate. A trained YOLO26n (TensorRT) got all 17 in 5.3 ms.
Audio (`g4_hear.py`, 15 s shift report, 16 kHz mono WAV): 6/6 JSON fields correct in 6.7 s.
Function calling (`g4_tools.py`): the model calls `get_jetson_status()` (thermal zones, RAM, power mode).

## 1. Ollama
```bash
ollama pull gemma4:e4b
ollama run gemma4:e4b --verbose "Explain OEE in a factory in three sentences."
ollama ps
```

## 2. llama.cpp in NVIDIA's Jetson container
Stop Ollama first to free memory (`sudo systemctl stop ollama`).
```bash
sudo docker run --rm -it --runtime nvidia --network host \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  ghcr.io/nvidia-ai-iot/llama_cpp:latest-jetson-orin \
  llama-server -hf google/gemma-4-E4B-it-qat-q4_0-gguf --hf-file gemma-4-E4B_q4_0-it.gguf \
  --host 0.0.0.0 --port 8000 --ctx-size 8192 --parallel 1 --n-gpu-layers 999 \
  --jinja --lazy-mode on --load-mode mmap --cache-ram 0
```
Note: with `--ctx-size 36864` (NVIDIA's example) and the desktop running, audio input crashed the server with CUDA out of memory. 8192 works.

## 3. MTP (multi-token prediction)
```bash
sudo docker run --rm -it --runtime nvidia --network host \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  ghcr.io/nvidia-ai-iot/llama_cpp:latest-jetson-orin \
  llama-server -hf unsloth/gemma-4-E4B-it-GGUF:Q4_0 --spec-type draft-mtp --spec-draft-n-max 2 \
  --host 0.0.0.0 --port 8000 --ctx-size 8192 --parallel 1 --n-gpu-layers 999 \
  --jinja --load-mode mmap --cache-ram 0
```
The `mtp-gemma-4-E4B-it.gguf` drafter downloads automatically.

## 4. Scripts (OpenAI-compatible endpoint on port 8000)
```bash
python3 g4_bench.py http://localhost:8000 gemma 3
python3 g4_see.py photo.jpg "What is on this table? Count the buttons and the magnets, and give the count for each colour."
python3 g4_hear.py note.wav "Transcribe this shift report, then give machine, line, stop time, restart time, downtime and reason as JSON."
python3 g4_tools.py "Is my Jetson running hot right now? Answer in two sentences."
```
`g4_see.py`, `g4_hear.py` and `g4_tools.py` turn thinking off (`enable_thinking: False`); with thinking on, the token budget can be used up before any answer.
Audio must be WAV (16 kHz mono): `ffmpeg -i note.mp3 -ar 16000 -ac 1 note.wav`.
