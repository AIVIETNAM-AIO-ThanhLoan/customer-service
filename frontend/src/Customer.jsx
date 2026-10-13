import { useEffect, useRef, useState } from "react";
import { chat, customerReplies, logout, me, uploadImage } from "./api.js";
import "./customer.css";

const GREETING = "Xin chào! Mình là trợ lý của shop. Bạn cần hỗ trợ gì ạ?";
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/gif", "image/webp"];
const MAX_IMAGE_BYTES = 5 * 1024 * 1024; // khớp với giới hạn ở backend

// Gợi ý nhanh: bấm vào sẽ gửi luôn câu hỏi tương ứng
const IDEAS = [
  { badge: "Ship", title: "Phí vận chuyển", text: "Phí ship bao nhiêu?" },
  { badge: "Trả", title: "Đổi trả hàng", text: "Chính sách đổi trả hàng như thế nào?" },
  { badge: "Pay", title: "Thanh toán", text: "Shop có những hình thức thanh toán nào?" },
  { badge: "NV", title: "Gặp nhân viên", text: "Tôi muốn gặp nhân viên" },
];

// Mã phiên lưu trong trình duyệt để nhân viên và khách có cùng một cuộc trò chuyện
function newSessionId() {
  return crypto.randomUUID();
}

function getSessionId() {
  try {
    let id = localStorage.getItem("chat_session_id");
    if (!id) {
      id = newSessionId();
      localStorage.setItem("chat_session_id", id);
    }
    return id;
  } catch {
    return newSessionId();
  }
}

function saveSessionId(id) {
  try {
    localStorage.setItem("chat_session_id", id);
  } catch {
    // Trình duyệt chặn bộ nhớ: phiên vẫn chạy trong trang hiện tại
  }
}

const initialMessages = () => [{ role: "bot", text: GREETING }];

export default function Customer() {
  const [sessionId, setSessionId] = useState(getSessionId);
  const [messages, setMessages] = useState(initialMessages);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  // undefined: đang kiểm tra đăng nhập; null: chưa đăng nhập
  const [customer, setCustomer] = useState(undefined);
  const [pending, setPending] = useState(null);
  const fileRef = useRef(null);
  const lastReplyId = useRef(0);
  const bottomRef = useRef(null);

  const hasUserMessage = messages.some((m) => m.role === "user");

  // Chỉ chat khi đã đăng nhập
  useEffect(() => {
    me()
      .then((r) => setCustomer(r.customer))
      .catch(() => setCustomer(null));
  }, []);

  async function doLogout() {
    setMenuOpen(false);
    try {
      await logout();
    } finally {
      setCustomer(null);
    }
  }

  // Hỏi định kỳ xem nhân viên có trả lời không
  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const { replies } = await customerReplies(sessionId, lastReplyId.current);
        if (replies.length) {
          lastReplyId.current = replies[replies.length - 1].id;
          setMessages((m) => [
            ...m,
            ...replies.map((r) => ({ role: "staff", text: r.text })),
          ]);
        }
      } catch {
        // Mất mạng tạm thời: thử lại ở lần sau
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [sessionId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  function showError(text) {
    setMessages((m) => [...m, { role: "error", text }]);
  }

  // Ảnh được chọn nhưng chưa gửi: { file, url } với url là bản xem trước
  function pickFile(e) {
    const file = e.target.files?.[0];
    e.target.value = ""; // cho phép chọn lại cùng một file
    if (!file) return;
    if (!IMAGE_TYPES.includes(file.type)) return showError("Chỉ nhận ảnh JPEG, PNG, GIF hoặc WebP");
    if (file.size > MAX_IMAGE_BYTES) return showError("Ảnh vượt quá 5 MB");
    if (pending) URL.revokeObjectURL(pending.url);
    setPending({ file, url: URL.createObjectURL(file) });
  }

  function clearPending() {
    if (pending) URL.revokeObjectURL(pending.url);
    setPending(null);
  }

  async function send(text) {
    const content = text.trim();
    if (busy || (!content && !pending)) return;
    setInput("");

    if (pending) {
      const { file, url } = pending;
      setPending(null);
      setMessages((m) => [...m, { role: "user", text: content, image: url }]);
      setBusy(true);
      try {
        // Bot không đọc được ảnh nên ảnh được chuyển cho nhân viên
        const res = await uploadImage(sessionId, file, content);
        if (res.response) {
          setMessages((m) => [...m, { role: "bot", text: res.response, escalated: true }]);
        } else {
          setMessages((m) =>
            m[m.length - 1]?.role === "handoff" ? m : [...m, { role: "handoff", text: "Nhân viên đang hỗ trợ bạn. Vui lòng chờ trong giây lát." }]
          );
        }
      } catch (err) {
        showError(`Không gửi được ảnh: ${err.message}`);
      } finally {
        setBusy(false);
      }
      return;
    }

    setMessages((m) => [...m, { role: "user", text: content }]);
    setBusy(true);
    try {
      const res = await chat(sessionId, content);
      if (res.response) {
        setMessages((m) => [
          ...m,
          { role: "bot", text: res.response, escalated: res.source === "ESCALATE_TO_HUMAN" },
        ]);
      } else {
        // Nhân viên đang xử lý: bot không trả lời, chỉ báo để khách biết tin đã tới nơi
        setMessages((m) =>
          m[m.length - 1]?.role === "handoff" ? m : [...m, { role: "handoff", text: "Nhân viên đang hỗ trợ bạn. Vui lòng chờ trong giây lát." }]
        );
      }
    } catch (err) {
      setMessages((m) => [...m, { role: "error", text: `Không gửi được: ${err.message}` }]);
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(e) {
    e.preventDefault();
    send(input);
  }

  // Bắt đầu cuộc trò chuyện mới: phiên mới, lịch sử trên màn hình được xóa
  function newChat() {
    const id = newSessionId();
    saveSessionId(id);
    lastReplyId.current = 0;
    setSessionId(id);
    setMessages(initialMessages());
    setMenuOpen(false);
  }

  function goBack() {
    if (window.history.length > 1) window.history.back();
  }

  if (customer === undefined) {
    return <div className="cs-page"><div className="cs-phone" /></div>;
  }

  if (customer === null) {
    return (
      <div className="cs-page">
        <div className="cs-phone cs-gate">
          <header className="cs-header">
            <h1>Chat</h1>
          </header>
          <section className="cs-gate-body">
            <h2>Vui lòng đăng nhập để chat với shop</h2>
            <p>Đăng nhập để chúng tôi giữ lịch sử hỗ trợ và trả lời đúng khách hàng.</p>
            <a className="cs-submit cs-gate-btn" href="/login">Đăng nhập / Tạo tài khoản</a>
          </section>
        </div>
      </div>
    );
  }

  return (
    <div className="cs-page">
      <div className="cs-phone">
        <header className="cs-header">
          <button type="button" className="cs-icon-btn" onClick={goBack} aria-label="Quay lại">
            <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
              <path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
          <h1>Chat</h1>
          <div className="cs-menu-wrap">
            <button
              type="button"
              className="cs-icon-btn"
              onClick={() => setMenuOpen((o) => !o)}
              aria-label="Tùy chọn"
              aria-expanded={menuOpen}
            >
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
                <circle cx="6" cy="12" r="1.8" fill="currentColor" />
                <circle cx="12" cy="12" r="1.8" fill="currentColor" />
                <circle cx="18" cy="12" r="1.8" fill="currentColor" />
              </svg>
            </button>
            {menuOpen && (
              <div className="cs-menu" role="menu">
                {customer ? (
                  <>
                    <p className="cs-menu-info">{customer.full_name}<br /><small>{customer.email}</small></p>
                    <button type="button" role="menuitem" onClick={doLogout}>
                      Đăng xuất
                    </button>
                  </>
                ) : (
                  <button type="button" role="menuitem" onClick={() => (window.location.href = "/login")}>
                    Đăng nhập / Tạo tài khoản
                  </button>
                )}
                <button type="button" role="menuitem" onClick={newChat}>
                  Cuộc trò chuyện mới
                </button>
              </div>
            )}
          </div>
        </header>

        <main className="cs-body">
          {!hasUserMessage && (
            <section className="cs-hero">
              <h2>Xin chào!<br />Mình giúp gì được cho bạn?</h2>
              <p>Trợ lý đã sẵn sàng</p>
            </section>
          )}

          <div className="cs-thread">
            {messages.map((m, i) => (
              <div key={i} className={`cs-bubble ${m.role}`}>
                {m.role === "staff" && <span className="cs-label">Nhân viên</span>}
                {m.image && <img className="cs-img" src={m.image} alt="Ảnh đã gửi" />}
                {m.text && <p>{m.text}</p>}
                {m.escalated && <span className="cs-note">Đã chuyển cho nhân viên hỗ trợ</span>}
              </div>
            ))}
            {busy && (
              <div className="cs-bubble bot cs-typing" aria-label="Đang trả lời">
                <span /><span /><span />
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {!hasUserMessage && (
            <section className="cs-ideas">
              <div className="cs-ideas-head">
                <span>Gợi ý phổ biến</span>
              </div>
              <div className="cs-ideas-grid">
                {IDEAS.map((idea) => (
                  <button
                    key={idea.title}
                    type="button"
                    className="cs-idea"
                    onClick={() => send(idea.text)}
                    disabled={busy}
                  >
                    <span className="cs-idea-badge">{idea.badge}</span>
                    <span className="cs-idea-title">{idea.title}</span>
                  </button>
                ))}
              </div>
            </section>
          )}
        </main>

        {pending && (
          <div className="cs-preview">
            <img src={pending.url} alt="Ảnh sắp gửi" />
            <span>{pending.file.name}</span>
            <button type="button" onClick={clearPending} aria-label="Bỏ ảnh">
              ×
            </button>
          </div>
        )}

        <form className="cs-composer" onSubmit={onSubmit}>
          <button
            type="button"
            className="cs-plus"
            onClick={() => fileRef.current?.click()}
            disabled={busy}
            aria-label="Đính kèm ảnh"
            title="Đính kèm ảnh"
          >
            +
          </button>
          <input
            ref={fileRef}
            type="file"
            accept={IMAGE_TYPES.join(",")}
            onChange={pickFile}
            hidden
          />
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={pending ? "Thêm lời nhắn (không bắt buộc)..." : "Nhập câu hỏi của bạn..."}
            maxLength={1000}
            aria-label="Nhập câu hỏi"
          />
          <button
            type="submit"
            className="cs-send"
            disabled={busy || (!input.trim() && !pending)}
            aria-label="Gửi"
          >
            <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
              <path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </form>
      </div>
    </div>
  );
}
