from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.mcp.client import MCPServerConfig, MCPToolInfo, MCPToolResult, mcp_manager
from app.tools.github_client import GitHubClient, GitHubRepoInfo
from app.tools.web_docs import ContextCitation, fetch_documentation, search_web_duckduckgo

router = APIRouter(prefix="/api/external", tags=["external"])


class MCPCallRequest(BaseModel):
    server: str
    tool: str
    arguments: dict = {}


@router.get("/mcp/servers", response_model=list[MCPServerConfig])
async def list_mcp_servers():
    return mcp_manager.list_servers()


@router.post("/mcp/servers")
async def register_mcp_server(config: MCPServerConfig):
    mcp_manager.register_server(config)
    return {"status": "ok", "server": config.name}


@router.get("/mcp/{server_name}/tools", response_model=list[MCPToolInfo])
async def discover_mcp_tools(server_name: str):
    try:
        return await mcp_manager.discover_tools(server_name)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/mcp/call", response_model=MCPToolResult)
async def call_mcp_tool(payload: MCPCallRequest):
    try:
        return await mcp_manager.call_tool(payload.server, payload.tool, payload.arguments)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/docs", response_model=ContextCitation)
async def get_documentation(url: str = Query(...)):
    try:
        return await fetch_documentation(url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/search", response_model=list[ContextCitation])
async def web_search(q: str = Query(...)):
    try:
        return await search_web_duckduckgo(q)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/github/repo", response_model=GitHubRepoInfo)
async def github_repo(owner: str = Query(...), repo: str = Query(...)):
    client = GitHubClient()
    try:
        return await client.get_repo(owner, repo)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/github/issues")
async def github_issues(owner: str = Query(...), repo: str = Query(...)):
    client = GitHubClient()
    try:
        return await client.list_issues(owner, repo)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
