"""Bramka danych prywatnych: szuka w plikach repozytorium adresów IP, ścieżek domowych i e-maili.

Czyta pliki tekstowe z `git ls-files` (binarne pomija) i kończy się kodem 1 z listą
`plik:linia: powód`, gdy znajdzie:
- adres IPv4 inny niż 127.0.0.1, 0.0.0.0 i adresy do dokumentacji (192.0.2.0/24,
  198.51.100.0/24, 203.0.113.0/24);
- ścieżkę `/home/<nazwa>`, `/Users/<nazwa>` albo `C:\\Users\\<nazwa>` z nazwą spoza
  przykładowych (jan, user, u, uzytkownik) i niebędącą znacznikiem `<...>`;
- adres e-mail w domenie innej niż przykładowa (example.com, example.org, example.net,
  users.noreply.github.com) i niekończącej się na `.local`, `.lan` ani `localhost`.

Uruchom z katalogu repozytorium: `python3 skrypty/sprawdz_prywatne.py [katalog]`.
"""

import argparse
import ipaddress
import re
import subprocess
import sys
from pathlib import Path

DOZWOLONE_IP = {ipaddress.ip_address("127.0.0.1"), ipaddress.ip_address("0.0.0.0")}
SIECI_DOKUMENTACJI = [
    ipaddress.ip_network(s) for s in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
]
NAZWY_PRZYKLADOWE = {"jan", "user", "u", "uzytkownik"}
DOMENY_PRZYKLADOWE = {"example.com", "example.org", "example.net", "users.noreply.github.com"}
KONCOWKI_LOKALNE = (".local", ".lan", "localhost")

WZOR_IP = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w]|\.\d)")
WZOR_SCIEZKI = re.compile(r"(?:/home/|/Users/|[Cc]:\\{1,2}Users\\{1,2})(<[^<>\s]*>|[\w.-]+)")
WZOR_EMAILA = re.compile(r"(?<![\w.+-])[\w.+-]+@((?:[\w-]+\.)+[A-Za-z]{2,})(?![\w-])")


def ip_dozwolony(tekst: str) -> bool:
    """Prawda dla adresu z listy dozwolonych i dla napisu, który nie jest adresem IPv4."""
    try:
        adres = ipaddress.ip_address(tekst)
    except ValueError:
        return True
    return adres in DOZWOLONE_IP or any(adres in siec for siec in SIECI_DOKUMENTACJI)


def nazwa_dozwolona(nazwa: str) -> bool:
    """Prawda dla przykładowej nazwy konta albo znacznika w nawiasach `<...>`."""
    return nazwa in NAZWY_PRZYKLADOWE or (nazwa.startswith("<") and nazwa.endswith(">"))


def domena_dozwolona(domena: str) -> bool:
    """Prawda dla domeny przykładowej (także jej poddomeny) albo sieci lokalnej."""
    domena = domena.lower()
    if domena.endswith(KONCOWKI_LOKALNE):
        return True
    return any(domena == d or domena.endswith("." + d) for d in DOMENY_PRZYKLADOWE)


def trafienia_w_linii(linia: str) -> list[str]:
    """Powody, dla których linia zawiera dane prywatne (pusta lista, gdy nic)."""
    powody: list[str] = []
    for m in WZOR_IP.finditer(linia):
        if not ip_dozwolony(m.group(1)):
            powody.append(f"adres IP {m.group(1)}")
    for m in WZOR_SCIEZKI.finditer(linia):
        if not nazwa_dozwolona(m.group(1)):
            powody.append(f"ścieżka domowa {m.group(0)}")
    for m in WZOR_EMAILA.finditer(linia):
        if not domena_dozwolona(m.group(1)):
            powody.append(f"adres e-mail {m.group(0)}")
    return powody


def pliki_repozytorium(katalog: Path) -> list[str]:
    """Ścieżki plików śledzonych przez git, względem katalogu repozytorium."""
    wynik = subprocess.run(["git", "ls-files", "-z"], cwd=katalog, capture_output=True, check=True)
    return [p for p in wynik.stdout.decode("utf-8").split("\0") if p]


def tekst_pliku(sciezka: Path) -> str | None:
    """Treść pliku tekstowego; None dla pliku binarnego albo nieistniejącego."""
    try:
        dane = sciezka.read_bytes()
    except OSError:
        return None
    if b"\0" in dane:
        return None
    try:
        return dane.decode("utf-8")
    except UnicodeDecodeError:
        return None


def sprawdz(katalog: Path) -> list[str]:
    """Lista trafień `plik:linia: powód` dla wszystkich plików tekstowych repozytorium."""
    trafienia: list[str] = []
    for plik in pliki_repozytorium(katalog):
        tekst = tekst_pliku(katalog / plik)
        if tekst is None:
            continue
        for numer, linia in enumerate(tekst.splitlines(), start=1):
            trafienia.extend(f"{plik}:{numer}: {p}" for p in trafienia_w_linii(linia))
    return trafienia


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("katalog", nargs="?", type=Path, default=Path("."))
    trafienia = sprawdz(parser.parse_args().katalog)
    for t in trafienia:
        print(t)
    if trafienia:
        print(f"Dane prywatne: {len(trafienia)} trafień.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
