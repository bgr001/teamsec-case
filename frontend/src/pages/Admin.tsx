import { useEffect, useState } from "react";
import { listUsers, createUser, deleteUser, type UserSummary } from "../api/client";

const ROLE_STYLE: Record<string, React.CSSProperties> = {
  admin:      { background: "#fee2e2", color: "#991b1b" },
  normaluser: { background: "#dbeafe", color: "#1e40af" },
  guest:      { background: "#f3f4f6", color: "#6b7280" },
};

export default function AdminPage() {
  const [users,    setUsers]    = useState<UserSummary[]>([]);
  const [loading,  setLoading]  = useState(true);
  const [error,    setError]    = useState("");
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ username: "", password: "", role: "guest" as UserSummary["role"] });
  const [creating, setCreating] = useState(false);

  function loadUsers() {
    setLoading(true);
    listUsers()
      .then(setUsers)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false));
  }

  useEffect(loadUsers, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setCreating(true);
    try {
      await createUser(form.username, form.password, form.role);
      setShowForm(false);
      setForm({ username: "", password: "", role: "guest" });
      loadUsers();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
  }

  async function handleDelete(id: string, username: string) {
    if (!confirm(`Delete user "${username}"?`)) return;
    try {
      await deleteUser(id);
      loadUsers();
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
        <h2 style={{ fontSize: 20, fontWeight: 600 }}>User Management</h2>
        <button
          onClick={() => setShowForm(v => !v)}
          style={{ padding: "8px 18px", background: "#2563eb", color: "#fff", border: "none", borderRadius: 7, cursor: "pointer", fontSize: 13 }}
        >
          {showForm ? "Cancel" : "+ New User"}
        </button>
      </div>

      {error && (
        <div style={{ color: "#dc2626", padding: "10px 14px", background: "#fff0f0", borderRadius: 6, marginBottom: 16 }}>
          {error} <button onClick={() => setError("")} style={{ marginLeft: 8, border: "none", background: "none", cursor: "pointer", color: "#dc2626" }}>✕</button>
        </div>
      )}

      {showForm && (
        <div style={{ background: "#fff", borderRadius: 10, padding: 20, boxShadow: "0 1px 4px rgba(0,0,0,0.06)", marginBottom: 20 }}>
          <h3 style={{ fontSize: 15, fontWeight: 500, marginBottom: 16 }}>Create New User</h3>
          <form onSubmit={handleCreate} style={{ display: "flex", gap: 12, alignItems: "flex-end", flexWrap: "wrap" }}>
            <div>
              <label style={labelStyle}>Username</label>
              <input value={form.username} onChange={e => setForm(f => ({ ...f, username: e.target.value }))}
                required minLength={3} style={inputStyle} placeholder="analyst2" />
            </div>
            <div>
              <label style={labelStyle}>Password</label>
              <input type="password" value={form.password} onChange={e => setForm(f => ({ ...f, password: e.target.value }))}
                required minLength={8} style={inputStyle} placeholder="Min 8 chars" />
            </div>
            <div>
              <label style={labelStyle}>Role</label>
              <select value={form.role} onChange={e => setForm(f => ({ ...f, role: e.target.value as any }))} style={inputStyle}>
                <option value="admin">Admin</option>
                <option value="normaluser">NormalUser</option>
                <option value="guest">Guest</option>
              </select>
            </div>
            <button type="submit" disabled={creating}
              style={{ padding: "9px 20px", background: "#059669", color: "#fff", border: "none", borderRadius: 6, cursor: "pointer", fontSize: 13 }}>
              {creating ? "Creating…" : "Create"}
            </button>
          </form>
        </div>
      )}

      <div style={{ background: "#fff", borderRadius: 10, boxShadow: "0 1px 4px rgba(0,0,0,0.06)", overflow: "hidden" }}>
        {loading ? (
          <div style={{ padding: 40, textAlign: "center", color: "#aaa" }}>Loading…</div>
        ) : (
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <thead>
              <tr style={{ background: "#f9fafb", borderBottom: "1px solid #e5e7eb" }}>
                {["Username", "Role", "Created At", "Actions"].map(h => (
                  <th key={h} style={{ padding: "10px 16px", textAlign: "left", fontSize: 11, fontWeight: 600, color: "#6b7280" }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {users.map((u, i) => (
                <tr key={u.id} style={{ borderBottom: "1px solid #f3f4f6", background: i % 2 === 0 ? "#fff" : "#fafafa" }}>
                  <td style={{ padding: "11px 16px", fontWeight: 500 }}>{u.username}</td>
                  <td style={{ padding: "11px 16px" }}>
                    <span style={{ ...ROLE_STYLE[u.role], padding: "3px 10px", borderRadius: 10, fontSize: 11, fontWeight: 600 }}>
                      {u.role}
                    </span>
                  </td>
                  <td style={{ padding: "11px 16px", color: "#888" }}>
                    {new Date(u.created_at).toLocaleDateString("tr-TR")}
                  </td>
                  <td style={{ padding: "11px 16px" }}>
                    <button
                      onClick={() => handleDelete(u.id, u.username)}
                      style={{ padding: "4px 12px", background: "#fee2e2", color: "#991b1b", border: "none", borderRadius: 5, cursor: "pointer", fontSize: 12 }}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div style={{ marginTop: 16, padding: "12px 16px", background: "#fffbeb", borderRadius: 8, fontSize: 12, color: "#92400e" }}>
        ⚠️ This page is visible to Admin role only. NormalUser and Guest roles receive a 403 on /api/admin/*.
      </div>
    </div>
  );
}

const labelStyle: React.CSSProperties = { display: "block", fontSize: 11, fontWeight: 500, color: "#555", marginBottom: 4 };
const inputStyle: React.CSSProperties = { padding: "8px 12px", borderRadius: 6, border: "1px solid #ddd", fontSize: 13, outline: "none" };
