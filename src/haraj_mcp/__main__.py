"""Entry point: `haraj-mcp` starts the stdio MCP server, `haraj-mcp login` logs in."""

import sys

from haraj_mcp import server
from haraj_mcp.login import login


def main() -> None:
    if sys.argv[1:] == ["login"]:
        sys.exit(login())
    server.main()


if __name__ == "__main__":
    main()
