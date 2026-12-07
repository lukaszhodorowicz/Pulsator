"""Kondycja zbieracza: co `stan --json` mówi o obiegu i usłudze i kiedy to znaczy brak danych."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from pulsator.baza import Baza
from pulsator.instalacja import Kontekst
from pulsator.instalacja.kontrola import dziennik_uslugi, usluga_dziala
from pulsator.napisy import napisy
from pulsator.system import Polecenia
from pulsator.zbieracz import ostatni_obieg

LIMIT_OBIEGU = timedelta(minutes=3)


def opis_zbieracza(
    baza: Baza, teraz: datetime, kontekst: Kontekst, polecenia: Polecenia
) -> dict[str, Any]:
    """Pole `zbieracz` stanu: ostatni obieg, czy usługa działa i ostatnia linia dziennika.

    Dziennik czytam tylko wtedy, gdy coś jest nie tak, żeby zdrowy odczyt co minutę był tani.
    """
    obieg = ostatni_obieg(baza)
    dziala = usluga_dziala(kontekst, polecenia)
    zdrowy = dziala is not False and obieg is not None and teraz - obieg <= LIMIT_OBIEGU
    linie = [] if zdrowy else dziennik_uslugi(kontekst, polecenia, 1)
    return {
        "ostatni_obieg": obieg.isoformat() if obieg else None,
        "usluga_dziala": dziala,
        "dziennik": linie[-1] if linie else None,
    }


def _chwila(tekst: object) -> datetime | None:
    if not isinstance(tekst, str):
        return None
    try:
        return datetime.fromisoformat(tekst)
    except ValueError:
        return None


def powod_bez_danych(stan: Mapping[str, Any], teraz: datetime) -> str | None:
    """Zdanie dla panelu, gdy Pulsator z tego stanu nie zbiera danych; None, gdy zbiera.

    Wiek obiegu liczę zegarem tamtego komputera (pole `teraz` stanu), a `teraz` jest zapasem.
    Stan bez pola `zbieracz` pochodzi ze starszej wersji i niczego nie przesądza.
    """
    zbieracz = stan.get("zbieracz")
    if not isinstance(zbieracz, dict):
        return None
    n = napisy()
    obieg = _chwila(zbieracz.get("ostatni_obieg"))
    try:
        wiek = (_chwila(stan.get("teraz")) or teraz) - obieg if obieg else None
    except TypeError:
        wiek = None
    if zbieracz.get("usluga_dziala") is False:
        powod = n["zbieracz_usluga_nie_dziala"]
    elif wiek is None:
        powod = n["zbieracz_brak_obiegu"]
    elif wiek > LIMIT_OBIEGU:
        minuty = str(int(wiek.total_seconds() // 60))
        powod = n["zbieracz_stary_obieg"].replace("{minuty}", minuty)
    else:
        return None
    tekst = n["zbieracz_nie_zbiera"].replace("{powod}", powod)
    linia = zbieracz.get("dziennik")
    if isinstance(linia, str) and linia.strip():
        tekst += " " + n["zbieracz_dziennik"].replace("{linia}", linia.strip())
    return tekst
