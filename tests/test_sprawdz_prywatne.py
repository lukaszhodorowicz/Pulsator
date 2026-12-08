"""Testy bramki danych prywatnych `skrypty/sprawdz_prywatne.py` na repozytorium tymczasowym.

Zakazane przykłady są składane z kawałków, żeby sam ten plik przechodził bramkę.
"""

import subprocess
import sys
from pathlib import Path

SKRYPT = Path(__file__).resolve().parent.parent / "skrypty" / "sprawdz_prywatne.py"

IP_PRYWATNY = ".".join(["10", "1", "2", "3"])
IP_PUBLICZNY = ".".join(["8", "8", "4", "4"])
DOM_LINUX = "/ho" + "me/" + "ola"
DOM_MAC = "/Us" + "ers/" + "ola"
DOM_WINDOWS = "C:\\" + "Us" + "ers\\" + "ola"
EMAIL = "ola" + "@" + "firma.pl"

DOZWOLONE = """\
serwer = "127.0.0.1"
nasluch = "0.0.0.0"
adresy = ["192.0.2.10", "198.51.100.7", "203.0.113.255"]
wersja = "1.2.3"
sciezki = ["/home/jan/bin", "/Users/user/x", "/home/u/a b", "/home/uzytkownik"]
windows = "C:\\\\Users\\\\jan\\\\p.exe"
znacznik = "/home/<nazwa>/.config"
ssh = ["jan@mac-mini.local", "jan@serwer.lan", "jan@localhost", "jan@192.0.2.10"]
poczta = ["ktos@example.com", "a@dzial.example.org", "1+jan@users.noreply.github.com"]
"""


def _repo(katalog: Path, pliki: dict[str, str | bytes]) -> Path:
    """Repozytorium git z podanymi plikami dodanymi do indeksu."""
    subprocess.run(["git", "init", "-q", str(katalog)], check=True)
    for nazwa, tresc in pliki.items():
        sciezka = katalog / nazwa
        sciezka.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(tresc, bytes):
            sciezka.write_bytes(tresc)
        else:
            sciezka.write_text(tresc, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=katalog, check=True)
    return katalog


def _bramka(katalog: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(SKRYPT), str(katalog)], capture_output=True, text=True
    )


def test_bramka_wskazuje_plik_linie_i_powod_dla_kazdego_rodzaju(tmp_path: Path) -> None:
    """Prywatny adres IP, ścieżki domowe trzech systemów i e-mail dają kod 1 z liniami."""
    tresc = "\n".join(
        [
            "# nic",
            f'host = "{IP_PRYWATNY}"',
            f'dns = "{IP_PUBLICZNY}"',
            f'linux = "{DOM_LINUX}/bin"',
            f'mac = "{DOM_MAC}/x"',
            f"windows = r'{DOM_WINDOWS}\\p.exe'",
            f"kontakt = <{EMAIL}>",
        ]
    )
    repo = _repo(tmp_path / "r", {"pkg/dane.py": tresc + "\n", "ok.txt": DOZWOLONE})
    wynik = _bramka(repo)
    assert wynik.returncode == 1
    assert wynik.stdout.splitlines() == [
        f"pkg/dane.py:2: adres IP {IP_PRYWATNY}",
        f"pkg/dane.py:3: adres IP {IP_PUBLICZNY}",
        f"pkg/dane.py:4: ścieżka domowa {DOM_LINUX}",
        f"pkg/dane.py:5: ścieżka domowa {DOM_MAC}",
        f"pkg/dane.py:6: ścieżka domowa {DOM_WINDOWS}",
        f"pkg/dane.py:7: adres e-mail {EMAIL}",
    ]


def test_bramka_przepuszcza_dozwolone_przyklady(tmp_path: Path) -> None:
    """Adresy do dokumentacji, przykładowe konta, znaczniki i domeny przykładowe dają kod 0."""
    wynik = _bramka(_repo(tmp_path / "r", {"ok.txt": DOZWOLONE}))
    assert (wynik.returncode, wynik.stdout) == (0, "")


def test_bramka_pomija_pliki_binarne_i_niesledzone(tmp_path: Path) -> None:
    """Plik binarny w repozytorium i plik spoza `git ls-files` nie są czytane."""
    binarny = b"\x89PNG\0" + IP_PRYWATNY.encode()
    repo = _repo(tmp_path / "r", {"obraz.png": binarny, "ok.txt": DOZWOLONE})
    (repo / "nowy.txt").write_text(EMAIL, encoding="utf-8")
    wynik = _bramka(repo)
    assert (wynik.returncode, wynik.stdout) == (0, "")
