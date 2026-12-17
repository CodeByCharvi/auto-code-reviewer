"""Measure precision/recall of the reviewer against labeled flaws.

Labels are lines ending in `# PLANTED`, or a JSON file: [{"file": "app/x.py", "line": 12}, ...].

    python -m evaluation.run_eval                      # built-in sample project
    python -m evaluation.run_eval --repo PATH [--labels labels.json]
"""
import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path

from app.analysis import analyze

from .sample_project import write_sample


def planted_from_markers(root: Path) -> set[tuple[str, int]]:
    out = set()
    for p in root.rglob("*.py"):
        for n, line in enumerate(p.read_text(errors="ignore").splitlines(), 1):
            if line.rstrip().endswith("# PLANTED"):
                out.add((p.relative_to(root).as_posix(), n))
    return out


def evaluate(root: Path, labels: set[tuple[str, int]] | None = None) -> dict:
    result = analyze(root)
    truth = labels if labels is not None else planted_from_markers(root)
    reported = {(f["file"], f["line"]) for f in result["findings"]}
    hit = truth & reported
    by_tool = Counter(f["tool"] for f in result["findings"])
    return {
        "labeled_flaws": len(truth),
        "reported_locations": len(reported),
        "true_positives": len(hit),
        "missed": sorted(truth - reported),
        "unlabeled_reports": sorted(reported - truth),
        "precision": round(len(hit) / len(reported), 3) if reported else 1.0,
        "recall": round(len(hit) / len(truth), 3) if truth else 1.0,
        "raw_tool_findings": result["raw_count"],
        "after_cleanup": len(result["findings"]),
        "by_tool": dict(by_tool),
        "warnings": result["warnings"],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo")
    ap.add_argument("--labels")
    args = ap.parse_args()
    labels = None
    if args.labels:
        labels = {(d["file"], int(d["line"])) for d in json.loads(Path(args.labels).read_text())}
    if args.repo:
        print(json.dumps(evaluate(Path(args.repo), labels), indent=2))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            print(json.dumps(evaluate(write_sample(Path(tmp))), indent=2))


if __name__ == "__main__":
    main()
