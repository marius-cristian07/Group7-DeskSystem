import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./context/AuthContext.jsx";
import DashboardPage from "./pages/DashboardPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import MyDeskPage from "./pages/MyDeskPage.jsx";

export default function App() {
  const { user, loading, logout } = useAuth();

  if (loading) return <p className="page-message">Loading…</p>;

  return (
    <>
      <header className="app-header">
        <h1>Smart Office Desks</h1>
        {user && (
          <nav className="app-user">
            <NavLink to="/dashboard">Dashboard</NavLink>
            <NavLink to="/my-desk">My desk</NavLink>
          </nav>
        )}
        {user && (
          <div className="app-user">
            <span>
              {user.name} ({user.role})
            </span>
            <button type="button" onClick={logout}>
              Log out
            </button>
          </div>
        )}
      </header>
      <Routes>
        <Route path="/login" element={user ? <Navigate to="/dashboard" replace /> : <LoginPage />} />
        <Route
          path="/dashboard"
          element={user ? <DashboardPage user={user} /> : <Navigate to="/login" replace />}
        />
        <Route
          path="/my-desk"
          element={user ? <MyDeskPage user={user} /> : <Navigate to="/login" replace />}
        />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </>
  );
}
