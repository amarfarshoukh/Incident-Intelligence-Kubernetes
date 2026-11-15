import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import LebanonMap from "../assets/lb.svg";

const API_BASE = "/api";

function LoginPortal() {
  const navigate = useNavigate();

  const fieldNames = useMemo(() => {
    const token = Date.now();

    return {
      loginEmail: `cnrs_login_email_${token}`,
      loginPassword: `cnrs_login_password_${token}`,
      registerName: `cnrs_register_name_${token}`,
      registerEmail: `cnrs_register_email_${token}`,
      registerProfession: `cnrs_register_profession_${token}`,
      registerPassword: `cnrs_register_password_${token}`,
      registerConfirmPassword: `cnrs_register_confirm_password_${token}`,
    };
  }, []);

  const [bootstrapRequired, setBootstrapRequired] = useState(false);
  const [mode, setMode] = useState("login");
  const [message, setMessage] = useState("");
  const [messageType, setMessageType] = useState("info");
  const [loading, setLoading] = useState(false);

  const [loginForm, setLoginForm] = useState({
    email: "",
    password: "",
  });

  const [registerForm, setRegisterForm] = useState({
    name: "",
    email: "",
    profession: "",
    password: "",
    confirm_password: "",
  });

  const clearForms = () => {
    setLoginForm({
      email: "",
      password: "",
    });

    setRegisterForm({
      name: "",
      email: "",
      profession: "",
      password: "",
      confirm_password: "",
    });
  };

  const showMessage = (text, type = "info") => {
    setMessage(text);
    setMessageType(type);
  };

  const saveSession = (token, user) => {
    localStorage.setItem("cnrs_auth_token", token);
    localStorage.setItem("cnrs_user", JSON.stringify(user));
    window.dispatchEvent(new Event("cnrs-auth-changed"));
  };

  const checkStatus = async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/status`);
      const json = await res.json();

      if (json.success) {
        setBootstrapRequired(Boolean(json.bootstrap_required));

        if (json.bootstrap_required) {
          setMode("register");
        }
      }
    } catch {
      showMessage("Backend is not reachable. Start the Express backend and PostgreSQL.", "error");
    }
  };

  useEffect(() => {
    clearForms();
    checkStatus();

    const timer = setTimeout(() => {
      clearForms();
    }, 150);

    return () => clearTimeout(timer);
  }, []);

  const login = async () => {
    setLoading(true);
    setMessage("");

    try {
      const res = await fetch(`${API_BASE}/auth/login`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(loginForm),
      });

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Login failed.");
      }

      saveSession(json.token, json.user);
      clearForms();
      navigate("/dashboard");
    } catch (err) {
      showMessage(err.message, "error");
    }

    setLoading(false);
  };

  const createAccount = async () => {
    setLoading(true);
    setMessage("");

    const endpoint = bootstrapRequired ? "/auth/bootstrap" : "/auth/register";

    try {
      const res = await fetch(`${API_BASE}${endpoint}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(registerForm),
      });

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Account creation failed.");
      }

      if (bootstrapRequired) {
        saveSession(json.token, json.user);
        clearForms();
        navigate("/dashboard");
      } else {
        clearForms();
        setMode("login");

        showMessage(
          json.message ||
            "Account request submitted. A Level 1 user must approve it before login.",
          "success"
        );
      }
    } catch (err) {
      showMessage(err.message, "error");
    }

    setLoading(false);
  };

  const forgotPassword = async () => {
    setMessage("");

    try {
      const res = await fetch(`${API_BASE}/auth/forgot-password`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          email: loginForm.email,
        }),
      });

      const json = await res.json();

      if (!json.success) {
        throw new Error(json.error || "Password reset request failed.");
      }

      showMessage(json.message, "success");
    } catch (err) {
      showMessage(err.message, "error");
    }
  };

  const updateLogin = (field, value) => {
    setLoginForm((prev) => ({
      ...prev,
      [field]: value,
    }));
  };

  const updateRegister = (field, value) => {
    setRegisterForm((prev) => ({
      ...prev,
      [field]: value,
    }));
  };

  const messageClass =
    messageType === "error"
      ? "border-red-500/30 bg-red-500/10 text-red-200"
      : messageType === "success"
      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
      : "border-blue-500/30 bg-blue-500/10 text-blue-200";

  return (
    <div className="min-h-screen bg-[#0b0f16] text-white relative overflow-hidden">
      {/* Hidden fake fields to reduce browser autofill */}
      <input
        type="text"
        name="fake-user"
        autoComplete="username"
        className="hidden"
        tabIndex={-1}
      />
      <input
        type="password"
        name="fake-pass"
        autoComplete="current-password"
        className="hidden"
        tabIndex={-1}
      />

      {/* Background map */}
      <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
        <div className="absolute w-[780px] h-[780px] rounded-full bg-blue-500/10 blur-[190px]" />

        <img
          src={LebanonMap}
          alt="Lebanon"
          className="w-[780px] opacity-[0.14] brightness-125 select-none"
        />
      </div>

      <div className="absolute inset-0 bg-gradient-to-b from-[#0b0f16]/40 via-[#0b0f16]/72 to-[#0b0f16]/95" />

      {/* Top title */}
      <div className="absolute top-8 left-1/2 -translate-x-1/2 z-10 text-center w-full">
        <h1 className="text-white text-2xl font-bold tracking-wide">
          National Center for Remote Sensing
        </h1>

        <p className="text-blue-300 text-sm tracking-[0.28em] uppercase mt-2">
          Operational Intelligence Platform
        </p>
      </div>

      {/* Auth card */}
      <div className="absolute top-[53%] left-1/2 -translate-x-1/2 -translate-y-1/2 w-[440px] z-10">
        <div className="bg-[#111827]/82 border border-[#2b3444] shadow-2xl rounded-3xl px-8 py-7 backdrop-blur-xl">
          <div className="mb-6">
            <h2 className="text-white text-xl font-bold">
              {mode === "login"
                ? "Secure Login"
                : bootstrapRequired
                ? "Create Level 1 Administrator"
                : "Create Account"}
            </h2>

            <p className="text-slate-500 text-sm mt-1">
              {mode === "login"
                ? "Access the CNRS-L operational workspace."
                : bootstrapRequired
                ? "First-time setup for the platform owner."
                : "Submit an account request for Level 1 approval."}
            </p>
          </div>

          {message && (
            <div
              className={`mb-5 border rounded-xl px-4 py-3 text-sm leading-5 ${messageClass}`}
            >
              {message}
            </div>
          )}

          {mode === "login" && (
            <form
              autoComplete="off"
              onSubmit={(e) => {
                e.preventDefault();
                login();
              }}
              className="space-y-5"
            >
              <div>
                <label className="text-slate-400 text-xs uppercase tracking-wide">
                  Email
                </label>

                <input
                  type="email"
                  name={fieldNames.loginEmail}
                  autoComplete="off"
                  value={loginForm.email}
                  onChange={(e) => updateLogin("email", e.target.value)}
                  className="w-full bg-[#0b0f16] border border-[#2b3444] rounded-xl px-4 py-3 mt-2 text-white placeholder:text-slate-600 outline-none focus:border-blue-500"
                  placeholder="Enter your email"
                />
              </div>

              <div>
                <label className="text-slate-400 text-xs uppercase tracking-wide">
                  Password
                </label>

                <div className="flex items-center gap-3 mt-2">
                  <input
                    type="password"
                    name={fieldNames.loginPassword}
                    autoComplete="new-password"
                    value={loginForm.password}
                    onChange={(e) => updateLogin("password", e.target.value)}
                    className="flex-1 bg-[#0b0f16] border border-[#2b3444] rounded-xl px-4 py-3 text-white placeholder:text-slate-600 outline-none focus:border-blue-500"
                    placeholder="Enter password"
                  />

                  <button
                    type="submit"
                    disabled={loading}
                    className="w-12 h-12 rounded-xl bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-2xl flex items-center justify-center transition"
                    title="Login"
                  >
                    →
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between pt-1">
                <button
                  type="button"
                  onClick={() => {
                    clearForms();
                    setMode("register");
                    setMessage("");
                  }}
                  className="text-sm text-blue-400 hover:text-blue-300"
                >
                  Create Account
                </button>

                <button
                  type="button"
                  onClick={forgotPassword}
                  className="text-sm text-slate-400 hover:text-blue-300"
                >
                  Forgot Password?
                </button>
              </div>
            </form>
          )}

          {mode !== "login" && (
            <form
              autoComplete="off"
              onSubmit={(e) => {
                e.preventDefault();
                createAccount();
              }}
              className="space-y-4"
            >
              <div>
                <label className="text-slate-400 text-xs uppercase tracking-wide">
                  Full Name
                </label>

                <input
                  type="text"
                  name={fieldNames.registerName}
                  autoComplete="off"
                  value={registerForm.name}
                  onChange={(e) => updateRegister("name", e.target.value)}
                  className="w-full bg-[#0b0f16] border border-[#2b3444] rounded-xl px-4 py-3 mt-2 text-white outline-none focus:border-blue-500"
                  placeholder="Analyst name"
                />
              </div>

              <div>
                <label className="text-slate-400 text-xs uppercase tracking-wide">
                  Email
                </label>

                <input
                  type="email"
                  name={fieldNames.registerEmail}
                  autoComplete="off"
                  value={registerForm.email}
                  onChange={(e) => updateRegister("email", e.target.value)}
                  className="w-full bg-[#0b0f16] border border-[#2b3444] rounded-xl px-4 py-3 mt-2 text-white outline-none focus:border-blue-500"
                  placeholder="name@cnrs.edu.lb"
                />
              </div>

              <div>
                <label className="text-slate-400 text-xs uppercase tracking-wide">
                  Profession in CNRS
                </label>

                <input
                  type="text"
                  name={fieldNames.registerProfession}
                  autoComplete="off"
                  value={registerForm.profession}
                  onChange={(e) => updateRegister("profession", e.target.value)}
                  className="w-full bg-[#0b0f16] border border-[#2b3444] rounded-xl px-4 py-3 mt-2 text-white outline-none focus:border-blue-500"
                  placeholder="Remote sensing analyst, researcher, admin..."
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-slate-400 text-xs uppercase tracking-wide">
                    Password
                  </label>

                  <input
                    type="password"
                    name={fieldNames.registerPassword}
                    autoComplete="new-password"
                    value={registerForm.password}
                    onChange={(e) => updateRegister("password", e.target.value)}
                    className="w-full bg-[#0b0f16] border border-[#2b3444] rounded-xl px-4 py-3 mt-2 text-white outline-none focus:border-blue-500"
                    placeholder="Password"
                  />
                </div>

                <div>
                  <label className="text-slate-400 text-xs uppercase tracking-wide">
                    Confirm
                  </label>

                  <input
                    type="password"
                    name={fieldNames.registerConfirmPassword}
                    autoComplete="new-password"
                    value={registerForm.confirm_password}
                    onChange={(e) =>
                      updateRegister("confirm_password", e.target.value)
                    }
                    className="w-full bg-[#0b0f16] border border-[#2b3444] rounded-xl px-4 py-3 mt-2 text-white outline-none focus:border-blue-500"
                    placeholder="Confirm"
                  />
                </div>
              </div>

              <div className="flex items-center justify-between pt-2">
                <button
                  type="button"
                  onClick={() => {
                    clearForms();
                    setMode("login");
                    setMessage("");
                  }}
                  className="text-sm text-slate-400 hover:text-blue-300"
                >
                  Back to Login
                </button>

                <button
                  type="submit"
                  disabled={loading}
                  className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white text-sm font-semibold rounded-xl px-5 py-3 transition"
                >
                  {bootstrapRequired ? "Create Level 1" : "Submit Request"}
                </button>
              </div>
            </form>
          )}
        </div>

        <div className="text-center text-slate-600 text-xs mt-5">
          CNRS-L Operational Intelligence Platform • Secure Access
        </div>
      </div>
    </div>
  );
}

export default LoginPortal;
