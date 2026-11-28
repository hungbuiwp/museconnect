# MuseConnect — Antigravity Plugin

**MuseConnect** là plugin cho Antigravity giúp kết nối trực tiếp **Antigravity ↔ muse.ai** qua Playwright (Chrome headless, nhiều tài khoản, nhiều luồng song song, chế độ HTTP daemon `127.0.0.1:17878`, chế độ V2 làm trọn gói sản phẩm, và tự động đăng lên WordPress/WooCommerce qua REST API).

```text
Antigravity ──(CLI hoặc HTTP 127.0.0.1:17878)──▶ MuseConnect ──(Chrome headless / CDP)──▶ muse.ai
     ▲                                                │
     └──────────── JSON + ảnh WebP trong muse-output ◀┘
```

## Cấu trúc plugin

```text
museconnect/
├── plugin.json                     # Khai báo Antigravity plugin
├── README.md                       # Tài liệu cài đặt & sử dụng
├── requirements.txt                # Thư viện Python cần thiết
├── rules/
│   └── AGENTS.md                   # Quy tắc always-on cho Antigravity
├── skills/
│   └── muse-connect/
│       └── SKILL.md                # Hướng dẫn Antigravity gọi MuseConnect
└── scripts/
    ├── museconnect.py              # Lõi CLI, HTTP daemon, GUI quản lý, batch & WP publisher
    ├── museconnect_v2.py           # Quy trình V2 (Muse làm trọn gói, Python đăng & xác thực)
    ├── build.bat                   # Script build file thực thi độc lập dist/MuseConnect.exe
    ├── museconnect-software.md     # Hướng dẫn cài đặt chi tiết trên máy mới
    ├── MUSECONNECT-BLUEPRINT.md    # Bản thiết kế kiến trúc đầy đủ
    └── skills/                     # Bộ 5 skill V2 đính kèm cho Muse
```

## Cài đặt vào Antigravity

### Windows (PowerShell)

```powershell
git clone https://github.com/hungbuiwp/museconnect.git "$env:USERPROFILE\.gemini\config\plugins\museconnect"
```

### macOS / Linux

```bash
git clone https://github.com/hungbuiwp/museconnect.git ~/.gemini/config/plugins/museconnect
```

## Cài đặt môi trường chạy

Yêu cầu Python 3.10+ (khuyến nghị 3.12) và Google Chrome (hoặc Chromium của Playwright):

```bash
cd ~/.gemini/config/plugins/museconnect
pip install -r requirements.txt
python -m playwright install chromium
```

### Chạy trực tiếp bằng Python

```bash
python scripts/museconnect.py
```

### Hoặc đóng gói thành `MuseConnect.exe` (Windows)

```bat
scripts\build.bat
```

File kết quả sẽ được tạo tại `scripts\dist\MuseConnect.exe`.

## Lần chạy đầu

1. Mở giao diện quản lý (`python scripts/museconnect.py` hoặc `scripts\dist\MuseConnect.exe`).
2. Bấm **Thêm + đăng nhập**, nhập tên tài khoản ngắn và đăng nhập `muse.ai` trong cửa sổ Chrome mở ra, sau đó đóng Chrome để lưu phiên.
3. Cấu hình số luồng song song mỗi tài khoản và bấm **Ẩn xuống khay** để bật chế độ nhanh (`http://127.0.0.1:17878`).
4. Kiểm tra kết nối:
   ```bash
   python scripts/museconnect.py accounts
   ```

## Tài liệu chi tiết

- [Hướng dẫn dựng lại trên máy khác](scripts/museconnect-software.md)
- [Bản thiết kế kiến trúc MuseConnect](scripts/MUSECONNECT-BLUEPRINT.md)
- [Skill Antigravity `muse-connect`](skills/muse-connect/SKILL.md)

> **Lưu ý bảo mật:** Không đưa thư mục `~/.museconnect/profiles`, `sites.json` hay `.env` vào Git. Mỗi máy cần tự đăng nhập tài khoản `muse.ai` và cấu hình mật khẩu ứng dụng WordPress riêng.
