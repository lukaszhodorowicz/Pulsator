"""Aplikacja starlette panelu za bramką logowania: strona, stan, zbieracz, skille, sterowanie."""

import asyncio
import contextlib
import json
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

from pulsator.baza import Baza
from pulsator.dostep import Dostep
from pulsator.harmonogram import Harmonogram, domyslny_harmonogram, sciezka_pulsatora
from pulsator.napisy import napisy
from pulsator.nowy_automat import BladNowegoAutomatu, utworz_automat_ze_skilla
from pulsator.panel.bramka import Bramka, trasy_logowania
from pulsator.panel.leniwy_harmonogram import LeniwyHarmonogram
from pulsator.skille import wykryj_skille
from pulsator.sledzenie import (
    BladSledzenia,
    napraw_sciezki_w_crontabie,
    wlacz_sledzenie,
    wylacz_sledzenie,
)
from pulsator.sterowanie import BladSterowania, Sterownik, domyslne_sterowniki
from pulsator.system import Polecenia, SystemowePolecenia
from pulsator.szczegoly import szczegoly_automatu
from pulsator.wersja import ustal_wersje
from pulsator.widok import stan_panelu
from pulsator.zbieracz import Zrodla, petla_zbieracza
from pulsator.zegar import SystemowyZegar, Zegar
from pulsator.zrodla.cron import cron_na_obiegi
from pulsator.zrodla.harmonogram_windows import ZrodloHarmonogramWindows
from pulsator.zrodla.launchd import ZrodloLaunchd
from pulsator.zrodla.systemd import ZrodloSystemd

STATYCZNE = Path(__file__).parent / "statyczne"
KLUCZ_NAPISU = re.compile(r"{{(\w+)}}")

AKCJE_ZASLEPKI = [
    "poziom-zgody",
]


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
) -> Starlette:
    """Panel za bramką logowania; bez podanego dostępu hasło z pliku ustawień (brak = BrakHasla).

    `program` to ścieżka `pulsator` do wierszy crona (domyślnie obok bieżącego Pythona).
    Wersję (pasek na dole panelu i okna logowania) panel ustala raz, przy starcie.
    """
    zegar_panelu = zegar or SystemowyZegar()
    dostep_panelu = dostep or Dostep.z_pliku(zegar_panelu)
    baza_panelu = baza or Baza()
    polecenia_panelu = polecenia or SystemowePolecenia()
    program_panelu = program or sciezka_pulsatora()
    wersja = ustal_wersje(polecenia_panelu)
    pole_wersji = wersja.do_slownika(zegar_panelu.teraz())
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
        polecenia_panelu, zegar_panelu, harmonogram_panelu, program_panelu
    )

    # Wiersze crona z samym `pulsator uruchom` dostają pełną ścieżkę: przy starcie i co obieg.
    napraw_sciezki = partial(
        napraw_sciezki_w_crontabie,
        polecenia_panelu, zegar_panelu, baza_panelu.sciezka.parent, program_panelu,
    )  # fmt: skip

    @contextlib.asynccontextmanager
    async def cykl_zycia(_: Starlette) -> AsyncIterator[None]:
        await asyncio.to_thread(napraw_sciezki)
        zadanie = asyncio.create_task(
            petla_zbieracza(baza_panelu, zrodla_panelu, zegar_panelu, przed_obiegiem=napraw_sciezki)
        )
        try:
            yield
        finally:
            zadanie.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await zadanie

    async def strona(_: Request) -> Response:
        return HTMLResponse(strona_z_napisami())

    async def stan(_: Request) -> Response:
        dane = stan_panelu(baza_panelu, zegar_panelu.teraz())
        return JSONResponse({**dane, "wersja": pole_wersji})

    async def automat(zapytanie: Request) -> Response:
        dane = szczegoly_automatu(baza_panelu, zapytanie.path_params["id"], zegar_panelu.teraz())
        if dane is None:
            return JSONResponse({"blad": napisy()["automat_nieznany"]}, status_code=404)
        return JSONResponse(dane)

    async def napisy_panelu(_: Request) -> Response:
        return JSONResponse(napisy())

    async def lista_skilli(_: Request) -> Response:
        skille = [s.do_slownika() for s in wykryj_skille(katalog_claude)]
        return JSONResponse({"skille": skille})

    async def dodaj_automat(zadanie: Request) -> Response:
        try:
            dane = await zadanie.json()
        except ValueError:
            return _blad("nieprawidlowe_dane", 400)
        try:
            wynik = utworz_automat_ze_skilla(
                baza_panelu, harmonogram_panelu, dane, zegar_panelu.teraz()
            )
        except BladNowegoAutomatu as blad:
            return _blad(blad.klucz, 400)
        return JSONResponse(wynik, status_code=201)

    async def zmien_grupe(zadanie: Request) -> Response:
        try:
            dane = await zadanie.json()
        except ValueError:
            return _blad("nieprawidlowe_dane", 400)
        if not isinstance(dane, dict):
            return _blad("nieprawidlowe_dane", 400)
        surowa = dane.get("grupa")
        if not isinstance(surowa, str) or not surowa.strip():
            return _blad("pusta_nazwa_grupy", 400)
        automat_id = str(zadanie.path_params["id"])
        zmieniony = baza_panelu.ustaw_grupe(automat_id, surowa.strip())
        if zmieniony is None:
            return _blad("nie_znaleziono_automatu", 404)
        return JSONResponse({"id": zmieniony.id, "grupa": zmieniony.grupa})

    async def ustaw_widocznosc(zadanie: Request, schowany: bool) -> Response:
        automat_id = str(zadanie.path_params["id"])
        zmieniony = baza_panelu.ustaw_schowany(automat_id, schowany)
        if zmieniony is None:
            return _blad("nie_znaleziono_automatu", 404)
        return JSONResponse({"id": zmieniony.id, "schowany": zmieniony.schowany})

    async def schowaj(zadanie: Request) -> Response:
        return await ustaw_widocznosc(zadanie, True)

    async def odkryj(zadanie: Request) -> Response:
        return await ustaw_widocznosc(zadanie, False)

    async def steruj(zadanie: Request, akcja: str) -> Response:
        """Przycisk w szczegółach: polecenie dla źródła automatu (S30, S31), po kliknięciu."""
        automat_id = str(zadanie.path_params["id"])
        a = baza_panelu.automat(automat_id)
        if a is None:
            return _blad("nie_znaleziono_automatu", 404)
        sterownik = sterowniki_panelu.get(a.zrodlo)
        if sterownik is None:
            return _blad("nie_zaimplementowane", 501)
        try:
            await asyncio.to_thread(getattr(sterownik, akcja), a)
        except BladSterowania as e:
            return JSONResponse({"blad": str(e)}, status_code=502)
        if akcja == "uruchom":
            return JSONResponse({"id": a.id, "uruchomiony": True})
        zmieniony = baza_panelu.ustaw_wstrzymany(a.id, akcja == "wstrzymaj")
        return JSONResponse({"id": a.id, "wstrzymany": bool(zmieniony and zmieniony.wstrzymany)})

    async def uruchom(zadanie: Request) -> Response:
        return await steruj(zadanie, "uruchom")

    async def wstrzymaj(zadanie: Request) -> Response:
        return await steruj(zadanie, "wstrzymaj")

    async def wznow(zadanie: Request) -> Response:
        return await steruj(zadanie, "wznow")

    async def sledz(zadanie: Request) -> Response:
        surowe = await zadanie.body()
        wylacz = False
        if surowe.strip():
            try:
                dane = json.loads(surowe)
            except ValueError:
                return _blad("nieprawidlowe_dane", 400)
            if not isinstance(dane, dict):
                return _blad("nieprawidlowe_dane", 400)
            flaga = dane.get("wylacz", False)
            if not isinstance(flaga, bool):
                return _blad("nieprawidlowe_dane", 400)
            wylacz = flaga
        elif zadanie.query_params.get("wylacz", "").lower() in ("1", "true", "tak"):
            wylacz = True
        automat_id = str(zadanie.path_params["id"])
        try:
            wynik = (
                wylacz_sledzenie(baza_panelu, polecenia_panelu, zegar_panelu, automat_id)
                if wylacz
                else wlacz_sledzenie(
                    baza_panelu, polecenia_panelu, zegar_panelu, automat_id, program_panelu
                )
            )
        except BladSledzenia as blad:
            return _blad(blad.klucz, blad.kod_http)
        return JSONResponse(
            {
                "id": wynik.id,
                "sledzony": wynik.sledzony,
                "kopia": str(wynik.kopia) if wynik.kopia else None,
            }
        )

    async def zaslepka(_: Request) -> Response:
        return _blad("nie_zaimplementowane", 501)

    trasy = (
        trasy_logowania(dostep_panelu, wersja)
        + [
            Route("/", strona),
            Route("/api/stan", stan),
            Route("/api/automat/{id}", automat),
            Route("/api/napisy", napisy_panelu),
            Mount("/statyczne", StaticFiles(directory=STATYCZNE), name="statyczne"),
            Route("/api/automat/{id}/grupa", zmien_grupe, methods=["POST"]),
            Route("/api/automat/{id}/schowaj", schowaj, methods=["POST"]),
            Route("/api/automat/{id}/odkryj", odkryj, methods=["POST"]),
            Route("/api/automat/{id}/uruchom", uruchom, methods=["POST"]),
            Route("/api/automat/{id}/wstrzymaj", wstrzymaj, methods=["POST"]),
            Route("/api/automat/{id}/wznow", wznow, methods=["POST"]),
            Route("/api/automat/{id}/sledz", sledz, methods=["POST"]),
            Route("/api/skille", lista_skilli),
            Route("/api/automaty", dodaj_automat, methods=["POST"]),
        ]
        + [
            Route(f"/api/automat/{{id}}/{akcja}", zaslepka, methods=["POST"])
            for akcja in AKCJE_ZASLEPKI
        ]
    )
    return Starlette(
        routes=trasy,
        lifespan=cykl_zycia,
        middleware=[Middleware(Bramka, dostep=dostep_panelu)],
    )
