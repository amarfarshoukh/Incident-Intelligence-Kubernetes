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
import LiveMap from "./pages/LiveMap";
import Analytics from "./pages/Analytics";
import Pipeline from "./pages/Pipeline";
import ML from "./pages/ML";
import Admin from "./pages/Admin";
import IntelligenceExplorer from "./pages/IntelligenceExplorer";
import IncidentTimeline from "./pages/IncidentTimeline";
import KnowledgeBase from "./pages/KnowledgeBase";
import DataQuality from "./pages/DataQuality";
import AIAssistant from "./pages/AIAssistant";
import LoginPortal from "./pages/LoginPortal";

function getLocalAuthHint() {
  const keys = [
    "cnrs_auth_token",
    "authToken",
    "token",
    "access_token",
    "cnrs_token",
    "cnrs_user",
    "user",
    "currentUser",
    "admin_user",
  ];

  for (const key of keys) {
    const value = localStorage.getItem(key) || sessionStorage.getItem(key);

    if (
      value &&
      value !== "false" &&
      value !== "null" &&
      value !== "undefined"
    ) {
      return true;
    }
  }

  return false;
}

function ProtectedLayout() {
  const [checking, setChecking] = useState(true);
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    let alive = true;

    async function checkAuth() {
      try {
        if (getLocalAuthHint()) {
          if (alive) {
            setAllowed(true);
            setChecking(false);
          }
          return;
        }

        const res = await fetch("/api/auth/status", {
          method: "GET",
          credentials: "include",
        });

        const json = await res.json().catch(() => ({}));

        const ok =
          res.ok &&
          (
            json.authenticated === true ||
            json.logged_in === true ||
            json.is_authenticated === true ||
            json.success === true
          );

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
          {/* DEFAULT: always open login when localhost:8080 is entered */}
          <Route path="/" element={<Navigate to="/login" replace />} />

          {/* Login page outside layout */}
          <Route path="/login" element={<LoginPortal />} />

          {/* Protected app pages */}
          <Route element={<ProtectedLayout />}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/map" element={<LiveMap />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/pipeline" element={<Pipeline />} />
            <Route path="/ml" element={<ML />} />
            <Route path="/admin" element={<Admin />} />
            <Route path="/intelligence" element={<IntelligenceExplorer />} />
            <Route path="/timeline" element={<IncidentTimeline />} />
            <Route path="/knowledge" element={<KnowledgeBase />} />
            <Route path="/quality" element={<DataQuality />} />
            <Route path="/assistant" element={<AIAssistant />} />
          </Route>

          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    </>
  );
}

export default App;