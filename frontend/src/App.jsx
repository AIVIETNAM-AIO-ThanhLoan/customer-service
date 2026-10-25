import { ResetPassword, VerifyEmail } from "./AccountPages.jsx";
import Auth from "./Auth.jsx";
import Customer from "./Customer.jsx";
import Staff from "./Staff.jsx";

// "/" cho khách hàng, "/login" cho đăng nhập/đăng ký, "/staff" cho nhân viên,
// "/verify-email" và "/reset-password" mở từ link trong email
export default function App() {
  const path = window.location.pathname;
  if (path.startsWith("/staff")) return <Staff />;
  if (path.startsWith("/login")) return <Auth />;
  if (path.startsWith("/verify-email")) return <VerifyEmail />;
  if (path.startsWith("/reset-password")) return <ResetPassword />;
  return <Customer />;
}
