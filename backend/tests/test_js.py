import shutil

import pytest

from app import analysis
from app.analysis import analyze
from app.config import settings

HAS_ESLINT = bool(shutil.which("node")) and (settings.jstools_dir / "node_modules" / "eslint").exists()
needs_eslint = pytest.mark.skipif(not HAS_ESLINT, reason="run `npm ci` in backend/jstools to enable")


def _repo(tmp_path):
    (tmp_path / "server.js").write_text(
        "const cp = require('child_process');\nfunction run(input) {\n  eval(input);\n  cp.exec('ls ' + input);\n  return missingVar;\n}\n"
    )
    (tmp_path / "util.ts").write_text("import { exec } from 'child_process';\nexport function go(cmd: string) { exec(cmd); }\n")
    return tmp_path


@needs_eslint
def test_eslint_finds_js_and_ts_problems(tmp_path):
    result = analyze(_repo(tmp_path))
    found = {(f["file"], f["rule"]) for f in result["findings"] if f["tool"] == "eslint"}
    assert ("server.js", "no-undef") in found
    assert ("server.js", "security/detect-eval-with-expression") in found
    assert ("server.js", "security/detect-child-process") in found
    assert ("util.ts", "security/detect-child-process") in found
    assert result["warnings"] == []


@needs_eslint
def test_js_in_tests_and_noisy_rules_are_hidden(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "a.test.js").write_text("eval('1');\n")
    (tmp_path / "b.js").write_text("const unused = 1;\ntry { x(); } catch (e) {}\nfunction x() {}\n")
    assert not [f for f in analyze(tmp_path)["findings"] if f["tool"] == "eslint"]


def test_missing_eslint_is_reported_for_js_repos_only(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "jstools_dir", tmp_path / "nope")
    (tmp_path / "a.js").write_text("var a = 1;\n")
    assert any("ESLint is not installed" in w for w in analyze(tmp_path)["warnings"])
    py = tmp_path / "py"
    py.mkdir()
    (py / "a.py").write_text("x = 1\n")
    assert analyze(py)["warnings"] == []


def test_js_detection_skips_vendored_folders(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("1")
    assert not analysis._has_js(tmp_path)
