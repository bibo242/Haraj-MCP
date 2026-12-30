"""The Haraj login values sent with each request."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class HarajAuth:
    jwt: str
    last_request_id: str

    def authorization_header(self) -> str:
        return f"Bearer {self.jwt}"


class AuthError(RuntimeError):
    """Raised when auth is missing, malformed, or expired."""
