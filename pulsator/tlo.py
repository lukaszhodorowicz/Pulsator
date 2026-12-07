"""Pętle pracy w tle: zbieracz automatów i odpytywanie zdalnych komputerów bez serwera WWW."""

import asyncio
import contextlib
import platform
import signal
from collections.abc import AsyncIterator, Callable
from functools import partial

from pulsator.baza import Baza
from pulsator.sledzenie import napraw_sciezki_w_crontabie
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.zbieracz import ODSTEP_S, Zrodla, petla_zbieracza
from pulsator.zdalne import petla_zdalnych
from pulsator.zegar import Zegar
from pulsator.zrodla.cron import cron_na_obiegi
from pulsator.zrodla.harmonogram_windows import ZrodloHarmonogramWindows
from pulsator.zrodla.launchd import ZrodloLaunchd
from pulsator.zrodla.systemd import ZrodloSystemd


def domyslne_zrodla(zegar: Zegar, polecenia: Polecenia | None = None) -> Callable[[], Zrodla]:
    """Źródła tego komputera; niedostępne (np. systemd na Macu) zbieracz pomija.

    Cron i systemd powstają co obieg od nowa (cron ze wspólną pamięcią dziennika crona).
    Launchd i Harmonogram Windows składają historię z różnicy kolejnych odczytów, więc żyją
    przez cały czas pracy usługi.
    """
    system = polecenia or SystemowePolecenia()
    cron = cron_na_obiegi(system, zegar)
    launchd = ZrodloLaunchd(polecenia=system, zegar=zegar)
    windows = ZrodloHarmonogramWindows(system, platform.node())

    def zrodla() -> Zrodla:
        return {
            "cron": cron(),
            "systemd": ZrodloSystemd(system, platform.node()),
            "launchd": launchd,
            "harmonogram": windows,
        }

    return zrodla


@contextlib.asynccontextmanager
async def praca_w_tle(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    program: str,
    zrodla: Callable[[], Zrodla] | None = None,
    odstep_s: float = ODSTEP_S,
) -> AsyncIterator[None]:
    """Uruchamia pętlę zbieracza i pętlę zdalnych komputerów; przy wyjściu obie zamyka."""
    zrodla_obiegu = zrodla or domyslne_zrodla(zegar, polecenia)
    # Wiersze crona z samym `pulsator uruchom` dostają pełną ścieżkę: przy starcie i co obieg.
    napraw_sciezki = partial(
        napraw_sciezki_w_crontabie, polecenia, zegar, baza.sciezka.parent, program
    )
    await asyncio.to_thread(napraw_sciezki)
    zadanie = asyncio.create_task(
        petla_zbieracza(
            baza, zrodla_obiegu, zegar, odstep_s=odstep_s, przed_obiegiem=napraw_sciezki
        )
    )
    zadanie_zdalne = asyncio.create_task(petla_zdalnych(baza, polecenia, zegar))
    try:
        yield
    finally:
        for z in (zadanie, zadanie_zdalne):
            z.cancel()
        for z in (zadanie, zadanie_zdalne):
            with contextlib.suppress(asyncio.CancelledError):
                await z


async def czekaj_na_koniec(stop: asyncio.Event | None = None) -> None:
    """Czeka na sygnał zakończenia (SIGINT/SIGTERM) albo ustawienie zdarzenia `stop`."""
    koniec = stop or asyncio.Event()
    if stop is None:
        petla = asyncio.get_running_loop()
        for sygnal in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError, ValueError):
                petla.add_signal_handler(sygnal, koniec.set)
    await koniec.wait()


async def pracuj(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    program: str,
    zrodla: Callable[[], Zrodla] | None = None,
    odstep_s: float = ODSTEP_S,
    stop: asyncio.Event | None = None,
) -> None:
    """Pracuje w tle jako sam zbieracz bez serwera WWW aż do sygnału zakończenia."""
    async with praca_w_tle(baza, polecenia, zegar, program, zrodla, odstep_s):
        await czekaj_na_koniec(stop)


def uruchom_zbieracz(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    program: str,
    zrodla: Callable[[], Zrodla] | None = None,
    odstep_s: float = ODSTEP_S,
    stop: asyncio.Event | None = None,
) -> int:
    """Uruchamia pętlę zbieracza bez serwera WWW i zawsze zamyka bazę przy wyjściu."""
    try:
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(pracuj(baza, polecenia, zegar, program, zrodla, odstep_s, stop))
    finally:
        baza.zamknij()
    return 0
