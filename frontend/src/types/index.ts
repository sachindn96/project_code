export interface Project {
  id: number;
  name: string;
  path: string;
  created_at: string;
  last_opened_at: string;
}

export interface FileNode {
  name: string;
  path: string;
  is_dir: boolean;
  children?: FileNode[] | null;
}

export interface TerminalResult {
  run_id: string;
  command: string;
  status: "completed" | "approval_required" | "cancelled" | "timed_out";
  risk_level: string;
  reason: string;
  exit_code: number;
  stdout: string;
  stderr: string;
  timed_out: boolean;
}

export interface FileChangeProposal {
  change_id: string;
  path: string;
  new_content: string;
  diff: string;
  is_new_file: boolean;
  status: string;
}

export interface MCPServerConfig {
  name: string;
  transport: "stdio" | "http";
  command?: string;
  args: string[];
  url?: string;
}

export interface MCPToolInfo {
  server: string;
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
}

export interface RetrievedContext {
  chunk: {
    chunk_id: string;
    file_path: string;
    start_line: number;
    end_line: number;
    symbol?: string | null;
    content: string;
  };
  score: number;
  sources: string[];
  untrusted: boolean;
}

export type ProviderType =
  | "openai"
  | "gemini"
  | "ollama"
  | "anthropic"
  | "groq"
  | "cohere"
  | "deepseek"
  | "custom";

export interface ModelInfo {
  id: string;
  name: string;
  provider: ProviderType;
  context_window?: number | null;
}

export interface ProviderHealth {
  provider: ProviderType;
  status: "ok" | "error" | "unconfigured";
  latency_ms?: number | null;
  error?: string | null;
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}
