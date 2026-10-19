"""Input-hardening helpers: safe zip extraction and GitHub URL validation."""
import re
import zipfile
from pathlib import Path, PurePosixPath

from .config import settings


class UnsafeInput(ValueError):
    """Raised for inputs we refuse to process. Never retried."""


_GITHUB_RE = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


def validate_github_url(url: str) -> str:
    m = _GITHUB_RE.match(url.strip())
    if not m:
        raise UnsafeInput("Use a public repository URL like https://github.com/owner/repo")
    return f"https://github.com/{m.group(1)}/{m.group(2)}"


def safe_extract_zip(zip_path: Path, dest: Path) -> int:
    """Extract a zip while blocking zip-slip, symlinks, zip bombs and huge file counts."""
    dest = dest.resolve()
    max_bytes = settings.max_unzipped_mb * 1024 * 1024
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise UnsafeInput("The file is not a valid ZIP archive") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > settings.max_files:
            raise UnsafeInput(f"Archive has more than {settings.max_files} files")
        if sum(i.file_size for i in infos) > max_bytes:
            raise UnsafeInput(f"Archive expands to more than {settings.max_unzipped_mb} MB")
        count = 0
        for info in infos:
            name = PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts:
                raise UnsafeInput(f"Unsafe path in archive: {info.filename}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                continue  # skip symlinks
            target = (dest / info.filename).resolve()
            if dest not in target.parents and target != dest:
                raise UnsafeInput(f"Unsafe path in archive: {info.filename}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                written = 0
                while chunk := src.read(65536):
                    written += len(chunk)
                    if written > max_bytes:
                        raise UnsafeInput("Archive entry is too large")
                    out.write(chunk)
            count += 1
    return count
