"""Parser dokumentów Komisji Ekonomicznej (harmonogramy negocjacji, raporty z posiedzeń).

Tabela: L.p. | Rodzaj wniosku | Wnioskodawca | Metryka produktu (z GTIN) | Załącznik/wskazanie | [Uchwała Komisji]
Tekst z PDF łamie komórki na wiersze, więc pozycje dzielimy po numerze L.p. na początku wiersza,
a pola wyciągamy wzorcami (GTIN jest pewnym kluczem dopasowania do zlecenia MZ)."""
import re

ENTRY = re.compile(r"(?m)^\s*(\d{1,3})\.\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])")
LEGAL = r"(?:sp\.?\s*z\.?\s*o\.?\s*o\.?|S\.\s?A\.?|\bSAS\b|GmbH|B\.\s?V\.|\bBV\b|Ltd\.?|Limited|\bAG\b|Inc\.?|N\.\s?V\.|S\.r\.l\.?|A/S|ApS|\bSE\b|S\.L\.U?\.?|\bOy\b|\bAB\b|Kft\.?|sp\.\s*j\.|sp\.\s*k\.|S\.p\.A\.|d\.o\.o\.|s\.r\.o\.|Unlimited Company|DAC)"
COMP = re.compile(r"^\s*(.{2,100}?" + LEGAL + r")(?=\s)", re.I | re.S)
COMP2 = re.compile(r"^\s*(.{2,80}?(?:Pharmaceuticals|Pharma|Polska|Poland|Ireland|Europe|Laboratories|Healthcare))(?=\s)", re.I | re.S)
UCHWALA = [("pozytywna", r"Pozytywn\w*"), ("negatywna", r"Negatywn\w*"), ("ponowne negocjacje", r"Skierowan\w*\s+do\s+ponownych\s+negocjacji"),
           ("odroczono", r"Odroczon\w*"), ("wycofano", r"Wycofan\w*|Umorzon\w*"), ("zawieszono", r"Zawieszon\w*")]


def entries(text):
    t = text.replace("​", "")
    ms = list(ENTRY.finditer(t))
    out = []
    for i, m in enumerate(ms):
        body = t[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(t)]
        flat = re.sub(r"\s+", " ", body).strip()
        gt = [g.zfill(14) for g in re.findall(r"GTIN\s*:?\s*(0?\d{13})\b", flat)]
        if not gt:
            continue
        rm = re.match(r"(.+?\((?:art\.|art )[^)]*\))\s*", flat)
        rodzaj, rest = (rm.group(1), flat[rm.end():]) if rm else (flat.split(" ")[0], flat)
        cm = COMP.match(rest) or COMP2.match(rest)
        wn = re.sub(r"\s+", " ", cm.group(1)).strip() if cm and len(cm.group(1)) < 120 else None
        if wn:
            wn = re.sub(r"^.*?(?:pkt\.?\s*\d+\)?|podmiotu)\s+", "", wn) if re.search(r"pkt|podmiotu", wn) else wn
        prod = rest[cm.end():] if cm and wn else rest
        prod = prod[: prod.find("GTIN")].strip(" ,") if "GTIN" in prod else prod
        tail = re.split(r"GTIN\s*:?\s*0?\d{13}", flat)[-1].strip(" ,")
        uch = None
        for lab, rx in UCHWALA:
            mm = re.search(rx + r"[\w\s]*$", tail, re.I)
            if mm and mm.start() > len(tail) * 0.3:
                uch, tail = lab, tail[: mm.start()].strip()
                break
        pm = re.search(r"\bB\.\s?(\d+)(\.[A-Z]+)?\.?", tail)
        out.append({"lp": int(m.group(1)), "rodzaj": rodzaj, "wnioskodawca": wn, "produkt": prod[:200], "gtin": gt,
                    "wskazanie": tail[:300], "program": f"B.{pm.group(1)}{pm.group(2) or ''}" if pm else None, "uchwala": uch})
    return out
