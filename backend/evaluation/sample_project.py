"""A small project with deliberately planted flaws. Each planted line ends with `# PLANTED`.

The fake AWS key is assembled at runtime so no key-shaped string sits in this repository.
"""
from pathlib import Path

FAKE_AWS_KEY = "AKIA" + "IOSFODNN7EXAMPLE"  # the documented example key, not a real credential

FILES = {
    "README.md": "# Demo Shop API\nSample project with planted flaws.\n",
    "requirements.txt": "fastapi\nuvicorn\npyyaml\n",
    "app/__init__.py": "",
    "app/config.py": (
        '"""App settings."""\nimport os\n\nDB_PATH = os.getenv("DB_PATH", "shop.db")\n'
        'ADMIN_PASSWORD = "admin12345"  # PLANTED\n'
        f'AWS_ACCESS_KEY_ID = "{FAKE_AWS_KEY}"  # PLANTED\nDEBUG = True\n'
    ),
    "app/db.py": (
        '"""Tiny SQLite helpers."""\nimport sqlite3\n\nfrom .config import DB_PATH\n\n\n'
        'def get_conn():\n    """Open a connection."""\n    return sqlite3.connect(DB_PATH)\n\n\n'
        'def find_products(name):\n    """Search products by name."""\n    conn = get_conn()\n'
        '    query = "SELECT * FROM products WHERE name = \'%s\'" % name  # PLANTED\n'
        '    return conn.execute(query).fetchall()\n'
    ),
    "app/utils.py": (
        '"""Helper functions."""\nimport hashlib\nimport os  # PLANTED\nimport subprocess\nimport yaml\n\n\n'
        'def hash_password(password):\n    """Hash a password."""\n'
        '    return hashlib.md5(password.encode()).hexdigest()  # PLANTED\n\n\n'
        'def load_settings(text):\n    """Parse YAML settings."""\n    return yaml.load(text)  # PLANTED\n\n\n'
        'def run_report(name):\n    """Run an external command."""\n'
        '    subprocess.call("generate-report " + name, shell=True)  # PLANTED\n\n\n'
        'def undefined_total(items):\n    return sum(items) + bonus  # PLANTED\n'
    ),
    "app/main.py": (
        '"""Entry point."""\nfrom fastapi import FastAPI\n\nfrom .db import find_products\n\napp = FastAPI()\n\n\n'
        '@app.get("/health")\ndef health():\n    """Liveness probe."""\n    return {"status": "ok"}\n\n\n'
        '@app.get("/products")\ndef products(name: str):\n    """Search products."""\n    return {"items": find_products(name)}\n'
    ),
    # Decoy: an assert in a test file is normal and must not be reported.
    "tests/test_health.py": "def test_math():\n    assert 1 + 1 == 2\n",
}


def write_sample(dest: Path) -> Path:
    for rel, content in FILES.items():
        path = dest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return dest
