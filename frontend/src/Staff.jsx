import { useEffect, useState } from "react";
import {
  closeTicket,
  fetchAttachment,
  getTicket,
  listTickets,
  markTicketRead,
  replyTicket,
  staffLogin,
} from "./api.js";

// Mã ngắn để nhận ra khách: mỗi khách có một session_id cố định trong trình duyệt
const customerTag = (sessionId) => `Khách ${sessionId.slice(0, 8)}`;

const timeText = (iso) =>
  new Date(iso).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });

// Hiển thị ảnh đính kèm: tải bằng token rồi đổi thành URL tạm của trình duyệt
function AttachmentImage({ token, att }) {
  const [src, setSrc] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let url = "";
    let cancelled = false;
    fetchAttachment(token, att.id)
      .then((blob) => {
        if (cancelled) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [token, att.id]);

  if (failed) return <p className="note">Không tải được ảnh {att.filename}</p>;
  if (!src) return <p className="note">Đang tải ảnh...</p>;
  return (
    <a href={src} target="_blank" rel="noreferrer">
      <img className="att-img" src={src} alt={att.filename} />
    </a>
  );
}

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
      .then((d) => {
        setDetail(d);
        // Đang mở ticket nghĩa là đã đọc: bỏ đánh dấu chưa đọc trên danh sách
        if (d.staff_unread) {
          markTicketRead(token, selectedId)
            .then(() =>
              setTickets((list) =>
                list.map((t) => (t.id === selectedId ? { ...t, staff_unread: false } : t))
              )
            )
            .catch((err) => setError(err.message));
        }
      })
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
        <span className="count">
          {tickets.filter((t) => t.staff_unread).length} chưa đọc · {tickets.length} đang mở
        </span>
      </header>

      {error && <p className="error banner">{error}</p>}

      <div className="split">
        <aside className="ticket-list">
          {tickets.length === 0 && <p className="empty">Chưa có ticket nào.</p>}
          {tickets.map((t) => (
            <button
              key={t.id}
              className={`ticket-item ${t.id === selectedId ? "active" : ""} ${t.staff_unread ? "unread" : ""}`}
              onClick={() => setSelectedId(t.id)}
            >
              <span className="ticket-title">
                <strong>#{t.id} · {t.customer_name || customerTag(t.session_id)}</strong>
                {t.staff_unread && <span className="new-badge">Mới</span>}
              </span>
              <span className="ticket-preview">{t.question}</span>
              <small>{new Date(t.last_activity_at).toLocaleString("vi-VN")}</small>
            </button>
          ))}
        </aside>

        <section className="ticket-detail">
          {!detail && <p className="empty">Chọn một ticket để xem.</p>}
          {detail && (
            <>
              <div className="detail-head">
                <div>
                  <h2>Ticket #{detail.id}</h2>
                  <small>
                    {detail.customer
                      ? `${detail.customer.full_name} · ${detail.customer.email}${detail.customer.phone ? ` · ${detail.customer.phone}` : ""}`
                      : `${customerTag(detail.session_id)} (chưa đăng nhập)`}
                    {" "}· mở lúc {new Date(detail.created_at).toLocaleString("vi-VN")}
                  </small>
                </div>
                <button className="secondary" onClick={close}>Đóng ticket</button>
              </div>
              <div className="thread">
                <div className="bubble user">
                  <span className="label">Khách · {timeText(detail.created_at)}</span>
                  {detail.attachments.map((att) => (
                    <AttachmentImage key={att.id} token={token} att={att} />
                  ))}
                  {detail.question !== "[Khách gửi ảnh]" && <p>{detail.question}</p>}
                </div>
                <div className="bubble bot">
                  <span className="label">Bot · {timeText(detail.created_at)}</span>
                  <p>{detail.bot_response}</p>
                </div>
                {detail.messages.map((m) => (
                  <div
                    key={m.id}
                    className={`bubble ${m.sender === "customer" ? "user" : m.sender === "bot" ? "bot" : "staff"}`}
                  >
                    <span className="label">
                      {m.sender === "customer" ? "Khách" : m.sender === "bot" ? "Bot" : "Bạn"} · {timeText(m.created_at)}
                    </span>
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
