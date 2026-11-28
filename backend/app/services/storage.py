import io
from pathlib import Path
from typing import Protocol

from app.core.config import settings


class StorageBackend(Protocol):
    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str: ...
    def get_bytes(self, object_key: str) -> bytes: ...


class MinioStorageBackend:
    def __init__(self) -> None:
        from minio import Minio

        self.client = Minio(
            settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_SECURE,
        )
        self.bucket = settings.MINIO_BUCKET

    def _ensure_bucket(self) -> None:
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str:
        self._ensure_bucket()
        self.client.put_object(
            self.bucket,
            object_key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        return object_key

    def get_bytes(self, object_key: str) -> bytes:
        resp = self.client.get_object(self.bucket, object_key)
        try:
            return resp.read()
        finally:
            resp.close()
            resp.release_conn()


class LocalStorageBackend:
    def __init__(self, base_dir: str | None = None) -> None:
        self.base_dir = Path(base_dir or settings.LOCAL_STORAGE_DIR).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, object_key: str) -> Path:
        safe = object_key.lstrip("/").replace("..", "")
        target = (self.base_dir / safe).resolve()
        if not str(target).startswith(str(self.base_dir)):
            raise ValueError("Invalid object key path.")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> str:
        self._resolve(object_key).write_bytes(data)
        return object_key

    def get_bytes(self, object_key: str) -> bytes:
        return self._resolve(object_key).read_bytes()


_storage_instance: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage_instance
    if settings.STORAGE_BACKEND == "local":
        return LocalStorageBackend()
    if _storage_instance is None:
        _storage_instance = MinioStorageBackend()
    return _storage_instance
