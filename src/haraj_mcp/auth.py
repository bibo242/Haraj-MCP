"""Where the Haraj login is kept, and how to read it.

`haraj-mcp login` saves it to ~/.haraj-mcp.env. HARAJ_JWT can also be put
in a .env file or in the environment by hand.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path

from haraj.auth import AuthError, HarajAuth


def _decode_jwt_payload(jwt: str) -> dict:
    parts = jwt.split(".")
    if len(parts) != 3:
        raise AuthError("JWT does not look like a 3-part token.")
    payload_b64 = parts[1]
    padding = "=" * (-len(payload_b64) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(payload_b64 + padding))
    except Exception as exc:
        raise AuthError(f"Could not decode JWT payload: {exc}") from exc


def login_file() -> Path:
    """Where `haraj-mcp login` saves the tokens."""
    return Path(os.environ.get("HARAJ_MCP_ENV") or Path.home() / ".haraj-mcp.env")


def save_login(path: Path, values: dict[str, str]) -> None:
    """Write values into an env file, keeping its other lines. Only the user can read it."""
    old = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in old if line.partition("=")[0].strip() not in values]
    lines += [f"{key}={value}" for key, value in values.items()]
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    tmp.touch(mode=0o600)
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def load_auth_from_env(env_path: Path | str | None = None) -> HarajAuth:
    """Load the login from the environment, else from a file.

    If `env_path` is None, uses the first file that has HARAJ_JWT, from:
      1) ~/.haraj-mcp.env, written by `haraj-mcp login`
      2) .env in the cwd of the server process
      3) .env in the haraj-mcp package directory
      4) .env in the user's home directory
    """
    if env_path is None:
        candidates = [
            Path.home() / ".haraj-mcp.env",
            Path.cwd() / ".env",
            Path(__file__).resolve().parent.parent.parent / ".env",
            Path.home() / ".env",
        ]
    else:
        candidates = [Path(env_path)]

    raw: dict[str, str] = {}
    source = None
    for path in candidates:
        if path.exists():
            raw = {}
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                raw[key.strip()] = value.strip().strip('"').strip("'")
            if "HARAJ_JWT" in raw:
                source = path
                break

    if os.environ.get("HARAJ_JWT"):
        raw, source = {}, None  # do not mix with the login in a file
    raw.update({k: os.environ[k] for k in ("HARAJ_JWT", "LAST_REQUEST_ID") if os.environ.get(k)})
    jwt = re.sub(r"(?i)^bearer\s+", "", raw.get("HARAJ_JWT", ""))
    last_req = raw.get("LAST_REQUEST_ID", "")

    if not jwt or "....paste" in jwt:
        raise AuthError("HARAJ_JWT not set. Run `haraj-mcp login` in a terminal.")
    if last_req.startswith("0000000"):  # the untouched example value
        last_req = ""

    return HarajAuth(jwt, last_req, raw.get("HARAJ_REFRESH_TOKEN", ""), source)


def jwt_status(jwt: str) -> dict:
    """Return a small dict describing the JWT for `check_auth` tool."""
    try:
        payload = _decode_jwt_payload(jwt)
    except AuthError as exc:
        return {"ok": False, "error": str(exc)}

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)):
        return {"ok": True, "warning": "no exp claim"}

    now = time.time()
    if exp < now:
        return {
            "ok": False,
            "expired_at": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(exp)),
            "error": "The login has expired. Run `haraj-mcp login` in a terminal.",
        }

    seconds_left = exp - now
    return {
        "ok": True,
        "expires_at": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(exp)),
        "seconds_remaining": int(seconds_left),
        "user_id": payload.get("id"),
        "tc": payload.get("tc"),
    }