import { useEffect, useRef, useState } from "react";
import { resetPassword, verifyEmail } from "./api.js";
import "./customer.css";

// Token nằm trong link của email: ?token=...
const tokenFromUrl = () => new URLSearchParams(window.location.search).get("token") || "";

function Shell({ title, children }) {
  return (
    <div className="cs-page">
      <div className="cs-phone cs-auth">
        <header className="cs-header">
          <span className="cs-header-spacer" />
          <h1>{title}</h1>
          <span className="cs-header-spacer" />
        </header>
        <div className="cs-auth-form">{children}</div>
      </div>
    </div>
  );
}

// Trang "/verify-email": mở từ link trong email xác minh
export function VerifyEmail() {
  const [state, setState] = useState({ busy: true, error: "" });
  const started = useRef(false); // React dev chạy effect hai lần; link chỉ dùng được một lần

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    verifyEmail(tokenFromUrl())
      .then(() => setState({ busy: false, error: "" }))
      .catch((err) => setState({ busy: false, error: err.message }));
  }, []);

  return (
    <Shell title="Xác minh email">
      {state.busy && <p>Đang xác minh...</p>}
      {!state.busy && !state.error && <p className="cs-form-info">Email của bạn đã được xác minh.</p>}
      {state.error && <p className="cs-form-error">{state.error}</p>}
      {!state.busy && <a className="cs-submit cs-gate-btn" href="/">Về trang chat</a>}
    </Shell>
  );
}

// Trang "/reset-password": mở từ link trong email quên mật khẩu
export function ResetPassword() {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e) {
    e.preventDefault();
    if (password !== confirm) return setError("Hai lần nhập mật khẩu không khớp");
    setError("");
    setBusy(true);
    try {
      await resetPassword(tokenFromUrl(), password);
      setDone(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <Shell title="Đặt lại mật khẩu">
        <p className="cs-form-info">Đã đổi mật khẩu. Mọi thiết bị đã bị đăng xuất, hãy đăng nhập lại.</p>
        <a className="cs-submit cs-gate-btn" href="/login">Đăng nhập</a>
      </Shell>
    );
  }
  return (
    <Shell title="Đặt lại mật khẩu">
      <form className="cs-auth-form cs-flush" onSubmit={onSubmit}>
        <label>
          <span>Mật khẩu mới (ít nhất 10 ký tự)</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password" minLength={10} maxLength={128} required />
        </label>
        <label>
          <span>Nhập lại mật khẩu mới</span>
          <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
            autoComplete="new-password" minLength={10} maxLength={128} required />
        </label>
        {error && <p className="cs-form-error">{error}</p>}
        <button type="submit" className="cs-submit" disabled={busy}>{busy ? "Vui lòng chờ..." : "Đổi mật khẩu"}</button>
      </form>
    </Shell>
  );
}
