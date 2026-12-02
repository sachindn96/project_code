import { useEffect, useState } from "react";
import Editor from "@monaco-editor/react";
import {
  FolderOpen,
  FileCode,
  Folder,
  Terminal as TerminalIcon,
  Save,
  Play,
  Sun,
  Moon,
  Bot,
  Settings,
  Send,
} from "lucide-react";
import { api } from "./services/api";
import { DiffApprovalPanel } from "./components/DiffApprovalPanel";
import { MCPManagerPanel } from "./components/MCPManagerPanel";
import { ContextSourcesPanel } from "./components/ContextSourcesPanel";
import type { ChatMessage, FileChangeProposal, FileNode, ModelInfo, Project, ProviderType, TerminalResult } from "./types";

function detectLanguage(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase();
  const map: Record<string, string> = {
    ts: "typescript",
    tsx: "typescript",
    js: "javascript",
    jsx: "javascript",
    py: "python",
    json: "json",
    md: "markdown",
    css: "css",
    html: "html",
    rs: "rust",
    sh: "shell",
    yml: "yaml",
    yaml: "yaml",
    toml: "toml",
  };
  return (ext && map[ext]) || "plaintext";
}

function FileTree({
  nodes,
  onSelect,
  activePath,
}: {
  nodes: FileNode[];
  onSelect: (path: string) => void;
  activePath: string | null;
}) {
  return (
    <ul style={{ listStyle: "none", paddingLeft: 12 }}>
      {nodes.map((node) => (
        <li key={node.path} style={{ marginTop: 2 }}>
          {node.is_dir ? (
            <details>
              <summary
                style={{
                  cursor: "pointer",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  fontSize: 13,
                  padding: "2px 4px",
                }}
              >
                <Folder size={14} /> {node.name}
              </summary>
              {node.children && (
                <FileTree
                  nodes={node.children}
                  onSelect={onSelect}
                  activePath={activePath}
                />
              )}
            </details>
          ) : (
            <button
              onClick={() => onSelect(node.path)}
              style={{
                background: activePath === node.path ? "#1f6feb33" : "transparent",
                color: "inherit",
                border: "none",
                cursor: "pointer",
                display: "flex",
                alignItems: "center",
                gap: 6,
                fontSize: 13,
                padding: "3px 6px",
                width: "100%",
                textAlign: "left",
                borderRadius: 4,
              }}
            >
              <FileCode size={14} /> {node.name}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

export default function App() {
  const [theme, setTheme] = useState<"vs-dark" | "light">("vs-dark");
  const [backendStatus, setBackendStatus] = useState<string>("checking...");
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [projectPathInput, setProjectPathInput] = useState<string>("");
  const [fileTree, setFileTree] = useState<FileNode[]>([]);
  const [activeFile, setActiveFile] = useState<string | null>(null);
  const [fileContent, setFileContent] = useState<string>("");
  const [dirty, setDirty] = useState<boolean>(false);
  const [command, setCommand] = useState<string>("");
  const [terminalLogs, setTerminalLogs] = useState<TerminalResult[]>([]);

  // Phase 2: Multi-model & streaming chat state
  const [provider, setProvider] = useState<ProviderType>("ollama");
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>("");
  const [showSettings, setShowSettings] = useState<boolean>(false);
  const [apiKeyInput, setApiKeyInput] = useState<string>("");
  const [baseUrlInput, setBaseUrlInput] = useState<string>("");
  const [providerHealth, setProviderHealth] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState<string>("");
  const [isStreaming, setIsStreaming] = useState<boolean>(false);

  // Phase 8: Right panel tabs, Diff/Approval, Terminal Approval
  const [rightTab, setRightTab] = useState<"editor" | "diffs" | "mcp" | "context">("editor");
  const [proposals, setProposals] = useState<FileChangeProposal[]>([]);
  const [checkpoints, setCheckpoints] = useState<Record<string, string>>({});
  const [pendingCmd, setPendingCmd] = useState<TerminalResult | null>(null);

  useEffect(() => {
    api
      .health()
      .then((res) => setBackendStatus(`online (v${res.version})`))
      .catch(() => setBackendStatus("offline"));
    api.listProjects().then(setProjects).catch(() => {});
  }, []);

  const handleOpenProject = async (pathToOpen: string) => {
    if (!pathToOpen.trim()) return;
    const proj = await api.openProject(pathToOpen.trim());
    setActiveProject(proj);
    const updated = await api.listProjects();
    setProjects(updated);
    const tree = await api.getFileTree(proj.id);
    setFileTree(tree);
    setActiveFile(null);
    setFileContent("");
    setDirty(false);
  };

  const handleSelectFile = async (path: string) => {
    if (!activeProject) return;
    const res = await api.readFile(activeProject.id, path);
    setActiveFile(res.path);
    setFileContent(res.content);
    setDirty(false);
  };

  const handleSaveFile = async () => {
    if (!activeProject || !activeFile) return;
    await api.writeFile(activeProject.id, activeFile, fileContent);
    setDirty(false);
  };

  const handleRunCommand = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject || !command.trim()) return;
    const res = await api.runTerminal(activeProject.id, command.trim(), false);
    if (res.status === "approval_required") {
      setPendingCmd(res);
    } else {
      setTerminalLogs((prev) => [...prev, res]);
      setCommand("");
    }
  };

  const handleApproveCommand = async () => {
    if (!activeProject || !pendingCmd) return;
    const res = await api.runTerminal(activeProject.id, pendingCmd.command, true);
    setTerminalLogs((prev) => [...prev, res]);
    setPendingCmd(null);
    setCommand("");
  };

  const handleLoadModels = async (prov: ProviderType) => {
    try {
      const list = await api.listProviderModels(prov);
      setModels(list);
      if (list.length > 0 && !selectedModel) {
        setSelectedModel(list[0].id);
      }
    } catch {
      setModels([]);
    }
  };

  const handleSaveProvider = async () => {
    await api.configureProvider(provider, apiKeyInput, baseUrlInput);
    const health = await api.checkProviderHealth(provider);
    setProviderHealth(`${health.status}${health.latency_ms ? ` (${health.latency_ms}ms)` : ""}${health.error ? `: ${health.error}` : ""}`);
    await handleLoadModels(provider);
  };

  const handleSendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim() || !selectedModel || isStreaming) return;
    const userMsg: ChatMessage = { role: "user", content: chatInput.trim() };
    const nextMessages = [...messages, userMsg];
    setMessages([...nextMessages, { role: "assistant", content: "" }]);
    setChatInput("");
    setIsStreaming(true);
    try {
      await api.streamChat(provider, selectedModel, nextMessages, (delta) => {
        setMessages((prev) => {
          const updated = [...prev];
          const last = updated[updated.length - 1];
          if (last && last.role === "assistant") {
            updated[updated.length - 1] = { ...last, content: last.content + delta };
          }
          return updated;
        });
      });
    } catch (err) {
      setMessages((prev) => [
        ...prev.slice(0, -1),
        { role: "assistant", content: `Error: ${err instanceof Error ? err.message : String(err)}` },
      ]);
    } finally {
      setIsStreaming(false);
    }
  };

  const isDark = theme === "vs-dark";
  const bg = isDark ? "#0d1117" : "#f6f8fa";
  const panelBg = isDark ? "#161b22" : "#ffffff";
  const border = isDark ? "#30363d" : "#d0d7de";
  const text = isDark ? "#e6edf3" : "#1f2328";

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100vh", background: bg, color: text }}>
      {/* Top Bar */}
      <header
        style={{
          height: 42,
          borderBottom: `1px solid ${border}`,
          background: panelBg,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "0 12px",
          fontSize: 13,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <strong>Agentic AI Coder</strong>
          <span style={{ opacity: 0.7 }}>Backend: {backendStatus}</span>
          {activeProject && <span style={{ opacity: 0.85 }}>| {activeProject.name}</span>}
        </div>
        <button
          onClick={() => setTheme(isDark ? "light" : "vs-dark")}
          style={{
            background: "transparent",
            border: `1px solid ${border}`,
            color: text,
            borderRadius: 6,
            padding: "4px 8px",
            cursor: "pointer",
            display: "flex",
            alignItems: "center",
            gap: 6,
          }}
        >
          {isDark ? <Sun size={14} /> : <Moon size={14} />}
          {isDark ? "Light" : "Dark"}
        </button>
      </header>

      {/* Main 3-Column Area */}
      <div style={{ flex: 1, display: "flex", minHeight: 0 }}>
        {/* Left Sidebar */}
        <aside
          style={{
            width: 260,
            borderRight: `1px solid ${border}`,
            background: panelBg,
            display: "flex",
            flexDirection: "column",
            padding: 10,
            overflowY: "auto",
          }}
        >
          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6, display: "flex", alignItems: "center", gap: 6 }}>
            <FolderOpen size={14} /> PROJECT
          </div>
          <div style={{ display: "flex", gap: 4, marginBottom: 8 }}>
            <input
              value={projectPathInput}
              onChange={(e) => setProjectPathInput(e.target.value)}
              placeholder="/path/to/project"
              style={{
                flex: 1,
                padding: "4px 6px",
                fontSize: 12,
                background: bg,
                color: text,
                border: `1px solid ${border}`,
                borderRadius: 4,
              }}
            />
            <button
              onClick={() => handleOpenProject(projectPathInput)}
              style={{
                padding: "4px 8px",
                fontSize: 12,
                background: "#238636",
                color: "#fff",
                border: "none",
                borderRadius: 4,
                cursor: "pointer",
              }}
            >
              Open
            </button>
          </div>

          {projects.length > 0 && (
            <div style={{ marginBottom: 12 }}>
              <div style={{ fontSize: 11, opacity: 0.7, marginBottom: 4 }}>Recent</div>
              {projects.map((p) => (
                <button
                  key={p.id}
                  onClick={() => handleOpenProject(p.path)}
                  style={{
                    display: "block",
                    width: "100%",
                    textAlign: "left",
                    background: activeProject?.id === p.id ? "#1f6feb33" : "transparent",
                    color: text,
                    border: "none",
                    padding: "4px 6px",
                    fontSize: 12,
                    borderRadius: 4,
                    cursor: "pointer",
                  }}
                >
                  {p.name}
                </button>
              ))}
            </div>
          )}

          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>EXPLORER</div>
          {fileTree.length > 0 ? (
            <FileTree nodes={fileTree} onSelect={handleSelectFile} activePath={activeFile} />
          ) : (
            <div style={{ fontSize: 12, opacity: 0.6 }}>Open a project to browse files.</div>
          )}
        </aside>

        {/* Center Panel: Agent Conversation */}
        <main
          style={{
            flex: 1,
            borderRight: `1px solid ${border}`,
            display: "flex",
            flexDirection: "column",
            padding: 12,
            minWidth: 0,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 10, gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <Bot size={16} />
              <select
                value={provider}
                onChange={(e) => {
                  const p = e.target.value as ProviderType;
                  setProvider(p);
                  setSelectedModel("");
                  handleLoadModels(p);
                }}
                style={{ background: panelBg, color: text, border: `1px solid ${border}`, borderRadius: 4, padding: "3px 6px", fontSize: 12 }}
              >
                <option value="ollama">Ollama (Local)</option>
                <option value="openai">OpenAI</option>
                <option value="gemini">Google Gemini</option>
                <option value="anthropic">Anthropic (Claude)</option>
                <option value="cohere">Cohere</option>
                <option value="groq">Groq</option>
                <option value="deepseek">DeepSeek</option>
                <option value="custom">Custom OpenAI-Compatible</option>
              </select>
              {models.length > 0 ? (
                <select
                  value={selectedModel}
                  onChange={(e) => setSelectedModel(e.target.value)}
                  style={{ background: panelBg, color: text, border: `1px solid ${border}`, borderRadius: 4, padding: "3px 6px", fontSize: 12, maxWidth: 160 }}
                >
                  {models.map((m) => (
                    <option key={m.id} value={m.id}>{m.name}</option>
                  ))}
                </select>
              ) : (
                <input
                  value={selectedModel}
                  onChange={(e) => setSelectedModel(e.target.value)}
                  placeholder="Model ID (e.g. gpt-4o)"
                  style={{ background: panelBg, color: text, border: `1px solid ${border}`, borderRadius: 4, padding: "3px 6px", fontSize: 12, width: 140 }}
                />
              )}
            </div>
            <button
              onClick={() => setShowSettings(!showSettings)}
              style={{ background: "transparent", border: `1px solid ${border}`, color: text, borderRadius: 4, padding: "3px 8px", fontSize: 12, cursor: "pointer", display: "flex", alignItems: "center", gap: 4 }}
            >
              <Settings size={13} /> Provider
            </button>
          </div>

          {showSettings && (
            <div style={{ border: `1px solid ${border}`, background: panelBg, borderRadius: 6, padding: 10, marginBottom: 10, fontSize: 12 }}>
              <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
                <input
                  type="password"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder="API Key (if required)"
                  style={{ flex: 1, padding: "4px 6px", background: bg, color: text, border: `1px solid ${border}`, borderRadius: 4 }}
                />
                <input
                  value={baseUrlInput}
                  onChange={(e) => setBaseUrlInput(e.target.value)}
                  placeholder="Base URL (optional)"
                  style={{ flex: 1, padding: "4px 6px", background: bg, color: text, border: `1px solid ${border}`, borderRadius: 4 }}
                />
                <button
                  onClick={handleSaveProvider}
                  style={{ padding: "4px 10px", background: "#238636", color: "#fff", border: "none", borderRadius: 4, cursor: "pointer" }}
                >
                  Save &amp; Check
                </button>
              </div>
              {providerHealth && <div style={{ opacity: 0.8 }}>Status: {providerHealth}</div>}
            </div>
          )}

          <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: 8, marginBottom: 8 }}>
            {messages.length === 0 ? (
              <div style={{ border: `1px dashed ${border}`, borderRadius: 8, padding: 14, fontSize: 13, opacity: 0.75 }}>
                Select a provider and model above, then ask a coding question.
              </div>
            ) : (
              messages.map((m, idx) => (
                <div
                  key={idx}
                  style={{
                    padding: "8px 10px",
                    borderRadius: 6,
                    background: m.role === "user" ? "#1f6feb22" : panelBg,
                    border: `1px solid ${border}`,
                    fontSize: 13,
                    whiteSpace: "pre-wrap",
                  }}
                >
                  <strong style={{ fontSize: 11, opacity: 0.7 }}>{m.role.toUpperCase()}</strong>
                  <div>{m.content}</div>
                </div>
              ))
            )}
          </div>

          <form onSubmit={handleSendChat} style={{ display: "flex", gap: 6 }}>
            <input
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder={selectedModel ? `Ask ${selectedModel}...` : "Enter or select a model first..."}
              disabled={!selectedModel || isStreaming}
              style={{ flex: 1, padding: "7px 10px", background: panelBg, color: text, border: `1px solid ${border}`, borderRadius: 6, fontSize: 13 }}
            />
            <button
              type="submit"
              disabled={!selectedModel || isStreaming}
              style={{ padding: "7px 12px", background: "#1f6feb", color: "#fff", border: "none", borderRadius: 6, cursor: "pointer", display: "flex", alignItems: "center", gap: 4, fontSize: 13 }}
            >
              <Send size={13} /> {isStreaming ? "..." : "Send"}
            </button>
          </form>
        </main>

        {/* Right Panel: Monaco Editor / Diffs / MCP / Context */}
        <section style={{ flex: 1.2, display: "flex", flexDirection: "column", minWidth: 0 }}>
          <div
            style={{
              height: 36,
              borderBottom: `1px solid ${border}`,
              background: panelBg,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "0 12px",
              fontSize: 12,
            }}
          >
            <div style={{ display: "flex", gap: 6 }}>
              {(["editor", "diffs", "mcp", "context"] as const).map((tab) => (
                <button
                  key={tab}
                  onClick={() => setRightTab(tab)}
                  style={{
                    background: rightTab === tab ? "#1f6feb33" : "transparent",
                    color: text,
                    border: `1px solid ${rightTab === tab ? "#1f6feb" : "transparent"}`,
                    borderRadius: 4,
                    padding: "2px 8px",
                    cursor: "pointer",
                    fontSize: 12,
                    textTransform: "capitalize",
                  }}
                >
                  {tab === "diffs" ? `Diffs (${proposals.length})` : tab}
                </button>
              ))}
            </div>
            {rightTab === "editor" && activeFile && (
              <button
                onClick={handleSaveFile}
                disabled={!dirty}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 4,
                  padding: "3px 8px",
                  fontSize: 12,
                  background: dirty ? "#1f6feb" : "transparent",
                  color: dirty ? "#fff" : text,
                  border: `1px solid ${border}`,
                  borderRadius: 4,
                  cursor: dirty ? "pointer" : "default",
                }}
              >
                <Save size={13} /> Save
              </button>
            )}
          </div>
          <div style={{ flex: 1, minHeight: 0 }}>
            {rightTab === "editor" && (
              <Editor
                height="100%"
                theme={theme}
                language={activeFile ? detectLanguage(activeFile) : "plaintext"}
                value={fileContent}
                onChange={(val) => {
                  setFileContent(val ?? "");
                  setDirty(true);
                }}
                options={{
                  minimap: { enabled: false },
                  fontSize: 13,
                  automaticLayout: true,
                }}
              />
            )}
            {rightTab === "diffs" && (
              <DiffApprovalPanel
                proposals={proposals}
                checkpoints={checkpoints}
                border={border}
                panelBg={panelBg}
                onApprove={async (changeId) => {
                  if (!activeProject) return;
                  const cp = await api.approveProposal(activeProject.id, changeId);
                  setCheckpoints((prev) => ({ ...prev, [changeId]: cp.checkpoint_id }));
                  setProposals((prev) => prev.map((p) => (p.change_id === changeId ? { ...p, status: "approved" } : p)));
                }}
                onReject={async (changeId) => {
                  await api.rejectProposal(changeId);
                  setProposals((prev) => prev.map((p) => (p.change_id === changeId ? { ...p, status: "rejected" } : p)));
                }}
                onRollback={async (changeId, cpId) => {
                  if (!activeProject) return;
                  await api.rollbackCheckpoint(activeProject.id, cpId);
                  setProposals((prev) => prev.map((p) => (p.change_id === changeId ? { ...p, status: "rolled_back" } : p)));
                }}
              />
            )}
            {rightTab === "mcp" && <MCPManagerPanel border={border} panelBg={panelBg} bg={bg} text={text} />}
            {rightTab === "context" && (
              <ContextSourcesPanel projectId={activeProject?.id ?? null} border={border} panelBg={panelBg} bg={bg} text={text} />
            )}
          </div>
        </section>
      </div>

      {/* Bottom Panel: Integrated Terminal */}
      <footer
        style={{
          height: 180,
          borderTop: `1px solid ${border}`,
          background: panelBg,
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div
          style={{
            padding: "4px 12px",
            borderBottom: `1px solid ${border}`,
            fontSize: 12,
            fontWeight: 600,
            display: "flex",
            alignItems: "center",
            gap: 6,
          }}
        >
          <TerminalIcon size={14} /> TERMINAL
        </div>
        <div style={{ flex: 1, overflowY: "auto", padding: "6px 12px", fontFamily: "monospace", fontSize: 12 }}>
          {pendingCmd && (
            <div style={{ padding: 8, marginBottom: 8, border: "1px solid #d29922", borderRadius: 4, background: "#d2992222", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>
                <strong>Approval Required ({pendingCmd.risk_level}):</strong> <code>{pendingCmd.command}</code> — {pendingCmd.reason}
              </span>
              <div style={{ display: "flex", gap: 6 }}>
                <button onClick={handleApproveCommand} style={{ padding: "2px 8px", background: "#238636", color: "#fff", border: "none", borderRadius: 4, cursor: "pointer" }}>
                  Approve &amp; Run
                </button>
                <button onClick={() => setPendingCmd(null)} style={{ padding: "2px 8px", background: "#da3633", color: "#fff", border: "none", borderRadius: 4, cursor: "pointer" }}>
                  Cancel
                </button>
              </div>
            </div>
          )}
          {terminalLogs.map((log, i) => (
            <div key={i} style={{ marginBottom: 8 }}>
              <div style={{ color: "#58a6ff" }}>$ {log.command}</div>
              {log.stdout && <pre style={{ whiteSpace: "pre-wrap" }}>{log.stdout}</pre>}
              {log.stderr && <pre style={{ whiteSpace: "pre-wrap", color: "#f85149" }}>{log.stderr}</pre>}
            </div>
          ))}
        </div>
        <form onSubmit={handleRunCommand} style={{ display: "flex", borderTop: `1px solid ${border}` }}>
          <input
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder={activeProject ? "Run command in project root..." : "Open a project first..."}
            disabled={!activeProject}
            style={{
              flex: 1,
              padding: "6px 12px",
              background: bg,
              color: text,
              border: "none",
              fontFamily: "monospace",
              fontSize: 12,
              outline: "none",
            }}
          />
          <button
            type="submit"
            disabled={!activeProject}
            style={{
              padding: "6px 14px",
              background: "#238636",
              color: "#fff",
              border: "none",
              cursor: activeProject ? "pointer" : "not-allowed",
              display: "flex",
              alignItems: "center",
              gap: 4,
              fontSize: 12,
            }}
          >
            <Play size={12} /> Run
          </button>
        </form>
      </footer>
    </div>
  );
}
