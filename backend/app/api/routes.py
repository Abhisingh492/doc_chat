"""HTTP routes. See docs/api-contract.md."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re
import time
from typing import AsyncIterator

from fastapi import APIRouter, Header, Response
from fastapi.responses import StreamingResponse

from app import __version__
from app.api.schemas import (
    EXTENSION_TO_TYPE,
    MIME_BY_TYPE,
    ChatRequest,
    CleanupResponse,
    DocumentStatus,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    IngestRequest,
    PublicConfig,
    RegisterDocumentRequest,
    RegisterDocumentResponse,
)
from app.api.sse import SSE_HEADERS, sse, with_heartbeat
from app.config import get_settings
from app.errors import (
    AppError,
    EmptyFile,
    FileTooLarge,
    InvalidSession,
    InvalidUpload,
    NotReady,
    UnsupportedFileType,
    ValidationFailed,
)
from app.ingestion.pipeline import run_ingest
from app.observability.tracing import RequestTrace, create_score, flush, make_trace_id
from app.retrieval.pinecone_store import get_vector_store
from app.security.session import Session, bearer, namespace_for, new_ids, parse_session
from app.storage.blob import get_blob_store, validate_blob_url
from app.storage.cleanup import cleanup_expired

log = logging.getLogger("docchat.api")
router = APIRouter()


def _iso(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _safe_filename(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[\x00-\x1f<>\"`]", "", name).strip()
    return name[:200] or "document"


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    s = get_settings()
    return HealthResponse(
        status="ok",
        version=__version__,
        services={
            "groq": bool(s.groq_api_key),
            "pinecone": bool(s.pinecone_api_key),
            "blob": bool(s.blob_read_write_token),
            "langfuse": s.langfuse_enabled,
        },
    )


@router.get("/config", response_model=PublicConfig)
async def public_config() -> PublicConfig:
    s = get_settings()
    return PublicConfig(
        max_file_mb=s.max_file_mb,
        max_ocr_pages=s.max_ocr_pages,
        data_ttl_hours=s.data_ttl_hours,
        accepted_extensions=sorted(EXTENSION_TO_TYPE),
        accepted_mime_types=sorted(set(MIME_BY_TYPE.values())),
        rerank_enabled=s.rerank_enabled,
    )


# --- Documents -----------------------------------------------------------------
@router.post("/documents", status_code=201, response_model=RegisterDocumentResponse)
async def register_document(req: RegisterDocumentRequest) -> RegisterDocumentResponse:
    s = get_settings()
    validate_blob_url(req.blob_url)
    filename = _safe_filename(req.filename)
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    file_type = EXTENSION_TO_TYPE.get(ext)
    if file_type is None:
        raise UnsupportedFileType("Unsupported file type. Upload a PDF, DOCX, XLSX, PNG or JPG file.")

    blob = get_blob_store()
    info = await blob.head(req.blob_url)
    if info.size > s.max_file_bytes:
        await blob.delete([req.blob_url])
        raise FileTooLarge(f"Files can be at most {s.max_file_mb:g} MB.")
    if info.size == 0:
        await blob.delete([req.blob_url])
        raise EmptyFile("The file is empty.")
    uploaded = info.uploaded_at if info.uploaded_at.tzinfo else info.uploaded_at.replace(tzinfo=dt.timezone.utc)
    age = (dt.datetime.now(dt.timezone.utc) - uploaded).total_seconds()
    if age > s.upload_claim_window_s:
        raise InvalidUpload("This upload is too old to start a chat. Please upload the file again.")

    # Keep the namespace count in check between daily cron runs.
    try:
        await asyncio.wait_for(cleanup_expired(include_blobs=False), timeout=s.cleanup_on_register_timeout_s)
    except Exception as exc:
        log.warning("Opportunistic cleanup skipped: %s", exc)

    sid, doc_id = new_ids()
    now = int(time.time())
    session = Session(
        sid=sid,
        doc_id=doc_id,
        namespace=namespace_for(doc_id, now),
        file_type=file_type,
        filename=filename,
        blob_url=info.url,
        created_at=now,
        expires_at=now + s.data_ttl_hours * 3600,
    )
    return RegisterDocumentResponse(
        document_id=doc_id,
        session_token=session.to_token(),
        filename=filename,
        file_type=file_type,
        status="uploaded",
        expires_at=_iso(session.expires_at),
    )


@router.post("/documents/{document_id}/ingest")
async def ingest_document(
    document_id: str, req: IngestRequest, authorization: str | None = Header(default=None)
) -> StreamingResponse:
    session = parse_session(bearer(authorization), document_id=document_id)

    async def events() -> AsyncIterator[str]:
        trace = RequestTrace(
            "ingest",
            session_id=session.sid,
            tags=["ingest", session.file_type],
            input={"filename": session.filename, "file_type": session.file_type, "resumed": bool(req.cursor)},
            metadata={"document_id": session.doc_id, "namespace": session.namespace},
        )
        last: dict = {}
        try:
            async for name, data in run_ingest(session, req.cursor, trace.root):
                if name in ("ready", "continue"):
                    last = {"event": name, **{k: v for k, v in data.items() if k != "session_token" and k != "cursor"}}
                yield sse(name, data)
            trace.finish(output=last)
        except AppError as exc:
            yield sse("error", exc.to_dict()["error"])
            trace.finish(error=f"{exc.code}: {exc.message}")
        except Exception as exc:  # noqa: BLE001
            log.exception("Ingestion crashed")
            yield sse("error", {"code": "internal_error", "message": "Processing failed unexpectedly.", "retry_after_s": None})
            trace.finish(error=f"{type(exc).__name__}: {exc}")
        finally:
            trace.finish(error="stream closed before completion (client disconnected)")
            await flush()

    return StreamingResponse(
        with_heartbeat(events(), get_settings().sse_heartbeat_s), media_type="text/event-stream", headers=SSE_HEADERS
    )


@router.get("/documents/{document_id}", response_model=DocumentStatus)
async def document_status(document_id: str, authorization: str | None = Header(default=None)) -> DocumentStatus:
    session = parse_session(bearer(authorization), document_id=document_id)
    indexed = await get_vector_store().count(session.namespace)
    return DocumentStatus(
        document_id=session.doc_id,
        filename=session.filename,
        file_type=session.file_type,  # type: ignore[arg-type]
        status="ready" if session.ready else "processing",
        chunk_count=session.chunk_count,
        indexed_count=indexed,
        expires_at=_iso(session.expires_at),
    )


@router.get("/documents/{document_id}/file")
async def document_file(document_id: str, authorization: str | None = Header(default=None)) -> Response:
    session = parse_session(bearer(authorization), document_id=document_id)
    data = await get_blob_store().get_bytes(session.blob_url)
    return Response(
        content=data,
        media_type=MIME_BY_TYPE.get(session.file_type, "application/octet-stream"),
        headers={
            "Content-Disposition": f'inline; filename="{session.filename}"',
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documents/{document_id}")
async def delete_document(document_id: str, authorization: str | None = Header(default=None)) -> dict:
    session = parse_session(bearer(authorization), document_id=document_id)
    await get_vector_store().delete_namespace(session.namespace)
    await get_blob_store().delete([u for u in (session.blob_url, session.structured_url) if u])
    return {"deleted": True}


# --- Cron ------------------------------------------------------------------------
@router.get("/cron/cleanup", response_model=CleanupResponse)
async def cron_cleanup(authorization: str | None = Header(default=None)) -> CleanupResponse:
    s = get_settings()
    if not s.cron_secret or authorization != f"Bearer {s.cron_secret}":
        raise InvalidSession("Not authorised.")
    ns, blobs = await cleanup_expired()
    return CleanupResponse(deleted_namespaces=ns, deleted_blobs=blobs)


# --- Chat ------------------------------------------------------------------------
@router.post("/chat")
async def chat(req: ChatRequest, authorization: str | None = Header(default=None)) -> StreamingResponse:
    from app.agent.graph import run_agent

    s = get_settings()
    if len(req.message) > s.max_question_chars:
        raise ValidationFailed(f"Questions can be at most {s.max_question_chars} characters.")
    session = parse_session(bearer(authorization))
    if not session.ready:
        raise NotReady("The document is still being processed.")
    trace_id = make_trace_id(f"{session.sid}:{req.message_id}")
    # Only the most recent turns are used, each truncated (the client keeps the full history).
    history = [
        {"role": t.role, "content": t.content[: s.max_history_turn_chars]}
        for t in req.history[-s.max_history_messages :]
    ]

    async def events() -> AsyncIterator[str]:
        trace = RequestTrace(
            "chat",
            trace_id=trace_id,
            session_id=session.sid,
            tags=["chat", session.file_type],
            input={"question": req.message, "history_turns": len(history)},
            metadata={"document_id": session.doc_id, "message_id": req.message_id, "filename": session.filename},
        )
        try:
            async for name, data in run_agent(session, req.message, history, trace.root):
                if name == "done":
                    payload = {
                        "message_id": req.message_id,
                        "trace_id": trace_id,
                        "answer": data["answer"],
                        "refused": data["refused"],
                        "refusal_reason": data["refusal_reason"],
                        "route": data["route"],
                        "cited": data["cited"],
                        "usage": {k: data["usage"][k] for k in ("input_tokens", "output_tokens", "cost_usd")},
                        "latency_ms": data["latency_ms"],
                    }
                    trace.finish(
                        output={"answer": data["answer"], "refused": data["refused"], "cited": data["cited"]},
                        metadata={
                            "route": data["route"],
                            "refusal_reason": data["refusal_reason"],
                            "usage": data["usage"],
                            "latency_ms": data["latency_ms"],
                            "retrieval": data["retrieval"],
                        },
                    )
                    yield sse("done", payload)
                else:
                    yield sse(name, data)
        except AppError as exc:
            yield sse("error", exc.to_dict()["error"])
            trace.finish(error=f"{exc.code}: {exc.message}")
        except Exception as exc:  # noqa: BLE001
            log.exception("Chat crashed")
            yield sse("error", {"code": "internal_error", "message": "Something went wrong while answering.", "retry_after_s": None})
            trace.finish(error=f"{type(exc).__name__}: {exc}")
        finally:
            trace.finish(error="stream closed before completion (client disconnected)")
            await flush()

    return StreamingResponse(
        with_heartbeat(events(), get_settings().sse_heartbeat_s), media_type="text/event-stream", headers=SSE_HEADERS
    )


@router.post("/feedback", response_model=FeedbackResponse)
async def feedback(req: FeedbackRequest, authorization: str | None = Header(default=None)) -> FeedbackResponse:
    session = parse_session(bearer(authorization))
    # The trace id is derived from this session, so a session can only score its own answers.
    trace_id = make_trace_id(f"{session.sid}:{req.message_id}")
    recorded = create_score(
        name="user_feedback",
        value=1 if req.value == "up" else 0,
        data_type="BOOLEAN",
        trace_id=trace_id,
        comment=req.comment,
        score_id=f"fb-{trace_id}",  # idempotent: a changed vote overwrites
    )
    if recorded:
        await flush()
    return FeedbackResponse(ok=True, recorded=recorded)
