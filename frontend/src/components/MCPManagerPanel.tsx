import { useEffect, useState } from "react";
import { Plug, Play } from "lucide-react";
import { api } from "../services/api";
import type { MCPServerConfig, MCPToolInfo } from "../types";

interface Props {
  border: string;
  panelBg: string;
  bg: string;
  text: string;
}

export function MCPManagerPanel({ border, panelBg, bg, text }: Props) {
  const [servers, setServers] = useState<MCPServerConfig[]>([]);
  const [name, setName] = useState("");
  const [transport, setTransport] = useState<"stdio" | "http">("stdio");
  const [target, setTarget] = useState("");
  const [tools, setTools] = useState<Record<string, MCPToolInfo[]>>({});
  const [output, setOutput] = useState("");

  const loadServers = () => {
    api.listMcpServers().then(setServers).catch(() => {});
  };

  useEffect(() => {
    loadServers();
  }, []);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !target.trim()) return;
    await api.registerMcpServer({
      name: name.trim(),
      transport,
      command: transport === "stdio" ? target.trim() : undefined,
      args: [],
      url: transport === "http" ? target.trim() : undefined,
    });
    setName("");
    setTarget("");
    loadServers();
  };

  const handleDiscover = async (serverName: string) => {
    try {
      const list = await api.discoverMcpTools(serverName);
      setTools((prev) => ({ ...prev, [serverName]: list }));
    } catch (err) {
      setOutput(`Discovery error: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  const handleTestTool = async (serverName: string, toolName: string) => {
    const res = await api.callMcpTool(serverName, toolName, {});
    setOutput(`[${serverName}:${toolName}] ${res.content}`);
  };

  return (
    <div style={{ padding: 12, overflowY: "auto", height: "100%", fontSize: 12, display: "flex", flexDirection: "column", gap: 10 }}>
      <form onSubmit={handleAdd} style={{ display: "flex", gap: 6 }}>
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Server name"
          style={{ padding: "4px 6px", background: bg, color: text, border: `1px solid ${border}`, borderRadius: 4, width: 110 }}
        />
        <select
          value={transport}
          onChange={(e) => setTransport(e.target.value as "stdio" | "http")}
          style={{ padding: "4px 6px", background: panelBg, color: text, border: `1px solid ${border}`, borderRadius: 4 }}
        >
          <option value="stdio">STDIO</option>
          <option value="http">HTTP</option>
        </select>
        <input
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          placeholder={transport === "stdio" ? "Command (e.g. npx ...)" : "http://..."}
          style={{ flex: 1, padding: "4px 6px", background: bg, color: text, border: `1px solid ${border}`, borderRadius: 4 }}
        />
        <button type="submit" style={{ padding: "4px 10px", background: "#238636", color: "#fff", border: "none", borderRadius: 4, cursor: "pointer" }}>
          Add
        </button>
      </form>

      {servers.map((s) => (
        <div key={s.name} style={{ border: `1px solid ${border}`, borderRadius: 6, padding: 8, background: panelBg }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span><Plug size={12} /> <strong>{s.name}</strong> ({s.transport})</span>
            <button
              onClick={() => handleDiscover(s.name)}
              style={{ padding: "2px 8px", background: "#1f6feb", color: "#fff", border: "none", borderRadius: 4, cursor: "pointer", fontSize: 11 }}
            >
              Discover Tools
            </button>
          </div>
          {(tools[s.name] || []).map((t) => (
            <div key={t.name} style={{ marginTop: 6, paddingLeft: 10, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span><code>{t.name}</code> — {t.description}</span>
              <button
                onClick={() => handleTestTool(s.name, t.name)}
                style={{ padding: "2px 6px", background: "transparent", color: text, border: `1px solid ${border}`, borderRadius: 4, cursor: "pointer", fontSize: 11, display: "flex", alignItems: "center", gap: 3 }}
              >
                <Play size={10} /> Test
              </button>
            </div>
          ))}
        </div>
      ))}

      {output && (
        <pre style={{ padding: 8, background: panelBg, border: `1px solid ${border}`, borderRadius: 4, fontSize: 11, whiteSpace: "pre-wrap" }}>
          {output}
        </pre>
      )}
    </div>
  );
}
