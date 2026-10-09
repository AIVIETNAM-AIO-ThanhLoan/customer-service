import { useEffect, useRef, useState } from "react";
import { chat, customerReplies } from "./api.js";

// Mã phiên lưu trong trình duyệt để nhân viên và khách có cùng một cuộc trò chuyện
function getSessionId() {
  try {
    let id = localStorage.getItem("chat_session_id");
    if (!id) {
      id = crypto.randomUUID();
      localStorage.setItem("chat_session_id", id);
    }
    return id;
  } catch {
    return crypto.randomUUID();
  }
}

export default function Customer() {
  const [sessionId] = useState(getSessionId);
  const [messages, setMessages] = useState([
    { role: "bot", text: "Xin chào! Mình là trợ lý của shop. Bạn cần hỗ trợ gì ạ?" },
  ]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const lastReplyId = useRef(0);
  const bottomRef = useRef(null);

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
  }, [messages]);

  async function send(e) {
    e.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", text }]);
    setBusy(true);
    try {
      const res = await chat(sessionId, text);
      setMessages((m) => [
        ...m,
        { role: "bot", text: res.response, escalated: res.source === "ESCALATE_TO_HUMAN" },
      ]);
    } catch (err) {
      setMessages((m) => [...m, { role: "error", text: `Không gửi được: ${err.message}` }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page customer">
      <header className="topbar">
        <h1>Hỗ trợ khách hàng</h1>
      </header>

      <main className="chat">
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}`}>
            {m.role === "staff" && <span className="label">Nhân viên</span>}
            <p>{m.text}</p>
            {m.escalated && <span className="note">Đã chuyển cho nhân viên hỗ trợ</span>}
          </div>
        ))}
        {busy && <div className="bubble bot typing">Đang trả lời...</div>}
        <div ref={bottomRef} />
      </main>

      <form className="composer" onSubmit={send}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Nhập câu hỏi của bạn..."
          maxLength={1000}
        />
        <button type="submit" disabled={busy || !input.trim()}>
          Gửi
        </button>
      </form>
    </div>
  );
}
