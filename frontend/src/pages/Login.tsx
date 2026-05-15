import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { login } from "../api/client";

export default function LoginPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error,    setError]    = useState("");
  const [loading,  setLoading]  = useState(false);
  const navigate = useNavigate();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(username, password);
      navigate("/");
    } catch (err: any) {
      setError(err.message ?? "Login failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div style={{
      minHeight: "100vh", display: "flex", alignItems: "center",
      justifyContent: "center", background: "#f5f6fa",
    }}>
      <div style={{
        background: "#fff", borderRadius: 12, padding: "40px 48px",
        boxShadow: "0 4px 24px rgba(0,0,0,0.08)", width: 360,
      }}>
        <h1 style={{ fontSize: 22, fontWeight: 600, marginBottom: 4 }}>📊 LoanPlatform</h1>
        <p style={{ fontSize: 13, color: "#888", marginBottom: 28 }}>Analytics & Data Warehouse</p>

        {error && (
          <div style={{
            background: "#fff0f0", border: "1px solid #ffcccc",
            borderRadius: 6, padding: "10px 14px", marginBottom: 16,
            fontSize: 13, color: "#cc3333",
          }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <label style={{ fontSize: 12, fontWeight: 500, color: "#555" }}>Username</label>
          <input
            value={username}
            onChange={e => setUsername(e.target.value)}
            required
            style={inputStyle}
            placeholder="admin"
            autoFocus
          />

          <label style={{ fontSize: 12, fontWeight: 500, color: "#555", marginTop: 14, display: "block" }}>Password</label>
          <input
            type="password"
            value={password}
            onChange={e => setPassword(e.target.value)}
            required
            style={inputStyle}
            placeholder="••••••••"
          />

          <button
            type="submit"
            disabled={loading}
            style={{
              width: "100%", marginTop: 24, padding: "11px 0",
              background: loading ? "#ccc" : "#2563eb",
              color: "#fff", border: "none", borderRadius: 7,
              fontSize: 14, fontWeight: 500, cursor: loading ? "not-allowed" : "pointer",
            }}
          >
            {loading ? "Signing in…" : "Sign In"}
          </button>
        </form>

        <p style={{ fontSize: 11, color: "#aaa", marginTop: 20, textAlign: "center" }}>
          Roles: admin / analyst (normaluser) / auditor (guest)
        </p>
      </div>
    </div>
  );
}

const inputStyle: React.CSSProperties = {
  display: "block", width: "100%", marginTop: 6,
  padding: "9px 12px", borderRadius: 6,
  border: "1px solid #ddd", fontSize: 14, outline: "none",
};
