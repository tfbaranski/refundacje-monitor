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
    ("BUDZET", "Limit wydatków / ograniczenie wpływu na budżet", "cena", [r"limit\w*\s+(?:\w+\s+){0,2}wydatk\w*", r"(?:ogranicz|zmniejsz)\w*\s+(?:\w+\s+){0,3}(?:wpływ\w*|obciążeni\w*)\s+(?:\w+\s+){0,3}budżet\w*"]),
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
    ("MONITOROWANIE", "Monitorowanie / rejestr efektów leczenia", "program", [r"\bmonitorowa\w*", r"\brejestr\w*", r"system\w* monitorowania programów lekowych|SMPT"]),
    ("OSRODKI", "Wymagania dla ośrodków (doświadczenie, referencyjność)", "program", [r"ośrod\w*\s+(?:\w+\s+){0,3}(?:referencyjn\w*|doświadczen\w*|wyspecjalizowan\w*)"]),
    ("DAWKOWANIE", "Dawkowanie / sposób podania", "program", [r"dawkowani\w*", r"sposob\w* podania"]),
]

# Powody (uzasadnienie rozstrzygnięcia) – z akapitu „Uwzględniając…” / podsumowania stanowiska
POWODY = [
    ("P_DOWODY", "Ograniczone / niepewne dowody kliniczne", "-",
     [r"ograniczon\w*\s+(?:\w+\s+){0,3}(?:dowod\w*|jakoś\w*|wiarygodnoś\w*)", r"niepewnoś\w*", r"niedojrzał\w*", r"brak\w*\s+(?:\w+\s+){0,3}(?:dowodów|danych|badań)"]),
    ("P_KORZYSC", "Wykazana korzyść kliniczna", "+",
     [r"(?:wykazan\w*|udowodnion\w*|istotn\w*)\s+(?:\w+\s+){0,4}(?:korzyś\w*|przewag\w*|skuteczno\w*|wydłużeni\w*)", r"korzystn\w*\s+(?:\w+\s+){0,2}(?:wynik\w*|profil\w*)"]),
    ("P_NIEEFEKT", "Brak efektywności kosztowej (ICER/ICUR powyżej progu)", "-",
     [r"(?:ICER|ICUR)\w*\s+(?:\w+\s+){0,6}powyżej\s+progu", r"brak\w*\s+efektywności\s+kosztowej", r"nieefektywn\w*\s+kosztow\w*", r"przekracza\w*\s+(?:\w+\s+){0,3}próg"]),
    ("P_EFEKT", "Technologia efektywna kosztowo / tańsza", "+",
     [r"(?:ICER|ICUR)\w*\s+(?:\w+\s+){0,6}poniżej\s+progu", r"efektywn\w*\s+kosztow\w*", r"niższ\w*\s+koszt\w*", r"oszczędnoś\w*", r"dominuj\w*"]),
    ("P_BUDZET", "Wysoki wpływ na budżet płatnika", "-",
     [r"(?:wysok\w*|znaczn\w*|istotn\w*)\s+(?:\w+\s+){0,3}(?:wpływ\w*|wzrost\w*|obciążeni\w*)\s+(?:\w+\s+){0,3}(?:budżet\w*|wydatk\w*)"]),
    ("P_BUDZET_OK", "Brak dodatkowego obciążenia budżetu", "+",
     [r"bez\s+(?:dodatniego\s+|dodatkowego\s+)?wpływu\s+na\s+budżet", r"(?:oszczędnoś|zmniejszeni)\w*\s+(?:\w+\s+){0,3}wydatk\w*"]),
    ("P_POTRZEBA", "Niezaspokojona potrzeba / brak alternatyw", "+",
     [r"niezaspokojon\w*\s+potrzeb\w*", r"brak\w*\s+(?:\w+\s+){0,3}(?:alternatyw\w*|opcji\s+terapeutycznych)", r"poszerzeni\w*\s+(?:\w+\s+){0,2}(?:wachlarza|możliwości|opcji)", r"chorob\w*\s+rzadk\w*|ultrarzadk\w*"]),
    ("P_KOMPARATOR", "Zastrzeżenia do komparatorów / porównań", "-",
     [r"nieuwzględnieni\w*\s+(?:\w+\s+){0,4}komparator\w*", r"porównani\w*\s+pośredni\w*", r"brak\w*\s+(?:\w+\s+){0,3}porównania\s+bezpośredniego"]),
    ("P_RP", "Zgodnie ze stanowiskiem Rady Przejrzystości", "0", [r"(?:przychylając|zgodnie)\w*\s+(?:się\s+)?(?:do|ze)\s+(?:\w+\s+){0,2}stanowisk\w*\s+Rady"]),
    ("P_RP_ROZNE", "Odmiennie niż Rada Przejrzystości", "0", [r"(?:nie\s+przychylając|odmienn\w*|wbrew)\s+(?:\w+\s+){0,4}stanowisk\w*\s+Rady"]),
]

WYNIK_REK = [
    ("negatywna", [r"nie\s+rekomenduje", r"uznaje\s+(?:\w+\s+){0,14}za\s+niezasadne", r"nie\s+jest\s+zasadne", r"negatywn\w*\s+rekomendacj"]),
    ("warunkowa", [r"rekomenduje\s+(?:\w+\s+){0,30}?pod\s+warunkiem", r"pod\s+warunkiem\s+(?:\w+\s+){0,6}(?:obniż|pogłęb|zmian|zapewn|osiągn)"]),
    ("pozytywna", [r"rekomenduje\s+(?:objęcie|objęci|finansowanie|refundacj|zasadność|utrzymanie|wydanie|wydawani)", r"uznaje\s+(?:\w+\s+){0,14}za\s+zasadne",
                   r"Prezes\s+Agencji\s+rekomenduje", r"pozytywn\w*\s+rekomendacj"]),
]
WYNIK_SRP = [
    ("negatywne", [r"(?:uważa|uznaje)\s+(?:\w+\s+){0,14}za\s+niezasadne", r"negatywn\w*\s+opini", r"nie\s+(?:jest\s+)?zasadne"]),
    ("warunkowe", [r"(?:uważa|uznaje)\s+za\s+zasadne\s+(?:\w+\s+){0,40}?pod\s+warunkiem"]),
    ("pozytywne", [r"(?:uważa|uznaje)\s+(?:\w+\s+){0,14}za\s+zasadne", r"pozytywn\w*\s+opini"]),
]


def _flat(t):
    return re.sub(r"\s+", " ", t or "")


def _head(text, n=4000):
    """Część decyzyjna (przed „Uzasadnienie”), żeby uzasadnienie nie myliło wyniku."""
    t = _flat(text)
    i = re.search(r"\bUzasadnienie\b", t)
    return t[: i.start()] if i and i.start() > 150 else t[:n]


def _conclusion(text):
    """Akapit podsumowujący: „Uwzględniając …” (rekomendacja) / „Rada … uważa …” (stanowisko) aż do „Przedmiot wniosku”."""
    t = _flat(text)
    m = re.search(r"(Uwzględniając|Biorąc pod uwagę|Mając na uwadze)", t)
    if not m:
        return ""
    end = re.search(r"Przedmiot wniosku|Problem zdrowotny|Opis wnioskowanej", t[m.start():])
    return t[m.start(): m.start() + (end.start() if end else 2500)]


def wynik(text, kind="REK"):
    zone = _head(text) + " " + _conclusion(text)[:1500]
    for lab, pats in (WYNIK_REK if kind == "REK" else WYNIK_SRP):
        for p in pats:
            if re.search(p, zone, re.I):
                return lab
    return None


def _sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.;:])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9•\-–])", t) if len(s.strip()) > 15]


ZAL_RX = r"pod warunkiem|\bwarunkiem\b|\bwarunk\w*\s+(?:refundacji|objęcia|finansowania|cenow\w*)|Prezes Agencji\s+(?:zaleca|zwraca|wskazuje|sugeruje)|Rada\s+(?:zaleca|zwraca|wskazuje|sugeruje|proponuje)|należy\s+(?:rozważyć|zapewnić|wprowadzić|doprecyzować|uzupełnić|zmodyfikować|ograniczyć|obniżyć|pogłębić)|konieczn\w+\s+(?:jest|będzie)\s+(?:obniżeni|zmian|pogłębieni|doprecyz|zapewnieni)"


def _match(zone_sents, table, kind):
    out, used = [], set()
    for kod, lab, grp, pats in table:
        if kod == "RSS" and "RSS_POGLEB" in used:
            continue
        for s in zone_sents:
            ms = [re.search(p, s, re.I) for p in pats]
            ms = [m for m in ms if m]
            if grp == "+":
                ms = [m for m in ms if not re.search(r"(?:\bbrak\w*|\bnie|\bbez)\s*$", s[max(0, m.start() - 25): m.start()], re.I)]
            if ms:
                out.append({"kod": kod, "etykieta": lab, "grupa": grp, "zdanie": s[:420], "warunek": bool(re.search(r"pod warunkiem", s, re.I)), "rodzaj": kind})
                used.add(kod)
                break
    return out


def zalecenia(text):
    """Warunki i zalecenia: część decyzyjna + zdania z „pod warunkiem / zaleca / należy …” (bez cytatów z wytycznych klinicznych)."""
    t = _flat(text)
    head = _sentences(_head(t, 3000))
    extra = [s for s in _sentences(t) if re.search(ZAL_RX, s, re.I) and not re.search(r"wytyczn|NICE|SMC|HAS\b|CADTH|IQWiG|G-BA", s)]
    return _match(head + extra, SLOWNIK, "zalecenie")


def powody(text):
    """Standaryzowane powody rozstrzygnięcia z akapitu podsumowującego."""
    c = _conclusion(text)
    if not c:
        c = _head(text, 2500)
    out = _match(_sentences(c), POWODY, "powod")
    if any(z["kod"] == "P_NIEEFEKT" for z in out):
        out = [z for z in out if z["kod"] != "P_EFEKT"]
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
