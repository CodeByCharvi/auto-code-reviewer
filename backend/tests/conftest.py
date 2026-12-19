import io
import os
import tempfile
import zipfile

_tmp = tempfile.mkdtemp(prefix="acr-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["UPLOAD_DIR"] = f"{_tmp}/uploads"
os.environ["INLINE_JOBS"] = "1"
os.environ["RETRY_BACKOFF_SECONDS"] = "0"
os.environ["MAX_REVIEWS_PER_VISITOR"] = "1000"
os.environ["ANTHROPIC_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app, headers={"x-visitor-id": "test-visitor-0001"}) as c:
        yield c


def make_zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            zf.writestr(info, content)
    return buf.getvalue()


SAMPLE = {
    "demo/main.py": (
        '"""Demo app."""\nimport os\nimport subprocess\nfrom fastapi import FastAPI\n\napp = FastAPI()\n'
        'PASSWORD = "hunter2hunter2"\n\n@app.get("/ping")\ndef ping():\n    """Health check."""\n'
        '    subprocess.call("ls", shell=True)\n    return {"ok": True}\n'
    ),
    "demo/requirements.txt": "fastapi\n",
}
