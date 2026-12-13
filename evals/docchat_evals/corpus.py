"""Index the sample documents into dedicated eval namespaces, once.

Eval namespaces are named `eval-<sha12>` from the file's content hash. The
cleanup job only deletes `d-…` namespaces, so these stay until a document
changes. A namespace that already holds the expected number of chunks is
reused, so no OCR tokens are spent. Files are read from disk (a local Blob
stand-in), so evals don't need Vercel Blob.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docchat_evals.cache import file_sha
from docchat_evals.config import FILES_DIR, eval_settings

log = logging.getLogger("evals.corpus")


class LocalBlobStore:
    """Serves eval files from disk; structured copies go to the eval cache."""

    def __init__(self, cache_dir: Path) -> None:
        self.dir = cache_dir / "blob"
        self.dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _path(url: str) -> Path:
        assert url.startswith("local://"), url
        return Path(url[len("local://"):])

    async def head(self, url: str):
        raise NotImplementedError

    async def get_bytes(self, url: str) -> bytes:
        return self._path(url).read_bytes()

    async def put_json(self, pathname: str, data: Any) -> str:
        path = self.dir / (pathname.replace("/", "_") + ".json")
        path.write_text(json.dumps(data))
        return f"local://{path}"

    async def get_json(self, url: str) -> Any:
        return json.loads(self._path(url).read_text())

    async def delete(self, urls: list[str]) -> None:
        return None

    async def list(self, prefix: str) -> list:
        return []


@dataclass
class EvalDoc:
    key: str
    path: Path
    file_type: str
    sha: str
    namespace: str
    session: Any = None
    indexed_at: str = "unknown"  # part of eval cache keys: re-indexing invalidates cached results


def load_docs(dataset: dict) -> dict[str, EvalDoc]:
    prefix = eval_settings().eval_namespace_prefix
    docs = {}
    for key, meta in dataset["documents"].items():
        path = FILES_DIR / meta["file"]
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing. Run: python evals/sample_docs/generate.py")
        sha = file_sha(path)
        docs[key] = EvalDoc(key=key, path=path, file_type=meta["type"], sha=sha, namespace=f"{prefix}-{sha[:12]}")
    return docs


def _session(doc: EvalDoc, *, ready: bool, chunk_count: int = 0, structured_url: str = ""):
    from app.security.session import Session

    now = int(time.time())
    return Session(
        sid=f"eval-{doc.key}", doc_id=doc.sha[:12], namespace=doc.namespace, file_type=doc.file_type,
        filename=doc.path.name, blob_url=f"local://{doc.path}", created_at=now, expires_at=now + 10 * 365 * 86400,
        ready=ready, chunk_count=chunk_count, structured_url=structured_url,
    )


async def ensure_corpus(docs: dict[str, EvalDoc], *, reingest: bool = False) -> None:
    from app.ingestion.pipeline import run_ingest
    from app.observability.tracing import Obs
    from app.retrieval.pinecone_store import get_vector_store
    from app.storage.blob import set_blob_store

    settings = eval_settings()
    blob = LocalBlobStore(settings.cache_dir)
    set_blob_store(blob)
    store = get_vector_store()
    manifest_dir = settings.cache_dir / "ingest"
    manifest_dir.mkdir(parents=True, exist_ok=True)

    for doc in docs.values():
        manifest_path = manifest_dir / f"{doc.sha}.json"
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
        indexed = await store.count(doc.namespace)
        structured_url = ""
        if doc.file_type == "xlsx":
            structured_url = await _structured_copy(doc, blob)

        expected = (manifest or {}).get("chunk_count") or 0
        if not reingest and indexed > 0 and (expected == 0 or indexed >= expected):
            doc.session = _session(doc, ready=True, chunk_count=indexed, structured_url=structured_url)
            doc.indexed_at = (manifest or {}).get("indexed_at", "unknown")
            log.info("%-10s reuse %s (%d chunks)", doc.key, doc.namespace, indexed)
            continue

        if indexed:
            await store.delete_namespace(doc.namespace)
        log.info("%-10s ingesting %s into %s", doc.key, doc.path.name, doc.namespace)
        session = _session(doc, ready=False)
        cursor = None
        for _ in range(20):
            nxt, ready = None, None
            async for event, data in run_ingest(session, cursor, Obs(None)):
                if event == "continue":
                    nxt = data["cursor"]
                elif event == "ready":
                    ready = data
                elif event == "warning":
                    log.warning("%s: %s", doc.key, data["message"])
            if ready:
                doc.indexed_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                manifest_path.write_text(json.dumps({"chunk_count": ready["chunk_count"], "summary": ready["summary"],
                                                     "indexed_at": doc.indexed_at}))
                doc.session = _session(doc, ready=True, chunk_count=ready["chunk_count"],
                                       structured_url=structured_url or session.structured_url)
                log.info("%-10s indexed %d chunks %s", doc.key, ready["chunk_count"], ready["summary"])
                break
            cursor = nxt
        else:
            raise RuntimeError(f"Ingestion of {doc.key} did not finish")


async def _structured_copy(doc: EvalDoc, blob: LocalBlobStore) -> str:
    """Rebuild the spreadsheet's structured copy locally (no model calls needed)."""
    from app.config import get_settings
    from app.ingestion.parsers.xlsx_parser import parse_xlsx

    parsed = parse_xlsx(doc.path.read_bytes(), max_cells=get_settings().max_sheet_cells)
    return await blob.put_json(f"structured-{doc.sha[:12]}", {"sheets": [s.to_json() for s in parsed.sheets]})
