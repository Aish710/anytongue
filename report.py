"""Summarises timings.log after real calls. Run: python report.py"""
import re
import statistics

steps = {}
with open("timings.log") as f:
    for line in f:
        found = re.match(r"\S+ (\S+) ([\d.]+)s", line)
        if found and not found[1].startswith(("speech-arrived", "sound-")):
            steps.setdefault(found[1], []).append(float(found[2]))

print("| Step | Times measured | Median | Slowest |\n|---|---|---|---|")
for step, times in steps.items():
    print(f"| {step} | {len(times)} | {statistics.median(times):.2f}s | {max(times):.2f}s |")
