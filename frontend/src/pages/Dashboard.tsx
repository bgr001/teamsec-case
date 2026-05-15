import { useEffect, useState } from "react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, PieChart, Pie, Cell,
} from "recharts";
import {
  getPortfolioSummary, getDelinquency,
  type PortfolioSummary, type DelinquencyRow,
} from "../api/client";

const fmt  = (n: number) => new Intl.NumberFormat("tr-TR").format(Math.round(n));
const fmtM = (n: number) => `₺${(n / 1_000_000).toFixed(1)}M`;

const C = { blue: "#2563eb", teal: "#059669", amber: "#d97706", red: "#dc2626", gray: "#6b7280" };

const dpdColor = (b: string) =>
  b === "Current" ? C.teal : b.startsWith("1-") || b.startsWith("31-") ? C.amber : C.red;

function KpiCard({ label, value, sub, color }: { label: string; value: string; sub?: string; color?: string }) {
  return (
    <div style={{
      background: "#fff", borderRadius: 10, padding: "16px 20px",
      boxShadow: "0 1px 4px rgba(0,0,0,0.06)", minWidth: 0,
    }}>
      <p style={{ fontSize: 12, color: "#888", margin: "0 0 4px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{label}</p>
      <p style={{ fontSize: "clamp(18px,3vw,24px)", fontWeight: 600, margin: "0 0 2px", color: color ?? "#1a1a2e" }}>{value}</p>
      {sub && <p style={{ fontSize: 11, color: "#aaa", margin: 0 }}>{sub}</p>}
    </div>
  );
}

const TT = ({ active, payload, label }: any) => {
  if (!active || !payload?.length) return null;
  return (
    <div style={{ background: "#fff", border: "1px solid #e5e7eb", borderRadius: 8, padding: "8px 12px", fontSize: 12 }}>
      <p style={{ margin: "0 0 4px", fontWeight: 500 }}>{label}</p>
      {payload.map((p: any, i: number) => (
        <p key={i} style={{ margin: 0, color: p.color ?? "#333" }}>{p.name}: {fmt(p.value)}</p>
      ))}
    </div>
  );
};

export default function DashboardPage() {
  const [summary, setSummary] = useState<PortfolioSummary | null>(null);
  const [dpd,     setDpd]     = useState<DelinquencyRow[]>([]);
  const [error,   setError]   = useState("");

  useEffect(() => {
    Promise.all([getPortfolioSummary(), getDelinquency()])
      .then(([s, d]) => { setSummary(s); setDpd(d); })
      .catch(e => setError(e.message));
  }, []);

  if (error)   return <div style={{ color: C.red, padding: 20 }}>Error: {error}</div>;
  if (!summary) return <div style={{ padding: 20, color: "#888" }}>Loading…</div>;

  const commDpd = dpd.filter(d => d.loan_segment === "commercial");
  const pieSeg  = [
    { name: "Retail",     value: summary.retail_loans,     color: C.blue  },
    { name: "Commercial", value: summary.commercial_loans, color: C.amber },
  ];

  return (
    <div>
      <h2 style={{ fontSize: "clamp(16px,3vw,20px)", fontWeight: 600, marginBottom: 20 }}>Portfolio Overview</h2>

      {/* KPI grid — fluid columns */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 12, marginBottom: 24 }}>
        <KpiCard label="Total Loans"       value={fmt(summary.total_loans)}        sub="Retail + Commercial" />
        <KpiCard label="Total Origination" value={fmtM(summary.total_origination)} sub="Gross disbursed" />
        <KpiCard label="Outstanding"       value={fmtM(summary.total_outstanding)} sub="Principal balance" />
        <KpiCard label="Delinquency Rate"
          value={`${(summary.delinquency_rate * 100).toFixed(1)}%`}
          sub={`${fmt(summary.delinquent_loans)} loans`}
          color={summary.delinquency_rate > 0.1 ? C.amber : C.teal} />
        <KpiCard label="Retail Avg Rate"
          value={`${summary.avg_interest_rate_retail?.toFixed(2) ?? "—"}%`} color={C.blue} />
        <KpiCard label="Commercial Avg Rate"
          value={`${summary.avg_interest_rate_commercial?.toFixed(2) ?? "—"}%`} color={C.amber} />
      </div>

      {/* Charts — stack on small screens */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 16 }}>
        <div style={{ background: "#fff", borderRadius: 10, padding: "20px 24px", boxShadow: "0 1px 4px rgba(0,0,0,0.06)" }}>
          <p style={{ fontSize: 12, fontWeight: 600, color: "#888", marginBottom: 14, textTransform: "uppercase", letterSpacing: "0.05em" }}>
            Commercial DPD Aging
          </p>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={commDpd} margin={{ top: 4, right: 8, left: -10, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(0,0,0,0.06)" />
              <XAxis dataKey="bucket" tick={{ fontSize: 10 }} />
              <YAxis tick={{ fontSize: 10 }} />
              <Tooltip content={<TT />} />
              <Bar dataKey="loan_count" name="Loans" radius={[4, 4, 0, 0]}>
                {commDpd.map((d, i) => <Cell key={i} fill={dpdColor(d.bucket)} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div style={{ background: "#fff", borderRadius: 10, padding: "20px 24px", boxShadow: "0 1px 4px rgba(0,0,0,0.06)" }}>
          <p style={{ fontSize: 12, fontWeight: 600, color: "#888", marginBottom: 14, textTransform: "uppercase", letterSpacing: "0.05em" }}>
            Loan Segment Mix
          </p>
          <ResponsiveContainer width="100%" height={150}>
            <PieChart>
              <Pie data={pieSeg} dataKey="value" cx="50%" cy="50%" innerRadius={40} outerRadius={65} paddingAngle={3}>
                {pieSeg.map((e, i) => <Cell key={i} fill={e.color} />)}
              </Pie>
              <Tooltip formatter={(v: number) => fmt(v)} />
            </PieChart>
          </ResponsiveContainer>
          <div style={{ fontSize: 11, color: "#888", marginTop: 8 }}>
            {pieSeg.map((e, i) => (
              <div key={i} style={{ display: "flex", justifyContent: "space-between", padding: "2px 0" }}>
                <span>
                  <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: e.color, marginRight: 6 }} />
                  {e.name}
                </span>
                <span style={{ fontWeight: 500, color: "#1a1a2e" }}>{fmt(e.value)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
