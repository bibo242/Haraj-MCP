"""`haraj-mcp login`: log in once and save the tokens, never the password."""

from __future__ import annotations

import asyncio
import getpass
import sys

from haraj.client import HarajClient, HarajError

from haraj_mcp.auth import login_file, save_login


async def _tokens(username: str, password: str) -> dict[str, str]:
    async with HarajClient() as client:
        return await client.login(username, password)


def login() -> int:
    username = input("Haraj phone number or username: ").strip()
    password = getpass.getpass("Password (used once, not saved): ")
    try:
        tokens = asyncio.run(_tokens(username, password))
    except HarajError as exc:
        print(f"Login failed: {exc}", file=sys.stderr)
        return 1
    path = login_file()
    # An older browser session's request id does not belong to this login.
    save_login(path, {**tokens, "LAST_REQUEST_ID": ""})
    print(f"Logged in. Tokens saved to {path}, readable only by you.")
    return 0
