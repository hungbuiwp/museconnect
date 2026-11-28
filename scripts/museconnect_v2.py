# -*- coding: utf-8 -*-
"""
MuseConnect V2: Muse làm trọn phần chuyên môn, Python chỉ nhận và đăng.

Mỗi sản phẩm (URL hoặc mã) chạy trong một side chat riêng trên muse.ai:
  1. Python   tra sản phẩm trên WordPress (ID, tên, mã, đường dẫn, ảnh hiện có).
  2. Muse     đọc bộ skill đính kèm, tìm đúng mã trên web hãng/đại lý, lập hồ sơ nguồn (JSON).
  3. Python   tải các trang nguồn Muse tìm được, gom ảnh ứng viên (ảnh sản phẩm, bản vẽ) và ảnh gốc có sẵn.
  4. Muse     nhìn các ảnh ứng viên, chọn ảnh gốc (hoặc ghép thân + nắp) và bản vẽ đúng mã.
  5. Muse     tạo từng ảnh không gian theo skill, tự QA 5 cửa, sai thì tạo lại (tối đa 3 lần).
     Python   ảnh nào đạt thì đăng ngay vào đúng vị trí, đọc lại để xác thực, hiện link.
  6. Muse     viết / sửa nội dung theo Bước 5 từ hồ sơ.  Python đăng và xác thực.
  7. Python   báo cáo HTML + CSV cho cả lượt chạy (cập nhật liên tục).
"""
import csv
import hashlib
import html as htmlmod
import io
import json
import re
import shutil
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

mc = None  # module MuseConnect chính, gắn bằng bind() (tránh nạp lại module khi chạy exe)

BANNED = ("inaxvietnam.vn", "kidohomes.vn")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
PARTS_ALL = ("anh1", "anh2", "anh3", "ban-ve", "noi-dung")
PART_LABEL = {"anh1": "Ảnh 1", "anh2": "Ảnh 2", "anh3": "Ảnh 3", "ban-ve": "Bản vẽ", "noi-dung": "Nội dung"}
MAX_TRIES = 3


def bind(module):
    global mc
    mc = module


# ───────────────────────── Skill và thư mục ─────────────────────────

def bundled_skills():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "skills"


def skills_dir():
    """Thư mục skill đang dùng: ~/.museconnect/skills (người dùng sửa được) nếu có, không thì bản đóng gói trong exe."""
    user = mc.HOME / "skills"
    return user if user.is_dir() and any(user.glob("*.md")) else bundled_skills()


def open_skills_for_edit():
    """Chép bộ skill đóng gói ra ~/.museconnect/skills (lần đầu) để người dùng sửa; trả về đường dẫn."""
    user = mc.HOME / "skills"
    if not (user.is_dir() and any(user.glob("*.md"))):
        user.mkdir(parents=True, exist_ok=True)
        for f in bundled_skills().glob("*.md"):
            shutil.copy2(f, user / f.name)
    return user


def skill_files(*prefixes):
    files = sorted(skills_dir().glob("*.md"))
    return [f for f in files if not prefixes or f.name.split("-")[0] in prefixes]


def project_dir():
    p = mc.load_config().get("project_dir")
    if p and Path(p).is_dir():
        return Path(p)
    for d in [Path.cwd(), *Path.cwd().parents, Path(sys.executable).resolve().parent, *Path(sys.executable).resolve().parents]:
        if (d / ".env").is_file():
            return d
    return Path.cwd()


# ───────────────────────── Gọi Muse (qua chế độ nhanh) ─────────────────────────

TRANSIENT = ("exception", "attach_failed", "timeout", "no_input", "send_failed", "daemon_lost", "account_busy")


REPAIR = ("Khối JSON vừa rồi bị lỗi cú pháp hoặc thiếu trường ({keys}). Gửi lại NGAY, chỉ một khối ```json``` hợp lệ đúng mẫu "
          "đã yêu cầu ở tin nhắn trước, đủ các trường. Trong nội dung chuỗi KHÔNG dùng dấu ngoặc kép \" (thay bằng ' hoặc ″), "
          "không chú thích, không dấu phẩy thừa, không xuống dòng trong chuỗi.")


def muse(kind, text, out, thread=None, account="auto", attach=(), name=None, timeout=420, tries=3, keys=()):
    """Gọi Muse qua chế độ nhanh. Lỗi tạm thời (trình duyệt đóng, hết giờ chờ, đính kèm chậm) thì thử lại.
    keys: các trường JSON bắt buộc; thiếu (thường do JSON sai cú pháp) thì nhắn Muse gửi lại trong cùng chat, tối đa 2 lần."""
    try:
        r = _muse(kind, text, out, thread, account, attach, name, timeout, tries)
    except mc.MuseError as e:
        if not (kind == "json" and keys and e.code == "no_json" and e.extra.get("thread_url")):
            raise
        r = {"meta": {"thread_url": e.extra["thread_url"], "account": e.extra.get("account") or account}, "data": {}}
    if kind != "json" or not keys:
        return r
    for fix in range(2):
        if all(k in (r.get("data") or {}) for k in keys):
            return r
        m = r.get("meta", {})
        mc.log(f"V2: JSON thiếu {', '.join(k for k in keys if k not in (r.get('data') or {}))}, nhờ Muse gửi lại ({fix + 1})")
        r = _muse("json", REPAIR.format(keys=", ".join(keys)), out, m.get("thread_url") or thread, m.get("account") or account,
                  (), f"{name or 'json'}-gui-lai", timeout, tries)
    if all(k in (r.get("data") or {}) for k in keys):
        return r
    raise mc.MuseError("no_json", f"Muse không gửi được JSON đủ trường ({', '.join(keys)}) sau 2 lần nhắc.")


def _muse(kind, text, out, thread=None, account="auto", attach=(), name=None, timeout=420, tries=3):
    opts = {"account": account or "auto", "thread": thread, "attach": [str(a) for a in attach], "raw": True,
            "name": name, "out": str(out), "timeout": timeout, "max_width": 1000}
    for attempt in range(1, tries + 1):
        r = mc.daemon_request("/run", {"kind": kind, "text": text, "opts": opts}, timeout=timeout * 6 + 600)
        m = (r or {}).get("meta", {})
        if r and m.get("ok"):
            return r
        code = m.get("error_code") or ("daemon_lost" if not r else "muse")
        err = mc.MuseError(code, m.get("error") or "Không gọi được MuseConnect (chế độ nhanh).", raw=str(m.get("raw_text", ""))[:500],
                           thread_url=m.get("thread_url"), account=m.get("account") or account)
        if code not in TRANSIENT or attempt == tries:
            raise err
        mc.log(f"V2: lỗi tạm thời ({code}), thử lại lần {attempt + 1}: {str(m.get('error', ''))[:120]}")
        time.sleep(15 * attempt)


# ───────────────────────── Đầu vào ─────────────────────────

CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-\+/\.]{2,}$")


def parse_inputs(text="", csv_path=None):
    """Mỗi dòng một URL hoặc mã. CSV: tự tìm ô là URL, không có thì ô giống mã sản phẩm (có chữ số)."""
    items = []
    lines = [l.strip() for l in text.splitlines()]
    if csv_path:
        raw = Path(csv_path).read_text(encoding="utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(raw[:2000], delimiters=",;\t") if raw.strip() else csv.excel
        for row in csv.reader(io.StringIO(raw), dialect):
            cells = [c.strip() for c in row if c.strip()]
            url = next((c for c in cells if c.lower().startswith("http")), None)
            code = next((c for c in cells if CODE_RE.match(c) and re.search(r"\d", c) and not c.lower().startswith("http")), None)
            if url or code:
                lines.append(url or code)
    for l in lines:
        if not l or l.startswith("#"):
            continue
        for part in re.split(r"[\s,;]+", l) if not l.lower().startswith("http") else [l]:
            part = part.strip()
            if part and (part.lower().startswith("http") or (CODE_RE.match(part) and re.search(r"\d", part))):
                if part not in [i["input"] for i in items]:
                    items.append({"input": part})
    return items


# ───────────────────────── Web: gom ảnh ứng viên từ trang nguồn ─────────────────────────

def http_get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def banned(url):
    host = urllib.parse.urlsplit(url).netloc.lower()
    return any(host == b or host.endswith("." + b) for b in BANNED)


def code_tokens(*codes):
    toks = set()
    for c in codes:
        if not c:
            continue
        c = c.split("/")[0]
        for part in re.split(r"\+", c):
            t = re.sub(r"[^a-z0-9]", "", part.lower())
            if len(t) >= 4:
                toks.add(t)
    return toks


def full_size(src):
    return re.sub(r"-\d{2,4}x\d{2,4}(\.\w{3,4})(\?.*)?$", r"\1", src)  # bỏ đuôi cỡ thu nhỏ kiểu WordPress


def page_images(url, tokens):
    raw, ctype = http_get(url)
    if "html" not in ctype and not raw.lstrip().startswith(b"<"):
        return []
    t = raw.decode("utf-8", "replace")
    found = []
    for m in re.finditer(r'<meta[^>]+(?:property|name)=["\']og:image["\'][^>]+content=["\']([^"\']+)', t, re.I):
        found.append(("og", urllib.parse.urljoin(url, htmlmod.unescape(m.group(1)))))
    for m in re.finditer(r"<(?:img|source|a)\b[^>]*>", t, re.I):
        tag = m.group(0)
        alt = re.search(r'alt=["\']([^"\']*)', tag, re.I)
        alt = htmlmod.unescape(alt.group(1)) if alt else ""
        for attr in ("data-large_image", "data-zoom-image", "data-src", "data-lazy-src", "href", "src", "srcset", "data-srcset"):
            v = re.search(attr + r'=["\']([^"\']+)', tag, re.I)
            if not v:
                continue
            for src in v.group(1).split(","):
                src = src.strip().split(" ")[0]
                if src.startswith("data:") or not re.search(r"\.(jpe?g|png|webp)(\?|$)", src, re.I):
                    continue
                found.append((alt, urllib.parse.urljoin(url, htmlmod.unescape(src))))
    out, seen = [], set()
    for alt, src in found:
        key = re.sub(r"[^a-z0-9]", "", (alt + " " + src.rsplit("/", 1)[-1]).lower())
        if alt != "og" and tokens and not any(tk in key for tk in tokens):
            continue
        src = full_size(src)
        if src not in seen and not banned(src):
            seen.add(src)
            out.append({"url": src, "alt": alt if alt != "og" else "og:image", "page": url})
    return out


def collect_candidates(item, hoso, cand_dir, limit=12, site_images=()):
    """Ảnh gốc có sẵn trong kho + ảnh từ các trang nguồn Muse tìm được (đã lọc đúng mã, bỏ nguồn cấm)."""
    from PIL import Image
    cand_dir.mkdir(parents=True, exist_ok=True)
    cands, hashes = [], set()

    def add(data, origin, note):
        h = hashlib.md5(data).hexdigest()
        if h in hashes:
            return
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception:
            return
        if min(im.size) < 300:
            return
        hashes.add(h)
        f = cand_dir / f"ung-vien-{len(cands) + 1}.{'png' if im.mode in ('RGBA', 'LA', 'P') else 'jpg'}"
        (im.convert("RGBA") if f.suffix == ".png" else im.convert("RGB")).save(f)
        cands.append({"file": str(f), "origin": origin, "note": note, "size": im.size})

    nguon = project_dir() / "nguon"
    for code in [item.get("sku"), hoso.get("ma_day_du")]:
        if code:
            for f in sorted((nguon / code.split("/")[0]).glob("anh-goc.*")):
                add(f.read_bytes(), str(f), "ảnh gốc đã có trong kho (đã dùng trước đây)")
    for u in [x for x in (hoso.get("link_anh") or []) if isinstance(x, str) and x.startswith("http")][:8]:
        if len(cands) >= limit or banned(u):  # link ảnh trực tiếp Muse đưa: tải thường, bị từ chối thì bỏ qua
            continue
        try:
            data, _ = http_get(full_size(u), timeout=40)
            add(data, u, f"link ảnh Muse đưa ({urllib.parse.urlsplit(u).netloc})")
        except Exception:
            try:
                data, _ = http_get(u, timeout=40)
                add(data, u, f"link ảnh Muse đưa ({urllib.parse.urlsplit(u).netloc})")
            except Exception as e:
                mc.log(f"V2: không tải được link ảnh {u[:80]}: {str(e)[:60]}")
    tokens = code_tokens(item.get("sku"), hoso.get("ma_day_du"), hoso.get("ma_than"), hoso.get("ma_nap"))
    pages = list(dict.fromkeys([u for u in (hoso.get("trang_anh") or []) if isinstance(u, str)]
                               + [s.get("url") for s in hoso.get("nguon", []) if isinstance(s, dict) and s.get("url")]
                               + [u for u in (hoso.get("trang_ban_ve") or []) if isinstance(u, str)]))
    for page in pages:
        if len(cands) >= limit or not page or banned(page):
            continue
        try:
            for img in page_images(page, tokens)[:8]:
                if len(cands) >= limit:
                    break
                try:
                    data, _ = http_get(img["url"], timeout=40)
                    add(data, img["url"], f"từ {urllib.parse.urlsplit(page).netloc} ({img['alt'][:60]})")
                except Exception:
                    continue
        except Exception as e:
            mc.log(f"V2: không đọc được trang {page[:80]}: {e}")
    # Ngoại lệ người dùng cho phép: ảnh đang có trên chính sản phẩm đó (chỉ để Muse chọn khi đúng là ảnh hãng nền trắng)
    for u in list(site_images)[:4]:
        if len(cands) >= limit + 4:
            break
        try:
            data, _ = http_get(u, timeout=40)
            add(data, u, "ẢNH ĐANG CÓ TRÊN WEBSITE (chỉ dùng nếu là ảnh hãng nền trắng chụp thật, không phải ảnh AI/không gian)")
        except Exception:
            continue
    return cands


# ───────────────────────── Khung đặt sẵn sản phẩm (skill mục 3.2) ─────────────────────────
# Khuôn theo vị trí ảnh: (chiều cao sản phẩm / chiều cao ảnh, tâm ngang, khoảng chân tới mép dưới)
FRAME = {1: (0.55, 0.50, 0.12), 2: (0.40, 0.62, 0.14), 3: (0.50, 0.46, 0.12)}


def product_bbox(im):
    """Khung bao sản phẩm trên ảnh nền trắng/trong suốt."""
    from PIL import ImageChops, Image
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        a = im.convert("RGBA").split()[-1].point(lambda v: 255 if v > 20 else 0)
        box = a.getbbox()
        if box:
            return box
    rgb = im.convert("RGB")
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, (255, 255, 255))).convert("L").point(lambda v: 255 if v > 18 else 0)
    return diff.getbbox() or (0, 0, *rgb.size)


def framed_reference(anh_goc, pos, out_dir, size=1024):
    """Đặt ảnh gốc lên khung vuông đúng cỡ và vị trí của khuôn (việc đo đạc, không cần AI)."""
    from PIL import Image
    h_frac, cx, bottom = FRAME[pos]
    im = Image.open(anh_goc)
    box = product_bbox(im)
    prod = im.convert("RGBA").crop(box)
    scale = size * h_frac / prod.height
    w = int(prod.width * scale)
    if w > size * 0.9:  # sản phẩm rất ngang: giới hạn bề rộng
        scale = size * 0.9 / prod.width
    prod = prod.resize((max(1, int(prod.width * scale)), max(1, int(prod.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGB", (size, size), (255, 255, 255))
    x = int(size * cx - prod.width / 2)
    x = min(max(0, x), size - prod.width)
    y = int(size * (1 - bottom) - prod.height)
    mask = prod.split()[-1] if im.mode in ("RGBA", "LA", "P") else None
    canvas.paste(prod.convert("RGB"), (x, y), mask)
    f = Path(out_dir) / f"khung-anh{pos}.png"
    canvas.save(f)
    return str(f), {"cao": round(prod.height / size * 100), "chan": round(bottom * 100), "tam": round((x + prod.width / 2) / size * 100)}


# ───────────────────────── Sổ đăng ký: phòng đã dùng, ảnh đại diện cùng thân ─────────────────────────

REG_LOCK = threading.Lock()


def reg_path(site="kidohomes"):
    return mc.HOME / "v2" / f"registry-{site}.json"


def reg_load(site="kidohomes"):
    try:
        return json.loads(reg_path(site).read_text(encoding="utf-8"))
    except Exception:
        return {"rooms": [], "bodies": {}}


def done_path(site):
    return mc.HOME / "v2" / f"da-lam-{site}.json"


def done_load(site):
    try:
        return json.loads(done_path(site).read_text(encoding="utf-8"))
    except Exception:
        return {}


def done_mark(site, pid, part, url):
    """Ghi phần đã đăng của sản phẩm, để lượt sau (hết quota, bấm dừng) chạy tiếp không làm lại."""
    with REG_LOCK:
        d = done_load(site)
        d.setdefault(str(pid), {})[part] = {"at": datetime.now().isoformat(timespec="seconds"), "url": url}
        done_path(site).parent.mkdir(parents=True, exist_ok=True)
        done_path(site).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def list_products(site, date_from, date_to, category=None):
    """Sản phẩm đăng trong khoảng ngày (YYYY-MM-DD, tính cả hai đầu) trên một web, qua WooCommerce REST."""
    wp = mc.WP(site)
    q = f"after={date_from}T00:00:00&before={date_to}T23:59:59&status=publish&per_page=100&orderby=date&order=asc" \
        f"&_fields=id,name,sku,permalink,date_created,images"
    if category:
        q += f"&category={urllib.parse.quote(str(category))}"
    out, page = [], 1
    while True:
        batch = wp.req("GET", f"/wp-json/wc/v3/products?{q}&page={page}") or []
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def reg_update(room=None, body=None, image1=None, sku=None, site="kidohomes"):
    with REG_LOCK:
        r = reg_load(site)
        if room:
            r["rooms"] = ([room] + [x for x in r["rooms"] if x != room])[:120]
        if body and image1:
            lst = [x for x in r["bodies"].get(body, []) if x.get("sku") != sku]
            r["bodies"][body] = ([{"sku": sku, "file": image1}] + lst)[:12]
        reg_path(site).parent.mkdir(parents=True, exist_ok=True)
        reg_path(site).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")


# ───────────────────────── Lời nhắn gửi Muse ─────────────────────────

def p_research(item, note, site_name="kidohomes.vn"):
    return f"""Các tệp đính kèm là bộ quy tắc làm việc (đọc tệp 0 trước). Website đang làm: {site_name}
(ảnh và nội dung hiện có trên website này có thể sai: không dùng làm nguồn hay tham chiếu). Sản phẩm cần làm:
- Tên trên website: {item.get('name') or '(chưa có)'}
- Mã trên website: {item.get('sku') or '(chưa có)'}
- Người dùng đưa: {item['input']}
{('- Yêu cầu thêm của người dùng: ' + note) if note else ''}

Việc của bạn bây giờ là Bước 1 và Bước 2 của skill: xác định đúng mã (thân, nắp), tìm trên web theo đúng thứ tự nguồn
(inax.com.vn → tdm.vn → đại lý lớn; cấm inaxvietnam.vn và kidohomes.vn), đọc nội dung trang để chắc đúng nguyên mã,
lập hồ sơ thông số (mỗi số kèm URL) và bảng chi tiết theo vùng. Ghi ít nhất 3 trang nguồn ghi đúng nguyên mã nếu có
(trang hãng, trang tdm.vn của đúng mã, đại lý lớn), và trong "trang_anh" các trang có ẢNH SẢN PHẨM cỡ lớn của đúng mã
(chương trình sẽ tải ảnh từ các trang này cho bạn chọn ảnh gốc). Nhiều trang (vd. hansgrohe.com) chặn tải tự động, nên
trong "link_anh" hãy ghi thẳng đường dẫn tệp ảnh sản phẩm bạn thấy (ảnh nền trắng của hãng hoặc đại lý), càng lớn càng tốt.
JSON phải hợp lệ (không chú thích, không dấu phẩy thừa).
Trả lời ngay, chỉ một khối ```json```:
{{"tim_thay": true, "ma_day_du": "", "ma_than": "", "ma_nap": "", "loai_san_pham": "bồn cầu|lavabo|sen|vòi|bồn tắm|bình nóng lạnh|bếp|khác",
 "kieu_bon": "", "loai_nap": "thường|rửa cơ|rửa điện tử|không có",
 "nguon": [{{"url": "", "loai": "hang|tdm|dai-ly", "dung_nguyen_ma": true}}],
 "trang_anh": ["<URL trang có ảnh sản phẩm lớn đúng nguyên mã>"],
 "link_anh": ["<URL TRỰC TIẾP tới tệp ảnh sản phẩm đúng mã (.jpg/.png/.webp), cỡ lớn nhất thấy được>"],
 "trang_ban_ve": ["<URL trang hoặc ảnh có bản vẽ kỹ thuật đúng mã thân>"],
 "thong_so": {{"<tên>": "<giá trị> (nguồn: <url>)"}}, "tinh_nang": ["<đúng như hãng công bố cho đúng mã nắp>"],
 "chi_tiet_theo_vung": ["<vùng>: <chi tiết trả lời được có/không>"], "ly_do": "<ghi chú, chỗ chưa xác minh>"}}
Không tìm thấy đúng mã ở nguồn nào thì "tim_thay": false và nói rõ trong "ly_do"."""


def p_choose(cands, hoso):
    lines = "\n".join(f"- Ảnh {i + 1}: {c['note']} — {c['origin'][:150]} ({c['size'][0]}x{c['size'][1]})" for i, c in enumerate(cands))
    return f"""Đây là {len(cands)} ảnh ứng viên cho mã {hoso.get('ma_day_du')} (đính kèm theo đúng thứ tự):
{lines}

Theo mục 3.1 (ảnh gốc: một sản phẩm, một nắp) và Bước 4 (bản vẽ chỉ lấy từ nguồn), hãy nhìn từng ảnh và chọn:
- "anh_goc": số thứ tự ảnh sản phẩm nền trắng ĐÚNG mã đầy đủ (ưu tiên ảnh hãng chụp thân đã lắp đúng nắp đó), không phải bản vẽ,
  không phải sản phẩm khác loại. Ưu tiên ảnh không watermark; ảnh có watermark mờ của đại lý (vd. chữ TDM) VẪN DÙNG ĐƯỢC nếu
  thấy rõ đủ dáng và chi tiết sản phẩm (ảnh không gian tạo ra sẽ không có watermark). Ảnh "đã có trong kho" chọn nếu đúng mã.
  Mã chỉ khác hậu tố màu sau dấu "/" (vd. /BW1) là cùng mã.
- Ảnh ghi "ẢNH ĐANG CÓ TRÊN WEBSITE": người dùng cho phép dùng làm ảnh gốc CHỈ KHI không có ảnh nguồn nào khác dùng được, VÀ đó
  là ảnh sản phẩm của hãng chụp thật trên nền trắng, đúng mã. Ảnh phòng/không gian (thường do AI tạo trước đây) thì tuyệt đối không chọn.
- Không có ảnh combo đúng: "can_ghep": true, ghi "anh_than" và "anh_nap" để ghép (3.1 bước 2).
- "ban_ve": số thứ tự ảnh bản vẽ kỹ thuật đúng mã thân, đọc được số (không có thì null).
Trả lời ngay, chỉ một khối ```json```:
{{"anh_goc": null, "can_ghep": false, "anh_than": null, "anh_nap": null, "ban_ve": null, "ly_do": "<vì sao chọn / vì sao loại>"}}"""


def p_compose():
    return ("Ghép ảnh gốc theo mục 3.1 bước 2: tháo nắp và bệ ngồi đang có trên thân ở ảnh 1, lắp nắp ở ảnh 2 vào đúng vị trí đó. "
            "Chỉ có một nắp. Giữ nguyên thân, nền trắng, giữ nguyên góc chụp của ảnh 1. Tạo đúng một ảnh.")


def p_image(pos, hoso, rooms, issues, attempt, frame=None):
    role = {1: "Ảnh 1 (ảnh đại diện): đúng khuôn chuẩn 3.2, sản phẩm cao 55% chiều cao ảnh (50–60%), tâm ở giữa, chân cách mép dưới 10–15%, hướng và góc như ảnh gốc",
            2: "Ảnh 2 (trong phòng): trung cảnh, thấy sản phẩm cùng lavabo hoặc khu bên cạnh, sản phẩm cao 35–45% ảnh",
            3: "Ảnh 3 (góc khác): cận, phòng khác hẳn ảnh 1 và 2"}[pos]
    used = "; ".join(rooms[:25]) or "(chưa có)"
    keep = (f"Ảnh đính kèm là KHUNG VUÔNG ĐÃ ĐẶT SẴN sản phẩm đúng cỡ và vị trí của khuôn (sản phẩm cao {frame['cao']}% ảnh, "
            f"tâm ở {frame['tam']}% chiều ngang, chân cách mép dưới {frame['chan']}%). Chỉ vẽ phòng tắm xung quanh và sàn, bóng đổ dưới "
            "chân; KHÔNG di chuyển, KHÔNG phóng to thu nhỏ, KHÔNG vẽ lại sản phẩm, giữ nguyên khung 1:1 và góc nhìn của sản phẩm "
            "(phối cảnh tường, sàn phải khớp góc nhìn đó)." if frame else
            "Ảnh đính kèm là ảnh gốc của sản phẩm: giữ nguyên hoàn toàn sản phẩm.")
    if attempt == 1:
        return f"""Bây giờ tạo {role} cho mã {hoso.get('ma_day_du')} theo Bước 3 của skill (mục 3.3, 3.4) và tệp thực tế lắp đặt.
{keep} Không tả lại dáng sản phẩm bằng chữ, không lật, giữ logo, nút, tay gạt, bảng điều khiển như ảnh.
Tự viết prompt 5 câu theo 3.4 rồi tạo đúng một ảnh vuông 1:1. Phòng phải KHÁC các phòng đã dùng: {used}.
Loại nắp: {hoso.get('loai_nap') or 'theo hồ sơ'} (nắp điện tử: dây ngắn gọn cắm ổ có nắp che; nắp cơ/thường: không có dây điện)."""
    return f"""Ảnh vừa rồi chưa đạt. Lỗi cần sửa: {issues}
Tạo lại {role}, sửa đúng các lỗi trên. {keep} Tạo đúng một ảnh vuông 1:1."""


def p_qa(pos, n_same_body):
    extra = (f" Các ảnh đính kèm sau ảnh gốc là {n_same_body} ảnh đại diện đã đạt của các sản phẩm CÙNG THÂN: dùng cho Cửa 5."
             if n_same_body else "")
    return f"""Kiểm tra ảnh {pos} bạn vừa tạo theo mục 3.5 (5 cửa, theo thứ tự). Ảnh đính kèm đầu tiên là ảnh gốc để so.{extra}
Đo thật trên ảnh (chiều cao sản phẩm theo % chiều cao ảnh, khoảng cách chân tới mép dưới). Không chắc thì coi là sai.
Trả lời ngay, chỉ một khối ```json```:
{{"dat": false, "cua": {{"1_dung_ma": {{"dat": false, "ghi_chu": ""}}, "2_dung_cho": {{"dat": false, "ghi_chu": ""}}, "2b_ti_le": {{"dat": false, "ghi_chu": ""}},
 "3_dung_khuon": {{"dat": false, "ghi_chu": ""}}, "4_anh_sach": {{"dat": false, "ghi_chu": ""}}, "5_dong_nhat": {{"dat": true, "ghi_chu": ""}}}},
 "cao_phan_tram": 0, "chan_cach_mep_duoi_phan_tram": 0, "phong": "<mô tả ngắn phòng: phong cách, tường, sàn, tông>",
 "alt": "<alt tiếng Việt: tên sản phẩm + mã + bối cảnh>", "loi_can_sua": "<nếu chưa đạt: sửa gì, cụ thể>"}}"""


def p_qa_existing(pos, n_same_body):
    extra = (f" Các ảnh sau đó là {n_same_body} ảnh đại diện đã đạt của sản phẩm CÙNG THÂN: dùng cho Cửa 5." if n_same_body else "")
    return f"""Audit ảnh {pos} ĐANG CÓ trên website của sản phẩm này. Ảnh đính kèm thứ nhất là ảnh gốc đúng mã để so,
ảnh thứ hai là ảnh {pos} đang có (vai trò theo mục 3.3).{extra}
Chấm đúng theo mục 3.5 (5 cửa, theo thứ tự), đo thật trên ảnh. Ảnh sai mã, sai thân, hai nắp, sai chỗ, sai tỉ lệ, sai khuôn,
có chữ/watermark, hoặc không chắc thì "dat": false. Trả lời ngay, chỉ một khối ```json```:
{{"dat": false, "cua": {{"1_dung_ma": {{"dat": false, "ghi_chu": ""}}, "2_dung_cho": {{"dat": false, "ghi_chu": ""}}, "2b_ti_le": {{"dat": false, "ghi_chu": ""}},
 "3_dung_khuon": {{"dat": false, "ghi_chu": ""}}, "4_anh_sach": {{"dat": false, "ghi_chu": ""}}, "5_dong_nhat": {{"dat": true, "ghi_chu": ""}}}},
 "cao_phan_tram": 0, "phong": "<mô tả ngắn phòng>", "alt": "<alt tiếng Việt>", "loi_can_sua": "<nếu chưa đạt: sai gì>"}}"""


def p_content(item, hoso, current_html, has_drawing, note):
    cur = re.sub(r"\s+", " ", current_html or "")[:12000]
    return f"""Bây giờ làm Bước 5 (nội dung) cho mã {hoso.get('ma_day_du')} theo skill, dùng đúng hồ sơ bạn đã lập ở trên (không thêm số
hay tính năng ngoài hồ sơ; dòng chưa xác minh thì bỏ), viết tự nhiên theo tệp 3.
Nội dung hiện tại trên website (HTML): <<<{cur or '(trống)'}>>>
- Giữ cấu trúc: tóm tắt, đặc điểm nổi bật, bảng thông số, bản vẽ, tính năng và công nghệ, lưu ý lắp đặt, kết luận.
- Chỉ sửa phần sai, thiếu hoặc cụt; phần đúng giữ nguyên ý. Không đặt giá, khuyến mãi, bảo hành, xuất xứ.
- Rà bài hiện tại theo "QA nội dung" của Bước 5. Nếu bài hiện tại ĐÃ ĐÚNG và ĐỦ (đủ các mục, số liệu khớp hồ sơ, đúng loại nắp,
  đúng mã) thì đặt "can_sua": false và để trống "noi_dung_html" (chương trình giữ nguyên bài cũ). Bài trống, cụt, thiếu mục
  hay sai thì "can_sua": true và viết bài đầy đủ.
- {"Đặt đúng chuỗi {{BAN_VE}} ở mục bản vẽ (chương trình sẽ chèn ảnh bản vẽ vào đó)." if has_drawing else "Chưa có ảnh bản vẽ: mục bản vẽ chỉ ghi kích thước chính từ hồ sơ."}
- Tiêu đề theo mẫu ở Bước 5 mục 5; chỉ đổi tên khi tên hiện tại sai: "{item.get('name', '')}".
{('- Yêu cầu thêm của người dùng: ' + note) if note else ''}
Trả lời ngay, chỉ một khối ```json```:
{{"can_sua": true, "ten_san_pham": "", "doi_ten": false, "mo_ta_ngan_html": "", "noi_dung_html": "", "seo_title": "", "seo_description": "", "focus_keyword": "",
 "qa": {{"ma_khop": true, "so_lieu_co_nguon": true, "tinh_nang_dung_loai_nap": true, "ghi_chu": ""}}, "da_sua": ["<những gì đã sửa so với bài cũ>"]}}"""


# ───────────────────────── Hàng chờ tài khoản chung ─────────────────────────
# Mỗi tài khoản làm trọn MỘT sản phẩm (một side chat) rồi mới nhận sản phẩm tiếp theo, tính chung cho mọi tab/web.
POOL = {"q": None, "n": 0, "tokens": {}, "per": 1, "retired": set()}
POOL_LOCK = threading.Lock()


def per_account():
    """Số sản phẩm mỗi tài khoản làm song song (mặc định 1). Đổi khi đang chạy bằng `MuseConnect.exe v2-luong N`."""
    try:
        return max(1, min(16, int(mc.load_config().get("v2_per_account") or 1)))
    except (TypeError, ValueError):
        return 1


def pool_init():
    import queue as _q
    with POOL_LOCK:
        if POOL["q"] is None:
            accts = mc.load_accounts()["accounts"]
            usable = [n for n, a in accts.items() if a.get("logged_in") is not False and not mc.quota_active(a)]
            usable.sort(key=lambda n: accts[n].get("speed_img") or 60)  # tài khoản nhanh nhận việc trước
            POOL["q"], POOL["per"] = _q.Queue(), per_account()
            for _ in range(POOL["per"]):
                for n in usable:
                    POOL["q"].put(n)
            POOL["tokens"] = {n: POOL["per"] for n in usable}
            POOL["n"] = len(usable) * POOL["per"]
    return POOL["n"]


def pool_set_per(n):
    """Đổi số sản phẩm song song mỗi tài khoản ngay khi đang chạy (tăng: thêm suất ngay; giảm: thu lại khi xong việc)."""
    n = max(1, min(16, int(n)))
    cfg = mc.load_config()
    cfg["v2_per_account"] = n
    mc.CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    if mc.get_slots() < n:
        mc.set_slots(n)  # mỗi sản phẩm cần một tab
    pool_init()
    with POOL_LOCK:
        POOL["per"] = n
        for acc, have in POOL["tokens"].items():
            if acc in POOL["retired"]:
                continue
            for _ in range(max(0, n - have)):
                POOL["q"].put(acc)
                POOL["n"] += 1
            POOL["tokens"][acc] = max(have, n) if n > have else have
    return {"meta": {"ok": True}, "per_account": n, "slots": mc.get_slots(), "accounts": len(POOL["tokens"]) - len(POOL["retired"])}


FAIR = {"inflight": {}, "waiting": {}}  # chia công bằng giữa các web đang chạy cùng lúc


def pool_take(stop, site=None):
    """Lấy một suất tài khoản. Nhiều web cùng chờ thì mỗi web tối đa phần chia đều; web khác không chờ thì dùng hết."""
    with POOL_LOCK:
        FAIR["waiting"][site] = FAIR["waiting"].get(site, 0) + 1
    try:
        while True:
            if POOL["n"] <= 0:
                raise mc.MuseError("quota_all", "Không còn tài khoản dùng được (hết quota hoặc chưa đăng nhập).")
            if stop.is_set():
                raise mc.MuseError("stopped", "Người dùng đã dừng.")
            with POOL_LOCK:
                busy_sites = {s_ for s_, n in FAIR["waiting"].items() if n > 0} | {s_ for s_, n in FAIR["inflight"].items() if n > 0}
                share = max(1, -(-POOL["n"] // max(1, len(busy_sites))))
                others_waiting = any(n > 0 for s_, n in FAIR["waiting"].items() if s_ != site)
                over = others_waiting and FAIR["inflight"].get(site, 0) >= share
            if over:
                time.sleep(2)
                continue
            try:
                acc = POOL["q"].get(timeout=5)
            except Exception:
                continue
            if acc in POOL["retired"]:
                pool_give(acc)  # thu suất của tài khoản đã nghỉ
                continue
            with POOL_LOCK:
                FAIR["inflight"][site] = FAIR["inflight"].get(site, 0) + 1
            return acc
    finally:
        with POOL_LOCK:
            FAIR["waiting"][site] -= 1


def pool_give(acc, retire=False, site="__none__"):
    with POOL_LOCK:
        if site != "__none__" and FAIR["inflight"].get(site, 0) > 0:
            FAIR["inflight"][site] -= 1
        if retire:  # hết quota / mất đăng nhập: thu mọi suất của tài khoản này dần dần
            POOL["retired"].add(acc)
        if acc in POOL["retired"] or POOL["tokens"].get(acc, 0) > POOL["per"]:
            POOL["tokens"][acc] = POOL["tokens"].get(acc, 1) - 1
            POOL["n"] -= 1
            return
    POOL["q"].put(acc)


# ───────────────────────── Lượt đang chạy: ghi nhớ để tự chạy tiếp khi mở lại ─────────────────────────

def active_save(site_id, payload):
    cfg = mc.load_config()
    cfg.setdefault("v2_active", {})[site_id] = payload
    mc.CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def active_clear(site_id):
    cfg = mc.load_config()
    if site_id in cfg.get("v2_active", {}):
        cfg["v2_active"].pop(site_id)
        mc.CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def resume_active(delay=20):
    """Gọi khi cửa sổ MuseConnect mở: chạy tiếp các lượt chưa xong (bỏ qua phần đã đăng)."""
    def go():
        time.sleep(delay)  # chờ các tab và trình duyệt sẵn sàng
        for sid, pl in (mc.load_config().get("v2_active") or {}).items():
            pl = dict(pl, site=sid, skip_done=True)
            mc.log(f"V2: tự chạy tiếp lượt dở của {sid}")
            try:
                remote_start(pl)
            except Exception as e:
                mc.log(f"V2: không chạy tiếp được {sid}: {e}")
            time.sleep(5)
    threading.Thread(target=go, daemon=True).start()


# ───────────────────────── Lượt chạy gửi từ bên ngoài vào cửa sổ ─────────────────────────
REMOTE = {}  # id web -> hàm của tab trong cửa sổ, nhận yêu cầu chạy


def remote_start(payload):
    """Nhận yêu cầu chạy (từ lệnh `v2 --trong-cua-so`): đưa vào đúng tab trong cửa sổ để có bảng theo dõi;
    không có cửa sổ thì chạy nền trong tiến trình này."""
    sid = payload.get("site") or "kidohomes"
    if sid in REMOTE:
        REMOTE[sid](payload)
        return {"meta": {"ok": True}, "mode": "cua-so", "site": sid}
    items = parse_inputs("\n".join(payload.get("inputs") or []))
    if payload.get("from") and payload.get("to"):
        items += items_from_products(list_products(sid, payload["from"], payload["to"]))
    run = Run(items, payload.get("parts") or ["anh1", "anh2", "anh3"], note=payload.get("note", ""), publish=payload.get("publish", True),
              site=sid, skip_done=payload.get("skip_done", True), audit=payload.get("audit", True))
    run.start()
    return {"meta": {"ok": True}, "mode": "nen", "site": sid, "count": len(items), "report": str(run.report)}


# ───────────────────────── Một lượt chạy ─────────────────────────

class Run:
    def __init__(self, items, parts, note="", publish=True, on_update=None, workers=None, site="kidohomes", skip_done=True,
                 audit=True):
        self.audit = audit
        self.site = site if isinstance(site, dict) else (mc.get_site(site) or {"id": site, "name": site})
        self.sid = self.site["id"]
        self.skip_done = skip_done
        self.items = items
        self.parts = [p for p in PARTS_ALL if p in set(parts)]
        self.note, self.publish = note.strip(), publish
        self.on_update = on_update or (lambda item: None)
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.on_finish = None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.dir = project_dir() / "muse-output" / "v2" / self.sid / stamp
        self.dir.mkdir(parents=True, exist_ok=True)
        self.report = self.dir / "bao-cao.html"
        n_tokens = pool_init() or 1
        self.workers = workers or max(1, min(len(items), max(n_tokens, len(POOL["tokens"]) * 16)))
        items.sort(key=priority)  # ổn định: giữ thứ tự ngày đăng trong cùng nhóm
        for i, it in enumerate(items):
            it.update(idx=i + 1, step="Chờ", parts={p: {"state": "chờ"} for p in self.parts}, log=[], checks=[], conclusion="")

    def counts(self):
        """Đếm đúng nghĩa: đăng đủ / một phần / chưa đạt-thiếu nguồn / lỗi / đang làm / đang chờ, và tổng cộng dồn của cả web."""
        c = {"du": 0, "mot_phan": 0, "chua_dat": 0, "loi": 0, "dang_lam": 0, "cho": 0}
        for it in self.items:
            k = it.get("conclusion") or ""
            if k == "ĐÃ ĐĂNG":
                c["du"] += 1
            elif k == "ĐĂNG MỘT PHẦN":
                c["mot_phan"] += 1
            elif k.startswith("LỖI"):
                c["loi"] += 1
            elif k:
                c["chua_dat"] += 1  # CHƯA ĐĂNG, KHÔNG TÌM THẤY, ĐẠT (CHƯA ĐĂNG)
            elif (it.get("step") or "").startswith("Chờ"):
                c["cho"] += 1
            else:
                c["dang_lam"] += 1
        done = done_load(self.sid)  # cộng dồn mọi lượt: phần nào của sản phẩm nào đã đăng
        pids = {str(it["pid"]) for it in self.items if it.get("pid")}
        if len(pids) < len(self.items) // 2:  # lượt khôi phục từ URL, chưa tra ID: đếm theo toàn bộ danh sách đã đăng của web
            pids = set(done)
        c["tong"] = {p: sum(1 for pid in pids if p in done.get(pid, {})) for p in self.parts}
        c["n"], c["n_pid"] = len(self.items), len(self.items)
        c["song_song"] = POOL["per"] * max(0, len(POOL["tokens"]) - len(POOL["retired"]))
        return c

    def summary_text(self):
        c = self.counts()
        tong = " · ".join(f"{PART_LABEL[p]} {v}/{c['n_pid']}" for p, v in c["tong"].items())
        return (f"Lượt này: {c['du']} đăng đủ · {c['mot_phan']} một phần · {c['chua_dat']} chưa đạt/thiếu nguồn · {c['loi']} lỗi · "
                f"{c['dang_lam']} đang làm · {c['cho']} đang chờ  |  Cả web đã đăng (mọi lượt): {tong}  |  song song {c['song_song']}")

    # ---- tiện ích ----
    def upd(self, item, step=None, part=None, **kw):
        with self.lock:
            if step:
                item["step"] = step
                item["log"].append(f"{datetime.now():%H:%M:%S} {step}")
            if part:
                item["parts"].setdefault(part, {}).update(kw)
        self.on_update(item)
        self.write_report()

    def check_stop(self):
        if self.stop.is_set():
            raise mc.MuseError("stopped", "Người dùng đã dừng.")

    # ---- chạy ----
    def start(self, wait=False):
        if not mc.daemon_alive():
            mc.Daemon()
        t = threading.Thread(target=self._run_all, daemon=True)
        t.start()
        if wait:
            t.join()
        return self

    def _run_all(self):
        mc.load_dotenv_vars(project_dir())
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            list(pool.map(self._run_one, self.items))
        self.write_report(final=True)
        if self.on_finish and not self.stop.is_set():
            try:
                self.on_finish()
            except Exception:
                pass

    def _run_one(self, item):
        acc, give_back = None, True
        try:
            if self.stop.is_set():
                raise mc.MuseError("stopped", "Người dùng đã dừng.")
            self.upd(item, step="Chờ tài khoản rảnh")
            acc = pool_take(self.stop, self.sid)
            item["account"] = acc
            self.process(item)
        except mc.MuseError as e:
            item["error"] = f"{e.code}: {e}"
            if e.code in ("quota", "not_logged_in") and acc:
                give_back = False  # tài khoản này nghỉ; các tài khoản khác làm tiếp
                pool_give(acc, retire=True, site=self.sid)
            self.upd(item, step=f"Lỗi: {str(e)[:120]}")
        except Exception as e:  # noqa
            item["error"] = f"{type(e).__name__}: {e}"
            self.upd(item, step=f"Lỗi: {type(e).__name__}: {str(e)[:120]}")
        finally:
            if acc and give_back:
                pool_give(acc, site=self.sid)
            self.conclude(item)

    def process(self, item):
        wd = self.dir / mc.slugify(item["input"])[:60]
        wd.mkdir(parents=True, exist_ok=True)
        item["dir"] = str(wd)
        # 1. WordPress
        self.upd(item, step="Tra sản phẩm trên WordPress")
        self.resolve(item)
        self.check_stop()
        # 2. Muse: hồ sơ nguồn
        self.upd(item, step="Muse tìm đúng mã, lập hồ sơ nguồn")
        attach = skill_files("0", "1", "2", "2b", "3")
        if self.skip_done and item.get("pid"):  # chạy tiếp: phần đã đăng ở lượt trước thì bỏ qua
            prev = done_load(self.sid).get(str(item["pid"]), {})
            for p in self.parts:
                if p in prev:
                    self.upd(item, part=p, state="ĐÃ ĐĂNG", url=prev[p].get("url"), note=f"đã làm lượt trước ({prev[p]['at'][:16]})", previous=True)
            if all(p in prev for p in self.parts):
                self.upd(item, step="Đã làm đủ ở lượt trước")
                return
        r = muse("json", p_research(item, self.note, self.site.get("name", self.sid)), wd, account=item.get("account") or "auto",
                 attach=attach, name="ho-so", keys=("tim_thay", "ma_day_du"))
        hoso = r["data"]
        item.update(thread=r["meta"].get("thread_url"), account=r["meta"].get("account"), hoso=hoso)
        (wd / "ho-so.json").write_text(json.dumps(hoso, ensure_ascii=False, indent=2), encoding="utf-8")
        if not hoso.get("tim_thay", True):
            item["not_found"] = True
            self.upd(item, step="Muse không tìm thấy đúng mã: " + str(hoso.get("ly_do", ""))[:150])
            return
        self.check_stop()
        need_img = any(p in self.parts for p in ("anh1", "anh2", "anh3", "ban-ve"))
        anh_goc, ban_ve = None, None
        if need_img:
            anh_goc, ban_ve = self.reference(item, hoso, wd)
        current = self.current_images(item) if (self.audit and item.get("pid")) else {"anh": [], "ban_ve": None}
        for pos in (1, 2, 3):
            if f"anh{pos}" in self.parts and not item["parts"][f"anh{pos}"].get("previous"):
                self.check_stop()
                # Gallery chỉ làm khi ảnh đại diện đã đạt (QA/audit đạt hoặc tạo mới đạt)
                if pos > 1 and "anh1" in self.parts and item["parts"]["anh1"].get("state") != "ĐÃ ĐĂNG":
                    self.upd(item, part=f"anh{pos}", state="bỏ qua", note="chờ ảnh đại diện đạt rồi mới làm gallery")
                    continue
                if not anh_goc:
                    self.upd(item, part=f"anh{pos}", state="bỏ qua", note="không có ảnh gốc đúng mã")
                    continue
                if len(current["anh"]) >= pos and self.audit_image(item, hoso, pos, anh_goc, current["anh"][pos - 1], wd):
                    continue  # ảnh có sẵn đạt: giữ
                self.make_image(item, hoso, pos, anh_goc, wd)
        if "ban-ve" in self.parts and not item["parts"]["ban-ve"].get("previous"):
            self.check_stop()
            if not (current["ban_ve"] and self.audit_drawing(item, hoso, current["ban_ve"], wd)):
                self.drawing(item, ban_ve, wd)
        if "noi-dung" in self.parts and not item["parts"]["noi-dung"].get("previous"):
            self.check_stop()
            self.content(item, hoso, wd)
        self.verify(item)

    def public(self, path):
        base = (self.site.get("public_url") or "").rstrip("/")
        return base + path if base else path

    # ---- các bước ----
    def resolve(self, item):
        wp = mc.WP(self.site)
        if item.get("pid") and item.get("permalink"):  # lấy từ danh sách theo ngày: đã có sẵn
            path = urllib.parse.urlsplit(item["permalink"]).path
            item.update(public=self.public(path), base=mc.product_base(item["permalink"]) or mc.slugify(item.get("name", "")))
            return
        inp = item["input"]
        fields = "id,name,sku,permalink,images,categories"
        found = []
        if inp.lower().startswith("http"):
            path = "/" + urllib.parse.urlsplit(inp).path.strip("/") + "/"
            slug = path.strip("/").split("/")[-1]
            same = lambda p: urllib.parse.urlsplit(p.get("permalink", "")).path.rstrip("/") + "/" == path
            found = [p for p in (wp.req("GET", f"/wp-json/wc/v3/products?slug={urllib.parse.quote(slug)}&_fields={fields}") or []) if same(p)]
            if not found:  # đường dẫn tuỳ chỉnh: slug thật có thể khác (vd. thêm -chinh-hang)
                words = re.sub(r"^(inax|lixil|ariston|lorca|toto|caesar|viglacera)-", "", slug).replace("-", " ")
                for q in (slug, words):
                    hits = wp.req("GET", f"/wp-json/wc/v3/products?search={urllib.parse.quote(q)}&per_page=50&_fields={fields}") or []
                    found = [p for p in hits if same(p)]
                    if found:
                        break
        else:
            found = wp.req("GET", f"/wp-json/wc/v3/products?sku={urllib.parse.quote(inp)}&_fields={fields}") or []
            if not found:
                found = [p for p in (wp.req("GET", f"/wp-json/wc/v3/products?search={urllib.parse.quote(inp)}&per_page=20&_fields={fields}") or [])
                         if inp.lower().replace(" ", "") in (p.get("sku", "") + p.get("name", "")).lower().replace(" ", "")]
        if len(found) > 1:
            found = [p for p in found if p.get("sku", "").lower() == inp.lower()] or found[:1]
        if found:
            p = found[0]
            path = urllib.parse.urlsplit(p.get("permalink", "")).path
            item.update(pid=p["id"], name=p.get("name"), sku=p.get("sku") or (inp if not inp.startswith("http") else ""),
                        permalink=p.get("permalink"), public=self.public(path) if path else p.get("permalink"),
                        base=mc.product_base(p.get("permalink", "")) or mc.slugify(p.get("name", "")))
        else:
            last = urllib.parse.urlsplit(inp).path.strip("/").replace("/", "-") if inp.lower().startswith("http") else inp
            item.update(pid=None, sku=inp if not inp.lower().startswith("http") else "", base=mc.slugify(last))
            item["log"].append("Không có trên WordPress: chỉ tạo tệp, không đăng.")

    def reference(self, item, hoso, wd):
        self.upd(item, step="Python gom ảnh ứng viên từ trang nguồn")
        site_imgs = []
        if item.get("pid"):
            try:
                cur = self.current_images(item)
                site_imgs = [i["src"] for i in cur["anh"] if i.get("src")]
            except Exception:
                pass
        cands = collect_candidates(item, hoso, wd / "ung-vien", site_images=site_imgs)
        if not cands:
            self.upd(item, step="Không lấy được ảnh nào từ trang nguồn")
            item["log"].append("Thiếu ảnh gốc: trang nguồn không có ảnh đúng mã tải được.")
            return None, None
        self.upd(item, step=f"Muse chọn ảnh gốc / bản vẽ trong {len(cands)} ảnh")
        r = muse("json", p_choose(cands, hoso), wd, thread=item["thread"], account=item["account"], keys=("anh_goc",),
                 attach=[c["file"] for c in cands], name="chon-anh")
        ch = r["data"]
        item["choose"] = ch
        pick = lambda k: cands[int(ch[k]) - 1]["file"] if isinstance(ch.get(k), (int, float)) and 1 <= int(ch[k]) <= len(cands) else None
        anh_goc, ban_ve = pick("anh_goc"), pick("ban_ve")
        if not anh_goc and ch.get("can_ghep") and pick("anh_than") and pick("anh_nap"):
            self.upd(item, step="Muse ghép ảnh gốc (thân + nắp)")
            for _ in range(2):
                g = muse("img", p_compose(), wd, thread=item["thread"], account=item["account"],
                         attach=[pick("anh_than"), pick("anh_nap")], name="anh-goc-ghep")
                f = (g.get("images") or [{}])[0].get("file")
                q = muse("json", 'Kiểm ảnh gốc vừa ghép theo mục 3.1 bước 3 (một bệ, một nắp, thân giống hệt ảnh hãng). '
                         'Trả lời ngay, chỉ một khối ```json```: {"dat": false, "loi": ""}', wd,
                         thread=item["thread"], account=item["account"], name="qa-anh-goc")
                if f and q["data"].get("dat"):
                    anh_goc = f
                    break
        if anh_goc:
            dst = wd / ("anh-goc" + Path(anh_goc).suffix)
            shutil.copy2(anh_goc, dst)
            anh_goc = str(dst)
            code = (hoso.get("ma_day_du") or item.get("sku") or "").split("/")[0]
            store = project_dir() / "nguon" / code
            if code and not any(store.glob("anh-goc.*")):  # lưu lại cho lần sau
                store.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, store / dst.name)
        else:
            item["log"].append("Muse không chọn được ảnh gốc đúng mã: " + str(ch.get("ly_do", ""))[:200])
        item["anh_goc"] = anh_goc
        return anh_goc, ban_ve

    def current_images(self, item):
        """Ảnh đang có của sản phẩm (đọc mới): ảnh không gian theo thứ tự và bản vẽ (tên ban-ve-...)."""
        prod = mc.WP(self.site).req("GET", f"/wp-json/wc/v3/products/{item['pid']}?_fields=images")
        anh, bv = [], None
        for i in prod.get("images", []):
            name = i.get("src", "").rsplit("/", 1)[-1]
            if name.startswith("ban-ve"):
                bv = i
            else:
                anh.append(i)
        return {"anh": anh, "ban_ve": bv}

    def _download(self, url, dst):
        from PIL import Image
        data, _ = http_get(url + ("&" if "?" in url else "?") + f"v={int(time.time())}", timeout=60)
        im = Image.open(io.BytesIO(data))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        im = im.convert("RGB")
        im.save(dst, "WEBP", quality=92)
        return str(dst)

    def audit_image(self, item, hoso, pos, anh_goc, img, wd):
        """Audit ảnh đang có ở vị trí pos: Muse chấm 5 cửa so với ảnh gốc. Đạt thì giữ (đổi tên nếu sai Bước 6)."""
        part = f"anh{pos}"
        self.upd(item, step=f"Muse audit ảnh {pos} đang có", part=part, state="đang audit")
        try:
            f = self._download(img["src"], wd / f"dang-co-anh{pos}.webp")
        except Exception as e:
            self.upd(item, part=part, note=f"không tải được ảnh đang có: {e}")
            return False
        body = hoso.get("ma_than") or ""
        reg = reg_load(self.sid)
        same = [x["file"] for x in reg["bodies"].get(body, []) if x.get("sku") != item.get("sku") and Path(x["file"]).is_file()][:3] if pos == 1 else []
        q = muse("json", p_qa_existing(pos, len(same)), wd, thread=item["thread"], account=item["account"], keys=("dat",),
                 attach=[anh_goc, f] + same, name=f"audit-anh{pos}")["data"]
        self.upd(item, part=part, qa=q, audited=True)
        if not q.get("dat"):
            self.upd(item, part=part, note="ảnh đang có chưa đạt, tạo lại: " + str(q.get("loi_can_sua", ""))[:160])
            return False
        reg_update(room=q.get("phong"), body=body if pos == 1 else None, image1=f if pos == 1 else None, sku=item.get("sku"), site=self.sid)
        exp = f"{item['base']}{'' if pos == 1 else f'-{pos - 1}'}.webp"
        name = img.get("src", "").rsplit("/", 1)[-1]
        if name != exp and self.publish:  # đạt nhưng sai tên theo Bước 6: tải lại đúng tên, thay đúng vị trí
            self.upd(item, step=f"Python đổi tên ảnh {pos} đang có", part=part, state="đang đăng")
            info = mc.wp_publish_image({"meta": {"ok": True}, "images": [{"file": f, "alt": img.get("alt") or q.get("alt", "")}]},
                                       {"product": item["pid"], "position": pos, "alt": img.get("alt") or q.get("alt"), "site": self.site})
            url, note = info.get("url"), f"ảnh có sẵn đạt, đã đổi tên {name} → {exp}"
        else:
            url, note = img.get("src"), "ảnh có sẵn, Muse audit đạt"
        done_mark(self.sid, item["pid"], part, url)
        self.upd(item, part=part, state="ĐÃ ĐĂNG", url=url, file=f, kept=True, note=note)
        return True

    def audit_drawing(self, item, hoso, img, wd):
        self.upd(item, step="Muse audit bản vẽ đang có", part="ban-ve", state="đang audit")
        try:
            f = self._download(img["src"], wd / "dang-co-ban-ve.webp")
        except Exception:
            return False
        q = muse("json", f"""Ảnh đính kèm là bản vẽ kỹ thuật đang có trên website của mã {hoso.get('ma_day_du')} (thân {hoso.get('ma_than')}).
Kiểm tra theo QA bản vẽ ở Bước 4: đúng mã thân, hình khớp kiểu bồn/dáng sản phẩm, chữ số đọc được, không watermark đại lý khác,
số chính khớp hồ sơ. Không chắc thì coi là sai. Trả lời ngay, chỉ một khối ```json```: {{"dat": false, "ly_do": ""}}""",
                 wd, thread=item["thread"], account=item["account"], attach=[f], name="audit-ban-ve")["data"]
        if not q.get("dat"):
            self.upd(item, part="ban-ve", note="bản vẽ đang có chưa đạt: " + str(q.get("ly_do", ""))[:160])
            return False
        exp = f"ban-ve-ki-thuat-{item['base']}.webp"
        if img.get("src", "").rsplit("/", 1)[-1] != exp and self.publish:
            self.drawing(item, f, wd)  # đạt nhưng sai tên: tải lại đúng tên, đặt cuối thư viện
            self.upd(item, part="ban-ve", kept=True, note="bản vẽ có sẵn đạt, đã đổi tên đúng Bước 6")
        else:
            item["drawing_url"] = img.get("src")
            done_mark(self.sid, item["pid"], "ban-ve", img.get("src"))
            self.upd(item, part="ban-ve", state="ĐÃ ĐĂNG", url=img.get("src"), kept=True, note="bản vẽ có sẵn, Muse audit đạt")
        return True

    def make_image(self, item, hoso, pos, anh_goc, wd):
        part, issues = f"anh{pos}", ""
        body = hoso.get("ma_than") or ""
        try:
            framed, frame = framed_reference(anh_goc, pos, wd)
        except Exception as e:  # ảnh gốc không tách được nền: gửi ảnh gốc như cũ
            mc.log(f"V2: không đặt được khung ({e}), dùng ảnh gốc")
            framed, frame = anh_goc, None
        for attempt in range(1, MAX_TRIES + 1):
            self.check_stop()
            self.upd(item, step=f"Muse tạo ảnh {pos} (lần {attempt})", part=part, state=f"đang tạo (lần {attempt})")
            reg = reg_load(self.sid)
            try:
                r = muse("img", p_image(pos, hoso, reg["rooms"], issues, attempt, frame), wd, thread=item["thread"],
                         account=item["account"], attach=[framed], name=f"anh{pos}-lan{attempt}")
            except mc.MuseError as e:
                if e.code not in ("no_image",):
                    raise
                issues = "lần trước bạn chỉ trả lời bằng chữ, không có ảnh: hãy TẠO ẢNH ngay, đúng một ảnh"
                continue
            f = (r.get("images") or [{}])[0].get("file")
            if not f:
                issues = "không thấy ảnh trong câu trả lời"
                continue
            same = [x["file"] for x in reg["bodies"].get(body, []) if x.get("sku") != item.get("sku") and Path(x["file"]).is_file()][:3] if pos == 1 else []
            self.upd(item, step=f"Muse tự kiểm ảnh {pos} (5 cửa)", part=part, state=f"đang QA (lần {attempt})", file=f)
            q = muse("json", p_qa(pos, len(same)), wd, thread=item["thread"], account=item["account"], keys=("dat",),
                     attach=[anh_goc] + same, name=f"qa-anh{pos}-lan{attempt}")["data"]
            self.upd(item, part=part, qa=q, tries=attempt)
            if q.get("dat"):
                reg_update(room=q.get("phong"), body=body if pos == 1 else None, image1=f if pos == 1 else None, sku=item.get("sku"), site=self.sid)
                self.post_image(item, pos, f, q.get("alt") or f"{item.get('name', '')} - ảnh {pos}")
                return
            issues = q.get("loi_can_sua") or "; ".join(f"{k}: {v.get('ghi_chu')}" for k, v in (q.get("cua") or {}).items()
                                                        if isinstance(v, dict) and not v.get("dat"))
        self.upd(item, part=part, state="CHƯA ĐẠT", note=f"sai sau {MAX_TRIES} lần: {issues[:200]}")

    def post_image(self, item, pos, file, alt):
        part = f"anh{pos}"
        if not (self.publish and item.get("pid")):
            self.upd(item, part=part, state="đạt (chưa đăng)", file=file)
            return
        self.upd(item, step=f"Python đăng ảnh {pos}", part=part, state="đang đăng")
        info = mc.wp_publish_image({"meta": {"ok": True}, "images": [{"file": file, "alt": alt}]},
                                   {"product": item["pid"], "position": pos, "alt": alt, "site": self.site})
        done_mark(self.sid, item["pid"], part, info.get("url"))
        self.upd(item, part=part, state="ĐÃ ĐĂNG", url=info.get("url"), media_id=info.get("media_id"), file=file)

    def drawing(self, item, ban_ve, wd):
        from PIL import Image
        if not ban_ve:
            self.upd(item, part="ban-ve", state="thiếu", note="không có bản vẽ đúng mã ở nguồn")
            return
        im = Image.open(ban_ve)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        im = im.convert("RGB")
        im.thumbnail((2000, 2000))
        name = f"ban-ve-ki-thuat-{item['base']}.webp"
        f = wd / name
        im.save(f, "WEBP", quality=90)
        if not (self.publish and item.get("pid")):
            self.upd(item, part="ban-ve", state="có (chưa đăng)", file=str(f))
            return
        self.upd(item, step="Python đăng bản vẽ", part="ban-ve", state="đang đăng")
        wp = mc.WP(self.site)
        with mc.product_lock(f"{self.sid}:{item['pid']}"):
            media = wp.upload(str(f), name, f"Bản vẽ kỹ thuật {item.get('name', '')}", pid=item["pid"])
            prod = wp.req("GET", f"/wp-json/wc/v3/products/{item['pid']}")
            imgs = [{"id": i["id"]} for i in prod.get("images", [])
                    if i.get("id") != media["id"] and not i.get("src", "").rsplit("/", 1)[-1].startswith("ban-ve")]
            wp.put_images(item["pid"], imgs + [{"id": media["id"]}])
        item["drawing_url"] = media.get("source_url")
        done_mark(self.sid, item["pid"], "ban-ve", media.get("source_url"))
        self.upd(item, part="ban-ve", state="ĐÃ ĐĂNG", url=media.get("source_url"), media_id=media["id"], file=str(f))

    def content(self, item, hoso, wd):
        self.upd(item, step="Muse viết / sửa nội dung", part="noi-dung", state="đang viết")
        wp = mc.WP(self.site)
        cur = ""
        if item.get("pid"):
            cur = wp.req("GET", f"/wp-json/wc/v3/products/{item['pid']}?_fields=description").get("description", "")
        r = muse("json", p_content(item, hoso, cur, bool(item.get("drawing_url")), self.note), wd, keys=("can_sua",),
                 thread=item["thread"], account=item["account"], name="noi-dung", timeout=600)
        c = r["data"]
        (wd / "noi-dung.json").write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
        if c.get("can_sua") is False and len(re.sub(r"<[^>]+>", "", cur or "")) > 400:  # bài đang có đạt: giữ nguyên
            if item.get("pid"):
                done_mark(self.sid, item["pid"], "noi-dung", item.get("public"))
            self.upd(item, part="noi-dung", state="ĐÃ ĐĂNG", url=item.get("public"), kept=True,
                     note="nội dung đang có đạt QA Bước 5, giữ nguyên")
            return
        html = c.get("noi_dung_html") or ""
        if item.get("drawing_url"):
            img = f'<figure class="wp-block-image"><img src="{item["drawing_url"]}" alt="Bản vẽ kỹ thuật {htmlmod.escape(item.get("name", ""))}"/></figure>'
            html = html.replace("{{BAN_VE}}", img)
        html = html.replace("{{BAN_VE}}", "")
        qa = c.get("qa") or {}
        ok_qa = all(qa.get(k, True) for k in ("ma_khop", "so_lieu_co_nguon", "tinh_nang_dung_loai_nap"))
        if not ok_qa or not html.strip():
            self.upd(item, part="noi-dung", state="CHƯA ĐẠT", note=str(qa.get("ghi_chu", "Muse tự QA chưa đạt"))[:200])
            return
        if not (self.publish and item.get("pid")):
            self.upd(item, part="noi-dung", state="đạt (chưa đăng)", file=str(wd / "noi-dung.json"))
            return
        self.upd(item, step="Python đăng nội dung", part="noi-dung", state="đang đăng")
        body = {"description": html, "short_description": c.get("mo_ta_ngan_html", ""),
                "meta_data": [{"key": "rank_math_title", "value": c.get("seo_title", "")},
                              {"key": "rank_math_description", "value": c.get("seo_description", "")},
                              {"key": "rank_math_focus_keyword", "value": c.get("focus_keyword", "")}]}
        if c.get("doi_ten") and c.get("ten_san_pham"):
            body["name"] = c["ten_san_pham"]
        with mc.product_lock(f"{self.sid}:{item['pid']}"):
            wp.req("PUT", f"/wp-json/wc/v3/products/{item['pid']}", body)
        done_mark(self.sid, item["pid"], "noi-dung", item.get("public"))
        self.upd(item, part="noi-dung", state="ĐÃ ĐĂNG", url=item.get("public"), changes=c.get("da_sua", []))

    def verify(self, item):
        """Xác thực bằng dữ liệu thật trên WordPress (đọc mới, không qua bộ đệm)."""
        if not (self.publish and item.get("pid")):
            return
        self.upd(item, step="Python xác thực trên WordPress")
        wp = mc.WP(self.site)
        prod = wp.req("GET", f"/wp-json/wc/v3/products/{item['pid']}")
        imgs = prod.get("images", [])
        names = [i.get("src", "").rsplit("/", 1)[-1] for i in imgs]
        checks = []
        for pos in (1, 2, 3):
            st = item["parts"].get(f"anh{pos}", {})
            if st.get("state") != "ĐÃ ĐĂNG":
                continue
            exp = f"{item['base']}{'' if pos == 1 else f'-{pos - 1}'}.webp"
            ok_pos = len(names) >= pos and names[pos - 1] == exp
            checks.append((f"Ảnh {pos} đúng vị trí, đúng tên {exp}", ok_pos, names[pos - 1] if len(names) >= pos else "thiếu"))
            try:
                data, ctype = http_get(st["url"] + f"?v={int(time.time())}", timeout=40)
                checks.append((f"Ảnh {pos} mở được", "image" in ctype, f"{len(data) // 1024} KB"))
            except Exception as e:
                checks.append((f"Ảnh {pos} mở được", False, str(e)[:80]))
        if item["parts"].get("ban-ve", {}).get("state") == "ĐÃ ĐĂNG":
            checks.append(("Bản vẽ ở cuối thư viện ảnh", bool(names) and names[-1].startswith("ban-ve-ki-thuat-"), names[-1] if names else ""))
        b = item["base"]
        expected = {f"{b}.webp", f"{b}-1.webp", f"{b}-2.webp", f"ban-ve-ki-thuat-{b}.webp"}
        odd = [n for n in names if n.startswith(b) and n not in expected]  # vd. base-2-1.webp, base-scaled.webp
        checks.append(("Không có tệp trùng đuôi -1-1 / -scaled", not odd, ", ".join(odd)[:200] or "đúng tên"))
        checks.append(("Ảnh trong thư viện không lặp", len(set(i["id"] for i in imgs)) == len(imgs), f"{len(imgs)} ảnh"))
        if item["parts"].get("noi-dung", {}).get("state") == "ĐÃ ĐĂNG":
            desc = prod.get("description", "")
            code = (item.get("hoso") or {}).get("ma_day_du") or item.get("sku") or ""
            checks.append(("Nội dung có đúng mã", code.split("/")[0].lower() in desc.lower(), code))
            checks.append(("Nội dung không còn chỗ trống {{…}}", "{{" not in desc, ""))
            checks.append(("Nội dung không trích nguồn cấm", not any(b in desc for b in ("inaxvietnam.vn",)), ""))
        if all(p in self.parts for p in ("anh1", "anh2", "anh3")):
            checks.append(("Đủ ít nhất 3 ảnh không gian", len([n for n in names if not n.startswith("ban-ve")]) >= 3,
                           f"{len([n for n in names if not n.startswith('ban-ve')])} ảnh"))
        item["checks"] = checks
        self.upd(item)

    def conclude(self, item):
        states = [v.get("state", "") for v in item["parts"].values()]
        if item.get("not_found"):
            c = "KHÔNG TÌM THẤY"
        elif item.get("error"):
            c = "LỖI: " + item["error"][:120]
        elif all(s == "ĐÃ ĐĂNG" for s in states) and all(ok for _, ok, _ in item["checks"] if not _.startswith("Đủ ít nhất")):
            c = "ĐÃ ĐĂNG"
        elif any(s == "ĐÃ ĐĂNG" for s in states):
            c = "ĐĂNG MỘT PHẦN"
        elif not self.publish and all(s.startswith("đạt") or s.startswith("có") for s in states):
            c = "ĐẠT (CHƯA ĐĂNG)"
        else:
            c = "CHƯA ĐĂNG"
        item["conclusion"] = c
        self.upd(item, step="Xong" if not item.get("error") else item["step"])

    # ---- báo cáo ----
    def write_report(self, final=False):
        with self.lock:
            rows, csvrows = [], [["STT", "Đầu vào", "Mã", "Sản phẩm", "Link", *[PART_LABEL[p] for p in self.parts], "Kết luận", "Xác thực lỗi"]]
            for it in self.items:
                cells = []
                for p in self.parts:
                    st = it["parts"].get(p, {})
                    url, f = st.get("url"), st.get("file")
                    thumb = ""
                    if p.startswith("anh") or p == "ban-ve":
                        src = url or (Path(f).as_uri() if f and Path(f).is_file() else "")
                        thumb = f'<a href="{src}" target="_blank"><img src="{src}"></a>' if src else ""
                    qa = st.get("qa") or {}
                    qa_txt = ""
                    if qa:
                        bad = [k for k, v in (qa.get("cua") or {}).items() if isinstance(v, dict) and not v.get("dat")]
                        qa_txt = f"<div class=s>Muse QA: {'đạt' if qa.get('dat') else 'chưa đạt ' + ', '.join(bad)} · cao {qa.get('cao_phan_tram', '?')}% · {st.get('tries', 1)} lần</div>"
                    note = f"<div class=s>{htmlmod.escape(str(st.get('note', '')))}</div>" if st.get("note") else ""
                    chg = ("<div class=s>" + htmlmod.escape("; ".join(st.get("changes", []))[:300]) + "</div>") if st.get("changes") else ""
                    cls = "ok" if st.get("state") == "ĐÃ ĐĂNG" else ("bad" if st.get("state") in ("CHƯA ĐẠT", "thiếu") else "")
                    link = f' <a href="{url}" target="_blank">mở</a>' if url and not thumb else ""
                    cells.append(f"<td class={cls}>{thumb}<b>{htmlmod.escape(st.get('state', ''))}</b>{link}{qa_txt}{note}{chg}</td>")
                bad_checks = [f"{n} ({d})" for n, ok, d in it.get("checks", []) if not ok]
                checks = "".join(f"<li class={'ok' if ok else 'bad'}>{'✓' if ok else '✗'} {htmlmod.escape(n)} <span class=s>{htmlmod.escape(str(d))}</span></li>" for n, ok, d in it.get("checks", []))
                plink = it.get("public") or it.get("permalink") or ""
                ho = it.get("hoso") or {}
                src = "".join(f'<div class=s><a href="{htmlmod.escape(s.get("url", ""))}" target="_blank">{htmlmod.escape(urllib.parse.urlsplit(s.get("url", "")).netloc)}</a></div>'
                              for s in ho.get("nguon", [])[:4])
                rows.append(f"""<tr><td>{it['idx']}</td><td><b>{htmlmod.escape(ho.get('ma_day_du') or it.get('sku') or it['input'])}</b>
<div><a href="{plink}" target="_blank">{htmlmod.escape(it.get('name') or it['input'])}</a></div>{src}<div class=s>{htmlmod.escape(it.get('step', ''))}</div></td>
{''.join(cells)}<td><b class={'ok' if it.get('conclusion') == 'ĐÃ ĐĂNG' else 'bad'}>{htmlmod.escape(it.get('conclusion') or '…')}</b><ul>{checks}</ul></td></tr>""")
                csvrows.append([it["idx"], it["input"], ho.get("ma_day_du") or it.get("sku", ""), it.get("name", ""), plink,
                                *[it["parts"].get(p, {}).get("url") or it["parts"].get(p, {}).get("state", "") for p in self.parts],
                                it.get("conclusion", ""), "; ".join(bad_checks)])
            summary = htmlmod.escape(self.summary_text())
            page = f"""<!doctype html><html lang=vi><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
{'' if final else '<meta http-equiv=refresh content=10>'}<title>MuseConnect V2 – báo cáo</title><style>
body{{font:14px/1.45 system-ui,sans-serif;margin:16px;color:#1d1d1f;background:#fff}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ddd;padding:6px;vertical-align:top}}th{{background:#f4f4f6;text-align:left}}img{{width:150px;display:block;margin-bottom:4px}}
.s{{color:#666;font-size:12px}}.ok{{color:#0a7a32}}.bad{{color:#b3261e}}td.ok{{background:#f1fbf4}}td.bad{{background:#fdf3f2}}ul{{margin:4px 0;padding-left:16px}}
</style><h1>Báo cáo MuseConnect V2</h1><p>{datetime.now():%d/%m/%Y %H:%M} · {len(self.items)} sản phẩm ·
phần làm: {', '.join(PART_LABEL[p] for p in self.parts)}{' · KHÔNG đăng (chỉ tạo)' if not self.publish else ''}{(' · yêu cầu thêm: ' + htmlmod.escape(self.note)) if self.note else ''}</p>
<p><b>{summary}</b></p>
<table><tr><th>#</th><th>Sản phẩm</th>{''.join(f'<th>{PART_LABEL[p]}</th>' for p in self.parts)}<th>Kết luận và xác thực</th></tr>{''.join(rows)}</table>"""
            try:
                self.report.write_text(page, encoding="utf-8")
                with open(self.dir / "bao-cao.csv", "w", encoding="utf-8-sig", newline="") as fh:
                    csv.writer(fh).writerows(csvrows)
            except OSError:
                pass


# ───────────────────────── Dòng lệnh ─────────────────────────

def n_space_images(p):
    return sum(1 for i in (p.get("images") or []) if not i.get("src", "").rsplit("/", 1)[-1].startswith("ban-ve"))


def items_from_products(products):
    return [{"input": p.get("permalink") or str(p["id"]), "pid": p["id"], "name": p.get("name"), "sku": p.get("sku", ""),
             "permalink": p.get("permalink"), "n_img": n_space_images(p)} for p in products]


def priority(it):
    """Ưu tiên: đã có ảnh đại diện nhưng gallery chưa đủ -> làm gallery trước; rồi sản phẩm đủ ảnh (audit); cuối: chưa có ảnh."""
    n = it.get("n_img")
    if n is None:
        return 1
    return 0 if 1 <= n < 3 else (1 if n >= 3 else 2)


def cmd_v2(args):
    parts_ = [p.strip() for p in args.parts.split(",") if p.strip() in PARTS_ALL]
    if args.trong_cua_so:  # gửi vào cửa sổ MuseConnect đang chạy: có bảng theo dõi
        pl = {"site": args.site, "inputs": list(args.inputs or []), "from": args.tu_ngay, "to": args.den_ngay, "parts": parts_,
              "note": args.note or "", "publish": not args.no_post, "skip_done": not args.lam_lai, "audit": not args.khong_audit}
        r = mc.daemon_request("/v2", pl, timeout=60)
        if not r:
            raise mc.MuseError("daemon_lost", "MuseConnect chưa chạy (mở cửa sổ MuseConnect trước).")
        return r
    text = "\n".join(args.inputs or [])
    csv_path = None
    if len(args.inputs or []) == 1 and Path(args.inputs[0]).is_file():
        csv_path, text = args.inputs[0], ""
    items = parse_inputs(text, csv_path)
    if args.tu_ngay and args.den_ngay:
        items += items_from_products(list_products(args.site, args.tu_ngay, args.den_ngay))
    if not items:
        raise mc.MuseError("empty", "Không có URL hoặc mã nào.")
    parts = [p.strip() for p in args.parts.split(",") if p.strip() in PARTS_ALL]

    def show(item):
        mc.log(f"V2 [{item['idx']}] {item.get('sku') or item['input']}: {item.get('step')}")

    run = Run(items, parts, note=args.note or "", publish=not args.no_post, on_update=show, site=args.site,
              skip_done=not args.lam_lai, audit=not args.khong_audit)
    run.start(wait=True)
    return {"meta": {"ok": all(i.get("conclusion") in ("ĐÃ ĐĂNG", "ĐẠT (CHƯA ĐĂNG)") for i in items), "type": "v2",
                     "report": str(run.report), "dir": str(run.dir)},
            "results": [{"input": i["input"], "sku": (i.get("hoso") or {}).get("ma_day_du") or i.get("sku"), "conclusion": i.get("conclusion"),
                         "parts": {k: {kk: v.get(kk) for kk in ("state", "url", "note") if v.get(kk)} for k, v in i["parts"].items()},
                         "failed_checks": [n for n, ok, _ in i.get("checks", []) if not ok], "error": i.get("error")} for i in items]}
