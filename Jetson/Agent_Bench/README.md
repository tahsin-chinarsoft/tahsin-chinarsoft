# Small LLMs as AI agents on a Jetson Orin Nano Super (8 GB)

Six local models in Ollama, the same 10 requests, temperature 0, two tools only:
`count_parts(tray, kind)` (YOLO26 TensorRT on my tray photos) and `jetson_status()` (temperature, RAM, power mode).
No delete tool, no shell. Detector loaded and desktop on during the run (MAXN_SUPER).

## Results (checked by hand)
The script scores answers automatically, but I read all 60 answers by hand: the checker missed "84." (full stop) and "zero" written as a word, and accepted one made-up temperature.

| Model | Correct tool calls | Correct answers | s / task | tok/s | Board W |
|---|---|---|---|---|---|
| gemma4:e2b | 10/10 | 10/10 | 6.6 | 56.8 | 18.7 |
| qwen3.5:2b | 10/10 | 10/10 | 8.2 | 22.3 | 19.7 |
| qwen2.5:7b | 9/10 | 9/10 | 7.1 | 7.5 | 16.5 |
| llama3.2:3b | 7/10 | 6/10 | 1.8 | 21.7 | 20.3 |
| llama3.2:1b | 4/10 | 6/10 | 2.7 | 39.1 | 19.0 |
| gemma4:e4b | did not load (6.6 GB, out of memory next to the detector + desktop) | | | | |

Notable mistakes: llama3.2:3b added "the CPU temperature is 48°C" without calling the tool; llama3.2:1b printed tool calls as text; qwen2.5:7b sent `kind=null`, got an error and answered 21 parts (real: 14).

## Run
```
DATA=~/yolo/parts/dataset ENGINE=~/yolo/parts/runs/detect/parts26/weights/best.engine \
python agent_bench.py llama3.2:1b qwen3.5:2b gemma4:e2b llama3.2:3b gemma4:e4b qwen2.5:7b
```
Tip: use `python -u` if you pipe the output, otherwise it is buffered until the end.

Video: ChinarSoft on YouTube.
