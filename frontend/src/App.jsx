import Customer from "./Customer.jsx";
import Staff from "./Staff.jsx";

// Hai trang: "/" cho khách hàng, "/staff" cho nhân viên
export default function App() {
  return window.location.pathname.startsWith("/staff") ? <Staff /> : <Customer />;
}
