import type {
  ChatMessage,
  FileChangeProposal,
  FileNode,
  MCPServerConfig,
  MCPToolInfo,
  ModelInfo,
  Project,
  ProviderHealth,
  ProviderType,
  RetrievedContext,
  TerminalResult,
} from "../types";

const API_BASE = "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

export const api = {
  health: () => request<{ status: string; version: string }>("/api/health"),
  listProjects: () => request<Project[]>("/api/projects"),
  openProject: (path: string, name?: string) =>
    request<Project>("/api/projects", {
      method: "POST",
      body: JSON.stringify({ path, name }),
    }),
  getFileTree: (projectId: number) =>
    request<FileNode[]>(`/api/files/tree?project_id=${projectId}`),
  readFile: (projectId: number, path: string) =>
    request<{ path: string; content: string }>(
      `/api/files/content?project_id=${projectId}&path=${encodeURIComponent(path)}`
    ),
  writeFile: (projectId: number, path: string, content: string) =>
    request<{ status: string; path: string }>("/api/files/content", {
      method: "PUT",
      body: JSON.stringify({ project_id: projectId, path, content }),
    }),
  runTerminal: (projectId: number, command: string, approved = false) =>
    request<TerminalResult>("/api/terminal/run", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, command, approved }),
    }),
  proposeChanges: (projectId: number, provider: ProviderType, model: string, instruction: string) =>
    request<{ plan: string[]; explanation: string; proposals: FileChangeProposal[] }>("/api/agent/propose", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, provider, model, instruction }),
    }),
  approveProposal: (projectId: number, changeId: string) =>
    request<{ checkpoint_id: string; path: string }>(`/api/agent/proposals/${changeId}/approve?project_id=${projectId}`, {
      method: "POST",
    }),
  rejectProposal: (changeId: string) =>
    request<FileChangeProposal>(`/api/agent/proposals/${changeId}/reject`, { method: "POST" }),
  rollbackCheckpoint: (projectId: number, checkpointId: string) =>
    request<{ status: string; path: string }>(`/api/agent/rollback/${checkpointId}?project_id=${projectId}`, {
      method: "POST",
    }),
  listMcpServers: () => request<MCPServerConfig[]>("/api/external/mcp/servers"),
  registerMcpServer: (cfg: MCPServerConfig) =>
    request<{ status: string; server: string }>("/api/external/mcp/servers", {
      method: "POST",
      body: JSON.stringify(cfg),
    }),
  discoverMcpTools: (serverName: string) =>
    request<MCPToolInfo[]>(`/api/external/mcp/${encodeURIComponent(serverName)}/tools`),
  callMcpTool: (server: string, tool: string, args: Record<string, unknown>) =>
    request<{ content: string; is_error: boolean }>("/api/external/mcp/call", {
      method: "POST",
      body: JSON.stringify({ server, tool, arguments: args }),
    }),
  indexContext: (projectId: number) =>
    request<{ status: string; chunks: number }>(`/api/context/index?project_id=${projectId}`, { method: "POST" }),
  searchContext: (projectId: number, q: string) =>
    request<RetrievedContext[]>(`/api/context/search?project_id=${projectId}&q=${encodeURIComponent(q)}`),
  getProvidersStatus: () =>
    request<Record<string, { configured: boolean; masked_key?: string | null }>>("/api/providers/status"),
  getActiveModel: () =>
    request<{ provider: ProviderType; model: string }>("/api/providers/active"),
  setActiveModel: (provider: ProviderType, model: string) =>
    request<{ status: string; provider: ProviderType; model: string }>("/api/providers/active", {
      method: "POST",
      body: JSON.stringify({ provider, model }),
    }),
  configureProvider: (provider: ProviderType, apiKey?: string, baseUrl?: string) =>
    request<{ status: string; provider: string }>("/api/providers/configure", {
      method: "POST",
      body: JSON.stringify({ provider, api_key: apiKey || null, base_url: baseUrl || null }),
    }),
  checkProviderHealth: (provider: ProviderType) =>
    request<ProviderHealth>(`/api/providers/${provider}/health`),
  listProviderModels: (provider: ProviderType) =>
    request<ModelInfo[]>(`/api/providers/${provider}/models`),
  streamChat: async (
    provider: ProviderType,
    model: string,
    messages: ChatMessage[],
    onDelta: (text: string) => void
  ) => {
    const res = await fetch(`${API_BASE}/api/providers/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider, model, messages, stream: true }),
    });
    if (!res.ok || !res.body) {
      throw new Error(res.statusText);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const raw = line.slice(6).trim();
        if (raw === "[DONE]") return;
        const parsed = JSON.parse(raw);
        if (parsed.error) throw new Error(parsed.error);
        if (parsed.delta_text) onDelta(parsed.delta_text);
      }
    }
  },
};
