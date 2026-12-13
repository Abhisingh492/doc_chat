"""Stateless, HMAC-signed session tokens.

Vercel functions keep no state between requests, so the token *is* the session:
it binds one session id to one document and its Pinecone namespace, and it
expires with the uploaded data. The server only ever reads the namespace and
blob location from a verified token, never from the request body, which is
what keeps one session from reading another session's document.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from app.config import get_settings
from app.errors import InvalidSession, SessionExpired

_TOKEN_VERSION = "v1"


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _sign(payload: bytes, purpose: str) -> str:
    key = get_settings().effective_session_secret()
    mac = hmac.new(key, purpose.encode() + b"." + payload, hashlib.sha256).digest()
    return _b64e(mac)


def sign_blob(data: dict[str, Any], purpose: str) -> str:
    payload = json.dumps(data, separators=(",", ":"), sort_keys=True).encode()
    return f"{_TOKEN_VERSION}.{_b64e(payload)}.{_sign(payload, purpose)}"


def verify_blob(token: str, purpose: str) -> dict[str, Any]:
    try:
        version, body, mac = token.split(".")
    except (ValueError, AttributeError):
        raise InvalidSession("Session token is malformed.") from None
    if version != _TOKEN_VERSION:
        raise InvalidSession("Session token version is not supported.")
    try:
        payload = _b64d(body)
    except (ValueError, TypeError):
        raise InvalidSession("Session token is malformed.") from None
    if not hmac.compare_digest(_sign(payload, purpose), mac):
        raise InvalidSession("Session token signature is invalid.")
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        raise InvalidSession("Session token is malformed.") from None


@dataclass
class Session:
    sid: str  # session id, random per upload
    doc_id: str
    namespace: str
    file_type: str
    filename: str
    blob_url: str
    created_at: int
    expires_at: int
    ready: bool = False
    chunk_count: int = 0
    structured_url: str = ""  # Blob URL of the spreadsheet's structured copy
    extra: dict[str, Any] = field(default_factory=dict)

    def to_token(self) -> str:
        return sign_blob(asdict(self), "session")


def new_ids() -> tuple[str, str]:
    """Return (session_id, document_id)."""
    return secrets.token_urlsafe(12), secrets.token_hex(8)


def namespace_for(doc_id: str, created_at: int) -> str:
    """Namespace names carry their creation time, because Pinecone namespaces
    have no created_at field. Cleanup parses it back with `namespace_created_at`."""
    prefix = get_settings().namespace_prefix
    return f"{prefix}-{created_at}-{doc_id}"


def namespace_created_at(namespace: str) -> int | None:
    prefix = get_settings().namespace_prefix
    parts = namespace.split("-")
    if len(parts) == 3 and parts[0] == prefix and parts[1].isdigit():
        return int(parts[1])
    return None


def parse_session(token: str | None, *, document_id: str | None = None) -> Session:
    if not token:
        raise InvalidSession("Missing session token.")
    data = verify_blob(token, "session")
    try:
        session = Session(**data)
    except TypeError:
        raise InvalidSession("Session token is malformed.") from None
    if document_id is not None and session.doc_id != document_id:
        raise InvalidSession("Session token is not valid for this document.")
    if session.expires_at < int(time.time()):
        raise SessionExpired("This chat has expired. Upload the document again to continue.")
    return session


def bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value:
        return None
    return value.strip()
