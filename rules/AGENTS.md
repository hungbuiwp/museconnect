# MuseConnect — Quy tắc kết nối Muse (muse.ai) cho Antigravity

Khi người dùng gõ `@muse-img`, `@muse-content`, hoặc yêu cầu gọi Muse (`muse.ai`) để tạo ảnh / viết bài / chạy batch sản phẩm:

1. **Đọc và làm đúng theo skill `muse-connect`** (`skills/muse-connect/SKILL.md`).
2. **Ưu tiên gọi daemon cục bộ** tại `http://127.0.0.1:17878` (kèm header `X-Muse: 1`) hoặc chạy trực tiếp `MuseConnect.exe` / `python scripts/museconnect.py` trong thư mục plugin này.
3. **Kiểm tra trạng thái tài khoản** bằng lệnh `accounts` (hoặc `GET http://127.0.0.1:17878/accounts`), không gửi prompt `ask "check"`.
4. **Chạy nhiều ảnh/sản phẩm**: dùng lệnh `batch` để chạy song song theo cấu hình `slots` của người dùng; không tự ép `--account` trừ khi được yêu cầu.
5. **Bảo mật**: tuyệt đối không ghi cứng mật khẩu ứng dụng WordPress, khóa WooCommerce hay cookie/profile đăng nhập vào prompt hoặc repo; luôn đọc từ `.env` hoặc kho mã hóa DPAPI tại `~/.museconnect/`.
