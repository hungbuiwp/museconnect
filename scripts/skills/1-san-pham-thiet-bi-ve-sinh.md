---
name: san-pham-thiet-bi-ve-sinh
description: Dùng khi nhận một danh sách mã thiết bị vệ sinh (ví dụ AC-832+CW-KA22AVN/BW1, C-306VPT/BW1) và phải tạo sản phẩm cho website - gồm ít nhất 3 ảnh không gian, 1 ảnh bản vẽ kỹ thuật và nội dung - hoặc khi rà soát (QA) và tự sửa sản phẩm đã đăng. Đảm bảo ba điều - đúng mã, đúng ảnh trong thực tế, đúng nội dung.
---

# Tạo và QA sản phẩm thiết bị vệ sinh từ danh sách mã (v2)

Mỗi sản phẩm gồm: ít nhất 3 ảnh không gian, 1 ảnh bản vẽ kỹ thuật, nội dung. Sản phẩm chỉ
được đăng khi qua cả ba cửa:

| Cửa | Nghĩa là | Lỗi thật đã gặp |
|---|---|---|
| Đúng mã | Thân, nắp, thông số, bản vẽ đều của đúng mã đó | Cùng thân AC-902 mà mỗi ảnh một thân |
| Đúng ảnh | Giống ảnh hãng, một nắp, đặt như nhà thật, cùng thân thì cùng cỡ cùng hướng | Hai nắp chồng nhau; cùng thân mà mỗi ảnh một cỡ; chắn cửa, chắn tủ |
| Đúng nội dung | Mọi con số, tính năng có nguồn và khớp nhau | Bài ghi tâm xả 300 mm, bản vẽ ghi 305 |

## Nguyên tắc chung

1. **Mọi thứ đi từ nguồn.** Ảnh sản phẩm, bản vẽ, thông số, tính năng đều lấy từ trang
   chính hãng, catalogue hãng, hoặc đại lý lớn có ghi đúng mã. Không có nguồn thì để trống
   và báo; không bịa, không lấy của mã gần giống.
2. **Lập hồ sơ một lần, dùng chung.** Mỗi mã thân và mỗi mã nắp có một hồ sơ nguồn. Mọi
   combo dùng lại đúng hồ sơ đó, nên cùng thân thì cùng ảnh thân, cùng thông số thân.
3. **Làm xong mới kiểm thì đã muộn.** Mỗi ảnh, mỗi bản vẽ, mỗi bài đều QA ngay khi làm xong,
   trước khi sang sản phẩm sau.
4. **Sai thì không đăng.** Làm lại tối đa 3 lần; vẫn sai thì ghi vào báo cáo và để người
   dùng quyết. Không chắc thì coi là sai.

## Bước 1 — Lập bảng mã cho cả danh sách

Trước khi làm sản phẩm nào, lập `bang-ma.md` cho toàn bộ danh sách:

| Mã đầy đủ | Thân | Nắp | Kiểu bồn | Loại nắp | Màu |
|---|---|---|---|---|---|
| AC-832+CW-KA22AVN/BW1 | AC-832 | CW-KA22AVN | (tra nguồn) | (tra nguồn) | BW1 |
| C-306VPT/BW1 | C-306VPT | nắp theo bộ | (tra nguồn) | (tra nguồn) | BW1 |

- Ghi mã đúng nguyên văn. `AC-832`, `ACT-832`, `C-832` là **ba mã thân khác nhau**; `C-306PT`,
  `C-306A`, `C-306VPT`, `C-306VPTN` cũng khác nhau. Không tự coi là một.
- Mã có `+`: phần đầu là thân, phần sau là nắp rửa. Mã liền không có `+` (`AC-514VWN`,
  `C-700VAN`) là bộ thân kèm nắp của hãng: tra đúng nguyên mã, không tự tách.
- Hậu tố sau `/` là màu (`/BW1`), không đổi hình dáng. Đuôi như `-1` (`CW-S32VN-1`) là
  phiên bản: giữ nguyên, tra đúng mã đó.
- Tiền tố và hậu tố (`AC`, `ACT`, `C`, `A`, `PT`, `V..N`) cho biết men sứ, công nghệ xả, kiểu
  thoát hoặc loại nắp. **Tra trên trang hãng từng mã, không tự suy nghĩa.** Hai mã thân có
  thể cùng dáng nhưng khác công nghệ, khi đó ảnh giống nhau còn nội dung phải khác.
- Kiểu bồn: 1 khối / 2 khối / treo tường / két âm / thông minh liền khối. Loại nắp: thường /
  rửa cơ / rửa điện tử. Điền theo nguồn.
- Gom các dòng theo mã thân. Làm lần lượt từng nhóm thân.
- Mã không tìm thấy ở nguồn nào: ghi `KHÔNG TÌM THẤY`, bỏ qua, báo người dùng.

## Bước 2 — Lập hồ sơ nguồn

Cho mỗi mã thân và mỗi mã nắp, tạo `nguon/<MÃ>/` gồm:

- `anh/`: ảnh nền trắng của hãng, độ phân giải cao nhất, nên có góc chéo 3/4. Chọn một ảnh
  thân làm **ảnh thân chuẩn**; góc và hướng của nó là góc chuẩn cho mọi combo của thân đó.
  Với combo, lấy thêm ảnh thân đã lắp đúng nắp đó nếu có (để làm ảnh gốc, mục 3.1).
- `ban-ve/`: bản vẽ kỹ thuật (xem Bước 4).
- `ho-so.md`: thông số, mỗi dòng kèm URL nguồn.

**Thứ tự nguồn** (sản phẩm INAX):
1. `inax.com.vn` (trang hãng và catalogue PDF của hãng) — ưu tiên số 1.
2. `tdm.vn` — khi inax.com.vn không có.
3. Đại lý lớn khác — chỉ khi hai nguồn trên đều không có, và ghi rõ trong `ho-so.md`.

**Cấm dùng làm nguồn**: `inaxvietnam.vn` (ảnh ở đó đang sai) và `kidohomes.vn` (ảnh cũ do AI
tạo). Không lấy ảnh, bản vẽ, thông số hay nội dung từ hai trang này, kể cả khi kết quả tìm
kiếm đưa lên đầu. Hãng khác: trang chính thức của hãng tại Việt Nam trước, đại lý lớn sau.

Chỉ nhận ảnh và số liệu khi trang nguồn ghi **đúng nguyên mã** trong tiêu đề hoặc URL. Không
lấy từ mục "sản phẩm liên quan" hay ảnh AI.

`ho-so.md` của **thân**:
- Kiểu bồn; kích thước dài x rộng x cao (mm); tâm xả (mm); kiểu thoát (sàn / ngang tường).
- Kiểu xả và lượng nước mỗi lần xả; công nghệ xả; công nghệ men.
- **Bảng chi tiết theo vùng** (xem ngay bên dưới).

`ho-so.md` của **nắp**:
- Loại (thường / rửa cơ / rửa điện tử); kích thước; cách điều khiển (tay gạt bên hông, bảng
  nút bên hông, điều khiển rời).
- Danh sách tính năng đúng như hãng công bố. Nắp điện tử: điện áp, công suất, áp lực nước.
- **Bảng chi tiết theo vùng** của nắp: mặt nắp, bản lề, hông (tay gạt, bảng nút), phần sau.

### Bảng chi tiết theo vùng (cho mọi loại sản phẩm)

Mô hình tạo ảnh giữ được dáng chung nhưng **hay bỏ chi tiết nhỏ**: đường gờ, vành nổi, khe,
bậc, nút. Khách quen sản phẩm nhìn là thấy khác. Vì vậy không ghi "dáng chung" mà ghi từng
chi tiết, theo từng vùng, từ trên xuống.

Cách lập:
1. Dùng ảnh lớn nhất tìm được (cạnh dài từ 1000 px). Ảnh nền trắng của hãng thường phẳng,
   khó thấy gờ nổi: tìm thêm ảnh chụp sản phẩm thật (showroom, đại lý, video của hãng) của
   **đúng mã đó** để thấy các đường nổi, lõm.
2. Chia sản phẩm thành các vùng. Phóng to từng vùng và ghi **mọi** thứ nhìn thấy:
   - Đường: gờ nổi, vành, chỉ lõm, nếp gấp, bậc. Ghi nó bắt đầu ở đâu, chạy tới đâu, cong
     hay thẳng, có mấy đường.
   - Mặt: phẳng, phồng, lõm, vát; chỗ chuyển tiếp bo tròn hay sắc cạnh.
   - Vật: nút, lỗ, nắp che ốc, khe, bản lề, logo in trên sản phẩm. Ghi số lượng, hình dáng, vị trí.
3. Mỗi dòng viết sao cho trả lời được "có / không" khi nhìn ảnh khác.

Các vùng của bồn cầu: nắp két → thân két → chỗ nối két với bệ → vành bệ và nắp → thân trên
(lòng bầu) → thân dưới (hông, yếm) → chân đế sát sàn → mặt sau, bên hông.
Ví dụ dòng ghi: "Thân dưới: có một đường gờ nổi chạy từ chân két cong xuống tới sàn, tách
phần hông phẳng với lòng bầu phồng" ; "Chân đế: có một nắp che ốc tròn ở hông, gần sàn".

Loại khác chia tương tự: vòi (đế → thân → tay gạt → cổ → miệng vòi), sen (củ → núm → thân →
cần → bát sen → tay sen → dây), lavabo (vành → lòng → lỗ vòi → lỗ xả tràn → mặt ngoài → chân).

Tem dán, nhãn giấy, mã QR trên sản phẩm trưng bày không phải chi tiết của sản phẩm: không
ghi, không vẽ.

Quy tắc số liệu:
- Hai nguồn lệch nhau: lấy số của hãng, ghi chú nguồn kia.
- Không tìm được: ghi `chưa xác minh`. Dòng đó không được xuất hiện trong nội dung.
- Số trên bản vẽ và số trong `ho-so.md` phải khớp (dài, rộng, cao, tâm xả). Lệch thì tra lại,
  lấy theo bản vẽ của hãng.

## Bước 3 — Ảnh không gian (ít nhất 3 ảnh mỗi sản phẩm)

### 3.1 Ảnh gốc của sản phẩm: một sản phẩm, một nắp

Lỗi đã gặp: đính kèm ảnh thân (đang có sẵn nắp thường) cùng ảnh nắp rửa, mô hình vẽ **hai
nắp chồng lên nhau**. Vì vậy mỗi sản phẩm phải có đúng **một ảnh gốc** trước khi tạo ảnh
không gian, lưu ở `nguon/<MÃ ĐẦY ĐỦ>/anh-goc.<đuôi>`:

1. Ưu tiên ảnh của hãng chụp thân **đã lắp đúng nắp đó** (ảnh combo). Dùng nguyên ảnh này.
2. Không có ảnh combo: ghép một lần từ ảnh thân và ảnh nắp, với lệnh "Tháo nắp và bệ ngồi
   đang có trên thân ở ảnh 1, lắp nắp ở ảnh 2 vào đúng vị trí đó. Chỉ có một nắp. Giữ nguyên
   thân, nền trắng, giữ nguyên góc chụp của ảnh 1."
3. QA ảnh gốc trước khi dùng:
   - Chỉ có **một** bệ ngồi và **một** nắp, nằm trực tiếp trên vành bệ; bản lề ở sát két.
     Không có nắp thứ hai, không có lớp nắp cũ lộ ra bên dưới, không có hai bản lề.
   - Nắp vừa khít vành bệ, đúng dáng bệ; bảng điều khiển hoặc tay gạt dính liền vào nắp, đúng
     bên như ảnh nắp của hãng.
   - Thân giống hệt ảnh thân của hãng, đủ mọi dòng trong bảng chi tiết theo vùng.
4. Mọi ảnh không gian của sản phẩm đó chỉ đính kèm **ảnh gốc này**, không đính kèm riêng ảnh
   thân và ảnh nắp nữa.

Các combo cùng thân phải có ảnh gốc **cùng góc chụp, cùng hướng** (cùng lấy theo góc của ảnh
thân chuẩn). Ảnh gốc lệch góc so với các combo khác cùng thân thì làm lại.

### 3.2 Khuôn chuẩn: cùng thân phải nhìn giống nhau

Lỗi đã gặp: 9 sản phẩm của thân AC-989 xếp cạnh nhau trên trang tìm kiếm, mỗi ảnh bồn cầu
một cỡ (từ 1/3 tới 3/4 ảnh), một hướng (cái quay phải, cái quay trái, cái chính diện), một
độ cao máy ảnh. Kể cả thân vẽ đúng, khách vẫn thấy là các bồn cầu khác nhau.

Ảnh 1 (ảnh đại diện) của **mọi** bồn cầu phải theo một khuôn:

| Yếu tố | Khuôn chuẩn |
|---|---|
| Khung ảnh | Vuông 1:1 |
| Cỡ sản phẩm | Cao 55% chiều cao ảnh (cho phép 50–60%), tính từ chân bồn tới đỉnh két |
| Vị trí | Tâm sản phẩm ở giữa ảnh theo chiều ngang; chân bồn cách mép dưới 10–15% |
| Hướng | Đúng hướng của ảnh gốc; mọi combo cùng thân cùng một hướng; không lật trái phải |
| Góc | Chéo 3/4 phía trước, thấy cả mặt trước bệ và một bên hông két, thân |
| Độ cao máy ảnh | Thấp, ngang tầm bồn cầu: mặt trên nắp và nắp két chỉ thấy như một dải hẹp |
| Đường thẳng | Tường và cạnh két thẳng đứng, không nghiêng, không méo góc rộng |

Cách làm chắc nhất, giữ được cả cỡ lẫn mọi chi tiết nhỏ: đặt ảnh gốc lên khung vuông đúng
cỡ và vị trí trong khuôn, rồi yêu cầu công cụ "chỉ vẽ phòng tắm xung quanh, không di chuyển,
không phóng to thu nhỏ, không vẽ lại sản phẩm". Công cụ không làm được vậy thì ghi các con
số của khuôn vào câu Khung hình, và kiểm chi tiết nhỏ kỹ hơn vì sản phẩm đã bị vẽ lại.

Ảnh 2 và ảnh 3 được khác cỡ và khác góc (xem 3.3) nhưng thân vẫn phải là đúng thân đó.

### 3.3 Ba ảnh

| Ảnh | Vai trò | Khung hình |
|---|---|---|
| 1 | Ảnh đại diện | Đúng khuôn chuẩn 3.2 |
| 2 | Trong phòng | Trung cảnh, thấy sản phẩm cùng lavabo hoặc khu bên cạnh; sản phẩm cao 35–45% ảnh |
| 3 | Góc khác | Cận, phòng khác; góc 3/4 từ phía còn lại nếu hãng có ảnh góc đó, không thì cùng góc ảnh 1 |

Cả ba đều: máy ảnh thấp ngang tầm sản phẩm, không chụp từ trên xuống, không chụp thẳng
chính diện, sản phẩm thấy trọn và không bị che. Ba ảnh là ba phòng khác nhau. Ảnh đại diện
của các sản phẩm liền nhau trong danh sách khác nhau về tường, sàn, tông màu, nhưng sản phẩm
thì cùng cỡ, cùng hướng.

### 3.4 Quy tắc tạo ảnh

1. **Luôn đính kèm ảnh gốc** (3.1) vào công cụ tạo ảnh. Không vẽ theo tên mã.
2. **Không tả kiểu dáng chung của sản phẩm bằng chữ** ("1 khối", "két vuông"). Gọi là "sản
   phẩm trong ảnh đính kèm". Riêng khi tạo lại vì mất chi tiết, được nhắc đúng chi tiết đó
   và trỏ về ảnh: "giữ đường gờ nổi trên thân dưới đúng như ảnh đính kèm".
3. Chỉ dùng góc nhìn có trong ảnh hãng. Không để mô hình tự suy ra mặt không nhìn thấy.
4. Nền phải làm nổi sản phẩm: sứ trắng không đặt trước tường trắng tinh.
5. Trạng thái trưng bày: nắp đóng, không nước chảy, không người, không chữ, không logo lạ.

Prompt gồm 5 câu:
- Giữ sản phẩm: "Giữ nguyên hoàn toàn sản phẩm trong ảnh đính kèm: hình dáng, tỉ lệ, màu,
  mọi chi tiết, đúng một nắp. Không vẽ lại, không đổi kiểu, không thêm nắp, không lật trái
  phải, không đổi góc nhìn sản phẩm."
- Khung hình: theo 3.2 (ảnh 1) hoặc 3.3 (ảnh 2, 3), ghi rõ con số.
- Vị trí: "Bồn cầu áp lưng sát tường, vuông góc với tường, trong góc khu vệ sinh; trong tầm
  tay có hộp giấy, có thể thêm vòi xịt; mặt trước quay ra khoảng trống; không chạm tủ, không
  chắn cửa, cửa sổ, tủ hay ngăn kéo." Nắp điện tử: thêm "có dây điện ngắn cắm vào ổ trên
  tường gần đó".
- Phòng: phong cách, tường, sàn, tông màu, ánh sáng.
- Kết: "Ảnh chụp nội thất thực tế, kiểu catalogue."

### 3.5 QA từng ảnh (5 cửa, theo thứ tự)

Mở ảnh mới cạnh ảnh gốc, ảnh thân của hãng, và các ảnh đã đạt của cùng thân.

**Cửa 1 — Đúng mã** (sai một dòng là loại ngay)
- Số khối, dáng két, dáng thân, số và vị trí nút xả, dáng bệ khớp ảnh hãng.
- **Đủ chi tiết nhỏ**: đi lần lượt từng vùng trong bảng chi tiết. Cắt vùng đó ở ảnh mới và ở
  ảnh hãng, phóng to cùng cỡ, đặt cạnh nhau, trả lời có / không cho từng dòng. Thiếu một
  đường gờ, một vành, một bậc, một nút; hoặc thừa một chi tiết không có trong bảng; hoặc bề
  mặt bị làm trơn nhẵn mất nét → sai mã. Nhìn cả ảnh thấy "giống" là chưa đủ.
- **Đúng một nắp**: không có hai nắp chồng nhau, không có nắp cũ lộ dưới nắp rửa.
- Nắp đúng loại, đúng vị trí tay gạt hoặc bảng điều khiển; vừa khít vành bệ.
- Tỉ lệ thân đúng bản vẽ: lấy chiều cao tổng, chiều cao bệ ngồi, chiều dài trên bản vẽ để
  so (ví dụ cao 680, bệ 390: bệ ngồi nằm ở khoảng 57% chiều cao). Két không được cao vọt
  hay lùn đi, bệ không được dài ra hay ngắn lại.
- Thân giống hệt thân trong các ảnh đã đạt của cùng mã thân.
- Màu đúng; không lật trái phải; không thừa thiếu chi tiết.

**Cửa 2 — Đúng chỗ**
- Lưng áp sát tường, không hở, không xoay chéo; nằm trong góc hoặc hốc khu vệ sinh.
- Không chắn hay đứng sát cửa ra vào, cửa kính, cửa sổ sát sàn, lối đi; không đứng trước mặt
  tủ lavabo; không chạm tủ; cánh tủ và ngăn kéo gần đó mở được; không nằm trong khu tắm.
- Có khe hở rõ với tường bên hoặc tủ; phía trước trống ít nhất 50–60 cm.
- Có hộp giấy trong tầm tay. Nắp điện tử có ổ cắm và dây gọn; nắp rửa cơ không có dây điện.

**Cửa 2b — Đúng tỉ lệ với không gian** (sản phẩm không quá to, không quá nhỏ)

Lấy kích thước thật của sản phẩm từ bản vẽ làm thước, rồi so với từng vật **đứng cùng
khoảng cách** với nó trong ảnh (vật ở xa hơn thì nhỏ hơn là đúng, không so). Với bồn cầu
cao khoảng 68–78 cm, bệ ngồi 38–43 cm, rộng 37–42 cm, sâu 65–75 cm:

| So với | Phải thấy |
|---|---|
| Mặt lavabo, mặt bàn đá (80–85 cm) | Đỉnh két thấp hơn hoặc xấp xỉ mặt lavabo; bệ ngồi cao khoảng một nửa |
| Tủ lavabo treo (cao 45–55 cm, hở sàn 20–30 cm) | Bệ ngồi ngang khoảng đáy hoặc nửa dưới của tủ |
| Cửa đi (2,0–2,2 m), tay nắm cửa (khoảng 1 m) | Bồn cầu cao khoảng 1/3 cửa; đỉnh két thấp hơn tay nắm |
| Gạch 60 cm | Bề rộng bồn khoảng 2/3 viên; chiều sâu bồn hơn 1 viên một chút |
| Cuộn giấy (đường kính 10–12 cm) | Khoảng 1/4 đến 1/3 bề rộng két |
| Bồn tắm (cao 55–60 cm) | Thành bồn tắm cao hơn bệ ngồi, thấp hơn đỉnh két |
| Chậu cây, chai lọ, khăn | Cỡ đồ dùng bình thường; không to bằng két, không bé như đồ chơi |
| Trần (2,4–2,8 m) | Cao gấp 3,5–4 lần bồn cầu |

- Sai một dòng → sản phẩm sai tỉ lệ, tạo lại và ghi rõ trong câu Vị trí: "bồn cầu cao 70
  cm, thấp hơn mặt lavabo cao 82 cm; gạch sàn 60x60 cm".
- Dấu hiệu sản phẩm **quá to**: két cao hơn mặt lavabo rõ rệt, bồn rộng hơn tủ lavabo, một
  viên gạch 60 chỉ bằng nửa bề rộng bồn. Dấu hiệu **quá nhỏ**: bệ ngồi thấp ngang gối tủ,
  cuộn giấy to gần bằng két, lavabo cao gấp ba bệ ngồi.
- Loại khác làm tương tự: lấy kích thước thật từ bản vẽ, so với 2–3 vật cùng khoảng cách.

**Cửa 3 — Đúng khuôn**
- Ảnh 1: đo trên ảnh. Chiều cao sản phẩm 50–60% ảnh; tâm sản phẩm ở giữa; chân cách mép
  dưới 10–15%; hướng và góc giống ảnh gốc; mặt trên nắp chỉ là dải hẹp.
- Ảnh 2, 3: đúng cỡ ở 3.3; không từ trên xuống, không chính diện.
- Sản phẩm thấy trọn, là vật nổi nhất, nét và đủ sáng.

**Cửa 4 — Ảnh sạch**
- Không có vật lơ lửng, dính nhau, dây ống đi vào chỗ trống, chi tiết thừa.
- Mạch gạch thẳng; gương và bóng đổ khớp; không có chữ, logo, watermark tự sinh.
- Không có thiết bị thứ hai cùng loại; không có đồ không thuộc phòng tắm.

**Cửa 5 — Đồng nhất khi xếp cạnh nhau** (làm sau mỗi ảnh 1)
- Ghép ảnh 1 mới cạnh ảnh 1 của mọi sản phẩm cùng thân đã làm, như khách thấy trên trang
  danh mục. Nhìn lướt: các bồn cầu phải cùng cỡ (lệch không quá 5% chiều cao ảnh), cùng
  hướng, cùng độ cao máy ảnh, cùng dáng thân; chỉ khác nắp và phòng.
- Ảnh nào lệch khỏi cả nhóm thì ảnh đó sai, làm lại, kể cả khi đứng riêng trông vẫn ổn.

## Bước 4 — Ảnh bản vẽ kỹ thuật

Bản vẽ **chỉ lấy từ nguồn, không sáng tạo**.

Được làm:
- Lấy theo đúng thứ tự nguồn ở Bước 2 (inax.com.vn trước, rồi tdm.vn); không lấy từ
  inaxvietnam.vn.
- Cắt sát, đặt lên nền trắng, phóng to cho chữ số đọc được.

Không được làm:
- Vẽ lại, tạo bằng AI, sửa hay thêm con số, ghép từ nhiều bản vẽ.
- Dùng bản vẽ của mã khác, kể cả mã gần giống.
- Dùng bản vẽ có logo, watermark của đại lý khác.

QA bản vẽ:
- Mã ghi trên bản vẽ hoặc trên trang nguồn đúng với mã thân. Ghi URL nguồn vào `ho-so.md`.
- Hình trong bản vẽ khớp ảnh hãng: cùng kiểu bồn, cùng dáng két và thân.
- Chữ và số đọc được ở cỡ hiển thị trên website; bản vẽ chiếm ít nhất 2/3 khung ảnh.
- Các số chính (dài, rộng, cao, tâm xả) khớp bảng thông số trong nội dung.
- Combo: dùng bản vẽ của thân, chú thích "Bản vẽ kỹ thuật thân <MÃ THÂN>". Có bản vẽ lắp
  nắp của hãng thì thêm.
- Không tìm được: để trống mục bản vẽ, ghi mã vào báo cáo. Không chèn bản vẽ thay thế.

## Bước 5 — Nội dung

Giữ cấu trúc bài hiện có: tiêu đề, tóm tắt đầu trang, đặc điểm nổi bật, bảng thông số, bản
vẽ, tính năng và công nghệ, lưu ý lắp đặt, kết luận.

Quy tắc:
1. **Mỗi con số, mỗi tính năng phải có trong `ho-so.md`.** Dòng `chưa xác minh` thì bỏ, không
   viết đại khái thay vào.
2. **Một giá trị, một cách viết, ở mọi chỗ.** Kích thước, tâm xả, lượng nước xả, công suất
   phải giống nhau ở tóm tắt, bảng thông số, phần thân bài và bản vẽ.
3. **Nội dung theo đúng loại nắp.**
   - Nắp rửa cơ: không gọi là "điện tử" hay "thông minh"; không có sưởi, sấy, khử mùi; không
     có mục nguồn điện, ổ cắm.
   - Nắp rửa điện tử: chỉ liệt kê tính năng có trong hồ sơ của đúng mã nắp đó.
   - Bộ kèm nắp thường: không nhắc tính năng rửa.
4. **Nội dung theo đúng mã thân.** Công nghệ men, công nghệ xả, kiểu bồn chỉ ghi khi hãng
   công bố cho đúng mã đó. Không chép phần thân của mã khác rồi đổi tên mã.
5. **Tiêu đề** theo mẫu đang dùng: "Bồn cầu INAX <THÂN> kết hợp nắp rửa <cơ/điện tử> <NẮP>
   (<MÃ ĐẦY ĐỦ>) Chính Hãng". Kiểu bồn và loại nắp trong tiêu đề khớp `bang-ma.md`.
6. **Chính tả mã và đơn vị.** Mã và tên hãng viết hoa đúng nguyên văn ở mọi chỗ (không
   "inax cw-h17vn"); đơn vị đúng (`4.5L`, `mm`, `MPa`, `W`); tên công nghệ đúng như hãng viết.
7. **Không tự đặt** giá, khuyến mãi, bảo hành, tình trạng hàng, xuất xứ. Lấy từ dữ liệu
   người dùng cung cấp; không có thì để trống.
8. **Danh mục** đúng kiểu bồn và loại nắp (1 khối / 2 khối / treo tường; nắp điện tử / nắp cơ).
9. **Ảnh trong bài**: alt và tên file ghi đúng mã, tả đúng nội dung ảnh; ảnh bản vẽ nằm ở mục
   bản vẽ; không lặp một ảnh hai lần trong thư viện ảnh.
10. **Lưu ý lắp đặt** khớp thông số: tâm xả, áp lực nước, nguồn điện đúng như bảng thông số.

QA nội dung, đọc lại bài và trả lời từng dòng:
- Mã trong tiêu đề, dòng mã sản phẩm, bảng thông số, alt ảnh có trùng nhau và đúng `bang-ma.md` không?
- Từng con số trong bài có trong `ho-so.md` và giống nhau ở mọi chỗ không? Có khớp bản vẽ không?
- Từng tính năng có trong hồ sơ của đúng mã nắp không? Có tính năng nào không hợp loại nắp không?
- Có chỗ nào còn tên mã khác, tên hãng khác, chữ mẫu chưa thay, chữ thường sai không?
- Kiểu bồn trong bài có khớp ảnh và bản vẽ không?

## Bước 6 — Tên file và thư viện ảnh WordPress

**Tên file lấy theo đường dẫn (slug) của sản phẩm**, bỏ dấu `/`, nối bằng `-`, đuôi `.webp`:

Sản phẩm `https://kidohomes.vn/bon-cau-thong-minh/inax-act-902-cw-h20vn/`
→ gốc tên là `bon-cau-thong-minh-inax-act-902-cw-h20vn`

| Ảnh | Tên file |
|---|---|
| Ảnh 1, đại diện | `bon-cau-thong-minh-inax-act-902-cw-h20vn.webp` |
| Ảnh 2 | `bon-cau-thong-minh-inax-act-902-cw-h20vn-1.webp` |
| Ảnh 3 | `bon-cau-thong-minh-inax-act-902-cw-h20vn-2.webp` |
| Ảnh thứ n (nếu có) | `...-<n-1>.webp` |
| Bản vẽ kỹ thuật | `ban-ve-ki-thuat-bon-cau-thong-minh-inax-act-902-cw-h20vn.webp` |

Quy tắc tải lên:
1. Trước khi tải, tìm trong thư viện ảnh (Media Library) file trùng tên. Đã có thì **xoá
   file cũ rồi tải lên lại, hoặc ghi đè** lên đúng file đó. Không để tồn tại hai file.
2. Sau khi tải, đọc lại URL thật của file. WordPress tự thêm đuôi khi trùng tên (`-1`, `-2`,
   `-scaled`, `-1-1`), dễ lẫn với ảnh 2, ảnh 3. URL không đúng y tên trong bảng → xoá file
   vừa tải, xoá file gây trùng, tải lại. Ảnh cạnh dài không quá 2560 px để không bị `-scaled`.
3. Gắn đúng chỗ: ảnh 1 là ảnh đại diện sản phẩm; ảnh 2, 3 vào thư viện ảnh sản phẩm theo
   đúng thứ tự; bản vẽ vào mục "Bản vẽ kỹ thuật" trong bài (và cuối thư viện ảnh nếu trang
   đang làm vậy). Alt ghi đúng mã và đúng nội dung ảnh.
4. **Xoá ảnh không còn dùng** của chính sản phẩm đó: ảnh cũ bị thay, ảnh thử bị loại, ảnh
   tên kiểu cũ (`-k2`, `-khong-gian-kidohomes-1`...). Trước khi xoá, kiểm tra ảnh đó không
   còn được sản phẩm hay bài viết nào khác dùng; còn dùng thì giữ và ghi vào báo cáo.
5. Không xoá ảnh của sản phẩm khác, logo, banner, ảnh bài viết.
6. Mở trang sản phẩm thật kiểm tra: đủ ảnh, đúng thứ tự, đúng tên file, không ảnh hỏng,
   không còn ảnh cũ trong thư viện ảnh sản phẩm hay trong bài.

## Bước 7 — QA chéo và báo cáo

Sau mỗi nhóm thân, kiểm tra chéo:
- Tìm mã thân trên website (ô tìm kiếm) để lấy **mọi** sản phẩm đang có của thân đó, kể cả
  sản phẩm cũ không nằm trong danh sách được giao. Ghép tất cả ảnh đại diện thành một bảng
  `doi-chieu-<MÃ THÂN>` và xét Cửa 5 trên cả bảng. Sản phẩm cũ lệch khuôn hoặc sai thân thì
  đưa vào báo cáo và sửa luôn nếu thuộc phạm vi được giao. Ảnh combo nhiều thiết bị không
  phải theo khuôn cỡ, nhưng thân vẫn phải đúng.
- Mọi sản phẩm cùng thân: thân trong các ảnh giống nhau; thông số thân, bản vẽ giống nhau.
- Mọi sản phẩm cùng nắp: danh sách tính năng nắp giống nhau.
- Ảnh đại diện của các sản phẩm trong nhóm không trùng kiểu phòng.

Báo cáo `bao-cao.md`, mỗi sản phẩm một dòng:

| Mã | Ảnh 1 | Ảnh 2 | Ảnh 3 | Bản vẽ | Nội dung | Kết luận | Ghi chú |
|---|---|---|---|---|---|---|---|
| AC-832+CW-KA22AVN/BW1 | Đạt | Đạt | Sai chỗ | Đạt | Đạt | CHƯA ĐĂNG | Ảnh 3 chắn tủ, đã thử 3 lần |

Kết luận là `ĐÃ ĐĂNG`, `CHƯA ĐĂNG` (kèm lý do) hoặc `KHÔNG TÌM THẤY`. Chỉ đăng sản phẩm đạt
cả năm cột; người dùng có thể cho phép đăng khi thiếu bản vẽ.

## Tự rà và tự sửa sản phẩm đã đăng

Khi người dùng đưa một danh mục, một danh sách mã, hoặc nói "rà lại / sửa lại", tự làm hết,
không hỏi lại từng sản phẩm:

1. Lấy danh sách sản phẩm trong phạm vi được giao, lập `bang-ma.md` (Bước 1).
2. Lập hồ sơ nguồn cho từng thân, từng nắp (Bước 2). Đây là chuẩn để so.
3. Với từng sản phẩm, mở trang thật và chạy: QA từng ảnh không gian (5 cửa), QA bản vẽ, QA
   nội dung. Ghi từng lỗi vào `bao-cao.md`.
4. Tự sửa ngay từng lỗi, rồi QA lại đúng phần vừa sửa:
   - Ảnh sai mã, mất chi tiết nhỏ, hai nắp, sai chỗ, lệch khuôn, hoặc lỗi ảnh → tạo ảnh mới theo Bước 3, thay
     ảnh cũ. Một thân có nhiều ảnh đại diện lệch nhau → làm lại cả nhóm theo cùng một khuôn.
   - Chưa đủ 3 ảnh không gian → tạo thêm cho đủ.
   - Tên file không theo slug, hoặc còn ảnh cũ không dùng → đặt lại tên, tải lại, xoá ảnh
     thừa theo Bước 6.
   - Bản vẽ sai mã, mờ, có watermark đại lý khác → thay bằng bản vẽ đúng nguồn; không có thì
     gỡ bản vẽ sai và ghi "thiếu bản vẽ".
   - Nội dung sai số, sai tính năng, sai chính tả mã → sửa theo `ho-so.md`.
5. Chỉ sửa phần sai. Không viết lại bài đang đúng, không đổi giá, khuyến mãi, đường dẫn (URL)
   của sản phẩm, không xoá sản phẩm.
6. Cuối cùng báo cáo: đã sửa gì ở sản phẩm nào, còn lỗi nào chưa sửa được và vì sao.

## Kiến thức ngành

Kích thước là giá trị lắp đặt phổ biến ở Việt Nam, tính từ sàn hoàn thiện. Thông số của hãng
cho đúng mã được ưu tiên.

### Bồn cầu
- Kiểu: 1 khối (két liền thân, không khe) / 2 khối (két rời, có khe và cổ nối) / treo tường
  (không két, hở sàn 5–10 cm, nút nhấn trên tường cao 1,0–1,1 m) / két âm đặt sàn / thông
  minh liền khối (thấp, không két).
- Kích thước thường gặp: sâu 65–75 cm, rộng 36–42 cm; bệ ngồi cao 38–43 cm.
- Tâm xả là khoảng cách từ tường hoàn thiện tới tâm ống thoát, phổ biến 305 mm; lưng két
  cách tường chỉ 1–2 cm.
- Nắp thường: mỏng, không có gì bên hông. Nắp rửa cơ: có tay gạt hoặc núm bên hông, dây cấp
  nước nhỏ, không dùng điện. Nắp điện tử: phần sau dày thành hộp, có bảng nút bên hông hoặc
  điều khiển rời, có dây điện về ổ cắm có nắp che.
- Chi tiết nhỏ hay bị bỏ: đường gờ và vành nổi trên thân, bậc ở chân két, khe giữa nắp két
  và két, nắp che ốc ở chân, hình dáng nút xả, mép vành bệ, bản lề nắp, độ dày nắp.
- Lỗi ảnh hay gặp: 1 khối thành 2 khối, két cao lên, thân kín thành lộ ống, đổi số nút xả;
  nắp cơ lại có bảng điện tử; đứng giữa phòng hoặc giữa tường trống; chắn cửa, cửa sổ, tủ;
  xoay chéo so với tường; bồn treo chạm sàn; bé và xa; chụp từ trên xuống.

### Phòng tắm thực tế
- Thường 3–6 m2. Từ cửa vào: lavabo → bồn cầu → khu tắm trong cùng. Khu tắm có vách kính
  hoặc gờ và ga thoát sàn.
- Mọi thiết bị tựa vào tường, trừ bồn tắm độc lập. Mỗi phòng một bồn cầu.
- Mặt lavabo 80–85 cm; hộp giấy 65–75 cm; vòi xịt 45–60 cm; thanh vắt khăn 1,1–1,3 m; tâm
  gương 1,5–1,6 m; cửa 2,0–2,2 m; trần 2,4–2,8 m.
- Không có: sofa, giường, thảm lông dày, tivi, rèm vải dày, ổ điện hở gần vòi nước.

### Loại sản phẩm khác
Khi danh sách có lavabo, vòi, sen, bồn tắm, bồn tiểu, phụ kiện: vẫn theo đúng 7 bước. Trước
khi tạo ảnh, ghi vào `ho-so.md`: nó gắn vào đâu, cao bao nhiêu, cấp thoát nước thế nào, cần
điện không, đứng cạnh thiết bị nào (lấy từ hướng dẫn lắp đặt của hãng). Một số mốc:
- Chi tiết nhỏ hay bị bỏ ở loại khác: lỗ xả tràn và gờ vành của lavabo; khớp nối, vạch
  nóng lạnh, lưới đầu vòi; núm chuyển và ke giữ tường của sen cây; tay nắm và khe cánh tủ.
- Lavabo: mép trên 80–85 cm; kiểu lắp (đặt bàn, âm bàn, treo, chân) và số lỗ vòi phải đúng mã.
- Vòi: thân thấp đi với chậu có lỗ vòi, thân cao đi với chậu đặt bàn; miệng vòi vươn tới
  giữa lòng chậu. Chụp cận. Vòi bếp thuộc về bếp.
- Sen: trong khu tắm, trên tường xây; củ sen 80–100 cm, bát sen 2,0–2,2 m; dây sen nối đúng.
  Chụp khổ dọc thấy trọn từ củ tới bát sen.
- Bồn tắm: cao 55–60 cm, dài 1,5–1,8 m; có vòi cấp; bồn độc lập cách tường.
- Bồn tiểu: mép dưới 55–65 cm, có van xả, bối cảnh WC công cộng hoặc văn phòng.

## Ví dụ lỗi thật

- **Sai mã (ảnh)**: 8 combo của AC-902 ra 8 thân khác nhau, cái két rời, cái két liền.
- **Mất chi tiết nhỏ**: thân thật có đường gờ nổi chạy dọc hông, ảnh tạo ra thân trơn nhẵn
  không còn gờ. Dáng chung đúng nhưng vẫn là sai mã.
- **Sai tỉ lệ**: bồn cầu to bằng tủ lavabo, két cao hơn mặt lavabo; hoặc bồn cầu bé tí,
  cuộn giấy to gần bằng két.
- **Hai nắp**: nắp rửa điện tử vẽ chồng lên nắp thường có sẵn của thân, thành hai lớp nắp.
- **Không đồng nhất**: 9 sản phẩm thân AC-989 xếp cạnh nhau, bồn cầu mỗi ảnh một cỡ, một
  hướng, một độ cao máy ảnh; két cái cao cái thấp; có ảnh bị lật trái phải.
- **Sai chỗ**: bồn cầu đứng một mình giữa mảng tường trống cạnh cửa kính; bồn cầu đặt ngay
  trước cửa sổ kính sát sàn; bồn cầu áp vào tủ lavabo làm tủ không mở được.
- **Không rõ**: phòng rộng thấy cả trần và sàn, bồn cầu chỉ cao 1/4 ảnh, chụp thẳng chính diện.
- **Sai nội dung**: bài ghi "tâm thoát sàn 300 mm" trong khi bản vẽ ghi 305; mã bị viết
  thường "inax cw-h17vn"; đơn vị viết "4.5l".
