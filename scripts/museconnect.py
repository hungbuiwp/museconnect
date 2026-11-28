#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MuseConnect — cầu nối Antigravity <-> muse.ai KHÔNG cần tiện ích trình duyệt.

Script tự mở một trình duyệt riêng (Playwright, mỗi tài khoản một profile),
gửi yêu cầu vào khung chat muse.ai, chờ kết quả rồi in ra MỘT đối tượng JSON
trên stdout (log đi ra stderr) để Antigravity đọc và đăng lên WordPress.

Lệnh:
  MuseConnect                            (không tham số) Giao diện quản lý tài khoản
  MuseConnect login <tên>                Mở trình duyệt để tự đăng nhập muse.ai
  MuseConnect accounts [--check]         Liệt kê tài khoản (JSON)
  MuseConnect content "<chủ đề>"         Viết bài -> JSON (title, content_html, ...)
  MuseConnect img "<mô tả ảnh>"          Tạo ảnh -> WebP + JSON
  MuseConnect ask "<@muse-img ... | @muse-content ... | câu tự nhiên>"
  MuseConnect inspect                    Chẩn đoán DOM khi muse.ai đổi giao diện
  MuseConnect serve                      Chạy chế độ nhanh không giao diện
  MuseConnect slots [N]                  Xem/đặt số luồng song song mỗi tài khoản
  MuseConnect batch jobs.json            Chạy song song nhiều việc, trả JSON gộp

Chế độ nhanh: khi cửa sổ MuseConnect đang mở (hoặc ẩn dưới khay), nó giữ sẵn trình duyệt + trang
muse.ai và nghe ở http://127.0.0.1:17878. Các lệnh img/content/ask tự chuyển việc sang đó nên
không phải khởi động trình duyệt lại. Gọi thẳng không qua exe (nhanh nhất):
  curl.exe -s -H "X-Muse: 1" --data-binary "@prompt.txt" "http://127.0.0.1:17878/img?name=slug&out=C:/duong/dan"

Phụ thuộc: pip install playwright pillow pystray pyinstaller  (và: python -m playwright install chromium)
Hướng dẫn dựng lại trên máy khác: museconnect-software.md
"""

import argparse
import base64
import io
import json
import os
import re
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import unicodedata
from datetime import datetime
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

HOME = Path(os.environ.get("MUSE_HOME") or Path.home() / ".museconnect")
PROFILES = HOME / "profiles"
ACCOUNTS_FILE = HOME / "accounts.json"
BASE_URL = (os.environ.get("MUSE_URL") or "https://muse.ai/").rstrip("/") + "/"
PORT = int(os.environ.get("MUSE_PORT") or 17878)
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")


def log(*a):
    print("[muse]", *a, file=sys.stderr, flush=True)


class MuseError(Exception):
    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code, self.extra = code, extra


# ───────────────────────── Tài khoản ─────────────────────────

def load_accounts():
    if ACCOUNTS_FILE.exists():
        return json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))
    return {"default": None, "accounts": {}}


def save_accounts(data):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = ACCOUNTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ACCOUNTS_FILE)


ACCOUNTS_LOCK = threading.RLock()  # chế độ nhanh chạy nhiều tài khoản song song: tránh ghi đè accounts.json


def update_account(name, **fields):
    with ACCOUNTS_LOCK:
        data = load_accounts()
        acct = data["accounts"].setdefault(name, {"added": now()})
        acct.update(fields)
        if not data.get("default"):
            data["default"] = name
        save_accounts(data)


def record_speed(name, kind, seconds):
    """Lưu thời gian Muse xử lý gần đây (trung bình trượt) để ưu tiên tài khoản nhanh."""
    if not seconds:
        return
    key = "speed_img" if kind == "img" else "speed_content"
    with ACCOUNTS_LOCK:
        old = load_accounts()["accounts"].get(name, {}).get(key)
        update_account(name, **{key: round(seconds if not old else old * 0.6 + seconds * 0.4, 1)})


def now():
    return datetime.now().isoformat(timespec="seconds")


class ProfileLock:
    """Mỗi profile chỉ một tiến trình dùng tại một thời điểm."""

    def __init__(self, name):
        self.path = PROFILES / name / ".muse.lock"
        self.fh = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self.fh = fh
        return True

    def release(self):
        if self.fh:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            self.fh.close()
            self.fh = None


QUOTA_HOURS = float(os.environ.get("MUSE_QUOTA_HOURS") or 6)
QUOTA_RE = re.compile(
    r"(reached|hit|exceeded|out of)\b.{0,60}\b(limit|quota|credits?|messages|generations)"
    r"|(limit|quota)\b.{0,30}\b(reached|exceeded)|usage limit|rate limit|too many requests|no (more )?credits"
    r"|hết (lượt|quota|hạn mức|tín dụng|credit)|đã (đạt|dùng hết|vượt).{0,40}(giới hạn|hạn mức|lượt)|quá giới hạn", re.I | re.S)


def quota_hit(text):
    """Câu trả lời ngắn có nội dung báo hết hạn mức?"""
    return bool(text) and len(text) < 1500 and bool(QUOTA_RE.search(text))


def quota_active(acct):
    return (acct.get("quota_until") or "") > now()


def candidates(requested, exclude=()):
    """Danh sách tài khoản có thể dùng, theo thứ tự ưu tiên: mặc định trước, rồi tài khoản lâu chưa dùng nhất.
    Bỏ qua tài khoản đang hết quota, chưa đăng nhập hoặc đã thử trong lần gọi này."""
    data = load_accounts()
    accounts = data["accounts"]
    if not accounts:
        raise MuseError("no_account", "Chưa có tài khoản nào. Mở MuseConnect để thêm và đăng nhập.")
    if requested and requested != "auto":
        if requested not in accounts:
            raise MuseError("unknown_account", f"Không có tài khoản '{requested}'.", available=sorted(accounts))
        if requested in exclude:
            raise MuseError("no_usable_account", f"Tài khoản '{requested}' không dùng được.")
        return [requested]
    order = sorted(accounts, key=lambda n: (n != data.get("default"), accounts[n].get("last_used") or ""))
    order = [n for n in order if n not in exclude and accounts[n].get("logged_in") is not False and not quota_active(accounts[n])]
    if not order:
        waiting = {n: a["quota_until"] for n, a in accounts.items() if quota_active(a)}
        if waiting:
            raise MuseError("quota_all", "Mọi tài khoản đều đã hết quota.", quota_until=waiting)
        raise MuseError("no_usable_account", "Không còn tài khoản nào dùng được (chưa đăng nhập?). Mở MuseConnect để đăng nhập.")
    return order


def pick_account(requested, exclude=()):
    """Trả về (tên, lock) của tài khoản đầu tiên đang rảnh."""
    order = candidates(requested, exclude)
    for name in order:
        lock = ProfileLock(name)
        if lock.acquire():
            return name, lock
    raise MuseError("account_busy", "Tài khoản đang được một tiến trình khác dùng.", accounts=order)


# ───────────────────────── Trình duyệt ─────────────────────────

PAGE_JS = r"""
(args) => {
  const big = (el) => { const r = el.getBoundingClientRect(); return r.width > 50 && r.height > 10 }
  const findInput = () => {
    const sels = ['div[contenteditable="true"][role="textbox"]', 'div[contenteditable="true"][data-lexical-editor="true"]',
      'textarea[placeholder]', 'textarea', 'div[contenteditable="true"]']
    for (const s of sels) for (const el of document.querySelectorAll(s)) {
      if (el.closest('[role="dialog"], [class*="modal" i]')) continue
      if (big(el)) return el
    }
    return null
  }
  const composerOf = (inp) => {
    let c = inp
    while (c && c.parentElement && c.parentElement !== document.body) {
      if (c.parentElement.getBoundingClientRect().height > window.innerHeight * 0.45) break
      c = c.parentElement
    }
    return c || inp
  }
  const input = findInput()
  const composer = input ? composerOf(input) : null
  const outside = (el) => !(composer && composer.contains(el)) && !el.closest('header, nav, aside, [role="navigation"]')

  if (args.op === 'mark') {
    document.querySelectorAll('[data-muse-input]').forEach((e) => e.removeAttribute('data-muse-input'))
    if (!input) return null
    input.setAttribute('data-muse-input', '1')
    return input.tagName
  }
  if (args.op === 'send') {
    if (!composer) return false
    const bad = /attach|đính kèm|voice|thoại|plus|add|thêm|model|space|upload|tải/i
    const named = composer.querySelector('button[aria-label*="Send" i], button[aria-label*="Gửi" i], button[data-testid*="send" i], button[type="submit"]')
    const list = named ? [named] : Array.from(composer.querySelectorAll('button, div[role="button"]'))
      .filter((b) => !b.disabled && b.getAttribute('aria-disabled') !== 'true' && b.querySelector('svg') && !bad.test(b.getAttribute('aria-label') || ''))
      .sort((a, b) => b.getBoundingClientRect().right - a.getBoundingClientRect().right)
    if (!list.length) return false
    list[0].click()
    return true
  }
  if (args.op === 'newchat') {
    const re = /^(new (side )?chat|cuộc trò chuyện mới|trò chuyện mới|đoạn chat mới)$/i
    const b = Array.from(document.querySelectorAll('button, a, [role="button"]')).find((x) =>
      re.test((x.getAttribute('aria-label') || x.getAttribute('title') || x.innerText || '').trim()))
    if (b) b.click()
    return !!b
  }
  if (args.op === 'inspect') {
    const pick = (b) => ({ tag: b.tagName, aria: b.getAttribute('aria-label'), title: b.getAttribute('title'),
      testid: b.getAttribute('data-testid'), text: (b.innerText || '').trim().slice(0, 60) })
    return { url: location.href, title: document.title,
      inputs: Array.from(document.querySelectorAll('textarea, input, [contenteditable="true"]')).map((i) => ({ tag: i.tagName, placeholder: i.getAttribute('placeholder'), role: i.getAttribute('role') })),
      buttons: Array.from(document.querySelectorAll('button, [role="button"]')).map(pick).filter((b) => b.aria || b.title || b.text).slice(0, 60),
      body: document.body.innerText.slice(0, 600) }
  }

  // op === 'state'
  const loginRe = /^(log in|login|sign in|sign up|đăng nhập|đăng ký|continue with .+|tiếp tục với .+)$/i
  const loginPrompt = Array.from(document.querySelectorAll('button, a, [role="button"]')).some((b) => big(b) && loginRe.test((b.innerText || '').trim()))

  let generating = false
  if (composer) for (const b of composer.querySelectorAll('button, div[role="button"]')) {
    const l = (b.getAttribute('aria-label') || b.innerText || '').toLowerCase()
    if (l.includes('stop') || l.includes('dừng')) { generating = true; break }
  }

  const snippet = (args.snippet || '').trim().slice(0, 35)
  const shot = (img) => ({ src: img.currentSrc || img.src || '', alt: img.alt || '', w: img.naturalWidth || 0, h: img.naturalHeight || 0, done: img.complete })
  const real = (i) => i.src && i.w >= 200 && i.h >= 200

  // muse.ai: mỗi tin nhắn là một [data-message-item] có data-message-role = user | assistant.
  // Câu trả lời = mọi tin nhắn của Muse nằm sau tin nhắn cuối cùng của mình.
  const items = Array.from(document.querySelectorAll('[data-message-item]'))
  if (items.length) {
    let lastUser = -1
    items.forEach((el, i) => { if (el.getAttribute('data-message-role') === 'user') lastUser = i })
    const replies = items.slice(lastUser + 1)
    if (replies.some((el) => el.querySelector('[data-hatch-markdown-streaming="true"]'))) generating = true
    return { url: location.href, hasInput: !!input, loginPrompt, generating, mode: 'items',
      turn: lastUser >= 0 ? (items[lastUser].getAttribute('data-message-id') || String(lastUser)) : '',
      text: replies.map((el) => (el.innerText || '').trim()).filter(Boolean).join('\n\n'), count: replies.length,
      images: replies.flatMap((el) => Array.from(el.querySelectorAll('img'))).map(shot).filter(real) }
  }

  // Giao diện khác: dò theo các mẫu bong bóng chat phổ biến.
  const sels = ['[data-testid="message-row-assistant"]', '[data-testid="bot-response"]', '[data-testid*="assistant" i]',
    '[data-testid*="bot-message" i]', 'div[role="region"]', 'article', '[data-testid*="message" i]', 'div[class*="message" i]']
  let cands = []
  for (const s of sels) {
    const found = Array.from(document.querySelectorAll(s)).filter((el) => outside(el) && !el.querySelector('textarea, div[contenteditable="true"]'))
    if (found.length) { cands = found; break }
  }
  cands = cands.filter((el) => {
    const t = (el.innerText || '').trim()
    if (!t || (snippet && t.includes(snippet))) return false
    const id = ((el.getAttribute('data-testid') || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('class') || '')).toLowerCase()
    return !/(^|[\s_-])user($|[\s_-])/.test(id)
  })
  let text = ''
  if (cands.length) text = (cands[cands.length - 1].innerText || '').trim()
  else {
    const main = document.querySelector('main, [role="main"]') || document.body
    text = Array.from(main.querySelectorAll('p, pre')).filter((el) => outside(el) && !(snippet && (el.textContent || '').includes(snippet)))
      .map((el) => (el.innerText || '').trim()).filter(Boolean).join('\n\n')
  }
  let anchor = null
  if (snippet) {
    const key = snippet.slice(0, 25)
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    for (let n = walker.nextNode(); n; n = walker.nextNode()) if (n.nodeValue.includes(key)) anchor = n
  }
  const after = (el) => !anchor || !!(anchor.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)
  const images = Array.from(document.querySelectorAll('img')).filter((i) => outside(i) && after(i)).map(shot).filter(real)
  return { url: location.href, hasInput: !!input, loginPrompt, generating, mode: 'generic', turn: '', text, count: cands.length, images }
}
"""


def chrome_installed():
    roots = [os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")]
    return any(r and Path(r, "Google/Chrome/Application/chrome.exe").exists() for r in roots)


class Session:
    """Một phiên trình duyệt gắn với profile của một tài khoản."""

    def __init__(self, name, headless=True, cdp=None, args=()):
        """cdp: nối vào Chrome của tài khoản đang chạy sẵn (chế độ nhanh nhiều tab) và mở một tab riêng."""
        from playwright.sync_api import sync_playwright
        self.name = name
        self.timing = {}
        self.warm = False
        self.cdp = cdp
        if cdp:
            self.pw = sync_playwright().start()
            try:
                self.ctx = self.pw.chromium.connect_over_cdp(cdp, timeout=30000).contexts[0]
                self.page = self.ctx.new_page()
                self.page.set_viewport_size({"width": 1440, "height": 900})
            except Exception:
                self.pw.stop()
                raise
            return
        profile = PROFILES / name
        profile.mkdir(parents=True, exist_ok=True)
        if getattr(sys, "frozen", False) and os.name == "nt":  # exe: dùng Chromium đã cài của Playwright nếu không có Chrome
            os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"))
        self.pw = sync_playwright().start()
        kwargs = dict(user_data_dir=str(profile), headless=headless,
                      viewport={"width": 1440, "height": 900}, accept_downloads=True, args=list(args))
        channel = os.environ.get("MUSE_BROWSER", "chrome" if chrome_installed() else "")
        if channel and channel != "chromium":
            kwargs["channel"] = channel
        try:
            self.ctx = self.pw.chromium.launch_persistent_context(**kwargs)
        except Exception:
            self.pw.stop()
            raise
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.warm = False  # True khi trang muse.ai đã mở sẵn và dùng lại được

    def close(self):
        # Tab nối qua CDP: chỉ đóng tab của mình, không đóng Chrome dùng chung.
        first = (lambda: self.page.close()) if self.cdp else (lambda: self.ctx.close())
        for fn in (first, lambda: self.pw.stop()):
            try:
                fn()
            except Exception:
                pass

    def js(self, op, **kw):
        return self.page.evaluate(PAGE_JS, {"op": op, **kw})

    def open(self, url=None, wait=20):
        for attempt in (1, 2):  # muse.ai thỉnh thoảng tải chậm khi nhiều tab mở cùng lúc: thử lại một lần
            try:
                self.page.goto(url or BASE_URL, wait_until="domcontentloaded", timeout=45000)
                break
            except Exception:
                if attempt == 2:
                    raise
                self.page.wait_for_timeout(1500)
        end = time.time() + wait
        st = {}
        while time.time() < end:
            st = self.js("state")
            if st["hasInput"] or st["loginPrompt"]:
                self.page.wait_for_timeout(800)
                return self.js("state")
            self.page.wait_for_timeout(500)
        return st

    def logged_in(self, st=None):
        st = st or self.js("state")
        return bool(st.get("hasInput") and not st.get("loginPrompt"))

    def attach(self, files):
        files = [str(f) for f in files]
        inp = self.page.locator('input[type="file"]')
        try:
            if inp.count():
                inp.first.set_input_files(files)
            else:
                with self.page.expect_file_chooser(timeout=8000) as fc:
                    self.page.locator('button[aria-label*="Attach" i], button[aria-label*="đính kèm" i], '
                                      'button[aria-label*="upload" i], button[aria-label*="tải" i]').first.click()
                fc.value.set_files(files)
        except Exception as e:
            raise MuseError("attach_failed", f"Không đính kèm được tệp: {str(e)[:300]}")
        self.page.wait_for_timeout(2000 + 1500 * len(files))

    def send(self, prompt, attach=()):
        tag = self.js("mark")
        if not tag:
            raise MuseError("no_input", "Không tìm thấy ô nhập chat trên muse.ai.")
        if attach:
            self.attach(attach)
        box = self.page.locator('[data-muse-input="1"]').first
        box.click()
        if tag in ("TEXTAREA", "INPUT"):
            box.fill(prompt)
        else:
            self.page.keyboard.press("Control+A")
            self.page.keyboard.press("Delete")
            self.page.keyboard.insert_text(prompt)
        self.page.wait_for_timeout(300)
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(1200)
        left = lambda: (box.input_value() if tag in ("TEXTAREA", "INPUT") else box.inner_text()).strip()
        tries = 0
        while left():  # chưa gửi được: thường do tệp đính kèm còn đang tải lên
            tries += 1
            if tries > (12 if attach else 1):
                raise MuseError("send_failed", "Đã nhập prompt nhưng không gửi được.")
            if not self.js("send"):
                self.page.keyboard.press("Enter")
            self.page.wait_for_timeout(2000)

    def wait_reply(self, prompt, base, timeout, want, quiet=2.5, fast=False, echo=()):
        """Chờ Muse trả lời xong. want(state, new_images) -> True khi đã đủ dữ liệu.
        fast: đủ dữ liệu là dừng ngay (JSON đã đóng ngoặc thì không cần chờ thêm).
        echo: tỉ lệ rộng/cao của ảnh mình vừa đính kèm, để không nhầm chúng là ảnh kết quả."""
        base_text = base.get("text", "")
        base_imgs = {i["src"] for i in base.get("images", [])}
        if base.get("mode") == "items":  # câu trả lời được tách riêng theo lượt, không cần so với nội dung cũ
            base_text, base_imgs = "", set()
        last_sig, stable_since, st, new_imgs = None, time.time(), base, []
        sent = time.time()
        img_sig, img_since = None, sent
        self.timing.update(first_text=None, first_image=None)
        end = sent + timeout
        while time.time() < end:
            self.page.wait_for_timeout(300)
            try:
                st = self.js("state", snippet=prompt)
            except Exception:
                continue  # trang đang chuyển hướng (vd. sang /thread/...)
            if echo and time.time() - sent < 15:
                base_imgs |= {i["src"] for i in st["images"] if i["h"] and any(abs(i["w"] / i["h"] - r) < 0.02 for r in echo)}
            new_imgs = [i for i in st["images"] if i["src"] not in base_imgs and i["done"]]
            if self.timing["first_text"] is None and st["text"] and st["text"] != base_text and st.get("turn") != base.get("turn"):
                self.timing["first_text"] = round(time.time() - sent, 1)
            if new_imgs and self.timing["first_image"] is None:
                self.timing["first_image"] = round(time.time() - sent, 1)
            cur_img = tuple((i["src"], i["w"]) for i in new_imgs)
            if cur_img != img_sig:
                img_sig, img_since = cur_img, time.time()
            # Ảnh: đủ ảnh, đủ nét và đứng yên 2 giây là xong, không chờ Muse viết nốt lời kèm theo.
            if fast == "image" and new_imgs and want(st, new_imgs) and min(i["w"] for i in new_imgs) >= 512                     and time.time() - img_since >= 2:
                break
            sig = (st["text"], tuple(i["src"] for i in new_imgs))
            if sig != last_sig:
                last_sig, stable_since = sig, time.time()
                continue
            if st.get("mode") == "items" and st.get("turn") == base.get("turn"):
                continue  # tin nhắn của mình chưa hiện lên
            started = (st["text"] and st["text"] != base_text) or new_imgs
            idle = time.time() - stable_since
            if not started:
                continue
            ready = want(st, new_imgs)
            if fast is True and ready and idle >= 0.6:
                break
            if not st["generating"] and idle >= quiet and (ready or quota_hit(st["text"]) or idle >= 20):
                break
            if idle >= 45:  # nút Dừng kẹt: coi như xong
                break
        else:
            if not ((st.get("text") and st["text"] != base_text) or new_imgs):
                raise MuseError("timeout", f"Hết {timeout}s mà Muse chưa trả lời.")
        if st.get("text") == base_text or (st.get("mode") == "items" and st.get("turn") == base.get("turn")):
            st = dict(st, text="")
        return st, new_imgs

    def fetch_image(self, src):
        if src.startswith("data:"):
            return base64.b64decode(src.split(",", 1)[1])
        if not src.startswith("blob:"):
            try:
                r = self.ctx.request.get(src, timeout=60000)
                if r.ok:
                    return r.body()
            except Exception:
                pass
        b64 = self.page.evaluate(
            """async (u) => { const r = await fetch(u, {credentials: 'include'}); const b = new Uint8Array(await r.arrayBuffer());
               let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768)); return btoa(s) }""", src)
        return base64.b64decode(b64)


# ───────────────────────── Tiện ích nội dung ─────────────────────────

def slugify(text):
    text = text.replace("đ", "d").replace("Đ", "d")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[-\s]+", "-", re.sub(r"[^a-zA-Z0-9\s-]", "", text).strip().lower())[:80] or "muse"


def extract_json(text):
    """Lấy đối tượng JSON bài viết từ câu trả lời (ưu tiên trong khối ```)."""
    chunks = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S) + [text]
    dec = json.JSONDecoder()
    for chunk in chunks:
        pos = chunk.find("{")
        while pos != -1:
            try:
                obj, _ = dec.raw_decode(chunk[pos:])
                if isinstance(obj, dict) and ("content_html" in obj or "title" in obj):
                    return obj
            except ValueError:
                pass
            pos = chunk.find("{", pos + 1)
    return None


def save_webp(raw, path, max_width):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(raw)) as img:
        w, h = img.size
        if max_width and w > max_width:
            img = img.resize((max_width, round(h * max_width / w)), Image.Resampling.LANCZOS)
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
        img.save(path, format="WEBP", quality=95, method=6)
        return img.size


CONTENT_PROMPT = """Bạn là biên tập viên nội dung SEO tiếng Việt cho website WordPress.
Hãy viết bài theo yêu cầu bên dưới và trả về DUY NHẤT một khối mã ```json chứa một đối tượng JSON hợp lệ, không thêm lời dẫn hay giải thích nào bên ngoài khối mã. Không tạo Space/Canvas/tài liệu đính kèm.
Trả lời ngay trong một tin nhắn: không lập kế hoạch, không hỏi lại, không tra cứu web trừ khi yêu cầu ghi rõ.

Quy tắc cho `content_html`:
- Chỉ dùng thẻ: h2, h3, p, ul, ol, li, blockquote, table, thead, tbody, tr, th, td, strong, em, a (href).
- Không dùng div, span, figure, section; không thuộc tính class/style/id; không mục lục; không thẻ h1.
- Văn phong tự nhiên, cụ thể, không sáo rỗng, không đánh số kiểu "1.1." trong tiêu đề.
__IMG_RULE__

Cấu trúc JSON:
{
  "title": "Tiêu đề chuẩn SEO",
  "slug": "tieu-de-chuan-seo",
  "excerpt": "Tóm tắt 150-160 ký tự",
  "seo_title": "Tiêu đề SEO tối đa 60 ký tự",
  "seo_description": "Mô tả meta tối đa 160 ký tự",
  "focus_keyword": "từ khoá chính",
  "tags": ["tag 1", "tag 2"],
  "featured_image": {"prompt": "English prompt for a photorealistic 16:9 hero image", "alt": "Mô tả ảnh tiếng Việt", "filename": "ten-file-anh-dai-dien"},
  "inline_images": [__IMG_EXAMPLE__],
  "content_html": "<h2>...</h2><p>...</p>"
}

YÊU CẦU BÀI VIẾT:
__TOPIC__"""


def build_content_prompt(topic, n_images):
    if n_images > 0:
        rule = (f'- Chèn đúng {n_images} ảnh minh hoạ bằng thẻ <p><img src="{{{{IMG_n}}}}" alt="..."/></p> '
                f"(IMG_1 đến IMG_{n_images}), mỗi ảnh có một mục tương ứng trong `inline_images`.")
        example = '{"id": "IMG_1", "prompt": "English image prompt", "alt": "Mô tả ảnh tiếng Việt", "filename": "ten-file-anh-1"}'
    else:
        rule, example = "- Không chèn thẻ img vào bài; `inline_images` để mảng rỗng.", ""
    return CONTENT_PROMPT.replace("__IMG_RULE__", rule).replace("__IMG_EXAMPLE__", example).replace("__TOPIC__", topic.strip())


# ───────────────────────── Tác vụ ─────────────────────────

def start_chat(sess, thread):
    """Mỗi việc mới mở một side chat riêng (muse.ai/thread/new) để Muse không lẫn ngữ cảnh giữa các sản phẩm.
    thread = URL side chat cũ (meta.thread_url) thì quay lại đúng chat đó để sửa tiếp."""
    if thread and thread.rstrip("/") == BASE_URL.rstrip("/"):
        thread = BASE_URL  # URL cũ (chat chính): vẫn mở được, nhưng không còn tách riêng
    st = sess.open(thread or BASE_URL + "thread/new")
    if not thread and not sess.logged_in(st) and not st.get("loginPrompt"):
        st = sess.open(BASE_URL)  # phòng khi muse.ai bỏ đường dẫn thread/new
    sess.warm = True
    if not sess.logged_in(st):
        sess.warm = False
        update_account(sess.name, logged_in=False)
        raise MuseError("not_logged_in", f"Tài khoản '{sess.name}' chưa đăng nhập muse.ai. Mở MuseConnect để đăng nhập lại.")
    return st


def thread_url(sess, st):
    try:
        url = sess.page.url
    except Exception:
        url = st.get("url")
    return url if url and "/thread/new" not in url else st.get("url")


def image_ratios(files):
    from PIL import Image
    out = []
    for f in files:
        try:
            with Image.open(f) as im:
                out.append(im.width / im.height)
        except Exception:
            pass
    return out


def render_images(sess, prompt, stem, out_dir, args, limit=None, attach=()):
    """Gửi prompt tạo ảnh (kèm ảnh gốc nếu có), tải ảnh mới về và lưu WebP."""
    base = sess.js("state")
    t = time.time()
    sess.send(prompt, attach)
    sess.timing["send"] = round(time.time() - t, 1)
    t = time.time()
    need = max(1, limit or args.n)
    st, new = sess.wait_reply(prompt, base, args.timeout, lambda s, imgs: len(imgs) >= need,
                              fast="image", echo=image_ratios(attach))
    # Nếu ảnh trong luồng live là bản xem trước độ phân giải thấp (<800px, vd 498px), mở lại thread để lấy bản gốc 1600px
    if new and min(i.get("w", 0) for i in new[:need]) < 800:
        turl = thread_url(sess, st)
        if turl and "/thread/" in turl and "/thread/new" not in turl:
            log(f"Ảnh preview {new[0].get('w')}x{new[0].get('h')}, mở lại thread lấy bản gốc HD...")
            st2 = sess.open(turl)
            for _ in range(20):
                hi = [i for i in st2.get("images", []) if st2.get("mode") == "items" and i.get("done") and i.get("w", 0) >= 800]
                if len(hi) >= need:
                    new = hi[-need:]
                    st = st2
                    break
                sess.page.wait_for_timeout(400)
                st2 = sess.js("state")
    sess.timing["muse"] = round(time.time() - t, 1)
    t = time.time()
    items = []
    for idx, im in enumerate(new[:limit] if limit else new, start=1):
        name = f"{stem}-{idx}" if (limit or 0) != 1 and len(new) > 1 else stem
        path = out_dir / "images" / f"{name}.webp"
        try:
            w, h = save_webp(sess.fetch_image(im["src"]), path, args.max_width)
        except Exception as e:
            log(f"Không tải được ảnh {im['src'][:80]}: {e}")
            continue
        items.append({"file": str(path), "filename": path.name, "width": w, "height": h,
                      "alt": im["alt"], "source_url": im["src"] if im["src"].startswith("http") else None})
        log(f"Đã lưu ảnh {path}")
    sess.timing["fetch"] = round(time.time() - t, 1)
    return items, st


def task_img(sess, text, args, out_dir):
    start_chat(sess, args.thread)
    prompt = text if args.raw else f"Tạo {args.n if args.n > 1 else ''} ảnh theo mô tả sau (chỉ tạo ảnh, không cần giải thích): {text}".replace("  ", " ")
    stem = slugify(args.name or text)[:60]
    images, st = render_images(sess, prompt, stem, out_dir, args, attach=args.attach)
    if not images:
        if quota_hit(st.get("text", "")):
            raise MuseError("quota", "Tài khoản đã hết quota tạo ảnh.", raw_text=st["text"][:500])
        raise MuseError("no_image", "Muse không trả về ảnh nào.", raw_text=st.get("text", "")[:2000])
    return {"type": "image", "prompt": text, "attached": [str(f) for f in args.attach], "images": images, "note": st.get("text", "")[:1000], "thread_url": thread_url(sess, st)}


def _json_repair(t):
    t = re.sub(r"//[^\n\"]*$", "", t, flags=re.M)          # chú thích kiểu //
    t = re.sub(r",\s*([}\]])", r"\1", t)                     # dấu phẩy thừa
    t = t.replace("“", '"').replace("”", '"')
    return t


def extract_any_json(text):
    """Lấy khối JSON trả lời: thử mọi vị trí '{' (kèm sửa lỗi cú pháp nhỏ) và chọn đối tượng LỚN NHẤT,
    để không lấy nhầm một khối con khi khối ngoài hơi sai cú pháp."""
    chunks = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S) + [text]
    dec = json.JSONDecoder()
    best, best_len = None, -1
    for chunk in chunks:
        for variant in (chunk, _json_repair(chunk)):
            pos = variant.find("{")
            while pos != -1:
                try:
                    obj, end = dec.raw_decode(variant[pos:])
                    if isinstance(obj, dict) and end > best_len:
                        best, best_len = obj, end
                except ValueError:
                    pass
                pos = variant.find("{", pos + 1)
        if best is not None:
            return best  # khối ```json``` đầu tiên có JSON hợp lệ là câu trả lời
    return best


def outer_json_complete(text):
    """Khối JSON NGOÀI CÙNG (từ dấu '{' đầu tiên) đã đóng trọn chưa. Dùng để biết Muse gõ xong: trong lúc gõ dở,
    khối con đầu tiên có thể đã đóng ngoặc nên không được dựa vào việc "tìm thấy một JSON bất kỳ"."""
    dec = json.JSONDecoder()
    for variant in (text, _json_repair(text)):
        pos = variant.find("{")
        if pos == -1:
            return False
        try:
            obj, _ = dec.raw_decode(variant[pos:])
            if isinstance(obj, dict):
                return True
        except ValueError:
            pass
    return False


def task_json(sess, text, args, out_dir):
    """Gửi tin nhắn (có thể kèm tệp) và chờ Muse trả một khối JSON bất kỳ. Dùng cho MuseConnect V2."""
    start_chat(sess, args.thread)
    base = sess.js("state")
    t = time.time()
    sess.send(text, args.attach)
    sess.timing["send"] = round(time.time() - t, 1)
    t = time.time()
    st, _ = sess.wait_reply(text, base, args.timeout, lambda s, imgs: outer_json_complete(s["text"]), fast=True)
    sess.timing["muse"] = round(time.time() - t, 1)
    data = extract_any_json(st["text"])
    if data is None:
        if quota_hit(st["text"]):
            raise MuseError("quota", "Tài khoản đã hết quota.", raw_text=st["text"][:500])
        raise MuseError("no_json", "Muse trả lời nhưng không có JSON.", raw_text=st["text"][:3000], thread_url=thread_url(sess, st))
    return {"type": "json", "data": data, "slug": args.name or "json", "thread_url": thread_url(sess, st)}


def task_content(sess, text, args, out_dir):
    start_chat(sess, args.thread)
    prompt = text if args.raw else build_content_prompt(text, args.images)
    base = sess.js("state")
    t = time.time()
    sess.send(prompt, args.attach)
    sess.timing["send"] = round(time.time() - t, 1)
    t = time.time()
    st, _ = sess.wait_reply(prompt, base, args.timeout, lambda s, imgs: extract_json(s["text"]) is not None, fast=True)
    sess.timing["muse"] = round(time.time() - t, 1)
    article = extract_json(st["text"])
    if not article:
        if quota_hit(st["text"]):
            raise MuseError("quota", "Tài khoản đã hết quota.", raw_text=st["text"][:500])
        raise MuseError("no_json", "Muse trả lời nhưng không có JSON hợp lệ.", raw_text=st["text"], thread_url=st.get("url"))
    article.setdefault("slug", slugify(article.get("title", text)))
    article.setdefault("inline_images", [])
    result = {"type": "content", "topic": text, **article, "images": [], "thread_url": thread_url(sess, st)}
    if args.images > 0 or args.featured:
        slots = [("featured", article.get("featured_image"))] if article.get("featured_image") else []
        slots += [(i.get("id") or f"IMG_{n}", i) for n, i in enumerate(article["inline_images"][: args.images], start=1)]
        for slot_id, slot in slots:
            if not slot or not slot.get("prompt"):
                continue
            stem = slugify(slot.get("filename") or f"{article['slug']}-{slot_id}")
            try:
                got, ist = render_images(sess, f"Tạo 1 ảnh (chỉ tạo ảnh, không giải thích): {slot['prompt']}", stem, out_dir, args, limit=1)
                if not got and quota_hit(ist.get("text", "")):
                    result["images_pending"] = "quota"  # bài đã xong; ảnh còn thiếu tạo sau bằng lệnh img
                    slot["error"] = "Hết quota tạo ảnh"
                    break
            except MuseError as e:
                log(f"Ảnh {slot_id} lỗi: {e}")
                got = []
            if got:
                slot["local_webp"] = got[0]["file"]
                result["images"].append({"id": slot_id, "alt": slot.get("alt", ""), **got[0]})
            else:
                slot["error"] = "Không tạo được ảnh"
    return result


IMG_HINT = re.compile(r"(tạo|vẽ|render|làm|thiết kế|dựng|generate|create|draw|make)\b.{0,40}?\b(ảnh|hình|tấm|image|photo|picture|banner|poster|logo|thumbnail)", re.I | re.S)
CMD_RE = re.compile(r"^\s*@?muse[-_ ]?(img|image|anh|ảnh|content|bai|bài|write|viet|viết)\b[:\s]*(.*)$", re.I | re.S)


def route(text):
    """'@muse-img ...' / '@muse-content ...' / câu tự nhiên -> (loại, nội dung)."""
    m = CMD_RE.match(text)
    if m:
        kind = "img" if m.group(1).lower() in ("img", "image", "anh", "ảnh") else "content"
        return kind, m.group(2).strip()
    text = re.sub(r"^\s*@?muse\b(\s+ơi)?[,:\s]*", "", text, flags=re.I).strip()
    return ("img" if IMG_HINT.search(text[:200]) else "content"), text


def run_once(kind, text, args, out_dir, sess):
    try:
        t = time.time()
        sess.timing = {}
        res = {"img": task_img, "json": task_json}.get(kind, task_content)(sess, text, args, out_dir)
        res["timing"] = dict(sess.timing, total=round(time.time() - t, 1))
        return res
    except MuseError as e:
        if e.code not in ("quota", "not_logged_in"):
            try:
                shot = out_dir / "debug" / f"error-{int(time.time())}.png"
                shot.parent.mkdir(parents=True, exist_ok=True)
                sess.page.screenshot(path=str(shot))
                e.extra["screenshot"] = str(shot)
            except Exception:
                pass
        raise


def local_take(requested, exclude, args):
    """Chạy độc lập: mở trình duyệt cho lần gọi này rồi đóng."""
    name, lock = pick_account(requested, exclude)

    def run(fn):
        sess = Session(name, headless=not args.show)
        try:
            return fn(sess)
        finally:
            sess.close()

    return name, run, lock.release


def run_task(kind, text, args, take=local_take):
    t0 = time.time()
    if not text.strip():
        raise MuseError("empty", "Thiếu nội dung yêu cầu.")
    out_dir = Path(args.out).resolve()
    args.attach = [Path(f).resolve() for f in (args.attach or [])]
    missing = [str(f) for f in args.attach if not f.is_file()]
    if missing:
        raise MuseError("bad_attach", "Không thấy tệp đính kèm.", missing=missing)
    tried, switched = [], []
    args._kind = kind
    while True:
        name, run, release = take(args.account, tried, args)
        tried.append(name)
        log(f"Tài khoản: {name} | tác vụ: {kind}")
        try:
            result = run(lambda sess: run_once(kind, text, args, out_dir, sess))
            update_account(name, logged_in=True, last_used=now(), quota_until=None)
            record_speed(name, kind, (result.get("timing") or {}).get("muse"))
            break
        except MuseError as e:
            if e.code == "quota":
                until = datetime.fromtimestamp(time.time() + QUOTA_HOURS * 3600).isoformat(timespec="seconds")
                update_account(name, quota_until=until, last_used=now())
            if e.code not in ("quota", "not_logged_in", "account_busy") or args.account != "auto":
                raise
            switched.append({"account": name, "reason": e.code})
            log(f"'{name}': {e} -> đổi sang tài khoản khác")
        finally:
            release()
    stem = slugify(result.get("slug") or args.name or text)[:60]
    json_path = out_dir / f"{'img-' if kind == 'img' else ''}{stem}.json"
    meta = {"ok": True, "type": result.pop("type"), "account": name, "switched_from": switched, "created": now(),
            "seconds": round(time.time() - t0, 1), "thread_url": result.pop("thread_url", None), "json_path": str(json_path),
            "timing": result.pop("timing", None)}
    result = {"meta": meta, **result}
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def emit(result):
    """In JSON kết quả ra stdout. Bị chương trình khác đọc qua pipe (subprocess, PowerShell) thì in dạng ASCII (mã thoát kiểu backslash-u):
    trên Windows chúng thường giải mã theo cp1252/cp437 làm hỏng tiếng Việt. Tệp meta.json_path luôn là UTF-8."""
    try:
        tty = sys.stdout.isatty()
    except Exception:
        tty = False
    print(json.dumps(result, ensure_ascii=not tty, indent=2))


def error_result(e):
    if isinstance(e, MuseError):
        return {"meta": {"ok": False, "error_code": e.code, "error": str(e), **e.extra}}
    return {"meta": {"ok": False, "error_code": "exception", "error": f"{type(e).__name__}: {e}"[:1500]}}


# ───────────────────────── Chế độ nhanh: giữ sẵn trình duyệt ─────────────────────────

TASK_DEFAULTS = dict(account="auto", out=None, images=0, featured=False, n=1, name=None, max_width=1000,
                     attach=[], thread=None, raw=False, timeout=300, show=False)
IDLE_CLOSE = float(os.environ.get("MUSE_IDLE_MINUTES") or 30) * 60


CONFIG_FILE = HOME / "config.json"
MAX_SLOTS = 32


def load_config():
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def get_slots():
    """Số luồng (tab muse.ai) chạy song song trên mỗi tài khoản: chỉnh trong cửa sổ MuseConnect, đọc lại mỗi lần gọi."""
    try:
        n = int(load_config().get("slots") or os.environ.get("MUSE_SLOTS") or 16)
    except (TypeError, ValueError):
        n = 16
    return max(1, min(MAX_SLOTS, n))


def set_slots(n):
    cfg = load_config()
    cfg["slots"] = max(1, min(MAX_SLOTS, int(n)))
    HOME.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg["slots"]


def free_port():
    import socket
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        return sk.getsockname()[1]


class Pool:
    """Mỗi tài khoản một Chrome chạy nền; tối đa SLOTS luồng, mỗi luồng điều khiển một tab muse.ai riêng
    (nối vào Chrome qua CDP, vì Playwright chỉ chạy trên luồng tạo ra nó). Tab mở khi cần, đóng khi rảnh lâu."""

    def __init__(self, name):
        self.name_ = name
        self.busy = self.threads = self.gen = 0
        self.q, self.guard = queue.Queue(), threading.RLock()
        self.cdp, self.stop_ev, self.lock = None, None, ProfileLock(name)

    def endpoint(self):
        with self.guard:
            if self.cdp:
                return self.cdp
            if not self.lock.acquire():
                raise MuseError("account_busy", f"Tài khoản '{self.name_}' đang được một tiến trình khác dùng.")
            port, ready, stop, err = free_port(), threading.Event(), threading.Event(), []

            def owner():  # giữ Chrome của tài khoản sống cho tới khi được bảo dừng
                try:
                    sess = Session(self.name_, headless=True, args=[
                        f"--remote-debugging-port={port}",
                        # nhiều tab chạy cùng lúc: không để Chrome làm chậm tab nền
                        "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
                        "--disable-renderer-backgrounding", "--disable-features=CalculateNativeWinOcclusion"])
                except Exception as e:
                    err.append(e)
                    ready.set()
                    return
                ready.set()
                # Phải liên tục xử lý sự kiện Playwright: kết nối này giữ quyền "cho chạy tiếp" các tab và
                # service worker mới mở. Chỉ ngồi chờ thì chúng bị treo và tab mới không tải được trang.
                while not stop.is_set():
                    try:
                        sess.page.wait_for_timeout(250)
                    except Exception:
                        break
                sess.close()

            threading.Thread(target=owner, daemon=True).start()
            ready.wait(120)
            url = f"http://127.0.0.1:{port}"
            for _ in range(60):
                if err:
                    break
                try:
                    urllib.request.urlopen(url + "/json/version", timeout=1).read()
                    break
                except Exception:
                    time.sleep(0.25)
            if err:
                self.lock.release()
                raise err[0]
            self.cdp, self.stop_ev = url, stop
            return url

    def _shutdown(self):
        with self.guard:
            if self.stop_ev:
                self.stop_ev.set()
                time.sleep(1.5)
                self.lock.release()
            self.cdp = self.stop_ev = None
            self.gen += 1

    def slot(self):
        sess, gen = None, None

        def drop():
            nonlocal sess
            if sess:
                sess.close()
                sess = None

        last = time.time()
        while True:
            try:
                fn, box = self.q.get(timeout=5)
            except queue.Empty:
                with self.guard:
                    over = self.threads > get_slots()  # người dùng vừa giảm số luồng
                    if not over and (self.busy or time.time() - last < IDLE_CLOSE):
                        continue
                    drop()
                    self.threads -= 1
                    if self.threads == 0 and not self.busy:
                        self._shutdown()  # rảnh lâu: đóng Chrome cho nhẹ máy
                    return
            last = time.time()
            try:
                if sess is None or gen != self.gen:
                    drop()
                    sess, gen = Session(self.name_, cdp=self.endpoint()), self.gen
                box.put((True, fn(sess)))
            except MuseError as e:
                if e.code == "account_busy":
                    drop()
                box.put((False, e))
            except Exception as e:  # tab/Chrome hỏng: bỏ tab, lần sau mở lại (Chrome chết thì mở lại Chrome)
                drop()
                with self.guard:
                    if self.cdp:
                        try:
                            urllib.request.urlopen(self.cdp + "/json/version", timeout=2).read()
                        except Exception:
                            self._shutdown()
                box.put((False, e))

    def call(self, fn):
        box = queue.Queue(1)
        with self.guard:
            self.busy += 1
            if self.threads < min(get_slots(), self.busy):
                self.threads += 1
                threading.Thread(target=self.slot, daemon=True).start()
        try:
            self.q.put((fn, box))
            ok, val = box.get()
        finally:
            with self.guard:
                self.busy -= 1
        if ok:
            return val
        raise val

    def release(self):
        """Đóng Chrome của tài khoản (để đăng nhập lại, kiểm tra, xoá). Chờ các việc đang chạy xong trước."""
        end = time.time() + 900
        while self.busy and time.time() < end:
            time.sleep(1)
        self._shutdown()


class Daemon:
    def __init__(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.workers, self.guard = {}, threading.Lock()
        daemon = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, obj, code=200):
                body = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def allowed(self):
                # Chỉ nhận lệnh từ chương trình trên máy này; chặn trang web gọi lén vào localhost.
                host = (self.headers.get("Host") or "").split(":")[0]
                return host in ("127.0.0.1", "localhost") and self.headers.get("X-Muse") == "1"

            def do_GET(self):
                if not self.allowed():
                    return self.reply({"meta": {"ok": False, "error_code": "forbidden"}}, 403)
                self.reply(daemon.status())  # GET / và GET /accounts: tài khoản, đang bận, tốc độ

            def do_POST(self):
                if not self.allowed():
                    return self.reply({"meta": {"ok": False, "error_code": "forbidden", "error": "Thiếu header X-Muse: 1"}}, 403)
                url = urllib.parse.urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
                try:
                    cmd = url.path.strip("/")
                    if cmd == "v2":
                        return self.reply(v2mod().remote_start(json.loads(body or "{}")))
                    if cmd == "v2pool":
                        n = urllib.parse.parse_qs(url.query).get("n", ["1"])[0]
                        return self.reply(v2mod().pool_set_per(n))
                    if cmd == "release":
                        daemon.release(urllib.parse.parse_qs(url.query).get("name", [None])[0])
                        return self.reply({"meta": {"ok": True}})
                    if cmd == "run":
                        req = json.loads(body)
                        kind, text, opts = req["kind"], req["text"], req.get("opts") or {}
                    elif cmd in ("img", "content", "ask"):
                        q = urllib.parse.parse_qs(url.query)
                        opts = {k: v[-1] for k, v in q.items() if k != "attach"}
                        opts["attach"] = q.get("attach", [])
                        for k in ("images", "n", "max_width", "timeout"):
                            if k in opts:
                                opts[k] = int(opts[k])
                        for k in ("featured", "raw"):
                            if k in opts:
                                opts[k] = opts[k].lower() in ("1", "true", "yes")
                        kind, text = route(body) if cmd == "ask" else (cmd, body)
                    else:
                        return self.reply({"meta": {"ok": False, "error_code": "not_found"}}, 404)
                    args = argparse.Namespace(**{**TASK_DEFAULTS, **{k: v for k, v in opts.items() if k in TASK_DEFAULTS}})
                    args.out = args.out or str(HOME / "output")
                    args.show = False
                    result = run_task(kind, text.strip(), args, take=daemon.take)
                except Exception as e:
                    result = error_result(e)
                self.reply(result)

        self.server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def worker(self, name):
        with self.guard:
            if name not in self.workers:
                self.workers[name] = Pool(name)
            return self.workers[name]

    def take(self, requested, exclude, args):
        """auto: chọn tài khoản xong sớm nhất = (số việc đang chờ + 1) x thời gian Muse xử lý gần đây."""
        order = candidates(requested, exclude)
        accts = load_accounts()["accounts"]
        kind_key = "speed_img" if getattr(args, "_kind", "img") == "img" else "speed_content"

        def eta(n):
            busy = self.workers[n].busy if n in self.workers else 0
            return (busy // get_slots() + 1) * (accts.get(n, {}).get(kind_key) or 60)

        name = min(order, key=lambda n: (eta(n), order.index(n)))
        return name, self.worker(name).call, lambda: None

    def status(self):
        data = load_accounts()
        return {"meta": {"ok": True}, "app": "MuseConnect", "pid": os.getpid(), "default": data.get("default"),
                "accounts": [{"name": n, "busy": self.workers[n].busy if n in self.workers else 0,
                              "logged_in": a.get("logged_in"), "quota_until": a.get("quota_until"),
                              "speed_img": a.get("speed_img"), "speed_content": a.get("speed_content"),
                              "last_used": a.get("last_used")} for n, a in data["accounts"].items()],
                "slots": get_slots(), "warm": {n: w.busy for n, w in self.workers.items()}}

    def release(self, name=None):
        """Đóng trình duyệt đang giữ (để đăng nhập lại, kiểm tra, xoá tài khoản)."""
        for n, w in list(self.workers.items()):
            if name in (None, n):
                w.release()

    def prewarm(self):
        def go():
            try:
                name = candidates("auto")[0]

                def warm(sess):
                    ok = sess.logged_in(sess.open())
                    sess.warm = ok
                    return ok

                ok = self.worker(name).call(warm)
                update_account(name, logged_in=ok, last_check=now())
                log(f"Đã mở sẵn muse.ai cho '{name}' (đăng nhập: {ok})")
            except Exception as e:
                log(f"Chưa mở sẵn được: {e}")

        threading.Thread(target=go, daemon=True).start()


def daemon_request(path, payload=None, text=None, timeout=3):
    """Gọi MuseConnect đang chạy thường trực. Trả None nếu không có."""
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    elif text is not None:
        data = text.encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, headers={"X-Muse": "1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def daemon_alive():
    r = daemon_request("/", timeout=0.5)
    return bool(r and r.get("app") == "MuseConnect")


def free_profile(name):
    """Nếu bản chạy thường trực đang giữ trình duyệt của tài khoản này thì bảo nó nhả ra."""
    if daemon_alive():
        daemon_request("/release?name=" + urllib.parse.quote(name), text="", timeout=300)


# ───────────────────────── Lệnh tài khoản ─────────────────────────

def cmd_login(args):
    name = args.name
    if not NAME_RE.match(name):
        raise MuseError("bad_name", "Tên tài khoản chỉ gồm chữ, số, . _ - (tối đa 40 ký tự).")
    free_profile(name)
    lock = ProfileLock(name)
    if not lock.acquire():
        raise MuseError("account_busy", f"Tài khoản '{name}' đang được dùng.")
    update_account(name)
    sess = Session(name, headless=False)
    ok = False
    try:
        sess.page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
        log(f"Hãy đăng nhập muse.ai trong cửa sổ vừa mở (tài khoản '{name}'). Đăng nhập xong thì ĐÓNG cửa sổ để lưu.")
        announced = False
        while True:
            try:
                if not sess.ctx.pages:
                    break
                page = sess.ctx.pages[-1]
                sess.page = page
                if page.url.startswith(BASE_URL):
                    ok = sess.logged_in()
                    if ok and not announced:
                        announced = True
                        log("Đã nhận diện trạng thái đăng nhập. Đóng cửa sổ trình duyệt để hoàn tất.")
                page.wait_for_timeout(1500)
            except Exception:
                if not sess.ctx.pages:
                    break
                try:
                    sess.ctx.pages[0].title()
                except Exception:
                    break
    finally:
        sess.close()
        lock.release()
    if not ok:  # cửa sổ đóng trước khi kịp nhận diện: mở ẩn lại để kiểm tra phiên vừa lưu
        log("Đang kiểm tra lại phiên đăng nhập vừa lưu…")
        try:
            ok = bool(check_account(name))
        except Exception as e:
            log(f"Kiểm tra lại lỗi: {e}")
    update_account(name, logged_in=ok, last_login=now() if ok else None)
    return {"meta": {"ok": ok, "account": name}, "logged_in": ok,
            "message": "Đã lưu phiên đăng nhập." if ok else "Chưa nhận diện được đăng nhập — hãy thử lại hoặc chạy 'accounts --check'."}


def check_account(name):
    free_profile(name)
    lock = ProfileLock(name)
    if not lock.acquire():
        return None
    sess = None
    try:
        sess = Session(name, headless=True)
        ok = sess.logged_in(sess.open())
    finally:
        if sess:
            sess.close()
        lock.release()
    update_account(name, logged_in=ok, last_check=now())
    return ok


def cmd_accounts(args):
    if args.check:
        for name in list(load_accounts()["accounts"]):
            log(f"Kiểm tra {name}: {check_account(name)}")
    data = load_accounts()
    live = daemon_request("/accounts", timeout=2) if not args.check else None
    busy = {a["name"]: a["busy"] for a in (live or {}).get("accounts", [])}
    return {"meta": {"ok": True}, "fast_mode": bool(live), "default": data.get("default"),
            "accounts": [{"name": n, **v, "busy": busy.get(n, 0)} for n, v in data["accounts"].items()], "home": str(HOME)}


# ───────────────────────── Đăng WordPress (REST API + mật khẩu ứng dụng) ─────────────────────────
# Chạy ở tiến trình gọi lệnh (thư mục project), đọc WP_ORIGIN / WP_APP_USER / WP_APP_PASSWORD từ biến môi trường
# hoặc tệp .env của project. Mỗi việc xong là đăng ngay; Antigravity không phải tự viết script upload.

WP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def load_dotenv_vars(base=None):
    """Đọc .env của project (không ghi đè biến đã có): thư mục project trong cấu hình, thư mục hiện tại,
    thư mục chứa exe, hoặc các thư mục cha của chúng."""
    starts = [Path(base)] if base else []
    if load_config().get("project_dir"):
        starts.append(Path(load_config()["project_dir"]))
    starts += [Path.cwd(), Path(sys.executable).resolve().parent, Path(__file__).resolve().parent]
    dirs = []
    for st in starts:
        dirs += [st, *st.parents]
    for d in dirs:
        f = d / ".env"
        if f.is_file():
            for line in f.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return


# ───────────────────────── Danh sách web (V2) ─────────────────────────
# ~/.museconnect/sites.json: mỗi web có địa chỉ công khai, địa chỉ REST API (WordPress gốc), user và mật khẩu ứng dụng.
# Mật khẩu mã hoá bằng DPAPI của Windows (chỉ đúng tài khoản Windows này giải được). Web "kidohomes" lấy từ .env.

SITES_FILE = HOME / "sites.json"


def _dpapi(data, protect):
    if os.name != "nt":
        return data
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp, out = BLOB(len(data), buf), BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        raise MuseError("dpapi", "Không mã hoá / giải mã được mật khẩu (DPAPI).")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def encrypt_secret(text):
    return "dpapi:" + base64.b64encode(_dpapi(text.encode("utf-8"), True)).decode()


def decrypt_secret(value):
    if not value:
        return ""
    if value.startswith("dpapi:"):
        return _dpapi(base64.b64decode(value[6:]), False).decode("utf-8")
    return value


def load_sites():
    try:
        sites = json.loads(SITES_FILE.read_text(encoding="utf-8"))
    except Exception:
        sites = []
    if not any(x.get("id") == "kidohomes" for x in sites):
        sites.insert(0, {"id": "kidohomes", "name": "kidohomes.vn", "public_url": "https://kidohomes.vn", "api_url": "",
                         "user": "", "password": "", "from_env": True})
    return sites


def save_sites(sites):
    HOME.mkdir(parents=True, exist_ok=True)
    SITES_FILE.write_text(json.dumps(sites, ensure_ascii=False, indent=2), encoding="utf-8")


def get_site(site_id):
    return next((x for x in load_sites() if x.get("id") == site_id), None)


class WP:
    def __init__(self, site=None):
        """site: id hoặc dict của một web trong sites.json; bỏ trống = web mặc định lấy từ .env (kidohomes)."""
        if isinstance(site, str):
            site = get_site(site)
        if site and not site.get("from_env"):
            self.name = site.get("name") or site.get("id")
            self.origin = (site.get("api_url") or "").rstrip("/")
            user, pwd = site.get("user"), decrypt_secret(site.get("password"))
            ck, cs = site.get("wc_key"), decrypt_secret(site.get("wc_secret"))
        else:
            load_dotenv_vars()
            self.name = "kidohomes.vn"
            self.origin = (os.environ.get("WP_ORIGIN") or (site or {}).get("api_url") or "").rstrip("/")
            user, pwd = os.environ.get("WP_APP_USER"), os.environ.get("WP_APP_PASSWORD")
            ck, cs = os.environ.get("WC_CONSUMER_KEY"), os.environ.get("WC_CONSUMER_SECRET")
        if not self.origin:
            raise MuseError("wp_config", f"Web '{self.name}' thiếu địa chỉ WordPress gốc (Cài đặt web).")
        if not ((user and pwd) or (ck and cs)):
            raise MuseError("wp_config", f"Web '{self.name}' thiếu khoá WooCommerce (Mã khách hàng / Mã bí mật) và mật khẩu ứng dụng.")
        b64 = lambda a, b_: "Basic " + base64.b64encode(f"{a}:{b_}".encode()).decode()
        self.app_auth = b64(user, pwd) if user and pwd else None
        self.wc_auth = b64(ck, cs) if ck and cs else None
        if self.origin.endswith("/wp-json"):
            self.origin = self.origin[: -len("/wp-json")]

    def req(self, method, path, data=None, headers=None, timeout=90):
        url = path if path.startswith("http") else self.origin + path
        if method == "GET":  # máy chủ có lớp đệm giữ GET theo URL: luôn xin bản mới, kẻo đọc dữ liệu cũ rồi ghi đè sai
            url += ("&" if "?" in url else "?") + f"_mc={time.time_ns()}"
        # Sản phẩm (/wc/): khoá WooCommerce nếu có; media, bài viết, thẻ (/wp/v2/): mật khẩu ứng dụng
        auth = (self.wc_auth or self.app_auth) if "/wp-json/wc/" in url else self.app_auth
        if not auth:
            raise MuseError("wp_config", f"Web '{self.name}' cần user + mật khẩu ứng dụng để {'tải ảnh' if '/media' in url else 'gọi'} "
                            f"{path.split('?')[0]} (khoá WooCommerce chỉ dùng được cho sản phẩm).")
        h = {"Authorization": auth, "User-Agent": WP_UA, "Accept": "application/json",
             "Cache-Control": "no-cache", "Pragma": "no-cache", **(headers or {})}
        if isinstance(data, (dict, list)):
            data, h["Content-Type"] = json.dumps(data).encode(), "application/json"
        for attempt in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method), timeout=timeout) as r:
                    body = r.read()
                    return json.loads(body) if body else None
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "replace")[:300]
                if e.code >= 500 and attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise MuseError("wp_http", f"{method} {path.split('?')[0]} -> {e.code}: {msg}")
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise MuseError("wp_network", f"{method} {path.split('?')[0]}: {e}")

    def put_images(self, pid, images):
        """Gán danh sách ảnh cho sản phẩm. ID ảnh đã bị xoá (WooCommerce báo invalid_image_id) thì bỏ khỏi danh sách rồi gửi lại."""
        images = list(images)
        for _ in range(6):
            try:
                return self.req("PUT", f"/wp-json/wc/v3/products/{pid}", {"images": images})
            except MuseError as e:
                m = re.search(r"invalid_image_id.*?#(\d+)", str(e))
                if not m or not any(int(m.group(1)) == i.get("id") for i in images):
                    raise
                images = [i for i in images if i.get("id") != int(m.group(1))]
        return self.req("PUT", f"/wp-json/wc/v3/products/{pid}", {"images": images})

    def find_media(self, filename):
        """Media có tệp đúng tên (kể cả bản WordPress tự đổi -scaled)."""
        stem = filename.rsplit(".", 1)[0]
        found = self.req("GET", f"/wp-json/wp/v2/media?search={urllib.parse.quote(stem)}&per_page=100&_fields=id,source_url,post") or []
        names = {filename, f"{stem}-scaled.webp"}
        return [m for m in found if m.get("source_url", "").rsplit("/", 1)[-1] in names]

    def delete_media(self, mid):
        try:
            self.req("DELETE", f"/wp-json/wp/v2/media/{mid}?force=true")
            return True
        except MuseError:
            return False

    def same_stem_media(self, filename):
        """Media cùng tên gốc, kể cả khác đuôi (WordPress coi ac-700van.jpg trùng với ac-700van.webp)."""
        stem = filename.rsplit(".", 1)[0]
        found = {m["id"]: m for m in self.find_media(filename)}
        for q in (f"slug={urllib.parse.quote(stem)}", f"search={urllib.parse.quote(stem)}&per_page=100"):
            for m in self.req("GET", f"/wp-json/wp/v2/media?{q}&_fields=id,source_url,post") or []:
                name = m.get("source_url", "").rsplit("/", 1)[-1]
                if name.rsplit(".", 1)[0] in (stem, f"{stem}-scaled"):
                    found[m["id"]] = m
        return list(found.values())

    def upload(self, file, filename, alt="", pid=None):
        """Tải ảnh lên đúng tên (Bước 6). Trước khi tải: xoá media trùng tên (cùng đuôi: luôn xoá; khác đuôi: chỉ xoá nếu
        thuộc chính sản phẩm này hoặc không gắn sản phẩm nào). WordPress vẫn đổi tên => tệp mồ côi trên máy chủ (không có
        bản ghi media, REST không xoá được): vẫn dùng ảnh dưới tên WordPress đặt, ghi vào danh sách tệp mồ côi."""
        data = Path(file).read_bytes()
        for attempt in (1, 2):
            for m in self.same_stem_media(filename):
                name = m.get("source_url", "").rsplit("/", 1)[-1]
                same_ext = name in (filename, filename.rsplit(".", 1)[0] + "-scaled.webp")
                if same_ext or m.get("post") in (pid, 0, None):
                    self.delete_media(m["id"])
            m = self.req("POST", "/wp-json/wp/v2/media", data=data, headers={
                "Content-Disposition": f'attachment; filename="{filename}"', "Content-Type": "image/webp"}, timeout=180)
            got = m.get("source_url", "").rsplit("/", 1)[-1]
            if got == filename or attempt == 2:
                if alt:
                    self.req("POST", f"/wp-json/wp/v2/media/{m['id']}", {"alt_text": alt, "title": alt[:120]})
                if got != filename:
                    self.note_orphan(filename, got, m.get("source_url", ""))
                    m["renamed_from"] = filename
                return m
            self.delete_media(m["id"])  # tên bị đổi: xoá bản vừa tải rồi thử lại một lần

    def note_orphan(self, filename, got, url):
        try:
            f = HOME / "v2" / f"tep-mo-coi-{slugify(self.name)}.txt"
            f.parent.mkdir(parents=True, exist_ok=True)
            path = urllib.parse.urlsplit(url).path.rsplit("/", 1)[0]
            line = f"{now()}\t{path}/{filename}\tđang dùng tạm tên: {got}\n"
            if not f.exists() or f"/{filename}\t" not in f.read_text(encoding="utf-8"):
                with open(f, "a", encoding="utf-8") as fh:
                    fh.write(line)
            log(f"WordPress: tệp mồ côi {filename} trên máy chủ, tạm dùng tên {got} (ghi vào {f.name})")
        except Exception:
            pass


def product_base(permalink):
    """Bước 6: tên gốc = đường dẫn sản phẩm bỏ '/', nối bằng '-'."""
    parts = urllib.parse.urlsplit(permalink)
    path = parts.path.strip("/")
    if not path or parts.query:  # sản phẩm nháp chưa có đường dẫn đẹp
        return ""
    return slugify(path.replace("/", "-"))


PRODUCT_LOCKS, PRODUCT_LOCKS_GUARD = {}, threading.Lock()


def product_lock(key):
    with PRODUCT_LOCKS_GUARD:
        return PRODUCT_LOCKS.setdefault(str(key), threading.Lock())


def wp_publish_image(result, opt):
    """Khoá theo sản phẩm: ảnh 1, 2, 3 của cùng sản phẩm xong cùng lúc thì gắn lần lượt, không ghi chồng."""
    site = opt.get("site")
    sid = site.get("id") if isinstance(site, dict) else (site or "kidohomes")
    with product_lock(f"{sid}:{opt.get('product') or opt.get('sku')}"):
        return _wp_publish_image(result, opt)


def _wp_publish_image(result, opt):
    """Gắn ảnh vừa tạo vào sản phẩm WooCommerce. opt: product (ID), position (1 = ảnh đại diện, 2, 3... = thư viện),
    alt, filename (mặc định theo Bước 6), delete_old (xoá ảnh cũ bị thay nếu chỉ thuộc sản phẩm này, mặc định true)."""
    wp = WP(opt.get("site"))
    pos = max(1, int(opt.get("position") or 1))
    if opt.get("product"):
        pid = int(opt["product"])
    else:
        found = wp.req("GET", f"/wp-json/wc/v3/products?sku={urllib.parse.quote(opt['sku'])}&_fields=id") or []
        if len(found) != 1:
            raise MuseError("wp_sku", f"SKU '{opt['sku']}' khớp {len(found)} sản phẩm (cần đúng 1). Ghi rõ product ID.")
        pid = found[0]["id"]
    images = result.get("images") or []
    if not images:
        raise MuseError("wp_no_image", "Không có ảnh để đăng.")
    prod = wp.req("GET", f"/wp-json/wc/v3/products/{pid}")
    base = product_base(prod.get("permalink", "")) or slugify(prod.get("slug") or prod.get("name") or f"san-pham-{pid}")
    filename = opt.get("filename") or f"{base}{'' if pos == 1 else f'-{pos - 1}'}.webp"
    alt = opt.get("alt") or images[0].get("alt") or f"{prod.get('name', '')} - ảnh {pos}".strip()
    is_drawing = lambda i: i.get("src", "").rsplit("/", 1)[-1].startswith("ban-ve")
    space = [{"id": i["id"]} for i in prod.get("images", []) if i.get("id") and not is_drawing(i)]
    drawings = [{"id": i["id"]} for i in prod.get("images", []) if i.get("id") and is_drawing(i)]
    old = space[pos - 1]["id"] if len(space) >= pos else None
    media = wp.upload(images[0]["file"], filename, alt, pid=pid)
    new = [i for i in space if i["id"] != media["id"]]
    if len(new) >= pos:
        new[pos - 1] = {"id": media["id"]}
    else:
        new.append({"id": media["id"]})
    # ảnh không gian theo thứ tự trước, bản vẽ luôn ở cuối thư viện ảnh
    after = wp.put_images(pid, new + [d for d in drawings if d["id"] != media["id"]])
    ids = [i.get("id") for i in after.get("images", [])]
    if media["id"] not in ids:
        raise MuseError("wp_attach", f"Đã tải ảnh (media {media['id']}) nhưng sản phẩm {pid} không nhận.")
    deleted = []
    if old and old != media["id"] and opt.get("delete_old", True) and old not in ids:
        try:
            m = wp.req("GET", f"/wp-json/wp/v2/media/{old}?_fields=id,post,source_url")
        except MuseError:
            m, deleted = None, [old]  # đã bị xoá lúc tải tệp mới cùng tên
        name = (m or {}).get("source_url", "").rsplit("/", 1)[-1]
        # chỉ xoá ảnh của chính sản phẩm này (gắn với sản phẩm, hoặc tên tệp mang tên sản phẩm)
        if m and (m.get("post") in (pid, 0, None) and (m.get("post") == pid or base.split("-inax-")[-1] in name)):
            if wp.delete_media(old):
                deleted.append(old)
    return {"ok": True, "product": pid, "position": pos, "media_id": media["id"], "url": media.get("source_url"),
            "featured": ids.index(media["id"]) == 0, "replaced": old, "deleted": deleted, "permalink": prod.get("permalink")}


def wp_publish_post(result, opt):
    """Đăng bài viết từ kết quả content. opt: status (draft|publish, mặc định draft), categories [ID], tags [tên]."""
    wp = WP()
    html = result.get("content_html") or ""
    by_id = {}
    for im in result.get("images") or []:
        fn = slugify(Path(im["file"]).stem) + ".webp"
        m = wp.upload(im["file"], fn, im.get("alt", ""))
        by_id[im.get("id") or im.get("slot") or fn] = m
    featured = by_id.get("featured")
    for key, m in by_id.items():
        if key == "featured":
            continue
        tag = "{{" + str(key) + "}}" if str(key).startswith("IMG_") else None
        if tag and tag in html:
            html = html.replace(tag, f'<figure class="wp-block-image"><img src="{m["source_url"]}" alt="{m.get("alt_text", "")}"/></figure>')
    html = re.sub(r"\{\{IMG_\d+\}\}", "", html)
    tag_ids = []
    for t in result.get("tags") or opt.get("tags") or []:
        found = wp.req("GET", f"/wp-json/wp/v2/tags?search={urllib.parse.quote(t)}&_fields=id,name") or []
        hit = next((x["id"] for x in found if x["name"].lower() == t.lower()), None)
        tag_ids.append(hit or wp.req("POST", "/wp-json/wp/v2/tags", {"name": t})["id"])
    body = {"title": result.get("title", ""), "slug": result.get("slug", ""), "excerpt": result.get("excerpt", ""),
            "content": html, "status": opt.get("status", "draft"), "tags": tag_ids,
            "meta": {"rank_math_title": result.get("seo_title", ""), "rank_math_description": result.get("seo_description", ""),
                     "rank_math_focus_keyword": result.get("focus_keyword", "")}}
    if opt.get("categories"):
        body["categories"] = opt["categories"]
    if featured:
        body["featured_media"] = featured["id"]
    post = wp.req("POST", "/wp-json/wp/v2/posts", body)
    rm = (post.get("meta") or {}).get("rank_math_title")
    return {"ok": True, "post_id": post["id"], "status": post.get("status"), "link": post.get("link"),
            "featured_media": post.get("featured_media"), "rank_math_saved": bool(rm),
            "media": {k: v["id"] for k, v in by_id.items()}}


def wp_publish(result, opt):
    """Đăng kết quả lên WP, ghi trạng thái vào result['wp'] (không làm hỏng kết quả Muse nếu đăng lỗi)."""
    if not opt or not result.get("meta", {}).get("ok"):
        return result
    try:
        t = time.time()
        info = wp_publish_image(result, opt) if ("product" in opt or "sku" in opt) else wp_publish_post(result, opt)
        info["seconds"] = round(time.time() - t, 1)
    except MuseError as e:
        info = {"ok": False, "error_code": e.code, "error": str(e)}
    except Exception as e:
        info = {"ok": False, "error_code": "wp_exception", "error": f"{type(e).__name__}: {e}"[:500]}
    result["wp"] = info
    jp = result["meta"].get("json_path")
    if jp:
        try:
            Path(jp).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    log(f"WordPress: {'đã đăng' if info.get('ok') else 'LỖI ' + str(info.get('error'))[:200]}")
    return result


def contact_sheet(jobs, results, path, cell=360):
    """Một ảnh để QA nhanh: mỗi hàng = ảnh gốc đính kèm | ảnh Muse tạo, kèm tên việc và vạch 50%/60% chiều cao."""
    from PIL import Image, ImageDraw
    rows = []
    for job, r in zip(jobs, results):
        imgs = r.get("images") or []
        if not imgs:
            continue
        ref = (r.get("attached") or [None])[0]
        rows.append((r["meta"].get("job_name") or "", ref, imgs[0].get("file")))
    if not rows:
        return None
    head = 22
    sheet = Image.new("RGB", (cell * 2, len(rows) * (cell + head)), "white")
    d = ImageDraw.Draw(sheet)
    for i, (name, ref, out) in enumerate(rows):
        y = i * (cell + head)
        d.text((4, y + 4), f"{i + 1}. {name}", fill="black")
        for j, f in enumerate((ref, out)):
            if not f or not Path(f).is_file():
                continue
            im = Image.open(f).convert("RGB")
            im.thumbnail((cell, cell))
            x0, y0 = j * cell + (cell - im.width) // 2, y + head + (cell - im.height) // 2
            sheet.paste(im, (x0, y0))
            if j == 1:  # vạch tham chiếu khuôn: sản phẩm cao 50-60% ảnh
                for frac in (0.5, 0.6):
                    yy = y0 + im.height - int(im.height * 0.14) - int(im.height * frac)
                    d.line([(x0, yy), (x0 + 12, yy)], fill="red", width=2)
    sheet.save(path, quality=85)
    return str(path)


def cmd_batch(args):
    """Chạy nhiều việc cùng lúc từ một tệp JSON (danh sách việc). MuseConnect tự chạy song song tối đa
    slots x số tài khoản, phần dư xếp hàng. Trả một JSON gộp, kết quả theo đúng thứ tự trong tệp.
    Mỗi việc: {"kind": "img"|"content"|"ask", "prompt_file" hoặc "text", "attach": [...], "name": "...",
    và các tuỳ chọn khác như raw, n, images, featured, max_width, thread, timeout, account, out}."""
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time()
    jobs = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
    if isinstance(jobs, dict):
        jobs = jobs.get("jobs") or []
    if not jobs:
        raise MuseError("empty", "Tệp batch không có việc nào.")
    if not daemon_alive():
        log("MuseConnect chưa chạy thường trực: tự bật chế độ nhanh cho lần chạy này")
        Daemon()
    out_default = str(Path(args.out).resolve())

    def one(job):
        try:
            job = dict(job)
            kind = job.pop("kind", "img")
            text = job.pop("text", "") or ""
            pf = job.pop("prompt_file", None)
            if pf:
                text = (text + "\n" + Path(pf).read_text(encoding="utf-8-sig")).strip()
            if kind == "ask":
                kind, text = route(text)
            if kind not in ("img", "content") or not text.strip():
                raise MuseError("bad_job", "Việc thiếu kind hợp lệ hoặc thiếu nội dung.", job=job)
            wp_opt = job.pop("wp", None)
            opts = {k: v for k, v in job.items() if k in TASK_DEFAULTS}
            opts["out"] = str(Path(opts.get("out") or out_default).resolve())
            att = opts.get("attach") or []
            sku = job.get("sku") or (wp_opt or {}).get("sku")
            if not att and kind == "img" and sku:  # ảnh sản phẩm: mặc định đính kèm ảnh gốc nguon/<SKU>/anh-goc.*
                hit = sorted(Path("nguon", sku).glob("anh-goc.*"))
                if not hit:
                    raise MuseError("bad_attach", f"Không có nguon/{sku}/anh-goc.* (skill: không có ảnh gốc thì không tạo ảnh).")
                att = [str(hit[0])]
            opts["attach"] = [str(Path(f).resolve()) for f in ([att] if isinstance(att, str) else att)]
            timeout = int(opts.get("timeout") or 300)
            r = daemon_request("/run", {"kind": kind, "text": text, "opts": opts}, timeout=timeout * len(jobs) + 600)
            r = r or error_result(MuseError("daemon_lost", "Mất kết nối tới MuseConnect giữa chừng."))
            return wp_publish(r, wp_opt)  # xong việc nào đăng việc đó ngay
        except Exception as e:
            return error_result(e)

    with ThreadPoolExecutor(max_workers=min(len(jobs), 128)) as pool:
        results = list(pool.map(one, jobs))
    for job, r in zip(jobs, results):
        r.setdefault("meta", {})["job_name"] = job.get("name")
    failed = [j.get("name") or i for i, (j, r) in enumerate(zip(jobs, results))
              if not r["meta"].get("ok") or (r.get("wp") and not r["wp"].get("ok"))]
    wp_done = sum(1 for r in results if (r.get("wp") or {}).get("ok"))
    out = Path(out_default)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"batch-{datetime.now():%Y%m%d-%H%M%S}.json"
    try:
        sheet = contact_sheet(jobs, results, out / f"{path.stem}-qa.jpg")
    except Exception as e:
        sheet = None
        log(f"Không ghép được ảnh QA: {e}")
    result = {"meta": {"ok": not failed, "type": "batch", "qa_sheet": sheet, "count": len(jobs), "ok_count": len(jobs) - len(failed),
                       "wp_posted": wp_done, "failed": failed, "seconds": round(time.time() - t0, 1), "json_path": str(path)},
              "results": results}
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.full:
        return result
    # stdout gọn (đỡ tốn token cho Antigravity); bản đầy đủ ở meta.json_path
    rows = []
    for r in results:
        m, w = r["meta"], r.get("wp") or {}
        row = {"name": m.get("job_name"), "ok": m.get("ok"), "account": m.get("account"), "seconds": m.get("seconds"),
               "file": (r.get("images") or [{}])[0].get("file") if r.get("images") else None,
               "title": r.get("title"), "thread_url": m.get("thread_url"), "json_path": m.get("json_path")}
        if not m.get("ok"):
            row.update(error_code=m.get("error_code"), error=str(m.get("error", ""))[:300])
        if w:
            row["wp"] = {k: w.get(k) for k in ("ok", "product", "position", "media_id", "url", "featured", "deleted",
                                                "post_id", "link", "status", "error_code", "error") if w.get(k) is not None}
        rows.append(row)
    return {"meta": result["meta"], "results": rows}


def cmd_default(args):
    data = load_accounts()
    if args.name not in data["accounts"]:
        raise MuseError("unknown_account", f"Không có tài khoản '{args.name}'.")
    data["default"] = args.name
    save_accounts(data)
    return {"meta": {"ok": True}, "default": args.name}


def cmd_remove(args):
    data = load_accounts()
    if args.name not in data["accounts"] or not NAME_RE.match(args.name):
        raise MuseError("unknown_account", f"Không có tài khoản '{args.name}'.")
    free_profile(args.name)
    lock = ProfileLock(args.name)
    if not lock.acquire():
        raise MuseError("account_busy", f"Tài khoản '{args.name}' đang được dùng.")
    lock.release()
    shutil.rmtree(PROFILES / args.name, ignore_errors=True)
    del data["accounts"][args.name]
    if data.get("default") == args.name:
        data["default"] = next(iter(data["accounts"]), None)
    save_accounts(data)
    return {"meta": {"ok": True}, "removed": args.name}


def cmd_inspect(args):
    for n in load_accounts()["accounts"]:
        free_profile(n)
    name, lock = pick_account(args.account)
    sess = None
    try:
        sess = Session(name, headless=not args.show)
        st = sess.open(args.thread)
        return {"meta": {"ok": True, "account": name}, "logged_in": sess.logged_in(st),
                "state": {k: v for k, v in st.items() if k != "text"}, "dom": sess.js("inspect")}
    finally:
        if sess:
            sess.close()
        lock.release()


# ───────────────────────── Giao diện ─────────────────────────

SELF = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]


def start_file_log():
    """Chạy ẩn (cửa sổ, khay): ghi log + lỗi rơi trong luồng ra ~/.museconnect/museconnect.log để biết vì sao dừng."""
    import faulthandler
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        f = HOME / "museconnect.log"
        if f.exists() and f.stat().st_size > 5_000_000:
            f.replace(HOME / "museconnect.old.log")
        fh = open(f, "a", encoding="utf-8", buffering=1)
        sys.stderr = fh
        faulthandler.enable(fh)
        print(f"\n===== MuseConnect khởi động {now()} (pid {os.getpid()}) =====", file=fh)

        def hook(a):
            import traceback
            print(f"[{now()}] LỖI trong luồng {a.thread.name if a.thread else '?'}:", file=fh)
            traceback.print_exception(a.exc_type, a.exc_value, a.exc_traceback, file=fh)

        threading.excepthook = hook
        import atexit
        atexit.register(lambda: print(f"[{now()}] MuseConnect thoát (pid {os.getpid()})", file=fh))
    except Exception:
        pass


def hide_own_console():
    """Mở exe bằng double-click: ẩn cửa sổ console đi kèm."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    buf = (ctypes.c_uint * 4)()
    if k32.GetConsoleProcessList(buf, 4) <= 2:
        ctypes.windll.user32.ShowWindow(k32.GetConsoleWindow(), 0)


def cmd_ui(_args):
    import threading
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    root = tk.Tk()
    root.title("MuseConnect — tài khoản muse.ai")
    root.geometry("760x560")
    cols = ("name", "status", "default", "last_used")
    tree = ttk.Treeview(root, columns=cols, show="headings", height=7)
    for c, t, w in zip(cols, ("Tài khoản", "Trạng thái", "Mặc định", "Dùng lần cuối"), (180, 150, 80, 200)):
        tree.heading(c, text=t)
        tree.column(c, width=w)
    tree.pack(fill="x", padx=10, pady=(10, 4))
    bar = ttk.Frame(root)
    bar.pack(fill="x", padx=10)
    out = tk.Text(root, wrap="word", height=14)
    status = tk.StringVar(value="Sẵn sàng.")

    def refresh():
        data = load_accounts()
        tree.delete(*tree.get_children())
        for n, v in data["accounts"].items():
            s = {True: "Đã đăng nhập", False: "Chưa đăng nhập"}.get(v.get("logged_in"), "Chưa kiểm tra")
            if quota_active(v):
                s = "Hết quota đến " + v["quota_until"][5:16].replace("T", " ")
            tree.insert("", "end", iid=n, values=(n, s, "★" if data.get("default") == n else "", v.get("last_used") or ""))

    def selected():
        sel = tree.selection()
        if not sel:
            messagebox.showinfo("Muse", "Hãy chọn một tài khoản.")
        return sel[0] if sel else None

    def run(cli, label):
        status.set(label + "…")

        def work():
            p = subprocess.run(SELF + cli, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), capture_output=True, text=True, encoding="utf-8", errors="replace")
            root.after(0, lambda: (out.delete("1.0", "end"), out.insert("end", p.stdout or p.stderr), status.set(label + ": xong."), refresh()))

        threading.Thread(target=work, daemon=True).start()

    def add():
        name = simpledialog.askstring("Thêm tài khoản", "Đặt tên gợi nhớ (vd. kido1):", parent=root)
        if name and NAME_RE.match(name.strip()):
            run(["login", name.strip()], f"Đăng nhập {name.strip()} (đóng cửa sổ trình duyệt khi xong)")
        elif name:
            messagebox.showerror("Muse", "Tên chỉ gồm chữ, số, . _ -")

    def act(cmd, label):
        n = selected()
        if n:
            run([cmd, n] if cmd != "accounts" else ["accounts", "--check"], f"{label} {n}")

    def remove():
        n = selected()
        if n and messagebox.askyesno("Muse", f"Xoá tài khoản '{n}' và phiên đăng nhập đã lưu?"):
            run(["remove", n], f"Xoá {n}")

    def test():
        text = entry.get().strip()
        if text:
            n = tree.selection()
            run(["ask", text, "--account", n[0] if n else "auto", "--out", str(HOME / "output")], "Đang gọi Muse")

    for label, fn in (("Thêm + đăng nhập", add), ("Đăng nhập lại", lambda: act("login", "Đăng nhập")),
                      ("Kiểm tra tất cả", lambda: run(["accounts", "--check"], "Kiểm tra")),
                      ("Đặt mặc định", lambda: act("default", "Mặc định")), ("Xoá", remove)):
        ttk.Button(bar, text=label, command=fn).pack(side="left", padx=(0, 6), pady=6)
    srow = ttk.Frame(root)
    srow.pack(fill="x", padx=10, pady=(0, 6))
    ttk.Label(srow, text="Số luồng song song mỗi tài khoản (Antigravity gọi sẽ chạy theo số này):").pack(side="left")
    slots_var = tk.StringVar(value=str(get_slots()))
    spin = ttk.Spinbox(srow, from_=1, to=MAX_SLOTS, width=5, textvariable=slots_var)
    spin.pack(side="left", padx=6)

    def save_slots(*_):
        try:
            n = set_slots(int(slots_var.get()))
        except ValueError:
            n = get_slots()
        slots_var.set(str(n))
        status.set(f"Đã lưu: tối đa {n} luồng mỗi tài khoản (áp dụng ngay cho lệnh tiếp theo).")

    spin.configure(command=save_slots)
    spin.bind("<Return>", save_slots)
    spin.bind("<FocusOut>", save_slots)
    ttk.Button(srow, text="Lưu", command=save_slots).pack(side="left")
    ttk.Label(root, text="Thử lệnh (@muse-img …, @muse-content …, hoặc câu tự nhiên):").pack(anchor="w", padx=10)
    row = ttk.Frame(root)
    row.pack(fill="x", padx=10)
    entry = ttk.Entry(row)
    entry.pack(side="left", fill="x", expand=True)
    ttk.Button(row, text="Chạy", command=test).pack(side="left", padx=(6, 0))
    out.pack(fill="both", expand=True, padx=10, pady=8)
    v1_widgets = [w for w in root.pack_slaves() if w not in (tree, bar, srow)]
    v2_state = {"frame": None}
    v2_on = tk.BooleanVar(value=bool(load_config().get("ui_v2")) or bool(load_config().get("v2_active")))

    def toggle_v2():
        cfg = load_config()
        cfg["ui_v2"] = v2_on.get()
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        if v2_on.get():
            for w in v1_widgets:
                w.pack_forget()
            if not v2_state["frame"]:
                try:
                    v2_state["frame"] = build_v2_panel(root, root, status)
                except Exception as e:
                    v2_on.set(False)
                    return messagebox.showerror("MuseConnect V2", f"Không mở được V2: {e}")
            v2_state["frame"].pack(fill="both", expand=True, padx=10, pady=4, before=status_label)
            root.geometry("1000x720")
        else:
            if v2_state["frame"]:
                v2_state["frame"].pack_forget()
            for w in v1_widgets:
                w.pack(fill="x" if w is not out else "both", expand=w is out, padx=10, pady=8 if w is out else 0, before=status_label)

    ttk.Checkbutton(bar, text="V2 (Muse làm trọn)", variable=v2_on, command=toggle_v2).pack(side="right", padx=(8, 0), pady=6)
    status_label = ttk.Label(root, textvariable=status)
    status_label.pack(anchor="w", padx=10, pady=(0, 8))
    if v2_on.get():
        root.after(100, toggle_v2)
    if load_config().get("v2_active"):
        root.after(3000, lambda: v2mod().resume_active())
    def setup_tray():
        """Đóng hoặc thu nhỏ cửa sổ -> ẩn xuống khay hệ thống; bấm biểu tượng để mở lại."""
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            return
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((2, 2, 62, 62), fill=(124, 58, 237, 255))
        d.line([(18, 46), (18, 20), (32, 37), (46, 20), (46, 46)], fill="white", width=6, joint="curve")
        told = []

        def show(*_):
            root.after(0, lambda: (root.deiconify(), root.state("normal"), root.lift(), root.focus_force(), refresh()))

        def hide(*_):
            root.withdraw()
            if not told:
                told.append(1)
                try:
                    icon.notify("MuseConnect đã ẩn xuống khay hệ thống. Bấm biểu tượng để mở lại.", "MuseConnect")
                except Exception:
                    pass

        def quit_(*_):
            icon.stop()
            root.after(0, root.destroy)

        icon = pystray.Icon("MuseConnect", img, "MuseConnect", pystray.Menu(
            pystray.MenuItem("Mở MuseConnect", show, default=True), pystray.MenuItem("Thoát", quit_)))
        threading.Thread(target=icon.run, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", hide)
        root.bind("<Unmap>", lambda e: hide() if e.widget is root and root.state() == "iconic" else None)
        ttk.Button(bar, text="Ẩn xuống khay", command=hide).pack(side="right", pady=6)

    setup_tray()
    refresh()
    if daemon_alive():
        status.set("Một MuseConnect khác đang chạy thường trực; cửa sổ này chỉ để quản lý tài khoản.")
    else:
        try:
            Daemon().prewarm()
            status.set(f"Chế độ nhanh đang bật (cổng {PORT}): giữ sẵn trình duyệt muse.ai. Có thể ẩn xuống khay.")
        except OSError as e:
            status.set(f"Không bật được chế độ nhanh: {e}")
    root.mainloop()
    return None


# ───────────────────────── V2 ─────────────────────────

def v2mod():
    """Nạp MuseConnect V2 (Muse làm trọn, Python đăng) và gắn với module chính đang chạy."""
    import museconnect_v2
    museconnect_v2.bind(sys.modules[__name__])
    return museconnect_v2


def build_v2_panel(root, parent, status):
    """V2: mỗi web một tab (danh sách việc, lượt chạy, bảng tiến độ riêng) + tab Cài đặt web."""
    from tkinter import ttk
    v2 = v2mod()
    outer = ttk.Frame(parent)
    ttk.Label(outer, text="V2: Muse tự tìm đúng mã, tạo ảnh và nội dung theo skill; Python nhận đến đâu đăng đến đó.",
              font=("Segoe UI", 9, "bold")).pack(anchor="w")
    nb = ttk.Notebook(outer)
    nb.pack(fill="both", expand=True, pady=(4, 0))
    tabs = {}

    def rebuild(select=None):
        for sid, fr in list(tabs.items()):
            if sid not in [x["id"] for x in load_sites()]:
                if getattr(fr, "running", lambda: False)():
                    continue  # đang chạy thì giữ tab
                nb.forget(fr)
                tabs.pop(sid)
        for site in load_sites():
            if site["id"] in tabs:
                nb.tab(tabs[site["id"]], text=site.get("name") or site["id"])
                tabs[site["id"]].site = site
            else:
                fr = build_site_tab(root, nb, site, status, v2)
                tabs[site["id"]] = fr
                nb.insert(settings, fr, text=site.get("name") or site["id"])
        if select in tabs:
            nb.select(tabs[select])

    settings = build_settings_tab(root, nb, status, rebuild)
    nb.add(settings, text="⚙ Cài đặt web")
    rebuild()
    last_tab = load_config().get("v2_tab")
    nb.select(tabs[last_tab] if last_tab in tabs else 0)

    def remember_tab(_=None):
        cur = next((sid for sid, fr in tabs.items() if str(fr) == nb.select()), None)
        if cur:
            cfg = load_config()
            cfg["v2_tab"] = cur
            CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    nb.bind("<<NotebookTabChanged>>", remember_tab)
    outer.on_update = lambda item: tabs[next(iter(tabs))].on_update(item)  # để thử giao diện
    outer.tabs = tabs
    return outer


def build_site_tab(root, nb, site, status, v2):
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import filedialog, messagebox, ttk
    frame = ttk.Frame(nb, padding=6)
    frame.site = site
    r0 = ttk.Frame(frame)
    r0.pack(fill="x")
    ttk.Label(r0, text="Mỗi dòng một URL sản phẩm hoặc một mã (hoặc chọn CSV, hoặc lấy theo ngày đăng):").pack(side="left")
    box = tk.Text(frame, height=4, wrap="none")
    box.pack(fill="x", pady=(2, 4))
    csv_var = tk.StringVar(value="")
    r1 = ttk.Frame(frame)
    r1.pack(fill="x")

    def pick_csv():
        f = filedialog.askopenfilename(filetypes=[("CSV", "*.csv"), ("Văn bản", "*.txt"), ("Tất cả", "*.*")])
        if f:
            csv_var.set(f)

    ttk.Button(r1, text="Chọn CSV…", command=pick_csv).pack(side="left")
    ttk.Label(r1, textvariable=csv_var, foreground="#555", width=28).pack(side="left", padx=6)
    ttk.Label(r1, text="Đăng từ ngày").pack(side="left", padx=(10, 4))
    d_from = ttk.Entry(r1, width=11)
    d_from.pack(side="left")
    ttk.Label(r1, text="đến").pack(side="left", padx=4)
    d_to = ttk.Entry(r1, width=11)
    d_to.pack(side="left")
    last = (load_config().get("v2_dates") or {}).get(site["id"]) or {}
    d_from.insert(0, last.get("from") or datetime.now().strftime("%Y-%m-01"))
    d_to.insert(0, last.get("to") or datetime.now().strftime("%Y-%m-%d"))
    picked = {"products": []}

    def fetch_by_date():
        a, b = d_from.get().strip(), d_to.get().strip()
        if not (re.match(r"^\d{4}-\d{2}-\d{2}$", a) and re.match(r"^\d{4}-\d{2}-\d{2}$", b)):
            return messagebox.showinfo("MuseConnect V2", "Ngày viết dạng YYYY-MM-DD, ví dụ 2026-10-01.")
        cfg = load_config()  # nhớ khoảng ngày cho lần mở sau
        cfg.setdefault("v2_dates", {})[frame.site["id"]] = {"from": a, "to": b}
        CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        status.set(f"{frame.site.get('name')}: đang lấy danh sách sản phẩm đăng từ {a} đến {b}…")

        def work():
            try:
                ps = v2.list_products(frame.site, a, b)
            except Exception as e:
                err = str(e)
                return root.after(0, lambda: messagebox.showerror("MuseConnect V2", f"Không lấy được danh sách: {err}"))

            def done():
                picked["products"] = ps
                box.delete("1.0", "end")
                box.insert("1.0", "\n".join(p.get("permalink") or str(p["id"]) for p in ps))
                status.set(f"{frame.site.get('name')}: {len(ps)} sản phẩm đăng từ {a} đến {b}. Kiểm tra rồi bấm Chạy V2.")
            root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    ttk.Button(r1, text="Lấy danh sách", command=fetch_by_date).pack(side="left", padx=6)
    r2 = ttk.Frame(frame)
    r2.pack(fill="x", pady=4)
    part_vars = {}
    for p in v2.PARTS_ALL:
        part_vars[p] = tk.BooleanVar(value=p in ("anh1", "anh2", "anh3"))
        ttk.Checkbutton(r2, text=v2.PART_LABEL[p], variable=part_vars[p]).pack(side="left", padx=(0, 8))
    publish = tk.BooleanVar(value=True)
    ttk.Checkbutton(r2, text="Đăng ngay", variable=publish).pack(side="left", padx=(12, 0))
    skip_done = tk.BooleanVar(value=True)
    ttk.Checkbutton(r2, text="Bỏ qua phần đã đăng ở lượt trước", variable=skip_done).pack(side="left", padx=(12, 0))
    audit = tk.BooleanVar(value=True)
    ttk.Checkbutton(r2, text="Audit ảnh/bản vẽ có sẵn (đạt thì giữ)", variable=audit).pack(side="left", padx=(12, 0))
    r3 = ttk.Frame(frame)
    r3.pack(fill="x")
    ttk.Label(r3, text="Yêu cầu thêm:").pack(side="left")
    note = ttk.Entry(r3)
    note.pack(side="left", fill="x", expand=True, padx=6)
    cols = ("sp", "step") + tuple(v2.PARTS_ALL) + ("kq",)
    line = tkfont.nametofont("TkDefaultFont").metrics("linespace")
    ttk.Style(root).configure("V2.Treeview", rowheight=int(line * 1.6))
    tv = ttk.Treeview(frame, columns=cols, show="headings", height=8, style="V2.Treeview")
    for c, t, w in zip(cols, ("Sản phẩm", "Đang làm") + tuple(v2.PART_LABEL[p] for p in v2.PARTS_ALL) + ("Kết luận",),
                       (180, 170, 84, 84, 84, 84, 84, 150)):
        tv.heading(c, text=t)
        tv.column(c, width=w, minwidth=60, stretch=c == "step")
    sb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    state = {"run": None, "items": {}}
    summary = tk.StringVar(value="")

    def cell(item, p):
        st = item["parts"].get(p)
        if not st:
            return "—"
        s_ = st.get("state", "")
        m_ = re.search(r"lần (\d)", s_)
        if s_ == "ĐÃ ĐĂNG":
            return "✓ trước" if st.get("previous") else ("✓ có sẵn" if st.get("kept") else "✓ đăng")
        if s_ == "đang audit":
            return "audit…"
        if s_ == "CHƯA ĐẠT":
            return "✗ sai"
        if s_.startswith("đang tạo"):
            return f"tạo lần {m_.group(1)}" if m_ else "đang tạo"
        if s_.startswith("đang QA"):
            return f"QA lần {m_.group(1)}" if m_ else "đang QA"
        if s_.startswith("đạt") or s_.startswith("có"):
            return "✓ đạt"
        return {"đang đăng": "đang đăng…", "thiếu": "✗ thiếu", "bỏ qua": "bỏ qua", "đang viết": "đang viết"}.get(s_, s_)

    def refresh_summary():
        run = state["run"]
        if not run:
            return
        now_ = time.time()
        if now_ - state.get("sum_at", 0) < 3:  # đọc tệp đã-làm tối đa 3 giây/lần
            return
        state["sum_at"] = now_
        try:
            summary.set(run.summary_text())
        except Exception:
            pass

    def on_update(item):
        def ui():
            iid = str(item["idx"])
            name = (item.get("hoso") or {}).get("ma_day_du") or item.get("sku") or item["input"]
            if name.lower().startswith("http"):
                name = urllib.parse.urlsplit(name).path.strip("/").split("/")[-1] or name
            vals = (name, item.get("step", ""), *[cell(item, p) for p in v2.PARTS_ALL], item.get("conclusion", ""))
            if tv.exists(iid):
                tv.item(iid, values=vals)
            else:
                tv.insert("", "end", iid=iid, values=vals)
            state["items"][iid] = item
            refresh_summary()
        root.after(0, ui)

    def open_link(event):
        iid, col = tv.identify_row(event.y), tv.identify_column(event.x)
        item = state["items"].get(iid)
        if not item:
            return
        idx = int(col.replace("#", "")) - 1
        url = None
        if 0 <= idx < len(cols) and cols[idx] in v2.PARTS_ALL:
            url = item["parts"].get(cols[idx], {}).get("url") or item["parts"].get(cols[idx], {}).get("file")
        url = url or item.get("public") or item.get("permalink")
        if url and os.name == "nt":
            os.startfile(url)

    tv.bind("<Double-1>", open_link)

    def running():
        return bool(state["run"] and any(not i.get("conclusion") for i in state["run"].items))

    frame.running = running

    def start():
        text = box.get("1.0", "end")
        by_link = {p.get("permalink"): p for p in picked["products"]}
        items = v2.parse_inputs(text, csv_var.get() or None)
        for it in items:  # dòng lấy từ "Lấy danh sách": đã có sẵn ID, khỏi tra lại
            p = by_link.get(it["input"])
            if p:
                it.update(pid=p["id"], name=p.get("name"), sku=p.get("sku", ""), permalink=p.get("permalink"),
                          n_img=v2.n_space_images(p))
        parts = [p for p, v in part_vars.items() if v.get()]
        if not items:
            return messagebox.showinfo("MuseConnect V2", "Chưa có URL hoặc mã nào.")
        if not parts:
            return messagebox.showinfo("MuseConnect V2", "Chọn ít nhất một phần cần làm.")
        if running():
            return messagebox.showinfo("MuseConnect V2", "Web này đang có lượt chạy. Dừng hoặc chờ xong.")
        if publish.get():
            try:
                WP(frame.site)
            except MuseError as e:
                return messagebox.showerror("MuseConnect V2", str(e))
        tv.delete(*tv.get_children())
        state["items"].clear()
        run = v2.Run(items, parts, note=note.get(), publish=publish.get(), on_update=on_update, site=frame.site,
                     skip_done=skip_done.get(), audit=audit.get())
        state["run"] = run
        sid_ = frame.site["id"]
        from_list = picked["products"] and all(it.get("pid") for it in items) and len(items) == len(picked["products"])
        pl_ = {"parts": parts, "note": note.get(), "publish": publish.get(), "audit": audit.get()}
        pl_.update({"from": d_from.get().strip(), "to": d_to.get().strip()} if from_list else {"inputs": [it["input"] for it in items]})
        v2.active_save(sid_, pl_)
        run.on_finish = lambda: v2.active_clear(sid_)
        for it in items:
            on_update(it)
        run.start()
        status.set(f"{frame.site.get('name')}: V2 đang chạy {len(items)} sản phẩm ({run.workers} luồng). Báo cáo: {run.report}")

    def stop():
        if state["run"]:
            state["run"].stop.set()
            v2.active_clear(frame.site["id"])
            status.set(f"{frame.site.get('name')}: đã yêu cầu dừng (bước đang chạy dừng sau khi Muse trả lời).")

    def open_report():
        if state["run"] and os.name == "nt":
            os.startfile(str(state["run"].report))

    def open_skills():
        d = v2.open_skills_for_edit()
        if os.name == "nt":
            os.startfile(str(d))
        status.set(f"Bộ skill V2 đang dùng: {d}. Sửa tệp .md ở đây, lượt chạy sau dùng bản mới.")

    r4 = ttk.Frame(frame)
    r4.pack(fill="x", pady=(4, 4))
    for label, fn in (("Chạy V2", start), ("Dừng", stop), ("Mở báo cáo", open_report), ("Mở thư mục skill", open_skills)):
        ttk.Button(r4, text=label, command=fn).pack(side="left", padx=(0, 6))
    ttk.Label(r4, textvariable=summary, foreground="#0a5").pack(side="left", padx=8)
    ttk.Label(r4, text="Bấm đúp một ô để mở link.", foreground="#555").pack(side="right")
    sb.pack(side="right", fill="y")
    tv.pack(fill="both", expand=True)
    frame.on_update = on_update

    def start_remote(pl):
        """Lượt chạy gửi từ ngoài (lệnh v2 --trong-cua-so): điền form, lấy danh sách, rồi bấm Chạy V2 như người dùng."""
        if running():
            status.set(f"{frame.site.get('name')}: đang có lượt chạy, bỏ qua yêu cầu mới.")
            return
        for p_, v_ in part_vars.items():
            v_.set(p_ in (pl.get("parts") or ["anh1", "anh2", "anh3"]))
        publish.set(pl.get("publish", True))
        skip_done.set(pl.get("skip_done", True))
        audit.set(pl.get("audit", True))
        note.delete(0, "end")
        note.insert(0, pl.get("note", ""))
        box.delete("1.0", "end")
        box.insert("1.0", "\n".join(pl.get("inputs") or []))
        nb.select(frame)
        if pl.get("from") and pl.get("to"):
            d_from.delete(0, "end")
            d_from.insert(0, pl["from"])
            d_to.delete(0, "end")
            d_to.insert(0, pl["to"])
            a, b = pl["from"], pl["to"]

            def work():
                try:
                    ps = v2.list_products(frame.site, a, b)
                except Exception as e:
                    err = str(e)
                    return root.after(0, lambda: status.set(f"Không lấy được danh sách: {err}"))

                def go():
                    picked["products"] = ps
                    old = box.get("1.0", "end").strip()
                    box.delete("1.0", "end")
                    box.insert("1.0", "\n".join(([old] if old else []) + [p.get("permalink") or str(p["id"]) for p in ps]))
                    start()
                root.after(0, go)

            threading.Thread(target=work, daemon=True).start()
        else:
            start()

    v2.REMOTE[site["id"]] = lambda pl: root.after(0, lambda: start_remote(pl))
    return frame


def build_settings_tab(root, nb, status, rebuild):
    from tkinter import messagebox, ttk
    frame = ttk.Frame(nb, padding=8)
    ttk.Label(frame, text="Danh sách web. Mật khẩu ứng dụng được mã hoá bằng Windows (DPAPI), chỉ tài khoản Windows này đọc được. "
              "Web kidohomes.vn lấy thông tin từ .env của project.", wraplength=900, foreground="#555").pack(anchor="w")
    cols = ("name", "public", "api", "wc", "user", "pwd")
    tv = ttk.Treeview(frame, columns=cols, show="headings", height=5, style="V2.Treeview")
    for c, t, w in zip(cols, ("Tên", "Địa chỉ công khai", "WordPress gốc", "Khoá Woo", "User", "Mật khẩu ƯD"), (130, 190, 230, 90, 120, 100)):
        tv.heading(c, text=t)
        tv.column(c, width=w, stretch=c in ("public", "api"))
    tv.pack(fill="x", pady=6)
    form = ttk.Frame(frame)
    form.pack(fill="x")
    fields = {}
    for r, (key, label, hint) in enumerate((
            ("name", "Tên hiển thị", "vd. inaxvietnam.vn"),
            ("public_url", "Địa chỉ công khai", "vd. https://inaxvietnam.vn"),
            ("api_url", "Địa chỉ WordPress gốc", "nơi có /wp-json, vd. https://xxxx.inaxvietnam.vn"),
            ("wc_key", "Mã khách hàng (Woo)", "ck_…  WooCommerce > Cài đặt > Nâng cao > REST API"),
            ("wc_secret", "Mã bí mật khách hàng", "cs_…  để trống = giữ mã đã lưu"),
            ("user", "User WordPress", "để tải ảnh lên thư viện media"),
            ("password", "Mật khẩu ứng dụng", "Hồ sơ người dùng > Mật khẩu ứng dụng; để trống = giữ"))):
        ttk.Label(form, text=label).grid(row=r, column=0, sticky="w", pady=2)
        e = ttk.Entry(form, width=60, show="•" if key in ("password", "wc_secret") else "")
        e.grid(row=r, column=1, sticky="we", padx=6, pady=2)
        ttk.Label(form, text=hint, foreground="#777").grid(row=r, column=2, sticky="w")
        fields[key] = e
    form.columnconfigure(1, weight=1)
    sel = {"id": None}

    def refresh():
        tv.delete(*tv.get_children())
        for x in load_sites():
            env = x.get("from_env")
            pwd = ".env" if env else ("đã lưu" if x.get("password") else "chưa có")
            wc = ".env" if env else ("đã lưu" if x.get("wc_key") and x.get("wc_secret") else "chưa có")
            tv.insert("", "end", iid=x["id"], values=(x.get("name"), x.get("public_url"), x.get("api_url") or (".env" if env else ""),
                                                      wc, x.get("user") or (".env" if env else ""), pwd))

    def on_select(_=None):
        s_ = tv.selection()
        if not s_:
            return
        x = get_site(s_[0])
        sel["id"] = x["id"]
        for k, e in fields.items():
            e.configure(state="normal")
            e.delete(0, "end")
            if k not in ("password", "wc_secret"):
                e.insert(0, x.get(k) or "")
            if x.get("from_env") and k in ("api_url", "user", "password", "wc_key", "wc_secret"):
                e.configure(state="disabled")

    tv.bind("<<TreeviewSelect>>", on_select)

    def new():
        sel["id"] = None
        tv.selection_remove(tv.selection())
        for e in fields.values():
            e.configure(state="normal")
            e.delete(0, "end")

    def save():
        vals = {k: e.get().strip() for k, e in fields.items()}
        if not vals["name"]:
            return messagebox.showinfo("Cài đặt web", "Cần tên web.")
        for k in ("public_url", "api_url"):
            if vals[k] and not vals[k].startswith("http"):
                vals[k] = "https://" + vals[k]
        sites = load_sites()
        x = next((s_ for s_ in sites if s_["id"] == sel["id"]), None)
        if not x:
            sid = slugify(vals["name"].split(".")[0]) or "web"
            while any(s_["id"] == sid for s_ in sites):
                sid += "-2"
            x = {"id": sid}
            sites.append(x)
        x["name"], x["public_url"] = vals["name"], vals["public_url"].rstrip("/")
        if not x.get("from_env"):
            x["api_url"], x["user"], x["wc_key"] = vals["api_url"].rstrip("/"), vals["user"], vals["wc_key"]
            if vals["wc_secret"]:
                x["wc_secret"] = encrypt_secret(vals["wc_secret"])
            if vals["password"]:
                x["password"] = encrypt_secret(vals["password"].replace(" ", "") if len(vals["password"].replace(" ", "")) == 24 else vals["password"])
        save_sites(sites)
        sel["id"] = x["id"]
        refresh()
        tv.selection_set(x["id"])
        rebuild()
        status.set(f"Đã lưu web {x['name']}.")

    def delete():
        if not sel["id"] or sel["id"] == "kidohomes":
            return messagebox.showinfo("Cài đặt web", "Chọn một web (không xoá được kidohomes.vn mặc định).")
        if messagebox.askyesno("Cài đặt web", "Xoá web này khỏi danh sách (kèm mật khẩu đã lưu)?"):
            save_sites([s_ for s_ in load_sites() if s_["id"] != sel["id"]])
            new()
            refresh()
            rebuild()

    def test():
        if not sel["id"]:
            return messagebox.showinfo("Cài đặt web", "Chọn hoặc lưu một web trước.")
        site = get_site(sel["id"])
        status.set(f"Đang kiểm tra kết nối {site.get('name')}…")

        def work():
            try:
                wp = WP(site)
                lines = []
                try:
                    ps = wp.req("GET", "/wp-json/wc/v3/products?per_page=1&_fields=id,permalink") or []
                    lines.append("✓ Sản phẩm WooCommerce đọc được" + (f" (vd. {ps[0]['permalink']})" if ps else ""))
                except MuseError as e1:
                    lines.append(f"✗ Sản phẩm WooCommerce: {e1}")
                try:
                    me = wp.req("GET", "/wp-json/wp/v2/users/me?_fields=name,capabilities&context=edit") or {}
                    can = me.get("capabilities") or {}
                    lines.append(f"✓ Mật khẩu ứng dụng: user '{me.get('name')}'"
                                 + (" có quyền tải ảnh" if can.get("upload_files") else " THIẾU quyền tải ảnh (upload_files)"))
                except MuseError as e2:
                    lines.append(f"✗ Tải ảnh (mật khẩu ứng dụng): {e2}")
                msg = f"{site.get('name')}:\n" + "\n".join(lines)
                root.after(0, lambda: (status.set(msg), messagebox.showinfo("Cài đặt web", msg)))
            except Exception as e:
                err = str(e)
                root.after(0, lambda: (status.set(f"Lỗi kết nối: {err}"), messagebox.showerror("Cài đặt web", f"Không kết nối được: {err}")))

        threading.Thread(target=work, daemon=True).start()

    bar = ttk.Frame(frame)
    bar.pack(fill="x", pady=8)
    for label, fn in (("Thêm web mới", new), ("Lưu", save), ("Xoá", delete), ("Kiểm tra kết nối", test)):
        ttk.Button(bar, text=label, command=fn).pack(side="left", padx=(0, 6))
    refresh()
    return frame


# ───────────────────────── CLI ─────────────────────────

def main():
    p = argparse.ArgumentParser(prog="MuseConnect", description="MuseConnect — gọi muse.ai từ Antigravity, trả JSON.")
    sub = p.add_subparsers(dest="cmd")

    def task_parser(name, help_):
        sp = sub.add_parser(name, help=help_)
        sp.add_argument("text", nargs="*")
        sp.add_argument("--prompt-file", help="Đọc nội dung yêu cầu từ tệp UTF-8 (tiện cho prompt dài, nhiều dòng)")
        sp.add_argument("--no-daemon", action="store_true", help="Không dùng bản MuseConnect đang chạy thường trực")
        sp.add_argument("--account", default="auto", help="Tên tài khoản hoặc 'auto'")
        sp.add_argument("--out", default="muse-output", help="Thư mục lưu JSON + ảnh")
        sp.add_argument("--images", type=int, default=0, help="content: số ảnh minh hoạ trong bài (0 = chỉ viết chữ)")
        sp.add_argument("--featured", action="store_true", help="content: tạo cả ảnh đại diện")
        sp.add_argument("--n", type=int, default=1, help="img: số ảnh mong muốn")
        sp.add_argument("--name", help="Tên tệp (slug) cho ảnh/JSON")
        sp.add_argument("--attach", action="append", metavar="TỆP", help="Đính kèm ảnh/tệp vào tin nhắn (lặp lại được), vd. ảnh gốc sản phẩm")
        sp.add_argument("--max-width", type=int, default=1000, help="Chiều rộng tối đa WebP (0 = giữ nguyên)")
        sp.add_argument("--thread", help="URL một cuộc chat có sẵn để tiếp tục")
        sp.add_argument("--raw", action="store_true", help="Gửi nguyên văn, không bọc prompt mẫu")
        sp.add_argument("--timeout", type=int, default=300)
        sp.add_argument("--show", action="store_true", help="Hiện cửa sổ trình duyệt")
        sp.add_argument("--wp-product", type=int, help="img: đăng ngay vào sản phẩm WooCommerce có ID này")
        sp.add_argument("--wp-position", type=int, default=1, help="img: 1 = ảnh đại diện, 2, 3... = thư viện ảnh")
        sp.add_argument("--wp-alt", help="img: alt của ảnh trên WP")
        sp.add_argument("--wp-post", choices=["draft", "publish"], help="content: đăng thành bài viết (nháp/đăng ngay)")
        return sp

    task_parser("content", "Viết bài -> JSON")
    task_parser("img", "Tạo ảnh -> WebP + JSON")
    task_parser("ask", "@muse-img / @muse-content / câu tự nhiên")
    sub.add_parser("ui", help="Giao diện quản lý tài khoản")
    sub.add_parser("serve", help="Chạy thường trực không giao diện (chế độ nhanh)")
    sub.add_parser("login", help="Đăng nhập một tài khoản").add_argument("name")
    sub.add_parser("accounts", help="Liệt kê tài khoản").add_argument("--check", action="store_true")
    sub.add_parser("default", help="Đặt tài khoản mặc định").add_argument("name")
    sub.add_parser("remove", help="Xoá tài khoản").add_argument("name")
    sub.add_parser("slots", help="Xem/đặt số luồng song song mỗi tài khoản").add_argument("n", nargs="?", type=int)
    sub.add_parser("v2-luong", help="V2: số sản phẩm mỗi tài khoản làm song song (đổi ngay khi đang chạy)").add_argument("n", type=int)
    sp = sub.add_parser("v2", help="V2: Muse tìm mã, tạo ảnh + nội dung theo skill; Python đăng và báo cáo")
    sp.add_argument("inputs", nargs="*", help="URL sản phẩm, mã, hoặc một tệp CSV")
    sp.add_argument("--parts", default="anh1,anh2,anh3", help="anh1,anh2,anh3,ban-ve,noi-dung")
    sp.add_argument("--note", help="Yêu cầu thêm gửi Muse")
    sp.add_argument("--no-post", action="store_true", help="Chỉ tạo, không đăng WordPress")
    sp.add_argument("--site", default="kidohomes", help="id web trong Cài đặt web (sites.json)")
    sp.add_argument("--tu-ngay", help="Lấy sản phẩm đăng từ ngày (YYYY-MM-DD)")
    sp.add_argument("--den-ngay", help="... đến ngày (YYYY-MM-DD)")
    sp.add_argument("--lam-lai", action="store_true", help="Làm lại cả phần đã đăng ở lượt trước")
    sp.add_argument("--khong-audit", action="store_true", help="Không audit ảnh/bản vẽ có sẵn (tạo mới tất cả)")
    sp.add_argument("--trong-cua-so", action="store_true", help="Đưa lượt chạy vào tab của web trong cửa sổ MuseConnect")
    sp = sub.add_parser("batch", help="Chạy song song nhiều việc từ tệp JSON")
    sp.add_argument("file", help="Tệp JSON: danh sách việc")
    sp.add_argument("--out", default="muse-output", help="Thư mục kết quả mặc định")
    sp.add_argument("--full", action="store_true", help="In đầy đủ kết quả (mặc định in bản gọn)")
    sp = sub.add_parser("inspect", help="Chẩn đoán DOM muse.ai")
    sp.add_argument("--account", default="auto")
    sp.add_argument("--thread")
    sp.add_argument("--show", action="store_true")
    args = p.parse_args()
    if not args.cmd:
        hide_own_console()
        args.cmd = "ui"
    if args.cmd in ("ui", "serve"):
        start_file_log()

    try:
        if args.cmd in ("content", "img", "ask"):
            text = " ".join(args.text)
            if args.prompt_file:
                text = (text + "\n" + Path(args.prompt_file).read_text(encoding="utf-8-sig")).strip()
            kind, text = route(text) if args.cmd == "ask" else (args.cmd, text)
            result = None
            if not args.no_daemon and not args.show and daemon_alive():
                opts = {k: getattr(args, k) for k in TASK_DEFAULTS}
                opts["out"] = str(Path(args.out).resolve())
                opts["attach"] = [str(Path(f).resolve()) for f in (args.attach or [])]
                log("Chuyển việc cho MuseConnect đang chạy thường trực (chế độ nhanh)")
                result = daemon_request("/run", {"kind": kind, "text": text, "opts": opts}, timeout=args.timeout * 5 + 120)
            if result is None:
                result = run_task(kind, text, args)
            elif not result.get("meta", {}).get("ok"):
                emit(result)
                sys.exit(1)
            wp_opt = ({"product": args.wp_product, "position": args.wp_position, "alt": args.wp_alt} if args.wp_product
                      else {"status": args.wp_post} if args.wp_post else None)
            result = wp_publish(result, wp_opt)
        else:
            if args.cmd == "serve":
                Daemon().prewarm()
                log(f"Đang chạy thường trực ở cổng {PORT}. Ctrl+C để dừng.")
                while True:
                    time.sleep(3600)
            result = {"ui": cmd_ui, "login": cmd_login, "accounts": cmd_accounts, "default": cmd_default,
                      "remove": cmd_remove, "inspect": cmd_inspect, "batch": cmd_batch,
                      "v2": lambda a: v2mod().cmd_v2(a),
                      "v2-luong": lambda a: daemon_request(f"/v2pool?n={a.n}", text="", timeout=30) or v2mod().pool_set_per(a.n),
                      "slots": lambda a: {"meta": {"ok": True}, "slots": set_slots(a.n) if a.n else get_slots()}}[args.cmd](args)
        code = 0 if not isinstance(result, dict) or result.get("meta", {}).get("ok", True) else 1
    except Exception as e:  # MuseError, lỗi Playwright, mạng...
        result, code = error_result(e), 1
    if result is not None:
        emit(result)
    sys.exit(code)


if __name__ == "__main__":
    main()
