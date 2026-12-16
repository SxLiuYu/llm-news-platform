"""MCP tool docs stay in sync with the tool definitions.

Both the OpenAPI paths (app.api.mcp_openapi) and the frontend TypeScript types
(app.api.mcp_typescript) are derived from app.mcp_server.tool_definitions().
"""

from __future__ import annotations

import json
from pathlib import Path

from app.api import mcp_typescript
from app.mcp_server import tool_definitions

GENERATED = Path(__file__).resolve().parent.parent / "web/src/lib/mcpTools.generated.ts"


def test_typescript_types_cover_every_mcp_tool():
    tools = tool_definitions()
    ts = mcp_typescript(tools)
    name_line = next(line for line in ts.splitlines() if line.startswith("export type McpToolName"))
    for tool in tools:
        assert f'"{tool["name"]}":' in ts, f'{tool["name"]} missing from the arguments interface'
        assert json.dumps(tool["name"]) in name_line, f'{tool["name"]} missing from McpToolName'


def test_typescript_types_keep_required_and_optional_arguments():
    ts = mcp_typescript(tool_definitions())
    assert '"signal_id": string' in ts, "required properties are not optional"
    assert '"limit"?: number' in ts, "non-required properties stay optional"
    assert '"group_by"?: "channel" | "region" | "content_type" | "topic" | "entity"' in ts


def test_generated_typescript_file_is_up_to_date():
    expected = mcp_typescript(tool_definitions())
    actual = GENERATED.read_text(encoding="utf-8")
    assert actual == expected, (
        "web/src/lib/mcpTools.generated.ts is stale; run python scripts/gen-mcp-types.py"
    )
