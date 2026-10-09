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
  if (!res.ok) throw new Error(data.detail || `Lỗi ${res.status}`);
  return data;
}

export const chat = (session_id, message) =>
  request("/chat", { method: "POST", body: { session_id, message } });

export const customerReplies = (session_id, after_id) =>
  request(`/chat/${session_id}/replies?after_id=${after_id}`);

export const staffLogin = (token) => request("/staff/login", { token });

export const listTickets = (token, status = "open") =>
  request(`/staff/tickets?status=${status}`, { token });

export const getTicket = (token, id) => request(`/staff/tickets/${id}`, { token });

export const replyTicket = (token, id, text) =>
  request(`/staff/tickets/${id}/reply`, { method: "POST", body: { text }, token });

export const closeTicket = (token, id) =>
  request(`/staff/tickets/${id}/close`, { method: "POST", token });
