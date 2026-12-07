"""Pełna instalacja z `pulsator zainstaluj`: port, usługa, a potem dowód, że usługa pracuje."""

from collections.abc import Callable
from dataclasses import dataclass, field

from pulsator.baza import Baza
from pulsator.instalacja import Kontekst, zainstaluj
from pulsator.instalacja.kontrola import poczekaj_na_usluge
from pulsator.instalacja.port import wybierz_port
from pulsator.system import Polecenia
from pulsator.zegar import Zegar


@dataclass(frozen=True)
class Wynik:
    """Gdzie powstała usługa, z jakim kontekstem (portem) i co instalacja ma do powiedzenia."""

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
    """Sprawdza port, zakłada usługę i czeka na jej pierwszy obieg; inaczej BladInstalacji."""
    kontekst, o_porcie = wybierz_port(kontekst, polecenia, zdalny)
    od = zegar.teraz()
    gdzie = zainstaluj(kontekst, polecenia, baza, pytaj, zdalny)
    poczekaj_na_usluge(kontekst, polecenia, baza, od, czekaj)
    return Wynik(gdzie, kontekst, [o_porcie] if o_porcie else [])
