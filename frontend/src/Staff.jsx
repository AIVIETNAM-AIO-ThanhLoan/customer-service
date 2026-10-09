import { useEffect, useState } from "react";
import { closeTicket, getTicket, listTickets, replyTicket, staffLogin } from "./api.js";

export default function Staff() {
  const [token, setToken] = useState(() => sessionStorage.getItem("staff_token") || "");
  const [authed, setAuthed] = useState(false);
  const [loginError, setLoginError] = useState("");
  const [tickets, setTickets] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");

  async function login(e) {
    e.preventDefault();
    try {
      await staffLogin(token);
      sessionStorage.setItem("staff_token", token);
      setAuthed(true);
      setLoginError("");
    } catch (err) {
      setLoginError(err.message);
    }
  }

  // Danh sách ticket mở, làm mới mỗi 5 giây
  useEffect(() => {
    if (!authed) return;
    const load = () =>
      listTickets(token)
        .then((r) => setTickets(r.tickets))
        .catch((err) => setError(err.message));
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [authed, token]);

  useEffect(() => {
    if (!authed || selectedId == null) return;
    getTicket(token, selectedId)
      .then(setDetail)
      .catch((err) => setError(err.message));
  }, [authed, token, selectedId, tickets]);

  async function send(e) {
    e.preventDefault();
    if (!reply.trim()) return;
    try {
      await replyTicket(token, selectedId, reply.trim());
      setReply("");
      setDetail(await getTicket(token, selectedId));
    } catch (err) {
      setError(err.message);
    }
  }

  async function close() {
    try {
      await closeTicket(token, selectedId);
      setSelectedId(null);
      setDetail(null);
      setTickets(await listTickets(token).then((r) => r.tickets));
    } catch (err) {
      setError(err.message);
    }
  }

  if (!authed) {
    return (
      <div className="page login">
        <form className="login-card" onSubmit={login}>
          <h1>Đăng nhập nhân viên</h1>
          <input
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Mật khẩu nhân viên"
          />
          <button type="submit" disabled={!token}>Đăng nhập</button>
          {loginError && <p className="error">{loginError}</p>}
        </form>
      </div>
    );
  }

  return (
    <div className="page staff">
      <header className="topbar">
        <h1>Nhân viên hỗ trợ</h1>
        <span className="count">{tickets.length} ticket đang mở</span>
      </header>

      {error && <p className="error banner">{error}</p>}

      <div className="split">
        <aside className="ticket-list">
          {tickets.length === 0 && <p className="empty">Chưa có ticket nào.</p>}
          {tickets.map((t) => (
            <button
              key={t.id}
              className={`ticket-item ${t.id === selectedId ? "active" : ""}`}
              onClick={() => setSelectedId(t.id)}
            >
              <strong>#{t.id}</strong>
              <span>{t.question}</span>
              <small>{new Date(t.created_at).toLocaleString("vi-VN")}</small>
            </button>
          ))}
        </aside>

        <section className="ticket-detail">
          {!detail && <p className="empty">Chọn một ticket để xem.</p>}
          {detail && (
            <>
              <div className="detail-head">
                <h2>Ticket #{detail.id}</h2>
                <button className="secondary" onClick={close}>Đóng ticket</button>
              </div>
              <div className="thread">
                <div className="bubble user"><p>{detail.question}</p></div>
                <div className="bubble bot">
                  <span className="label">Bot</span>
                  <p>{detail.bot_response}</p>
                </div>
                {detail.messages.map((m) => (
                  <div key={m.id} className="bubble staff">
                    <span className="label">Bạn</span>
                    <p>{m.text}</p>
                  </div>
                ))}
              </div>
              <form className="composer" onSubmit={send}>
                <input
                  value={reply}
                  onChange={(e) => setReply(e.target.value)}
                  placeholder="Trả lời khách hàng..."
                  maxLength={2000}
                />
                <button type="submit" disabled={!reply.trim()}>Gửi</button>
              </form>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
