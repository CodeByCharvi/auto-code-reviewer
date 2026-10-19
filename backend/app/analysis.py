"""Static analysis: ruff + bandit (subprocess, no shell) plus a built-in secrets scan."""
import json
import re
import subprocess
import sys
from pathlib import Path

from .config import settings

EXCLUDES = ["node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build"]

SECRET_PATTERNS = [
    ("hardcoded-aws-key", re.compile(r"AKIA[0-9A-Z]{16}"), "Possible AWS access key ID committed to source"),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "Private key committed to source"),
    (
        "hardcoded-password",
        re.compile(r"""(?i)\b(password|passwd|secret|api[_-]?key|token)\b\s*[:=]\s*['"][^'"\s]{6,}['"]"""),
        "Looks like a hardcoded credential; load it from the environment instead",
    ),
]
TEXT_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".yml", ".yaml", ".env", ".cfg", ".ini", ".toml", ".tf", ".sh"}


def _run(cmd: list[str], cwd: Path) -> str:
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=settings.tool_timeout, check=False
        )
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ""
    return proc.stdout


def _ruff(root: Path) -> list[dict]:
    out = _run(
        [sys.executable, "-m", "ruff", "check", ".", "--isolated", "--select", "E,F,B",
         "--output-format", "json", "--exclude", ",".join(EXCLUDES)],
        root,
    )
    try:
        items = json.loads(out or "[]")
    except json.JSONDecodeError:
        return []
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
    return findings


def _bandit(root: Path) -> list[dict]:
    out = _run(
        [sys.executable, "-m", "bandit", "-r", ".", "-f", "json", "-q", "-x", ",".join(f"./{e}" for e in EXCLUDES)],
        root,
    )
    try:
        data = json.loads(out or "{}")
    except json.JSONDecodeError:
        return []
    return [{
        "tool": "bandit", "rule": r.get("test_id", "bandit"),
        "severity": r.get("issue_severity", "LOW").lower(),
        "file": _rel(r.get("filename", ""), root), "line": r.get("line_number", 0),
        "message": r.get("issue_text", ""),
    } for r in data.get("results", [])]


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
        for lineno, line in enumerate(text.splitlines(), 1):
            for rule, pattern, msg in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append({"tool": "secrets", "rule": rule, "severity": "high",
                                     "file": path.relative_to(root).as_posix(), "line": lineno, "message": msg})
    return findings


def _rel(filename: str, root: Path) -> str:
    try:
        return Path(filename).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(filename).as_posix().lstrip("./")


_ORDER = {"high": 0, "medium": 1, "low": 2}


def run_analysis(root: Path) -> list[dict]:
    findings = _ruff(root) + _bandit(root) + _secrets(root)
    findings.sort(key=lambda f: (_ORDER.get(f["severity"], 3), f["file"], f["line"]))
    return findings
