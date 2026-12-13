"""Delete uploaded data older than DATA_TTL_HOURS.

Runs from the daily Vercel Cron job (Hobby allows daily jobs only). It also
runs opportunistically when a document is registered, so expired namespaces
do not pile up against Pinecone's 100-namespace limit between cron runs.
"""

from __future__ import annotations

import datetime as dt
import logging
import time

from app.config import get_settings
from app.retrieval.pinecone_store import get_vector_store
from app.security.session import namespace_created_at
from app.storage.blob import STRUCTURED_PREFIX, UPLOAD_PREFIX, get_blob_store

log = logging.getLogger("docchat.cleanup")


async def cleanup_expired(*, include_blobs: bool = True, now: float | None = None) -> tuple[int, int]:
    s = get_settings()
    now = now or time.time()
    cutoff = now - s.data_ttl_hours * 3600
    store = get_vector_store()

    deleted_ns = 0
    for ns in await store.list_namespaces(prefix=f"{s.namespace_prefix}-"):
        created = namespace_created_at(ns)
        if created is not None and created < cutoff:
            try:
                await store.delete_namespace(ns)
                deleted_ns += 1
            except Exception as exc:
                log.warning("Could not delete namespace %s: %s", ns, exc)

    deleted_blobs = 0
    if include_blobs:
        blob = get_blob_store()
        cutoff_dt = dt.datetime.fromtimestamp(cutoff, tz=dt.timezone.utc)
        old: list[str] = []
        for prefix in (UPLOAD_PREFIX, STRUCTURED_PREFIX):
            for item in await blob.list(prefix):
                uploaded = item.uploaded_at
                if uploaded.tzinfo is None:
                    uploaded = uploaded.replace(tzinfo=dt.timezone.utc)
                if uploaded < cutoff_dt:
                    old.append(item.url)
        for i in range(0, len(old), 1000):
            await blob.delete(old[i : i + 1000])
        deleted_blobs = len(old)

    log.info("Cleanup removed %d namespaces and %d blobs", deleted_ns, deleted_blobs)
    return deleted_ns, deleted_blobs
