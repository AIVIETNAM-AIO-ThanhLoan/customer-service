import { useState } from "react";
import { forgotPassword, login, register } from "./api.js";
import PrivacyNotice from "./Privacy.jsx";
import "./customer.css";

// Trang "/login": đăng nhập, tạo tài khoản khách hàng, hoặc quên mật khẩu
export default function Auth() {
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ email: "", password: "", full_name: "", phone: "" });
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  const isRegister = mode === "register";
  const isForgot = mode === "forgot";

  function update(field) {
    return (e) => setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  function switchMode(next) {
    setMode(next);
    setError("");
    setInfo("");
  }

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    setInfo("");
    setBusy(true);
    try {
      if (isForgot) {
        setInfo((await forgotPassword(form.email)).message);
        setBusy(false);
        return;
      }
      if (isRegister) {
        await register({
          email: form.email,
          password: form.password,
          full_name: form.full_name,
          phone: form.phone,
          accept_privacy: accepted,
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
          <h1>{isForgot ? "Quên mật khẩu" : isRegister ? "Tạo tài khoản" : "Đăng nhập"}</h1>
          <span className="cs-header-spacer" />
        </header>

        {!isForgot && <div className="cs-tabs" role="tablist">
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
        </div>}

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
              <span>Số điện thoại di động (số dùng khi đặt hàng, sẽ nhận mã xác minh)</span>
              <input
                type="tel"
                value={form.phone}
                onChange={update("phone")}
                autoComplete="tel"
                maxLength={20}
                placeholder="0901234567"
                required
              />
            </label>
          )}
          {!isForgot && (
            <label>
              <span>Mật khẩu{isRegister ? " (ít nhất 10 ký tự, không dùng mật khẩu phổ biến)" : ""}</span>
              <input
                type="password"
                value={form.password}
                onChange={update("password")}
                autoComplete={isRegister ? "new-password" : "current-password"}
                minLength={isRegister ? 10 : 1}
                maxLength={128}
                required
              />
            </label>
          )}

          {isRegister && (
            <>
              <details className="cs-privacy-box">
                <summary>Đọc thông báo xử lý dữ liệu cá nhân</summary>
                <PrivacyNotice />
              </details>
              <label className="cs-check">
                <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} required />
                <span>Tôi đã đọc và đồng ý với thông báo xử lý dữ liệu cá nhân</span>
              </label>
            </>
          )}

          {error && <p className="cs-form-error">{error}</p>}
          {info && <p className="cs-form-info">{info}</p>}

          <button type="submit" className="cs-submit" disabled={busy || (isRegister && !accepted)}>
            {busy ? "Vui lòng chờ..." : isForgot ? "Gửi link đặt lại" : isRegister ? "Tạo tài khoản" : "Đăng nhập"}
          </button>
        </form>

        <p className="cs-auth-foot">
          {isForgot ? (
            <button type="button" className="cs-link" onClick={() => switchMode("login")}>Quay lại đăng nhập</button>
          ) : (
            <>
              {isRegister ? "Đã có tài khoản? " : "Chưa có tài khoản? "}
              <button type="button" className="cs-link" onClick={() => switchMode(isRegister ? "login" : "register")}>
                {isRegister ? "Đăng nhập" : "Tạo tài khoản"}
              </button>
              {!isRegister && (
                <>
                  <br />
                  <button type="button" className="cs-link cs-link-muted" onClick={() => switchMode("forgot")}>
                    Quên mật khẩu?
                  </button>
                </>
              )}
            </>
          )}
        </p>
      </div>
    </div>
  );
}
