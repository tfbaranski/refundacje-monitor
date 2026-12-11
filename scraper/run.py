"""Przebieg scrapera: python scraper/run.py [--lata 2025,2026] [--bez-plikow] [--tylko aotmit,rp,ke,obw,rpl]

Zapisuje:
  data/zlecenia/<rok>/<lp>.json  karty zleceń AOTMiT (z listą dokumentów i ich sha)
  data/teksty/...                tekst dokumentów potrzebnych do analizy (REK, SRP, AWA, APD, protokoły RP, KE, obwieszczenia)
  data/zrodla/*.json             plan RP, protokoły RP, dokumenty KE, obwieszczenia
  data/zrodla/rpl.json           podmioty odpowiedzialne (MAH) z Rejestru Produktów Leczniczych dla GTIN-ów i nazw ze zleceń
  data/stan.json                 stan przebiegu (czasy, błędy per źródło)
Potem analysis/build.py składa data/procesy.json i dziennik zmian.
"""
import datetime as dt, io, json, re, sys, time, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, TEXT, get, load, save, sha, any_text, norm  # noqa: E402
import aotmit, mz, archive  # noqa: E402

NOW = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
ARGS = sys.argv[1:]
_Y = dt.date.today().year
YEARS = [int(a) for a in (ARGS[ARGS.index("--lata") + 1].split(",") if "--lata" in ARGS and ARGS[ARGS.index("--lata") + 1] else [_Y - 1, _Y])]
OD_ROKU = 2023  # historia: protokoły RP, KE, obwieszczenia i projekty od tego roku (zlecenia starszych lat pobiera się raz: --lata 2023,2024)
NO_FILES = "--bez-plikow" in ARGS
stan = load(DATA / "stan.json", {}) or {}
stan.setdefault("zrodla", {})


def mark(src, ok, info=None, err=None):
    z = stan["zrodla"].setdefault(src, {})
    z["ostatnia_proba"] = NOW
    if ok:
        z["ok"] = NOW
        z["blad"] = None
    else:
        z["blad"] = err
    if info is not None:
        z["info"] = info


# Dokumenty, z których wyciągamy tekst (i ile stron)
def text_pages(doc):
    t, n = doc["typ"], doc["nazwa"].lower()
    if t in ("REK", "SRP", "ORP", "OPZ"):
        return 0  # całość
    if t == "AWA":
        return 25
    if t == "AW" and ("problemu decyzyjnego" in n or "apd" in doc["url"].lower()):
        return 12
    if t == "RPT":
        return 15
    return None  # bez tekstu


def download(url):
    r = get(url, timeout=300)
    return r.content


def process_docs(rec, old, year):
    old_docs = {d["url"]: d for d in (old or {}).get("dokumenty", [])}
    lp = rec["nr"].split("/")[0].zfill(3)
    for d in rec["dokumenty"]:
        prev = old_docs.get(d["url"])
        if prev:
            for k in ("sha", "pierwsze_wykrycie", "tekst", "archiwum", "rozmiar"):
                if k in prev:
                    d[k] = prev[k]
        d.setdefault("pierwsze_wykrycie", NOW)
        if d.get("archiwum") and not archive.exists(d["archiwum"]):
            d.pop("archiwum")  # adres zapisany mimo odrzucenia (limit plików w wydaniu) – wgraj ponownie
        need_text = text_pages(d) is not None and not d.get("tekst")
        need_arch = archive.enabled() and not d.get("archiwum")
        if NO_FILES or not (need_text or need_arch):
            continue
        try:
            b = download(d["url"])
        except Exception as e:
            print(f"  ! {d['url']}: {e}")
            continue
        d["sha"], d["rozmiar"] = sha(b), len(b)
        tp = text_pages(d)
        if tp is not None and not d.get("tekst"):
            txt = any_text(b, d["url"], None if tp == 0 else tp)
            if txt and len(txt.strip()) > 30:
                p = TEXT / "aotmit" / str(year) / lp / f"{d['typ']}_{d['sha'][:10]}.txt"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(txt, encoding="utf-8")
                d["tekst"] = str(p.relative_to(DATA))
        if archive.enabled() and not d.get("archiwum"):
            fname = d["url"].rsplit("/", 1)[-1]
            d["archiwum"] = archive.upload(f"archiwum-{year}", f"{lp}_{d['typ']}_{d['sha'][:8]}_{fname}", b)
        time.sleep(0.3)


def run_zlecenia():
    for y in YEARS:
        try:
            lst = aotmit.list_zlecenia(y)
            print(f"Zlecenia {y}: {len(lst)}")
            ok = 0
            for it in lst:
                p = DATA / "zlecenia" / str(y) / f"{it['lp']:03d}.json"
                old = load(p)
                try:
                    rec = aotmit.zlecenie(it["url"])
                except Exception as e:
                    print(f"  ! {it['nr']}: {e}")
                    continue
                rec.update({"nr": it["nr"], "lp": it["lp"], "rok": y, "produkt_lista": it["produkt"]})
                rec["pierwsze_wykrycie"] = (old or {}).get("pierwsze_wykrycie", NOW)
                process_docs(rec, old, y)
                save(p, rec)
                ok += 1
                time.sleep(0.4)
            mark(f"aotmit_zlecenia_{y}", ok > 0, {"zlecenia": len(lst), "odczytane": ok})
        except Exception as e:
            traceback.print_exc()
            mark(f"aotmit_zlecenia_{y}", False, err=repr(e)[:300])


def text_store(sub, key, url, pages=None, ext=None):
    """Pobiera dokument raz (po URL), zapisuje tekst w data/teksty/<sub>/<key>.txt, zwraca ścieżkę względną."""
    p = TEXT / sub / f"{key}.txt"
    if p.exists():
        return str(p.relative_to(DATA))
    if NO_FILES:
        return None
    try:
        b = download(url)
    except Exception as e:
        print(f"  ! {url}: {e}")
        return None
    txt = any_text(b, ext or url, pages)
    if not txt.strip():
        return None
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(txt, encoding="utf-8")
    time.sleep(0.3)
    return str(p.relative_to(DATA))


def run_rp():
    try:
        prot = aotmit.protokoly_rp()
        for x in prot:
            if int(x["data"][:4]) >= OD_ROKU:
                x["tekst"] = text_store("rp", "protokol_" + x["nr"].replace("/", "_"), x["url"])
        save(DATA / "zrodla" / "rp_protokoly.json", prot)
        mark("rp_protokoly", True, {"protokoly": len(prot)})
    except Exception as e:
        traceback.print_exc()
        mark("rp_protokoly", False, err=repr(e)[:300])
    try:
        plan = aotmit.plan_rp()
        save(DATA / "zrodla" / "rp_plan.json", plan)
        mark("rp_plan", bool(plan), {"pozycje": len(plan)})
    except Exception as e:
        traceback.print_exc()
        mark("rp_plan", False, err=repr(e)[:300])
    try:
        ak = aotmit.aktualnosci_rp()
        old = {a["url"]: a for a in load(DATA / "zrodla" / "rp_posiedzenia.json", [])}
        for a in ak:
            old[a["url"]] = a
        save(DATA / "zrodla" / "rp_posiedzenia.json", sorted(old.values(), key=lambda a: a["data"]))
        mark("rp_posiedzenia", True, {"komunikaty": len(ak)})
    except Exception as e:
        mark("rp_posiedzenia", False, err=repr(e)[:300])


def run_ke():
    try:
        docs = mz.ke_documents(OD_ROKU)
        old = {d["url"]: d for d in load(DATA / "zrodla" / "ke.json", [])}
        for d in docs:
            if d["url"] in old:
                d["pierwsze_wykrycie"] = old[d["url"]].get("pierwsze_wykrycie", NOW)
            d.setdefault("pierwsze_wykrycie", NOW)
            key = f"{d['rodzaj']}_{d['od'] or 'x'}_{d['url'].rsplit('/', 1)[-1][:8]}"
            d["tekst"] = text_store("ke", key, d["url"], ext=d.get("plik") or ".pdf")
            prev_arch = (old.get(d["url"]) or {}).get("archiwum")
            if prev_arch and archive.exists(prev_arch):
                d["archiwum"] = prev_arch
            elif archive.enabled() and not NO_FILES:
                try:
                    d["archiwum"] = archive.upload(f"archiwum-{(d['od'] or str(min(YEARS)))[:4]}", f"KE_{key}.pdf", download(d["url"]))
                except Exception as e:
                    print("  ! archiwum KE", e)
        save(DATA / "zrodla" / "ke.json", docs)
        mark("ke", bool(docs), {"dokumenty": len(docs)})
    except Exception as e:
        traceback.print_exc()
        mark("ke", False, err=repr(e)[:300])


def xlsx_rows(b):
    """Wiersze załącznika do obwieszczenia, które mają GTIN: {gtin: [{nazwa, substancja, program, zakres, ws}]} (GTIN może być w kilku programach)."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(b), read_only=True, data_only=True)
    out = {}
    for ws in wb.worksheets:
        head = None
        for row in ws.iter_rows(values_only=True):
            cells = ["" if c is None else str(c).strip() for c in row]
            if head is None:
                low = [c.lower() for c in cells]
                if any("gtin" in c or "kod ean" in c for c in low):
                    head = low
                continue
            txt = " | ".join(c for c in cells if c)
            g = next((re.sub(r"\D", "", c) for c in cells if re.fullmatch(r"0?\d{13}", re.sub(r"\D", "", c) or "x")), None)
            if not g:
                continue
            g = g.zfill(14)
            col = lambda *keys: next((cells[i] for i, h in enumerate(head) if i < len(cells) and any(k in h for k in keys)), "")
            pm = re.search(r"\bB\.\d+(?:\.[A-Z]+)?\b", txt)
            row = {"nazwa": col("nazwa"), "substancja": col("substancja"), "program": pm.group(0) if pm else None,
                   "zakres": col("zakres wskaza", "wskazani")[:300], "ws": ws.title}
            if row not in out.setdefault(g, []):
                out[g].append(row)
    return out


def run_obwieszczenia():
    try:
        items = mz.obwieszczenia(OD_ROKU)
        old = {o["url"]: o for o in load(DATA / "zrodla" / "obwieszczenia.json", [])}
        gt_dir = DATA / "obwieszczenia"
        used = set()
        for o in items:
            prev = old.get(o["url"], {})
            o["pierwsze_wykrycie"] = prev.get("pierwsze_wykrycie", NOW)
            key = f"{o['rodzaj']}_{o['wejscie']}" + ("_zm" if o["zmieniajace"] else "")
            if key in used:  # dwa obwieszczenia na ten sam dzień (np. 24 i 30.08.2023 na 1.09.2023)
                key += f"_{o.get('publikacja') or len(used)}"
            used.add(key)
            o["klucz"] = key
            pod = next((a for a in o["zalaczniki"] if re.search(r"podsumowanie", a["nazwa"], re.I)), None)
            if pod:
                o["tekst"] = text_store("obwieszczenia", key + "_podsumowanie", pod["url"], ext=pod.get("plik") or ".docx")
            zal = next((a for a in o["zalaczniki"] if re.search(r"zalacznik|załącznik", a["nazwa"], re.I) and a.get("plik", "").lower().endswith(".xlsx")), None)
            gp = gt_dir / f"{key}.v2.json"
            if zal and not gp.exists() and not NO_FILES:
                try:
                    rows = xlsx_rows(download(zal["url"]))
                    save(gp, rows)
                    print(f"  obwieszczenie {key}: {len(rows)} GTIN")
                except Exception as e:
                    print(f"  ! xlsx {key}: {e}")
            o["gtin_plik"] = str(gp.relative_to(DATA)) if gp.exists() else None
        save(DATA / "zrodla" / "obwieszczenia.json", items)
        mark("obwieszczenia", bool(items), {"obwieszczenia": sum(o["rodzaj"] == "obwieszczenie" for o in items),
                                            "projekty": sum(o["rodzaj"] == "projekt" for o in items)})
    except Exception as e:
        traceback.print_exc()
        mark("obwieszczenia", False, err=repr(e)[:300])


RPL_CSV = "https://rejestry.ezdrowie.gov.pl/api/rpl/medicinal-products/public-pl-report/get-csv"


def run_rpl():
    """Podmiot odpowiedzialny (MAH) z Rejestru Produktów Leczniczych – zapasowy „wnioskodawca”, gdy dokumenty go nie podają.
    Zapisuje tylko GTIN-y i nazwy handlowe występujące w zleceniach (plik rejestru ma ~17 MB)."""
    import csv
    try:
        gt, names = set(), set()
        for f in (DATA / "zlecenia").glob("*/*.json"):
            r = load(f) or {}
            prod = (r.get("pola") or {}).get("produkt") or r.get("produkt_lista") or ""
            gt |= {g.zfill(14) for g in re.findall(r"\b\d{13,14}\b", prod)}
            for part in re.split(r"[;\n]", prod):
                n = norm(part.split(",")[0]).lower()
                if n:
                    names.add(n)
        raw = get(RPL_CSV, timeout=300).content.decode("utf-8-sig", "replace")
        rows = csv.reader(io.StringIO(raw), delimiter=";")
        head = next(rows)
        ix = {h: i for i, h in enumerate(head)}
        out = {"gtin": {}, "nazwa": {}}
        n = 0
        for row in rows:
            if len(row) < len(head) or row[ix["Rodzaj preparatu"]] != "Ludzki":
                continue
            n += 1
            mah, nazwa = norm(row[ix["Podmiot odpowiedzialny"]]), norm(row[ix["Nazwa Produktu Leczniczego"]])
            if not mah:
                continue
            for g in re.findall(r"\b\d{13,14}\b", row[ix["Opakowanie"]]):
                g = g.zfill(14)
                if g in gt:
                    out["gtin"][g] = {"podmiot": mah, "nazwa": nazwa}
            if nazwa.lower() in names:
                lst = out["nazwa"].setdefault(nazwa.lower(), [])
                if mah not in lst:
                    lst.append(mah)
        if n < 1000:
            raise RuntimeError(f"za mało pozycji w rejestrze ({n})")
        save(DATA / "zrodla" / "rpl.json", out)
        mark("rpl", True, {"gtin": len(out["gtin"]), "nazwy": len(out["nazwa"])})
    except Exception as e:
        traceback.print_exc()
        mark("rpl", False, err=repr(e)[:300])


if __name__ == "__main__":
    only = ARGS[ARGS.index("--tylko") + 1].split(",") if "--tylko" in ARGS else ["aotmit", "rp", "ke", "obw", "rpl"]
    t0 = time.time()
    if "rp" in only:
        run_rp()
    if "ke" in only:
        run_ke()
    if "obw" in only:
        run_obwieszczenia()
    if "aotmit" in only:
        run_zlecenia()
    if "rpl" in only:
        run_rpl()
    stan["ostatni_przebieg"] = NOW
    stan["czas_s"] = round(time.time() - t0)
    save(DATA / "stan.json", stan)
    print(json.dumps(stan, ensure_ascii=False, indent=1))
