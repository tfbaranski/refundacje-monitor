"""Raport e-mail o zmianach w procesach refundacyjnych (ten sam mechanizm co w nfz_przetargi).

  python scripts/email_report.py zmiany    – zmiany od ostatniej wysyłki; gdy ich brak, nic nie wysyła
  python scripts/email_report.py tydzien   – podsumowanie 7 dni (poniedziałek, wysyłane zawsze)
  --podglad [KATALOG]                      – nie wysyła, zapisuje raport.html (domyślnie _email)

Wysyłka przez Resend (SMTP smtp.resend.com, użytkownik „resend”, hasło = klucz API):
  RESEND_API_KEY, MAIL_FROM (adres w domenie zweryfikowanej w Resend), MAIL_TO (adresy po przecinku).
Klucz Resend może być też w SMTP_PASSWORD (bez SMTP_HOST). Alternatywnie dowolny SMTP: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD. Bez klucza i SMTP_HOST działa jak --podglad.
"""
import datetime as dt, html, json, os, re, smtplib, ssl, sys
from email.message import EmailMessage
from email.utils import make_msgid, formatdate, parseaddr, formataddr
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TZ = ZoneInfo("Europe/Warsaw")
DASH = os.environ.get("DASHBOARD_URL", "https://programylekowe.info.pl/refundacje/")
STATE = DATA / "email" / "stan.json"
MON = ["", "stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września", "października", "listopada", "grudnia"]
GROUPS = [  # (klucz, tytuł, kolor, funkcja przynależności)
    ("rek", "Rekomendacje i stanowiska", "#a8643a", lambda c: c["rodzaj"] == "rekomendacja" or (c["rodzaj"] == "dokument" and c.get("typ") in ("REK", "SRP"))),
    ("ke", "Komisja Ekonomiczna", "#6b7d68", lambda c: c.get("etap") in ("ke", "ke_wynik")),
    ("obw", "Obwieszczenia i projekty", "#2f6b3a", lambda c: c.get("etap") in ("projekt", "obwieszczenie")),
    ("rp", "Rada Przejrzystości (plan, protokoły)", "#5d7388", lambda c: c.get("etap") == "rp_plan"),
    ("nowe", "Nowe zlecenia MZ", "#3b3834", lambda c: c["rodzaj"] == "nowy_proces"),
    ("dok", "Nowe dokumenty AOTMiT (analizy, uwagi)", "#8a7a62", lambda c: c["rodzaj"] == "dokument"),
    ("status", "Zmiany etapu", "#6b6b66", lambda c: c["rodzaj"] == "status"),
]


def ts(s):
    return dt.datetime.fromisoformat(s).astimezone(TZ)


def load_changes(since):
    out = []
    for f in sorted((DATA / "zmiany").glob("*.json")):
        out += [c for c in json.loads(f.read_text(encoding="utf-8")) if c.get("czas") and ts(c["czas"]) > since]
    return out


def group(changes):
    g = {k: [] for k, *_ in GROUPS}
    for c in changes:
        for k, _, _, f in GROUPS:
            if f(c):
                g[k].append(c)
                break
    return g


def esc(s):
    return html.escape(str(s or ""))


def render(groups, period, n_all):
    rows = []
    for k, title, col, _ in GROUPS:
        items = groups[k]
        if not items:
            continue
        rows.append(f'<tr><td style="padding:20px 0 6px;font:700 16px Arial,sans-serif;color:{col};border-bottom:2px solid {col}">{title} '
                    f'<span style="font-weight:400;color:#6b6b66">({len(items)})</span></td></tr>')
        by = {}
        for c in items:
            by.setdefault(c["id"], []).append(c)
        for pid, cs in by.items():
            prod = esc(cs[0].get("produkt") or pid)
            prog = f' <span style="font:12px monospace;background:#efece6;padding:1px 5px;border-radius:4px">{esc(cs[0]["program"])}</span>' if cs[0].get("program") else ""
            lis = "".join(f'<li style="margin:2px 0">{(f"<a href={chr(34)}{esc(c["url"])}{chr(34)} style={chr(34)}color:#1d1d1b{chr(34)}>" + esc(c["opis"]) + "</a>") if c.get("url") else esc(c["opis"])}</li>' for c in cs[:8])
            rows.append(f'<tr><td style="padding:10px 0;border-bottom:1px solid #e4e1da;font:14px Arial,sans-serif;color:#1d1d1b">'
                        f'<a href="{DASH}#id={quote(pid, safe="")}" style="color:#1d1d1b;font-weight:700;text-decoration:none">{prod}</a>{prog} '
                        f'<span style="color:#6b6b66">· zlecenie {esc(pid)}</span><ul style="margin:4px 0 0 18px;padding:0;color:#3b3834">{lis}</ul></td></tr>')
    if not rows:
        rows.append('<tr><td style="padding:14px 0;font:14px Arial,sans-serif;color:#6b6b66">Brak zmian w tym okresie.</td></tr>')
    return f"""<!DOCTYPE html><html><body style="margin:0;background:#f6f4f0"><table role="presentation" width="100%" style="background:#f6f4f0"><tr><td align="center" style="padding:20px">
<table role="presentation" width="680" style="max-width:680px;background:#fff;border:1px solid #e4e1da;border-radius:10px;padding:22px">
<tr><td style="font:700 20px Arial,sans-serif;color:#1d1d1b">Procesy refundacyjne – zmiany</td></tr>
<tr><td style="font:14px Arial,sans-serif;color:#6b6b66;padding-top:2px">{esc(period)} · {n_all} zmian · <a href="{DASH}" style="color:#1d1d1b">otwórz dashboard</a></td></tr>
{''.join(rows)}
<tr><td style="padding-top:18px;font:12px Arial,sans-serif;color:#6b6b66">Źródła: BIP AOTMiT, AOTMiT (plan RP), MZ (Komisja Ekonomiczna, obwieszczenia). Raport automatyczny repozytorium refundacje-monitor.</td></tr>
</table></td></tr></table></body></html>"""


def text_version(groups, period):
    out = [f"Procesy refundacyjne – zmiany ({period})", DASH, ""]
    for k, title, _, _ in GROUPS:
        if groups[k]:
            out.append(f"== {title} ({len(groups[k])})")
            out += [f"- {c.get('produkt') or c['id']} [{c['id']}]: {c['opis']}" for c in groups[k]]
            out.append("")
    return "\n".join(out)


def smtp_conf():
    if os.environ.get("SMTP_HOST"):
        return os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT") or 465), os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"]
    key = os.environ.get("RESEND_API_KEY") or os.environ.get("SMTP_PASSWORD")  # klucz Resend może być zapisany jako SMTP_PASSWORD
    if key:
        return "smtp.resend.com", 465, os.environ.get("SMTP_USER") or "resend", key
    return None


DOMYSLNY_NADAWCA = "Monitor refundacji <raporty@programylekowe.info.pl>"
DARMOWE = {"gmail.com", "googlemail.com", "wp.pl", "o2.pl", "onet.pl", "interia.pl", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com"}


def nadawca():
    """Nadawca w formacie przyjmowanym przez Resend: „Nazwa <adres@domena>” (odporny na spacje, cudzysłowy, nową linię)."""
    raw = (os.environ.get("MAIL_FROM") or os.environ.get("SMTP_USER") or "").strip().strip('"\'').strip()
    name, addr = parseaddr(raw)
    if "@" not in addr:
        m = re.search(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", raw)
        addr = m.group(0) if m else addr
    if "@" not in addr or addr.split("@")[1].lower() in DARMOWE:
        # Resend wysyła tylko z domen zweryfikowanych na koncie – tak jak przetargi NFZ: raporty@programylekowe.info.pl
        print("MAIL_FROM nie jest adresem w zweryfikowanej domenie – używam", DOMYSLNY_NADAWCA)
        return DOMYSLNY_NADAWCA
    print("Nadawca: adres w domenie", addr.split("@")[1], "| nazwa:", "tak" if name else "nie")
    return formataddr((name or "Monitor refundacji", addr))


def send(msg):
    host, port, user, pwd = smtp_conf()
    ctx = ssl.create_default_context()
    s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=60) if port == 465 else smtplib.SMTP(host, port, timeout=60)
    with s:
        if port != 465:
            s.starttls(context=ctx)
        s.login(user, pwd)
        s.send_message(msg)


def main():
    args = sys.argv[1:]
    mode = "tydzien" if "tydzien" in args else "zmiany"
    print("Ustawione:", ", ".join(k for k in ("RESEND_API_KEY", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_FROM", "MAIL_TO") if os.environ.get(k)) or "brak")
    preview = "--podglad" in args or not smtp_conf()
    if not preview and not (os.environ.get("MAIL_FROM") and os.environ.get("MAIL_TO")):
        sys.exit("Brak sekretu MAIL_FROM albo MAIL_TO – nie wysyłam.")
    outdir = ROOT / "_email"
    now = dt.datetime.now(TZ)
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if mode == "tydzien":
        since = now - dt.timedelta(days=7)
        period = f"{since.day} {MON[since.month]} – {now.day} {MON[now.month]} {now.year}"
    else:
        since = ts(state["ostatnia_wysylka"]) if state.get("ostatnia_wysylka") else now - dt.timedelta(days=1)
        period = f"od {since:%d.%m %H:%M} do {now:%d.%m %H:%M}"
    ch = load_changes(since)
    g = group(ch)
    if mode == "zmiany" and not ch:
        print("Brak zmian – nie wysyłam.")
        return
    body = render(g, period, len(ch))
    outdir.mkdir(exist_ok=True)
    (outdir / "raport.html").write_text(body, encoding="utf-8")
    key = [("rek", "rekomendacje"), ("ke", "KE"), ("obw", "obwieszczenia"), ("nowe", "nowe zlecenia")]
    summ = " · ".join(f"{lab} {len(g[k])}" for k, lab in key if g[k]) or f"{len(ch)} zmian"
    subj = (f"Refundacje – tydzień do {now:%d.%m}: " if mode == "tydzien" else "Refundacje: ") + summ
    if preview:
        print(f"Podgląd: {outdir / 'raport.html'} · temat: {subj}")
        return
    msg = EmailMessage()
    msg["Subject"], msg["From"] = subj, nadawca()
    msg["To"] = os.environ["MAIL_TO"]
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain="programylekowe.info.pl")
    msg.set_content(text_version(g, period))
    msg.add_alternative(body, subtype="html")
    send(msg)
    state["ostatnia_wysylka"] = now.isoformat(timespec="seconds")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wysłano: {subj}")


if __name__ == "__main__":
    main()
