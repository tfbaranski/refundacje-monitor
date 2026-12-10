"""Zapisuje dane do repozytorium (po przebiegu scrapera). Odporne na równoległe przebiegi."""
import subprocess, sys, time, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
def git(*a, check=True):
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode: print(r.stdout, r.stderr)
    return r
msg = sys.argv[1] if len(sys.argv) > 1 else "Dane"
git("config", "user.name", "refundacje-monitor"); git("config", "user.email", "actions@github.com")
git("add", "-A", "data")
if git("diff", "--cached", "--quiet", check=False).returncode == 0:
    print("Brak zmian w danych"); sys.exit(0)
git("commit", "-qm", msg)
for i in range(1, 6):
    if git("pull", "-q", "--rebase", "-X", "theirs", "origin", "main", check=False).returncode:
        git("rebase", "--abort", check=False); time.sleep(5); continue
    if git("push", "-q", "origin", "HEAD:main", check=False).returncode == 0:
        print("Wypchnięto"); sys.exit(0)
    time.sleep(7 * i)
print("Nie udało się wypchnąć danych"); sys.exit(1)
