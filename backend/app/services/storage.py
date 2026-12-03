"""MinIO / S3 object storage."""

import io
from functools import lru_cache

from app.config import settings


@lru_cache
def client():
    from minio import Minio

    c = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )
    for bucket in (settings.minio_bucket, settings.minio_quarantine_bucket):
        if not c.bucket_exists(bucket):
            c.make_bucket(bucket)
    return c


def put_object(key: str, data: bytes, content_type: str, bucket: str | None = None) -> None:
    client().put_object(bucket or settings.minio_bucket, key, io.BytesIO(data), len(data), content_type=content_type)


def get_object(key: str, bucket: str | None = None) -> bytes:
    resp = client().get_object(bucket or settings.minio_bucket, key)
    try:
        return resp.read()
    finally:
        resp.close()
        resp.release_conn()


def delete_object(key: str, bucket: str | None = None) -> None:
    client().remove_object(bucket or settings.minio_bucket, key)


def quarantine(key: str) -> None:
    from minio.commonconfig import CopySource

    client().copy_object(settings.minio_quarantine_bucket, key, CopySource(settings.minio_bucket, key))
    delete_object(key)
