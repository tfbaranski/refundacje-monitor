"""Składa data/procesy.json z danych scrapera i dopisuje zmiany do data/zmiany/<rrrr-mm>.json.

Reguły (ustalone z Tomaszem 2026-12-10):
- data złożenia wniosku = data wpłynięcia zlecenia MZ do AOTMiT minus 30 dni roboczych (polskie święta),
- docelowy horyzont procesu = 12 miesięcy od daty wniosku,
- wskazanie / program lekowy z dokumentów; gdy brak – szacunek albo wyraźne „nie da się oszacować”.
"""
import datetime as dt, json, os, re, sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
sys.path.insert(0, str(ROOT / "analysis"))
from common import DATA, load, save, norm, parse_date, minus_workdays, add_months  # noqa: E402
import zalecenia as Z  # noqa: E402
import ke as KE  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc)
TODAY = NOW.date()
PROGS = (load(DATA / "programy_lekowe.json", {}) or {}).get("programy", [])
PROG_BY_CODE = {p["code"]: p for p in PROGS}

ETAPY = [  # kolejność etapów procesu (status = najdalszy osiągnięty)
    ("wniosek", "Wniosek złożony (szac.)"),
    ("zlecenie", "Zlecenie MZ do AOTMiT"),
    ("awa", "Analiza weryfikacyjna AOTMiT"),
    ("rp_plan", "Zaplanowane na Radzie Przejrzystości"),
    ("srp", "Stanowisko Rady Przejrzystości"),
    ("rek", "Rekomendacja Prezesa AOTMiT"),
    ("ke", "Negocjacje z Komisją Ekonomiczną"),
    ("ke_wynik", "Uchwała Komisji Ekonomicznej"),
    ("projekt", "W projekcie obwieszczenia"),
    ("obwieszczenie", "Refundacja (obwieszczenie)"),
]
ETAP_IDX = {k: i for i, (k, _) in enumerate(ETAPY)}

COMPANY = re.compile(r"(Sp\.?\s*z\s*o\.?\s*o\.?|S\.?A\.?\b|GmbH|Ltd|Limited|B\.V\.|\bBV\b|Inc\.?|\bAG\b|S\.r\.l|N\.V\.|\bSE\b|ApS|A/S|Ireland|Pharma|Polska|Poland|sp\.k|Sp\.\s*j|\bLLC\b|Corporation|Laboratories|Healthcare|Biotech)", re.I)


def txt(rel):
    if not rel:
        return ""
    p = DATA / rel
    return p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""


def iso(d):
    return d.isoformat() if d else None


# ---------- produkt ----------
def produkty(s):
    """'Ultomiris, Ravulizumabum, Koncentrat..., GTIN: 0539..., Ultomiris, ...' -> marki, substancje, GTIN-y."""
    s = norm(s)
    gt = re.findall(r"\b0?\d{13}\b", s)
    parts = re.split(r",?\s*GTIN:?\s*0?\d{13}\s*,?\s*", s)
    brands, subs = [], []
    for p in parts:
        bits = [b.strip() for b in p.split(",") if b.strip()]
        if len(bits) >= 2:
            if bits[0] not in brands:
                brands.append(bits[0])
            if bits[1] not in subs:
                subs.append(bits[1])
    if not brands and s:
        brands = [s.split(",")[0].strip()]
    return brands, subs, sorted({g.zfill(14) for g in gt})


def typ_zlecenia(podstawa, gtins, dotyczy):
    p = (podstawa or "").lower()
    if "art. 35" in p or "art.35" in p or ("ust. ref" in p and gtins):
        return "Wniosek refundacyjny"
    if "art. 40" in p:
        return "Ponowna ocena (art. 40)"
    if "art. 31" in p:
        return "Świadczenie gwarantowane"
    if "48" in p or "program" in (dotyczy or "").lower() and "polityki" in (dotyczy or "").lower():
        return "Program polityki zdrowotnej"
    if "art. 39" in p or "pozarejestr" in (dotyczy or "").lower():
        return "Wskazanie pozarejestracyjne"
    return "Wniosek refundacyjny" if gtins else "Inne"


# ---------- wnioskodawca ----------
def _clean_company(s):
    s = norm(s).strip(" :;,.-–")
    s = re.split(r"\s{2,}|\bAdres\b|\bul\.|\bData\b|\bWniosek\b|\bProdukt\b", s)[0].strip(" :;,.-–")
    return s[:120]


def mah(gtins, brands, rpl):
    """Podmiot odpowiedzialny z Rejestru Produktów Leczniczych – gdy wnioskodawca nie jest jeszcze odczytany z dokumentów."""
    for g in gtins:
        x = rpl.get("gtin", {}).get(g.zfill(14))
        if x:
            return {"nazwa": x["podmiot"], "zrodlo": "podmiot odpowiedzialny (MAH) – Rejestr Produktów Leczniczych", "mah": True}
    for b in brands:
        lst = rpl.get("nazwa", {}).get(b.lower())
        if lst and len(lst) == 1:
            return {"nazwa": lst[0], "zrodlo": "podmiot odpowiedzialny (MAH) – Rejestr Produktów Leczniczych, wg nazwy", "mah": True}
    return None


def wnioskodawca(rec, texts, docs_only=False):
    for src, t in texts:
        if not t:
            continue
        head = t[:15000]
        for pat in (r"Wnioskodawc[ay]\s*(?:\((?:podmiot odpowiedzialny)?\))?\s*[:\n]\s*([^\n]{3,160})",
                    r"Podmiot\s+odpowiedzialny\s*[:\n]\s*([^\n]{3,160})",
                    r"Wnioskodawc[ay][^\n]{0,30}\n\s*([^\n]{3,160})"):
            for m in re.finditer(pat, head, re.I):
                c = _clean_company(m.group(1))
                if COMPANY.search(c) and len(c) > 4 and not re.search(r"Rekomendacj|Prezes|Agencj|AOTM|z dnia|Stanowisk", c, re.I):
                    return {"nazwa": c, "zrodlo": src}
    if docs_only:
        return None
    # uwagi do AWA – podmiot z sufiksem spółki (zwykle wnioskodawca składa uwagi jako pierwszy)
    for z in rec.get("zglaszajacy", []):
        m = COMPANY.search(z)
        if m:
            words = z.split()
            org = " ".join(words[2:]) if len(words) > 4 else z
            return {"nazwa": _clean_company(org), "zrodlo": "uwagi do AWA (szacunek)"}
    return None


# ---------- wskazanie / program ----------
def _quote(t):
    m = re.search(r"[„\"“]([^”\"“]{8,300})[”\"“]", t)
    return m.group(1).strip() if m else None


def _match_prog(text):
    if not text:
        return None
    m = re.search(r"\bB\.\s?(\d+)(\.[A-Z]+)?\b", text)
    if m:
        code = f"B.{m.group(1)}{m.group(2) or ''}"
        if code in PROG_BY_CODE or not PROGS:
            return code
    low = text.lower()
    best, bs = None, 0
    for p in PROGS:
        name = p["name"].lower()
        if name and name in low:
            if len(name) > bs:
                best, bs = p["code"], len(name)
    if best:
        return best
    # podobieństwo słów (>=70% słów nazwy programu w tekście)
    words = set(re.findall(r"[a-ząćęłńóśźż]{5,}", low))
    for p in PROGS:
        pw = set(re.findall(r"[a-ząćęłńóśźż]{5,}", p["name"].lower())) - {"leczenie", "chorych", "pacjentów", "leczeniu"}
        if len(pw) >= 2 and len(pw & words) / len(pw) >= 0.7:
            return p["code"]
    return None


def _wsk_from(t, brands, subs):
    """Z tytułu/tekstu: 'w ramach programu lekowego „X”' / 'we wskazaniu: X'."""
    t = norm(t)
    m = re.search(r"w\s+ramach\s+(?:nowego\s+|istniejącego\s+)?programu\s+lekowego[:\s]*(B\.\s?\d+[^„\"]{0,10})?\s*([„\"“][^”\"“]{8,300}[”\"“])", t, re.I)
    if m:
        return {"tekst": _quote(m.group(2)), "program_lekowy": True, "kod": _match_prog((m.group(1) or "") + " " + m.group(2)),
                "nowy_program": bool(re.search(r"nowego\s+programu", m.group(0), re.I))}
    m = re.search(r"we?\s+wskazani[uach]+[:\s]+([„\"“][^”\"“]{5,300}[”\"“]|[^.;]{5,250})", t, re.I)
    if m:
        w = _quote(m.group(1)) or m.group(1).strip()
        if not re.match(r"wynikając", w, re.I):
            return {"tekst": w, "program_lekowy": False, "kod": _match_prog(w), "nowy_program": False}
    return None


def wskazanie(rec, brands, subs, texts, rp_hits, obw_subst):
    pole = norm(rec["pola"].get("wskazanie", ""))
    if pole and not re.search(r"wynikaj", pole, re.I):
        return {"tekst": pole, "kod": _match_prog(pole), "pewnosc": "potwierdzone", "zrodlo": "karta zlecenia (BIP AOTMiT)"}
    title = rec.get("awa_tytul") or ""
    if title and any(b.lower() in title.lower() for b in brands + subs):
        w = _wsk_from(title, brands, subs)
        if w:
            return {**w, "pewnosc": "potwierdzone", "zrodlo": "tytuł analizy weryfikacyjnej AOTMiT"}
    for src, t in texts:
        w = _wsk_from(t[:6000], brands, subs) if t else None
        if w:
            return {**w, "pewnosc": "potwierdzone", "zrodlo": src}
    for h in sorted(rp_hits, key=lambda h: h["data"], reverse=True):
        w = _wsk_from(h["tekst"], brands, subs)
        if w or h.get("program"):
            w = w or {"tekst": h["tekst"], "kod": h.get("program")}
            w["kod"] = w.get("kod") or h.get("program")
            return {**w, "pewnosc": "potwierdzone", "zrodlo": f"plan pracy Rady Przejrzystości ({h['data']})"}
    progs = sorted({p for s in subs for p in obw_subst.get(s.lower(), [])})
    if progs:
        names = ", ".join(f"{c} {PROG_BY_CODE.get(c, {}).get('name', '')}".strip() for c in progs[:3])
        return {"tekst": f"Substancja jest już finansowana w: {names}. Wniosek prawdopodobnie dotyczy tego programu albo rozszerzenia wskazań.",
                "kod": progs[0] if len(progs) == 1 else None, "kody": progs, "pewnosc": "szacunek",
                "zrodlo": "obwieszczenie refundacyjne (substancja czynna)"}
    return {"tekst": "Nie da się oszacować na podstawie dostępnych informacji (BIP podaje „wynikające ze złożonego wniosku”).",
            "kod": None, "pewnosc": "brak", "zrodlo": None}


# ---------- dopasowanie po nazwie w dokumentach zewnętrznych ----------
def brand_rx(brands):
    good = [b for b in brands if len(b) >= 4]
    if not good:
        return None
    return re.compile(r"(?<![\wąćęłńóśźż])(" + "|".join(re.escape(b) for b in good) + r")(?![\wąćęłńóśźż])", re.I)


def window(t, m, before=150, after=350):
    return norm(t[max(0, m.start() - before): m.end() + after])


def fmt_range(k):
    od, do = k.get("od"), k.get("do")
    if not od:
        return k.get("nazwa", "")
    f = lambda d: f"{d[8:10]}.{d[5:7]}.{d[:4]}"
    return f(od) if od == do or not do else f"{od[8:10]}–{f(do)}"


def ke_result(snip):
    s = snip.lower()
    if re.search(r"negatywn|odrzuc|nie\s+przyj|brak\s+porozumienia|nieuzgodn", s):
        return "negatywna"
    if re.search(r"pozytywn|przyjęt|uzgodnion|zaakceptow|porozumienie", s):
        return "pozytywna"
    return None


def collect(ctx, deny):
    """Składa procesy; deny = {(id, etap, url, data)} – zdarzenia, które należą do nowszego wniosku tego samego leku."""
    rp_plan, rp_prot, ke, obw, rpl = ctx["rp_plan"], ctx["rp_prot"], ctx["ke"], ctx["obw"], ctx["rpl"]
    ke_by_gtin, gtin_maps, obw_subst = ctx["ke_by_gtin"], ctx["gtin_maps"], ctx["obw_subst"]
    procesy = []
    for f in sorted((DATA / "zlecenia").glob("*/*.json")):
        rec = load(f)
        brands, subs, gtins = produkty(rec["pola"].get("produkt") or rec.get("produkt_lista", ""))
        typ = typ_zlecenia(rec["pola"].get("podstawa"), gtins, rec["pola"].get("dotyczy"))
        docs = rec.get("dokumenty", [])
        T = lambda typ_: [(d, txt(d.get("tekst"))) for d in docs if d["typ"] == typ_ and d.get("tekst")]
        rek_t, srp_t, awa_t = T("REK"), T("SRP"), T("AWA")
        apd_t = [(d, t) for d, t in T("AW")]
        texts = [("analiza weryfikacyjna AOTMiT", t) for _, t in awa_t] + [("analiza problemu decyzyjnego (wnioskodawca)", t) for _, t in apd_t] + \
                [("rekomendacja Prezesa AOTMiT", t) for _, t in rek_t] + [("stanowisko Rady Przejrzystości", t) for _, t in srp_t]
        wpl = parse_date(rec.get("data_wplyniecia") or "")
        wpl_szac = False
        if not wpl and rec.get("utworzono"):
            wpl, wpl_szac = parse_date(rec["utworzono"]), True  # BIP nie podaje daty wpłynięcia – data publikacji karty
        wniosek = minus_workdays(wpl, 30) if wpl else None
        termin = add_months(wniosek, 12) if wniosek else None
        rx = brand_rx(brands)
        ev = []
        if wniosek:
            ev.append({"etap": "wniosek", "data": iso(wniosek), "opis": "Złożenie wniosku (szacunek: data wpłynięcia zlecenia − 30 dni roboczych)", "szac": True})
        if wpl:
            ev.append({"etap": "zlecenie", "data": iso(wpl), "opis": f"Zlecenie MZ {rec['nr']} wpłynęło do AOTMiT" + (" (data publikacji na BIP – brak daty wpłynięcia)" if wpl_szac else ""),
                       "url": rec["url"], "szac": wpl_szac})
        if any(d["typ"] == "AWA" for d in docs):
            tu = parse_date(rec["pola"].get("termin_uwag", ""))
            d0 = next(d for d in docs if d["typ"] == "AWA")
            ev.append({"etap": "awa", "data": iso(tu - dt.timedelta(days=14)) if tu else d0.get("pierwsze_wykrycie", "")[:10],
                       "opis": "Publikacja analizy weryfikacyjnej AOTMiT" + (f" (uwagi do {tu:%d.%m.%Y})" if tu else ""), "url": d0["url"],
                       "szac": bool(tu)})
        # Rada Przejrzystości – plan
        rp_hits = []
        if rx:
            for it in rp_plan:
                if rx.search(it["tekst"]) and (not wpl or it["data"] >= iso(wpl)):
                    rp_hits.append(it)
        # stanowisko RP / rekomendacja
        srp = None
        for d, t in srp_t:
            w = Z.wynik(t, "SRP")
            dd = parse_date(Z.data_dokumentu(t, unquote(d["url"].rsplit("/", 1)[-1])) or "")
            srp = {"wynik": w, "data": iso(dd), "url": d["url"], "nazwa": d["nazwa"], "zalecenia": Z.zalecenia(t), "powody": Z.powody(t)}
            ev.append({"etap": "srp", "data": iso(dd) or d.get("pierwsze_wykrycie", "")[:10], "opis": f"Stanowisko RP: {w or 'treść w dokumencie'}", "url": d["url"], "wynik": w})
        rek = None
        for d, t in rek_t:
            w = Z.wynik(t, "REK")
            dd = parse_date(Z.data_dokumentu(t, unquote(d["url"].rsplit("/", 1)[-1])) or "")
            rek = {"wynik": w, "data": iso(dd), "url": d["url"], "nazwa": d["nazwa"], "zalecenia": Z.zalecenia(t), "powody": Z.powody(t)}
            ev.append({"etap": "rek", "data": iso(dd) or d.get("pierwsze_wykrycie", "")[:10], "opis": f"Rekomendacja Prezesa AOTMiT: {w or 'treść w dokumencie'}", "url": d["url"], "wynik": w})
        # dokumenty bez tekstu (np. skan) – sam fakt publikacji
        if not srp and any(d["typ"] == "SRP" for d in docs):
            d = next(d for d in docs if d["typ"] == "SRP")
            ev.append({"etap": "srp", "data": iso(parse_date(Z.data_dokumentu("", unquote(d["url"])) or "")) or d.get("pierwsze_wykrycie", "")[:10], "opis": "Stanowisko RP opublikowane", "url": d["url"]})
        if not rek and any(d["typ"] == "REK" for d in docs):
            d = next(d for d in docs if d["typ"] == "REK")
            ev.append({"etap": "rek", "data": iso(parse_date(Z.data_dokumentu("", unquote(d["url"])) or "")) or d.get("pierwsze_wykrycie", "")[:10], "opis": "Rekomendacja Prezesa opublikowana", "url": d["url"]})
        wsk = wskazanie(rec, brands, subs, texts, rp_hits, obw_subst)
        prog = wsk.get("kod")
        # Komisja Ekonomiczna: dopasowanie po GTIN (pewne); przy kilku wskazaniach tego samego GTIN – po programie
        kh = [(k, e) for g in gtins for (k, e) in ke_by_gtin.get(g, []) if not wpl or (k.get("od") or "") >= iso(wpl)]
        if prog:
            kh = [(k, e) for k, e in kh if not e["program"] or e["program"] == prog] or ([] if any(e["program"] for _, e in kh) else kh)
        elif len({e["program"] or e["wskazanie"][:40] for _, e in kh}) > 1:
            # różne wskazania tego samego produktu – bierzemy te, które są najbliżej po zleceniu (pierwszy harmonogram)
            first = min(kh, key=lambda ke_: ke_[0]["od"])[1]
            key_ = first["program"] or first["wskazanie"][:40]
            kh = [(k, e) for k, e in kh if (e["program"] or e["wskazanie"][:40]) == key_]
        seen_ke = set()
        for k, e in sorted(kh, key=lambda x: x[0]["od"] or ""):
            if (k["url"], e["lp"] // 100) in seen_ke:
                continue
            seen_ke.add((k["url"], e["lp"] // 100))
            frag = f"{e['wnioskodawca'] or ''} · {e['produkt'][:90]} · {e['wskazanie'][:160]}"
            if k["rodzaj"] == "harmonogram":
                ev.append({"etap": "ke", "data": k["od"], "opis": f"Negocjacje z Komisją Ekonomiczną ({fmt_range(k)})", "url": k["url"],
                           "fragment": frag, "plan": k["od"] > iso(TODAY), "rodzaj_wniosku": e["rodzaj"]})
            else:
                ev.append({"etap": "ke_wynik", "data": k["od"], "opis": f"Posiedzenie KE {fmt_range(k)}: " + (e["uchwala"] or "wynik w raporcie"),
                           "url": k["url"], "fragment": frag, "wynik": e["uchwala"]})
        ke_e = [e for _, e in kh]
        if not prog and ke_e and ke_e[0]["program"]:
            prog = ke_e[0]["program"]
            wsk = {"tekst": ke_e[0]["wskazanie"], "kod": prog, "pewnosc": "potwierdzone", "zrodlo": "Komisja Ekonomiczna (harmonogram/raport)"}
        elif wsk.get("pewnosc") != "potwierdzone" and ke_e:
            wsk = {"tekst": ke_e[0]["wskazanie"], "kod": _match_prog(ke_e[0]["wskazanie"]), "pewnosc": "potwierdzone", "zrodlo": "Komisja Ekonomiczna (harmonogram/raport)"}
            prog = wsk["kod"]
        wwords = set(re.findall(r"[a-ząćęłńóśźż]{6,}", ((wsk.get("tekst") or "") + " " + (PROG_BY_CODE.get(prog, {}).get("name", "") if prog else "")).lower()))
        for it in rp_hits:
            if prog and it.get("program") and it["program"] != prog:
                continue
            if prog and not it.get("program") and wwords and not (wwords & set(re.findall(r"[a-ząćęłńóśźż]{6,}", it["tekst"].lower()))):
                continue
            awa_d = next((e["data"] for e in ev if e["etap"] == "awa"), None)
            if awa_d and it["data"] < awa_d:
                continue  # posiedzenie przed publikacją AWA – inne wskazanie tego samego leku
            past = it["data"] <= iso(TODAY)
            war = bool(re.match(r"\d+\.\s*WARUNKOWO", it["tekst"]))
            t_ = re.sub(r"^\d+\.\s*(WARUNKOWO\s*)?", "", it["tekst"])
            ev.append({"etap": "rp_plan", "data": it["data"], "opis": f"{'Omawiane' if past else 'Zaplanowane' + (' warunkowo' if war else '')} na posiedzeniu RP – {t_[:220]}",
                       "url": "https://www.aotm.gov.pl/plany-pracy-rady-przejrzystosci/", "plan": not past,
                       "label": "Posiedzenie Rady Przejrzystości" if past else "Zaplanowane na Radzie Przejrzystości"})
        if rx:
            for p in rp_prot:
                if wpl and p["data"] < iso(wpl):
                    continue
                m = rx.search(p["_t"])
                if m and prog:
                    pm_ = re.search(r"\bB\.\s?\d+(?:\.[A-Z]+)?", p["_t"][m.end(): m.end() + 250])
                    if pm_ and pm_.group(0).replace(" ", "") != prog:
                        alt = [x for x in rx.finditer(p["_t"]) if prog in p["_t"][x.end(): x.end() + 250]]
                        m = alt[0] if alt else None
                if m:
                    ev.append({"etap": "rp_plan", "data": p["data"], "opis": f"Protokół z posiedzenia RP nr {p['nr']}", "url": p["url"], "label": "Protokół Rady Przejrzystości",
                               "fragment": window(p["_t"], m), "protokol": True})
        if deny:
            ev = [e for e in ev if (rec["nr"], e["etap"], e.get("url"), e.get("data")) not in deny]
        # obwieszczenia: po GTIN, a w projekcie także po nazwie w „podsumowaniu i nowościach”
        before = None  # obwieszczenie obowiązujące w chwili zlecenia – co już było refundowane
        for o in sorted([o for o in obw if o["rodzaj"] == "obwieszczenie"], key=lambda o: o["wejscie"]):
            if wpl and o["wejscie"] <= iso(wpl):
                before = gtin_maps.get(o.get("klucz"), {})
        had = {(g, r.get("program")) for g in gtins for r in (before or {}).get(g, [])}
        ext_done = set()
        # refundacja nie może poprzedzać oceny AOTMiT (chroni przed brakiem bazowego obwieszczenia sprzed zlecenia)
        hta_d = max((e["data"] for e in ev if e["etap"] in ("srp", "rek") and e.get("data")), default=None)
        for o in sorted(obw, key=lambda o: o["wejscie"]):
            if wpl and o["wejscie"] <= iso(wpl):
                continue
            if hta_d and o["wejscie"] < hta_d:
                continue
            ke_d = min((e["data"] for e in ev if e["etap"] in ("ke", "ke_wynik") and e.get("data")), default=None)
            if ke_d and o["wejscie"] < ke_d and (hta_d or "") >= KE_OD:  # KE publikuje dokumenty od 06.2024 – starsze negocjacje są niewidoczne
                continue  # decyzja refundacyjna zapada po negocjacjach z KE
            et = "projekt" if o["rodzaj"] == "projekt" else "obwieszczenie"
            if deny and (rec["nr"], et, o["url"], o.get("publikacja") or o["wejscie"]) in deny:
                continue
            gm = gtin_maps.get(o.get("klucz"), {})
            rows = [(g, r) for g in gtins for r in gm.get(g, []) if (g, r.get("program")) not in had]
            if prog:
                rows = [(g, r) for g, r in rows if r.get("program") in (prog, None)] if any(r.get("program") == prog for _, r in rows) else []
            m = rx.search(o["_t"]) if (rx and o.get("_t")) else None
            # rozszerzenie wskazań w programie, w którym GTIN już był: lek w tabeli nowości „podsumowania” z kodem tego programu
            ext = bool(et == "obwieszczenie" and m and prog and not rows and had and (et, prog) not in ext_done
                       and prog in o["_t"][o["_t"].rfind("\n", 0, m.start()) + 1:(o["_t"].find("\n", m.end()) + 1 or len(o["_t"]))])
            if not rows and not ext and not (m and not had and not gtins):
                continue
            if ext:
                ext_done.add((et, prog))
            row = rows[0][1] if rows else None
            ev.append({"etap": et, "data": o.get("publikacja") or o["wejscie"],
                       "opis": ("Projekt obwieszczenia" if et == "projekt" else "Obwieszczenie") + f" – refundacja od {parse_date(o['wejscie']):%d.%m.%Y}"
                       + (f" ({len({g for g, _ in rows})}/{len(gtins)} GTIN" + (f", {row['program']}" if row and row.get('program') else "") + ")" if rows
                          else f" (nowe wskazanie w {prog} wg podsumowania)" if ext else " (nazwa w podsumowaniu)"),
                       "url": o["url"], "wejscie": o["wejscie"], "program": (row or {}).get("program"), "fragment": window(o["_t"], m) if m else None})
            if row and row.get("program") and not prog:
                wsk = {**wsk, "kod": row["program"], "pewnosc": "potwierdzone", "zrodlo": "obwieszczenie (kod programu przy GTIN)"}
                prog = row["program"]
            for g, r in rows:
                had.add((g, r.get("program")))  # kolejne obwieszczenia tego samego wpisu to już kontynuacja
        ev.sort(key=lambda e: (e["data"] or "9999", ETAP_IDX[e["etap"]]))
        done = [e for e in ev if not e.get("plan")]
        last = max(done, key=lambda e: ETAP_IDX[e["etap"]]) if done else None
        nxt = next((e for e in ev if e.get("plan") and e["data"] >= iso(TODAY)), None)
        status = last["etap"] if last else "zlecenie"
        wnio = next(({"nazwa": e["wnioskodawca"], "zrodlo": "Komisja Ekonomiczna"} for e in ke_e if e.get("wnioskodawca")), None) or wnioskodawca(rec, texts, docs_only=True) \
            or mah(gtins, brands, rpl) or wnioskodawca(rec, texts)
        ke_last = next((e for e in reversed(ev) if e["etap"] == "ke_wynik"), None)
        flags = []
        if rek and rek["wynik"]:
            flags.append({"pozytywna": "Pozytywna rekomendacja AOTMiT", "warunkowa": "Warunkowa rekomendacja AOTMiT", "negatywna": "Negatywna rekomendacja AOTMiT"}[rek["wynik"]])
        if srp and srp["wynik"]:
            flags.append({"pozytywne": "Pozytywne stanowisko RP", "warunkowe": "Warunkowe stanowisko RP", "negatywne": "Negatywne stanowisko RP"}[srp["wynik"]])
        if any(e["etap"] == "ke" for e in ev):
            flags.append("Negocjacje z KE")
        if ke_last and ke_last.get("wynik"):
            flags.append(f"KE: {ke_last['wynik']}")
        if any(e["etap"] == "projekt" for e in ev):
            flags.append("W projekcie obwieszczenia")
        if any(e["etap"] == "obwieszczenie" for e in ev):
            flags.append("Refundowany")
        zal = []
        for src in (rek, srp):
            for z in (src or {}).get("zalecenia", []):
                if z["kod"] not in {x["kod"] for x in zal}:
                    zal.append({**z, "zrodlo": "REK" if src is rek else "SRP"})
        pow_ = []
        for src in (rek, srp):
            for z in (src or {}).get("powody", []):
                if z["kod"] not in {x["kod"] for x in pow_}:
                    pow_.append({**z, "zrodlo": "REK" if src is rek else "SRP"})
        elapsed = (TODAY - wniosek).days if wniosek else None
        procesy.append({
            "id": rec["nr"], "rok": rec["rok"], "lp": rec["lp"], "url": rec["url"], "typ": typ,
            "produkt": rec["pola"].get("produkt") or rec.get("produkt_lista"), "marka": brands[0] if brands else None, "marki": brands,
            "substancje": subs, "gtin": gtins, "podstawa": rec["pola"].get("podstawa"), "dotyczy": rec["pola"].get("dotyczy"),
            "znak": rec["pola"].get("znak"), "awa_nr": rec.get("awa_nr"),
            "awa_tytul": rec.get("awa_tytul") if rec.get("awa_tytul") and any(b.lower() in rec["awa_tytul"].lower() for b in brands + subs) else None,
            "wnioskodawca": wnio, "wskazanie": wsk, "program": prog, "program_nazwa": PROG_BY_CODE.get(prog, {}).get("name") if prog else None,
            "obszar": PROG_BY_CODE.get(prog, {}).get("cat") if prog else None,
            "data_wplyniecia": iso(wpl), "data_wniosku": iso(wniosek), "rok_wniosku": wniosek.year if wniosek else int(rec["rok"]), "termin_12m": iso(termin),
            "dni_od_wniosku": elapsed, "po_terminie": bool(termin and TODAY > termin and status != "obwieszczenie"),
            "status": status, "status_opis": dict(ETAPY)[status],
            "refundacja_od": min((e["wejscie"] for e in ev if e["etap"] == "obwieszczenie" and e.get("wejscie")), default=None),
            "dlugosc_dni": (parse_date(min(e["wejscie"] for e in ev if e["etap"] == "obwieszczenie" and e.get("wejscie"))) - wniosek).days
            if wniosek and any(e["etap"] == "obwieszczenie" and e.get("wejscie") for e in ev) else None, "nastepny": nxt, "flagi": flags,
            "rekomendacja": rek, "stanowisko_rp": srp, "zalecenia": zal, "powody": pow_, "zdarzenia": ev,
            "dokumenty": [{"typ": d["typ"], "nazwa": d["nazwa"], "url": d["url"], "archiwum": d.get("archiwum"), "rozmiar": d.get("rozmiar"),
                           "wykryto": (d.get("pierwsze_wykrycie") or "")[:10]} for d in docs],
            "zglaszajacy_uwagi": rec.get("zglaszajacy", []),
            "pierwsze_wykrycie": (rec.get("pierwsze_wykrycie") or "")[:10], "poprawiono_bip": rec.get("poprawiono"),
        })
    return procesy


KE_OD = "2024-06-01"
SHARED = ("rp_plan", "ke", "ke_wynik", "projekt", "obwieszczenie")


def claims(procesy):
    """Plan RP, KE i obwieszczenia dopasowane do kilku wniosków tego samego leku (po marce/GTIN) zostają przy
    najnowszym wniosku, który wpłynął do AOTMiT przed datą zdarzenia; starsze wnioski ich nie dostają."""
    by = {}
    for p in procesy:
        if p["typ"] != "Wniosek refundacyjny" or not p.get("data_wplyniecia"):
            continue
        for e in p["zdarzenia"]:
            if e["etap"] in SHARED and e.get("data"):
                by.setdefault(((p["marka"] or "").lower(), e["etap"], e.get("url"), e["data"]), []).append(p)  # ten sam dokument dotyczy wielu leków
    deny = set()
    for (_, et, url, d), ps in by.items():
        if len(ps) < 2:
            continue
        ok = [p for p in ps if p["data_wplyniecia"] <= d]
        keep = max(ok, key=lambda p: p["data_wplyniecia"]) if ok else None
        for p in ps:
            if p is not keep:
                deny.add((p["id"], et, url, d))
    return deny



def main():
    rp_plan = load(DATA / "zrodla" / "rp_plan.json", []) or []
    rp_prot = load(DATA / "zrodla" / "rp_protokoly.json", []) or []
    ke = load(DATA / "zrodla" / "ke.json", []) or []
    obw = load(DATA / "zrodla" / "obwieszczenia.json", []) or []
    rpl = load(DATA / "zrodla" / "rpl.json", {}) or {}
    for d in rp_prot + ke + obw:
        d["_t"] = txt(d.get("tekst"))
    ke_by_gtin = {}
    for k in ke:
        k["_e"] = KE.entries(k["_t"]) if k.get("_t") and k["rodzaj"] in ("harmonogram", "raport") else []
        for e in k["_e"]:
            for g in e["gtin"]:
                ke_by_gtin.setdefault(g, []).append((k, e))
    gtin_maps = {o["klucz"]: (load(DATA / o["gtin_plik"], {}) if o.get("gtin_plik") else {}) for o in obw if o.get("klucz")}
    # substancja -> programy (z najnowszego finalnego obwieszczenia)
    obw_subst = {}
    finals = sorted([o for o in obw if o["rodzaj"] == "obwieszczenie" and o.get("gtin_plik")], key=lambda o: o["wejscie"])
    if finals:
        for g, rows in gtin_maps.get(finals[-1]["klucz"], {}).items():
            for r in rows:
                if r.get("program") and r.get("substancja"):
                    obw_subst.setdefault(r["substancja"].lower(), set()).add(r["program"])
    obw_subst = {k: sorted(v) for k, v in obw_subst.items()}

    ctx = dict(rp_plan=rp_plan, rp_prot=rp_prot, ke=ke, obw=obw, rpl=rpl, ke_by_gtin=ke_by_gtin, gtin_maps=gtin_maps, obw_subst=obw_subst)
    procesy = collect(ctx, set())
    deny = claims(procesy)
    if deny:
        procesy = collect(ctx, deny)
        print(f"Zdarzenia przypisane do nowszych wniosków tego samego leku: {len(deny)}")
    procesy.sort(key=lambda p: (-p["rok"], -p["lp"]))
    old = {p["id"]: p for p in (load(DATA / "procesy.json", {}) or {}).get("procesy", [])}
    old_years = {p.get("rok") for p in old.values()}
    changes = [c for c in diff(old, procesy) if c["id"].split("/")[-1] in {str(y) for y in old_years}]  # dociągnięty nowy rok to nie „zmiany”
    out = {"wygenerowano": NOW.isoformat(timespec="minutes"), "etapy": ETAPY, "slownik_zalecen": [{"kod": k, "etykieta": l, "grupa": g} for k, l, g, _ in Z.SLOWNIK],
           "slownik_powodow": [{"kod": k, "etykieta": l, "znak": g} for k, l, g, _ in Z.POWODY],
           "procesy": procesy, "zrodla": {"rp_plan": len(rp_plan), "rp_protokoly": len(rp_prot), "ke": len(ke), "obwieszczenia": len(obw)}}
    save(DATA / "procesy.json", out)
    if changes and old and os.environ.get("ZAPISZ_ZMIANY", "1") != "0":  # pierwszy przebieg nie generuje „zmian”
        p = DATA / "zmiany" / f"{NOW:%Y-%m}.json"
        cur = load(p, []) or []
        save(p, cur + changes)
    print(f"Procesy: {len(procesy)} (wnioski refundacyjne: {sum(p['typ'] == 'Wniosek refundacyjny' for p in procesy)}); zmiany: {len(changes)}")


def diff(old, new):
    """Zmiany względem poprzedniego przebiegu: nowe procesy, nowe dokumenty, nowe zdarzenia, zmiana statusu."""
    t = NOW.isoformat(timespec="seconds")
    out = []
    for p in new:
        o = old.get(p["id"])
        base = {"czas": t, "id": p["id"], "produkt": p["marka"] or p["produkt"], "program": p["program"]}
        if not o:
            out.append({**base, "rodzaj": "nowy_proces", "opis": f"Nowe zlecenie MZ: {p['produkt'][:160]}"})
            continue
        ou = {d["url"] for d in o.get("dokumenty", [])}
        for d in p["dokumenty"]:
            if d["url"] not in ou:
                out.append({**base, "rodzaj": "dokument", "typ": d["typ"], "opis": f"Nowy dokument: {d['nazwa']}", "url": d["url"]})
        oe = {(e["etap"], e.get("url"), e.get("data")) for e in o.get("zdarzenia", [])}
        for e in p["zdarzenia"]:
            if e["etap"] in ("wniosek", "zlecenie", "awa", "srp", "rek"):
                continue  # te wynikają z dokumentów AOTMiT – zgłaszane wyżej
            if (e["etap"], e.get("url"), e.get("data")) not in oe:
                out.append({**base, "rodzaj": "zdarzenie", "etap": e["etap"], "opis": e["opis"], "url": e.get("url"), "data": e.get("data")})
        if o.get("status") != p["status"]:
            out.append({**base, "rodzaj": "status", "opis": f"Status: {o.get('status_opis')} → {p['status_opis']}"})
        if (o.get("rekomendacja") or {}).get("wynik") != (p.get("rekomendacja") or {}).get("wynik") and (p.get("rekomendacja") or {}).get("wynik"):
            out.append({**base, "rodzaj": "rekomendacja", "opis": f"Rekomendacja Prezesa AOTMiT: {p['rekomendacja']['wynik']}", "url": p["rekomendacja"]["url"]})
    return out


if __name__ == "__main__":
    main()
