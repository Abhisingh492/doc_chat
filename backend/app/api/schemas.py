"""Request/response models. Mirrors docs/api-contract.md."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FileType = Literal["pdf", "docx", "xlsx", "png", "jpg"]

EXTENSION_TO_TYPE: dict[str, FileType] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".png": "png",
    ".jpg": "jpg",
    ".jpeg": "jpg",
}

MIME_BY_TYPE: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "png": "image/png",
    "jpg": "image/jpeg",
}


class HealthResponse(BaseModel):
    status: str
    version: str
    services: dict[str, bool]


class PublicConfig(BaseModel):
    max_file_mb: float
    max_ocr_pages: int
    data_ttl_hours: int
    accepted_extensions: list[str]
    accepted_mime_types: list[str]
    rerank_enabled: bool


class RegisterDocumentRequest(BaseModel):
    blob_url: str = Field(max_length=2048)
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=0)
    content_type: str | None = Field(default=None, max_length=200)


class RegisterDocumentResponse(BaseModel):
    document_id: str
    session_token: str
    filename: str
    file_type: FileType
    status: Literal["uploaded"]
    expires_at: str


class IngestRequest(BaseModel):
    cursor: str | None = Field(default=None, max_length=4096)


class DocumentStatus(BaseModel):
    document_id: str
    filename: str
    file_type: FileType
    status: Literal["processing", "ready"]
    chunk_count: int
    indexed_count: int
    expires_at: str


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=200_000)  # truncated to MAX_HISTORY_TURN_CHARS in the route


class ChatRequest(BaseModel):
    message_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(min_length=1, max_length=50_000)  # MAX_QUESTION_CHARS is enforced in the route
    history: list[ChatTurn] = Field(default_factory=list, max_length=200)  # last MAX_HISTORY_MESSAGES used


class FeedbackRequest(BaseModel):
    message_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    value: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=500)


class FeedbackResponse(BaseModel):
    ok: bool
    recorded: bool


class CleanupResponse(BaseModel):
    deleted_namespaces: int
    deleted_blobs: int
