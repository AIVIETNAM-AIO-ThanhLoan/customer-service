import { useEffect, useRef, useState } from "react";
import { ChangePhone, ConsentGate, VerifyBanner } from "./AccountTasks.jsx";
import { chat, chatMessages, customerAttachmentUrl, logout, me, uploadImage } from "./api.js";
import "./customer.css";

const GREETING = "Xin chào! Mình là trợ lý của shop. Bạn cần hỗ trợ gì ạ?";
const HANDOFF_NOTE = "Nhân viên đang hỗ trợ bạn. Vui lòng chờ trong giây lát.";
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/gif", "image/webp"];
const MAX_IMAGE_BYTES = 5 * 1024 * 1024; // khớp với giới hạn ở backend
// Thanh nhắc xác minh email và số điện thoại phía trên khung chat. Đang ẩn: mỗi website bán hàng tự quyết
// có yêu cầu xác minh hay không. Bật lại (true) khi dùng ORDER_LOOKUP_REQUIRE_VERIFIED=true.
const SHOW_VERIFY_BANNER = false;

// Gợi ý nhanh: bấm vào sẽ gửi luôn câu hỏi tương ứng
const IDEAS = [
  { badge: "Ship", title: "Phí vận chuyển", text: "Phí ship bao nhiêu?" },
  { badge: "Trả", title: "Đổi trả hàng", text: "Chính sách đổi trả hàng như thế nào?" },
  { badge: "Pay", title: "Thanh toán", text: "Shop có những hình thức thanh toán nào?" },
  { badge: "NV", title: "Gặp nhân viên", text: "Tôi muốn gặp nhân viên" },
];

// Tin từ server có id; tin chỉ hiện trên trang này (đang gửi, lỗi, ghi chú) có key riêng
const BUBBLE_CLASS = { customer: "user", bot: "bot", staff: "staff" };
let localKey = 0;
const local = (kind, text, extra = {}) => ({ key: `local-${++localKey}`, kind, text, ...extra });

export default function Customer() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  // undefined: đang kiểm tra đăng nhập; null: chưa đăng nhập
  const [customer, setCustomer] = useState(undefined);
  const [noticeVersion, setNoticeVersion] = useState("");
  const [changingPhone, setChangingPhone] = useState(false);
  const [pending, setPending] = useState(null);
  const fileRef = useRef(null);
  const lastId = useRef(0);
  const bottomRef = useRef(null);
  const sendingRef = useRef(false); // khóa đồng bộ: `busy` là state nên không chặn được hai lần gửi sát nhau

  const hasUserMessage = messages.some((m) => m.sender === "customer" || m.kind === "pending");

  // Thêm tin từ server, bỏ qua tin đã có (lần hỏi định kỳ có thể trả lại tin vừa gửi)
  function addServerMessages(incoming, replaceKey) {
    for (const m of incoming) lastId.current = Math.max(lastId.current, m.id);
    setMessages((list) => {
      const base = replaceKey ? list.filter((m) => m.key !== replaceKey) : list;
      const seen = new Set(base.filter((m) => m.id).map((m) => m.id));
      return [...base, ...incoming.filter((m) => !seen.has(m.id))];
    });
  }

  function refreshAccount() {
    return me()
      .then((r) => {
        setCustomer(r.customer);
        setNoticeVersion(r.privacy_notice_version);
      })
      .catch(() => setCustomer(null));
  }

  useEffect(() => {
    refreshAccount();
  }, []);

  // Chỉ tải lại hội thoại khi đổi tài khoản, không phải mỗi lần thông tin tài khoản thay đổi (ví dụ vừa xác minh)
  const chatReady = customer && !customer.consent_required ? customer.id : null;

  // Đã đăng nhập và đã đồng ý: tải lịch sử, rồi hỏi định kỳ để nhận tin mới của nhân viên
  useEffect(() => {
    if (!chatReady) return;
    let stopped = false;
    lastId.current = 0;
    setMessages([]);
    chatMessages(0)
      .then((r) => !stopped && addServerMessages(r.messages))
      .catch((err) => !stopped && setMessages([local("error", `Không tải được lịch sử: ${err.message}`)]));

    const timer = setInterval(async () => {
      try {
        const r = await chatMessages(lastId.current);
        if (!stopped && r.messages.length) addServerMessages(r.messages);
      } catch {
        // Mất mạng tạm thời: thử lại ở lần sau
      }
    }, 4000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [chatReady]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  async function doLogout() {
    setMenuOpen(false);
    try {
      await logout();
    } finally {
      setCustomer(null);
    }
  }

  function showError(text) {
    setMessages((m) => [...m, local("error", text)]);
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
    const image = pending;
    if (busy || sendingRef.current || (!content && !image)) return;
    sendingRef.current = true;
    setInput("");
    setPending(null);

    // Hiện ngay tin đang gửi; khi server trả về thì thay bằng tin thật (có id)
    const draft = local("pending", content, { image: image?.url });
    setMessages((m) => [...m, draft]);
    setBusy(true);
    try {
      const res = image ? await uploadImage(image.file, content) : await chat(content);
      addServerMessages(res.messages, draft.key);
      if (res.source === "STAFF_HANDOFF") {
        // Nhân viên đang xử lý: bot im lặng, chỉ báo một lần để khách biết tin đã tới nơi
        setMessages((m) => (m[m.length - 1]?.kind === "note" ? m : [...m, local("note", HANDOFF_NOTE)]));
      }
    } catch (err) {
      setMessages((m) => m.filter((x) => x.key !== draft.key));
      showError(`Không gửi được: ${err.message}`);
      if (err.status === 403) refreshAccount(); // thông báo quyền riêng tư vừa đổi phiên bản: hiện lại để đồng ý
    } finally {
      if (image) URL.revokeObjectURL(image.url);
      sendingRef.current = false;
      setBusy(false);
    }
  }

  function onSubmit(e) {
    e.preventDefault();
    send(input);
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
                <p className="cs-menu-info">{customer.full_name}<br /><small>{customer.email}</small></p>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    setChangingPhone(true);
                  }}
                >
                  Đổi số điện thoại
                </button>
                <button type="button" role="menuitem" onClick={doLogout}>
                  Đăng xuất
                </button>
              </div>
            )}
          </div>
        </header>

        {customer.consent_required ? (
          <main className="cs-body">
            <ConsentGate version={noticeVersion} onDone={refreshAccount} />
          </main>
        ) : (
        <>
        {changingPhone && <ChangePhone onClose={() => setChangingPhone(false)} onChanged={refreshAccount} />}
        {SHOW_VERIFY_BANNER && !changingPhone && <VerifyBanner customer={customer} onChanged={refreshAccount} onAddPhone={() => setChangingPhone(true)} />}
        <main className="cs-body">
          {!hasUserMessage && (
            <section className="cs-hero">
              <h2>Xin chào {customer.full_name}!<br />Mình giúp gì được cho bạn?</h2>
              <p>Trợ lý đã sẵn sàng</p>
            </section>
          )}

          <div className="cs-thread">
            <div className="cs-bubble bot"><p>{GREETING}</p></div>
            {messages.map((m) =>
              m.id ? (
                <div key={m.id} className={`cs-bubble ${BUBBLE_CLASS[m.sender]}`}>
                  {m.sender === "staff" && <span className="cs-label">Nhân viên</span>}
                  {m.sender === "bot" && <span className="cs-label">Trợ lý tự động</span>}
                  {m.attachments.map((a) => (
                    <img key={a.id} className="cs-img" src={customerAttachmentUrl(a.id)} alt={a.filename} />
                  ))}
                  {m.text && <p>{m.text}</p>}
                </div>
              ) : m.kind === "pending" ? (
                <div key={m.key} className="cs-bubble user cs-sending">
                  {m.image && <img className="cs-img" src={m.image} alt="Ảnh đang gửi" />}
                  {m.text && <p>{m.text}</p>}
                </div>
              ) : (
                <div key={m.key} className={`cs-bubble ${m.kind === "note" ? "handoff" : "error"}`}>
                  <p>{m.text}</p>
                </div>
              )
            )}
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
            // Enter dùng để chốt chữ khi đang gõ tiếng Việt thì không được gửi form
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.nativeEvent.isComposing || e.keyCode === 229)) e.preventDefault();
            }}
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
        </>
        )}
      </div>
    </div>
  );
}
