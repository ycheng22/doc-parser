"""Saved canonical documents, so a retry or a new question skips the read. Locally they live in the home folder; on
Cloud Run, whose disk does not last, in a Cloud Storage bucket with the local folder as a cache in front of it. A
bucket that fails never fails a run: the local copy is used and the error is logged by its type name only."""

import uuid
from functools import lru_cache
from pathlib import Path

from docparser.service.logs import log
from docparser.service.settings import Settings


def document_name(sha: str, ocr: bool) -> str:
    """Keyed by the engine code too, so a parser or OCR fix reads the file again rather than reusing the old parse."""
    from docparser.confidence.rates import code_hash

    return f"{sha}.{code_hash()}{_suffix(ocr)}"


def _suffix(ocr: bool) -> str:
    return f".{'ocr' if ocr else 'no-ocr'}.json"


class FileDocuments:
    def __init__(self, folder: Path):
        self.folder = folder

    def read(self, name: str) -> str | None:
        path = self.folder / name
        return path.read_text(encoding="utf-8") if path.exists() else None

    def write(self, name: str, text: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = self.folder / f"{name}.{uuid.uuid4().hex[:8]}.partial"
        partial.write_text(text, encoding="utf-8")
        partial.replace(self.folder / name)

    def newest(self, sha: str, ocr: bool) -> str | None:
        """The newest saved copy under any engine code (a run made before a code change)."""
        found = sorted(self.folder.glob(f"{sha}.*{_suffix(ocr)}"), key=lambda p: p.stat().st_mtime)
        return found[-1].read_text(encoding="utf-8") if found else None


class BucketDocuments:
    def __init__(self, bucket: str, cache: Path):
        self.name = bucket
        self.cache = FileDocuments(cache)
        self._bucket = None
        self._broken = False  # the client could not be made (no credentials): use the cache only from then on

    def _get_bucket(self):
        if self._bucket is None and not self._broken:
            try:
                from google.cloud import storage

                self._bucket = storage.Client().bucket(self.name)
            except Exception as error:
                self._broken = True
                log.warning("document bucket unavailable", extra={"code": type(error).__name__})
        return self._bucket

    def read(self, name: str) -> str | None:
        text = self.cache.read(name)
        if text is not None or (bucket := self._get_bucket()) is None:
            return text
        try:
            text = bucket.blob(name).download_as_text()
        except Exception as error:
            if type(error).__name__ != "NotFound":
                log.warning("document bucket read failed", extra={"code": type(error).__name__})
            return None
        self.cache.write(name, text)
        return text

    def write(self, name: str, text: str) -> None:
        self.cache.write(name, text)
        if (bucket := self._get_bucket()) is None:
            return
        try:
            bucket.blob(name).upload_from_string(text, content_type="application/json")
        except Exception as error:
            log.warning("document bucket write failed", extra={"code": type(error).__name__})

    def newest(self, sha: str, ocr: bool) -> str | None:
        if (bucket := self._get_bucket()) is None:
            return self.cache.newest(sha, ocr)
        try:
            blobs = [b for b in bucket.list_blobs(prefix=f"{sha}.") if b.name.endswith(_suffix(ocr))]
        except Exception as error:
            log.warning("document bucket list failed", extra={"code": type(error).__name__})
            return self.cache.newest(sha, ocr)
        if not blobs:
            return self.cache.newest(sha, ocr)
        return self.read(max(blobs, key=lambda b: b.updated).name)


@lru_cache
def _store(bucket: str | None, folder: Path) -> FileDocuments | BucketDocuments:
    return BucketDocuments(bucket, folder) if bucket else FileDocuments(folder)


def make_documents(s: Settings) -> FileDocuments | BucketDocuments:
    return _store(s.documents_bucket, s.home / "documents")
