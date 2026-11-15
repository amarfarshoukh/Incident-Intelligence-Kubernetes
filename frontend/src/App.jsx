import { useEffect, useState } from "react";
import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  Outlet,
} from "react-router-dom";

import MainLayout from "./layouts/MainLayout";

import Dashboard from "./pages/Dashboard";
import Analytics from "./pages/Analytics";
import ML from "./pages/ML";
import LoginPortal from "./pages/LoginPortal";
import LiveMap from "./pages/LiveMap";
import IntelligenceExplorer from "./pages/IntelligenceExplorer";
import apiFetch from "./services/apiFetch";

function ProtectedLayout() {
  const [checking, setChecking] = useState(true);
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    let alive = true;

    async function checkAuth() {
      try {
        const res = await apiFetch("/api/auth/me");

        const json = await res.json().catch(() => ({}));

        const ok = res.ok && json.success === true;

        if (alive) {
          setAllowed(ok);
          setChecking(false);
        }
      } catch {
        if (alive) {
          setAllowed(false);
          setChecking(false);
        }
      }
    }

    checkAuth();

    return () => {
      alive = false;
    };
  }, []);

  if (checking) {
    return (
      <div className="h-screen bg-[#0b0e14] text-slate-300 flex items-center justify-center text-sm">
        Loading secure workspace...
      </div>
    );
  }

  if (!allowed) {
    return <Navigate to="/login" replace />;
  }

  return (
    <MainLayout>
      <Outlet />
    </MainLayout>
  );
}

function App() {
  return (
    <>
      <style>
        {`
          html,
          body,
          #root {
            width: 100%;
            max-width: 100%;
            overflow-x: hidden !important;
            background: #0b0e14;
          }

          body {
            margin: 0;
            scrollbar-width: thin;
            scrollbar-color: #0b0e14 #0b0e14;
          }

          * {
            box-sizing: border-box;
          }

          body::-webkit-scrollbar {
            width: 10px;
            height: 0px;
          }

          body::-webkit-scrollbar-track {
            background: #0b0e14;
          }

          body::-webkit-scrollbar-thumb {
            background: #0b0e14;
            border-radius: 999px;
            border: 2px solid #0b0e14;
          }

          body::-webkit-scrollbar-corner,
          *::-webkit-scrollbar-corner {
            background: #0b0e14;
          }
        `}
      </style>

      <BrowserRouter>
        <Routes>
          {/* Start with the existing login portal. */}
          <Route path="/" element={<Navigate to="/login" replace />} />

          {/* Login page outside layout */}
          <Route path="/login" element={<LoginPortal />} />

          {/* Protected app pages */}
          <Route element={<ProtectedLayout />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/ml" element={<ML />} />
            <Route path="/live-map" element={<LiveMap />} />
            <Route path="/incidents" element={<IntelligenceExplorer />} />
          </Route>

          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    </>
  );
}

export default App;
