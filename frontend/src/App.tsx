import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { getToken } from "./api/client";
import LoginPage     from "./pages/Login";
import DashboardPage from "./pages/Dashboard";
import LoansPage     from "./pages/Loans";
import DQPage        from "./pages/DQReport";
import AdminPage     from "./pages/Admin";
import Layout        from "./components/Layout";

function RequireAuth({ children }: { children: JSX.Element }) {
  return getToken() ? children : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          path="/"
          element={
            <RequireAuth>
              <Layout />
            </RequireAuth>
          }
        >
          <Route index           element={<DashboardPage />} />
          <Route path="loans"    element={<LoansPage />} />
          <Route path="dq"       element={<DQPage />} />
          <Route path="admin"    element={<AdminPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
