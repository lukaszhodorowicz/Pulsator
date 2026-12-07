"""Co pracuje w tej chwili w systemd i launchd: jeden szybki odczyt na źródło dla /api/trwa."""

from datetime import UTC, datetime, timedelta

from pulsator.model import Automat
from pulsator.system import Polecenia

SYSTEMCTL = ["systemctl", "--user", "show", "--timestamp=unix", "-p"]
POLA_TRWANIA = "Id,Type,ActiveState,SubState,InactiveExitTimestamp"
LAUNCHCTL = ["launchctl", "list"]
LIMIT_S = 5.0

Trwajace = dict[str, datetime | None]


def _chwila_unix(wartosc: str) -> datetime | None:
    """Znacznik z `--timestamp=unix` (@<sekundy>) jako chwila w UTC; pusty albo zero → None."""
    try:
        sekundy = int(wartosc.lstrip("@"))
    except ValueError:
        return None
    return datetime.fromtimestamp(sekundy, UTC) if sekundy > 0 else None


def _bloki(wyjscie: str) -> list[dict[str, str]]:
    """Wydruk `systemctl show` dla wielu jednostek: bloki klucz=wartość rozdzielone pustą linią."""
    bloki: list[dict[str, str]] = []
    for blok in wyjscie.split("\n\n"):
        pola = dict(linia.split("=", 1) for linia in blok.splitlines() if "=" in linia)
        if pola:
            bloki.append(pola)
    return bloki


def _pracuje(pola: dict[str, str], porowy: bool) -> bool:
    """Jednostka w trakcie przebiegu.

    Usługa Type=oneshot pracuje w stanie activating; usługa timera innego typu także w stanie
    active/running. Usługa bez pory w stanie active to »chodzi«, a nie przebieg, a
    activating/auto-restart to czekanie na ponowny start po błędzie.
    """
    stan, podstan = pola.get("ActiveState", ""), pola.get("SubState", "")
    if stan == "activating":
        return podstan != "auto-restart" and (porowy or pola.get("Type") == "oneshot")
    return porowy and stan == "active" and podstan == "running"


def trwajace_systemd(polecenia: Polecenia, automaty: list[Automat]) -> Trwajace:
    """Automaty systemd, których usługa właśnie pracuje, z chwilą startu (jedno `show`)."""
    jednostki = {a.id.removeprefix("systemd:"): a for a in automaty}
    if not jednostki:
        return {}
    wynik = polecenia.uruchom([*SYSTEMCTL, POLA_TRWANIA, *jednostki], limit_s=LIMIT_S)
    if wynik.kod != 0:
        return {}
    trwajace: Trwajace = {}
    for pola in _bloki(wynik.wyjscie):
        automat = jednostki.get(pola.get("Id", ""))
        if automat is not None and _pracuje(pola, automat.rodzaj == "porowy"):
            trwajace[automat.id] = _chwila_unix(pola.get("InactiveExitTimestamp", ""))
    return trwajace


def _czas_od_startu(tekst: str) -> timedelta | None:
    """Pole etime z `ps` ([[dni-]godz:]min:s) jako odcinek czasu."""
    dni, _, reszta = tekst.strip().rpartition("-")
    try:
        czesci = [int(c) for c in reszta.split(":")]
        if not 2 <= len(czesci) <= 3:
            return None
        godziny = czesci[0] if len(czesci) == 3 else 0
        return timedelta(
            days=int(dni) if dni else 0, hours=godziny, minutes=czesci[-2], seconds=czesci[-1]
        )
    except ValueError:
        return None


def trwajace_launchd(polecenia: Polecenia, automaty: list[Automat], teraz: datetime) -> Trwajace:
    """Agenci launchd z porą, którzy mają PID w `launchctl list`; start z czasu życia procesu."""
    etykiety = {a.id.removeprefix("launchd:"): a for a in automaty if a.rodzaj == "porowy"}
    if not etykiety:
        return {}
    wynik = polecenia.uruchom(LAUNCHCTL, limit_s=LIMIT_S)
    if wynik.kod != 0:
        return {}
    trwajace: Trwajace = {}
    for linia in wynik.wyjscie.splitlines():
        pola = linia.split(None, 2)
        if len(pola) != 3 or not pola[0].isdigit() or pola[2].strip() not in etykiety:
            continue
        ps = polecenia.uruchom(["ps", "-o", "etime=", "-p", pola[0]], limit_s=LIMIT_S)
        od_startu = _czas_od_startu(ps.wyjscie) if ps.kod == 0 else None
        automat = etykiety[pola[2].strip()]
        trwajace[automat.id] = teraz - od_startu if od_startu is not None else None
    return trwajace
