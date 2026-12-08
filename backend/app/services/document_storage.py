"""SA-42: keep uploaded official files on disk, outside git.

Files are addressed by a storage key (a relative path such as ``12/v3.pdf``) that is
saved in ``source_document_file``. Only this module turns a key into a real path.
"""
import hashlib
import os
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from app.core.errors import AppError

ALLOWED_TYPES = {
    ".pdf": ("pdf", "application/pdf"),
    ".docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
}
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class StoredUpload:
    """A validated upload waiting in a temporary file until it is moved into place."""

    temp_path: Path
    original_name: str
    extension: str
    format: str
    mime_type: str
    size_bytes: int
    sha256: str


def _upload_error(reason: str, message: str, status_code: int = 422) -> AppError:
    return AppError("INVALID_DOCUMENT_FILE", message, status_code, [{"field": "file", "reason": reason}])


class LocalDocumentStorage:
    def __init__(self, root: Path, max_bytes: int):
        self.root = Path(root)
        self.max_bytes = max_bytes

    def receive(self, stream: BinaryIO, original_name: str | None) -> StoredUpload:
        """Copy an upload to a temporary file while checking its type, size and checksum."""
        name = PurePosixPath((original_name or "").replace("\\", "/")).name.strip()
        extension = PurePosixPath(name).suffix.lower()
        if not name or extension not in ALLOWED_TYPES:
            raise _upload_error("unsupported_type", "Only PDF and DOCX files are accepted.")
        self.root.mkdir(parents=True, exist_ok=True)
        digest, size = hashlib.sha256(), 0
        handle, temp_name = tempfile.mkstemp(dir=self.root, prefix=".upload-", suffix=extension)
        temp_path = Path(temp_name)
        try:
            with os.fdopen(handle, "wb") as out:
                while chunk := stream.read(_CHUNK):
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise _upload_error("too_large",
                                            f"The file exceeds {self.max_bytes // (1024 * 1024)} MB.", 413)
                    digest.update(chunk)
                    out.write(chunk)
            if size == 0:
                raise _upload_error("empty", "The file is empty.")
            self._check_content(temp_path, extension)
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise
        doc_format, mime_type = ALLOWED_TYPES[extension]
        return StoredUpload(temp_path, name[:255], extension, doc_format, mime_type, size, digest.hexdigest())

    @staticmethod
    def _check_content(path: Path, extension: str) -> None:
        with path.open("rb") as f:
            head = f.read(5)
        if extension == ".pdf" and head != b"%PDF-":
            raise _upload_error("content_mismatch", "The file is not a valid PDF.")
        if extension == ".docx":
            try:
                with zipfile.ZipFile(path) as archive:
                    if "word/document.xml" not in archive.namelist():
                        raise zipfile.BadZipFile
            except zipfile.BadZipFile:
                raise _upload_error("content_mismatch", "The file is not a valid DOCX document.") from None

    def store(self, upload: StoredUpload, document_id: int, version: int) -> str:
        """Move a received upload to its final place and return its storage key."""
        key = f"{document_id}/v{version}{upload.extension}"
        target = self.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(upload.temp_path, target)
        return key

    def discard(self, upload: StoredUpload) -> None:
        upload.temp_path.unlink(missing_ok=True)

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)

    def path(self, key: str) -> Path:
        root = self.root.resolve()
        target = (root / key).resolve()
        if root not in target.parents:
            raise AppError("DOCUMENT_FILE_NOT_FOUND", "The document file was not found.", 404)
        return target
