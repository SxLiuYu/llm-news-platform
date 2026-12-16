// Generated from app.mcp_server.tool_definitions() by scripts/gen-mcp-types.py.
// Do not edit by hand; run `python scripts/gen-mcp-types.py` after changing a tool.

export type McpToolName = "search_signals" | "get_signal" | "list_channels" | "get_channel" | "stats" | "list_sources" | "get_brief" | "list_briefs" | "list_entities" | "get_tracked_entity";

export interface McpToolArguments {
  "search_signals": { "channel"?: string; "region"?: string; "content_type"?: string; "topic"?: string; "entity"?: string; "query"?: string; "since"?: string; "limit"?: number; "offset"?: number };
  "get_signal": { "signal_id": string };
  "list_channels": Record<string, unknown>;
  "get_channel": { "channel_id": string; "limit"?: number };
  "stats": { "group_by"?: "channel" | "region" | "content_type" | "topic" | "entity" };
  "list_sources": Record<string, unknown>;
  "get_brief": { "kind"?: "daily" | "weekly"; "include_markdown"?: boolean };
  "list_briefs": { "kind"?: "daily" | "weekly"; "limit"?: number };
  "list_entities": Record<string, unknown>;
  "get_tracked_entity": { "entity_id": string; "limit"?: number };
}

export interface McpToolDefinition {
  name: McpToolName;
  description: string;
  inputSchema: Record<string, unknown>;
}

export type McpToolCall = {
  [K in McpToolName]: {
    jsonrpc: "2.0";
    id: string | number;
    method: "tools/call";
    params: { name: K; arguments: McpToolArguments[K] };
  };
}[McpToolName];
