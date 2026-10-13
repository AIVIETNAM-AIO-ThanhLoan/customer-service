import Auth from "./Auth.jsx";
import Customer from "./Customer.jsx";
import Staff from "./Staff.jsx";

// "/" cho khách hàng, "/login" cho đăng nhập/đăng ký, "/staff" cho nhân viên
export default function App() {
  const path = window.location.pathname;
  if (path.startsWith("/staff")) return <Staff />;
  if (path.startsWith("/login")) return <Auth />;
  return <Customer />;
}
