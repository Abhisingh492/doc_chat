"""Application settings, all overridable through environment variables.

Local development reads `.env` in the repo root and then `backend/.env`.
On Vercel the values come from the project's environment variables.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_REPO_DIR = _BACKEND_DIR.parent

# Default USD prices per 1M tokens (Groq model pages, checked 2026-11-27).
# Override with MODEL_PRICES='{"model-id": {"input": x, "output": y}}'.
DEFAULT_MODEL_PRICES: dict[str, dict[str, float]] = {
    "openai/gpt-oss-120b": {"input": 0.15, "output": 0.60},
    "openai/gpt-oss-20b": {"input": 0.075, "output": 0.30},
    "qwen/qwen3.8-27b": {"input": 0.80, "output": 4.00},
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(_REPO_DIR / ".env"), str(_BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- General ---------------------------------------------------------
    app_env: str = "development"
    frontend_origins: str = "http://localhost:3000"
    session_secret: str = Field(default="", description="HMAC key for session tokens")
    cron_secret: str = ""

    # --- Groq --------------------------------------------------------------
    groq_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    vision_model: str = "qwen/qwen3.8-27b"
    llm_reasoning_effort: str = "low"
    groq_tpm_limit: int = 8000  # free tier, per model
    groq_tpm_window_s: float = 60.0  # window the TPM limit is measured over (Groq: one minute)
    llm_stream_idle_timeout_s: float = 45.0  # max wait for the next streamed chunk
    llm_stream_max_s: float = 150.0  # max total duration of one streamed answer
    groq_max_retries: int = 4
    groq_max_wait_s: float = 45.0  # longest single back-off we will sit through
    groq_timeout_s: float = 60.0
    max_context_tokens: int = 2500  # evidence passed to the answer prompt
    max_grade_context_tokens: int = 1800
    max_answer_tokens: int = 900
    answer_temperature: float = 0.1
    # Retry the answer once when the evidence check said "sufficient" but the model replied NOT_FOUND.
    answer_retry_on_contradiction: bool = True
    max_history_messages: int = 6
    keyword_stopwords: str = ""  # comma-separated; replaces the built-in stop words of the keyword fallback query
    extra_injection_patterns: str = ""  # JSON list of extra regexes flagged as prompt injection (added to built-ins)
    history_message_max_chars: int = 600  # per earlier turn, when rewriting follow-up questions
    max_question_chars: int = 4000  # longest accepted chat message
    max_history_turn_chars: int = 4000  # earlier turns sent by the client are truncated to this
    understand_max_tokens: int = 400
    # Persona: messages addressed to the assistant itself (greetings, "who are you?", "what can you do?",
    # requests for its prompt) get a short in-character reply instead of a document search.
    assistant_name: str = "DocChat"
    assistant_route: bool = True
    assistant_max_tokens: int = 300
    grade_max_tokens: int = 300
    sheet_plan_max_tokens: int = 500
    ocr_max_tokens: int = 2500
    groq_image_tokens: int = 2048  # per-image input tokens, used by the throttle estimate (Groq vision docs)
    chat_time_budget_s: float = 240.0  # stay under Vercel's 300 s function limit
    sse_heartbeat_s: float = 15.0  # SSE comment sent when a stream is otherwise silent this long (0 = off)
    chat_graph_events: bool = True  # stream `node` events (per-node status + timing) for the UI's live orchestration graph

    # --- Pinecone ----------------------------------------------------------
    pinecone_api_key: str = ""
    pinecone_index_name: str = "docchat"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"
    embed_model: str = "llama-text-embed-v2"
    rerank_model: str = "bge-reranker-v2-m3"
    rerank_enabled: bool = True
    retrieval_top_k: int = 20  # per retriever (dense and BM25)
    rrf_k: int = 60
    final_top_k: int = 5  # passages handed to the agent
    namespace_prefix: str = "d"
    index_ready_timeout_s: float = 75.0  # max wait for Pinecone to make new chunks searchable, per request
    index_poll_interval_s: float = 1.5  # first poll interval while waiting (backs off to 5 s)
    pinecone_upsert_batch: int = 96  # documents per upsert; Pinecone's max is 96 with integrated embedding
    rerank_cooldown_s: float = 900.0  # skip reranking this long after a quota/limit error

    # --- Vercel Blob -------------------------------------------------------
    blob_read_write_token: str = ""
    blob_access: str = "private"
    blob_store_id: str = ""  # derived from the token when empty
    upload_claim_window_s: int = 900  # a blob must be registered within 15 min of upload
    cleanup_on_register_timeout_s: float = 6.0  # opportunistic namespace cleanup when a document is registered

    # --- Limits ------------------------------------------------------------
    max_file_mb: float = 10.0
    max_ocr_pages: int = 10
    data_ttl_hours: int = 24
    ingest_time_budget_s: float = 200.0  # per ingest request; continues in the next one
    max_sheet_cells: int = 200_000
    sheet_cache_size: int = 8  # structured spreadsheet copies kept in memory per function instance
    pdf_heading_font_ratio: float = 1.18  # a PDF line this much larger than body text is treated as a heading
    ocr_min_text_chars: int = 30  # a PDF page with fewer extractable characters is OCR'd
    ocr_image_max_px: int = 1600  # longest side of images sent to the vision model
    ocr_time_reserve_s: float = 75.0  # stop and resume in a new request if less time than this is left before an OCR page
    max_image_pixels: int = 40_000_000  # decompression-bomb guard for PNG/JPG
    zip_max_entries: int = 5000  # DOCX/XLSX zip-bomb guards
    zip_max_uncompressed_mb: int = 200
    zip_max_ratio: int = 200
    chunk_target_tokens: int = 500
    chunk_overlap_tokens: int = 60
    chunk_max_tokens: int = 800

    # --- Langfuse ----------------------------------------------------------
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    langfuse_prompt_label: str = "production"
    langfuse_prompt_cache_ttl_s: int = 300
    langfuse_tracing_enabled: bool = True
    langfuse_flush_timeout_s: float = 4.0  # max time spent flushing traces before a response ends

    model_prices_json: str = Field(default="", alias="MODEL_PRICES")

    @field_validator("llm_reasoning_effort")
    @classmethod
    def _effort(cls, v: str) -> str:
        allowed = {"none", "default", "low", "medium", "high"}
        if v not in allowed:
            raise ValueError(f"LLM_REASONING_EFFORT must be one of {sorted(allowed)}")
        return v

    @field_validator("pinecone_upsert_batch")
    @classmethod
    def _batch(cls, v: int) -> int:
        if not 1 <= v <= 96:
            raise ValueError("PINECONE_UPSERT_BATCH must be between 1 and 96")
        return v

    @field_validator("namespace_prefix")
    @classmethod
    def _prefix(cls, v: str) -> str:
        # Cleanup parses "<prefix>-<unix>-<id>", so the prefix itself must not contain dashes.
        if not v or not v.isalnum():
            raise ValueError("NAMESPACE_PREFIX must be alphanumeric (no dashes)")
        return v

    # --- Derived -----------------------------------------------------------
    @property
    def max_file_bytes(self) -> int:
        return int(self.max_file_mb * 1024 * 1024)

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origins.split(",") if o.strip()]

    @property
    def langfuse_enabled(self) -> bool:
        return bool(
            self.langfuse_tracing_enabled and self.langfuse_public_key and self.langfuse_secret_key
        )

    @property
    def model_prices(self) -> dict[str, dict[str, float]]:
        prices = dict(DEFAULT_MODEL_PRICES)
        if self.model_prices_json:
            try:
                prices.update(json.loads(self.model_prices_json))
            except json.JSONDecodeError:
                pass
        return prices

    @property
    def resolved_blob_store_id(self) -> str:
        if self.blob_store_id:
            return self.blob_store_id.lower()
        # Token format: vercel_blob_rw_<storeId>_<secret>
        parts = self.blob_read_write_token.split("_")
        if len(parts) >= 5 and parts[:3] == ["vercel", "blob", "rw"]:
            return parts[3].lower()
        return ""

    def effective_session_secret(self) -> bytes:
        if self.session_secret:
            return self.session_secret.encode()
        if self.app_env == "production":
            raise RuntimeError("SESSION_SECRET must be set in production")
        return b"dev-only-insecure-session-secret"


@lru_cache
def get_settings() -> Settings:
    return Settings()
