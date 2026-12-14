"""Server-side HS256 JWT verification and RBAC dependency for review endpoints."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Annotated

from fastapi import Header

from app.core.config import get_settings
from app.core.exceptions import AppError

ALLOWED_REVIEW_ROLES = frozenset({"operator", "admin"})


@dataclass(frozen=True, slots=True)
class AuthenticatedActor:
    """Verified actor identity and role extracted solely from a signed JWT."""

    actor_id: str
    role: str


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def issue_actor_jwt(
    *,
    actor_id: str,
    role: str,
    ttl_sec: int = 3600,
    secret: str | None = None,
) -> str:
    """Create a signed HS256 JWT (for server-side issuance and test verification)."""
    signing_key = (secret or get_settings().auth_secret_key).encode("utf-8")
    now = int(time.time())
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    payload = _b64url_encode(
        json.dumps({"sub": actor_id, "role": role, "iat": now, "exp": now + ttl_sec}).encode(
            "utf-8"
        )
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def verify_actor_jwt(token: str, *, secret: str | None = None) -> AuthenticatedActor:
    """Verify HS256 JWT signature, expiration, and required claims."""
    parts = token.split(".")
    if len(parts) != 3:
        raise AppError("Malformed authentication token.", code="unauthorized", status_code=401)

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            raise ValueError("Unsupported JWT algorithm")
        signing_key = (secret or get_settings().auth_secret_key).encode("utf-8")
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            raise AppError(
                "Invalid or tampered authentication signature.",
                code="unauthorized",
                status_code=401,
            )
        claims = json.loads(_b64url_decode(payload_b64))
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            f"Invalid authentication token ({type(exc).__name__}).",
            code="unauthorized",
            status_code=401,
        ) from exc

    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or time.time() > float(exp):
        raise AppError("Authentication token has expired.", code="unauthorized", status_code=401)

    sub = claims.get("sub")
    role = claims.get("role")
    if not isinstance(sub, str) or not sub.strip() or not isinstance(role, str) or not role.strip():
        raise AppError(
            "Token missing required 'sub' or 'role' claims.",
            code="unauthorized",
            status_code=401,
        )

    return AuthenticatedActor(actor_id=sub.strip(), role=role.strip().lower())


def require_reviewer_actor(
    authorization: Annotated[str | None, Header()] = None,
) -> AuthenticatedActor:
    """FastAPI dependency: ignore client role headers; enforce verified Bearer JWT + RBAC."""
    if not authorization or not authorization.startswith("Bearer "):
        raise AppError(
            "Missing or invalid Authorization Bearer token.",
            code="unauthorized",
            status_code=401,
        )
    token = authorization.removeprefix("Bearer ").strip()
    actor = verify_actor_jwt(token)
    if actor.role not in ALLOWED_REVIEW_ROLES:
        raise AppError(
            f"Authenticated role '{actor.role}' is not authorized to review recommendations.",
            code="forbidden",
            status_code=403,
        )
    return actor
