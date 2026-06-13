import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from fastapi import HTTPException, UploadFile, status


DATA_ROOT = Path("var")
NOTES_ROOT = DATA_ROOT / "notes"
STORAGE_ROOT = DATA_ROOT / "storage"
MAX_UPLOAD_SIZE = 5 * 1024 * 1024


@dataclass(frozen=True)
class ManagedFile:
    name: str
    path: str
    folder: str
    size: int
    updated_at: float


def ensure_content_roots() -> None:
    NOTES_ROOT.mkdir(parents=True, exist_ok=True)
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)


def _clean_folder(folder: str | None) -> str:
    raw = (folder or "").strip().replace("\\", "/")
    if not raw:
        return ""
    path = PurePosixPath(raw)
    parts = [part for part in path.parts if part not in ("", ".")]
    if any(part == ".." for part in parts) or path.is_absolute():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid folder.")
    return "/".join(parts)


def _safe_name(name: str, default: str = "untitled") -> str:
    stem = Path(name.strip()).stem or default
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", stem).strip(" .-")
    return cleaned or default


def _resolve_inside(root: Path, relative_path: str) -> Path:
    clean = relative_path.strip().replace("\\", "/")
    path = PurePosixPath(clean)
    if path.is_absolute() or any(part == ".." for part in path.parts):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path.")
    target = (root / Path(*path.parts)).resolve()
    root_resolved = root.resolve()
    if not target.is_relative_to(root_resolved):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path.")
    return target


def note_path(folder: str, title: str) -> Path:
    ensure_content_roots()
    clean_folder = _clean_folder(folder)
    filename = _safe_name(title) + ".md"
    relative = f"{clean_folder}/{filename}" if clean_folder else filename
    return _resolve_inside(NOTES_ROOT, relative)


def existing_note_path(path: str) -> Path:
    ensure_content_roots()
    target = _resolve_inside(NOTES_ROOT, path)
    if target.suffix.lower() != ".md":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only Markdown notes are supported.")
    if not target.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found.")
    return target


def list_notes() -> list[ManagedFile]:
    ensure_content_roots()
    notes = []
    for path in NOTES_ROOT.rglob("*.md"):
        if not path.is_file():
            continue
        stat = path.stat()
        relative = path.relative_to(NOTES_ROOT).as_posix()
        notes.append(
            ManagedFile(
                name=path.name,
                path=relative,
                folder=path.parent.relative_to(NOTES_ROOT).as_posix() if path.parent != NOTES_ROOT else "",
                size=stat.st_size,
                updated_at=stat.st_mtime,
            )
        )
    return sorted(notes, key=lambda item: (item.folder, item.name.lower()))


def save_note(folder: str, title: str, content: str) -> Path:
    target = note_path(folder, title)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def update_note(path: str, content: str) -> Path:
    target = existing_note_path(path)
    target.write_text(content, encoding="utf-8")
    return target


async def upload_note(folder: str, file: UploadFile) -> Path:
    if not file.filename or not file.filename.lower().endswith(".md"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only .md files can be uploaded.")
    target = note_path(folder, file.filename)
    content = await file.read(MAX_UPLOAD_SIZE + 1)
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File is too large.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def storage_path(folder: str, filename: str) -> Path:
    ensure_content_roots()
    clean_folder = _clean_folder(folder)
    clean_name = _safe_name(filename, "file") + Path(filename).suffix.lower()
    relative = f"{clean_folder}/{clean_name}" if clean_folder else clean_name
    return _resolve_inside(STORAGE_ROOT, relative)


def existing_storage_path(path: str) -> Path:
    ensure_content_roots()
    target = _resolve_inside(STORAGE_ROOT, path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")
    return target


def list_storage_files() -> list[ManagedFile]:
    ensure_content_roots()
    files = []
    for path in STORAGE_ROOT.rglob("*"):
        if not path.is_file():
            continue
        stat = path.stat()
        relative = path.relative_to(STORAGE_ROOT).as_posix()
        files.append(
            ManagedFile(
                name=path.name,
                path=relative,
                folder=path.parent.relative_to(STORAGE_ROOT).as_posix() if path.parent != STORAGE_ROOT else "",
                size=stat.st_size,
                updated_at=stat.st_mtime,
            )
        )
    return sorted(files, key=lambda item: (item.folder, item.name.lower()))


async def upload_storage_file(folder: str, file: UploadFile) -> Path:
    if not file.filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing filename.")
    target = storage_path(folder, file.filename)
    content = await file.read(MAX_UPLOAD_SIZE + 1)
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File is too large.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target
