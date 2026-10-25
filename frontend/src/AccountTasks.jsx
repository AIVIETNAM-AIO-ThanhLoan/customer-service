import { useState } from "react";
import { changePhone, giveConsent, resendOtp, resendVerifyEmail, verifyPhone } from "./api.js";
import PrivacyNotice from "./Privacy.jsx";

// Phải đồng ý với thông báo (phiên bản hiện tại) mới được chat
export function ConsentGate({ version, onDone }) {
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState("");

  async function submit() {
    try {
      await giveConsent(version);
      onDone();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <section className="cs-consent">
      <PrivacyNotice />
      <label className="cs-check">
        <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
        <span>Tôi đã đọc và đồng ý với thông báo xử lý dữ liệu cá nhân</span>
      </label>
      {error && <p className="cs-form-error">{error}</p>}
      <button type="button" className="cs-submit" disabled={!accepted} onClick={submit}>Đồng ý và bắt đầu chat</button>
    </section>
  );
}

// Thanh nhắc việc còn thiếu. Bot tra đơn đặt bằng số điện thoại của tài khoản; nếu server bắt buộc
// (verification_required) thì email và số điện thoại còn phải được xác minh, không thì xác minh là tùy chọn
export function VerifyBanner({ customer, onChanged, onAddPhone }) {
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function run(action, ok) {
    setError("");
    setMessage("");
    try {
      await action();
      setMessage(ok);
      onChanged();
    } catch (err) {
      setError(err.message);
    }
  }

  if (customer.email_verified && customer.phone_verified) return null;
  const required = customer.verification_required;
  return (
    <div className="cs-verify" role="status">
      <p>
        {!customer.phone
          ? "Thêm số điện thoại bạn dùng khi đặt hàng để trợ lý tra được đơn của bạn."
          : required
            ? "Xác minh tài khoản để trợ lý tra được đơn hàng của bạn."
            : "Xác minh email và số điện thoại (không bắt buộc) để bảo vệ tài khoản tốt hơn."}
      </p>
      {!customer.email_verified && (
        <p>
          Email chưa xác minh: mở link trong email gửi tới {customer.email}.{" "}
          <button type="button" className="cs-link" onClick={() => run(resendVerifyEmail, "Đã gửi lại email.")}>
            Gửi lại
          </button>
        </p>
      )}
      {!customer.phone && (
        <p>
          Tài khoản chưa có số điện thoại.{" "}
          <button type="button" className="cs-link" onClick={onAddPhone}>Thêm số</button>
        </p>
      )}
      {customer.phone && !customer.phone_verified && (
        <form
          className="cs-otp"
          onSubmit={(e) => {
            e.preventDefault();
            run(() => verifyPhone(code), "Đã xác minh số điện thoại.");
          }}
        >
          <span>Nhập mã 6 số gửi tới {customer.phone}</span>
          <input
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
            inputMode="numeric"
            autoComplete="one-time-code"
            aria-label="Mã xác minh"
          />
          <button type="submit" className="cs-link" disabled={code.length !== 6}>Xác minh</button>
          <button type="button" className="cs-link" onClick={() => run(resendOtp, "Đã gửi lại mã.")}>Gửi lại mã</button>
        </form>
      )}
      {message && <p className="cs-form-info">{message}</p>}
      {error && <p className="cs-form-error">{error}</p>}
    </div>
  );
}

// Đổi số điện thoại: cần mật khẩu, số chỉ đổi khi nhập đúng mã gửi tới số mới
export function ChangePhone({ onClose, onChanged }) {
  const [step, setStep] = useState("phone");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");

  async function submit(e) {
    e.preventDefault();
    setError("");
    try {
      if (step === "phone") {
        const res = await changePhone(phone, password);
        if (res.changed) {
          // Không bắt buộc xác minh: số đã đổi ngay; mã OTP nhập ở thanh nhắc nếu muốn
          onChanged();
          onClose();
          return;
        }
        setStep("code");
      } else {
        await verifyPhone(code);
        onChanged();
        onClose();
      }
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <form className="cs-verify cs-otp-form" onSubmit={submit}>
      {step === "phone" ? (
        <>
          <input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Số mới" required aria-label="Số điện thoại mới" />
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Mật khẩu" autoComplete="current-password" required aria-label="Mật khẩu" />
        </>
      ) : (
        <input value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="Mã 6 số gửi tới số mới" inputMode="numeric" autoComplete="one-time-code" aria-label="Mã xác minh" />
      )}
      {error && <p className="cs-form-error">{error}</p>}
      <div className="cs-row">
        <button type="submit" className="cs-link">{step === "phone" ? "Gửi mã" : "Xác minh"}</button>
        <button type="button" className="cs-link cs-link-muted" onClick={onClose}>Hủy</button>
      </div>
    </form>
  );
}
