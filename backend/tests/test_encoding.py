from types import SimpleNamespace

from app import analysis
from app.analysis import analyze


def test_tools_are_run_with_utf8_decoding(tmp_path, monkeypatch):
    seen = []

    def fake(cmd, **kw):
        seen.append(kw)
        return SimpleNamespace(stdout="{}" if "bandit" in cmd else "[]", stderr="", returncode=0)

    monkeypatch.setattr(analysis.subprocess, "run", fake)
    (tmp_path / "a.py").write_text("x = 1\n")
    analyze(tmp_path)
    assert seen and all(k["encoding"] == "utf-8" and k["errors"] == "replace" for k in seen)
    assert all(k["env"]["PYTHONUTF8"] == "1" for k in seen)


def test_missing_output_is_a_warning_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(analysis.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout=None, stderr="", returncode=1))
    (tmp_path / "a.py").write_text("x = 1\n")
    result = analyze(tmp_path)
    assert result["findings"] == [] and len(result["warnings"]) == 2
    assert all("could not be read" in w for w in result["warnings"])


def test_non_ascii_source_is_analyzed(tmp_path):
    (tmp_path / "é.py").write_text("import os\nname = 'héllo \u2713'\n", encoding="utf-8")
    assert any(f["rule"] == "F401" for f in analyze(tmp_path)["findings"])
