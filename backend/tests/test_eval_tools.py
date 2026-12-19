import csv

import pytest

from evaluation.collect import sample, snippet
from evaluation.score import load, report, wilson


def test_wilson_interval():
    lo, hi = wilson(8, 10)
    assert lo == pytest.approx(0.490, abs=0.01) and hi == pytest.approx(0.943, abs=0.01)
    assert wilson(0, 0) == (0.0, 0.0)


def test_sampling_is_repeatable_and_capped():
    items = [{"n": i} for i in range(50)]
    assert sample(items, 5, 1) == sample(items, 5, 1) and len(sample(items, 5, 1)) == 5


def test_snippet_shows_numbered_context(tmp_path):
    (tmp_path / "a.py").write_text("a\nb\nc\nd\ne\n")
    assert snippet(tmp_path, "a.py", 3) == "1: a\n2: b\n3: c\n4: d\n5: e"
    assert snippet(tmp_path, "missing.py", 3) == ""


def test_score_ignores_unlabeled_rows(tmp_path):
    path = tmp_path / "l.csv"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, ["repo", "file", "line", "tool", "rule", "severity", "message", "code", "verdict"])
        w.writeheader()
        for v, sev in [("y", "high"), ("n", "high"), ("yes", "low"), ("", "low")]:
            w.writerow({"repo": "r", "file": "f", "line": 1, "tool": "bandit", "rule": "B1", "severity": sev,
                        "message": "m", "code": "", "verdict": v})
    rows = load(str(path))
    assert len(rows) == 3
    text = report(rows)
    assert "2/3" in text and "| high | 2 | 1 | 50%" in text
