#!/usr/bin/env python3
"""First-guess labels with classic circle detection (no AI, no hand drawing).

Buttons and magnets are round and have very different sizes, so OpenCV HoughCircles can
label most of them. The plate is the largest circle. Every photo is then checked against
shots.csv: photos whose button/magnet counts match the list exactly go into round 1.

Usage:  python prelabel.py [images_dir] [shots.csv] [labels_out]
        defaults: dataset/images  shots.csv  dataset/labels
Output: YOLO labels (0 = button, 1 = magnet, 2 = plate) and exact.txt (photos that match the list).
Radii are in pixels for a 1920x1080 top-down camera ~45 cm above the table: tune them for yours.
"""
import csv, os, sys
import cv2
import numpy as np

MAGNET_R = (62, 95)
BUTTON_R = (30, 50)
PLATE_R = (380, 600)
CLS = {"button": 0, "magnet": 1, "plate": 2}


def hough(ch, rmin, rmax, min_dist, p1, p2):
    c = cv2.HoughCircles(ch, cv2.HOUGH_GRADIENT, dp=1.2, minDist=min_dist, param1=p1, param2=p2,
                         minRadius=rmin, maxRadius=rmax)
    return [] if c is None else [tuple(map(float, x)) for x in c[0]]


def nms(cands):
    keep = []
    for x, y, r, cls in sorted(cands, key=lambda t: -t[2]):
        if all(np.hypot(x - k[0], y - k[1]) > 0.8 * max(r, k[2]) for k in keep):
            keep.append((x, y, r, cls))
    return keep


def detect(im):
    """returns ([(x, y, r, 'button'|'magnet')], [(x, y, r)] plate)"""
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    s = cv2.medianBlur(hsv[:, :, 1], 5)                       # saturation: yellow on white shows up here
    g = cv2.medianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), 5)
    plate = hough(cv2.GaussianBlur(g, (9, 9), 3), PLATE_R[0], PLATE_R[1], 600, 80, 40)[:1]
    white = ((hsv[:, :, 1] < 60) & (hsv[:, :, 2] > 110)).astype(np.uint8)   # plate surface / glare
    cands = []
    for ch in (s, g):
        cands += [(x, y, r, "magnet") for x, y, r in hough(ch, MAGNET_R[0], MAGNET_R[1], 120, 100, 30)]
        cands += [(x, y, r, "button") for x, y, r in hough(ch, BUTTON_R[0], BUTTON_R[1], 60, 100, 24)]
    good = []
    for x, y, r, cl in cands:
        if plate and np.hypot(x - plate[0][0], y - plate[0][1]) > plate[0][2] * 0.97:
            continue                                         # outside the plate
        m = np.zeros(white.shape, np.uint8)
        cv2.circle(m, (int(x), int(y)), int(r * 0.8), 1, -1)
        area = m.sum()
        if area == 0:
            continue
        fill = 1 - white[m == 1].sum() / area                # a real part is not mostly white
        if fill < (0.80 if cl == "magnet" else 0.70):
            continue
        good.append((x, y, r, cl))
    return nms(good), plate


def yolo_line(cls, x, y, r, w, h):
    x0, y0, x1, y1 = max(0, x - r), max(0, y - r), min(w, x + r), min(h, y + r)
    return f"{CLS[cls]} {(x0 + x1) / 2 / w:.6f} {(y0 + y1) / 2 / h:.6f} {(x1 - x0) / w:.6f} {(y1 - y0) / h:.6f}"


def main():
    img_dir = sys.argv[1] if len(sys.argv) > 1 else "dataset/images"
    shots = sys.argv[2] if len(sys.argv) > 2 else "shots.csv"
    out = sys.argv[3] if len(sys.argv) > 3 else "dataset/labels"
    os.makedirs(out, exist_ok=True)
    truth = {int(r["shot"]): r for r in csv.DictReader(open(shots, encoding="utf-8"))}
    exact, checked, plates = [], 0, 0
    files = sorted(f for f in os.listdir(img_dir) if f.lower().endswith(".jpg"))
    for f in files:
        im = cv2.imread(os.path.join(img_dir, f)); h, w = im.shape[:2]
        parts, plate = detect(im)
        plates += bool(plate)
        lines = [yolo_line(cl, x, y, r, w, h) for x, y, r, cl in parts] + [yolo_line("plate", *p, w, h) for p in plate]
        open(os.path.join(out, f[:-4] + ".txt"), "w").write("\n".join(lines) + ("\n" if lines else ""))
        t = truth.get(int(f[5:8]))
        if t and t["truth_ok"] == "1":
            checked += 1
            tb = sum(int(t[k]) for k in t if k.startswith("button_"))
            tm = sum(int(t[k]) for k in t if k.startswith("magnet_"))
            db = sum(1 for p in parts if p[3] == "button"); dm = sum(1 for p in parts if p[3] == "magnet")
            if (tb, tm) == (db, dm):
                exact.append(f)
    open("exact.txt", "w").write("\n".join(exact) + "\n")
    print(f"{len(files)} photos | plate found in {plates} | {len(exact)} of {checked} checked photos match the list exactly")
    print(f"labels: {out}   round-1 list: exact.txt")


if __name__ == "__main__":
    main()
