"""Run the reviewer on real repos and write a sample of findings to label by hand.

    python -m evaluation.collect repos.txt --per-repo 15
Output: labels.csv (fill the `verdict` column with y or n) and scan_times.csv.
"""
import argparse
import csv
import random
import subprocess
import tempfile
import time
from pathlib import Path

from app.analysis import analyze

FIELDS = ["repo", "file", "line", "tool", "rule", "severity", "message", "code", "verdict"]


def snippet(root: Path, file: str, line: int, ctx: int = 2) -> str:
    try:
        lines = (root / file).read_text(errors="ignore").splitlines()
    except OSError:
        return ""
    a, b = max(0, line - 1 - ctx), min(len(lines), line + ctx)
    return "\n".join(f"{n + 1}: {lines[n]}" for n in range(a, b))


def sample(findings: list[dict], k: int, seed: int) -> list[dict]:
    items = list(findings)
    random.Random(seed).shuffle(items)
    return items[:k]


def clone(url: str, dest: Path) -> Path:
    subprocess.run(["git", "clone", "--depth", "1", "--quiet", url, str(dest)], check=True, timeout=300)
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="?", help="text file with one GitHub URL per line")
    ap.add_argument("--local", action="append", default=[], help="a local folder to scan (repeatable)")
    ap.add_argument("--per-repo", type=int, default=15)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="labels.csv")
    ap.add_argument("--times", default="scan_times.csv")
    args = ap.parse_args()
    urls = [u.strip() for u in Path(args.repos).read_text().splitlines() if u.strip() and not u.startswith("#")] if args.repos else []
    rows, times = [], []
    targets = [(u, None) for u in urls] + [(p, Path(p)) for p in args.local]
    for name, local in targets:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                root = local or clone(name, Path(tmp) / "repo")
            except Exception as exc:  # keep going if one repo fails
                print(f"skip {name}: {exc}")
                continue
            t0 = time.time()
            result = analyze(root)
            secs = round(time.time() - t0, 1)
            n_files = sum(1 for p in root.rglob("*") if p.is_file() and ".git" not in p.parts)
            times.append({"repo": name, "files": n_files, "findings": len(result["findings"]),
                          "raw": result["raw_count"], "seconds": secs, "warnings": len(result["warnings"])})
            for f in sample(result["findings"], args.per_repo, args.seed):
                rows.append({"repo": name, **{k: f[k] for k in ("file", "line", "tool", "rule", "severity", "message")},
                             "code": snippet(root, f["file"], f["line"]), "verdict": ""})
            print(f"{name}: {len(result['findings'])} findings in {secs}s")
    with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        w.writerows(rows)
    with open(args.times, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, ["repo", "files", "findings", "raw", "seconds", "warnings"])
        w.writeheader()
        w.writerows(times)
    print(f"Wrote {len(rows)} findings to {args.out}. Fill the verdict column with y (real issue) or n (false alarm).")


if __name__ == "__main__":
    main()
