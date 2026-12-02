import { Check, X, RotateCcw } from "lucide-react";
import type { FileChangeProposal } from "../types";

interface Props {
  proposals: FileChangeProposal[];
  checkpoints: Record<string, string>;
  onApprove: (changeId: string) => void;
  onReject: (changeId: string) => void;
  onRollback: (changeId: string, checkpointId: string) => void;
  border: string;
  panelBg: string;
}

export function DiffApprovalPanel({
  proposals,
  checkpoints,
  onApprove,
  onReject,
  onRollback,
  border,
  panelBg,
}: Props) {
  if (proposals.length === 0) {
    return (
      <div style={{ padding: 16, fontSize: 13, opacity: 0.7 }}>
        No pending file change proposals. Use the Agent to propose edits.
      </div>
    );
  }

  return (
    <div style={{ padding: 12, overflowY: "auto", height: "100%", display: "flex", flexDirection: "column", gap: 12 }}>
      {proposals.map((p) => {
        const cpId = checkpoints[p.change_id];
        return (
          <div key={p.change_id} style={{ border: `1px solid ${border}`, borderRadius: 6, background: panelBg }}>
            <div
              style={{
                padding: "6px 10px",
                borderBottom: `1px solid ${border}`,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                fontSize: 12,
              }}
            >
              <span>
                <strong>{p.path}</strong> ({p.is_new_file ? "new" : "modified"}) — <em>{p.status}</em>
              </span>
              <div style={{ display: "flex", gap: 6 }}>
                {p.status === "pending" && (
                  <>
                    <button
                      onClick={() => onApprove(p.change_id)}
                      style={{ background: "#238636", color: "#fff", border: "none", borderRadius: 4, padding: "3px 8px", cursor: "pointer", display: "flex", alignItems: "center", gap: 4 }}
                    >
                      <Check size={12} /> Approve
                    </button>
                    <button
                      onClick={() => onReject(p.change_id)}
                      style={{ background: "#da3633", color: "#fff", border: "none", borderRadius: 4, padding: "3px 8px", cursor: "pointer", display: "flex", alignItems: "center", gap: 4 }}
                    >
                      <X size={12} /> Reject
                    </button>
                  </>
                )}
                {p.status === "approved" && cpId && (
                  <button
                    onClick={() => onRollback(p.change_id, cpId)}
                    style={{ background: "#9e6a03", color: "#fff", border: "none", borderRadius: 4, padding: "3px 8px", cursor: "pointer", display: "flex", alignItems: "center", gap: 4 }}
                  >
                    <RotateCcw size={12} /> Rollback
                  </button>
                )}
              </div>
            </div>
            <pre style={{ padding: 10, fontSize: 11, fontFamily: "monospace", overflowX: "auto", margin: 0 }}>
              {p.diff || p.new_content}
            </pre>
          </div>
        );
      })}
    </div>
  );
}
