import { NavLink, useNavigate } from "react-router-dom";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  LayoutDashboard,
  Map,
  Search,
  Bot,
  BarChart3,
  Cpu,
  Settings,
  Bell,
  User,
  ChevronDown,
  Download,
  Trash2,
  RotateCcw,
  MapPin,
  Tag,
  CheckCheck,
  X,
  LogOut,
  UserPlus,
  KeyRound,
  ShieldCheck,
  Ban,
  RefreshCw,
} from "lucide-react";

const API_BASE = "/api";
const HIDDEN_NOTIFICATIONS_KEY = "cnrs_hidden_notifications";

function getStoredToken() {
  return localStorage.getItem("cnrs_auth_token") || "";
}

function getStoredUser() {
  try {
    return JSON.parse(localStorage.getItem("cnrs_user") || "null");
  } catch {
    return null;
  }
}

function authHeaders() {
  const token = getStoredToken();

  return token
    ? {
        Authorization: `Bearer ${token}`,
      }
    : {};
}

function notificationIcon(item) {
  const icon = item?.icon || item?.metadata?.icon || item?.kind || "";

  if (icon.includes("download") || item?.kind?.includes("download")) return Download;
  if (icon.includes("trash") || item?.kind?.includes("delete")) return Trash2;
  if (icon.includes("restore") || item?.kind?.includes("restore")) return RotateCcw;
  if (icon.includes("map") || item?.kind?.includes("location")) return MapPin;
  if (icon.includes("tag") || item?.kind?.includes("taxonomy")) return Tag;
  if (icon.includes("user") || item?.kind?.includes("user")) return UserPlus;
  if (icon.includes("key") || item?.kind?.includes("password")) return KeyRound;

  return Bell;
}

function notificationTone(level) {
  if (level === "success") {
    return {
      icon: "text-emerald-400 bg-emerald-500/10 border-emerald-500/30",
      dot: "bg-emerald-400",
    };
  }

  if (level === "warning") {
    return {
      icon: "text-orange-400 bg-orange-500/10 border-orange-500/30",
      dot: "bg-orange-400",
    };
  }

  if (level === "error") {
    return {
      icon: "text-red-400 bg-red-500/10 border-red-500/30",
      dot: "bg-red-400",
    };
  }

  return {
    icon: "text-blue-400 bg-blue-500/10 border-blue-500/30",
    dot: "bg-blue-400",
  };
}

function loadHiddenIds() {
  try {
    const raw = localStorage.getItem(HIDDEN_NOTIFICATIONS_KEY);
    const parsed = JSON.parse(raw || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveHiddenIds(ids) {
  localStorage.setItem(
    HIDDEN_NOTIFICATIONS_KEY,
    JSON.stringify(Array.from(new Set(ids)))
  );
}

function UserManagementModal({ onClose, onChanged }) {
  const [users, setUsers] = useState([]);
  const [resetRequests, setResetRequests] = useState([]);
  const [downloadRequests, setDownloadRequests] = useState([]);

  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  const [approvalSettings, setApprovalSettings] = useState({});
  const [passwordSettings, setPasswordSettings] = useState({});

  const loadUsers = async () => {
    setLoading(true);
    setMessage("");

    try {
      const [usersRes, resetsRes, downloadsRes] = await Promise.all([
        fetch(`${API_BASE}/auth/users`, {
          headers: {
            ...authHeaders(),
          },
        }),
        fetch(`${API_BASE}/auth/password-reset-requests?status=pending`, {
          headers: {
            ...authHeaders(),
          },
        }),
        fetch(`${API_BASE}/auth/download-requests?status=pending`, {
          headers: {
            ...authHeaders(),
          },
        }),
      ]);

      const usersJson = await usersRes.json();
      const resetsJson = await resetsRes.json();
      const downloadsJson = await downloadsRes.json();

      if (!usersJson.success) {
        throw new Error(usersJson.error || "Failed to load users.");
      }

      setUsers(usersJson.users || []);

      if (resetsJson.success) {
        setResetRequests(resetsJson.items || []);
      }

      if (downloadsJson.success) {
        setDownloadRequests(downloadsJson.items || []);
      }
    } catch (err) {
      setMessage(err.message || "Failed to load user management.");
    }

    setLoading(false);
  };

  useEffect(() => {
    loadUsers();
  }, []);

  const pendingUsers = users.filter((u) => !u.is_approved && u.is_active);
  const approvedUsers = users.filter((u) => u.is_approved);
  const pendingResets = resetRequests.filter((r) => r.status === "pending");

  const getApprovalSetting = (userId) => {
    return (
      approvalSettings[userId] || {
        privilege_level: 3,
        can_access_admin: false,
      }
    );
  };

  const updateApprovalSetting = (userId, patch) => {
    setApprovalSettings((prev) => ({
      ...prev,
      [userId]: {
        ...getApprovalSetting(userId),
        ...patch,
      },
    }));
  };

  const approveUser = async (userId) => {
    setLoading(true);
    setMessage("");

    const settings = getApprovalSetting(userId);

    try {
      const res = await fetch(`${API_BASE}/auth/users/${userId}/approve`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify(settings),
      });

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Failed to approve user.");
      }

      setMessage("User approved successfully.");
      await loadUsers();
      onChanged?.();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const toggleAdminAccess = async (user) => {
    setLoading(true);
    setMessage("");

    try {
      const res = await fetch(`${API_BASE}/auth/users/${user.id}/authorize-admin`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          can_access_admin: !user.can_access_admin,
        }),
      });

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Failed to update admin access.");
      }

      setMessage("Admin authorization updated.");
      await loadUsers();
      onChanged?.();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const toggleUserActive = async (user) => {
    const nextActive = !user.is_active;

    const ok = window.confirm(
      nextActive
        ? `Activate ${user.name}?`
        : `Disable ${user.name}?`
    );

    if (!ok) return;

    setLoading(true);
    setMessage("");

    try {
      const res = await fetch(`${API_BASE}/auth/users/${user.id}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify({
          is_active: nextActive,
        }),
      });

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Failed to update user status.");
      }

      setMessage(
        nextActive
          ? "User activated successfully."
          : "User disabled successfully."
      );

      await loadUsers();
      onChanged?.();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const updatePasswordSetting = (userId, patch) => {
    setPasswordSettings((prev) => ({
      ...prev,
      [userId]: {
        ...(prev[userId] || {
          new_password: "",
          confirm_password: "",
        }),
        ...patch,
      },
    }));
  };

  const resetPassword = async (userId) => {
    const body =
      passwordSettings[userId] || {
        new_password: "",
        confirm_password: "",
      };

    setLoading(true);
    setMessage("");

    try {
      const res = await fetch(`${API_BASE}/auth/users/${userId}/reset-password`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...authHeaders(),
        },
        body: JSON.stringify(body),
      });

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Failed to reset password.");
      }

      setMessage("Password reset successfully.");

      setPasswordSettings((prev) => ({
        ...prev,
        [userId]: {
          new_password: "",
          confirm_password: "",
        },
      }));

      await loadUsers();
      onChanged?.();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  const clearPasswordResetRequest = async (requestId, email = "") => {
    const ok = window.confirm(
      email
        ? `Clear the password reset request for ${email}?`
        : "Clear this password reset request?"
    );

    if (!ok) return;

    setLoading(true);
    setMessage("");

    try {
      const res = await fetch(
        `${API_BASE}/auth/password-reset-requests/${requestId}/clear`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
          },
        }
      );

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Failed to clear password reset request.");
      }

      setMessage("Password reset request cleared.");
      await loadUsers();
      onChanged?.();
    } catch (err) {
      setMessage(err.message || "Failed to clear password reset request.");
    }

    setLoading(false);
  };

  const decideDownloadRequest = async (requestId, decision) => {
    setLoading(true);
    setMessage("");

    try {
      const res = await fetch(
        `${API_BASE}/auth/download-requests/${requestId}/decision`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...authHeaders(),
          },
          body: JSON.stringify({
            decision,
          }),
        }
      );

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Failed to update download request.");
      }

      setMessage(
        decision === "approved"
          ? "Download request approved. The Level 3 user can now retry the exact export once."
          : "Download request denied."
      );

      await loadUsers();
      onChanged?.();
    } catch (err) {
      setMessage(err.message);
    }

    setLoading(false);
  };

  return (
    <div className="fixed inset-0 z-[10000] bg-black/70 backdrop-blur-sm flex items-center justify-center p-6">
      <div className="w-[86vw] h-[84vh] bg-[#0b0e14] border border-[#2b3444] rounded-2xl shadow-2xl overflow-hidden flex flex-col">
        <div className="px-5 py-3 border-b border-[#2b3444] flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-white text-sm font-bold uppercase tracking-wide">
              User Management
            </h2>
            <p className="text-slate-500 text-[11px] mt-1">
              Level 1 approval center for accounts, privileges, Admin access, password resets, and Level 3 download authorization.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={loadUsers}
              className="h-8 px-3 rounded-lg bg-[#111827] border border-[#2b3444] text-slate-300 hover:text-white text-xs flex items-center gap-1.5"
            >
              <RefreshCw size={13} />
              Refresh
            </button>

            <button
              onClick={onClose}
              className="w-8 h-8 rounded-lg bg-[#111827] border border-[#2b3444] text-slate-400 hover:text-white flex items-center justify-center"
            >
              <X size={15} />
            </button>
          </div>
        </div>

        {message && (
          <div className="px-5 py-2 border-b border-[#2b3444] text-blue-300 bg-blue-500/10 text-xs">
            {message}
          </div>
        )}

        <div className="flex-1 overflow-y-auto overflow-x-hidden p-5 space-y-5">
          {loading && (
            <div className="text-slate-500 text-xs">
              Loading user management...
            </div>
          )}

          {/* Pending Account Requests */}
          <section className="bg-[#111827] border border-[#2b3444] rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-[#2b3444] flex items-center justify-between">
              <div>
                <h3 className="text-white text-xs font-bold uppercase tracking-wide">
                  Pending Account Requests
                </h3>
                <p className="text-slate-500 text-[10px] mt-1">
                  New users cannot login until Level 1 approves them.
                </p>
              </div>

              <span className="text-orange-300 bg-orange-500/10 border border-orange-500/30 rounded-full px-2 py-1 text-[10px]">
                {pendingUsers.length} pending
              </span>
            </div>

            <div className="divide-y divide-[#2b3444]">
              {pendingUsers.length === 0 && (
                <div className="p-4 text-slate-500 text-xs">
                  No pending users.
                </div>
              )}

              {pendingUsers.map((u) => {
                const setting = getApprovalSetting(u.id);

                return (
                  <div key={u.id} className="p-4 grid grid-cols-12 gap-3 items-center">
                    <div className="col-span-4 min-w-0">
                      <div className="text-white text-sm font-semibold truncate">
                        {u.name}
                      </div>
                      <div className="text-slate-500 text-[11px] truncate mt-1">
                        {u.email}
                      </div>
                      <div className="text-slate-600 text-[10px] truncate mt-1">
                        {u.profession}
                      </div>
                    </div>

                    <div className="col-span-2">
                      <label className="text-slate-500 text-[10px] block mb-1">
                        Level
                      </label>
                      <select
                        value={setting.privilege_level}
                        onChange={(e) =>
                          updateApprovalSetting(u.id, {
                            privilege_level: Number(e.target.value),
                          })
                        }
                        className="w-full bg-[#0b0e14] border border-[#2b3444] rounded-lg px-2 py-2 text-xs text-white outline-none"
                      >
                        <option value={1}>Level 1</option>
                        <option value={2}>Level 2</option>
                        <option value={3}>Level 3</option>
                      </select>
                    </div>

                    <div className="col-span-3 flex items-center gap-2 mt-4">
                      <input
                        id={`admin-${u.id}`}
                        type="checkbox"
                        checked={setting.can_access_admin}
                        onChange={(e) =>
                          updateApprovalSetting(u.id, {
                            can_access_admin: e.target.checked,
                          })
                        }
                      />
                      <label
                        htmlFor={`admin-${u.id}`}
                        className="text-slate-300 text-xs"
                      >
                        Authorize Admin access
                      </label>
                    </div>

                    <div className="col-span-3 flex justify-end">
                      <button
                        onClick={() => approveUser(u.id)}
                        className="bg-emerald-700 hover:bg-emerald-600 text-white rounded-lg px-3 py-2 text-xs flex items-center gap-1.5"
                      >
                        <ShieldCheck size={14} />
                        Approve
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          {/* Download Authorization Requests */}
          <section className="bg-[#111827] border border-[#2b3444] rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-[#2b3444] flex items-center justify-between">
              <div>
                <h3 className="text-white text-xs font-bold uppercase tracking-wide">
                  Level 3 Download Authorization Requests
                </h3>
                <p className="text-slate-500 text-[10px] mt-1">
                  Level 3 users are view-only unless Level 1 approves a specific export.
                </p>
              </div>

              <span className="text-orange-300 bg-orange-500/10 border border-orange-500/30 rounded-full px-2 py-1 text-[10px]">
                {downloadRequests.length} pending
              </span>
            </div>

            <div className="divide-y divide-[#2b3444]">
              {downloadRequests.length === 0 && (
                <div className="p-4 text-slate-500 text-xs">
                  No pending download requests.
                </div>
              )}

              {downloadRequests.map((r) => (
                <div key={r.id} className="p-4 grid grid-cols-12 gap-3 items-center">
                  <div className="col-span-4 min-w-0">
                    <div className="text-white text-sm font-semibold truncate">
                      {r.user_name}
                    </div>
                    <div className="text-slate-500 text-[11px] truncate mt-1">
                      {r.user_email}
                    </div>
                    <div className="text-slate-600 text-[10px] truncate mt-1">
                      Requested at {r.requested_at}
                    </div>
                  </div>

                  <div className="col-span-3">
                    <span className="text-blue-300 bg-blue-500/10 border border-blue-500/30 rounded-full px-2 py-1 text-[10px]">
                      {String(r.export_type || "").toUpperCase()}
                    </span>

                    <div className="text-slate-500 text-[10px] mt-2 truncate">
                      {r.data_mode}
                    </div>
                  </div>

                  <div className="col-span-3 min-w-0">
                    <div className="text-slate-400 text-[11px] truncate">
                      {r.filename || "Export request"}
                    </div>
                    <div className="text-slate-600 text-[10px] truncate mt-1">
                      One-time authorization
                    </div>
                  </div>

                  <div className="col-span-2 flex justify-end gap-2">
                    <button
                      onClick={() => decideDownloadRequest(r.id, "approved")}
                      className="bg-emerald-700 hover:bg-emerald-600 text-white rounded-lg px-3 py-2 text-xs"
                    >
                      Approve
                    </button>

                    <button
                      onClick={() => decideDownloadRequest(r.id, "denied")}
                      className="bg-red-700/20 border border-red-500/30 hover:bg-red-700/30 text-red-300 rounded-lg px-3 py-2 text-xs"
                    >
                      Deny
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Password Reset Requests */}
          <section className="bg-[#111827] border border-[#2b3444] rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-[#2b3444] flex items-center justify-between">
              <div>
                <h3 className="text-white text-xs font-bold uppercase tracking-wide">
                  Password Reset Requests
                </h3>
                <p className="text-slate-500 text-[10px] mt-1">
                  Reset passwords for users who requested help from the login page.
                </p>
              </div>

              <span className="text-orange-300 bg-orange-500/10 border border-orange-500/30 rounded-full px-2 py-1 text-[10px]">
                {pendingResets.length} pending
              </span>
            </div>

            <div className="divide-y divide-[#2b3444]">
              {pendingResets.length === 0 && (
                <div className="p-4 text-slate-500 text-xs">
                  No password reset requests.
                </div>
              )}

              {pendingResets.map((r) => {
                const targetUser = users.find((u) => u.id === r.user_id);
                const userId = r.user_id;
                const setting =
                  passwordSettings[userId] || {
                    new_password: "",
                    confirm_password: "",
                  };

                return (
                  <div key={r.id} className="p-4 grid grid-cols-12 gap-3 items-center">
                    <div className="col-span-4 min-w-0">
                      <div className="text-white text-sm font-semibold truncate">
                        {targetUser?.name || r.email}
                      </div>
                      <div className="text-slate-500 text-[11px] truncate mt-1">
                        {r.email}
                      </div>
                      <div className="text-slate-600 text-[10px] truncate mt-1">
                        Requested at {r.requested_at}
                      </div>
                    </div>

                    <div className="col-span-3">
                      <input
                        type="password"
                        value={setting.new_password}
                        onChange={(e) =>
                          updatePasswordSetting(userId, {
                            new_password: e.target.value,
                          })
                        }
                        placeholder="New password"
                        className="w-full bg-[#0b0e14] border border-[#2b3444] rounded-lg px-3 py-2 text-xs text-white outline-none"
                      />
                    </div>

                    <div className="col-span-3">
                      <input
                        type="password"
                        value={setting.confirm_password}
                        onChange={(e) =>
                          updatePasswordSetting(userId, {
                            confirm_password: e.target.value,
                          })
                        }
                        placeholder="Confirm password"
                        className="w-full bg-[#0b0e14] border border-[#2b3444] rounded-lg px-3 py-2 text-xs text-white outline-none"
                      />
                    </div>

                    <div className="col-span-2 flex justify-end gap-2">
                      <button
                        disabled={!userId}
                        onClick={() => resetPassword(userId)}
                        className="bg-blue-700 hover:bg-blue-600 disabled:opacity-40 text-white rounded-lg px-3 py-2 text-xs flex items-center gap-1.5"
                        title={userId ? "Reset this user's password" : "No active user is linked to this request"}
                      >
                        <KeyRound size={14} />
                        Reset
                      </button>

                      <button
                        onClick={() => clearPasswordResetRequest(r.id, r.email)}
                        className="bg-slate-800 hover:bg-slate-700 border border-slate-600 text-slate-200 rounded-lg px-3 py-2 text-xs flex items-center gap-1.5"
                        title="Clear this pending request without resetting a password"
                      >
                        <X size={13} />
                        Clear
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          {/* Approved Users */}
          <section className="bg-[#111827] border border-[#2b3444] rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-[#2b3444]">
              <h3 className="text-white text-xs font-bold uppercase tracking-wide">
                Approved Users
              </h3>
              <p className="text-slate-500 text-[10px] mt-1">
                Manage Admin access and activate/deactivate accounts.
              </p>
            </div>

            <div className="divide-y divide-[#2b3444]">
              {approvedUsers.length === 0 && (
                <div className="p-4 text-slate-500 text-xs">
                  No approved users.
                </div>
              )}

              {approvedUsers.map((u) => (
                <div key={u.id} className="p-4 grid grid-cols-12 gap-3 items-center">
                  <div className="col-span-5 min-w-0">
                    <div className="text-white text-sm font-semibold truncate">
                      {u.name}
                    </div>
                    <div className="text-slate-500 text-[11px] truncate mt-1">
                      {u.email}
                    </div>
                    <div className="text-slate-600 text-[10px] truncate mt-1">
                      {u.profession}
                    </div>
                  </div>

                  <div className="col-span-2 flex flex-col gap-1">
                    <span
                      className={`w-fit rounded-full px-2 py-1 text-[10px] border ${
                        u.privilege_level === 1
                          ? "text-purple-300 bg-purple-500/10 border-purple-500/30"
                          : u.privilege_level === 2
                          ? "text-blue-300 bg-blue-500/10 border-blue-500/30"
                          : "text-slate-300 bg-slate-500/10 border-slate-500/20"
                      }`}
                    >
                      {u.level_label}
                    </span>

                    <span className="text-[10px] text-slate-500">
                      {u.privilege_level === 1
                        ? "Full control"
                        : u.privilege_level === 2
                        ? "Can download"
                        : "View only"}
                    </span>
                  </div>

                  <div className="col-span-2 flex flex-col gap-1">
                    <span
                      className={`w-fit rounded-full px-2 py-1 text-[10px] border ${
                        u.is_active
                          ? "text-emerald-300 bg-emerald-500/10 border-emerald-500/30"
                          : "text-red-300 bg-red-500/10 border-red-500/30"
                      }`}
                    >
                      {u.is_active ? "Active" : "Disabled"}
                    </span>

                    <span
                      className={`w-fit rounded-full px-2 py-1 text-[10px] border ${
                        u.can_access_admin
                          ? "text-orange-300 bg-orange-500/10 border-orange-500/30"
                          : "text-slate-400 bg-slate-500/10 border-slate-500/20"
                      }`}
                    >
                      {u.can_access_admin ? "Admin Access" : "No Admin"}
                    </span>
                  </div>

                  <div className="col-span-3 flex justify-end gap-2">
                    <button
                      disabled={!u.is_active}
                      onClick={() => toggleAdminAccess(u)}
                      className="bg-[#0b0e14] border border-[#2b3444] hover:bg-[#1a1f29] disabled:opacity-40 text-slate-200 rounded-lg px-3 py-2 text-xs"
                    >
                      {u.can_access_admin ? "Remove Admin" : "Give Admin"}
                    </button>

                    <button
                      onClick={() => toggleUserActive(u)}
                      className={`rounded-lg px-3 py-2 text-xs flex items-center gap-1.5 border ${
                        u.is_active
                          ? "bg-red-700/20 border-red-500/30 hover:bg-red-700/30 text-red-300"
                          : "bg-emerald-700/20 border-emerald-500/30 hover:bg-emerald-700/30 text-emerald-300"
                      }`}
                    >
                      {u.is_active ? (
                        <>
                          <Ban size={13} />
                          Disable
                        </>
                      ) : (
                        <>
                          <ShieldCheck size={13} />
                          Activate
                        </>
                      )}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

function TopNavbar() {
  const navigate = useNavigate();
  const bellRef = useRef(null);
  const userRef = useRef(null);

  const [user, setUser] = useState(getStoredUser);
  const [userMenuOpen, setUserMenuOpen] = useState(false);

  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const [hiddenIds, setHiddenIds] = useState(loadHiddenIds);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loadingNotifications, setLoadingNotifications] = useState(false);
  const [showUserManagement, setShowUserManagement] = useState(false);

  const navItems = [
    { name: "Dashboard", icon: LayoutDashboard, path: "/dashboard" },
    { name: "Live Map", icon: Map, path: "/map" },
    { name: "Intelligence Explorer", icon: Search, path: "/intelligence" },
    { name: "AI Assistant", icon: Bot, path: "/assistant" },
    { name: "Analytics", icon: BarChart3, path: "/analytics" },
    { name: "ML Pipeline", icon: Cpu, path: "/ml" },
    ...(user?.can_access_admin
      ? [{ name: "Admin", icon: Settings, path: "/admin" }]
      : []),
  ];

  const visibleNotifications = useMemo(() => {
    const hidden = new Set(hiddenIds);
    return notifications.filter((item) => !hidden.has(item.id));
  }, [notifications, hiddenIds]);

  const visibleUnreadCount = useMemo(() => {
    return visibleNotifications.filter((item) => !item.read).length;
  }, [visibleNotifications]);

  const refreshUser = async () => {
    const token = getStoredToken();

    if (!token) {
      setUser(null);
      return;
    }

    try {
      const res = await fetch(`${API_BASE}/auth/me`, {
        headers: {
          ...authHeaders(),
        },
      });

      const json = await res.json();

      if (json.success) {
        localStorage.setItem("cnrs_user", JSON.stringify(json.user));
        setUser(json.user);
      } else {
        localStorage.removeItem("cnrs_auth_token");
        localStorage.removeItem("cnrs_user");
        setUser(null);
      }
    } catch {
      setUser(getStoredUser());
    }
  };

  const fetchNotifications = async () => {
    try {
      setLoadingNotifications(true);

      const res = await fetch(`${API_BASE}/notifications?limit=50`, {
        headers: {
          ...authHeaders(),
        },
      });

      const json = await res.json();

      if (json.success) {
        const hidden = new Set(loadHiddenIds());
        const items = json.items || [];
        const filtered = items.filter((item) => !hidden.has(item.id));

        setNotifications(items);
        setHiddenIds(Array.from(hidden));
        setUnreadCount(filtered.filter((item) => !item.read).length);
      }
    } catch (err) {
      console.error("Notification load failed:", err);
    } finally {
      setLoadingNotifications(false);
    }
  };

  const markAllRead = async () => {
    try {
      const res = await fetch(`${API_BASE}/notifications/read-all`, {
        method: "POST",
        headers: {
          ...authHeaders(),
        },
      });

      const json = await res.json();

      if (json.success) {
        setUnreadCount(0);
        setNotifications((prev) =>
          prev.map((n) => ({
            ...n,
            read: true,
          }))
        );
      }
    } catch (err) {
      console.error("Mark all read failed:", err);
    }
  };

  const clearAllNotifications = async () => {
    const idsToHide = visibleNotifications.map((item) => item.id);
    const nextHiddenIds = Array.from(new Set([...hiddenIds, ...idsToHide]));

    saveHiddenIds(nextHiddenIds);
    setHiddenIds(nextHiddenIds);
    setUnreadCount(0);

    try {
      await fetch(`${API_BASE}/notifications/read-all`, {
        method: "POST",
        headers: {
          ...authHeaders(),
        },
      });

      setNotifications((prev) =>
        prev.map((n) => ({
          ...n,
          read: true,
        }))
      );
    } catch (err) {
      console.error("Clear notifications failed:", err);
    }
  };

  const openNotificationAction = async (item) => {
    if (item.action === "open_user_management" && user?.privilege_level === 1) {
      setNotificationsOpen(false);
      setShowUserManagement(true);

      try {
        await fetch(`${API_BASE}/notifications/read/${encodeURIComponent(item.id)}`, {
          method: "POST",
          headers: {
            ...authHeaders(),
          },
        });
      } catch {
        // ignore
      }

      fetchNotifications();
      return;
    }

    if (item.action === "retry_download" && user?.privilege_level === 3) {
      setNotificationsOpen(false);
      navigate("/analytics");
      return;
    }
  };

  const toggleNotifications = async () => {
    const next = !notificationsOpen;
    setNotificationsOpen(next);

    if (next) {
      await fetchNotifications();
    }
  };

  const logout = async () => {
    const token = getStoredToken();

    try {
      await fetch(`${API_BASE}/auth/logout`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      });
    } catch {
      // ignore
    }

    localStorage.removeItem("cnrs_auth_token");
    localStorage.removeItem("cnrs_user");

    setUser(null);
    setUserMenuOpen(false);

    window.dispatchEvent(new Event("cnrs-auth-changed"));
    navigate("/login");
  };

  useEffect(() => {
    refreshUser();
    fetchNotifications();

    const interval = setInterval(() => {
      fetchNotifications();
    }, 15000);

    const authListener = () => {
      refreshUser();
      fetchNotifications();
    };

    window.addEventListener("cnrs-auth-changed", authListener);

    return () => {
      clearInterval(interval);
      window.removeEventListener("cnrs-auth-changed", authListener);
    };
  }, []);

  useEffect(() => {
    setUnreadCount(visibleUnreadCount);
  }, [visibleUnreadCount]);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (bellRef.current && !bellRef.current.contains(event.target)) {
        setNotificationsOpen(false);
      }

      if (userRef.current && !userRef.current.contains(event.target)) {
        setUserMenuOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);

    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, []);

  return (
    <header className="h-[50px] bg-[#1a1f29] border-b border-[#2b3444] flex items-center justify-between px-2 relative z-[9000] overflow-visible">
      <style>
        {`
          .cnrs-notification-scroll {
            scrollbar-width: none;
            -ms-overflow-style: none;
          }

          .cnrs-notification-scroll::-webkit-scrollbar {
            width: 0px;
            height: 0px;
            display: none;
          }
        `}
      </style>

      <div className="flex items-center gap-1 shrink-0 -ml-1">
        <img
          src="/cnrs-logo.png"
          alt="CNRS"
          className="w-16 h-10 object-contain"
        />

        <div>
          <h1 className="text-white text-sm font-semibold">
            Operational Intelligence Platform
          </h1>
          <p className="text-xs text-slate-400">
            National Center for Remote Sensing, CNRS-L
          </p>
        </div>
      </div>

      <nav className="flex items-center gap-0 flex-1 justify-center min-w-0 overflow-hidden">
        {navItems.map((item) => {
          const Icon = item.icon;

          return (
            <NavLink
              key={item.name}
              to={item.path}
              className={({ isActive }) => `
                flex items-center gap-2
                px-3 py-2
                rounded-lg
                text-[13px]
                font-medium
                whitespace-nowrap
                transition
                ${
                  isActive
                    ? "bg-blue-600 text-white"
                    : "text-slate-400 hover:text-white hover:bg-[#111827]"
                }
              `}
            >
              <Icon size={15} />
              {item.name}
            </NavLink>
          );
        })}
      </nav>

      <div className="flex items-center gap-3 ml-auto shrink-0">
        <div className="relative" ref={bellRef}>
          <button
            onClick={toggleNotifications}
            className={`relative w-8 h-8 rounded-full border flex items-center justify-center transition ${
              notificationsOpen
                ? "bg-[#111827] border-blue-500 text-white"
                : "bg-transparent border-transparent text-slate-400 hover:bg-[#111827] hover:text-white"
            }`}
            title="Notifications"
          >
            <Bell size={18} />

            {unreadCount > 0 && (
              <span className="absolute -top-1.5 -right-1.5 bg-red-500 text-white text-[9px] font-bold rounded-full min-w-4 h-4 px-1 flex items-center justify-center">
                {unreadCount > 99 ? "99+" : unreadCount}
              </span>
            )}
          </button>

          {notificationsOpen && (
            <div className="absolute right-0 top-10 w-[390px] max-h-[430px] bg-[#0b0e14] border border-[#2b3444] rounded-2xl shadow-2xl overflow-hidden z-[9999]">
              <div className="px-4 py-3 border-b border-[#2b3444] flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-white text-sm font-bold">
                    Notifications
                  </div>
                  <div className="text-slate-500 text-[11px] truncate">
                    Admin, exports, approvals, and download authorization
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <button
                    onClick={markAllRead}
                    disabled={unreadCount === 0}
                    className="text-[11px] text-blue-400 hover:text-blue-300 disabled:text-slate-600 flex items-center gap-1"
                  >
                    <CheckCheck size={13} />
                    Read
                  </button>

                  <button
                    onClick={clearAllNotifications}
                    disabled={visibleNotifications.length === 0}
                    className="text-[11px] text-red-400 hover:text-red-300 disabled:text-slate-600 flex items-center gap-1"
                  >
                    <X size={13} />
                    Clear
                  </button>
                </div>
              </div>

              <div className="max-h-[335px] overflow-y-auto overflow-x-hidden cnrs-notification-scroll">
                {loadingNotifications && (
                  <div className="p-4 text-slate-500 text-xs">
                    Loading notifications...
                  </div>
                )}

                {!loadingNotifications && visibleNotifications.length === 0 && (
                  <div className="p-4 text-slate-500 text-xs">
                    No notifications yet.
                  </div>
                )}

                {!loadingNotifications &&
                  visibleNotifications.map((item) => {
                    const Icon = notificationIcon(item);
                    const tone = notificationTone(item.level);

                    const isActionable =
                      (item.action === "open_user_management" && user?.privilege_level === 1)
                      || (item.action === "retry_download" && user?.privilege_level === 3);

                    return (
                      <button
                        key={item.id}
                        onClick={() => openNotificationAction(item)}
                        className={`w-full text-left px-4 py-3 border-b border-[#1f2937] flex gap-3 hover:bg-[#111827] transition min-w-0 ${
                          item.read ? "opacity-70" : ""
                        } ${isActionable ? "cursor-pointer" : "cursor-default"}`}
                      >
                        <div className={`w-8 h-8 rounded-xl border flex items-center justify-center shrink-0 ${tone.icon}`}>
                          <Icon size={14} />
                        </div>

                        <div className="min-w-0 flex-1 overflow-hidden">
                          <div className="flex items-center gap-2 min-w-0">
                            {!item.read && (
                              <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${tone.dot}`} />
                            )}

                            <div className="text-white text-xs font-semibold truncate min-w-0">
                              {item.title}
                            </div>

                            {isActionable && (
                              <span className="text-[9px] text-orange-300 bg-orange-500/10 border border-orange-500/30 rounded-full px-1.5 py-0.5 shrink-0">
                                Open
                              </span>
                            )}
                          </div>

                          <div className="text-slate-400 text-[11px] mt-1 leading-4 break-words whitespace-normal max-w-full overflow-hidden">
                            {item.message}
                          </div>

                          <div className="flex items-center justify-between mt-1.5 gap-3 min-w-0">
                            <span className="text-slate-600 text-[10px] truncate min-w-0">
                              {item.source}
                            </span>

                            <span className="text-slate-600 text-[10px] shrink-0">
                              {item.created_at}
                            </span>
                          </div>
                        </div>
                      </button>
                    );
                  })}
              </div>

              <div className="px-4 py-2 border-t border-[#2b3444] text-[10px] text-slate-500 bg-[#11151f]">
                Level 1 approves requests. Level 3 receives accepted/denied download notifications.
              </div>
            </div>
          )}
        </div>

        <div className="relative" ref={userRef}>
          <button
            onClick={() => setUserMenuOpen((prev) => !prev)}
            className="flex items-center gap-2 hover:bg-[#111827] rounded-xl px-2 py-1 transition"
          >
            <div className="w-8 h-8 rounded-full bg-[#1a1f29] border border-[#2b3444] flex items-center justify-center text-slate-400">
              <User size={14} />
            </div>

            <div className="leading-[1.15] text-left min-w-[76px] max-w-[110px]">
              <div className="text-white text-xs font-semibold truncate">
                {user?.name || "Guest"}
              </div>
              <div className="text-slate-500 text-[10px] leading-[1.1] truncate">
                {user?.level_label || "Not signed in"}
              </div>
            </div>

            <ChevronDown size={14} className="text-slate-500" />
          </button>

          {userMenuOpen && (
            <div className="absolute right-0 top-11 w-56 bg-[#0b0e14] border border-[#2b3444] rounded-2xl shadow-2xl overflow-hidden z-[9999]">
              <div className="px-4 py-3 border-b border-[#2b3444]">
                <div className="text-white text-xs font-semibold">
                  {user?.name || "Guest"}
                </div>
                <div className="text-slate-500 text-[11px] truncate mt-1">
                  {user?.email || "Not signed in"}
                </div>

                {user?.profession && (
                  <div className="text-slate-600 text-[10px] truncate mt-1">
                    {user.profession}
                  </div>
                )}
              </div>

              {user?.privilege_level === 1 && (
                <button
                  onClick={() => {
                    setUserMenuOpen(false);
                    setShowUserManagement(true);
                  }}
                  className="w-full px-4 py-3 text-left text-orange-300 hover:bg-[#111827] text-xs flex items-center gap-2 border-b border-[#2b3444]"
                >
                  <UserPlus size={14} />
                  User Management
                </button>
              )}

              {user ? (
                <button
                  onClick={logout}
                  className="w-full px-4 py-3 text-left text-red-400 hover:bg-[#111827] text-xs flex items-center gap-2"
                >
                  <LogOut size={14} />
                  Logout
                </button>
              ) : (
                <button
                  onClick={() => navigate("/login")}
                  className="w-full px-4 py-3 text-left text-blue-400 hover:bg-[#111827] text-xs"
                >
                  Go to Login
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      {showUserManagement && user?.privilege_level === 1 && (
        <UserManagementModal
          onClose={() => setShowUserManagement(false)}
          onChanged={() => {
            fetchNotifications();
            refreshUser();
          }}
        />
      )}
    </header>
  );
}

export default TopNavbar;