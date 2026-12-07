"""Pakiet Pulsatora z commita komputera głównego: archiwum z gita z dołożonym plikiem wydania."""

import gzip
import io
import json
import tarfile
from dataclasses import dataclass
from pathlib import Path

from pulsator.napisy import napisy
from pulsator.system import Polecenia
from pulsator.wersja import DLUGOSC_COMMITA, PAKIET, PLIK_WYDANIA, ZrodloKodu
from pulsator.zdalne.komputery import BladKomputera

LIMIT_KLONU_S = 300.0
LIMIT_ARCHIWUM_S = 60.0
SCIEZKI_PAKIETU = ("pyproject.toml", "README.md", PAKIET)


class BladPakietu(BladKomputera):
    """Pakietu nie da się przygotować; treść mówi dlaczego i co zrobić."""


@dataclass(frozen=True)
class Pakiet:
    """Gotowe archiwum tar.gz ze źródłami jednego commita."""

    plik: Path
    commit: str

    @property
    def krotki_commit(self) -> str:
        return self.commit[:DLUGOSC_COMMITA]


def _git(polecenia: Polecenia, argumenty: list[str], limit_s: float) -> None:
    wynik = polecenia.uruchom(["git", *argumenty], limit_s=limit_s)
    if wynik.kod != 0:
        opis = (wynik.blad or wynik.wyjscie).strip() or f"kod {wynik.kod}"
        raise BladPakietu(napisy()["komputer_blad_gita"].replace("{opis}", opis))


def _dopisz_wydanie(plik_tar: Path, przedrostek: str, zrodlo: ZrodloKodu) -> bytes:
    """Dokłada pulsator/wydanie.json do archiwum i zwraca całość spakowaną gzipem."""
    tresc = json.dumps({"commit": zrodlo.commit, "url": zrodlo.url}).encode()
    with tarfile.open(plik_tar, "a") as tar:
        wpis = tarfile.TarInfo(f"{przedrostek}{PAKIET}/{PLIK_WYDANIA}")
        wpis.size = len(tresc)
        wpis.mode = 0o644
        tar.addfile(wpis, io.BytesIO(tresc))
    return gzip.compress(plik_tar.read_bytes(), mtime=0)


def przygotuj_pakiet(polecenia: Polecenia, zrodlo: ZrodloKodu, katalog: Path) -> Pakiet:
    """Buduje w `katalog` archiwum z commita `zrodlo`, używając dostępu tego komputera do gita.

    Kod z klonu repozytorium idzie wprost z niego; instalacja z adresu gita klonuje ten adres.
    """
    if not zrodlo.commit:
        raise BladPakietu(napisy()["komputer_brak_commita"])
    repozytorium = zrodlo.katalog
    if repozytorium is None:
        if not zrodlo.url:
            raise BladPakietu(napisy()["komputer_brak_repozytorium"])
        repozytorium = katalog / "repozytorium"
        _git(
            polecenia,
            [
                "clone",
                "--quiet",
                "--no-checkout",
                zrodlo.url.removeprefix("git+"),
                str(repozytorium),
            ],
            LIMIT_KLONU_S,
        )
    krotki = zrodlo.commit[:DLUGOSC_COMMITA]
    przedrostek = f"{PAKIET}-{krotki}/"
    plik_tar = katalog / f"{PAKIET}-{krotki}.tar"
    _git(
        polecenia,
        [
            "-C",
            str(repozytorium),
            "archive",
            "--format=tar",
            f"--prefix={przedrostek}",
            "-o",
            str(plik_tar),
            zrodlo.commit,
            *SCIEZKI_PAKIETU,
        ],
        LIMIT_ARCHIWUM_S,
    )
    plik = katalog / f"{PAKIET}-{krotki}.tar.gz"
    plik.write_bytes(_dopisz_wydanie(plik_tar, przedrostek, zrodlo))
    return Pakiet(plik, zrodlo.commit)
