"""Słownik standardowych zaleceń Prezesa AOTMiT / Rady Przejrzystości i klasyfikacja wyników.

Każde zalecenie: kod, etykieta, grupa, wzorce (regex, bez rozróżniania wielkości liter).
Dopasowanie zwraca kod + zdanie źródłowe, żeby było widać, skąd wzięła się etykieta.
Słownik jest celowo prosty i jawny – rozbudowujemy go po przeglądzie kolejnych rekomendacji.
"""
import re

SLOWNIK = [
    # --- warunki cenowe / finansowe ---
    ("CENA", "Obniżenie ceny / kosztu terapii", "cena",
     [r"obniż\w*\s+(?:\w+\s+){0,3}(?:cen\w*|koszt\w*)", r"redukcj\w*\s+(?:\w+\s+){0,3}(?:cen\w*|koszt\w*)", r"obniżeni\w* ceny"]),
    ("RSS_POGLEB", "Pogłębienie / zmiana instrumentu dzielenia ryzyka", "cena",
     [r"(?:pogłębi\w*|zwiększ\w*|zmian\w*|modyfikac\w*|rozszerz\w*|popraw\w*)\s+(?:\w+\s+){0,4}(?:instrument\w*\s+dzielenia\s+ryzyka|RSS)",
      r"(?:instrument\w*\s+dzielenia\s+ryzyka|RSS)\s+(?:\w+\s+){0,6}(?:pogłębi\w*|zwiększ\w*|korzystniejsz\w*)"]),
    ("RSS", "Instrument dzielenia ryzyka (RSS)", "cena", [r"instrument\w*\s+dzielenia\s+ryzyka", r"\bRSS\b"]),
    ("EFEKT_KOSZT", "Osiągnięcie efektywności kosztowej (ICER poniżej progu)", "cena",
     [r"(?:ICER|ICUR|współczynnik\w* kosztów?-?\s*użyteczności)\s+(?:\w+\s+){0,8}(?:prog\w*|próg)", r"efektywn\w* kosztow\w*", r"opłacaln\w*"]),
    ("BUDZET", "Ograniczenie wpływu na budżet płatnika", "cena", [r"wpływ\w* na budżet", r"obciążeni\w* budżet\w*", r"limit\w* wydatków"]),
    ("GRUPA_LIM", "Grupa limitowa (wspólna / odrębna)", "cena", [r"(?:wspóln|odrębn)\w*\s+grup\w*\s+limitow\w*", r"grup\w*\s+limitow\w*"]),
    ("ODPLATNOSC", "Poziom odpłatności / kategoria dostępności", "cena", [r"poziom\w*\s+odpłatności", r"odpłatnoś\w*", r"kategori\w*\s+dostępności"]),
    # --- program lekowy / populacja ---
    ("PROGRAM_ZMIANA", "Zmiany w zapisach programu lekowego", "program",
     [r"(?:zmian\w*|modyfikac\w*|doprecyzow\w*|uzupełni\w*|korekt\w*)\s+(?:\w+\s+){0,5}(?:zapis\w*|opis\w*)\s+(?:\w+\s+){0,3}program\w*",
      r"(?:zapis\w*|opis\w*)\s+programu\s+lekowego\s+(?:\w+\s+){0,4}(?:zmian|doprecyz|modyfik)\w*"]),
    ("KRYT_KWAL", "Doprecyzowanie kryteriów kwalifikacji", "program", [r"kryteri\w*\s+(?:\w+\s+){0,2}kwalifikacji", r"kryteri\w*\s+włączenia"]),
    ("KRYT_ZAK", "Kryteria wyłączenia / zakończenia leczenia", "program", [r"kryteri\w*\s+(?:\w+\s+){0,2}(?:wyłączenia|zakończenia|przerwania)"]),
    ("POPULACJA", "Ograniczenie populacji docelowej", "program",
     [r"ogranicz\w*\s+(?:\w+\s+){0,4}(?:populacj\w*|do pacjentów|wskazani\w*|grup\w* pacjentów)", r"zawężeni\w*\s+(?:\w+\s+){0,3}populacj\w*", r"subpopulacj\w*"]),
    ("CZAS_TERAPII", "Ograniczenie czasu / monitorowanie odpowiedzi na leczenie", "program",
     [r"(?:czas\w*|okres\w*)\s+(?:\w+\s+){0,2}(?:leczenia|terapii)", r"ocen\w*\s+(?:\w+\s+){0,3}odpowiedzi\s+na\s+leczenie"]),
    ("MONITOROWANIE", "Monitorowanie / rejestr efektów leczenia", "program", [r"monitorowa\w*", r"rejestr\w*", r"system\w* monitorowania programów lekowych|SMPT"]),
    ("OSRODKI", "Wymagania dla ośrodków (doświadczenie, referencyjność)", "program", [r"ośrod\w*\s+(?:\w+\s+){0,3}(?:referencyjn\w*|doświadczen\w*|wyspecjalizowan\w*)"]),
    ("DAWKOWANIE", "Dawkowanie / sposób podania", "program", [r"dawkowani\w*", r"sposob\w* podania"]),
    # --- dowody ---
    ("DOWODY", "Niepewność / słabe dowody, potrzeba danych", "dowody",
     [r"niepewnoś\w*", r"niedojrzał\w*\s+dan\w*", r"brak\w*\s+(?:\w+\s+){0,2}(?:dowodów|danych)", r"ograniczon\w*\s+(?:\w+\s+){0,2}(?:wiarygodnoś\w*|jakoś\w* dowod\w*)"]),
    ("KOMPARATOR", "Uwagi do komparatora", "dowody", [r"komparator\w*", r"porówna\w*\s+(?:\w+\s+){0,3}bezpośredni\w*"]),
]

WYNIK_REK = [
    ("negatywna", [r"nie\s+rekomenduje", r"uznaje\s+za\s+niezasadne", r"nie\s+jest\s+zasadne", r"negatywn\w*\s+rekomendacj"]),
    ("warunkowa", [r"rekomenduje\s+(?:\w+\s+){0,30}?pod\s+warunkiem", r"pod\s+warunkiem\s+(?:\w+\s+){0,6}(?:obniż|pogłęb|zmian|zapewn|osiągn)"]),
    ("pozytywna", [r"rekomenduje\s+(?:objęcie|objęci|finansowanie|refundacj|zasadność|utrzymanie|wydanie)", r"uznaje\s+za\s+zasadne", r"pozytywn\w*\s+rekomendacj"]),
]
WYNIK_SRP = [
    ("negatywne", [r"uważa\s+za\s+niezasadne", r"uznaje\s+za\s+niezasadne", r"negatywn\w*\s+opini", r"nie\s+(?:jest\s+)?zasadne"]),
    ("warunkowe", [r"(?:uważa|uznaje)\s+za\s+zasadne\s+(?:\w+\s+){0,40}?pod\s+warunkiem"]),
    ("pozytywne", [r"(?:uważa|uznaje)\s+za\s+zasadne", r"pozytywn\w*\s+opini"]),
]


def _head(text, n=4000):
    """Część decyzyjna dokumentu (pierwsze akapity), żeby uzasadnienie nie myliło wyniku."""
    t = re.sub(r"\s+", " ", text or "")
    i = re.search(r"Uzasadnienie", t)
    return t[: i.start()] if i and i.start() > 200 else t[:n]


def wynik(text, kind="REK"):
    head = _head(text)
    for lab, pats in (WYNIK_REK if kind == "REK" else WYNIK_SRP):
        for p in pats:
            if re.search(p, head, re.I):
                return lab
    return None


def _sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9•\-–])", t) if len(s.strip()) > 15]


def zalecenia(text):
    """Zalecenia z części decyzyjnej i z fragmentów 'pod warunkiem' / 'zaleca' / 'należy' w całym tekście."""
    t = re.sub(r"\s+", " ", text or "")
    head = _head(t, 6000)
    zone = head + " " + " ".join(s for s in _sentences(t) if re.search(r"pod warunkiem|zaleca|należy|rekomend|konieczn|powinn", s, re.I))
    out, used = [], set()
    for kod, lab, grp, pats in SLOWNIK:
        if kod == "RSS" and "RSS_POGLEB" in used:
            continue
        for s in _sentences(zone):
            if any(re.search(p, s, re.I) for p in pats):
                out.append({"kod": kod, "etykieta": lab, "grupa": grp, "zdanie": s[:400],
                            "warunek": bool(re.search(r"pod warunkiem", s, re.I))})
                used.add(kod)
                break
    return out


def data_dokumentu(text, fallback_name=""):
    m = re.search(r"z\s+dnia\s+(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})", (text or "")[:3000], re.I)
    if m:
        return f"{m[1]} {m[2]} {m[3]}"
    m = re.search(r"(20\d{2})[ _.-](\d{2})[ _.-](\d{2})", fallback_name) or re.search(r"(?<!\d)(\d{2})(\d{2})(\d{2})[ ._]", fallback_name)
    if m and len(m[1]) == 4:
        return f"{m[3]}.{m[2]}.{m[1]}"
    if m:
        return f"{m[3]}.{m[2]}.20{m[1]}"
    return None
