import React, { useState } from "react";
import { apiFetch } from "../api";

const DEMO_ROLES = [
  { label: "Practitioner", username: "practitioner", password: "practitioner123" },
  { label: "Scholar", username: "scholar", password: "scholar123" },
  { label: "Curator", username: "curator", password: "curator123" },
];

export default function AuthBar({ user, onUserChange }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function loginWith(uname, pwd) {
    setBusy(true);
    setError("");
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username: uname, password: pwd }),
      });
      onUserChange({ authenticated: true, username: data.username, role: data.role });
      setUsername("");
      setPassword("");
    } catch (err) {
      setError(err.message || "Login failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!username.trim() || !password) return;
    await loginWith(username.trim(), password);
  }

  async function handleLogout() {
    setBusy(true);
    setError("");
    try {
      await apiFetch("/api/auth/logout", { method: "POST", body: JSON.stringify({}) });
      onUserChange({ authenticated: false, username: null, role: null });
    } catch (err) {
      setError(err.message || "Logout failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-bar" aria-label="Authentication Controls">
      {user?.authenticated ? (
        <div className="auth-status">
          <span className="badge badge-role" data-testid="auth-role-badge">
            {user.role}
          </span>
          <span className="muted">
            Signed in as <strong>{user.username}</strong>
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={handleLogout}
            disabled={busy}
          >
            Logout
          </button>
        </div>
      ) : (
        <div className="auth-controls">
          <div className="auth-quick-roles" role="group" aria-label="Quick Role Login">
            {DEMO_ROLES.map((item) => (
              <button
                key={item.label}
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() => loginWith(item.username, item.password)}
              >
                Login as {item.label}
              </button>
            ))}
          </div>
          <form className="auth-form" onSubmit={handleSubmit} aria-label="Sign in form">
            <input
              type="text"
              aria-label="Username"
              placeholder="Username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
            <input
              type="password"
              aria-label="Password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              Sign In
            </button>
          </form>
        </div>
      )}
      {error && (
        <div className="alert alert-error" role="alert" style={{ marginBottom: 0 }}>
          {error}
        </div>
      )}
    </div>
  );
}
