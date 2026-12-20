# Train YOLO26 on Your Own Parts & Run It on a Jetson Orin Nano

ChinarSoft YouTube video: a plate counter for buttons and magnets in seven colours. Everything (data capture, labelling, training, TensorRT export and the live counter) runs on one Jetson Orin Nano Super. No cloud, no gaming PC.

▶ Video: [YOLO26 Custom Training on Jetson Orin Nano: 160 Photos → 3.7 ms Part Counter](https://youtu.be/9rkfUcWSb68) · Shorts: [32 parts, 3.7 ms](https://youtube.com/shorts/NZEhUEGx7dg), [It never saw pink](https://youtube.com/shorts/_kIxCXuw-v0) · Install YOLO26 first: [YOLO26 on Jetson Orin Nano (JetPack 7.2)](https://youtu.be/0UxXNWHBBHg) ([code](../YOLO26_Install))

## The idea

YOLO learns only **what** a part is: `button`, `magnet` or `plate`. The **colour** is measured separately with plain HSV inside every box. So the model needs just three classes, labelling stays fast, and a colour that was never in the training data can still be read. To test that, all pink buttons were kept out of training.

## Results

| | |
| --- | --- |
| Dataset | 160 photos (1920×1080), about 2,000 parts |
| Training | YOLO26n, 100 epochs, **14.8 min on the Jetson** |
| Validation | mAP50 **0.995**, mAP50-95 **0.888** (button 0.86, magnet 0.88, plate 0.925) |
| Speed (`bench_parts.py`) | PyTorch 23.18 ms → TensorRT FP16 **3.72 ms** (~269 FPS) |
| Kitting test | 7 plates, all totals correct; 1 colour wrong out of 32 parts on the last plate (a very dark green read as blue) |
| Unseen colour | 3 pink buttons: found as buttons, colour read as pink |

## Tested on

Jetson Orin Nano Super 8 GB, JetPack 7.2, Python 3.12, PyTorch 2.15.0+cu132, Ultralytics 8.4.211, TensorRT 10.16, Logitech C922 (1920×1080 MJPG) looking straight down, white plate on a blue cutting mat. Set up the environment with [YOLO26_Install](../YOLO26_Install).

## Files

| File | What it does |
| --- | --- |
| `cam_setup.sh` | Locks exposure, white balance and focus on the C922 (`./cam_setup.sh 30 5000 10`) |
| `gen_shots.py` | Writes `shots.csv`: 160 guided steps, each changes only 1–4 parts. Edit `BTN` / `MAG` to match your parts |
| `guided_capture.py` | Live view + "add 1 red button, remove 3 blue" instructions in the browser (`http://<jetson-ip>:8097`). Space = save, B = back |
| `prelabel.py` | First-guess labels with OpenCV HoughCircles, checked against `shots.csv`. Photos that match exactly → round 1 |
| `parts.yaml` | Dataset file (3 classes) |
| `bench_parts.py` | 10 warm-up + 100 timed runs, PyTorch vs TensorRT |
| `calibrate_colors.py` | Measures H, S, V of every part in one calibration photo → `colors.json` |
| `colors.json` | HSV centroids used in the video (OpenCV ranges) |
| `parts_count.py` | The kitting station: waits for a plate, locks the count when the hand is gone and the count is stable for 1 s, live view on port 8097, logs every frame |

## Step by step

```bash
cd ~/yolo/parts && source ~/yolo-env/bin/activate

# 1. camera + guided capture
./cam_setup.sh 30 5000 10
python gen_shots.py
python guided_capture.py            # open http://<jetson-ip>:8097, follow the steps

# 2. first-guess labels (no hand drawing) -> dataset/labels + exact.txt
python prelabel.py dataset/images shots.csv dataset/labels
#    put the exact.txt photos into dataset/train.txt / val.txt (we used 71 / 11)

# 3. round 1
yolo detect train model=yolo26n.pt data=dataset/parts.yaml epochs=40 imgsz=640 batch=4 workers=1 device=0 name=r1

# 4. let the round-1 model label all photos, fix the few mistakes by hand
yolo detect predict model=runs/detect/r1/weights/best.pt source=dataset/images conf=0.3 save=False save_txt=True save_conf=True name=r1pred

# 5. round 2 on all photos
yolo detect train model=yolo26n.pt data=dataset/parts.yaml epochs=100 imgsz=640 batch=4 workers=1 device=0 \
  name=parts26 hsv_h=0.3 hsv_s=0.5 flipud=0.5 fliplr=0.5 degrees=180

# 6. TensorRT FP16 (about 7 minutes on the Orin Nano) + benchmark
yolo export model=runs/detect/parts26/weights/best.pt format=engine quantize=16 device=0
python bench_parts.py

# 7. colours + the live counter
python calibrate_colors.py colors.jpg   # copy the values into colors.json
python parts_count.py                   # q + Enter to stop
```

## Things that went wrong (and the fixes)

- **"Killed" at the end of round 1.** Training finished, the final validation ran out of memory. The weights were already saved.
- **"Killed" again at epoch 18 of round 2.** `free -h` showed `Swap: 0B`. Fix: an 8 GB swap file, close desktop apps, `batch=4 workers=1`:
  ```bash
  sudo fallocate -l 8G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
  ```
- **Auto exposure washed out the yellow magnets** in daylight → lock every camera setting by hand.
- **Light changes colour.** In the morning sun an olive green button read as H 42, close to yellow → take one calibration photo before every session.
- **Red vs orange** have almost the same hue; red is darker and more saturated, so compare H, S and V, not just H.
- **The capture list can be wrong too.** On 11 photos in a row the model found one magnet fewer than `shots.csv`. The model was right.

## Notes

- The capture page in the video was shown in English; the original run used a Turkish version of the same page.
- The radii in `prelabel.py` (magnet 62–95 px, button 30–50 px, plate 380–600 px) are for this camera height. Tune them for your setup.
