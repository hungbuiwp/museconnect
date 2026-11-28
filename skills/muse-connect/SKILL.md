---
name: muse-connect
description: Gọi Muse (muse.ai) qua MuseConnect để tạo ảnh hoặc viết content rồi lấy JSON đăng lên WordPress. Dùng khi người dùng gõ @muse-img, @muse-content, hoặc nói tự nhiên kiểu "bảo Muse tạo ảnh…", "nhờ Muse viết bài…". Ảnh thiết bị vệ sinh bắt buộc làm theo skill san-pham-thiet-bi-ve-sinh.
---

# MuseConnect — Antigravity gọi Muse

MuseConnect là một file exe độc lập (không cần tiện ích trình duyệt). Nó dùng phiên muse.ai đã đăng nhập sẵn,
gửi yêu cầu, chờ Muse làm xong và trả **một đối tượng JSON**. Hết quota thì tự đổi sang tài khoản khác.

- Exe / Script: `$env:USERPROFILE\.gemini\config\plugins\museconnect\scripts\dist\MuseConnect.exe` (hoặc `python "$env:USERPROFILE\.gemini\config\plugins\museconnect\scripts\museconnect.py"`, hoặc `scripts\muse\dist\MuseConnect.exe` nếu đặt trong workspace).
- Khi cửa sổ MuseConnect đang mở hoặc ẩn dưới khay hệ thống, nó giữ sẵn trình duyệt và nghe ở
  `http://127.0.0.1:17878` (**chế độ nhanh**). Không mở thì exe vẫn chạy được nhưng chậm hơn 10–15 giây mỗi lần.

## Quy trình nhanh (BẮT BUỘC khi làm nhiều ảnh/sản phẩm): `batch` + tự đăng WordPress

Antigravity chỉ làm phần cần AI: viết prompt (theo skill ảnh) và QA. Mọi việc máy móc do MuseConnect (Python) làm:
chạy Muse song song, tải ảnh, đặt tên theo Bước 6, tải lên WordPress qua REST API (mật khẩu ứng dụng trong `.env`),
gắn đúng vị trí trong sản phẩm, xoá ảnh cũ bị thay, đọc lại để xác nhận. **Không** tự viết script upload/đổi tên/gắn ảnh,
**không** chia việc theo tài khoản, **không** chạy `node scripts/fetch-data.mjs` sau mỗi sản phẩm (WP tự đồng bộ sang Astro).

1. Ghi prompt từng ảnh vào tệp UTF-8 (`muse-output\req_<slug>.txt`).
2. Ghi danh sách việc `muse-output\jobs-<nhóm>.json`:

```json
[
  {"kind": "img", "raw": true, "sku": "ACT-602+CW-H20VN", "name": "act602-h20-1",
   "prompt_file": "muse-output/req_act602_55129.txt",
   "wp": {"product": 55129, "position": 1, "alt": "Bồn cầu INAX ACT-602+CW-H20VN trong phòng tắm"}},
  {"kind": "img", "raw": true, "sku": "ACT-602+CW-H20VN", "name": "act602-h20-2",
   "prompt_file": "muse-output/req_act602_55129_2.txt", "wp": {"product": 55129, "position": 2}}
]
```

   - `sku`: tự đính kèm `nguon/<SKU>/anh-goc.*` (không có ảnh gốc thì việc đó báo lỗi, không tạo). Muốn ảnh khác thì ghi `"attach": ["..."]`.
   - `wp.product` (ID) hoặc `wp.sku`; `position` 1 = ảnh đại diện, 2, 3 = thư viện ảnh theo thứ tự.
     Tên tệp tự đặt theo Bước 6 (đường dẫn sản phẩm), chỉ ghi `wp.filename` khi cần khác.
   - Bỏ `wp` nếu chỉ muốn tạo ảnh, chưa đăng. Bài viết: `{"kind": "content", ..., "wp": {"status": "draft"}}`.
3. Chạy **một** lệnh, để chạy nền và chờ (đừng hỏi trạng thái liên tục; mỗi ảnh 30–60 giây, chạy song song):

```
scripts\muse\dist\MuseConnect.exe batch muse-output\jobs-<nhóm>.json --out muse-output
```

4. Đọc kết quả gọn trên stdout: `meta.ok_count`, `meta.wp_posted`, `meta.failed`, `meta.qa_sheet`, và từng dòng
   `results[]` (`file`, `thread_url`, `wp.url`, `wp.media_id`, `error`). Bản đầy đủ ở `meta.json_path`.
5. **QA bằng một ảnh**: mở `meta.qa_sheet`, mỗi hàng là ảnh gốc | ảnh Muse, hai vạch đỏ đánh dấu 50% và 60% chiều cao
   (đỉnh sản phẩm phải nằm giữa hai vạch). Ảnh nào sai: viết lại prompt, đưa đúng các việc đó vào một tệp jobs mới
   (thêm `"thread": "<thread_url cũ>"` để Muse sửa tiếp) rồi chạy `batch` lại. Ảnh mới tự thay ảnh cũ trên WP.
6. Chỉ sau khi QA xong cả nhóm mới báo người dùng. Không cần trigger đồng bộ.

Ảnh lẻ cũng có thể tự đăng: `MuseConnect.exe img ... --wp-product <ID> --wp-position 1 [--wp-alt "..."]`.

## Cách gọi

Luôn ghi yêu cầu vào một tệp UTF-8 (ví dụ `muse-output\req.txt`) rồi gọi, để không lỗi dấu nháy và xuống dòng.

**Nhanh nhất — gọi thẳng MuseConnect đang chạy** (`<loại>` là `img`, `content` hoặc `ask`):

```
curl.exe -s -H "X-Muse: 1" --data-binary "@muse-output\req.txt" "http://127.0.0.1:17878/<loại>?out=<đường dẫn tuyệt đối tới muse-output>&name=<slug>"
```

Tuỳ chọn đưa vào query string: `name`, `out`, `raw=1`, `attach=<đường dẫn tuyệt đối>` (lặp lại được), `images=N`,
`featured=1`, `n=N`, `max_width=1000`, `thread=<url>`, `timeout=300`, `account=<tên>`. Đường dẫn có ký tự đặc biệt
phải mã hoá URL. Lệnh trả về lỗi kết nối nghĩa là MuseConnect chưa mở: dùng cách dưới.

**Luôn chạy được — gọi exe** (tự chuyển sang chế độ nhanh nếu có):

```
scripts\muse\dist\MuseConnect.exe <loại> --prompt-file muse-output\req.txt --out muse-output [tuỳ chọn]
```

| Người dùng viết | Loại |
|---|---|
| `@muse-img <mô tả>` | `img` |
| `@muse-content <chủ đề>` | `content` |
| Câu tự nhiên nhắc tới Muse | `ask` (tự phân loại ảnh hay bài) |

Tuỳ chọn của exe: `--attach <tệp>` (lặp lại được), `--name <slug>`, `--raw` (gửi nguyên văn, không bọc prompt mẫu),
`--images N` và `--featured` (content: Muse tạo luôn ảnh trong bài, ảnh đại diện), `--n N`, `--max-width 1000`
(0 = giữ nguyên), `--thread <url>`, `--timeout 300`, `--account <tên>`, `--show` (hiện trình duyệt để xem).

JSON in ra stdout (log ở stderr) và được lưu tại `meta.json_path`. Không chạy song song nhiều lệnh hơn số tài khoản.

**Mỗi lệnh mới = một side chat riêng trên muse.ai** (để Muse không lẫn sản phẩm này với sản phẩm khác).
`meta.thread_url` có dạng `https://muse.ai/thread/<id>`. Muốn Muse sửa tiếp đúng ảnh vừa tạo thì gọi lại với
`--thread <meta.thread_url của chính lần đó>`; không có `--thread` là bắt đầu chat mới, Muse không nhớ ảnh trước.
`meta.timing` cho biết thời gian từng giai đoạn (`send`, `muse`, `fetch`); `muse` lớn là do Muse tự xử lý, không phải lỗi.

**Chạy nhiều ảnh cùng lúc:** mỗi tài khoản chạy song song nhiều tab muse.ai; số luồng mỗi tài khoản do người dùng
đặt trong cửa sổ MuseConnect (mặc định 16, xem bằng `MuseConnect.exe slots` hoặc trường `slots` của `/accounts`).
Antigravity **không tự giới hạn**: cứ phát song song tất cả lệnh cần chạy (mỗi lệnh một tiến trình nền), **không** thêm
`--account` (để `auto`). MuseConnect tự chạy tối đa `slots` × số tài khoản lệnh cùng lúc, chia cho tài khoản xong sớm
nhất và xếp hàng phần dư. Mỗi lệnh vẫn là một side chat riêng và trả JSON riêng. Ép `--account <tên>` chỉ khi
người dùng yêu cầu. Không tự đổi `slots`, đó là cấu hình của người dùng. Xem trạng thái: `MuseConnect.exe accounts` (có `busy`, `speed_img`
= số giây Muse xử lý gần đây) hoặc `curl.exe -s -H "X-Muse: 1" http://127.0.0.1:17878/accounts`.
`account_busy` khi người dùng đang mở cửa sổ đăng nhập của tài khoản đó: chờ họ đóng rồi gọi lại.

## Ảnh thiết bị vệ sinh: bắt buộc theo `san-pham-thiet-bi-ve-sinh`

Mọi ảnh không gian của bồn cầu, nắp, lavabo, vòi, sen, bồn tắm, bồn tiểu, phụ kiện phải làm đúng skill
`.agents/skills/san-pham-thiet-bi-ve-sinh/SKILL.md` (bản v2). Đọc skill đó trước; MuseConnect chỉ là công cụ tạo ảnh
ở Bước 3. Không gọi Muse khi chưa xong Bước 1–2 (bảng mã, hồ sơ nguồn) và chưa có ảnh gốc đã QA (mục 3.1).

Quy tắc khi gọi:

1. **Luôn đính kèm ảnh gốc**: `--attach nguon\<MÃ ĐẦY ĐỦ>\anh-goc.<đuôi>`. Chỉ đính kèm đúng một ảnh gốc này,
   không đính kèm riêng ảnh thân và ảnh nắp. Không có ảnh gốc thì không tạo ảnh.
2. **Gửi nguyên văn prompt 5 câu** của mục 3.4 (Giữ sản phẩm → Khung hình → Vị trí → Phòng → Kết) bằng `--raw`.
   Không tả kiểu dáng sản phẩm bằng chữ; gọi là "sản phẩm trong ảnh đính kèm". Ghi rõ con số của khuôn 3.2 / 3.3
   và "ảnh vuông 1:1" trong câu Khung hình.
3. **Mỗi ảnh một lần gọi**, đặt `--name` theo Bước 6: ảnh 1 `<slug>`, ảnh 2 `<slug>-1`, ảnh 3 `<slug>-2`.
   Giữ `--max-width 1000` (không vượt 2560 px để WordPress không thêm `-scaled`).
4. **QA ngay từng ảnh** theo 5 cửa của mục 3.5 trước khi sang ảnh sau: mở `images[0].file` cạnh ảnh gốc.
   Sai thì tạo lại, tối đa 3 lần: gọi lại với `--thread <meta.thread_url>` và vẫn `--attach` ảnh gốc, nêu đúng
   lỗi cần sửa và trỏ về ảnh ("giữ đường gờ nổi trên thân dưới đúng như ảnh đính kèm"). Vẫn sai sau 3 lần thì
   ghi `CHƯA ĐĂNG` vào `bao-cao.md`, không đăng.
5. **Bản vẽ kỹ thuật không bao giờ tạo bằng Muse** (Bước 4: chỉ lấy từ nguồn).
6. Nội dung sản phẩm viết theo Bước 5 từ `ho-so.md`. Nếu nhờ Muse viết, đưa toàn bộ số liệu trong `ho-so.md`
   vào yêu cầu, dặn "chỉ dùng số liệu được cung cấp, không tự thêm", rồi QA nội dung theo Bước 5.

### Lỗi đã gặp khi chạy thật (12/11/2026) — không lặp lại

| Lỗi | Đúng là |
|---|---|
| Chỉ tạo 1 ảnh rồi upload, thư viện ảnh sản phẩm vẫn giữ 2 ảnh AI cũ | Mỗi sản phẩm đủ 3 ảnh không gian mới (ảnh 1, 2, 3 theo 3.3), thay hết ảnh cũ. Khi người dùng bảo làm ảnh đại diện trước: chỉ ảnh 1, tên `<slug>` (không đuôi), gallery làm đợt sau và báo rõ "gallery chưa làm", không báo "hoàn tất 100%" |
| Đặt tên `inax-ac-832vn-khong-gian-kidohomes-v2.webp` | Tên theo slug sản phẩm (Bước 6): lấy slug từ URL sản phẩm, `--name <slug>`, `<slug>-1`, `<slug>-2`. Tên kiểu `-khong-gian-kidohomes-*` là tên cũ phải xoá |
| WordPress trả URL có đuôi `-1` mà vẫn dùng | URL không đúng y tên → xoá file vừa tải và file gây trùng, tải lại |
| Trigger đồng bộ trả `{"success": false, ... cURL error 28}` mà vẫn báo "đã live" | `success: false` là thất bại: thử lại, vẫn lỗi thì báo người dùng, không báo đã đăng |
| Prompt tả dáng bằng chữ ("bồn cầu 2 khối, 2 nút nhấn xả kép hình oval") | Chỉ gọi "sản phẩm trong ảnh đính kèm"; chỉ nhắc chi tiết cụ thể khi tạo lại vì mất chi tiết đó |
| Bồn cầu cao 61% ảnh mà vẫn cho qua Cửa 3 | Đo thật: ngoài 50–60% là sai khuôn, tạo lại |
| Dán mật khẩu ứng dụng WP, secret đồng bộ thẳng vào lệnh | Đọc từ `.env` của project (`os.environ`), không viết giá trị bí mật vào lệnh hay prompt |

Ảnh loại khác (bài blog, banner) không cần ảnh gốc; vẫn theo các skill chống ảnh AI của project.

## Đọc kết quả

Luôn kiểm tra `meta.ok` trước. `meta.seconds` là thời gian chạy, `meta.switched_from` cho biết đã đổi tài khoản.

**Tạo ảnh (`meta.type = "image"`)**

- `images[]` `{file, filename, width, height, alt}` → tệp WebP trên máy.
- `attached` → ảnh gốc đã gửi kèm. `prompt` → mô tả đã gửi. `note` → lời Muse nói kèm.

**Viết bài (`meta.type = "content"`)**

- `title`, `slug`, `excerpt` → tiêu đề, đường dẫn, tóm tắt.
- `seo_title`, `seo_description`, `focus_keyword` → Rank Math. `tags` → thẻ.
- `content_html` → nội dung; chỗ chèn ảnh là `{{IMG_1}}`, `{{IMG_2}}`…
- `featured_image`, `inline_images[]` `{id, prompt, alt, filename, local_webp}`; `images[]` là các tệp đã tạo.
- `images_pending: "quota"` → bài xong nhưng thiếu ảnh; tạo bù bằng lệnh `img`.

## Đăng lên WordPress

Mặc định để MuseConnect tự đăng (mục "Quy trình nhanh", khoá `wp`). Chỉ làm tay khi cần việc nó chưa hỗ trợ:

1. Tải tệp trong `images[].file` lên thư viện media, gán `alt`. Với ảnh sản phẩm: làm đúng Bước 6 của skill
   `san-pham-thiet-bi-ve-sinh` (tên theo slug, xoá file trùng trước, đọc lại URL thật, gắn đúng thứ tự).
2. Trong `content_html`, thay `{{IMG_n}}` bằng URL ảnh vừa tải lên có `id` tương ứng.
3. Tạo/cập nhật bài với `title`, `slug`, `excerpt`, `content_html`; ảnh `id = "featured"` làm ảnh đại diện.
4. Điền Rank Math từ `seo_title`, `seo_description`, `focus_keyword`.
5. Theo rule project: sửa trên WP-Admin trước, rồi mới đồng bộ sang Astro.

## Khi lỗi (`meta.ok = false`)

| `meta.error_code` | Cách xử lý |
|---|---|
| `no_account`, `no_usable_account`, `not_logged_in` | Báo người dùng mở MuseConnect để thêm/đăng nhập tài khoản. Không tự đăng nhập. |
| `quota_all` | Mọi tài khoản hết quota; `meta.quota_until` cho biết giờ dùng lại. Báo người dùng. |
| `account_busy` | Đang có lệnh khác chạy; chờ rồi gọi lại. |
| `bad_attach`, `attach_failed` | Sai đường dẫn ảnh gốc hoặc không tải lên được; sửa đường dẫn rồi gọi lại. |
| `no_json`, `no_image` | Muse trả lời sai dạng; xem `meta.raw_text`, gọi lại hoặc dùng `--thread` để nhắc. |
| `timeout`, `no_input`, `send_failed` | Xem `meta.screenshot`; chạy `MuseConnect.exe inspect` để chẩn đoán giao diện. |
| `forbidden` (gọi curl) | Thiếu header `X-Muse: 1`. |

Quản lý tài khoản: `MuseConnect.exe accounts` (liệt kê), `accounts --check`, `login <tên>`, `default <tên>`, `remove <tên>`.
