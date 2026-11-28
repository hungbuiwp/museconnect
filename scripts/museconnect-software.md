# MuseConnect: dựng lại trên máy khác

MuseConnect là một file exe độc lập (Python + Playwright) nối **Antigravity ↔ muse.ai**, không cần tiện ích trình duyệt.
Antigravity gửi yêu cầu tạo ảnh hoặc viết bài; MuseConnect gõ vào muse.ai, chờ Muse làm xong, lưu ảnh WebP và trả về
**một đối tượng JSON** để Antigravity đọc rồi đăng lên WordPress.

```
Antigravity ──(exe hoặc curl 127.0.0.1:17878)──▶ MuseConnect ──(Chrome headless, profile riêng mỗi tài khoản)──▶ muse.ai
     ▲                                                 │
     └──────────── JSON + ảnh WebP trong muse-output ◀─┘
```

## 1. Cần gì

| Thứ | Ghi chú |
|---|---|
| Windows 10/11 | Đã chạy trên Windows 11. Mã nguồn cũng chạy được trên macOS/Linux, nhưng phần khay hệ thống và build exe chỉ thử trên Windows. |
| Python 3.12 | Chỉ cần trên máy **build**. Máy chỉ chạy exe thì không cần Python. |
| Google Chrome | Nên có. Không có thì dùng Chromium của Playwright (bước 3). |
| Tài khoản muse.ai | Một hoặc nhiều tài khoản. |

Các tệp cần mang sang máy mới:

- `scripts/muse/museconnect.py`: mã nguồn chính.
- `scripts/muse/museconnect_v2.py`: chế độ V2.
- `scripts/muse/skills/`: bộ skill V2 đưa vào Muse (được đóng gói vào exe).
- `scripts/muse/build.bat`: lệnh build exe.
- `.agents/skills/muse-connect/SKILL.md`: skill để Antigravity biết cách gọi.
- Mục **"5. Muse (muse.ai) via MuseConnect"** trong `GEMINI.md` của project.
- Nếu làm ảnh thiết bị vệ sinh: `.agents/skills/san-pham-thiet-bi-ve-sinh/SKILL.md`.

**Không** mang thư mục `~/.museconnect/profiles` (phiên đăng nhập) sang máy khác. Hãy đăng nhập lại.

## 2. Cài thư viện (máy build)

```bash
pip install playwright==1.63.0 pillow pystray pyinstaller
```

```bash
python -m playwright install chromium
```

Phiên bản đã dùng: playwright 1.63.0, pillow 12.3.0, pystray 0.19.5, pyinstaller 6.22.3.

## 3. Build exe

Trong thư mục `scripts/muse`, chạy `build.bat`. Nó chứa đúng lệnh này:

```bash
python -m PyInstaller --noconfirm --onefile --console --name MuseConnect --collect-all playwright --hidden-import pystray._win32 --hidden-import museconnect_v2 --add-data "skills;skills" --workpath build --distpath dist --specpath build museconnect.py
```

(Chạy trong `scripts/muse`. `build.bat` dùng đường dẫn tuyệt đối cho `--add-data` vì `--specpath build` đổi thư mục gốc.)

Kết quả là `scripts/muse/dist/MuseConnect.exe` (khoảng 108 MB).

- `--collect-all playwright`: đóng gói driver Playwright vào exe.
- `--hidden-import pystray._win32`: cần cho biểu tượng khay hệ thống.
- **Trình duyệt không nằm trong exe.** Exe dùng Chrome đã cài; nếu không có, nó tìm Chromium của Playwright ở
  `%LOCALAPPDATA%\ms-playwright`. Máy chỉ chạy exe mà không có Chrome thì phải có thư mục đó: chạy
  `python -m playwright install chromium` một lần, hoặc chép `%LOCALAPPDATA%\ms-playwright` từ máy build sang.
- Đang chạy exe thì không ghi đè được: thoát MuseConnect (khay hệ thống → Thoát) trước khi build lại. Nếu vẫn báo
  tệp bị khoá, đổi tên exe cũ rồi build.

## 4. Lần chạy đầu

1. Chạy `dist\MuseConnect.exe` (không tham số) để mở cửa sổ quản lý.
2. Bấm **Thêm + đăng nhập**, đặt tên ngắn (ví dụ `CC37`). Một cửa sổ Chrome hiện ra: đăng nhập muse.ai như bình thường,
   rồi **đóng cửa sổ Chrome** để lưu phiên. Lặp lại cho từng tài khoản.
3. Đặt **Số luồng song song mỗi tài khoản** (mặc định 16, tối đa 32) rồi bấm Lưu.
4. Bấm **Ẩn xuống khay**. MuseConnect chạy nền ở chế độ nhanh: giữ sẵn Chrome và nghe ở `http://127.0.0.1:17878`.
   Đóng hoặc thu nhỏ cửa sổ cũng ẩn xuống khay; muốn tắt hẳn thì chuột phải biểu tượng khay → **Thoát**.
5. Kiểm tra: `MuseConnect.exe accounts`. Kết quả phải có `"fast_mode": true` và `"logged_in": true`.

Muốn chạy cùng Windows: tạo shortcut tới `MuseConnect.exe` trong thư mục `shell:startup`.

Dữ liệu nằm ở `%USERPROFILE%\.museconnect\`:

| Tệp | Nội dung |
|---|---|
| `accounts.json` | Danh sách tài khoản, mặc định, `quota_until`, tốc độ đo được (`speed_img`, `speed_content`) |
| `config.json` | `slots`: số luồng mỗi tài khoản |
| `profiles\<tên>\` | Profile Chrome (phiên đăng nhập) của từng tài khoản |

## 5. Nối với Antigravity

1. Chép `.agents/skills/muse-connect/SKILL.md` vào project.
2. Thêm mục "5. Muse (muse.ai) via MuseConnect" vào `GEMINI.md`. Các ý chính của mục này:
   - Trigger: `@muse-img`, `@muse-content`, hoặc câu tự nhiên nhắc tới Muse.
   - Tạo ảnh qua MuseConnect, **không** dùng `generate_image` của Gemini.
   - MuseConnect là kết nối **duy nhất** tới Muse; không dùng tiện ích hay script cũ.
   - Ảnh thiết bị vệ sinh theo skill `san-pham-thiet-bi-ve-sinh`.
   - Kiểm tra trạng thái bằng `MuseConnect.exe accounts`, không gửi `ask "check"`.
3. Nếu exe đặt ở chỗ khác `scripts\muse\dist\`, sửa đường dẫn trong skill và `GEMINI.md`.

Cách Antigravity gọi: ghi yêu cầu vào tệp UTF-8 rồi chạy một trong hai lệnh dưới.

```bash
scripts\muse\dist\MuseConnect.exe img --prompt-file muse-output\req.txt --raw --attach nguon\MA\anh-goc.jpg --name <slug> --out muse-output
```

```bash
curl.exe -s -H "X-Muse: 1" --data-binary "@muse-output\req.txt" "http://127.0.0.1:17878/img?raw=1&name=<slug>&out=<đường dẫn tuyệt đối>"
```

## 6. Lệnh

| Lệnh | Việc |
|---|---|
| `MuseConnect` | Cửa sổ quản lý tài khoản + chế độ nhanh + khay hệ thống |
| `serve` | Chế độ nhanh không giao diện |
| `login <tên>` / `remove <tên>` / `default <tên>` | Quản lý tài khoản |
| `accounts [--check]` | Liệt kê tài khoản (JSON); `--check` mở thử từng tài khoản |
| `slots [N]` | Xem hoặc đặt số luồng mỗi tài khoản |
| `img` / `content` / `ask` | Tạo ảnh / viết bài / tự phân loại theo câu |
| `batch <jobs.json> [--out] [--full]` | Chạy song song nhiều việc, tự đăng WordPress nếu việc có khoá `wp`, ghép ảnh QA, in kết quả gọn |
| `inspect` | Chẩn đoán giao diện muse.ai khi họ đổi DOM |

Tuỳ chọn của `img`, `content`, `ask`: `--prompt-file`, `--raw`, `--attach <tệp>` (lặp lại được), `--name <slug>`,
`--out <thư mục>`, `--images N` và `--featured` (cho content), `--n N`, `--max-width 1000`, `--thread <url>`,
`--timeout 300`, `--account auto|<tên>`, `--show` (hiện trình duyệt), `--no-daemon` (không chuyển sang chế độ nhanh).

HTTP (chỉ nhận từ `127.0.0.1`, bắt buộc header `X-Muse: 1`):

- `GET /` hoặc `GET /accounts`: trạng thái tài khoản, `busy`, `slots`, tốc độ.
- `POST /img|/content|/ask?…`: thân request là prompt; tuỳ chọn đặt trong query string.
- `POST /run`: JSON `{kind, text, opts}`; lệnh exe dùng đường này để chuyển việc sang chế độ nhanh.
- `POST /release?name=`: đóng Chrome của một tài khoản.

## 7. Cách nó hoạt động (để sửa khi muse.ai đổi)

- **Đọc trang muse.ai** (`PAGE_JS` trong mã nguồn):
  - Mỗi tin nhắn là một `[data-message-item]`, có `data-message-role` = `user` hoặc `assistant`.
  - Muse đang trả lời khi có `[data-hatch-markdown-streaming="true"]` hoặc nút Stop.
  - Ô nhập là `textarea[placeholder="Message"]`; đính kèm tệp qua `input[type=file]`.
- **Mỗi lệnh một side chat riêng:** mở `https://muse.ai/thread/new`. Sau khi gửi, URL thành
  `/thread/<id>` và được trả về trong `meta.thread_url`. Gọi lại với `--thread <url>` để Muse sửa tiếp trong đúng chat đó.
- **Chờ kết quả:**
  - Ảnh: trả kết quả ngay khi ảnh rộng từ 512 px và đứng yên 2 giây.
  - Bài viết: trả kết quả ngay khi khối JSON đóng ngoặc.
  - Ảnh của chính mình vừa đính kèm bị loại theo tỉ lệ khung.
- **Nhiều luồng:**
  - Mỗi tài khoản có một Chrome headless, mở bằng `--remote-debugging-port` và các cờ không làm chậm tab nền.
  - Tối đa `slots` luồng nối vào Chrome đó qua CDP, mỗi luồng điều khiển một tab riêng.
  - Tab mở khi cần; sau `MUSE_IDLE_MINUTES` không dùng thì tab và Chrome tự đóng.
- **Chọn tài khoản (`auto`):**
  - Chọn tài khoản xong sớm nhất theo công thức (số việc đang chạy ÷ slots + 1) × thời gian Muse xử lý gần đây.
  - Gặp tin nhắn hết quota thì đánh dấu tài khoản trong `MUSE_QUOTA_HOURS` giờ và tự chuyển sang tài khoản khác.
  - Mọi tài khoản đều hết quota thì trả lỗi `quota_all`.
- **Kết quả:**
  - Ảnh lưu WebP trong `<out>/images/`.
  - JSON lưu tại `meta.json_path`.
  - `meta.timing` ghi thời gian từng giai đoạn: `send`, `muse`, `fetch`.

Biến môi trường (không bắt buộc):

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `MUSE_PORT` | `17878` | Cổng chế độ nhanh |
| `MUSE_HOME` | `~/.museconnect` | Nơi lưu tài khoản, cấu hình, profile |
| `MUSE_SLOTS` | `16` | Số luồng nếu chưa đặt trong cửa sổ (`config.json` được ưu tiên) |
| `MUSE_IDLE_MINUTES` | `30` | Rảnh bao lâu thì đóng Chrome |
| `MUSE_QUOTA_HOURS` | `6` | Thời gian khoá tài khoản sau khi hết quota |
| `MUSE_BROWSER` | `chrome` | `chromium` để ép dùng Chromium của Playwright |
| `MUSE_URL` | `https://muse.ai/` | Địa chỉ muse.ai |

## 7b. Tự đăng WordPress (Python, không cần AI)

- Chạy ở tiến trình gọi lệnh (thư mục project). Đọc `WP_ORIGIN`, `WP_APP_USER`, `WP_APP_PASSWORD` từ biến môi trường
  hoặc `.env` của project (máy mới phải có `.env` này; không đưa vào git).
- **Ảnh sản phẩm** (`wp.product` hoặc `wp.sku`, `wp.position`):
  1. Tên tệp lấy theo đường dẫn sản phẩm.
  2. Xoá media trùng tên trước khi tải.
  3. Tải lên, đọc lại URL; WordPress thêm đuôi `-1` thì xoá và tải lại.
  4. Gắn ảnh vào đúng vị trí (1 = ảnh đại diện), đọc lại sản phẩm để xác nhận.
  5. Xoá ảnh cũ bị thay, nếu ảnh đó chỉ thuộc sản phẩm này.
  - Có khoá theo sản phẩm, nên ảnh 1, 2, 3 xong cùng lúc vẫn gắn đúng thứ tự.
- **Bài viết** (`kind: content`, `wp.status` = draft/publish):
  1. Tải ảnh lên, thay `{{IMG_n}}`, đặt ảnh đại diện.
  2. Tạo thẻ (tag) nếu chưa có.
  3. Ghi meta Rank Math: lưu được hay không xem `wp.rank_math_saved`.
- Máy chủ kidohomes có lớp đệm giữ các GET của REST API theo URL. Nếu đọc theo URL cũ sẽ ra **dữ liệu cũ**, ví dụ sản phẩm
  "không có ảnh" dù đã gắn. Vì vậy mọi GET đều thêm tham số `_mc=<thời gian>` và `Cache-Control: no-cache`.
  Script nào khác đọc REST cũng phải làm vậy.
- WP tự đồng bộ sang Astro; không cần chạy `fetch-data` sau mỗi sản phẩm.

## 7c. MuseConnect V2: Muse làm trọn, Python đăng (không cần Antigravity)

Bật bằng ô **"V2 (Muse làm trọn)"** trên cửa sổ MuseConnect (nhớ lựa chọn cho lần mở sau). Mã nguồn: `museconnect_v2.py`.

- **Mỗi web một tab**, kèm tab **⚙ Cài đặt web**. Mỗi web có:
  - tên và địa chỉ công khai;
  - **địa chỉ WordPress gốc** (nơi có `/wp-json`; với web Astro thì là tên miền ẩn, ví dụ `https://wp-origin.example.com`);
  - **Mã khách hàng / Mã bí mật khách hàng** WooCommerce (`ck_…`/`cs_…`), dùng cho các lệnh `/wc/v3/` (đọc, sửa sản phẩm);
  - **user + mật khẩu ứng dụng**, dùng để tải ảnh lên media (khoá WooCommerce không tải ảnh được).
  - Lưu ở `~/.museconnect/sites.json`. Mật khẩu được mã hoá DPAPI, nên **chép sang máy khác thì phải nhập lại**.
  - Web `kidohomes` mặc định lấy từ `.env`.
  - Nút **Kiểm tra kết nối** xác nhận đọc được WooCommerce và user có quyền tải ảnh, sửa sản phẩm.
- Mỗi tab có danh sách việc và lượt chạy riêng; nhiều tab chạy cùng lúc thì chia chung số luồng Muse.
  **Lấy danh sách** theo ngày đăng (WooCommerce `after`/`before`).
- **Chạy tiếp**: phần đã đăng được ghi ở `~/.museconnect/v2/da-lam-<web>.json`. Ô "Bỏ qua phần đã đăng ở lượt trước"
  (mặc định bật) giúp chạy lại sau khi hết quota hay bấm dừng mà không làm lại; bỏ tích để làm lại tất cả.
  Sổ phòng đã dùng và ảnh đại diện theo thân lưu riêng từng web (`registry-<web>.json`).

- **Đầu vào**: mỗi dòng một URL sản phẩm hoặc một mã, hoặc chọn tệp CSV (tự nhận ô là URL hay mã, bỏ cột STT/ghi chú).
  Tích các phần cần làm: Ảnh 1, Ảnh 2, Ảnh 3, Bản vẽ, Nội dung. Có ô "Yêu cầu thêm" gửi kèm cho Muse.
- **Bộ skill nằm trong exe** (thư mục `skills/` được đóng gói qua `--add-data`):
  - `0-quy-tac-museconnect-v2.md`: thứ tự ưu tiên, nguồn cấm, các quy tắc người dùng đã chốt.
  - `1-san-pham-thiet-bi-ve-sinh.md`: quy trình chính v2.
  - `2-anh-san-pham-dung-ma.md` và `2b-thuc-te-lap-dat.md`: kiến thức tỉ lệ và lắp đặt.
  - `3-viet-khong-giong-ai.md`: cách viết.

  Nút **"Mở thư mục skill"** chép bộ này ra `~/.museconnect/skills/` để sửa. Từ đó MuseConnect dùng bản đã sửa.
  Đổi skill trong project thì chép đè các tệp này rồi build lại.
- **Mỗi sản phẩm một side chat**:
  1. Python tra WP theo đường dẫn hoặc SKU.
  2. Muse đọc skill đính kèm, tìm đúng mã trên web, lập hồ sơ (JSON).
  3. Python tải các trang nguồn, gom ảnh ứng viên, bỏ nguồn cấm.
  4. Muse nhìn ảnh, chọn ảnh gốc và bản vẽ (hoặc ghép thân + nắp).
  5. Python đặt ảnh gốc lên **khung vuông đúng khuôn**, theo cách chắc nhất ở skill mục 3.2: ảnh 1 cao 55%, chân 12%;
     ảnh 2 cao 40%; ảnh 3 cao 50%.
  6. Muse vẽ phòng xung quanh, tự QA 5 cửa và đo khung; sai thì tạo lại, tối đa 3 lần.
  7. Ảnh đạt là Python đăng ngay vào đúng vị trí.
  8. Bản vẽ được đăng vào cuối thư viện ảnh.
  9. Muse viết hoặc sửa nội dung theo Bước 5; Python đăng (mô tả, mô tả ngắn, meta Rank Math).
  10. Python xác thực bằng dữ liệu thật trên WP: đúng vị trí, đúng tên, ảnh mở được, không đuôi `-1-1`, nội dung có mã.
- **Hiển thị**: bảng trong cửa sổ cập nhật từng bước, bấm đúp một ô để mở link. Báo cáo `muse-output/v2/<giờ>/bao-cao.html`
  (tự làm mới 10 giây, có ảnh, kết quả QA của Muse, danh sách xác thực ✓/✗) và `bao-cao.csv`.
- **Sổ đăng ký** `~/.museconnect/v2/registry.json`: các phòng đã dùng (để mỗi ảnh một phòng) và ảnh đại diện đã đạt
  theo thân (Muse dùng cho Cửa 5).
- Dòng lệnh: `MuseConnect.exe v2 [URL|mã|tệp.csv] --site <id> [--tu-ngay 2026-10-01 --den-ngay 2026-11-30]
  --parts anh1,anh2,anh3,ban-ve,noi-dung [--note "..."] [--no-post] [--lam-lai] [--khong-audit] [--trong-cua-so]`.
  Thêm `--trong-cua-so` để đưa lượt chạy vào đúng tab trong cửa sổ đang mở (có bảng theo dõi), thay vì chạy riêng.
- **Audit** (ô "Audit ảnh/bản vẽ có sẵn", mặc định bật; tắt bằng `--khong-audit`):
  - Ảnh đang có ở vị trí 1, 2, 3: Muse chấm 5 cửa so với ảnh gốc đúng mã. Đạt thì giữ (hiện "✓ có sẵn"; sai tên theo
    Bước 6 thì Python tải lại đúng tên); không đạt thì tạo mới.
  - Bản vẽ đang có: Muse kiểm theo Bước 4; đạt thì giữ, không đạt thì thay bằng bản vẽ đúng nguồn.
  - Tắt Audit khi muốn tạo lại toàn bộ (ví dụ inaxvietnam, nơi ảnh cũ sai hết).
- **Tài khoản**: mỗi tài khoản làm trọn 1 sản phẩm (một side chat) rồi mới nhận sản phẩm tiếp theo. Hàng chờ này dùng
  chung cho mọi tab, nên nhiều web chạy cùng lúc thì luân phiên. Muốn mỗi tài khoản làm N sản phẩm song song:
  `MuseConnect.exe v2-luong N`, có hiệu lực ngay khi đang chạy; số tab tự nâng theo. 48 tab trên một máy đã gây treo,
  nên tăng dần và theo dõi log.
- Log khi chạy ẩn: `~/.museconnect/museconnect.log`, gồm lỗi rơi trong luồng và lúc khởi động hay thoát.
- Thư mục project (chứa `.env` và `nguon/`): tự tìm từ thư mục exe đi lên; máy khác thì đặt `project_dir` trong
  `~/.museconnect/config.json`.

## 8. Lỗi thường gặp

| Hiện tượng | Xử lý |
|---|---|
| `not_logged_in` | Mở MuseConnect, chọn tài khoản → Đăng nhập lại |
| `account_busy` | Đang mở cửa sổ đăng nhập tài khoản đó, hoặc có tiến trình MuseConnect khác giữ profile: đóng rồi thử lại |
| `quota_all` | Mọi tài khoản hết quota; xem `meta.quota_until` hoặc thêm tài khoản |
| `timeout`, `no_input`, `send_failed` | Xem ảnh chụp ở `meta.screenshot`; chạy `MuseConnect.exe inspect` để xem muse.ai có đổi giao diện không |
| Exe báo không tìm thấy trình duyệt | Cài Chrome, hoặc chạy `python -m playwright install chromium` |
| Một tài khoản chậm hẳn (`speed_img` vài trăm giây) | Do phía Muse; MuseConnect tự dồn việc sang tài khoản nhanh hơn |
| Nhiều luồng bị `timeout` | Giảm số luồng trong cửa sổ MuseConnect |
| Tiếng Việt lỗi dấu khi in ra cửa sổ lệnh | Đặt `PYTHONIOENCODING=utf-8` (chỉ khi chạy bằng `python`, exe không bị) |
| Tab mới treo khi tải `muse.ai/thread/new` | Đã sửa: luồng giữ Chrome phải liên tục xử lý sự kiện Playwright (nếu chỉ ngồi chờ, tab và service worker mới bị treo) |
| Script đọc stdout ra chữ lỗi | Khi stdout bị đọc qua pipe, MuseConnect in JSON dạng ASCII (`\u…`); json nào cũng đọc đúng. Tệp `json_path` luôn UTF-8 |
| `wp_config` | Thiếu thông tin WordPress trong `.env` của project |
| `wp_filename` | WordPress vẫn đổi tên tệp sau khi đã xoá trùng: có tệp mồ côi cùng tên trên máy chủ, cần xoá bằng tay |
| `wp_sku` | SKU không khớp đúng 1 sản phẩm: ghi `wp.product` (ID) |
