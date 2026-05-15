import { useEffect, useState } from "react";
import { getLoans, type Loan } from "../api/client";

const fmt = (n: number) => new Intl.NumberFormat("tr-TR").format(Math.round(n));

const DPD_BADGE = (dpd: number) => {
  const bg = dpd === 0 ? "#d1fae5" : dpd <= 30 ? "#fef3c7" : "#fee2e2";
  const fg = dpd === 0 ? "#065f46" : dpd <= 30 ? "#92400e" : "#991b1b";
  return { background: bg, color: fg, padding: "2px 8px", borderRadius: 10, fontSize: 11, fontWeight: 500 };
};

export default function LoansPage() {
  const [loans,   setLoans]   = useState<Loan[]>([]);
  const [page,    setPage]    = useState(1);
  const [segment, setSegment] = useState<"all" | "retail" | "commercial">("all");
  const [loading, setLoading] = useState(false);
  const [error,   setError]   = useState("");

  useEffect(() => {
    setLoading(true);
    getLoans(segment, page, 50)
      .then(r => { setLoans(r.data); setError(""); })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false));
  }, [page, segment]);

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
        <h2 style={{ fontSize: 20, fontWeight: 600 }}>Loan Portfolio</h2>
        <div style={{ display: "flex", gap: 8 }}>
          {(["all", "retail", "commercial"] as const).map(s => (
            <button
              key={s}
              onClick={() => { setSegment(s); setPage(1); }}
              style={{
                padding: "6px 14px", borderRadius: 6, fontSize: 13, cursor: "pointer",
                border: "1px solid #ddd",
                background: segment === s ? "#2563eb" : "#fff",
                color: segment === s ? "#fff" : "#555",
              }}
            >
              {s.charAt(0).toUpperCase() + s.slice(1)}
            </button>
          ))}
        </div>
      </div>

      {error && <div style={{ color: "#dc2626", padding: "10px 14px", background: "#fff0f0", borderRadius: 6, marginBottom: 16 }}>{error}</div>}

      <div style={{ background: "#fff", borderRadius: 10, boxShadow: "0 1px 4px rgba(0,0,0,0.06)", overflow: "hidden" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
          <thead>
            <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb" }}>
              {["Loan Number", "Customer", "Segment", "Original Amount", "Outstanding", "Rate", "DPD", "Installments"].map(h => (
                <th key={h} style={{ padding: "10px 14px", textAlign: "left", fontSize: 11, fontWeight: 600, color: "#6b7280", whiteSpace: "nowrap" }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={8} style={{ padding: 40, textAlign: "center", color: "#aaa" }}>Loading…</td></tr>
            ) : loans.length === 0 ? (
              <tr><td colSpan={8} style={{ padding: 40, textAlign: "center", color: "#aaa" }}>No loans found</td></tr>
            ) : loans.map((l, i) => (
              <tr key={l.loan_account_number} style={{ borderBottom: "1px solid #f3f4f6", background: i % 2 === 0 ? "#fff" : "#fafafa" }}>
                <td style={{ padding: "9px 14px", fontFamily: "monospace", fontSize: 12 }}>{l.loan_account_number}</td>
                <td style={{ padding: "9px 14px", color: "#555" }}>{l.customer_id}</td>
                <td style={{ padding: "9px 14px" }}>
                  <span style={{ padding: "2px 8px", borderRadius: 10, fontSize: 11, fontWeight: 500,
                    background: l.loan_segment === "retail" ? "#dbeafe" : "#fef3c7",
                    color: l.loan_segment === "retail" ? "#1e40af" : "#92400e" }}>
                    {l.loan_segment}
                  </span>
                </td>
                <td style={{ padding: "9px 14px", textAlign: "right" }}>₺{fmt(l.original_loan_amount)}</td>
                <td style={{ padding: "9px 14px", textAlign: "right" }}>₺{fmt(l.outstanding_principal_balance)}</td>
                <td style={{ padding: "9px 14px", textAlign: "right" }}>{l.nominal_interest_rate.toFixed(2)}%</td>
                <td style={{ padding: "9px 14px" }}><span style={DPD_BADGE(l.days_past_due)}>{l.days_past_due}</span></td>
                <td style={{ padding: "9px 14px", textAlign: "center" }}>{l.paid_installment_count}/{l.total_installment_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 16 }}>
        <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page === 1}
          style={{ padding: "6px 16px", borderRadius: 6, border: "1px solid #ddd", background: "#fff", cursor: page === 1 ? "not-allowed" : "pointer", color: page === 1 ? "#ccc" : "#555" }}>
          ← Prev
        </button>
        <span style={{ padding: "6px 12px", fontSize: 13, color: "#888" }}>Page {page}</span>
        <button onClick={() => setPage(p => p + 1)} disabled={loans.length < 50}
          style={{ padding: "6px 16px", borderRadius: 6, border: "1px solid #ddd", background: "#fff", cursor: loans.length < 50 ? "not-allowed" : "pointer", color: loans.length < 50 ? "#ccc" : "#555" }}>
          Next →
        </button>
      </div>
    </div>
  );
}
