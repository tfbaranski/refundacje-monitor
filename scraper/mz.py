"""Ministerstwo Zdrowia (gov.pl/web/zdrowie): Komisja Ekonomiczna, obwieszczenia refundacyjne i ich projekty."""
import re
from urllib.parse import urljoin

from common import soup, norm, parse_date

GOV = "https://www.gov.pl"
KE_PAGES = {
    "harmonogram": "/web/zdrowie/harmonogramy-negocjacji-komisji-ekonomicznej",
    "raport": "/web/zdrowie/raporty-z-posiedzen-komisji-ekonomicznej",
    "uchwaly_negatywne": "/web/zdrowie/protokoly-uchwal-negatywnych",
}
OBW_LIST = "/web/zdrowie/obwieszczenia-ministra-zdrowia-lista-lekow-refundowanych"
PROJ_LIST = "/web/zdrowie/leki-refundowane"


def attachments(s):
    out = []
    for a in s.select("a.file-download, a[href*='/attachment/']"):
        href = urljoin(GOV, a["href"].split("?")[0])
        lines = [norm(x) for x in a.get_text("\n").split("\n") if norm(x)]
        name = lines[0] if lines else href
        fname = next((l for l in lines[1:] if re.search(r"\.\w{2,4}$", l)), "")
        if not any(o["url"] == href for o in out):
            out.append({"nazwa": name, "plik": fname.replace("​", ""), "url": href})
    return out


def _range_date(name):
    """'Harmonogram KE 7-9.12.2026 r.' / 'Raport z głosowań KE 03.12.2026' / '17-19 czerwiec 2024' -> (od, do)."""
    n = name.replace("​", "")
    m = re.search(r"(\d{1,2})\s*[-–]\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", n)
    if m:
        y, mo = int(m[4]), int(m[3])
        return f"{y}-{mo:02d}-{int(m[1]):02d}", f"{y}-{mo:02d}-{int(m[2]):02d}"
    m = re.search(r"(\d{1,2})\s*[-–]\s*(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})", n, re.I)
    if m:
        d1 = parse_date(f"{m[1]} {m[3]} {m[4]}")
        d2 = parse_date(f"{m[2]} {m[3]} {m[4]}")
        if d1 and d2:
            return d1.isoformat(), d2.isoformat()
    m = re.search(r"(\d{2})(\d{2})(20\d{2})", n)  # 10112026
    d = parse_date(n) or (parse_date(f"{m[1]}.{m[2]}.{m[3]}") if m else None)
    return (d.isoformat(), d.isoformat()) if d else (None, None)


def ke_documents(min_year=2026):
    out = []
    for kind, path in KE_PAGES.items():
        s = soup(GOV + path)
        for a in attachments(s):
            od, do = _range_date(a["nazwa"] + " " + a["plik"])
            if od and int(od[:4]) < min_year:
                continue
            out.append({**a, "rodzaj": kind, "od": od, "do": do})
    return out


def _list_pages(path, rx, min_year=None, max_pages=40):
    """Lista na gov.pl jest stronicowana (?page=N, od najnowszych) – czytamy kolejne strony aż do min_year."""
    out = []
    for page in range(1, max_pages + 1):
        s = soup(GOV + path + (f"?page={page}" if page > 1 else ""))
        new, years = 0, []
        for a in s.select("main a, article a"):
            t = norm(a.get_text(" "))
            if re.search(rx, t, re.I):
                href = urljoin(GOV, a["href"].split("?")[0])
                if not any(o["url"] == href for o in out):
                    out.append({"tytul": t, "url": href})
                    new += 1
                    w = _wejscie(t)
                    if w:
                        years.append(int(w[:4]))
        if not new or (min_year and years and max(years) < min_year):
            break
    return out


def _wejscie(t):
    m = re.search(r"na\s+(\d{1,2}\s+\w+\s+\d{4})|w życie\s+(\d{1,2}\s+\w+\s+\d{4})", t)
    d = parse_date((m.group(1) or m.group(2)) if m else "")
    return d.isoformat() if d else None


def obwieszczenia(min_year=2026):
    """Obwieszczenia (finalne) i projekty: [{rodzaj, tytul, url, wejscie, zalaczniki}]"""
    out = []
    for rodzaj, path, rx in (("obwieszczenie", OBW_LIST, r"^Obwieszczenie Ministra Zdrowia"),
                             ("projekt", PROJ_LIST, r"^Projekt obwieszczenia")):
        for it in _list_pages(path, rx, min_year):
            w = _wejscie(it["tytul"])
            if not w or int(w[:4]) < min_year:
                continue
            s = soup(it["url"])
            art = s.select_one("article") or s
            pub = None
            m = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", norm(art.get_text(" "))[:600])
            if m:
                pub = parse_date(m.group(1)).isoformat()
            out.append({"rodzaj": rodzaj, "tytul": it["tytul"], "url": it["url"], "wejscie": w, "publikacja": pub,
                        "zmieniajace": bool(re.search(r"zmieniaj|sprostowanie", it["tytul"], re.I)),
                        "zalaczniki": attachments(art)})
    return out
