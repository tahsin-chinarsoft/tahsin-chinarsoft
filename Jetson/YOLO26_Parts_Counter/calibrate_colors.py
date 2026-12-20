#!/usr/bin/env python3
"""Measure the real H, S, V of every part in one calibration photo (do this before every session).

Put every colour on one plate, take one photo, then:  python calibrate_colors.py colors.jpg
It prints each part with its number and H S V (OpenCV ranges: H 0-180, S and V 0-255) and writes
colors_idx.jpg with the numbers drawn on. Copy the values into colors.json; a colour may have
several centroids, e.g. "green": [[69, 113, 37], [102, 149, 36]] for an olive and a dark green.
"""
import math, sys
import cv2
import numpy as np
from prelabel import detect


def hsv_of(hsv, x, y, r, kind):
    crop = hsv[int(max(0, y - r)):int(y + r), int(max(0, x - r)):int(x + r)]
    h, w = crop.shape[:2]; yy, xx = np.mgrid[:h, :w]; rr = min(h, w) / 2
    d = np.hypot(xx - w / 2, yy - h / 2)
    a, b = (0.35, 0.8) if kind == "button" else (0.55, 0.85)          # ring: skip button holes and magnet centre
    m = (d > a * rr) & (d < b * rr) & ~((crop[:, :, 2] > 225) & (crop[:, :, 1] < 70))   # drop glare
    hh = crop[:, :, 0][m].astype(np.float32) * math.pi / 90
    H = (math.degrees(math.atan2(np.sin(hh).mean(), np.cos(hh).mean())) / 2) % 180   # circular mean
    return round(H), int(np.median(crop[:, :, 1][m])), int(np.median(crop[:, :, 2][m]))


im = cv2.imread(sys.argv[1] if len(sys.argv) > 1 else "colors.jpg")
hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
parts, plate = detect(im)
parts.sort(key=lambda p: (round(p[1] / 120), p[0]))
for i, (x, y, r, kind) in enumerate(parts):
    print(f"{i:2d}  {kind:6s}  H S V = {hsv_of(hsv, x, y, r, kind)}")
    cv2.putText(im, str(i), (int(x) - 14, int(y) + 12), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 3, cv2.LINE_AA)
cv2.imwrite("colors_idx.jpg", im)
print(f"{len(parts)} parts. Numbers drawn in colors_idx.jpg")
