import { useState } from "react";
import { Search, Database } from "lucide-react";
import { api } from "../services/api";
import type { RetrievedContext } from "../types";

interface Props {
  projectId: number | null;
  border: string;
  panelBg: string;
  bg: string;
  text: string;
}

export function ContextSourcesPanel({ projectId, border, panelBg, bg, text }: Props) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<RetrievedContext[]>([]);
  const [status, setStatus] = useState("");

  const handleIndex = async () => {
    if (!projectId) return;
    const res = await api.indexContext(projectId);
    setStatus(`Indexed ${res.chunks} chunks`);
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId || !query.trim()) return;
    try {
      const hits = await api.searchContext(projectId, query.trim());
      setResults(hits);
      setStatus(`Found ${hits.length} sources`);
    } catch (err) {
      setStatus(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div style={{ padding: 12, overflowY: "auto", height: "100%", fontSize: 12, display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ display: "flex", gap: 6 }}>
        <button
          onClick={handleIndex}
          disabled={!projectId}
          style={{ padding: "4px 10px", background: "#238636", color: "#fff", border: "none", borderRadius: 4, cursor: projectId ? "pointer" : "not-allowed", display: "flex", alignItems: "center", gap: 4 }}
        >
          <Database size={12} /> Index Project
        </button>
        <form onSubmit={handleSearch} style={{ flex: 1, display: "flex", gap: 6 }}>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search codebase context..."
            disabled={!projectId}
            style={{ flex: 1, padding: "4px 8px", background: bg, color: text, border: `1px solid ${border}`, borderRadius: 4 }}
          />
          <button type="submit" disabled={!projectId} style={{ padding: "4px 10px", background: "#1f6feb", color: "#fff", border: "none", borderRadius: 4, cursor: "pointer", display: "flex", alignItems: "center", gap: 4 }}>
            <Search size={12} /> Search
          </button>
        </form>
      </div>
      {status && <div style={{ opacity: 0.75 }}>{status}</div>}
      {results.map((r) => (
        <div key={r.chunk.chunk_id} style={{ border: `1px solid ${border}`, borderRadius: 6, padding: 8, background: panelBg }}>
          <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
            <strong>{r.chunk.file_path}:{r.chunk.start_line}-{r.chunk.end_line}</strong>
            <span style={{ opacity: 0.75 }}>score: {r.score} ({r.sources.join("+")})</span>
          </div>
          <pre style={{ margin: 0, fontSize: 11, fontFamily: "monospace", whiteSpace: "pre-wrap" }}>
            {r.chunk.content.slice(0, 400)}
          </pre>
        </div>
      ))}
    </div>
  );
}
