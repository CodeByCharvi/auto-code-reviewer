"""Static analysis: ruff + bandit (subprocess, no shell) plus a built-in secrets scan.

`analyze()` returns the cleaned findings AND any warnings (a tool that timed out or
produced unreadable output), so a missing tool is never silently mistaken for "no issues".
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .config import settings

EXCLUDES = ["node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build"]

# The variable name may contain the keyword (ADMIN_PASSWORD, db_secret_key, ...).
_CRED_RE = re.compile(
    r"""(?i)[A-Za-z0-9_]*(?:password|passwd|secret|api[_-]?key|token)[A-Za-z0-9_]*\s*[:=]\s*['"]([^'"\s]{6,})['"]"""
)
_PLACEHOLDERS = ("example", "changeme", "change-me", "your", "xxxx", "placeholder", "dummy", "<", "${", "$(")

SECRET_PATTERNS = [
    ("hardcoded-aws-key", re.compile(r"AKIA[0-9A-Z]{16}"), "Possible AWS access key ID committed to source"),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "Private key committed to source"),
]
CRED_MESSAGE = "Looks like a hardcoded credential; load it from the environment instead"
TEXT_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".yml", ".yaml", ".env", ".cfg", ".ini", ".toml", ".tf", ".sh"}
JS_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}
MAX_LINE = 1000  # skip minified one-liners; also keeps the regexes fast

_ORDER = {"high": 0, "medium": 1, "low": 2}
_TEST_PATH = re.compile(r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]*\.py$|_test\.py$")
_INFO_ONLY = {"B403", "B404"}  # bandit notices that just say "you imported pickle/subprocess"
_CRED_RULES = {"B105", "B106", "B107", "hardcoded-password"}


def _run(name: str, cmd: list[str], cwd: Path) -> tuple[str, str | None]:
    # Force UTF-8: on Windows the default code page cannot decode the tools' output for many repositories.
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=settings.tool_timeout, check=False, env=env)
    except subprocess.TimeoutExpired:
        return "", f"{name} timed out after {settings.tool_timeout}s, so its results are missing"
    except FileNotFoundError:
        return "", f"{name} could not be started, so its results are missing"
    if proc.stdout is None:
        return "", f"{name} output could not be read, so its results are missing"
    return proc.stdout, None


def _parse(name: str, out: str, default):
    if not out.strip():
        return default, None
    try:
        return json.loads(out), None
    except json.JSONDecodeError:
        return default, f"{name} produced output that could not be read, so its results are missing"


def _ruff(root: Path) -> tuple[list[dict], list[str]]:
    out, warn = _run(
        "ruff",
        [sys.executable, "-m", "ruff", "check", ".", "--isolated", "--select", "E,F,B",
         "--output-format", "json", "--exclude", ",".join(EXCLUDES)],
        root,
    )
    if warn:
        return [], [warn]
    items, warn = _parse("ruff", out, [])
    if warn:
        return [], [warn]
    findings = []
    for it in items:
        code = it.get("code") or "ruff"
        sev = "high" if code.startswith("E9") or code == "F821" else "medium" if code.startswith("F") else "low"
        findings.append({
            "tool": "ruff", "rule": code, "severity": sev,
            "file": _rel(it.get("filename", ""), root),
            "line": (it.get("location") or {}).get("row", 0),
            "message": it.get("message", ""),
        })
    return findings, []


def _bandit(root: Path) -> tuple[list[dict], list[str]]:
    out, warn = _run(
        "bandit",
        [sys.executable, "-m", "bandit", "-r", ".", "-f", "json", "-q", "-x", ",".join(f"./{e}" for e in EXCLUDES)],
        root,
    )
    if warn:
        return [], [warn]
    data, warn = _parse("bandit", out, {})
    if warn:
        return [], [warn]
    if not isinstance(data, dict):
        return [], ["bandit produced output in an unexpected format, so its results are missing"]
    return [{
        "tool": "bandit", "rule": r.get("test_id", "bandit"),
        "severity": r.get("issue_severity", "LOW").lower(),
        "file": _rel(r.get("filename", ""), root), "line": r.get("line_number", 0),
        "message": r.get("issue_text", ""),
    } for r in data.get("results", [])], []


def _has_js(root: Path) -> bool:
    for _, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in EXCLUDES]
        if any(Path(f).suffix.lower() in JS_EXT for f in files):
            return True
    return False


def _eslint_severity(rule: str) -> str:
    if rule == "no-undef":
        return "high"
    if rule.startswith("security/"):
        return "medium"
    return "low" if rule == "parse-error" or rule.startswith("@typescript-eslint/") else "medium"


def _eslint(root: Path) -> tuple[list[dict], list[str]]:
    """JavaScript and TypeScript: ESLint with a fixed config (recommended rules + eslint-plugin-security)."""
    if not _has_js(root):
        return [], []
    tools, node = settings.jstools_dir, shutil.which("node")
    entry = tools / "node_modules" / "eslint" / "bin" / "eslint.js"
    if not node or not entry.exists():
        return [], ["ESLint is not installed, so JavaScript and TypeScript results are missing"]
    out, warn = _run("eslint", [node, str(entry), "-c", str(tools / "eslint.config.mjs"), "--format", "json",
                                "--no-warn-ignored", "."], root)
    if warn:
        return [], [warn]
    if not out.strip():
        return [], ["ESLint did not produce results, so JavaScript and TypeScript results are missing"]
    data, warn = _parse("eslint", out, [])
    if warn:
        return [], [warn]
    findings = []
    for entry_ in data:
        for m in entry_.get("messages", []):
            rule = m.get("ruleId") or "parse-error"
            findings.append({"tool": "eslint", "rule": rule, "severity": _eslint_severity(rule),
                             "file": _rel(entry_.get("filePath", ""), root), "line": m.get("line") or 0,
                             "message": m.get("message", "")})
    return findings, []


def _secrets(root: Path) -> list[dict]:
    findings = []
    for path in root.rglob("*"):
        if not path.is_file() or any(p in EXCLUDES for p in path.parts):
            continue
        if path.suffix.lower() not in TEXT_EXT and path.name != ".env":
            continue
        try:
            if path.stat().st_size > 512_000:
                continue
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        for lineno, line in enumerate(text.splitlines(), 1):
            if len(line) > MAX_LINE:
                continue
            for rule, pattern, msg in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append({"tool": "secrets", "rule": rule, "severity": "high",
                                     "file": rel, "line": lineno, "message": msg})
            m = _CRED_RE.search(line)
            if m and not any(p in m.group(1).lower() for p in _PLACEHOLDERS):
                findings.append({"tool": "secrets", "rule": "hardcoded-password", "severity": "high",
                                 "file": rel, "line": lineno, "message": CRED_MESSAGE})
    return findings


def _rel(filename: str, root: Path) -> str:
    try:
        return Path(filename).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(filename).as_posix().lstrip("./")


# Rules that were almost always false alarms when the reviewer was measured on real repositories
# (see evaluation/results/results.md): style and idiom rules, assert-for-typing, and best-effort patterns.
NOISE_RULES = {"E501", "E402", "E731", "F403", "F405", "B008",
               "B101", "B110", "B603", "B607", "B403", "B404",
               "no-empty", "no-prototype-builtins", "no-useless-escape", "no-case-declarations", "no-unused-vars",
               "@typescript-eslint/no-unused-vars", "@typescript-eslint/no-explicit-any", "@typescript-eslint/no-require-imports"}
_TEST_PRONE = {"bandit", "eslint"}


def _is_noise(f: dict) -> bool:
    """Findings that are rarely actionable: noisy rules, and credential-style hits inside test files."""
    if f["rule"] in NOISE_RULES:
        return True
    in_tests = bool(_TEST_PATH.search(f["file"]))
    if in_tests and (f["tool"] in _TEST_PRONE or f["rule"] == "hardcoded-password"):
        return True
    return f["tool"] == "bandit" and f["rule"] in {"B105", "B106"} and f["message"].endswith("'None'")


def _dedupe(findings: list[dict]) -> list[dict]:
    """Merge findings that point at the same problem on the same line, keeping the most severe."""
    ranked = sorted(findings, key=lambda f: (_ORDER.get(f["severity"], 3), 0 if f["tool"] == "secrets" else 1))
    seen, kept = set(), []
    for f in ranked:
        category = "hardcoded-credential" if f["rule"] in _CRED_RULES else f["rule"]
        key = (f["file"], f["line"], category)
        if key not in seen:
            seen.add(key)
            kept.append(f)
    return kept


def analyze(root: Path) -> dict:
    ruff, ruff_warn = _ruff(root)
    bandit, bandit_warn = _bandit(root)
    js, js_warn = _eslint(root)
    raw = ruff + bandit + js + _secrets(root)
    findings = _dedupe([f for f in raw if not _is_noise(f)])
    findings.sort(key=lambda f: (_ORDER.get(f["severity"], 3), f["file"], f["line"]))
    return {"findings": findings, "warnings": ruff_warn + bandit_warn + js_warn, "raw_count": len(raw)}


def run_analysis(root: Path) -> list[dict]:
    return analyze(root)["findings"]
