import { useEffect, useState } from "react";
import { getDqReport, type DqIssue } from "../api/client";

const SEVERITY_STYLE: Record<string, React.CSSProperties> = {
  high:   { background: "#fee2e2", color: "#991b1b" },
  medium: { background: "#fef3c7", color: "#92400e" },
  low:    { background: "#dbeafe", color: "#1e40af" },
  info:   { background: "#f3f4f6", color: "#6b7280" },
};

const fmt = (n: number) => new Intl.NumberFormat("tr-TR").format(n);

export default function DQPage() {
  const [issues,  setIssues]  = useState<DqIssue[]>([]);
  const [loading, setLoading] = useState(true);
  const [error,   setError]   = useState("");

  useEffect(() => {
    getDqReport()
      .then(setIssues)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  const critical = issues.filter(i => i.severity === "high"   && i.affected_count > 0).length;
  const medium   = issues.filter(i => i.severity === "medium" && i.affected_count > 0).length;
  const low      = issues.filter(i => i.severity === "low"    && i.affected_count > 0).length;

  return (
    <div>
      <h2 style={{ fontSize: 20, fontWeight: 600, marginBottom: 20 }}>Data Quality Report</h2>

      {error && <div style={{ color: "#dc2626", padding: "10px 14px", background: "#fff0f0", borderRadius: 6, marginBottom: 16 }}>{error}</div>}

      {/* Summary badges */}
      <div style={{ display: "flex", gap: 12, marginBottom: 24 }}>
        {[
          { label: "Critical", count: critical, style: SEVERITY_STYLE.high },
          { label: "Medium",   count: medium,   style: SEVERITY_STYLE.medium },
          { label: "Low",      count: low,       style: SEVERITY_STYLE.low },
        ].map(({ label, count, style }) => (
          <div key={label} style={{ ...style, borderRadius: 8, padding: "12px 20px", fontWeight: 500 }}>
            <p style={{ fontSize: 22, fontWeight: 700, margin: 0 }}>{count}</p>
            <p style={{ fontSize: 12, margin: 0, opacity: 0.8 }}>{label} issues</p>
          </div>
        ))}
      </div>

      <div style={{ background: "#fff", borderRadius: 10, boxShadow: "0 1px 4px rgba(0,0,0,0.06)", overflow: "hidden" }}>
        {loading ? (
          <div style={{ padding: 40, textAlign: "center", color: "#aaa" }}>Loading…</div>
        ) : issues.length === 0 ? (
          <div style={{ padding: 40, textAlign: "center", color: "#aaa" }}>No DQ issues found</div>
        ) : issues.map((issue, i) => (
          <div key={i} style={{
            padding: "16px 20px",
            borderBottom: i < issues.length - 1 ? "1px solid #f3f4f6" : "none",
            display: "flex", alignItems: "flex-start", gap: 14,
          }}>
            <span style={{
              ...SEVERITY_STYLE[issue.severity],
              padding: "3px 10px", borderRadius: 12, fontSize: 11, fontWeight: 600,
              minWidth: 64, textAlign: "center", flexShrink: 0, marginTop: 2,
            }}>
              {issue.severity.toUpperCase()}
            </span>
            <div style={{ flex: 1 }}>
              <div style={{ display: "flex", alignItems: "baseline", gap: 10, marginBottom: 4 }}>
                <span style={{ fontWeight: 500, fontSize: 14 }}>{issue.check_name.replace(/_/g, " ")}</span>
                <span style={{ fontSize: 11, padding: "1px 7px", borderRadius: 8, background: "#f3f4f6", color: "#6b7280" }}>
                  {issue.segment}
                </span>
              </div>
              <p style={{ fontSize: 13, color: "#555", margin: "0 0 6px", lineHeight: 1.5 }}>{issue.description}</p>
              <div style={{ display: "flex", gap: 20, fontSize: 12, color: "#888" }}>
                <span>Affected: <strong style={{ color: "#1a1a2e" }}>{fmt(issue.affected_count)}</strong> of {fmt(issue.total_count)}</span>
                <span>Rate: <strong style={{ color: issue.pct_affected > 10 ? "#dc2626" : "#1a1a2e" }}>{issue.pct_affected.toFixed(1)}%</strong></span>
              </div>
            </div>
            {/* Progress bar */}
            <div style={{ width: 80, flexShrink: 0 }}>
              <div style={{ background: "#f3f4f6", borderRadius: 4, height: 6, overflow: "hidden" }}>
                <div style={{
                  height: "100%", borderRadius: 4,
                  width: `${Math.min(issue.pct_affected, 100)}%`,
                  background: SEVERITY_STYLE[issue.severity].color ?? "#888",
                }} />
              </div>
              <p style={{ fontSize: 10, color: "#aaa", marginTop: 3, textAlign: "right" }}>
                {issue.pct_affected.toFixed(1)}%
              </p>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
