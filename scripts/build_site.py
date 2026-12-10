"""Składa stronę dashboardu: site/* + data.json (data/procesy.json + ostatnie zmiany + stan źródeł) -> katalog (domyślnie _site).

python scripts/build_site.py [_site] [--shared]
--shared: wersja do serwisu programylekowe.info.pl (wspólny ../assets/theme.css, linki do strony głównej względne).
"""
import datetime as dt, json, shutil, sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TZ = ZoneInfo("Europe/Warsaw")


def load(p, d=None):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d


def build(out: Path, shared=False):
    pr = load(DATA / "procesy.json", {"procesy": [], "etapy": [], "slownik_zalecen": []})
    stan = load(DATA / "stan.json", {})
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=45)).isoformat()
    zm = []
    for f in sorted((DATA / "zmiany").glob("*.json"))[-3:]:
        zm += [c for c in load(f, []) if c.get("czas", "") >= since]
    data = {"wygenerowano": pr.get("wygenerowano"), "etapy": pr["etapy"], "slownik": pr["slownik_zalecen"], "slownik_powodow": pr.get("slownik_powodow", []),
            "procesy": pr["procesy"], "zmiany": sorted(zm, key=lambda c: c["czas"], reverse=True)[:400],
            "zrodla": stan.get("zrodla", {}), "ostatni_przebieg": stan.get("ostatni_przebieg")}
    out.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "site").rglob("*"):
        if shared and "assets" in f.relative_to(ROOT / "site").parts:
            continue
        if f.is_file():
            t = out / f.relative_to(ROOT / "site")
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, t)
    if shared:
        ix = out / "index.html"
        h = ix.read_text(encoding="utf-8").replace('href="assets/theme.css"', 'href="../assets/theme.css"')
        h = h.replace('href="https://programylekowe.info.pl/"', 'href="../"')
        ix.write_text(h, encoding="utf-8")
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    meta = {"wygenerowano": dt.datetime.now(TZ).isoformat(timespec="minutes"), "dane": pr.get("wygenerowano"), "procesy": len(pr["procesy"])}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"Strona: {len(pr['procesy'])} procesów -> {out}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    build(Path(args[0]) if args else ROOT / "_site", shared="--shared" in sys.argv)
