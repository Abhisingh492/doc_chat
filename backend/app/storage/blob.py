"""Vercel Blob access (private store) behind a small interface that tests can fake."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlparse

from app.config import get_settings
from app.errors import InvalidUpload, NotFound, UpstreamError

log = logging.getLogger("docchat.blob")

UPLOAD_PREFIX = "uploads/"
STRUCTURED_PREFIX = "structured/"


@dataclass
class BlobInfo:
    url: str
    pathname: str
    size: int
    uploaded_at: dt.datetime
    content_type: str | None = None


class BlobStore(Protocol):
    async def head(self, url: str) -> BlobInfo: ...
    async def get_bytes(self, url: str) -> bytes: ...
    async def put_json(self, pathname: str, data: Any) -> str: ...
    async def get_json(self, url: str) -> Any: ...
    async def delete(self, urls: list[str]) -> None: ...
    async def list(self, prefix: str) -> list[BlobInfo]: ...


def validate_blob_url(url: str) -> str:
    """Accept only blobs from this app's store, under uploads/. Returns the pathname."""
    s = get_settings()
    parsed = urlparse(url)
    store = s.resolved_blob_store_id
    host = (parsed.hostname or "").lower()
    allowed = {f"{store}.{access}.blob.vercel-storage.com" for access in ("private", "public")} if store else set()
    if parsed.scheme != "https" or not host or host not in allowed:
        raise InvalidUpload("The upload URL does not belong to this app's storage.")
    pathname = parsed.path.lstrip("/")
    if not pathname.startswith(UPLOAD_PREFIX) or ".." in pathname:
        raise InvalidUpload("The upload URL has an unexpected path.")
    return pathname


class VercelBlobStore:
    def __init__(self) -> None:
        s = get_settings()
        if s.blob_read_write_token and not os.environ.get("BLOB_READ_WRITE_TOKEN"):
            # The SDK reads credentials from the environment.
            os.environ["BLOB_READ_WRITE_TOKEN"] = s.blob_read_write_token
        self.access = s.blob_access

    async def head(self, url: str) -> BlobInfo:
        from vercel import blob

        try:
            r = await blob.head_blob(url)
        except blob.BlobNotFoundError:
            raise NotFound("The uploaded file no longer exists.") from None
        except blob.BlobError as exc:
            raise UpstreamError("File storage is unavailable right now.") from exc
        return BlobInfo(url=r.url, pathname=r.pathname, size=r.size, uploaded_at=r.uploaded_at, content_type=r.content_type)

    async def get_bytes(self, url: str) -> bytes:
        from vercel import blob

        try:
            r = await blob.get_blob(url, access=self.access)
        except blob.BlobNotFoundError:
            raise NotFound("The uploaded file no longer exists.") from None
        except blob.BlobError as exc:
            raise UpstreamError("File storage is unavailable right now.") from exc
        return r.body

    async def put_json(self, pathname: str, data: Any) -> str:
        from vercel import blob

        body = json.dumps(data, separators=(",", ":"), default=str).encode()
        try:
            r = await blob.put_blob(
                pathname, body, access=self.access, content_type="application/json",
                add_random_suffix=True,
            )
        except blob.BlobError as exc:
            raise UpstreamError("File storage is unavailable right now.") from exc
        return r.url

    async def get_json(self, url: str) -> Any:
        return json.loads(await self.get_bytes(url))

    async def delete(self, urls: list[str]) -> None:
        from vercel import blob

        if not urls:
            return
        try:
            await blob.delete_blob(urls)
        except blob.BlobError as exc:
            log.warning("Blob delete failed: %s", exc)

    async def list(self, prefix: str) -> list[BlobInfo]:
        from vercel import blob

        out: list[BlobInfo] = []
        try:
            async for item in blob.query_blobs(prefix=prefix, page_size=1000):
                out.append(BlobInfo(url=item.url, pathname=item.pathname, size=item.size, uploaded_at=item.uploaded_at))
        except blob.BlobError as exc:
            log.warning("Blob list failed: %s", exc)
        return out


_store: BlobStore | None = None


def get_blob_store() -> BlobStore:
    global _store
    if _store is None:
        _store = VercelBlobStore()
    return _store


def set_blob_store(store: BlobStore | None) -> None:
    """Test hook."""
    global _store
    _store = store
