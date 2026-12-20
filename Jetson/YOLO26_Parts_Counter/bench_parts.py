from ultralytics import YOLO
img = "dataset/images/shot_060_C.jpg"
for m in ["runs/detect/parts26/weights/best.pt", "runs/detect/parts26/weights/best.engine"]:
    model = YOLO(m, task="detect")
    for _ in range(10):
        model(img, device=0, verbose=False)
    t = [model(img, device=0, verbose=False)[0].speed["inference"] for _ in range(100)]
    r = model(img, device=0, verbose=False)[0]
    n = {model.names[int(c)]: int((r.boxes.cls == c).sum()) for c in r.boxes.cls.unique()}
    avg = sum(t) / len(t)
    print(f"{m.split('/')[-1]:12s} {avg:6.2f} ms  (~{1000/avg:.0f} FPS)  {n}")
