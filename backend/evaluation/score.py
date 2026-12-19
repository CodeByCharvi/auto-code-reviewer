"""Compute precision from the hand-labeled CSV, with 95% confidence intervals.

    python -m evaluation.score labels.csv [--times scan_times.csv]
Precision = real issues / findings reported. Recall cannot be measured this way.
"""
import argparse
import csv
import statistics
from collections import defaultdict

YES, NO = {"y", "yes", "tp", "true", "1"}, {"n", "no", "fp", "false", "0"}


def wilson(tp: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = tp / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return (c - m) / d, (c + m) / d


def load(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for r in rows:
        v = (r.get("verdict") or "").strip().lower()
        if v in YES or v in NO:
            out.append({**r, "tp": v in YES})
    return out


def table(rows: list[dict], key: str) -> list[str]:
    groups = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r["tp"])
    lines = [f"| {key} | labeled | real | precision | 95% interval |", "|---|---|---|---|---|"]
    for k in sorted(groups):
        n, tp = len(groups[k]), sum(groups[k])
        lo, hi = wilson(tp, n)
        lines.append(f"| {k} | {n} | {tp} | {tp / n:.0%} | {lo:.0%} to {hi:.0%} |")
    return lines


def report(rows: list[dict]) -> str:
    if not rows:
        return "No labeled rows yet. Fill the verdict column with y or n."
    n, tp = len(rows), sum(r["tp"] for r in rows)
    lo, hi = wilson(tp, n)
    out = [f"Overall precision: {tp}/{n} = {tp / n:.0%} (95% interval {lo:.0%} to {hi:.0%}), "
           f"{len({r['repo'] for r in rows})} repos", ""]
    for key in ("tool", "severity"):
        out += table(rows, key) + [""]
    out.append("Precision only: it counts false alarms, not missed issues.")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("labels")
    ap.add_argument("--times")
    args = ap.parse_args()
    print(report(load(args.labels)))
    if args.times:
        with open(args.times, newline="", encoding="utf-8-sig") as fh:
            secs = [float(r["seconds"]) for r in csv.DictReader(fh)]
        if secs:
            print(f"\nScan time over {len(secs)} repos: median {statistics.median(secs):.1f}s, max {max(secs):.1f}s")


if __name__ == "__main__":
    main()
