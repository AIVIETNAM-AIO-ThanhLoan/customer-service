// Gọi API backend. Trang nhân viên gửi kèm mật khẩu ở header X-Staff-Token.
const BASE = "/api";

// Lỗi kiểm tra dữ liệu của FastAPI trả về mảng, không phải chuỗi
async function parse(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(typeof data.detail === "string" ? data.detail : `Lỗi ${res.status}`);
    err.status = res.status; // 403 ở /chat: khách cần đồng ý lại thông báo quyền riêng tư
    throw err;
  }
  return data;
}

async function request(path, { method = "GET", body, token, headers: extra = {} } = {}) {
  const headers = { "Content-Type": "application/json", ...extra };
  if (token) headers["X-Staff-Token"] = token;
  const res = await fetch(BASE + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  return parse(res);
}

// Tài khoản khách: phiên nằm trong cookie HttpOnly nên không cần gửi token ở đây
export const register = (body) => request("/auth/register", { method: "POST", body });
export const login = (body) => request("/auth/login", { method: "POST", body });
export const logout = () => request("/auth/logout", { method: "POST" });
export const me = () => request("/auth/me");
export const giveConsent = (version) => request("/auth/consent", { method: "POST", body: { version } });

// Xác minh email, quên mật khẩu, xác minh và đổi số điện thoại
export const verifyEmail = (token) => request("/auth/verify-email", { method: "POST", body: { token } });
export const resendVerifyEmail = () => request("/auth/verify-email/resend", { method: "POST" });
export const forgotPassword = (email) => request("/auth/forgot-password", { method: "POST", body: { email } });
export const resetPassword = (token, password) =>
  request("/auth/reset-password", { method: "POST", body: { token, password } });
export const changePhone = (phone, password) => request("/auth/phone", { method: "POST", body: { phone, password } });
export const resendOtp = () => request("/auth/phone/resend", { method: "POST" });
export const verifyPhone = (code) => request("/auth/phone/verify", { method: "POST", body: { code } });

// Cuộc trò chuyện của khách: server xác định theo tài khoản đang đăng nhập
export const chat = (message) => request("/chat", { method: "POST", body: { message } });

export const chatMessages = (afterId = 0) => request(`/chat/messages?after_id=${afterId}`);

// Ảnh của khách dùng cookie đăng nhập, nên dùng trực tiếp được trong <img src>
export const customerAttachmentUrl = (id) => `${BASE}/chat/attachments/${id}`;

// Khách gửi ảnh (kèm lời nhắn tùy chọn). Gửi multipart nên không đặt Content-Type thủ công.
export async function uploadImage(file, message = "") {
  const form = new FormData();
  form.append("message", message);
  form.append("file", file);
  return parse(await fetch(BASE + "/chat/image", { method: "POST", body: form }));
}

// Ảnh ở trang nhân viên cần header mật khẩu nên không dùng được trực tiếp trong <img src>
export async function fetchAttachment(token, id) {
  const res = await fetch(`${BASE}/staff/attachments/${id}`, { headers: { "X-Staff-Token": token } });
  if (!res.ok) throw new Error(`Lỗi ${res.status}`);
  return res.blob();
}

export const staffLogin = (token) => request("/staff/login", { token });

// Bản gốc của tin đã che dữ liệu cá nhân: cần thêm mật khẩu xem bản gốc (chỉ người được giao mới có)
export const revealMessage = (token, revealToken, id) =>
  request(`/staff/messages/${id}/reveal`, { method: "POST", token, headers: { "X-Reveal-Token": revealToken } });

// status: bot | open | closed (bỏ trống là tất cả); unread: chỉ ticket chưa đọc; q: từ khóa tìm kiếm
export function listTickets(token, { status, unread, q, limit = 20, offset = 0 } = {}) {
  const params = new URLSearchParams({ limit, offset });
  if (status) params.set("status", status);
  if (unread) params.set("unread", "true");
  if (q) params.set("q", q);
  return request(`/staff/tickets?${params}`, { token });
}

export const getTicket = (token, id) => request(`/staff/tickets/${id}`, { token });

export const replyTicket = (token, id, text) =>
  request(`/staff/tickets/${id}/reply`, { method: "POST", body: { text }, token });

export const markTicketRead = (token, id) =>
  request(`/staff/tickets/${id}/read`, { method: "POST", token });

export const closeTicket = (token, id) =>
  request(`/staff/tickets/${id}/close`, { method: "POST", token });

export const deleteTicket = (token, id) =>
  request(`/staff/tickets/${id}`, { method: "DELETE", token });

export const reopenTicket = (token, id) =>
  request(`/staff/tickets/${id}/reopen`, { method: "POST", token });
