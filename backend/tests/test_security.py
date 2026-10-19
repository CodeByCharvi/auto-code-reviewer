import zipfile
from pathlib import Path

import pytest

from app.security import UnsafeInput, safe_extract_zip, validate_github_url


def test_github_url_accepts_public_repo():
    assert validate_github_url("https://github.com/psf/requests.git") == "https://github.com/psf/requests"


@pytest.mark.parametrize("bad", [
    "http://github.com/a/b", "https://evil.com/a/b", "https://github.com/a/b; rm -rf /",
    "file:///etc/passwd", "https://github.com/a",
])
def test_github_url_rejects_bad_input(bad):
    with pytest.raises(UnsafeInput):
        validate_github_url(bad)


def test_zip_slip_blocked(tmp_path: Path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../escape.txt", "x")
    with pytest.raises(UnsafeInput):
        safe_extract_zip(z, tmp_path / "out")
    assert not (tmp_path / "escape.txt").exists()


def test_not_a_zip(tmp_path: Path):
    f = tmp_path / "x.zip"
    f.write_bytes(b"not a zip")
    with pytest.raises(UnsafeInput):
        safe_extract_zip(f, tmp_path / "out")
