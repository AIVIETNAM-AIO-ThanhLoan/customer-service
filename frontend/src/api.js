// Gọi API backend. Trang nhân viên gửi kèm mật khẩu ở header X-Staff-Token.
const BASE = "/api";

async function request(path, { method = "GET", body, token } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers["X-Staff-Token"] = token;
  const res = await fetch(BASE + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // Lỗi kiểm tra dữ liệu của FastAPI trả về mảng, không phải chuỗi
    throw new Error(typeof data.detail === "string" ? data.detail : `Lỗi ${res.status}`);
  }
  return data;
}

// Tài khoản khách: phiên nằm trong cookie HttpOnly nên không cần gửi token ở đây
export const register = (body) => request("/auth/register", { method: "POST", body });
export const login = (body) => request("/auth/login", { method: "POST", body });
export const logout = () => request("/auth/logout", { method: "POST" });
export const me = () => request("/auth/me");

export const chat =(session_id, message) =>
  request("/chat", { method: "POST", body: { session_id, message } });

// Khách gửi ảnh (kèm lời nhắn tùy chọn). Gửi multipart nên không đặt Content-Type thủ công.
export async function uploadImage(session_id, file, message = "") {
  const form = new FormData();
  form.append("session_id", session_id);
  form.append("message", message);
  form.append("file", file);
  const res = await fetch(BASE + "/chat/image", { method: "POST", body: form });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // Lỗi kiểm tra dữ liệu của FastAPI trả về mảng, không phải chuỗi
    throw new Error(typeof data.detail === "string" ? data.detail : `Lỗi ${res.status}`);
  }
  return data;
}

// Ảnh của ticket cần header mật khẩu nên không dùng được trực tiếp trong <img src>
export async function fetchAttachment(token, id) {
  const res = await fetch(`${BASE}/attachments/${id}`, { headers: { "X-Staff-Token": token } });
  if (!res.ok) throw new Error(`Lỗi ${res.status}`);
  return res.blob();
}

export const customerReplies = (session_id, after_id) =>
  request(`/chat/${session_id}/replies?after_id=${after_id}`);

export const staffLogin = (token) => request("/staff/login", { token });

export const listTickets = (token, status = "open") =>
  request(`/staff/tickets?status=${status}`, { token });

export const getTicket = (token, id) => request(`/staff/tickets/${id}`, { token });

export const replyTicket = (token, id, text) =>
  request(`/staff/tickets/${id}/reply`, { method: "POST", body: { text }, token });

export const markTicketRead = (token, id) =>
  request(`/staff/tickets/${id}/read`, { method: "POST", token });

export const closeTicket = (token, id) =>
  request(`/staff/tickets/${id}/close`, { method: "POST", token });
