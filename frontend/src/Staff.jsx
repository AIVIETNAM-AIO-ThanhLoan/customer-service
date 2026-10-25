import { useEffect, useRef, useState } from "react";
import {
  closeTicket,
  deleteTicket,
  fetchAttachment,
  getTicket,
  listTickets,
  markTicketRead,
  reopenTicket,
  replyTicket,
  revealMessage,
  staffLogin,
} from "./api.js";
import "./staff.css";

const PAGE_SIZE = 20;
const REFRESH_MS = 5000;

// Các tab: mỗi tab là một bộ lọc gửi lên server; số đếm lấy từ counts của server
const TABS = [
  { key: "open", label: "Cần hỗ trợ", filter: { status: "open" }, empty: "Chưa có cuộc trò chuyện nào cần hỗ trợ." },
  { key: "unread", label: "Chưa đọc", filter: { unread: true }, empty: "Bạn đã đọc hết tin nhắn.", alert: true },
  { key: "all", label: "Tất cả", filter: {}, empty: "Chưa có cuộc trò chuyện nào." },
  { key: "bot", label: "Chỉ bot", filter: { status: "bot" }, empty: "Chưa có cuộc trò chuyện nào chỉ do bot trả lời." },
  { key: "closed", label: "Đã đóng", filter: { status: "closed" }, empty: "Chưa có cuộc trò chuyện nào đã đóng." },
];

// Trạng thái hiển thị cho nhân viên, suy ra từ status và bot_paused
function statusOf(t) {
  if (t.status === "closed") return { key: "closed", label: "Đã đóng" };
  if (t.status === "bot") return { key: "bot", label: "Chỉ bot" };
  if (t.bot_paused) return { key: "handling", label: "Đang xử lý" };
  return { key: "waiting", label: "Cần hỗ trợ" };
}

const customerName = (t) => t.customer_name || (t.session_id ? `Khách ${t.session_id.slice(0, 8)}` : "Khách");
const initialOf = (name) => (name.trim()[0] || "?").toUpperCase();
const dateTime = (iso) => new Date(iso).toLocaleString("vi-VN");
const clock = (iso) => new Date(iso).toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });

// "5 phút trước", "2 giờ trước", "3 ngày trước": cột "Liên hệ lần cuối"
function ago(iso) {
  const seconds = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "Vừa xong";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} phút trước`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} giờ trước`;
  return `${Math.floor(seconds / 86400)} ngày trước`;
}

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

  if (failed) return <p className="st-note">Không tải được ảnh {att.filename}</p>;
  if (!src) return <p className="st-note">Đang tải ảnh...</p>;
  return (
    <a href={src} target="_blank" rel="noreferrer">
      <img className="st-att" src={src} alt={att.filename} />
    </a>
  );
}

function Avatar({ name, size = 36 }) {
  return (
    <span className="st-avatar" style={{ width: size, height: size, fontSize: size * 0.42 }}>
      {initialOf(name)}
    </span>
  );
}

function StatusBadge({ ticket }) {
  const s = statusOf(ticket);
  return <span className={`st-badge ${s.key}`}>{s.label}</span>;
}

export default function Staff() {
  const [token, setToken] = useState(() => sessionStorage.getItem("staff_token") || "");
  const [authed, setAuthed] = useState(false);
  const [checking, setChecking] = useState(() => Boolean(sessionStorage.getItem("staff_token")));
  const [loginError, setLoginError] = useState("");

  const [tab, setTab] = useState("open");
  const [page, setPage] = useState(0);
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState({ tickets: [], total: 0, counts: { all: 0, bot: 0, open: 0, unread: 0, closed: 0 } });
  const [loading, setLoading] = useState(false);
  const [updatedAt, setUpdatedAt] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");
  const threadEnd = useRef(null);
  // Bản gốc đã xem (id tin -> nội dung). Chỉ giữ trong bộ nhớ của trang, tải lại trang là mất
  const [originals, setOriginals] = useState({});
  const revealTokenRef = useRef("");

  async function showOriginal(id) {
    const revealToken = revealTokenRef.current || window.prompt("Mật khẩu xem bản gốc (mỗi lần xem đều được ghi lại):");
    if (!revealToken) return;
    try {
      const res = await revealMessage(token, revealToken, id);
      revealTokenRef.current = revealToken;
      setOriginals((o) => ({ ...o, [id]: res.text }));
    } catch (err) {
      revealTokenRef.current = "";
      window.alert(err.message);
    }
  }
  const sendingRef = useRef(false);
  const [sending, setSending] = useState(false);

  const refresh = () => setRefreshKey((k) => k + 1);

  function logout() {
    sessionStorage.removeItem("staff_token");
    setToken("");
    setAuthed(false);
    setSelectedId(null);
    setDetail(null);
  }

  function handleError(err) {
    // Mật khẩu bị đổi hoặc hết hiệu lực: quay về màn hình đăng nhập
    if (err.message.startsWith("Sai mật khẩu")) return logout();
    setError(err.message);
  }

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

  // Tải lại trang vẫn giữ đăng nhập nếu mật khẩu còn đúng
  useEffect(() => {
    if (!checking) return;
    staffLogin(token)
      .then(() => setAuthed(true))
      .catch(() => sessionStorage.removeItem("staff_token"))
      .finally(() => setChecking(false));
  }, []);

  // Gõ xong 300 ms mới tìm, và quay về trang đầu
  useEffect(() => {
    const timer = setTimeout(() => {
      setQ(searchInput.trim());
      setPage(0);
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Danh sách theo tab, tìm kiếm, trang; tự làm mới mỗi 5 giây
  useEffect(() => {
    if (!authed) return;
    let stopped = false;
    const filter = TABS.find((t) => t.key === tab).filter;
    const load = (showSpinner) => {
      if (showSpinner) setLoading(true);
      listTickets(token, { ...filter, q, limit: PAGE_SIZE, offset: page * PAGE_SIZE })
        .then((r) => {
          if (stopped) return;
          // Trang cuối bị trống sau khi đóng hết ticket: lùi về trang trước
          if (r.tickets.length === 0 && page > 0) return setPage(page - 1);
          setData(r);
          setUpdatedAt(new Date());
          setError("");
        })
        .catch((err) => !stopped && handleError(err))
        .finally(() => !stopped && setLoading(false));
    };
    load(true);
    const timer = setInterval(() => load(false), REFRESH_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [authed, token, tab, q, page, refreshKey]);

  // Chi tiết cuộc trò chuyện đang mở, làm mới mỗi 5 giây
  useEffect(() => {
    if (!authed || selectedId == null) return;
    let stopped = false;
    const load = () =>
      getTicket(token, selectedId)
        .then((d) => {
          if (stopped) return;
          setDetail(d);
          // Đang mở nghĩa là đã đọc: bỏ đánh dấu chưa đọc ngay trên danh sách
          if (d.staff_unread) {
            markTicketRead(token, selectedId).then(() => {
              if (stopped) return;
              setData((cur) => ({
                ...cur,
                tickets: cur.tickets.map((t) => (t.id === selectedId ? { ...t, staff_unread: false } : t)),
                counts: { ...cur.counts, unread: Math.max(0, cur.counts.unread - 1) },
              }));
            });
          }
        })
        .catch((err) => !stopped && handleError(err));
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [authed, token, selectedId]);

  useEffect(() => {
    threadEnd.current?.scrollIntoView({ block: "end" });
  }, [detail?.id, detail?.messages.length]);

  // Esc đóng panel chi tiết
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && closePanel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function openTicket(id) {
    if (id === selectedId) return;
    setDetail(null);
    setReply("");
    setSelectedId(id);
  }

  function closePanel() {
    setSelectedId(null);
    setDetail(null);
  }

  function switchTab(key) {
    setTab(key);
    setPage(0);
  }

  async function act(fn) {
    try {
      await fn();
      setDetail(await getTicket(token, selectedId));
      refresh();
    } catch (err) {
      handleError(err);
    }
  }

  async function remove() {
    const name = detail.customer?.full_name || customerName(detail);
    const ok = window.confirm(
      `Xóa vĩnh viễn cuộc trò chuyện với ${name}?\n\nToàn bộ tin nhắn và ảnh sẽ bị xóa, không thể khôi phục.`
    );
    if (!ok) return;
    try {
      await deleteTicket(token, detail.id);
      closePanel();
      refresh();
    } catch (err) {
      handleError(err);
    }
  }

  async function send(e) {
    e?.preventDefault();
    const text = reply.trim();
    // Khóa bằng ref chứ không bằng state: hai sự kiện gửi sát nhau (Enter hai lần, Enter rồi bấm nút) đều thấy
    // cùng một `reply` và state chưa kịp cập nhật giữa hai lần, nên chỉ ref chặn được lần thứ hai.
    if (!text || sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    setReply(""); // xóa ngay, không đợi máy chủ trả lời
    try {
      await replyTicket(token, selectedId, text);
      setDetail(await getTicket(token, selectedId));
      refresh();
    } catch (err) {
      setReply(text); // lỗi: trả lại nội dung để nhân viên gửi lại, không mất tin đã gõ
      handleError(err);
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }

  if (checking) return <div className="page" />;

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
            autoFocus
          />
          <button type="submit" disabled={!token}>Đăng nhập</button>
          {loginError && <p className="error">{loginError}</p>}
        </form>
      </div>
    );
  }

  const current = TABS.find((t) => t.key === tab);
  const from = data.total === 0 ? 0 : page * PAGE_SIZE + 1;
  const to = Math.min((page + 1) * PAGE_SIZE, data.total);
  const hasNext = (page + 1) * PAGE_SIZE < data.total;

  return (
    <div className={`st-app ${selectedId != null ? "with-panel" : ""}`}>
      <aside className="st-side">
        <span className="st-logo" title="Hỗ trợ khách hàng">H</span>
        <span className="st-nav active" title="Hội thoại">
          <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
            <path d="M4 5h16v11H9l-5 4z" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
          </svg>
          {data.counts.unread > 0 && <span className="st-dot">{data.counts.unread}</span>}
        </span>
        <button type="button" className="st-nav st-logout" onClick={logout} title="Đăng xuất" aria-label="Đăng xuất">
          <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
            <path d="M10 4H5v16h5M15 8l4 4-4 4M19 12H9" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </aside>

      <main className="st-main">
        <header className="st-top">
          <h1>Hội thoại khách hàng</h1>
          <div className="st-tools">
            <div className="st-search">
              <input
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Tìm tên khách, email, nội dung tin nhắn..."
                maxLength={100}
                aria-label="Tìm kiếm"
              />
              {searchInput && (
                <button type="button" onClick={() => setSearchInput("")} aria-label="Xóa tìm kiếm">×</button>
              )}
            </div>
            <button type="button" className="st-refresh" onClick={refresh} disabled={loading} title="Làm mới">
              <svg viewBox="0 0 24 24" width="18" height="18" className={loading ? "spin" : ""} aria-hidden="true">
                <path d="M20 12a8 8 0 1 1-2.5-5.8M20 4v5h-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
          </div>
        </header>

        <nav className="st-tabs" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={tab === t.key}
              className={tab === t.key ? "active" : ""}
              onClick={() => switchTab(t.key)}
            >
              {t.label}
              <span className={`st-count ${t.alert && data.counts.unread > 0 ? "alert" : ""}`}>
                {data.counts[t.key]}
              </span>
            </button>
          ))}
          <span className="st-updated">
            {updatedAt ? `Cập nhật ${updatedAt.toLocaleTimeString("vi-VN")}` : ""}
          </span>
        </nav>

        {error && <p className="st-error">{error}</p>}

        <div className="st-table-wrap">
          <table className="st-table">
            <thead>
              <tr>
                <th className="c-id">#</th>
                <th>Khách hàng</th>
                <th className="h-preview">Tin nhắn gần nhất</th>
                <th>Trạng thái</th>
                <th className="c-center">Liên hệ lần cuối</th>
                <th className="h-date">{tab === "closed" ? "Đóng lúc" : "Mở lúc"}</th>
              </tr>
            </thead>
            <tbody>
              {data.tickets.map((t) => {
                const name = customerName(t);
                return (
                  <tr
                    key={t.id}
                    className={`${t.id === selectedId ? "selected" : ""} ${t.staff_unread ? "unread" : ""}`}
                    onClick={() => openTicket(t.id)}
                  >
                    <td className={`c-id strip ${statusOf(t).key}`}>{t.id}</td>
                    <td>
                      <div className="st-customer">
                        <Avatar name={name} />
                        <div>
                          <div className="st-name">
                            {name}
                            {t.staff_unread && <span className="st-new">Mới</span>}
                          </div>
                          <small>{t.customer_email || "Chưa đăng nhập"}</small>
                        </div>
                      </div>
                    </td>
                    <td className="c-preview">{t.preview || "(chưa có tin nhắn)"}</td>
                    <td><StatusBadge ticket={t} /></td>
                    <td className="c-center c-ago" title={dateTime(t.last_activity_at)}>{ago(t.last_activity_at)}</td>
                    <td className="c-date">{dateTime(t.status === "closed" && t.closed_at ? t.closed_at : t.created_at)}</td>
                  </tr>
                );
              })}
              {data.tickets.length === 0 && !loading && (
                <tr className="empty">
                  <td colSpan={6}>{q ? `Không có kết quả cho "${q}".` : current.empty}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <footer className="st-pager">
          <span>{from} - {to} / {data.total}</span>
          <button type="button" onClick={() => setPage(page - 1)} disabled={page === 0} aria-label="Trang trước">‹</button>
          <button type="button" onClick={() => setPage(page + 1)} disabled={!hasNext} aria-label="Trang sau">›</button>
        </footer>
      </main>

      {selectedId != null && (
        <section className="st-panel" aria-label="Chi tiết cuộc trò chuyện">
          {!detail ? (
            <p className="st-note st-loading">Đang tải...</p>
          ) : (
            <>
              <header className="st-panel-head">
                <Avatar name={detail.customer?.full_name || customerName(detail)} size={44} />
                <div className="st-panel-who">
                  <strong>{detail.customer?.full_name || customerName(detail)}</strong>
                  <small>
                    {detail.customer
                      ? [detail.customer.email, detail.customer.phone].filter(Boolean).join(" · ")
                      : "Chưa đăng nhập"}
                  </small>
                </div>
                <StatusBadge ticket={detail} />
                <button type="button" className="st-x" onClick={closePanel} aria-label="Đóng panel">×</button>
              </header>

              <div className="st-panel-actions">
                <small>
                  {detail.status === "closed" && detail.closed_at
                    ? `Đóng lúc ${dateTime(detail.closed_at)}`
                    : `Mở lúc ${dateTime(detail.created_at)}`}
                </small>
                {detail.status === "closed" ? (
                  <span className="st-actions">
                    <button type="button" className="st-btn danger" onClick={remove}>Xóa</button>
                    <button type="button" className="st-btn" onClick={() => act(() => reopenTicket(token, detail.id))}>
                      Mở lại
                    </button>
                  </span>
                ) : (
                  <button type="button" className="st-btn" onClick={() => act(() => closeTicket(token, detail.id))}>
                    Đóng ticket
                  </button>
                )}
              </div>

              {detail.escalation_reason && (
                <p className="st-reason">
                  <strong>Lý do chuyển:</strong> {detail.escalation_reason}
                </p>
              )}

              {detail.status === "closed" && (
                <p className="st-closed-note">
                  Cuộc trò chuyện đã đóng nhưng vẫn được giữ lại. Trả lời hoặc bấm "Mở lại" để tiếp tục hỗ trợ, hoặc "Xóa" để xóa vĩnh viễn.
                </p>
              )}

              <div className="st-thread">
                {detail.messages.map((m) => (
                  <div key={m.id} className={`st-msg ${m.sender}`}>
                    <span className="st-msg-meta">
                      {m.sender === "customer" ? detail.customer?.full_name || "Khách" : m.sender === "bot" ? "Bot" : "Bạn"}
                      {" · "}{clock(m.created_at)}
                    </span>
                    <div className="st-bubble">
                      {m.attachments.map((att) => (
                        <AttachmentImage key={att.id} token={token} att={att} />
                      ))}
                      {m.text && <p>{originals[m.id] ?? m.text}</p>}
                      {m.has_original && !(m.id in originals) && (
                        <button type="button" className="st-reveal" onClick={() => showOriginal(m.id)}>
                          Xem bản gốc
                        </button>
                      )}
                      {m.id in originals && <span className="st-reveal-note">Bản gốc (số thẻ chỉ còn 4 số cuối)</span>}
                    </div>
                  </div>
                ))}
                <div ref={threadEnd} />
              </div>

              <form className="st-composer" onSubmit={send}>
                <textarea
                  value={reply}
                  onChange={(e) => setReply(e.target.value)}
                  onKeyDown={(e) => {
                    // Enter dùng để chốt chữ khi đang gõ tiếng Việt (isComposing, keyCode 229) thì không phải lệnh gửi
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) send(e);
                  }}
                  placeholder={
                    detail.status === "closed"
                      ? "Trả lời sẽ mở lại cuộc trò chuyện... (Enter để gửi)"
                      : "Trả lời khách hàng... (Enter để gửi, Shift+Enter xuống dòng)"
                  }
                  rows={2}
                  maxLength={2000}
                />
                <button type="submit" disabled={!reply.trim() || sending}>Gửi</button>
              </form>
            </>
          )}
        </section>
      )}
    </div>
  );
}
