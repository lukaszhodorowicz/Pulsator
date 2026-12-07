"""Pełna instalacja z `pulsator zainstaluj`: port (dla panelu), usługa i dowód, że pracuje."""

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from pulsator.baza import Baza
from pulsator.instalacja import Kontekst, zainstaluj
from pulsator.instalacja.kontrola import poczekaj_na_usluge
from pulsator.instalacja.port import sprawdz_port
from pulsator.system import Polecenia
from pulsator.zegar import Zegar


@dataclass(frozen=True)
class Wynik:
    """Gdzie powstała usługa, z jakim kontekstem i co instalacja ma do powiedzenia."""

    gdzie: str
    kontekst: Kontekst
    komunikaty: list[str] = field(default_factory=list)


def zainstaluj_i_sprawdz(
    kontekst: Kontekst,
    polecenia: Polecenia,
    baza: Baza,
    zegar: Zegar,
    pytaj: Callable[[str], str],
    czekaj: Callable[[float], None],
    zdalny: bool = False,
) -> Wynik:
    """Zakłada usługę (z sprawdzeniem portu dla panelu) i czeka na pierwszy obieg zbieracza."""
    if zdalny or kontekst.tylko_zbieracz:
        kontekst = replace(kontekst, tylko_zbieracz=True)
    else:
        sprawdz_port(kontekst, polecenia)
    od = zegar.teraz()
    gdzie = zainstaluj(kontekst, polecenia, baza, pytaj, czekaj)
    poczekaj_na_usluge(kontekst, polecenia, baza, od, czekaj)
    return Wynik(gdzie, kontekst)
