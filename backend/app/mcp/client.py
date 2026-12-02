import asyncio
import json
import time
import httpx
from pydantic import BaseModel, Field


class MCPServerConfig(BaseModel):
    name: str
    transport: str  # "stdio" | "http"
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)


class MCPToolInfo(BaseModel):
    server: str
    name: str
    description: str = ""
    input_schema: dict = Field(default_factory=dict)


class MCPToolResult(BaseModel):
    server: str
    tool: str
    content: str
    is_error: bool = False
    duration_ms: float = 0.0
    untrusted: bool = True


class MCPManager:
    """Manages multiple MCP server connections, tool discovery, and invocation."""

    def __init__(self) -> None:
        self._servers: dict[str, MCPServerConfig] = {}
        self._tools: dict[str, list[MCPToolInfo]] = {}

    def register_server(self, config: MCPServerConfig) -> None:
        self._servers[config.name] = config

    def list_servers(self) -> list[MCPServerConfig]:
        return list(self._servers.values())

    async def _rpc_stdio(self, cfg: MCPServerConfig, method: str, params: dict | None = None) -> dict:
        if not cfg.command:
            raise ValueError(f"STDIO server '{cfg.name}' missing command")
        proc = await asyncio.create_subprocess_exec(
            cfg.command,
            *cfg.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n"
        stdout, stderr = await asyncio.wait_for(proc.communicate(req.encode("utf-8")), timeout=15.0)
        for line in stdout.decode("utf-8", errors="replace").splitlines():
            if line.strip():
                return json.loads(line)
        raise RuntimeError(stderr.decode("utf-8", errors="replace") or "Empty STDIO response")

    async def _rpc_http(self, cfg: MCPServerConfig, method: str, params: dict | None = None) -> dict:
        if not cfg.url:
            raise ValueError(f"HTTP server '{cfg.name}' missing url")
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                cfg.url,
                headers={"Content-Type": "application/json", **cfg.headers},
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            )
            resp.raise_for_status()
            return resp.json()

    async def discover_tools(self, server_name: str) -> list[MCPToolInfo]:
        cfg = self._servers.get(server_name)
        if not cfg:
            raise KeyError(f"MCP server '{server_name}' not registered")

        rpc = self._rpc_stdio if cfg.transport == "stdio" else self._rpc_http
        data = await rpc(cfg, "tools/list")
        raw_tools = data.get("result", {}).get("tools", [])
        tools = [
            MCPToolInfo(
                server=server_name,
                name=t["name"],
                description=t.get("description", ""),
                input_schema=t.get("inputSchema", {}),
            )
            for t in raw_tools
        ]
        self._tools[server_name] = tools
        return tools

    async def call_tool(self, server_name: str, tool_name: str, arguments: dict) -> MCPToolResult:
        cfg = self._servers.get(server_name)
        if not cfg:
            raise KeyError(f"MCP server '{server_name}' not registered")

        start = time.perf_counter()
        rpc = self._rpc_stdio if cfg.transport == "stdio" else self._rpc_http
        try:
            data = await rpc(cfg, "tools/call", {"name": tool_name, "arguments": arguments})
            result = data.get("result", {})
            content_items = result.get("content", [])
            text = "\n".join(item.get("text", str(item)) for item in content_items) if content_items else json.dumps(result)
            return MCPToolResult(
                server=server_name,
                tool=tool_name,
                content=text,
                is_error=bool(result.get("isError", False)),
                duration_ms=round((time.perf_counter() - start) * 1000, 2),
            )
        except Exception as exc:
            return MCPToolResult(
                server=server_name,
                tool=tool_name,
                content=str(exc),
                is_error=True,
                duration_ms=round((time.perf_counter() - start) * 1000, 2),
            )


mcp_manager = MCPManager()
