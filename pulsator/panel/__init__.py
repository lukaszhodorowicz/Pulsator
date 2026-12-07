"""Aplikacja starlette panelu za bramką logowania: strona, stan, zbieracz, skille, sterowanie."""

import asyncio
import contextlib
import platform
import re
from collections.abc import AsyncIterator, Callable, Mapping
from functools import partial
from html import escape
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import pulsator.trwa
from pulsator.baza import Baza
from pulsator.dostep import Dostep
from pulsator.harmonogram import Harmonogram, domyslny_harmonogram, sciezka_pulsatora
from pulsator.napisy import napisy
from pulsator.operacje import (
    BladOperacji,
    pobierz_skille,
    pobierz_stan,
    pobierz_szczegoly,
    utworz_automat,
)
from pulsator.panel.akcje import trasy_akcji
from pulsator.panel.bramka import Bramka, trasy_logowania
from pulsator.panel.komputery import trasy_komputerow
from pulsator.panel.leniwy_harmonogram import LeniwyHarmonogram
from pulsator.sledzenie import napraw_sciezki_w_crontabie
from pulsator.sterowanie import Sterownik, domyslne_sterowniki
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.szczegoly import parametry_stronicowania
from pulsator.wersja import ZrodloKodu, ustal_wersje, zrodlo_kodu
from pulsator.zbieracz import Zrodla, petla_zbieracza
from pulsator.zdalne import (
    odswiez_komputer,
    petla_zdalnych,
    pobierz_skille_zdalne,
    pobierz_szczegoly_zdalne,
    rozpoznaj_komputer,
    stan_z_migawki,
    utworz_automat_zdalny,
)
from pulsator.zegar import SystemowyZegar, Zegar
from pulsator.zrodla.cron import cron_na_obiegi
from pulsator.zrodla.harmonogram_windows import ZrodloHarmonogramWindows
from pulsator.zrodla.launchd import ZrodloLaunchd
from pulsator.zrodla.systemd import ZrodloSystemd

STATYCZNE = Path(__file__).parent / "statyczne"
KLUCZ_NAPISU = re.compile(r"{{(\w+)}}")


def strona_z_napisami() -> str:
    """index.html z kluczami {{klucz}} zamienionymi na napisy z pl.json."""
    szablon = (STATYCZNE / "index.html").read_text(encoding="utf-8")
    return KLUCZ_NAPISU.sub(lambda m: escape(napisy()[m.group(1)]), szablon)


def _blad(klucz: str, kod: int) -> JSONResponse:
    return JSONResponse({"blad": napisy()[klucz]}, status_code=kod)


def domyslne_zrodla(zegar: Zegar, polecenia: Polecenia | None = None) -> Callable[[], Zrodla]:
    """Źródła tego komputera; niedostępne (np. systemd na Macu) zbieracz pomija.

    Cron i systemd powstają co obieg od nowa (cron ze wspólną pamięcią dziennika crona).
    Launchd i Harmonogram Windows składają historię z różnicy kolejnych odczytów, więc żyją
    przez cały czas pracy panelu.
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


def utworz_aplikacje(
    baza: Baza | None = None,
    zegar: Zegar | None = None,
    zrodla: Callable[[], Zrodla] | None = None,
    sterowniki: Mapping[str, Sterownik] | None = None,
    polecenia: Polecenia | None = None,
    harmonogram: Harmonogram | None = None,
    katalog_claude: Path | None = None,
    dostep: Dostep | None = None,
    program: str | None = None,
    zrodlo_pakietu: Callable[[], ZrodloKodu] | None = None,
) -> Starlette:
    """Panel za bramką logowania; bez podanego dostępu hasło z pliku ustawień (brak = BrakHasla).

    `program` to ścieżka `pulsator` do wierszy crona (domyślnie obok bieżącego Pythona).
    Wersję (pasek na dole panelu i okna logowania) panel ustala raz, przy starcie.
    `zrodlo_pakietu` podaje commit i repozytorium do instalacji na zdalnym komputerze.
    """
    zegar_panelu = zegar or SystemowyZegar()
    dostep_panelu = dostep or Dostep.z_pliku(zegar_panelu)
    baza_panelu = baza or Baza()
    polecenia_panelu = polecenia or SystemowePolecenia()
    program_panelu = program or sciezka_pulsatora()
    wersja = ustal_wersje(polecenia_panelu)
    start_panelu = zegar_panelu.teraz()
    zrodla_panelu = zrodla or domyslne_zrodla(zegar_panelu, polecenia_panelu)
    harmonogram_panelu: Harmonogram = (
        harmonogram
        if harmonogram is not None
        else LeniwyHarmonogram(
            lambda: domyslny_harmonogram(
                polecenia=polecenia_panelu,
                zegar=zegar_panelu,
                katalog_kopii=baza_panelu.sciezka.parent / "kopie-crontab",
                polecenie_pulsatora=program_panelu,
            )
        )
    )
    sterowniki_panelu = sterowniki or domyslne_sterowniki(
        polecenia_panelu,
        zegar_panelu,
        harmonogram_panelu,
        program_panelu,
        katalog_danych=baza_panelu.sciezka.parent,
    )

    # Wiersze crona z samym `pulsator uruchom` dostają pełną ścieżkę: przy starcie i co obieg.
    napraw_sciezki = partial(
        napraw_sciezki_w_crontabie,
        polecenia_panelu, zegar_panelu, baza_panelu.sciezka.parent, program_panelu,
    )  # fmt: skip

    czujnik_trwania = pulsator.trwa.CzujnikTrwania(baza_panelu, polecenia_panelu, zegar_panelu)

    @contextlib.asynccontextmanager
    async def cykl_zycia(_: Starlette) -> AsyncIterator[None]:
        await asyncio.to_thread(napraw_sciezki)
        zadanie = asyncio.create_task(
            petla_zbieracza(baza_panelu, zrodla_panelu, zegar_panelu, przed_obiegiem=napraw_sciezki)
        )
        zadanie_zdalne = asyncio.create_task(
            petla_zdalnych(baza_panelu, polecenia_panelu, zegar_panelu)
        )
        try:
            yield
        finally:
            for z in (zadanie, zadanie_zdalne):
                z.cancel()
            for z in (zadanie, zadanie_zdalne):
                with contextlib.suppress(asyncio.CancelledError):
                    await z

    async def strona(_: Request) -> Response:
        return HTMLResponse(strona_z_napisami())

    async def stan(zapytanie: Request) -> Response:
        teraz = zegar_panelu.teraz()
        nazwa_komputera = zapytanie.query_params.get("komputer")
        try:
            zdalny = rozpoznaj_komputer(baza_panelu, nazwa_komputera)
        except BladOperacji as blad:
            return JSONResponse({"blad": blad.komunikat}, status_code=blad.kod_http)
        if zdalny is not None:
            return JSONResponse(stan_z_migawki(zdalny, teraz))
        dane = pobierz_stan(baza_panelu, teraz, wersja, start_panelu)
        if nazwa_komputera:
            return JSONResponse({**dane, "odczyt": teraz.isoformat(), "blad": None})
        return JSONResponse(dane)

    async def trwa(_: Request) -> Response:
        return JSONResponse(await czujnik_trwania.trwajace())

    async def automat(zapytanie: Request) -> Response:
        limit, pomin = parametry_stronicowania(zapytanie.query_params)
        automat_id = str(zapytanie.path_params["id"])
        try:
            zdalny = rozpoznaj_komputer(baza_panelu, zapytanie.query_params.get("komputer"))
            if zdalny is not None:
                dane = await asyncio.to_thread(
                    pobierz_szczegoly_zdalne, polecenia_panelu, zdalny, automat_id, limit, pomin
                )
            else:
                dane = pobierz_szczegoly(
                    baza_panelu, automat_id, zegar_panelu.teraz(), limit, pomin
                )
        except BladOperacji as blad:
            return JSONResponse({"blad": blad.komunikat}, status_code=blad.kod_http)
        return JSONResponse(dane)

    async def napisy_panelu(_: Request) -> Response:
        return JSONResponse(napisy())

    async def lista_skilli(zapytanie: Request) -> Response:
        try:
            zdalny = rozpoznaj_komputer(baza_panelu, zapytanie.query_params.get("komputer"))
            if zdalny is not None:
                dane = await asyncio.to_thread(pobierz_skille_zdalne, polecenia_panelu, zdalny)
            else:
                dane = pobierz_skille(katalog_claude)
        except BladOperacji as blad:
            return JSONResponse({"blad": blad.komunikat}, status_code=blad.kod_http)
        return JSONResponse(dane)

    async def dodaj_automat(zadanie: Request) -> Response:
        try:
            zdalny = rozpoznaj_komputer(baza_panelu, zadanie.query_params.get("komputer"))
        except BladOperacji as blad:
            return JSONResponse({"blad": blad.komunikat}, status_code=blad.kod_http)
        try:
            dane = await zadanie.json()
        except ValueError:
            return _blad("nieprawidlowe_dane", 400)
        try:
            if zdalny is not None:
                wynik = await asyncio.to_thread(
                    utworz_automat_zdalny, polecenia_panelu, zdalny, dane
                )
                await odswiez_komputer(baza_panelu, polecenia_panelu, zegar_panelu, zdalny)
            else:
                wynik = utworz_automat(baza_panelu, harmonogram_panelu, dane, zegar_panelu.teraz())
        except BladOperacji as blad:
            return JSONResponse({"blad": blad.komunikat}, status_code=blad.kod_http)
        return JSONResponse(wynik, status_code=201)

    trasy = (
        trasy_logowania(dostep_panelu, wersja)
        + [
            Route("/", strona),
            Route("/api/stan", stan),
            Route("/api/trwa", trwa),
            Route("/api/automat/{id}", automat),
            Route("/api/napisy", napisy_panelu),
            Mount("/statyczne", StaticFiles(directory=STATYCZNE), name="statyczne"),
            Route("/api/skille", lista_skilli),
            Route("/api/automaty", dodaj_automat, methods=["POST"]),
        ]
        + trasy_akcji(
            baza_panelu, sterowniki_panelu, polecenia_panelu, zegar_panelu, program_panelu
        )
        + trasy_komputerow(
            baza_panelu,
            polecenia_panelu,
            zegar_panelu,
            wersja,
            zrodlo_pakietu or (lambda: zrodlo_kodu(polecenia_panelu)),
        )
    )
    return Starlette(
        routes=trasy,
        lifespan=cykl_zycia,
        middleware=[Middleware(Bramka, dostep=dostep_panelu)],
    )
