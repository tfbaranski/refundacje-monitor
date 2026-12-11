"""Archiwum plików w wydaniu (release) GitHuba: każdy nowy dokument trafia jako asset do wydania 'archiwum-<rok>'.
Działa tylko w GitHub Actions (GITHUB_TOKEN, GITHUB_REPOSITORY) i gdy ARCHIWUM=1."""
import os, re, unicodedata

import requests

API = "https://api.github.com"
_rel = {}


def enabled():
    return os.environ.get("ARCHIWUM") == "1" and os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY")


def _h():
    return {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}


LIMIT = 990  # GitHub przyjmuje najwyżej 1000 plików w jednym wydaniu – dalej „archiwum-<rok>-2”, „-3”…


def _release(tag, create=True):
    if tag in _rel:
        return _rel[tag]
    repo = os.environ["GITHUB_REPOSITORY"]
    r = requests.get(f"{API}/repos/{repo}/releases/tags/{tag}", headers=_h(), timeout=60)
    if r.status_code == 404:
        if not create:
            return None
        r = requests.post(f"{API}/repos/{repo}/releases", headers=_h(), timeout=60,
                          json={"tag_name": tag, "name": f"Archiwum dokumentów {tag.replace('archiwum-', '')}",
                                "body": "Kopie dokumentów pobranych przez monitor (AOTMiT, MZ). Dodawane automatycznie."})
    r.raise_for_status()
    rel = r.json()
    names, page = set(), 1
    while True:
        a = requests.get(f"{API}/repos/{repo}/releases/{rel['id']}/assets?per_page=100&page={page}", headers=_h(), timeout=60).json()
        names |= {x["name"] for x in a}
        if len(a) < 100:
            break
        page += 1
    _rel[tag] = (rel, names)
    return _rel[tag]


def _parts(base):
    """Wydania jednego roku: archiwum-2025, archiwum-2025-2, …"""
    out, i = [], 1
    while True:
        t = base if i == 1 else f"{base}-{i}"
        r = _release(t, create=(i == 1))
        if not r:
            return out
        out.append((t, r))
        i += 1


def find(base, name):
    for t, (rel, names) in _parts(base):
        if name in names:
            return asset_url(t, name)
    return None


def exists(url):
    """Czy plik spod adresu archiwum naprawdę jest w wydaniu (wcześniej przy limicie 1000 plików zapisywano błędne adresy)."""
    if not enabled() or not url:
        return bool(url)
    m = re.search(r"/releases/download/(archiwum-\d{4})(?:-\d+)?/([^/]+)$", url)
    return bool(m and find(m[1], m[2]))


def safe_name(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")
    return s[-180:]


def asset_url(tag, name):
    repo = os.environ.get("GITHUB_REPOSITORY", "tfbaranski/refundacje-monitor")
    return f"https://github.com/{repo}/releases/download/{tag}/{name}"


def upload(tag, name, data: bytes):
    """Wgrywa plik (jeśli go jeszcze nie ma) do wydania roku (tag = archiwum-<rok>). Zwraca publiczny URL albo None."""
    if not enabled():
        return None
    name = safe_name(name)
    u = find(tag, name)
    if u:
        return u
    parts = _parts(tag)
    t, (rel, names) = parts[-1]
    if len(names) >= LIMIT:
        t = f"{tag}-{len(parts) + 1}"
        rel, names = _release(t)
    up = rel["upload_url"].split("{")[0]
    r = requests.post(up, params={"name": name}, data=data, timeout=600,
                      headers={**_h(), "Content-Type": "application/octet-stream"})
    if r.status_code != 201:
        print(f"  archiwum: błąd {r.status_code} dla {name}: {r.text[:150]}")
        return None
    names.add(name)
    return asset_url(t, name)
