#!/usr/bin/env python3
"""Final table for the engine comparison."""
import csv, os
rows = list(csv.DictReader(open(os.path.expanduser("~/engines/results.csv"))))
print("\n== Qwen3-4B, 4-bit | Jetson Orin Nano Super 8 GB | MAXN_SUPER | 256 tokens, temp 0 ==")
print(f"{'engine':20s} {'tok/s':>6s} {'1st token':>10s} {'RAM used':>9s} {'watts':>6s}")
for r in rows:
    print(f"{r['engine']:20s} {float(r['tok_s']):6.1f} {int(r['ttft_ms']):7d} ms {int(r['ram_used_mb']):6d} MB {float(r['watts']):6.1f}")
