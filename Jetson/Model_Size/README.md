# How big an LLM fits on an 8 GB Jetson Orin Nano Super?

Video: ChinarSoft on YouTube — "How Big an AI Model Fits on an 8 GB Jetson Orin Nano?"

`size_bench.py` runs each Ollama model with the same prompt (256 tokens, 2 runs, temperature 0, num_ctx 2048) and logs file size, loaded size (`/api/ps`), GPU share, load time, tokens/s, lowest free RAM, swap and board power. Results go to `~/size/results.csv`.

```bash
python3 -u size_bench.py
```

## Results (JetPack 7.2, MAXN_SUPER, desktop on, ~6.1 GB free at start)

| Model | File GB | Loaded GB | GPU | Load s | tok/s | Min free MB | W |
|---|---|---|---|---|---|---|---|
| llama3.2:1b | 1.3 | 1.4 | 100% | 4.9 | 37.6 | 4008 | 15.8 |
| qwen3.5:2b | 2.7 | 2.3 | 100% | 26.0 | 22.3 | 2088 | 13.3 |
| llama3.2:3b | 2.0 | 2.3 | 100% | 4.2 | 20.8 | 3195 | 19.0 |
| gemma3:4b | 3.4 | 2.9 | 100% | 21.5 | 16.7 | 1403 | 13.3 |
| qwen2.5:7b | 4.7 | 4.6 | 100% | 5.9 | 11.2 | 965 | 20.5 |
| llama3.1:8b | 4.9 | 5.0 | 100% | 37.5 | 10.8 | 679 | 15.6 |
| gemma3:12b | 8.2 | – | – | – | failed to start | – | – |
| qwen2.5:14b | 9.0 | – | – | – | CUDA out of memory | – | – |

## Speed limit you can calculate

Each new token reads the whole model from memory, so `limit ≈ 102 GB/s ÷ loaded GB`.
Measured speed was 47–53% of that limit for every model.
