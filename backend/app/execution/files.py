"""Validation and materialisation of generated project files."""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from app.core.errors import ValidationError

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_.\-]+$")
_RESERVED_WINDOWS = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}
_FORBIDDEN_NAMES = {"pytest.ini", ".coveragerc", "sitecustomize.py", "usercustomize.py"}
INTERNAL_DIR = ".mase"


def normalize_path(raw: str) -> str:
    """Return a safe relative POSIX path or raise ``ValidationError``."""
    if not raw or not raw.strip():
        raise ValidationError("Empty file path.")
    path = raw.strip().replace("\\", "/")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise ValidationError(f"Absolute paths are not allowed: {raw!r}")
    path = posixpath.normpath(path)
    segments = path.split("/")
    if any(seg in ("", ".", "..") for seg in segments):
        raise ValidationError(f"Path escapes the project directory: {raw!r}")
    for seg in segments:
        if not _SAFE_SEGMENT.match(seg):
            raise ValidationError(f"Unsupported characters in path: {raw!r}")
        if seg.split(".")[0].lower() in _RESERVED_WINDOWS:
            raise ValidationError(f"Reserved file name: {raw!r}")
    if segments[0] == INTERNAL_DIR:
        raise ValidationError(f"{INTERNAL_DIR}/ is reserved for the sandbox.")
    if segments[-1] in _FORBIDDEN_NAMES:
        raise ValidationError(f"{segments[-1]} is managed by the sandbox.")
    if len(path) > 200:
        raise ValidationError("Path too long.")
    return path


def is_test_path(path: str) -> bool:
    return path == "tests" or path.startswith("tests/")


def check_limits(files: dict[str, str], *, max_files: int, max_file_bytes: int) -> None:
    if len(files) > max_files:
        raise ValidationError(f"Too many files ({len(files)} > {max_files}).")
    for path, content in files.items():
        if len(content.encode("utf-8")) > max_file_bytes:
            raise ValidationError(f"{path} exceeds {max_file_bytes} bytes.")


def write_project(root: Path, files: dict[str, str]) -> None:
    root = root.resolve()
    for rel, content in files.items():
        safe = normalize_path(rel)
        target = (root / safe).resolve()
        if root not in target.parents:
            raise ValidationError(f"Path escapes workspace: {rel!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")


def language_for(path: str) -> str:
    ext = posixpath.splitext(path)[1].lower()
    return {
        ".py": "python",
        ".md": "markdown",
        ".json": "json",
        ".toml": "ini",
        ".cfg": "ini",
        ".ini": "ini",
        ".txt": "plaintext",
        ".yml": "yaml",
        ".yaml": "yaml",
        ".html": "html",
        ".css": "css",
        ".js": "javascript",
        ".ts": "typescript",
        ".sql": "sql",
        ".sh": "shell",
    }.get(ext, "plaintext")
