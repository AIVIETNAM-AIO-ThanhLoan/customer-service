// Thông báo xử lý dữ liệu cá nhân, hiện khi đăng ký và khi khách phải đồng ý lại (phiên bản mới).
// Nội dung là bản nháp kỹ thuật: cần bộ phận pháp lý rà soát theo Luật Bảo vệ dữ liệu cá nhân và
// Nghị định 13/2023/NĐ-CP trước khi dùng thật, và cập nhật tên nhà cung cấp, thời hạn lưu, kênh liên hệ.
export default function PrivacyNotice() {
  return (
    <div className="cs-privacy">
      <h3>Thông báo xử lý dữ liệu cá nhân</h3>
      <p><strong>Dữ liệu chúng tôi xử lý:</strong> họ tên, email, số điện thoại của tài khoản; nội dung tin nhắn và ảnh bạn gửi.</p>
      <p><strong>Mục đích:</strong> trả lời câu hỏi, tra cứu đơn hàng của chính bạn, chuyển nhân viên hỗ trợ khi cần.</p>
      <p>
        <strong>Trợ lý tự động:</strong> câu hỏi được gửi tới nhà cung cấp mô hình ngôn ngữ (máy chủ có thể đặt ở
        nước ngoài) để hiểu ý bạn. Số điện thoại, email, số thẻ, số tài khoản và số giấy tờ được che trước khi gửi.
        Tin nhắn có dữ liệu cá nhân không được gửi cho trợ lý mà chuyển cho nhân viên.
      </p>
      <p>
        <strong>Lưu trữ:</strong> dữ liệu cá nhân trong tin nhắn được che khi lưu; bản gốc được mã hóa và chỉ người
        được giao quyền mới xem được, mỗi lần xem đều được ghi lại. Chúng tôi không lưu số thẻ đầy đủ.
      </p>
      <p>
        <strong>Quyền của bạn:</strong> xem, sửa, xóa dữ liệu, rút lại đồng ý hoặc phản đối xử lý. Gửi yêu cầu qua
        khung chat (gõ "gặp nhân viên") hoặc email hỗ trợ của shop.
      </p>
    </div>
  );
}
