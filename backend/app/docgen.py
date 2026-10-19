"""Documentation generator: reads the repo's structure and Python AST, emits Markdown."""
import ast
from collections import Counter
from pathlib import Path

from .analysis import EXCLUDES

HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
LANGS = {".py": "Python", ".ts": "TypeScript", ".tsx": "TypeScript", ".js": "JavaScript",
         ".jsx": "JavaScript", ".java": "Java", ".go": "Go", ".rs": "Rust", ".tf": "Terraform",
         ".yml": "YAML", ".yaml": "YAML", ".md": "Markdown", ".html": "HTML", ".css": "CSS"}


def _files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and not any(part in EXCLUDES for part in p.relative_to(root).parts):
            yield p


def analyze_repo(root: Path) -> dict:
    langs: Counter = Counter()
    modules, routes = [], []
    total_lines = 0
    n_files = 0
    for p in _files(root):
        n_files += 1
        lang = LANGS.get(p.suffix.lower())
        if lang:
            langs[lang] += 1
        if p.suffix == ".py":
            try:
                src = p.read_text(errors="ignore")
                tree = ast.parse(src)
            except (SyntaxError, ValueError, OSError):
                continue
            total_lines += src.count("\n") + 1
            rel = str(p.relative_to(root))
            mod = {"path": rel, "doc": ast.get_docstring(tree) or "", "classes": [], "functions": []}
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                    mod["classes"].append({"name": node.name, "doc": ast.get_docstring(node) or "", "methods": methods})
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    mod["functions"].append({"name": node.name, "args": [a.arg for a in node.args.args],
                                             "doc": ast.get_docstring(node) or ""})
                    for dec in node.decorator_list:
                        r = _route(dec)
                        if r:
                            routes.append({**r, "handler": node.name, "file": rel, "doc": ast.get_docstring(node) or ""})
            modules.append(mod)
    return {"languages": dict(langs.most_common()), "modules": modules, "routes": routes,
            "files": n_files, "py_lines": total_lines}


def _route(dec: ast.expr) -> dict | None:
    if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr in HTTP_METHODS:
        if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
            return {"method": dec.func.attr.upper(), "path": dec.args[0].value}
    return None


def _tree(root: Path, depth: int = 2) -> str:
    lines = [f"{root.name}/"]

    def walk(d: Path, prefix: str, level: int):
        entries = [e for e in sorted(d.iterdir(), key=lambda e: (e.is_file(), e.name)) if e.name not in EXCLUDES]
        for i, e in enumerate(entries[:40]):
            last = i == len(entries[:40]) - 1
            lines.append(f"{prefix}{'└── ' if last else '├── '}{e.name}{'/' if e.is_dir() else ''}")
            if e.is_dir() and level < depth:
                walk(e, prefix + ("    " if last else "│   "), level + 1)

    walk(root, "", 1)
    return "\n".join(lines)


def _deps(root: Path) -> list[str]:
    out = []
    req = root / "requirements.txt"
    if req.exists():
        lines = [ln.strip() for ln in req.read_text(errors="ignore").splitlines()]
        out += [ln for ln in lines if ln and not ln.startswith(("#", "-"))][:25]
    return out


def generate_docs(root: Path, name: str, findings: list[dict], ai_summary: str = "") -> tuple[dict, dict]:
    info = analyze_repo(root)
    sev = Counter(f["severity"] for f in findings)
    stats = {"files": info["files"], "python_lines": info["py_lines"], "routes": len(info["routes"]),
             "languages": info["languages"], "findings": len(findings),
             "high": sev.get("high", 0), "medium": sev.get("medium", 0), "low": sev.get("low", 0)}

    langs = ", ".join(f"{k} ({v})" for k, v in info["languages"].items()) or "n/a"
    readme = [f"# {name}", "", f"> Auto-generated overview of `{name}`.", ""]
    if ai_summary:
        readme += ["## Summary", "", ai_summary, ""]
    readme += ["## At a glance", "", f"- **Files:** {info['files']}", f"- **Languages:** {langs}",
               f"- **Python lines:** {info['py_lines']}", f"- **HTTP routes detected:** {len(info['routes'])}", ""]
    deps = _deps(root)
    if deps:
        readme += ["## Python dependencies", ""] + [f"- `{d}`" for d in deps] + [""]
    readme += ["## Project layout", "", "```text", _tree(root), "```", ""]

    api = [f"# API reference: {name}", ""]
    if info["routes"]:
        api += ["| Method | Path | Handler | File |", "|---|---|---|---|"]
        api += [f"| {r['method']} | `{r['path']}` | `{r['handler']}` | `{r['file']}` |" for r in info["routes"]]
        api.append("")
        for r in info["routes"]:
            if r["doc"]:
                api += [f"### {r['method']} `{r['path']}`", "", r["doc"], ""]
    else:
        api.append("No FastAPI/Flask-style route decorators were found.\n")
    api += ["## Modules", ""]
    for m in info["modules"]:
        api.append(f"### `{m['path']}`")
        if m["doc"]:
            api += ["", m["doc"].splitlines()[0]]
        for c in m["classes"]:
            api.append(f"- class `{c['name']}`" + (f": {c['doc'].splitlines()[0]}" if c["doc"] else "") +
                       (f" (methods: {', '.join(c['methods'][:8])})" if c["methods"] else ""))
        for f in m["functions"]:
            api.append(f"- `{f['name']}({', '.join(f['args'])})`" + (f": {f['doc'].splitlines()[0]}" if f["doc"] else ""))
        api.append("")

    top = Counter(Path(m["path"]).parts[0] if len(Path(m["path"]).parts) > 1 else "(root)" for m in info["modules"])
    arch = [f"# Architecture summary: {name}", "", "## Where the Python code lives", ""]
    arch += [f"- `{k}`: {v} module(s)" for k, v in top.most_common()] or ["- No Python modules found."]
    arch += ["", "## Entry points", ""]
    entry_names = {"main.py", "app.py", "manage.py", "wsgi.py", "asgi.py", "__main__.py"}
    entries = [m["path"] for m in info["modules"] if Path(m["path"]).name in entry_names]
    arch += [f"- `{e}`" for e in entries] or ["- None of the usual entry-point filenames were found."]
    arch.append("")

    report = [f"# Review report: {name}", "", f"**{len(findings)} findings** — {sev.get('high', 0)} high, "
              f"{sev.get('medium', 0)} medium, {sev.get('low', 0)} low.", ""]
    if findings:
        report += ["| Severity | Tool | Rule | Location | Message |", "|---|---|---|---|---|"]
        for f in findings[:200]:
            msg = f["message"].replace("|", "\\|")
            report.append(f"| {f['severity']} | {f['tool']} | {f['rule']} | `{f['file']}:{f['line']}` | {msg} |")
        if len(findings) > 200:
            report.append(f"\n…and {len(findings) - 200} more.")
    else:
        report.append("No issues found by ruff, bandit or the secrets scan.")
    report.append("")

    docs = {"README.md": "\n".join(readme), "API_REFERENCE.md": "\n".join(api),
            "ARCHITECTURE.md": "\n".join(arch), "REVIEW_REPORT.md": "\n".join(report)}
    return docs, stats
