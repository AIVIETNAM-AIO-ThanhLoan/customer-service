import { useState } from "react";
import { login, register } from "./api.js";
import "./customer.css";

// Trang "/login": đăng nhập hoặc tạo tài khoản khách hàng
export default function Auth() {
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ email: "", password: "", full_name: "", phone: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const isRegister = mode === "register";

  function update(field) {
    return (e) => setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  function switchMode(next) {
    setMode(next);
    setError("");
  }

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (isRegister) {
        await register({
          email: form.email,
          password: form.password,
          full_name: form.full_name,
          phone: form.phone || null,
        });
      } else {
        await login({ email: form.email, password: form.password });
      }
      window.location.href = "/";
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className="cs-page">
      <div className="cs-phone cs-auth">
        <header className="cs-header">
          <a className="cs-icon-btn" href="/" aria-label="Về trang chat">
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
              <path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </a>
          <h1>{isRegister ? "Tạo tài khoản" : "Đăng nhập"}</h1>
          <span className="cs-header-spacer" />
        </header>

        <div className="cs-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={!isRegister}
            className={!isRegister ? "active" : ""}
            onClick={() => switchMode("login")}
          >
            Đăng nhập
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={isRegister}
            className={isRegister ? "active" : ""}
            onClick={() => switchMode("register")}
          >
            Tạo tài khoản
          </button>
        </div>

        <form className="cs-auth-form" onSubmit={onSubmit}>
          {isRegister && (
            <label>
              <span>Họ và tên</span>
              <input
                value={form.full_name}
                onChange={update("full_name")}
                autoComplete="name"
                minLength={2}
                maxLength={100}
                required
              />
            </label>
          )}
          <label>
            <span>Email</span>
            <input
              type="email"
              value={form.email}
              onChange={update("email")}
              autoComplete="email"
              maxLength={254}
              required
            />
          </label>
          {isRegister && (
            <label>
              <span>Số điện thoại (không bắt buộc)</span>
              <input
                type="tel"
                value={form.phone}
                onChange={update("phone")}
                autoComplete="tel"
                maxLength={20}
                placeholder="0901234567"
              />
            </label>
          )}
          <label>
            <span>Mật khẩu{isRegister ? " (tối thiểu 8 ký tự)" : ""}</span>
            <input
              type="password"
              value={form.password}
              onChange={update("password")}
              autoComplete={isRegister ? "new-password" : "current-password"}
              minLength={isRegister ? 8 : 1}
              maxLength={128}
              required
            />
          </label>

          {error && <p className="cs-form-error">{error}</p>}

          <button type="submit" className="cs-submit" disabled={busy}>
            {busy ? "Vui lòng chờ..." : isRegister ? "Tạo tài khoản" : "Đăng nhập"}
          </button>
        </form>

        <p className="cs-auth-foot">
          {isRegister ? "Đã có tài khoản? " : "Chưa có tài khoản? "}
          <button type="button" className="cs-link" onClick={() => switchMode(isRegister ? "login" : "register")}>
            {isRegister ? "Đăng nhập" : "Tạo tài khoản"}
          </button>
        </p>
      </div>
    </div>
  );
}
