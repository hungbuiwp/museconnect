---
name: anh-san-pham-dung-ma
description: Quy trình bắt buộc khi tạo ảnh không gian phòng tắm cho một sản phẩm thiết bị vệ sinh có mã cụ thể (bồn cầu, lavabo, sen vòi, bồn tắm, phụ kiện; ví dụ INAX AC-902). Dùng mỗi khi yêu cầu có mã sản phẩm và cần ra ảnh bối cảnh. Đảm bảo sản phẩm đúng mẫu thật, đúng tỉ lệ, thoáng lối sử dụng thực tế, và mỗi ảnh một không gian khác nhau.
---

# Ảnh không gian cho thiết bị vệ sinh theo mã

Đầu vào: một mã sản phẩm (kèm ảnh nền trắng sạch không watermark của hãng).
Đầu ra: 3+ ảnh phòng tắm hoàn thiện chuẩn catalogue (`1000×1000` `.webp`), trong đó có đúng sản phẩm đó với tỉ lệ và bố trí kiến trúc thực tế.

Bốn điều kiện, thiếu một là ảnh hỏng và không được giao:

1. **Đúng mã**: sản phẩm trong ảnh là đúng mẫu của mã đó (thân, nắp, nút xả, cảm biến, tay điều khiển đúng bên — không lật trái phải, không khoan lỗ/dây giả vào sườn sứ).
2. **Đúng tỉ lệ & vị trí thực tế**: kích thước vật lý 1:1 khớp với gạch, hộp giấy, tủ lavabo (bồn cầu rộng 36–42 cm, bệ 38–43 cm, đỉnh két 65–72 cm **luôn thấp hơn mặt lavabo 80–85 cm ít nhất 12–18 cm**); **lối đứng trước mặt lavabo rộng >= 70–80 cm hoàn toàn thông thoáng** (không bao giờ đặt bồn cầu chắn trước mặt lavabo); ổ cắm nắp điện tử luôn có **nắp che chống ẩm** và dây nối từ sau hộp nắp.
3. **Rõ sản phẩm**: Ảnh 1 (đại diện 3/4 cận vừa) & Ảnh 3 (góc 3/4 phía còn lại/phòng khác) cao khoảng **42–48% (~1/2) ảnh**, Ảnh 2 (trung cảnh cùng lavabo) cao khoảng **35–42% (>= 1/3) ảnh**; chừa khoảng sàn 12–18% phía dưới và lùi ống kính đủ thoáng để sản phẩm không bị phình to áp đảo phòng.
4. **Không lặp**: mỗi ảnh trong bộ 3 ảnh là một phòng khác nhau, và ảnh đại diện của các sản phẩm cùng nhóm thân không trùng bối cảnh (`chon_boi_canh.py` + `scenes.jsonl`).

## 7 bước bắt buộc

### Bước 1 — Xác định mã, thân & nắp
- Ghi mã nguyên văn (`ACT-902+CW-H20VN` ≠ `AC-902+CW-H20VN`).
- Combo tách thân + nắp để lấy đủ hai ảnh tham chiếu sạch; các sản phẩm cùng thân giữ đồng bộ ảnh thân ở mọi ảnh.

### Bước 2 — Lấy ảnh tham chiếu sạch & thông số (không có thì dừng)
- Lấy ảnh nền trắng chính hãng (`inax.com.vn` / LIXIL PDF / S3 / đại lý không watermark) + thông số kích thước thật (`D × R × C mm`) + bản vẽ lắp đặt chính hãng.

### Bước 3 — Lập bảng đặc điểm nhận dạng (`features.md`)
- Ghi 6–10 chi tiết nhìn thấy bằng mắt: dáng két, vị trí nút xả hay cảm biến tường `ACT-*`, rãnh thân, bên gắn tay gạt/bảng điều khiển nắp (`CW-*`), nẹp bạc/xám bản lề, có dùng điện hay cơ hoàn toàn.

### Bước 4 — Chọn bối cảnh mới bằng `chon_boi_canh.py`
```bash
python "<thư mục skill>/scripts/chon_boi_canh.py" --ma <MÃ> --loai <loại> --log "<workspace>/scenes.jsonl"
```
- Bắt buộc kết hợp thuộc tính bối cảnh với **khung hình 3 ảnh chuẩn** (Ảnh 1 ~42–48% 3/4; Ảnh 2 ~35–42% trung cảnh cùng lavabo đúng tỉ lệ & thoáng lối; Ảnh 3 ~42–48% góc 3/4 khác).

### Bước 5 — Tạo ảnh (đính kèm ảnh thật + neo tỉ lệ vật lý)
- Đọc `references/thuc-te.md` trước khi viết prompt.
- **Bắt buộc đính kèm file ảnh hãng**. Khóa cứng: không đổi kiểu, không lật trái phải, giữ đúng bên tay điều khiển; nắp đóng, không người, không chữ/logo lạ.
- **Khóa cứng tỉ lệ & vị trí trong prompt**:
  + Ghi rõ kích thước gạch/thiết bị tham chiếu trong phòng để mô hình khóa tỉ lệ 1:1 (ví dụ: thân bồn cầu gọn chỉ rộng `37 cm`, bệ ngồi `39 cm`, đỉnh két `68 cm` thấp hơn mặt lavabo `83 cm` tới `15 cm`, hẹp hơn bề rộng chậu lavabo `55 cm`).
  + Đặt bồn cầu và tủ lavabo **SONG SONG trên cùng bức tường dài** (hoặc vùng tách biệt) để khoảng đứng trước lavabo mở thoáng >= 70–80 cm; tuyệt đối không đặt bồn cầu đối mặt chắn lối đứng vào lavabo.
  + Lùi góc máy đủ xa (tầm cao 60–75 cm, tường thẳng đứng) để sản phẩm chiếm `42–48%` (Ảnh 1, 3) hoặc `35–42%` (Ảnh 2) với khoảng sàn dưới 12–18% thoáng mắt.
  + Nắp điện tử: dây nguồn đi từ phía sau hộp nắp về **hộp ổ cắm có nắp che chống ẩm** trên tường cùng phía; **cấm khoan lỗ hay cho dây cắm ngang sườn gốm sứ**. Nắp cơ: **không có dây điện**.

### Bước 6 — Kiểm tra 4 cửa (bắt buộc mở ảnh so trực tiếp)
Ghi kết quả vào `out/<MÃ>/kiem-tra.md`:
- **A. Đúng mã**: khớp 100% `features.md`, không lật bên nút điều khiển, không lỗ dây giả trên thân gốm.
- **B. Đúng tỉ lệ & chỗ ở ngoài đời**:
  1. Kích thước bồn cầu/sản phẩm có bị to hơn thực tế so với lavabo, gạch, hộp giấy, cửa hay không? (Bồn phải nhỏ gọn hơn chậu lavabo, đỉnh két thấp hơn mặt lavabo 12–18 cm!)
  2. Đường đi và khoảng đứng **trước mặt tủ/chậu lavabo** có bị bồn cầu hoặc thiết bị khác chắn mất không? (*"Đứng vào lavabo kiểu gì?"* → Hễ vướng là **LOẠI NGAY**!)
  3. Cấp thoát nước, hộp giấy (60–70 cm), ổ cắm **có nắp che chống ẩm** (cho nắp điện tử) đã đúng bên và hợp lý chưa?
- **C. Rõ sản phẩm & không phình tràn viền**: đúng tỉ lệ khung hình 42–48% / 35–42%, chừa sàn thoáng, sắc nét, đủ sáng.
- **D. Không lặp & Ảnh sạch**: gạch thẳng, gương/bóng chuẩn, không logo/chữ lạ, không lặp phòng trong bộ 3 ảnh và nhóm cùng thân.

Sai bất kỳ mục nào → sửa/tạo lại (tối đa 3 lần). Không chắc = Không đạt.

### Bước 7 — Lưu theo slug & báo cáo
- Xuất file `.webp` vuông `1000×1000` đặt tên theo đúng URL slug (`<cat>-<slug>.webp`, `-1.webp`, `-2.webp`) vào `out/<MÃ>/` kèm `kiem-tra.md` trước khi kiểm tra dọn WP Media Library và đẩy live.
