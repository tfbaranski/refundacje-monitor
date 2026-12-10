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


def _release(tag):
    if tag in _rel:
        return _rel[tag]
    repo = os.environ["GITHUB_REPOSITORY"]
    r = requests.get(f"{API}/repos/{repo}/releases/tags/{tag}", headers=_h(), timeout=60)
    if r.status_code == 404:
        r = requests.post(f"{API}/repos/{repo}/releases", headers=_h(), timeout=60,
                          json={"tag_name": tag, "name": f"Archiwum dokumentów {tag.split('-')[-1]}",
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


def safe_name(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")
    return s[-180:]


def asset_url(tag, name):
    repo = os.environ.get("GITHUB_REPOSITORY", "tfbaranski/refundacje-monitor")
    return f"https://github.com/{repo}/releases/download/{tag}/{name}"


def upload(tag, name, data: bytes):
    """Wgrywa plik (jeśli go jeszcze nie ma). Zwraca publiczny URL albo None."""
    if not enabled():
        return None
    rel, names = _release(tag)
    name = safe_name(name)
    if name not in names:
        up = rel["upload_url"].split("{")[0]
        r = requests.post(up, params={"name": name}, data=data, timeout=600,
                          headers={**_h(), "Content-Type": "application/octet-stream"})
        if r.status_code not in (201, 422):
            print(f"  archiwum: błąd {r.status_code} dla {name}")
            return None
        names.add(name)
    return asset_url(tag, name)
