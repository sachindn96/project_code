# Multi-Model Agentic AI Coding Desktop Application

A multi-provider, context-aware, agentic AI software development environment built with **FastAPI (Python)** and **React + TypeScript + Vite + Monaco Editor** (ready for Tauri 2 desktop packaging).

## Features Implemented

- **Multi-Model Provider Gateway**: Unified `BaseLLMProvider` interface supporting OpenAI, Google Gemini, Ollama (local), Anthropic Claude, Groq, DeepSeek, Cohere, and Custom OpenAI-compatible endpoints, with model discovery, health checks, SSE streaming, and per-role model assignment.
- **Workspace & Terminal**: Project registration, workspace-scoped file tree/read/write with path-traversal protection, Monaco Editor with syntax highlighting, and timeout-bounded terminal execution.
- **Coding Agent & Checkpoints**: Project scanning, structured plan + unified diff proposals, approval/rejection workflow, and checkpoint rollback.
- **External Context & MCP**: MCP client manager (`STDIO` and `Streamable HTTP` transports), documentation URL fetcher, DuckDuckGo web search, and GitHub REST client.
- **Advanced RAG**: Syntax-aware Python AST + line-based code chunker, BM25 + replaceable `VectorStore` hybrid retrieval with Reciprocal Rank Fusion (RRF), and source attribution.
- **Multi-Agent Orchestration**: Logical roles (`planner`, `analyzer`, `researcher`, `coder`, `debugger`, `tester`, `reviewer`) with per-role model routing and retry limits.

## Running Locally

### Backend
```bash
cd backend
uv run uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm run dev
```

### Tests & Build
```bash
cd backend && PYTHONPATH=. uv run pytest -v
cd frontend && npm run build
```

### Tauri 2 Desktop Packaging

#### Ubuntu 24.04 (`x86_64`)
1. Install Rust & WebKitGTK development libraries:
   ```bash
   curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
   sudo apt update && sudo apt install -y build-essential libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev
   ```
2. Initialize and build `.deb` / `.AppImage`:
   ```bash
   npx @tauri-apps/cli@latest init
   npx @tauri-apps/cli@latest build
   ```

#### Windows 10/11 (`x86_64`)
1. Install **Rust** (`rustup-init.exe`), **Visual Studio Build Tools (MSVC C++ workload)**, and **Microsoft Edge WebView2** (pre-installed on Windows 11).
2. Run backend & frontend locally:
   ```powershell
   cd backend; uv run uvicorn app.main:app --port 8000
   cd frontend; npm run dev
   ```
3. Initialize and build `.msi` / `.exe` installer:
   ```powershell
   npx @tauri-apps/cli@latest init
   npx @tauri-apps/cli@latest build
   ```
