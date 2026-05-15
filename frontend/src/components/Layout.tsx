import { useState } from "react";
import { Outlet, NavLink, useNavigate } from "react-router-dom";
import { logout } from "../api/client";

const NAV_LINKS = [
  { to: "/",      label: "Dashboard",    icon: "▦" },
  { to: "/loans", label: "Loans",        icon: "≡" },
  { to: "/dq",    label: "Data Quality", icon: "⚑" },
  { to: "/admin", label: "Admin",        icon: "⚙" },
];

export default function Layout() {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate("/login");
  }

  return (
    <div style={{ display: "flex", minHeight: "100vh" }}>
      {/* ── Mobile hamburger ── */}
      <button
        onClick={() => setOpen(o => !o)}
        style={{
          display: "none",
          position: "fixed", top: 12, left: 12, zIndex: 200,
          background: "#1a1a2e", color: "#fff", border: "none",
          borderRadius: 6, padding: "6px 10px", fontSize: 18, cursor: "pointer",
        }}
        className="hamburger"
        aria-label="Toggle menu"
      >
        ☰
      </button>

      {/* ── Sidebar ── */}
      <aside style={{
        width: 220,
        background: "#1a1a2e",
        color: "#e0e0e0",
        display: "flex",
        flexDirection: "column",
        flexShrink: 0,
        position: "sticky" as const,
        top: 0,
        height: "100vh",
        zIndex: 100,
      }}
        className={`sidebar${open ? " sidebar-open" : ""}`}
      >
        <div style={{ padding: "20px 20px 16px", borderBottom: "1px solid rgba(255,255,255,0.08)" }}>
          <div style={{ fontSize: 15, fontWeight: 600, color: "#fff" }}>📊 LoanPlatform</div>
          <div style={{ fontSize: 11, opacity: 0.5, marginTop: 2 }}>Analytics &amp; DW</div>
        </div>

        <nav style={{ flex: 1, padding: "12px 0" }}>
          {NAV_LINKS.map(({ to, label, icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              onClick={() => setOpen(false)}
              style={({ isActive }) => ({
                display: "flex", alignItems: "center", gap: 10,
                padding: "10px 20px", fontSize: 14, cursor: "pointer",
                color: isActive ? "#fff" : "rgba(255,255,255,0.55)",
                background: isActive ? "rgba(255,255,255,0.1)" : "transparent",
                borderLeft: isActive ? "3px solid #4f9cf9" : "3px solid transparent",
                textDecoration: "none", transition: "all 0.15s",
              })}
            >
              <span>{icon}</span>
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <button
          onClick={handleLogout}
          style={{
            margin: "12px 16px", padding: "9px 16px", border: "none",
            borderRadius: 6, background: "rgba(255,80,80,0.15)", color: "#ff6b6b",
            cursor: "pointer", fontSize: 13,
          }}
        >
          ⏻ Logout
        </button>
      </aside>

      {/* ── Main content ── */}
      <main style={{
        flex: 1,
        overflowY: "auto" as const,
        padding: "clamp(14px, 3vw, 28px)",
        background: "#f5f6fa",
        minWidth: 0,
      }}>
        <Outlet />
      </main>

      {/* ── Inline responsive styles ── */}
      <style>{`
        @media (max-width: 640px) {
          .hamburger { display: block !important; }
          .sidebar {
            position: fixed !important;
            transform: translateX(-100%);
            transition: transform 0.2s ease;
          }
          .sidebar-open {
            transform: translateX(0) !important;
          }
        }
      `}</style>
    </div>
  );
}
