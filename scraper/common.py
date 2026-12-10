"""Wspólne narzędzia: HTTP, ścieżki, zapis JSON, dni robocze z polskimi świętami."""
import datetime as dt, hashlib, io, json, re, time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = ROOT / "_cache"          # pobrane pliki (poza gitem; w Actions trzymane w cache)
TEXT = DATA / "teksty"            # wyciągnięty tekst dokumentów (w gicie, do analizy i historii zmian)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 refundacje-monitor"

S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "pl,en;q=0.8"})


def get(url, tries=4, **kw):
    last = None
    for i in range(tries):
        try:
            r = S.get(url, timeout=kw.pop("timeout", 60), **kw)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
            if r.status_code in (403, 404, 410):
                break
        except requests.RequestException as e:
            last = repr(e)
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def soup(url):
    from bs4 import BeautifulSoup
    r = get(url)
    r.encoding = r.apparent_encoding if not r.encoding or r.encoding.lower() == "iso-8859-1" else r.encoding
    return BeautifulSoup(r.text, "lxml")


def sha(b: bytes):
    return hashlib.sha256(b).hexdigest()


def fetch_file(url, max_mb=200):
    """Pobiera plik do _cache (po sha URL); zwraca (bajty, sha_treści)."""
    CACHE.mkdir(exist_ok=True)
    key = hashlib.sha1(url.encode()).hexdigest()
    p = CACHE / key
    if p.exists():
        b = p.read_bytes()
        return b, sha(b)
    r = get(url, stream=True, timeout=180)
    buf = io.BytesIO()
    for chunk in r.iter_content(1 << 16):
        buf.write(chunk)
        if buf.tell() > max_mb * 1e6:
            raise RuntimeError(f"{url}: plik > {max_mb} MB")
    b = buf.getvalue()
    p.write_bytes(b)
    return b, sha(b)


def pdf_text(b: bytes, max_pages=None):
    from pypdf import PdfReader
    try:
        rd = PdfReader(io.BytesIO(b))
        pages = rd.pages if max_pages is None else rd.pages[:max_pages]
        return "\n".join((pg.extract_text() or "") for pg in pages)
    except Exception as e:
        return f"[błąd odczytu PDF: {e!r}]"


def docx_text(b: bytes):
    import docx
    d = docx.Document(io.BytesIO(b))
    out = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            out.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(out)


def any_text(b: bytes, name="", max_pages=None):
    n = name.lower()
    if b[:4] == b"%PDF" or n.endswith(".pdf"):
        return pdf_text(b, max_pages)
    if b[:2] == b"PK" and (n.endswith(".docx") or b"word/" in b[:2000]):
        try:
            return docx_text(b)
        except Exception:
            return ""
    return ""


def load(p, default=None):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def norm(s):
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


# ---------- daty ----------
PL_MON = {"stycz": 1, "lut": 2, "mar": 3, "kwie": 4, "maj": 5, "maja": 5, "czerw": 6, "lip": 7, "sierp": 8, "wrze": 9, "paźdz": 10, "pazdz": 10, "listop": 11, "grud": 12}


def pl_month(word):
    w = word.lower()
    for k, v in sorted(PL_MON.items(), key=lambda kv: -len(kv[0])):
        if w.startswith(k):
            return v
    return None


def parse_date(s):
    """dd.mm.yyyy / yyyy-mm-dd / '16 września 2026' -> date."""
    if not s:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s)
    if m:
        return dt.date(int(m[3]), int(m[2]), int(m[1]))
    m = re.search(r"(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})", s, re.I)
    if m and pl_month(m[2]):
        return dt.date(int(m[3]), pl_month(m[2]), int(m[1]))
    return None


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mo = (h + l - 7 * m + 114) // 31
    da = (h + l - 7 * m + 114) % 31 + 1
    return dt.date(y, mo, da)


def holidays(y):
    e = easter(y)
    h = {dt.date(y, 1, 1), dt.date(y, 1, 6), dt.date(y, 5, 1), dt.date(y, 5, 3), dt.date(y, 8, 15), dt.date(y, 11, 1),
         dt.date(y, 11, 11), dt.date(y, 12, 25), dt.date(y, 12, 26), e, e + dt.timedelta(days=1), e + dt.timedelta(days=49),
         e + dt.timedelta(days=60)}
    if y >= 2025:
        h.add(dt.date(y, 12, 24))  # Wigilia – dzień wolny od 2025 r.
    return h


def is_workday(d):
    return d.weekday() < 5 and d not in holidays(d.year)


def minus_workdays(d, n):
    while n > 0:
        d -= dt.timedelta(days=1)
        if is_workday(d):
            n -= 1
    return d


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    import calendar
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))
