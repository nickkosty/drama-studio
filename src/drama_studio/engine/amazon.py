"""Full Amazon reviews from the member's own SIGNED-IN browser (local only, free, no keys).

Amazon shows only ~8 review excerpts to signed-out visitors; the review pages (every star level, recent + helpful,
"Show more") need a signed-in account. A headless browser the agent drives is invisible to the member, so they can't
sign in there. The flow:

  1. open_signin()  launches a REAL, VISIBLE Chrome window on this computer (its own profile under
                    ~/.drama-studio/chrome-amazon, with a local DevTools port) on Amazon's sign-in page. The member
                    signs in there themselves (password + 2FA: the agent never types or sees them) and says "done".
                    The profile remembers the sign-in, so next time it is usually already signed in.
  2. pull()         drives that same window over the DevTools protocol: every star filter x (recent, helpful), clicks
                    "Show more" until the end or max_pages, de-duplicates by review id, writes reviews JSON.
  3. to_text()      reviews -> "N stars: title. body" paragraphs for research_product (or pass reviews_path).

Rules: one page action every ~1-2 s (a person's pace), stop at the first sign-in wall, never touch the cart or the
account. The window opens on the computer running drama-studio: a member working remotely (Screen Sharing from a
laptop) sees it in their remote session.
"""
import base64, json, os, pathlib, random, re, shutil, socket, struct, subprocess, sys, time, urllib.parse
import urllib.request

PORT = 9333
STARS = ("one_star", "two_star", "three_star", "four_star", "five_star")
SORTS = ("recent", "helpful")
EXTRACT = r"""(() => ({
 url: location.href,
 signin: !!document.querySelector('form[name=signIn], #ap_email, #ap_email_login, input[name=email]'),
 captcha: !!document.querySelector('form[action*="validateCaptcha"]'),
 more: !!document.querySelector('[data-hook=show-more-button]'),
 total: ((document.querySelector('[data-hook=cr-filter-info-review-rating-count]')||{}).innerText||'').trim(),
 revs: [...document.querySelectorAll('[data-hook=review]')].map(r=>({
   id: r.id,
   stars: ((r.querySelector('[data-hook*=review-star-rating]')||{}).innerText||'').trim(),
   title: ((r.querySelector('[data-hook=review-title]')||{}).innerText||'').trim(),
   date: ((r.querySelector('[data-hook=review-date]')||{}).innerText||'').trim(),
   variant: ((r.querySelector('[data-hook=format-strip]')||{}).innerText||'').trim(),
   helpful: ((r.querySelector('[data-hook=helpful-vote-statement]')||{}).innerText||'').trim(),
   body: ((r.querySelector('[data-hook=review-body]')||{}).innerText||'').trim()
 }))
}))()"""
CLICK_MORE = "(() => { const b = document.querySelector('[data-hook=show-more-button]'); if (b) { b.click(); return true } return false })()"


class AmazonError(Exception):
    pass


def asin(url_or_asin):
    s = str(url_or_asin or "").strip()
    if re.fullmatch(r"[A-Z0-9]{10}", s):
        return s
    m = re.search(r"/(?:dp|gp/product|product-reviews|gp/aw/d)/([A-Z0-9]{10})", s) or re.search(r"\b(B0[A-Z0-9]{8})\b", s)
    if not m:
        raise AmazonError(f"no ASIN in {s[:80]!r}: pass the product URL (…/dp/B0XXXXXXXX) or the 10-character ASIN")
    return m.group(1)


def is_amazon(url):
    return bool(re.search(r"(?:^|\.|//)amazon\.[a-z.]{2,6}/|^B0[A-Z0-9]{8}$|\ba\.co/", str(url or "")))


def domain(url):
    m = re.search(r"(amazon\.[a-z.]{2,6})", str(url or ""))
    return m.group(1) if m else "amazon.com"


def signin_url(dom="amazon.com", back=""):
    ret = back or f"https://www.{dom}/"
    return (f"https://www.{dom}/ap/signin?openid.return_to={urllib.parse.quote(ret, safe='')}"
            "&openid.identity=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select"
            "&openid.assoc_handle=usflex&openid.mode=checkid_setup"
            "&openid.claimed_id=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0%2Fidentifier_select"
            "&openid.ns=http%3A%2F%2Fspecs.openid.net%2Fauth%2F2.0")


def reviews_url(a, star, sort, dom="amazon.com"):
    return f"https://www.{dom}/product-reviews/{a}/?reviewerType=all_reviews&filterByStar={star}&sortBy={sort}"


def profile_dir():
    home = pathlib.Path(os.environ.get("DRAMA_STUDIO_HOME", "").strip() or "~/.drama-studio").expanduser()
    return home / "chrome-amazon"


# ---------------------------------------------------------------- the visible browser
def find_chrome():
    if sys.platform == "darwin":
        for app in ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser"):
            if pathlib.Path(f"/Applications/{app}.app").is_dir():
                return app
        return None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome"):
        p = shutil.which(name)
        if p:
            return p
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
        if pathlib.Path(p).is_file():
            return p
    return None


def devtools(port=PORT, timeout=2):
    """{Browser, webSocketDebuggerUrl...} of the Chrome on this port, or None."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json/version", timeout=timeout) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


def pages(port=PORT):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json", timeout=3) as r:
            return [t for t in json.loads(r.read()) if t.get("type") == "page"]
    except (OSError, ValueError):
        return []


def open_signin(port=PORT, dom="amazon.com", url="", launch=None):
    """Open a VISIBLE Chrome on Amazon's sign-in page (own profile + DevTools port on 127.0.0.1)."""
    target = url or signin_url(dom)
    if devtools(port):
        _new_tab(port, target)
        return {"opened": "new tab in the drama-studio Chrome window already open", "port": port, "url": target}
    chrome = find_chrome()
    if not chrome:
        raise AmazonError("no Chrome / Chromium / Edge found on this computer: install Google Chrome, or sign in to "
                          "Amazon in your own browser and paste the reviews as text")
    prof = profile_dir()
    prof.mkdir(parents=True, exist_ok=True)
    args = [f"--remote-debugging-port={int(port)}", "--remote-allow-origins=*", f"--user-data-dir={prof}",
            "--no-first-run", "--no-default-browser-check", target]
    cmd = (["open", "-na", chrome, "--args", *args] if sys.platform == "darwin" else [chrome, *args])
    (launch or (lambda c: subprocess.Popen(c, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           start_new_session=True)))(cmd)
    for _ in range(40):
        if devtools(port):
            break
        time.sleep(0.25)
    return {"opened": "a new visible Chrome window", "port": port, "url": target, "profile": str(prof),
            "browser": chrome, "devtools": bool(devtools(port))}


def _new_tab(port, url):
    req = urllib.request.Request(f"http://127.0.0.1:{int(port)}/json/new?{urllib.parse.quote(url, safe=':/?&=%')}",
                                 method="PUT")
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- a tiny DevTools client (stdlib websocket)
class WS:
    """Minimal RFC 6455 client: text frames, masking, fragmentation, ping/pong. Enough for DevTools on 127.0.0.1."""

    def __init__(self, url, timeout=30):
        u = urllib.parse.urlparse(url)
        if u.scheme != "ws" or u.hostname not in ("127.0.0.1", "localhost"):
            raise AmazonError("DevTools must be a local ws:// URL")
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (("?" + u.query) if u.query else "")
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
                          .encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise AmazonError("DevTools closed the connection during the handshake")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise AmazonError(f"DevTools refused the websocket: {head[:80]!r}")
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    @staticmethod
    def frame(payload, opcode=1):
        b = payload.encode() if isinstance(payload, str) else payload
        n, mask = len(b), os.urandom(4)
        hdr = bytes([0x80 | opcode])
        hdr += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536
                                                 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        return hdr + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(b))

    def send(self, text):
        self.sock.sendall(self.frame(text))

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise AmazonError("DevTools connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        msg = b""
        while True:
            b1, b2 = self._read(2)
            fin, op, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
            if op == 8:
                raise AmazonError("DevTools closed the connection")
            if op == 9:
                self.sock.sendall(self.frame(data, 10))
                continue
            if op in (0, 1, 2):
                msg += data
                if fin:
                    return msg.decode("utf-8", "replace")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Page:
    """One Chrome tab over DevTools: call(method, **params), eval(js) -> value, navigate(url)."""

    def __init__(self, ws_url):
        self.ws, self.mid = WS(ws_url), 0

    def call(self, method, **params):
        self.mid += 1
        my = self.mid
        self.ws.send(json.dumps({"id": my, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == my:
                if m.get("error"):
                    raise AmazonError(f"DevTools {method}: {m['error'].get('message')}")
                return m.get("result", {})

    def eval(self, expr):
        return self.call("Runtime.evaluate", expression=expr, returnByValue=True).get("result", {}).get("value")

    def navigate(self, url):
        return self.call("Page.navigate", url=url)

    def close(self):
        self.ws.close()


def connect(port=PORT):
    ps = pages(port)
    if not ps:
        raise AmazonError(f"no drama-studio Chrome window on port {port}: run amazon_reviews action=signin first")
    am = [p for p in ps if "amazon." in p.get("url", "")]
    return Page((am or ps)[0]["webSocketDebuggerUrl"])


# ---------------------------------------------------------------- the pull
def _wait_page(page, prev, sleep, tries=30, step=0.7):
    data = None
    for _ in range(tries):
        sleep(step)
        data = page.eval(EXTRACT)
        if data and (data.get("signin") or data.get("captcha")):
            return data
        if data and len(data.get("revs") or []) > prev and page.eval("document.readyState") == "complete":
            return data
    return data


def signed_in(page, a, dom="amazon.com", sleep=time.sleep):
    page.navigate(reviews_url(a, "five_star", "recent", dom))
    d = _wait_page(page, 0, sleep, tries=20)
    return bool(d) and not d.get("signin") and not d.get("captcha"), d


def pull(a, out, page=None, max_pages=10, dom="amazon.com", stars=STARS, sorts=SORTS, sleep=time.sleep,
         port=PORT, log=None):
    """Every star level x sort, 'Show more' up to max_pages each; dedupe by id; write `out` after every page (a stop
    keeps what was read). Returns a summary. Raises AmazonError('not signed in') at a sign-in wall on the first page."""
    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    own = page is None
    page = page or connect(port)
    seen = {}
    try:
        seen = {r["id"]: r for r in json.loads(out.read_text()) if r.get("id")}
    except (OSError, ValueError, TypeError):
        pass
    lines, walls = [], 0
    try:
        try:
            page.call("Page.enable")
        except AmazonError:
            pass
        for star in stars:
            for sort in sorts:
                page.navigate(reviews_url(a, star, sort, dom))
                prev = 0
                for p in range(1, int(max_pages) + 1):
                    d = _wait_page(page, prev, sleep)
                    if not d or d.get("signin") or d.get("captcha"):
                        walls += 1
                        lines.append(f"{star} {sort} p{p}: {'captcha' if d and d.get('captcha') else 'sign-in wall'}")
                        if not seen:
                            raise AmazonError("not signed in: Amazon shows the sign-in page. Ask the member to sign "
                                              "in in the drama-studio Chrome window (amazon_reviews action=signin), "
                                              "then pull again")
                        break
                    revs = d.get("revs") or []
                    if len(revs) <= prev:
                        lines.append(f"{star} {sort} p{p}: no more")
                        break
                    new = 0
                    for r in revs:
                        if r.get("id") and r["id"] not in seen:
                            r["filter"], r["sort"] = star, sort
                            seen[r["id"]] = r
                            new += 1
                    prev = len(revs)
                    lines.append(f"{star} {sort} p{p}: {len(revs)} shown, {new} new")
                    if log:
                        log(lines[-1])
                    out.write_text(json.dumps(list(seen.values()), indent=1))
                    if not d.get("more"):
                        break
                    sleep(random.uniform(0.8, 1.6))
                    page.eval(CLICK_MORE)
    finally:
        if own:
            page.close()
    rs = list(seen.values())
    out.write_text(json.dumps(rs, indent=1))
    return {"asin": a, "reviews": len(rs), "by_stars": star_split(rs), "out": str(out.resolve()), "log": lines,
            "walls": walls}


def stars_of(r):
    m = re.search(r"([\d.]+)\s*out of", str(r.get("stars") or ""))
    return int(float(m.group(1))) if m else None


def star_split(rs):
    out = {}
    for r in rs:
        k = stars_of(r)
        out[str(k) if k else "?"] = out.get(str(k) if k else "?", 0) + 1
    return dict(sorted(out.items()))


def to_text(rs):
    """Reviews -> research_product text: one paragraph each, the star rating first (its parser reads it)."""
    out = []
    for r in rs:
        k = stars_of(r)
        title = re.sub(r"^\s*[\d.]+ out of 5 stars\s*", "", str(r.get("title") or "")).strip()
        body = re.sub(r"\s+", " ", str(r.get("body") or "")).strip()
        if not body and not title:
            continue
        out.append((f"{k} stars: " if k else "") + (f"{title}. " if title else "") + body)
    return "\n\n".join(out)


def load(path):
    """A reviews file: amazon_reviews JSON ([{stars, title, body}...]) -> text; any other file is read as text."""
    p = pathlib.Path(path).expanduser()
    raw = p.read_text(encoding="utf-8", errors="ignore")
    try:
        d = json.loads(raw)
    except ValueError:
        return raw, None
    if isinstance(d, list) and d and isinstance(d[0], dict) and ("body" in d[0] or "title" in d[0]):
        return to_text(d), len(d)
    return raw, None
