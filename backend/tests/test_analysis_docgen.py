from pathlib import Path

from app.analysis import run_analysis
from app.docgen import generate_docs


def _write(tmp_path: Path):
    p = tmp_path / "proj"
    p.mkdir()
    (p / "main.py").write_text(
        'import os\nimport subprocess\nfrom fastapi import FastAPI\napp = FastAPI()\n'
        'API_KEY = "abcdef123456"\n\n@app.get("/ping")\ndef ping():\n    """Health check."""\n'
        '    subprocess.call("ls", shell=True)\n'
    )
    return p


def test_finds_issues_from_all_tools(tmp_path):
    findings = run_analysis(_write(tmp_path))
    tools = {f["tool"] for f in findings}
    assert {"ruff", "bandit", "secrets"} <= tools
    assert any(f["rule"] == "F401" for f in findings)  # unused import os
    assert findings[0]["severity"] == "high"  # sorted worst-first


def test_docs_include_routes_and_findings(tmp_path):
    root = _write(tmp_path)
    docs, stats = generate_docs(root, "proj", run_analysis(root))
    assert set(docs) == {"README.md", "API_REFERENCE.md", "ARCHITECTURE.md", "REVIEW_REPORT.md"}
    assert "/ping" in docs["API_REFERENCE.md"]
    assert "Health check." in docs["API_REFERENCE.md"]
    assert stats["routes"] == 1 and stats["high"] >= 1
