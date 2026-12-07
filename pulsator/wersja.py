"""Wersja działającego Pulsatora: numer pakietu, krótki commit i data commita, gdy jest znana."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, tzinfo
from html import escape
from importlib import metadata
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

from pulsator.napisy import napisy
from pulsator.system import Polecenia

PAKIET = "pulsator"
KATALOG_KODU = Path(__file__).resolve().parent.parent
DLUGOSC_COMMITA = 7
LIMIT_GITA_S = 5.0
PLIK_WYDANIA = "wydanie.json"
ADRES_SSH = re.compile(r"^(?:ssh://)?git@([^/:]+)[:/](.+)$")


class Metadane(Protocol):
    """Część importlib.metadata.Distribution, której potrzebuje ustalanie wersji."""

    @property
    def version(self) -> str: ...

    def read_text(self, filename: str) -> str | None: ...


@dataclass(frozen=True)
class Wersja:
    numer: str
    commit: str | None
    data: str | None
    adres: str | None

    def do_slownika(self, start_panelu: datetime | None = None) -> dict[str, str | None]:
        """Pole wersja w /api/stan."""
        return {
            "numer": self.numer,
            "commit": self.commit,
            "data": self.data,
            "adres": self.adres,
            "start_panelu": start_panelu.isoformat() if start_panelu else None,
        }


def _metadane_pakietu() -> Metadane | None:
    try:
        return metadata.distribution(PAKIET)
    except metadata.PackageNotFoundError:
        return None


def _direct_url(dystrybucja: Metadane | None) -> dict[str, Any]:
    """Zawartość direct_url.json (PEP 610) albo pusty słownik."""
    if dystrybucja is None:
        return {}
    try:
        dane = json.loads(dystrybucja.read_text("direct_url.json") or "{}")
    except ValueError:
        return {}
    return dane if isinstance(dane, dict) else {}


def adres_commita(url: str | None, commit: str) -> str | None:
    """Strona commita w repozytorium (https) z adresu z metadanych; inny adres daje None."""
    if not url:
        return None
    url = url.removeprefix("git+")
    ssh = ADRES_SSH.match(url)
    if ssh:
        url = f"https://{ssh[1]}/{ssh[2]}"
    czesci = urlsplit(url)
    if czesci.scheme not in ("https", "http") or not czesci.netloc:
        return None
    host = czesci.netloc.rsplit("@", 1)[-1]
    sciezka = czesci.path.rstrip("/").removesuffix(".git")
    return f"{czesci.scheme}://{host}{sciezka}/commit/{commit}"


def _katalog_z_url(url: object) -> Path | None:
    if not isinstance(url, str) or not url.startswith("file:"):
        return None
    return Path(url2pathname(unquote(urlsplit(url).path)))


def _z_gita(polecenia: Polecenia, katalog: Path) -> tuple[str | None, str | None]:
    """Commit i data commita z `git rev-parse` w katalogu kodu; bez repozytorium (None, None)."""
    git = ["git", "-C", str(katalog)]
    wynik = polecenia.uruchom([*git, "rev-parse", "HEAD"], limit_s=LIMIT_GITA_S)
    commit = wynik.wyjscie.strip()
    if wynik.kod != 0 or not commit:
        return None, None
    data = polecenia.uruchom([*git, "show", "-s", "--format=%cI", "HEAD"], limit_s=LIMIT_GITA_S)
    return commit, (data.wyjscie.strip() or None) if data.kod == 0 else None


@dataclass(frozen=True)
class ZrodloKodu:
    """Skąd pochodzi działający kod: pełny commit oraz adres albo katalog repozytorium."""

    numer: str
    commit: str | None
    data: str | None = None
    url: str | None = None
    katalog: Path | None = None


def _z_wydania(plik: Path) -> dict[str, Any]:
    """Plik wydania dokładany do pakietu przy instalacji przez SSH (commit, adres repozytorium)."""
    try:
        dane = json.loads(plik.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dane if isinstance(dane, dict) and dane.get("commit") else {}


def zrodlo_kodu(
    polecenia: Polecenia,
    metadane: Callable[[], Metadane | None] = _metadane_pakietu,
    katalog_kodu: Path = KATALOG_KODU,
) -> ZrodloKodu:
    """Po kolei: plik wydania w pakiecie, metadane instalacji z gita, git rev-parse w katalogu."""
    dystrybucja = metadane()
    numer = dystrybucja.version if dystrybucja is not None else "?"
    wydanie = _z_wydania(katalog_kodu / PAKIET / PLIK_WYDANIA)
    if wydanie:
        url = wydanie.get("url")
        return ZrodloKodu(numer, str(wydanie["commit"]), url=url if isinstance(url, str) else None)
    direct = _direct_url(dystrybucja)
    vcs = direct.get("vcs_info")
    if isinstance(vcs, dict) and vcs.get("vcs") == "git" and vcs.get("commit_id"):
        url = direct.get("url")
        return ZrodloKodu(numer, str(vcs["commit_id"]), url=url if isinstance(url, str) else None)
    katalog = _katalog_z_url(direct.get("url")) if "dir_info" in direct else None
    if katalog is None and (katalog_kodu / ".git").exists():
        katalog = katalog_kodu  # kod uruchomiony wprost z klonu repozytorium
    commit, data = _z_gita(polecenia, katalog) if katalog is not None else (None, None)
    return ZrodloKodu(numer, commit, data, katalog=katalog if commit else None)


def ustal_wersje(
    polecenia: Polecenia,
    metadane: Callable[[], Metadane | None] = _metadane_pakietu,
    katalog_kodu: Path = KATALOG_KODU,
) -> Wersja:
    """Wersja z źródła kodu: numer, krótki commit, data i strona commita, gdy są znane."""
    z = zrodlo_kodu(polecenia, metadane, katalog_kodu)
    if z.commit is None:
        return Wersja(z.numer, None, None, None)
    return Wersja(z.numer, z.commit[:DLUGOSC_COMMITA], z.data, adres_commita(z.url, z.commit))


def _czesci(wersja: Wersja, strefa: tzinfo | None) -> tuple[str, str | None, str | None]:
    """Napis numeru, commit (albo None) i napis daty commita (albo None)."""
    n = napisy()
    numer = n["wersja_pulsator"].replace("{numer}", wersja.numer)
    if not wersja.data:
        return numer, wersja.commit, None
    try:
        d = datetime.fromisoformat(wersja.data).astimezone(strefa)
    except ValueError:
        return numer, wersja.commit, None
    return numer, wersja.commit, n["wersja_z"].replace("{kiedy}", f"{d.day}.{d.month} {d:%H:%M}")


def opis_wersji(wersja: Wersja, strefa: tzinfo | None = None) -> str:
    """Wersja jednym wierszem, jak w pasku panelu: »Pulsator 0.1.0 · 936404c · z 6.12 19:32«."""
    numer, commit, data = _czesci(wersja, strefa)
    czesci = [numer, commit or napisy()["wersja_commit_nieznany"], data]
    return " · ".join(c for c in czesci if c)


def pasek_html(wersja: Wersja, strefa: tzinfo | None = None) -> str:
    """Treść paska wersji w HTML; commit jest odnośnikiem, gdy znany jest adres repozytorium."""
    numer, commit, data = _czesci(wersja, strefa)
    if commit and wersja.adres:
        adres = escape(wersja.adres)
        znak = f'<a href="{adres}" target="_blank" rel="noopener">{escape(commit)}</a>'
    else:
        znak = escape(commit or napisy()["wersja_commit_nieznany"])
    return " · ".join(c for c in [escape(numer), znak, escape(data) if data else None] if c)
