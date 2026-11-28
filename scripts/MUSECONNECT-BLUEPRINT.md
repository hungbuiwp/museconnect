# MuseConnect: bản thiết kế để làm lại cho người khác

Tài liệu này mô tả MuseConnect đủ chi tiết để một lập trình viên viết lại từ đầu (hoặc tách khỏi Kidohomes) và giao
cho khách hàng khác. Nó khác với [museconnect-software.md](museconnect-software.md): tệp đó hướng dẫn **cài lại** trên
máy khác; tệp này mô tả **cách phần mềm được xây**, chỗ nào đang gắn cứng với Kidohomes và cần tách ra thành cấu hình.

Mã nguồn tham chiếu (bản hiện tại):

| Tệp | Dòng | Vai trò |
|---|---|---|
| [museconnect.py](museconnect.py) | ~2.570 | Lõi: tài khoản, trình duyệt, tác vụ, chế độ nhanh (HTTP), đăng WordPress, batch, giao diện Tk, CLI |
| [museconnect_v2.py](museconnect_v2.py) | ~1.290 | V2: quy trình sản phẩm trọn gói (Muse tra cứu → chọn ảnh → tạo ảnh → tự QA → Python đăng → xác thực) |
| [skills/](skills/) | 5 tệp .md | Bộ quy tắc đính kèm cho Muse ở V2 (được đóng gói vào exe) |
| [build.bat](build.bat) | 1 lệnh | PyInstaller → `dist/MuseConnect.exe` |
| [SKILL.md](../../.agents/skills/muse-connect/SKILL.md) | | Hướng dẫn để agent (Antigravity) gọi MuseConnect |

> [!WARNING]
> MuseConnect điều khiển giao diện web muse.ai bằng phiên đăng nhập thật của người dùng (không phải API chính thức).
> Trước khi giao cho người khác: kiểm tra điều khoản sử dụng của muse.ai, để mỗi khách tự đăng nhập tài khoản của họ,
> và nói rõ rằng muse.ai đổi giao diện là phần mềm có thể ngừng chạy cho tới khi sửa bộ chọn DOM (mục 5).

---

## 1. Phần mềm làm gì

- Nhận yêu cầu **tạo ảnh** hoặc **viết bài** (từ dòng lệnh, HTTP localhost, hoặc tệp batch).
- Mở muse.ai trong Chrome headless với profile đã đăng nhập, mở **một side chat mới cho mỗi việc**, dán prompt,
  đính kèm ảnh tham chiếu, chờ Muse trả lời xong.
- Tải ảnh kết quả về, chuyển WebP (giới hạn chiều rộng), hoặc tách khối JSON bài viết từ câu trả lời.
- Trả về **đúng một đối tượng JSON** trên stdout (log ở stderr) và lưu bản UTF-8 ra đĩa.
- Tuỳ chọn: tự đăng lên WordPress/WooCommerce qua REST (ảnh vào đúng vị trí sản phẩm, bài viết kèm meta SEO).
- Nhiều tài khoản muse.ai, nhiều tab song song mỗi tài khoản, tự đổi tài khoản khi hết quota.
- V2: chạy cả lô sản phẩm, Muse làm phần chuyên môn theo skill, Python làm phần máy móc và xác thực.

```mermaid
flowchart LR
    A["Agent / người dùng"] -->|"CLI hoặc HTTP 127.0.0.1:17878"| B["MuseConnect"]
    B -->|"CDP, mỗi việc một tab"| C["Chrome headless (profile mỗi tài khoản)"]
    C --> D["muse.ai"]
    B -->|"JSON + WebP"| A
    B -->|"REST, mật khẩu ứng dụng / khoá WC"| E["WordPress / WooCommerce"]
```

---

## 2. Công nghệ và phụ thuộc

| Thành phần | Dùng | Ghi chú |
|---|---|---|
| Python 3.12 | Ngôn ngữ | Chỉ thư viện chuẩn + 3 gói dưới |
| `playwright` 1.63 (sync API) | Điều khiển Chrome | `launch_persistent_context` + `connect_over_cdp` |
| `pillow` | WebP, khung ảnh, bảng QA | |
| `pystray` | Biểu tượng khay hệ thống | Chỉ Windows đã thử |
| `tkinter` | Cửa sổ quản lý | Có sẵn trong Python |
| `pyinstaller` | Đóng gói exe | `--onefile --collect-all playwright` |
| HTTP server | `http.server.ThreadingHTTPServer` | Không cần Flask |
| HTTP client | `urllib.request` | Không cần requests |
| Bảo mật mật khẩu | Windows DPAPI qua `ctypes` | macOS/Linux: hiện lưu thô, cần thay bằng keyring |

Trình duyệt **không** nằm trong exe: dùng Chrome đã cài (`channel="chrome"`), nếu không có thì Chromium của Playwright
ở `%LOCALAPPDATA%\ms-playwright`.

---

## 3. Kiến trúc lõi

### 3.1 Các lớp

```mermaid
flowchart TD
    CLI["main() / argparse"] --> RT["run_task(kind, text, args, take)"]
    HTTP["Daemon (HTTP)"] --> RT
    BATCH["cmd_batch"] -->|"POST /run"| HTTP
    RT -->|"take = local_take"| LT["Mở Chrome riêng cho 1 lần gọi"]
    RT -->|"take = Daemon.take"| POOL["Pool (mỗi tài khoản)"]
    POOL --> OWN["Luồng chủ: giữ Chrome sống, --remote-debugging-port"]
    POOL --> SLOT["Luồng slot x N: mỗi luồng 1 tab qua CDP"]
    LT --> SESS["Session"]
    SLOT --> SESS
    SESS --> JS["PAGE_JS (đọc DOM muse.ai)"]
    RT --> WP["wp_publish (tuỳ chọn)"]
```

### 3.2 Thư mục dữ liệu `~/.museconnect/` (đổi bằng `MUSE_HOME`)

| Tệp | Nội dung |
|---|---|
| `accounts.json` | `{default, accounts: {<tên>: {added, logged_in, last_used, last_check, last_login, quota_until, speed_img, speed_content}}}` |
| `config.json` | `slots`, `ui_v2`, `v2_tab`, `v2_active`, `v2_per_account`, `project_dir` |
| `profiles/<tên>/` | Profile Chrome (cookie phiên). Có `.muse.lock` để khoá độc quyền |
| `sites.json` | Danh sách web WordPress (V2), mật khẩu dạng `dpapi:<base64>` |
| `skills/` | Bản skill người dùng sửa (ưu tiên hơn bản trong exe) |
| `v2/registry-<web>.json` | Phòng đã dùng, ảnh đại diện đạt theo mã thân |
| `v2/da-lam-<web>.json` | Phần đã đăng theo sản phẩm (để chạy tiếp) |
| `v2/tep-mo-coi-<web>.txt` | Tệp WordPress mồ côi cần xoá tay |
| `museconnect.log` | Log khi chạy ẩn, xoay vòng ở 5 MB |

Ghi `accounts.json` luôn qua tệp `.tmp` rồi `replace` (nguyên tử) và giữ `RLock` vì nhiều luồng cùng ghi.

### 3.3 Tài khoản và khoá profile

- Tên tài khoản: `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`.
- `ProfileLock`: khoá 1 byte trong `profiles/<tên>/.muse.lock` (`msvcrt.locking` trên Windows, `fcntl.flock` nơi khác),
  không chặn. Một profile chỉ một tiến trình dùng; không lấy được khoá → `account_busy`.
- `candidates(requested, exclude)`: tài khoản mặc định trước, rồi theo `last_used` cũ nhất; bỏ tài khoản
  `logged_in == false`, đang trong `quota_until`, hoặc đã thử trong lần gọi này.
- Hết quota: nhận diện bằng regex `QUOTA_RE` (Anh + Việt) trên câu trả lời **ngắn hơn 1.500 ký tự**; khoá tài khoản
  `MUSE_QUOTA_HOURS` (6) giờ. Mọi tài khoản bị khoá → `quota_all` kèm `quota_until`.
- Tốc độ: `speed_img`/`speed_content` = trung bình trượt `cũ*0.6 + mới*0.4` của thời gian Muse xử lý.

### 3.4 Đăng nhập

`login <tên>`: mở Chrome **có giao diện** với profile đó tại muse.ai, vòng lặp 1,5 giây kiểm `logged_in()` trên tab
cuối cùng; người dùng đóng hết cửa sổ thì kết thúc. Chưa nhận diện kịp thì mở ẩn lại để kiểm (`check_account`). Trước
khi mở, gọi daemon `POST /release?name=` để nó nhả profile.

---

## 4. Session: điều khiển một tab muse.ai

| Phương thức | Việc |
|---|---|
| `__init__(name, headless, cdp, args)` | Có `cdp`: `connect_over_cdp(cdp).contexts[0].new_page()`. Không: `launch_persistent_context(profile, viewport 1440x900)` |
| `open(url, wait=20)` | `goto(domcontentloaded, 45 s)`, thử lại 1 lần; chờ tới khi thấy ô nhập hoặc nút đăng nhập |
| `logged_in(st)` | `hasInput and not loginPrompt` |
| `attach(files)` | `input[type=file].set_input_files`; không có thì bấm nút Attach và bắt `file_chooser`. Chờ `2 s + 1,5 s/tệp` |
| `send(prompt, attach)` | Đánh dấu ô nhập (`data-muse-input`), đính kèm, dán (textarea: `fill`; contenteditable: Ctrl+A, Delete, `insert_text`), Enter. Ô còn chữ → bấm nút gửi, thử tới 12 lần khi có tệp (tệp còn đang tải lên) |
| `wait_reply(prompt, base, timeout, want, quiet, fast, echo)` | Vòng lặp 300 ms, xem mục 4.2 |
| `fetch_image(src)` | `data:` → base64; `http` → `ctx.request.get`; `blob:` hoặc lỗi → `fetch()` trong trang rồi trả base64 |

### 4.1 PAGE_JS: một hàm JS, nhiều `op`

Toàn bộ hiểu biết về DOM muse.ai nằm trong **một** chuỗi JS để dễ sửa khi họ đổi giao diện:

| `op` | Trả về |
|---|---|
| `mark` | Gắn `data-muse-input="1"` lên ô nhập, trả tên thẻ |
| `send` | Bấm nút gửi trong khung soạn (ưu tiên `aria-label` Send/Gửi, `type=submit`; không thì nút có svg ngoài cùng bên phải, loại attach/voice/model) |
| `newchat` | Bấm nút "New chat" (dự phòng) |
| `inspect` | URL, tiêu đề, mọi ô nhập, 60 nút đầu, 600 ký tự body (cho lệnh `inspect`) |
| `state` (mặc định) | `{url, hasInput, loginPrompt, generating, mode, turn, text, count, images[]}` |

Bộ chọn hiện dùng cho muse.ai (chế độ `items`):

- Tin nhắn: `[data-message-item]`, vai trò ở `data-message-role` = `user` | `assistant`, id ở `data-message-id`.
- Câu trả lời = mọi tin nhắn **sau tin nhắn user cuối cùng**; `turn` = id tin nhắn user đó.
- Đang sinh: có `[data-hatch-markdown-streaming="true"]` trong câu trả lời, hoặc nút có chữ stop/dừng trong khung soạn.
- Ô nhập: thứ tự thử `div[contenteditable][role=textbox]`, Lexical editor, `textarea[placeholder]`, `textarea`,
  `div[contenteditable]`; bỏ phần tử trong dialog/modal và phần tử nhỏ hơn 50x10 px.
- Ảnh thật: `naturalWidth` và `naturalHeight` ≥ 200.
- Nút đăng nhập: text khớp `log in|sign in|đăng nhập|continue with …`.

Chế độ `generic` (dự phòng cho giao diện lạ): dò bong bóng chat theo `data-testid`/`article`/`class*=message`,
loại tin nhắn chứa đoạn đầu prompt, lấy ảnh nằm **sau** vị trí prompt trong DOM.

### 4.2 Thuật toán chờ trả lời

- Ghi `base` = trạng thái trước khi gửi. Ở chế độ `items` không cần so nội dung cũ (đã tách theo lượt).
- Ảnh mới = ảnh có `src` không nằm trong `base` và đã `complete`.
- Ảnh mình vừa đính kèm cũng hiện trong tin nhắn user: trong 15 giây đầu, mọi ảnh có tỉ lệ rộng/cao lệch dưới 0,02 so
  với tệp đính kèm được cho vào danh sách bỏ qua (`echo`).
- Điều kiện dừng, theo thứ tự:
  1. `fast="image"`: đủ số ảnh, ảnh nhỏ nhất rộng ≥ 512 px, danh sách ảnh đứng yên 2 giây.
  2. `fast=True` (JSON): `want()` đúng và nội dung đứng yên 0,6 giây.
  3. Không còn sinh, đứng yên `quiet` (2,5 s) và (đủ dữ liệu hoặc gặp câu hết quota hoặc đứng yên 20 s).
  4. Đứng yên 45 s dù nút Stop còn: coi như xong.
- Hết `timeout` mà chưa có chữ hoặc ảnh mới → `timeout`.
- Ghi `timing.first_text`, `timing.first_image`.

> [!IMPORTANT]
> Với JSON không được dừng khi "tìm thấy một JSON bất kỳ": lúc Muse đang gõ, khối con đầu tiên đã đóng ngoặc.
> Dùng `outer_json_complete()`: chỉ đúng khi khối bắt đầu từ dấu `{` **đầu tiên** đã giải mã được.

### 4.3 Tách JSON

- Ưu tiên nội dung trong khối ```` ```json ````, sau đó cả văn bản.
- Thử `raw_decode` tại mọi vị trí `{`, kèm biến thể sửa lỗi nhỏ (bỏ chú thích `//`, dấu phẩy thừa, ngoặc kép cong).
- `extract_json` (bài viết): đối tượng đầu tiên có `content_html` hoặc `title`.
- `extract_any_json` (V2): đối tượng **dài nhất** trong khối đầu tiên giải mã được.

---

## 5. Tác vụ

Mỗi tác vụ bắt đầu bằng `start_chat`: mở `https://muse.ai/thread/new` (hoặc URL `--thread` để sửa tiếp trong chat
cũ). Sau khi gửi, URL thành `/thread/<id>` và trả về trong `meta.thread_url`.

| `kind` | Hàm | Kết quả |
|---|---|---|
| `img` | `task_img` | Bọc prompt `"Tạo N ảnh theo mô tả sau…"` (trừ `--raw`), lưu `<out>/images/<slug>[-n].webp` |
| `content` | `task_content` | Bọc `CONTENT_PROMPT` (mẫu JSON bài SEO, chỉ thẻ h2/h3/p/ul/ol/li/table…), tách JSON; nếu `--images N`/`--featured` thì tạo tiếp từng ảnh trong cùng chat |
| `ask` | `route()` | `@muse-img` / `@muse-content` / câu tự nhiên (regex `IMG_HINT`) → `img` hoặc `content` |
| `json` | `task_json` | Gửi nguyên văn, chờ một khối JSON bất kỳ (dùng nội bộ cho V2) |

`run_task` bao quanh: kiểm tệp đính kèm, chọn tài khoản qua `take()`, gặp `quota`/`not_logged_in`/`account_busy` và
đang `auto` thì đổi tài khoản và ghi `switched_from`. Lỗi khác (trừ quota, chưa đăng nhập) chụp màn hình
`<out>/debug/error-<ts>.png` vào `meta.screenshot`.

### 5.1 Hợp đồng JSON đầu ra

```json
{
  "meta": {"ok": true, "type": "image", "account": "acc1", "switched_from": [], "created": "…",
           "seconds": 41.2, "thread_url": "https://muse.ai/thread/…", "json_path": "…",
           "timing": {"send": 3.1, "muse": 35.0, "fetch": 1.2, "first_text": 4.0, "first_image": 30.5, "total": 40.0}},
  "prompt": "…", "attached": ["…"], "note": "lời Muse nói kèm",
  "images": [{"file": "…/images/slug.webp", "filename": "slug.webp", "width": 1000, "height": 1000, "alt": "", "source_url": null}],
  "wp": {"ok": true, "product": 123, "position": 1, "media_id": 456, "url": "…", "featured": true, "deleted": []}
}
```

Bài viết (`type: content`) có thêm `title, slug, excerpt, seo_title, seo_description, focus_keyword, tags,
featured_image, inline_images[], content_html` (chỗ ảnh là `{{IMG_n}}`), `images_pending: "quota"` khi thiếu ảnh.

Lỗi: `{"meta": {"ok": false, "error_code": "…", "error": "…", …extra}}`, mã thoát 1.

| `error_code` | Ý nghĩa |
|---|---|
| `no_account`, `unknown_account`, `no_usable_account`, `not_logged_in` | Tài khoản |
| `quota`, `quota_all` | Hết hạn mức |
| `account_busy` | Profile đang bị giữ |
| `bad_attach`, `attach_failed` | Tệp đính kèm |
| `no_input`, `send_failed`, `timeout` | Giao diện muse.ai (xem `screenshot`, chạy `inspect`) |
| `no_json`, `no_image` | Muse trả lời sai dạng (`raw_text`) |
| `forbidden`, `not_found`, `daemon_lost` | HTTP / chế độ nhanh |
| `wp_config`, `wp_http`, `wp_network`, `wp_sku`, `wp_attach`, `wp_no_image`, `dpapi` | WordPress |

**stdout:** khi bị đọc qua pipe (không phải TTY) in JSON dạng ASCII `\uXXXX` vì Windows hay giải mã sai tiếng Việt;
tệp `json_path` luôn UTF-8.

---

## 6. Chế độ nhanh (daemon + pool)

### 6.1 Pool: một Chrome mỗi tài khoản, nhiều tab

- `endpoint()`: lấy `ProfileLock`, chọn cổng trống, khởi động **luồng chủ** mở `Session` headless với
  `--remote-debugging-port=<cổng>` và các cờ chống bóp tab nền
  (`--disable-background-timer-throttling`, `--disable-backgrounding-occluded-windows`,
  `--disable-renderer-backgrounding`, `--disable-features=CalculateNativeWinOcclusion`).
  Chờ `GET /json/version` trả lời.
- Luồng chủ **phải liên tục gọi `page.wait_for_timeout(250)`**. Nếu chỉ ngủ, kết nối Playwright này không xử lý sự
  kiện và tab mới / service worker mới bị treo khi tải `thread/new`.
- `call(fn)`: tăng `busy`, sinh thêm luồng slot nếu `threads < min(slots, busy)`, đẩy `(fn, box)` vào hàng chờ, đợi kết quả.
- Mỗi luồng slot giữ **một** `Session(cdp=…)` (Playwright sync chỉ chạy trên luồng tạo ra nó). Rảnh quá
  `MUSE_IDLE_MINUTES` (30) hoặc người dùng giảm `slots` thì thoát; luồng cuối cùng đóng Chrome.
- Lỗi lạ: bỏ tab; nếu `/json/version` chết thì tắt Chrome, lần sau mở lại (`gen` tăng để các slot tạo tab mới).
- `release()`: chờ việc đang chạy (tối đa 15 phút) rồi đóng Chrome, dùng khi đăng nhập lại / xoá tài khoản.

### 6.2 Chọn tài khoản trong daemon

`eta(n) = (busy_n // slots + 1) × speed_n` (mặc định 60 s), chọn nhỏ nhất, hoà thì theo thứ tự `candidates`.

### 6.3 HTTP API (chỉ `127.0.0.1`, bắt buộc header `X-Muse: 1`, kiểm cả `Host`)

| Phương thức | Đường dẫn | Thân | Việc |
|---|---|---|---|
| GET | `/`, `/accounts` | | Trạng thái: `app="MuseConnect"`, pid, tài khoản (busy, logged_in, quota_until, speed), `slots` |
| POST | `/img`, `/content`, `/ask` | prompt thô (UTF-8) | Tuỳ chọn ở query: `name, out, raw, attach` (lặp), `images, featured, n, max_width, thread, timeout, account` |
| POST | `/run` | `{"kind","text","opts"}` | Đường nội bộ: exe và batch chuyển việc vào daemon |
| POST | `/release?name=` | | Nhả Chrome của một tài khoản (hoặc tất cả) |
| POST | `/v2` | payload lượt chạy | Đưa lượt V2 vào tab trong cửa sổ |
| POST | `/v2pool?n=` | | Đổi số sản phẩm song song mỗi tài khoản ở V2 |

Lệnh `img/content/ask` của exe: nếu `daemon_alive()` (GET `/` trả `app == "MuseConnect"` trong 0,5 s) thì chuyển việc
qua `/run`, không thì tự mở Chrome cho lần gọi đó (chậm hơn 10–15 s). `--no-daemon`, `--show` ép chạy riêng.

### 6.4 Batch

`batch jobs.json`: mỗi việc `{kind, text | prompt_file, attach, name, raw, n, images, featured, max_width, thread,
timeout, account, out, sku, wp}`. Chưa có daemon thì tự bật trong tiến trình. Chạy `ThreadPoolExecutor(≤128)`, mỗi việc
một `POST /run`, **xong việc nào đăng WordPress việc đó**. Kết quả: `batch-<ts>.json` đầy đủ, bảng QA
`batch-<ts>-qa.jpg` (mỗi hàng ảnh gốc | ảnh Muse, vạch đỏ 50%/60% chiều cao), stdout bản gọn (đỡ token cho agent).

---

## 7. Đăng WordPress

### 7.1 Xác thực

- Lớp `WP(site)`: `origin` (nơi có `/wp-json`), `app_auth` = Basic(user, mật khẩu ứng dụng),
  `wc_auth` = Basic(ck, cs).
- Đường `/wp-json/wc/` dùng khoá WooCommerce nếu có, còn lại (`/wp/v2/media`, posts, tags) bắt buộc mật khẩu ứng dụng.
- Web mặc định đọc `.env` (`WP_ORIGIN, WP_APP_USER, WP_APP_PASSWORD, WC_CONSUMER_KEY, WC_CONSUMER_SECRET`), tìm từ
  `project_dir`, thư mục hiện tại, thư mục exe và các thư mục cha.
- Mọi GET thêm `_mc=<ns>` và `Cache-Control: no-cache` (máy chủ có lớp đệm REST theo URL). Lỗi 5xx / mạng thử lại 3 lần.

### 7.2 Ảnh sản phẩm (`wp_publish_image`)

1. Khoá theo `<web>:<sản phẩm>` để ảnh 1, 2, 3 xong cùng lúc vẫn ghi lần lượt.
2. Tìm sản phẩm theo ID hoặc SKU (SKU phải khớp đúng 1).
3. Tên tệp = đường dẫn sản phẩm (bỏ `/`, nối `-`), ảnh 1 không đuôi, ảnh N đuôi `-(N-1)`.
4. Xoá media trùng tên gốc trước khi tải (khác đuôi chỉ xoá nếu thuộc sản phẩm này hoặc không gắn đâu).
5. `POST /wp/v2/media`; WordPress đổi tên thì xoá và tải lại một lần; vẫn đổi thì ghi tệp mồ côi.
6. Đặt ảnh vào vị trí N trong danh sách ảnh không gian; ảnh có tên `ban-ve*` luôn ở cuối.
7. `PUT /wc/v3/products/<id>`; gặp `invalid_image_id` thì bỏ ID đó và gửi lại (tối đa 6 lần).
8. Đọc lại xác nhận media có trong sản phẩm; xoá ảnh cũ bị thay nếu nó chỉ thuộc sản phẩm này.

### 7.3 Bài viết (`wp_publish_post`)

Tải ảnh, thay `{{IMG_n}}` bằng `<figure><img></figure>`, xoá chỗ trống còn lại, tạo tag chưa có, `POST /wp/v2/posts`
với `status` (mặc định draft), `featured_media`, meta Rank Math (`rank_math_title/description/focus_keyword`);
`rank_math_saved` cho biết meta có được REST nhận không (cần đăng ký meta `show_in_rest` trên WP).

---

## 8. V2: quy trình sản phẩm trọn gói

Mỗi sản phẩm (URL hoặc mã) chạy trong **một side chat**, các bước sau tái dùng `thread_url` để Muse nhớ ngữ cảnh:

```mermaid
sequenceDiagram
    participant P as Python
    participant M as Muse
    participant W as WordPress
    P->>W: Tra sản phẩm (slug / SKU / search)
    P->>M: Skill đính kèm + p_research
    M-->>P: Hồ sơ JSON (mã, nguồn, link ảnh, thông số)
    P->>P: Tải trang nguồn, gom ảnh ứng viên (lọc theo token mã, bỏ host cấm)
    P->>M: p_choose + các ảnh ứng viên
    M-->>P: anh_goc / ban_ve / can_ghep
    P->>P: framed_reference: đặt ảnh gốc lên khung vuông đúng khuôn
    loop ảnh 1..3, tối đa 3 lần
        P->>M: p_image + khung
        M-->>P: Ảnh
        P->>M: p_qa (5 cửa) + ảnh gốc
        M-->>P: dat / loi_can_sua
    end
    P->>W: Đăng ảnh đạt, bản vẽ cuối thư viện
    P->>M: p_content (bài hiện tại)
    M-->>P: HTML + SEO + tự QA
    P->>W: PUT mô tả, mô tả ngắn, meta
    P->>W: Đọc lại, xác thực (vị trí, tên, mở được, không -1-1)
```

Điểm cần giữ khi làm lại:

- **Hàm `muse()`**: lỗi tạm (`exception, attach_failed, timeout, no_input, send_failed, daemon_lost, account_busy`)
  thử lại sau `15 s × lần`; JSON thiếu trường bắt buộc (`keys`) thì nhắn `REPAIR` trong cùng chat, tối đa 2 lần.
- **Khung đặt sẵn** (`FRAME = {1: (0.55, 0.50, 0.12), 2: (0.40, 0.62, 0.14), 3: (0.50, 0.46, 0.12)}` = chiều cao sản
  phẩm, tâm ngang, khoảng chân): tách sản phẩm khỏi nền trắng/trong suốt bằng bbox, đặt lên canvas 1024x1024. Muse chỉ
  vẽ phòng xung quanh, nên tỉ lệ ổn định hơn nhiều so với tả bằng chữ.
- **Hàng chờ tài khoản chung** (`POOL`): mỗi tài khoản có `per` suất (mặc định 1 sản phẩm); hết quota thì "nghỉ" tài
  khoản và thu dần suất. Nhiều web cùng chạy thì chia đều suất (`FAIR`).
- **Audit ảnh có sẵn**: Muse chấm ảnh đang có; đạt thì giữ (đổi tên nếu sai quy ước), không đạt mới tạo lại.
- **Chạy tiếp**: phần đã đăng ghi vào `da-lam-<web>.json`; lượt đang chạy ghi `config.v2_active` để tự chạy tiếp
  khi mở lại cửa sổ.
- **Kết luận mỗi sản phẩm**: `ĐÃ ĐĂNG`, `ĐĂNG MỘT PHẦN`, `CHƯA ĐĂNG`, `ĐẠT (CHƯA ĐĂNG)`, `KHÔNG TÌM THẤY`, `LỖI: …`.
- **Báo cáo**: `muse-output/v2/<web>/<giờ>/bao-cao.html` (tự làm mới 10 s) và `bao-cao.csv`.

---

## 9. Giao diện

- Không tham số → cửa sổ Tk 760x560 (exe ẩn console khi mở bằng double-click).
- Bảng tài khoản (tên, trạng thái, mặc định, dùng lần cuối); nút Thêm + đăng nhập, Đăng nhập lại, Kiểm tra tất cả,
  Đặt mặc định, Xoá; ô số luồng (1–32); ô thử lệnh.
- Các nút gọi lại **chính exe** bằng `subprocess` (`SELF + ["login", tên]`…) để Playwright chạy ở tiến trình riêng.
- Mở cửa sổ là bật daemon và `prewarm()` (mở sẵn muse.ai cho tài khoản đầu). Đóng / thu nhỏ → ẩn xuống khay (pystray,
  biểu tượng tròn tím chữ M); menu khay: Mở, Thoát.
- Ô "V2" chuyển sang notebook: mỗi web một tab (nhập URL/mã/CSV, lấy theo ngày, chọn phần, bảng tiến độ, mở báo cáo,
  mở thư mục skill) và tab "Cài đặt web" (tên, URL công khai, URL WordPress gốc, khoá WC, user + mật khẩu ứng dụng,
  Kiểm tra kết nối).

---

## 10. Chỗ đang gắn cứng với Kidohomes: cần tách khi giao cho người khác

| Vị trí | Hiện tại | Làm lại thành |
|---|---|---|
| `load_sites()` | Luôn chèn web `kidohomes` lấy từ `.env` | Không có web mặc định; khách tự thêm trong Cài đặt web |
| `museconnect_v2.BANNED` | `inaxvietnam.vn`, `kidohomes.vn` | Danh sách host cấm theo từng web trong `sites.json` |
| `p_research` | Thứ tự nguồn inax.com.vn → tdm.vn, loại sản phẩm thiết bị vệ sinh | Mẫu prompt theo ngành, lưu trong thư mục skill hoặc `prompts/*.md` |
| `p_image`, `p_qa`, `FRAME` | Bồn cầu, nắp, 5 cửa QA, khuôn 55/40/50% | Hồ sơ "ngành hàng" có khuôn và tiêu chí QA riêng |
| `resolve()` | Regex bỏ tiền tố hãng `inax|lixil|ariston|lorca|toto|caesar|viglacera` | Danh sách thương hiệu trong cấu hình web |
| `_wp_publish_image` | Điều kiện xoá ảnh cũ dùng `base.split("-inax-")` | Chỉ dựa vào `post == pid` hoặc tên tệp bắt đầu bằng `base` |
| `cmd_batch` | Ảnh gốc mặc định ở `nguon/<SKU>/anh-goc.*` | Thư mục ảnh gốc cấu hình được |
| `CONTENT_PROMPT`, các prompt V2, giao diện | Tiếng Việt | Tách chuỗi ra tệp ngôn ngữ nếu khách dùng tiếng khác |
| Meta SEO | Rank Math (`rank_math_*`) | Tuỳ chọn Rank Math / Yoast (`_yoast_wpseo_title`, `_yoast_wpseo_metadesc`) / không |
| `skills/` | Bộ skill thiết bị vệ sinh của Kidohomes | Bộ skill mẫu trung tính + hướng dẫn khách viết skill riêng |
| Biểu tượng, tên cửa sổ | "MuseConnect", màu tím | Tham số hoá nếu bán dạng white-label |
| `MUSE_HOME` | `~/.museconnect` | Giữ, hoặc đổi tên theo sản phẩm để không đụng bản cũ trên cùng máy |

Không bao giờ đóng gói vào exe hay gửi kèm: `.env`, `~/.museconnect/profiles/`, `sites.json` (mật khẩu DPAPI chỉ giải
được trên đúng tài khoản Windows đó), bất kỳ khoá `ck_`/`cs_` hay mật khẩu ứng dụng nào.

---

## 11. Cấu trúc đề xuất khi viết lại

```
museconnect/
  app.py              # main(), argparse, emit()
  config.py           # HOME, config.json, accounts.json, sites.json, secrets (DPAPI / keyring)
  accounts.py         # ProfileLock, candidates, quota, speed
  browser/
    page.js           # PAGE_JS tách ra tệp riêng, nạp lúc chạy
    session.py        # Session
    pool.py           # Pool, luồng chủ CDP
  tasks.py            # start_chat, task_img/content/json, route, run_task, tách JSON
  daemon.py           # HTTP server, take(), status()
  batch.py            # cmd_batch, contact_sheet
  publish/
    wordpress.py      # WP, upload, put_images
    product.py        # wp_publish_image
    post.py           # wp_publish_post (Rank Math / Yoast)
  v2/
    run.py            # Run, pool tài khoản, báo cáo
    sources.py        # page_images, collect_candidates
    frame.py          # FRAME, framed_reference
    prompts/          # p_research.md, p_choose.md, p_image.md, p_qa.md, p_content.md (theo ngành)
  ui/
    main_window.py    # Tk + khay
    v2_panel.py
  skills/             # bộ skill mặc định đóng gói
build.bat
```

Thứ tự làm, mỗi bước chạy được trước khi sang bước sau:

1. `config` + `accounts` + `login` + `accounts --check` (đăng nhập được, nhận diện được).
2. `Session` + `PAGE_JS` + `inspect` (thấy ô nhập, nút gửi trên muse.ai hiện tại).
3. `task_img` chạy riêng (không daemon): một ảnh về WebP, JSON đúng hợp đồng.
4. `task_content` + tách JSON.
5. Đổi tài khoản khi hết quota (giả lập bằng câu trả lời chứa "usage limit").
6. `Pool` + `Daemon` + HTTP + chuyển việc từ exe sang daemon.
7. `batch` + bảng QA.
8. Đăng WordPress (ảnh sản phẩm trước, bài viết sau).
9. Giao diện Tk + khay.
10. V2, với prompt và skill của ngành hàng mới.
11. Build exe, thử trên máy sạch không có Python.

---

## 12. Kiểm thử nghiệm thu

| # | Kiểm | Đạt khi |
|---|---|---|
| 1 | `MuseConnect.exe accounts` khi cửa sổ đang mở | `fast_mode: true`, tài khoản `logged_in: true` |
| 2 | `img --prompt-file req.txt --name test --out out` | `meta.ok`, có `out/images/test.webp` rộng ≤ 1000, `thread_url` dạng `/thread/<id>` |
| 3 | Gọi lại với `--thread <url>` | Muse sửa trong đúng chat cũ |
| 4 | `--attach anh.jpg` | Ảnh đính kèm **không** bị trả về như ảnh kết quả |
| 5 | `content --images 2 --featured` | JSON đủ trường, 3 ảnh, `{{IMG_1}}`/`{{IMG_2}}` có trong `content_html` |
| 6 | `curl` thiếu `X-Muse: 1` | HTTP 403 `forbidden` |
| 7 | Batch 20 ảnh, 2 tài khoản, slots 8 | Chạy song song, kết quả đúng thứ tự tệp, có `qa_sheet` |
| 8 | Một tài khoản hết quota giữa chừng | `switched_from` có tài khoản đó, việc vẫn xong ở tài khoản khác |
| 9 | Đăng ảnh vị trí 1, 2, 3 cùng lúc | Thứ tự đúng, tên `slug.webp`, `slug-1.webp`, `slug-2.webp`, không có `-1-1` |
| 10 | Đăng lại ảnh vị trí 2 | Ảnh cũ bị thay và bị xoá khỏi thư viện media |
| 11 | Tắt Chrome bằng Task Manager khi daemon đang chạy | Việc sau tự mở lại Chrome, không treo |
| 12 | Exe trên máy sạch (không Python, có Chrome) | Mở được cửa sổ, đăng nhập, tạo ảnh |
| 13 | stdout qua PowerShell pipe | JSON đọc được, tiếng Việt đúng sau `ConvertFrom-Json` |

---

## 13. Bài học đã trả giá (giữ nguyên khi viết lại)

- Luồng giữ Chrome phải bơm sự kiện Playwright liên tục, nếu không tab mới treo.
- Mỗi việc một side chat; không dùng chat chính, nếu không Muse lẫn sản phẩm này với sản phẩm khác.
- Nhận ảnh kết quả theo "rộng ≥ 512 và đứng yên 2 s", không chờ Muse viết xong lời kèm (tiết kiệm 10–30 s/ảnh).
- Lọc ảnh đính kèm theo tỉ lệ khung trong 15 s đầu.
- REST GET luôn phá cache bằng tham số thời gian.
- WordPress coi `a.jpg` và `a.webp` là trùng tên gốc: xoá cả hai trước khi tải để không sinh `-1`.
- JSON từ Muse hay có dấu phẩy thừa, ngoặc kép cong, chú thích: sửa nhẹ trước khi giải mã, thiếu trường thì nhắn lại
  trong cùng chat thay vì mở chat mới.
- In JSON dạng ASCII khi stdout là pipe trên Windows.
- 48 tab trên một máy từng làm treo: tăng số luồng từ từ và theo dõi log.
