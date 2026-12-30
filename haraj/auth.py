"""The Haraj login values sent with each request."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class HarajAuth:
    jwt: str
    last_request_id: str = ""
    refresh_token: str = ""
    path: Path | None = None  # the file it was read from; renewed tokens go back there

    def authorization_header(self) -> str:
        return f"Bearer {self.jwt}"


class AuthError(RuntimeError):
    """Raised when auth is missing, malformed, or expired."""
