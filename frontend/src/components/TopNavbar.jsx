import { useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { BarChart3, ChevronDown, Cpu, LayoutDashboard, LogOut, User, UserPlus, X, Map, Search } from "lucide-react";
import apiFetch from "../services/apiFetch";

const navItems = [
  { name: "Dashboard", icon: LayoutDashboard, path: "/dashboard" },
  { name: "Analytics", icon: BarChart3, path: "/analytics" },
  { name: "Live Map", icon: Map, path: "/live-map" },
  { name: "Incident Explorer", icon: Search, path: "/incidents" },
  { name: "ML Pipeline", icon: Cpu, path: "/ml" },
];

function UserRequests({ onClose }) {
  const [users, setUsers] = useState([]);
  const [requests, setRequests] = useState([]);
  const [message, setMessage] = useState("");

  async function load() {
    try {
      const [usersResponse, requestsResponse] = await Promise.all([
        apiFetch("/api/auth/users"),
        apiFetch("/api/auth/password-reset-requests"),
      ]);
      if (!usersResponse.ok || !requestsResponse.ok) throw new Error("Could not load account requests.");
      setUsers((await usersResponse.json()).users || []);
      setRequests((await requestsResponse.json()).items || []);
    } catch (error) {
      setMessage(error.message);
    }
  }

  useEffect(() => { load(); }, []);

  async function approve(id) {
    try {
      const response = await apiFetch(`/api/auth/users/${id}/approve`, { method: "POST" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Approval failed.");
      setMessage("Account approved.");
      load();
    } catch (error) {
      setMessage(error.message);
    }
  }

  async function resetPassword(user) {
    const newPassword = window.prompt(`New password for ${user.email} (at least 8 characters):`);
    if (newPassword === null) return;
    try {
      const response = await apiFetch(`/api/auth/users/${user.id}/reset-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ new_password: newPassword, confirm_password: newPassword }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Reset failed.");
      setMessage("Password updated. The user can sign in with the new password.");
      load();
    } catch (error) {
      setMessage(error.message);
    }
  }

  return (
    <div className="fixed inset-0 z-[10000] bg-black/70 flex items-center justify-center p-4">
      <div className="bg-[#0b0e14] border border-[#2b3444] rounded-2xl w-full max-w-lg max-h-[85vh] overflow-y-auto p-5 text-sm text-white">
        <div className="flex items-center justify-between mb-4">
          <h2 className="font-bold">Account requests</h2>
          <button onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        {message && <p className="text-blue-300 mb-3">{message}</p>}
        <h3 className="text-slate-400 text-xs uppercase mb-2">Awaiting approval</h3>
        {users.filter((user) => !user.is_approved).length === 0 && <p className="text-slate-500 mb-4">No pending accounts.</p>}
        {users.filter((user) => !user.is_approved).map((user) => (
          <div key={user.id} className="flex items-center justify-between gap-3 border-b border-[#2b3444] py-2">
            <span className="truncate">{user.name} · {user.email}</span>
            <button onClick={() => approve(user.id)} className="bg-blue-600 rounded px-3 py-1">Approve</button>
          </div>
        ))}
        <h3 className="text-slate-400 text-xs uppercase mt-5 mb-2">Password reset requests</h3>
        {requests.length === 0 && <p className="text-slate-500">No pending reset requests.</p>}
        {requests.map((request) => {
          const user = users.find((item) => item.email === request.email);
          return <div key={request.id} className="flex items-center justify-between gap-3 border-b border-[#2b3444] py-2">
            <span className="truncate">{request.email}</span>
            {user && <button onClick={() => resetPassword(user)} className="bg-blue-600 rounded px-3 py-1">Reset</button>}
          </div>;
        })}
      </div>
    </div>
  );
}

export default function TopNavbar() {
  const navigate = useNavigate();
  const [user, setUser] = useState(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [requestsOpen, setRequestsOpen] = useState(false);

  useEffect(() => {
    apiFetch("/api/auth/me").then((response) => response.json()).then((data) => {
      if (data.success) setUser(data.user);
    }).catch(() => {});
  }, []);

  async function logout() {
    try { await apiFetch("/api/auth/logout", { method: "POST" }); } catch { /* clear local login below */ }
    localStorage.removeItem("cnrs_auth_token");
    localStorage.removeItem("cnrs_user");
    navigate("/login", { replace: true });
  }

  return (
    <header className="min-h-14 bg-[#0b0e14] border-b border-[#2b3444] flex flex-wrap items-center justify-between px-2 relative z-[9000]">
      <div className="flex items-center gap-1 shrink-0">
        <img src="/cnrs-logo.png" alt="CNRS" className="w-16 h-10 object-contain" />
        <div>
          <h1 className="text-white text-sm font-semibold">Operational Intelligence Platform</h1>
          <p className="text-xs text-slate-400">National Center for Remote Sensing, CNRS-L</p>
        </div>
      </div>
      <nav className="flex items-center gap-0 flex-none sm:flex-1 justify-start sm:justify-center min-w-0 overflow-x-auto order-3 w-full sm:order-none sm:w-auto">
        {navItems.map((item) => {
          const Icon = item.icon;
          return <NavLink key={item.name} to={item.path} className={({ isActive }) => `flex items-center gap-2 px-3 py-2 rounded-lg text-[13px] font-medium whitespace-nowrap transition ${isActive ? "bg-blue-600 text-white" : "text-slate-400 hover:text-white hover:bg-[#111827]"}`}>
            <Icon size={15} />{item.name}
          </NavLink>;
        })}
      </nav>
      <div className="relative ml-auto shrink-0">
        <button onClick={() => setMenuOpen(!menuOpen)} className="flex items-center gap-2 hover:bg-[#111827] rounded-xl px-2 py-1 transition">
          <div className="w-8 h-8 rounded-full bg-[#1a1f29] border border-[#2b3444] flex items-center justify-center text-slate-400"><User size={14} /></div>
          <div className="leading-[1.15] text-left min-w-[76px] max-w-[110px]">
            <div className="text-white text-xs font-semibold truncate">{user?.name || "User"}</div>
            <div className="text-slate-500 text-[10px] truncate">{user?.level_label || ""}</div>
          </div>
          <ChevronDown size={14} className="text-slate-500" />
        </button>
        {menuOpen && <div className="absolute right-0 top-11 w-56 bg-[#0b0e14] border border-[#2b3444] rounded-2xl shadow-2xl overflow-hidden z-[9999]">
          <div className="px-4 py-3 border-b border-[#2b3444] text-slate-300 text-xs truncate">{user?.email}</div>
          {user?.privilege_level === 1 && <button onClick={() => { setMenuOpen(false); setRequestsOpen(true); }} className="w-full px-4 py-3 text-left text-orange-300 hover:bg-[#111827] text-xs flex items-center gap-2"><UserPlus size={14} />Account requests</button>}
          <button onClick={logout} className="w-full px-4 py-3 text-left text-red-400 hover:bg-[#111827] text-xs flex items-center gap-2"><LogOut size={14} />Logout</button>
        </div>}
      </div>
      {requestsOpen && <UserRequests onClose={() => setRequestsOpen(false)} />}
    </header>
  );
}
