#!/usr/bin/env python
"""Write web/src/lib/mcpTools.generated.ts from the MCP tool definitions.

Run from the repo root (inside the project venv):

    python scripts/gen-mcp-types.py

The generated file is checked by tests/test_mcp_docs.py, so a tool change that
forgets to regenerate fails the suite.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.api import mcp_typescript  # noqa: E402
from app.mcp_server import tool_definitions  # noqa: E402

TARGET = ROOT / "web" / "src" / "lib" / "mcpTools.generated.ts"


def main() -> int:
    content = mcp_typescript(tool_definitions())
    TARGET.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.relative_to(ROOT)} ({len(content)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
