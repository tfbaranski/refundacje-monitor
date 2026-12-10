"""BIP AOTMiT (bip.aotm.gov.pl): zlecenia MZ, protokoły Rady Przejrzystości.
www.aotm.gov.pl: plan pracy Rady Przejrzystości."""
import re, time
from urllib.parse import urljoin

from common import get, soup, norm, parse_date

BIP = "https://bip.aotm.gov.pl"
WWW = "https://www.aotm.gov.pl"

# typ dokumentu z katalogu w ścieżce pliku: /assets/files/zlecenia_mz/2026/079/<TYP>/...
DOC_TYPES = {"AW": "Analizy wnioskodawcy", "AWA": "Analiza weryfikacyjna AOTMiT", "UW": "Uwagi do analiz",
             "RPT": "Raport AOTMiT", "ORP": "Opinia Rady Przejrzystości", "SRP": "Stanowisko Rady Przejrzystości",
             "REK": "Rekomendacja Prezesa AOTMiT", "OPZ": "Opinia o programie", "ZLC": "Zlecenie MZ"}


def list_zlecenia(year):
    """Lista zleceń z danego roku: [{nr, lp, produkt, url}]."""
    out, seen, start = [], set(), 0
    while True:
        s = soup(f"{BIP}/zlecenia-mz-{year}?start={start}")
        rows = 0
        for tr in s.select("table tr"):
            tds = tr.find_all("td")
            if len(tds) < 2 or not re.fullmatch(r"\d+", norm(tds[0].get_text())):
                continue
            a = tr.find("a", href=re.compile(r"-zlc"))
            if not a:
                continue
            url = urljoin(BIP, a["href"].split("?")[0])
            lp = norm(tds[0].get_text())
            rows += 1
            if url in seen:
                continue
            seen.add(url)
            out.append({"nr": f"{lp}/{year}", "lp": int(lp), "produkt": norm(tds[1].get_text()), "url": url})
        if rows == 0:
            break
        start += 26
        time.sleep(0.5)
        if start > 2000:
            break
    return out


LABELS = [("produkt", r"Nazwa produktu"), ("wskazanie", r"^Wskazanie"), ("podstawa", r"Podstawa prawna"),
          ("znak", r"Znak pisma"), ("dotyczy", r"Zlecenie dotyczy"), ("AW", r"Analizy Wnioskodawcy"),
          ("AWA", r"Analiza Weryfikacyjna"), ("UW", r"Uwagi do Analiz"), ("termin_uwag", r"Termin zgłaszania uwag"),
          ("SRP", r"Stanowisk"), ("REK", r"Rekomendacj"), ("RPT", r"Raport"), ("ORP", r"Opini"), ("OPZ", r"program")]


def _label(txt):
    for k, rx in LABELS:
        if re.search(rx, txt, re.I):
            return k
    return "inne"


def zlecenie(url):
    """Karta zlecenia: pola opisowe + dokumenty + zgłaszający uwagi."""
    s = soup(url)
    m = s.select_one(".item-page") or s
    rec = {"url": url, "pola": {}, "dokumenty": [], "zglaszajacy": [], "awa_tytul": None, "awa_nr": None}
    pub = norm(m.select_one(".published").get_text(" ")) if m.select_one(".published") else ""
    for k, rx in (("utworzono", r"Utworzono:\s*([\d\-: ]+)"), ("poprawiono", r"Poprawiono:\s*([\d\-: ]+)")):
        mm = re.search(rx, pub)
        rec[k] = mm.group(1).strip() if mm else None
    cur = None
    for p in m.find_all(["p", "h3", "table", "div"], recursive=True):
        if p.name == "table":
            rows = [[norm(td.get_text(" ")) for td in tr.find_all(["td", "th"])] for tr in p.find_all("tr")]
            for r in rows:
                if len(r) >= 2 and r[0].startswith("Nr analizy"):
                    rec["awa_nr"] = r[1]
                elif len(r) >= 2 and r[0].startswith("Tytuł analizy"):
                    rec["awa_tytul"] = r[1]
                elif len(r) >= 2 and r[0] and not r[0].startswith(("Zgłaszający", "Rozpatrzone")) and ("Plik" in r[1] or len(r) >= 3):
                    rec["zglaszajacy"].append(r[0])
            continue
        if p.name == "div" and p.find(["p", "div", "table"]):
            continue
        strong = p.find("strong")
        if strong and norm(strong.get_text()).endswith(":"):
            lab = norm(strong.get_text())
            cur = _label(lab)
            rest = norm(p.get_text(" ").replace(strong.get_text(), ""))
            if rest:
                rec["pola"].setdefault(cur, []).append(rest)
        elif p.name == "p" and cur:
            t = norm(p.get_text(" "))
            if t and not p.find("a"):
                rec["pola"].setdefault(cur, []).append(t)
        for a in p.find_all("a", href=True):
            href = a["href"].split("?")[0]
            if "/assets/files/" not in href or "Dane_osobowe" in href:
                continue
            full = urljoin(BIP, href)
            mt = re.search(r"/zlecenia_mz/\d{4}/\d+/([A-Z]+)/", full)
            typ = mt.group(1) if mt else (cur if cur in DOC_TYPES else "inne")
            name = norm(a.get_text(" ")) or full.rsplit("/", 1)[-1]
            if typ == "UW" and name == "Plik PDF":
                continue  # pojedyncze uwagi – nie analizujemy
            if not any(d["url"] == full for d in rec["dokumenty"]):
                rec["dokumenty"].append({"typ": typ, "nazwa": name, "url": full})
    pola = {k: " ".join(v) for k, v in rec["pola"].items()}
    rec["pola"] = pola
    rec["data_wplyniecia"] = (parse_date(pola.get("znak", "").split(";")[-1]) or parse_date(pola.get("znak", "")))
    rec["data_wplyniecia"] = rec["data_wplyniecia"].isoformat() if rec["data_wplyniecia"] else None
    return rec


# ---------- Rada Przejrzystości ----------
def protokoly_rp():
    """[{nr, data, url}] – protokoły posiedzeń RP (bieżący rok i archiwum na tej stronie)."""
    s = soup(f"{BIP}/rada-przejrzystosci/3523-protokoly-rp")
    out = []
    for tr in s.select("table tr"):
        a = tr.find("a", href=re.compile(r"\.pdf", re.I))
        if not a:
            continue
        t = norm(tr.get_text(" "))
        m = re.search(r"nr\s*(\d+/\d{4}).*?(\d{2}\.\d{2}\.\d{4})", t)
        if not m:
            continue
        out.append({"nr": m.group(1), "data": parse_date(m.group(2)).isoformat(), "url": urljoin(BIP, a["href"].split("?")[0]), "opis": t})
    return out


def plan_rp():
    """Plan pracy RP (HTML): [{data, tekst, program}] – pozycje porządku z datą posiedzenia."""
    s = soup(f"{WWW}/plany-pracy-rady-przejrzystosci/")
    body = s.select_one("article") or s.select_one("main") or s.body
    out, cur = [], None
    for el in body.find_all(["p", "h2", "h3", "h4", "li", "strong"]):
        t = norm(el.get_text(" "))
        if not t:
            continue
        m = re.match(r"Posiedzenie\s+(\d{1,2}\.\d{1,2}\.\d{4})", t)
        if m:
            cur = parse_date(m.group(1)).isoformat()
            continue
        if not cur or el.name == "strong" or t.startswith("Problem decyzyjny"):
            if cur and t.startswith("Problem decyzyjny") and out and out[-1]["data"] == cur:
                out[-1]["problem"] = t.split(":", 1)[-1].strip()
            continue
        if len(t) < 15 or (out and out[-1]["tekst"] == t):
            continue
        pm = re.search(r"\b(B\.\d+(?:\.[A-Z]+)?)\.?\s", t + " ")
        out.append({"data": cur, "tekst": t, "program": pm.group(1) if pm else None})
    return out


def aktualnosci_rp(limit_pages=2):
    """Komunikaty o posiedzeniach RP (porządek obrad): [{tytul, url, data_posiedzenia}]."""
    out = []
    for pg in range(1, limit_pages + 1):
        try:
            s = soup(f"{WWW}/aktualnosci/" + (f"page/{pg}/" if pg > 1 else ""))
        except Exception:
            break
        for a in s.find_all("a", href=re.compile(r"posiedzenie-rady-przejrzystosci")):
            t = norm(a.get_text(" "))
            m = re.search(r"(\d+/\d{4}).*?(\d{2}\.\d{2}\.\d{4})", t)
            if m and not any(o["url"] == a["href"] for o in out):
                out.append({"nr": m.group(1), "data": parse_date(m.group(2)).isoformat(), "url": a["href"]})
    return out


def porzadek_obrad():
    """Porządek obrad RP z BIP (lista posiedzeń z tematami), jeśli dostępny jako tekst."""
    s = soup(f"{BIP}/rada-przejrzystosci/1034-porzadek-obrad-rady-przejrzystosci")
    m = s.select_one(".item-page") or s
    docs = [{"nazwa": norm(a.get_text(" ")), "url": urljoin(BIP, a["href"].split("?")[0])}
            for a in m.find_all("a", href=re.compile(r"\.(pdf|docx?)$", re.I))]
    return {"tekst": norm(m.get_text(" "))[:20000], "dokumenty": docs}
