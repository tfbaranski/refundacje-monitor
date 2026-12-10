# refundacje-monitor

Monitor procesów refundacyjnych leków (od 2026 r.): od zlecenia MZ do AOTMiT do obwieszczenia refundacyjnego.
Dashboard: **programylekowe.info.pl/refundacje/** (bez kafelka na stronie głównej serwisu).

## Źródła

| Źródło | Co pobieramy | Format |
|---|---|---|
| BIP AOTMiT `bip.aotm.gov.pl/zlecenia-mz-<rok>` | lista zleceń MZ i karty zleceń: produkt, GTIN, podstawa prawna, data wpłynięcia, dokumenty (AW, AWA, UW, SRP, REK…) | HTML + PDF (z warstwą tekstową) |
| BIP AOTMiT – protokoły Rady Przejrzystości | protokoły posiedzeń | PDF |
| `aotm.gov.pl/plany-pracy-rady-przejrzystosci/` | plan posiedzeń RP z programem lekowym (B.xx) | HTML |
| `gov.pl/web/zdrowie` – Komisja Ekonomiczna | harmonogramy negocjacji, raporty z głosowań, protokoły uchwał negatywnych | PDF |
| `gov.pl/web/zdrowie/obwieszczenia-…` i `/leki-refundowane` | obwieszczenia i projekty obwieszczeń: „podsumowanie i nowości” (DOCX), załącznik (XLSX, dopasowanie po GTIN) | DOCX, XLSX |

## Reguły

- **Data wniosku** = data wpłynięcia zlecenia MZ do AOTMiT − 30 dni roboczych (polskie święta, w tym Wigilia od 2025 r.).
- **Horyzont** = 12 miesięcy od daty wniosku; „po terminie” = minęło 12 miesięcy, a produktu nie ma w obwieszczeniu.
- **Wskazanie / program lekowy**: karta zlecenia → tytuł analizy weryfikacyjnej → teksty AWA / APD / rekomendacji / stanowiska → plan RP → obwieszczenie (kod programu przy GTIN) → *szacunek* z substancji już refundowanej w programie → *nie da się oszacować*.
- **Wnioskodawca**: z tekstu AWA / analizy problemu decyzyjnego; w ostateczności z listy zgłaszających uwagi (oznaczone jako szacunek).
- **Etapy**: wniosek → zlecenie → AWA → plan RP → stanowisko RP → rekomendacja → negocjacje KE → uchwała KE → projekt obwieszczenia → obwieszczenie.
- **Zalecenia Prezesa / RP**: słownik w `analysis/zalecenia.py` (obniżenie ceny, pogłębienie RSS, zmiany w programie, kryteria kwalifikacji, ograniczenie populacji, monitorowanie…) – każde zalecenie z cytatem zdania źródłowego.
- Dokumenty KE i RP są dopasowywane po nazwie handlowej (i dacie po zleceniu).

## Działanie

- `.github/workflows/scrape.yml` – codziennie ok. 6:00: `scraper/run.py` → `analysis/build.py` → commit danych do `data/`.
  Nowe dokumenty są kopiowane do wydania (release) `archiwum-<rok>`. Gdy serwery GitHuba nie mają dostępu do stron, uruchom ręcznie z `runner=pl`.
- `.github/workflows/email.yml` – mail po przebiegu, gdy dashboard ma już nowe dane (wt–nd: zmiany; pon: podsumowanie tygodnia).
  Wymaga sekretów: `RESEND_API_KEY`, `MAIL_FROM` (adres w domenie zweryfikowanej w Resend), `MAIL_TO` (po przecinku). Zamiast Resend można podać dowolny SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`).
- Stronę składa repo `przegladarka-programow-lekowych` (`scripts/build_site.sh` → `scripts/build_site.py --shared`).

Lokalnie: `pip install -r requirements.txt && python scraper/run.py && python analysis/build.py && python scripts/build_site.py`.
