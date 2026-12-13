"""Typed application errors. Every error a user can see has a stable code (docs/api-contract.md)."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code: int = 500
    code: str = "internal_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        retry_after_s: float | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.retry_after_s = retry_after_s
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        body["retry_after_s"] = round(self.retry_after_s, 1) if self.retry_after_s else None
        if self.details:
            body["details"] = self.details
        return {"error": body}


class ValidationFailed(AppError):
    status_code, code = 422, "validation_error"


class UnsupportedFileType(AppError):
    status_code, code = 415, "unsupported_file_type"


class FileTypeMismatch(AppError):
    status_code, code = 415, "file_type_mismatch"


class FileTooLarge(AppError):
    status_code, code = 413, "file_too_large"


class EmptyFile(AppError):
    status_code, code = 400, "empty_file"


class UnreadableFile(AppError):
    status_code, code = 400, "unreadable_file"


class InvalidUpload(AppError):
    status_code, code = 400, "invalid_upload"


class InvalidSession(AppError):
    status_code, code = 401, "invalid_session"


class SessionExpired(AppError):
    status_code, code = 401, "session_expired"


class NotFound(AppError):
    status_code, code = 404, "not_found"


class NotReady(AppError):
    status_code, code = 409, "not_ready"


class RateLimited(AppError):
    status_code, code = 429, "rate_limited"


class QuotaExhausted(AppError):
    status_code, code = 429, "quota_exhausted"


class UpstreamError(AppError):
    status_code, code = 502, "upstream_error"
