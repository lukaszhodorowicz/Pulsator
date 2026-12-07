"""Trasy POST akcji automatu: grupa, widoczność, uruchom, wstrzymaj, wznów, usuń i śledź."""

import asyncio
import json
from collections.abc import Mapping

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.sledzenie import BladSledzenia, wlacz_sledzenie, wylacz_sledzenie
from pulsator.sterowanie import BladSterowania, Sterownik
from pulsator.system import Polecenia
from pulsator.zegar import Zegar

AKCJE_ZASLEPKI = [
    "poziom-zgody",
]


def _blad(klucz: str, kod: int) -> JSONResponse:
    return JSONResponse({"blad": napisy()[klucz]}, status_code=kod)


def trasy_akcji(
    baza: Baza,
    sterowniki: Mapping[str, Sterownik],
    polecenia: Polecenia,
    zegar: Zegar,
    program: str,
) -> list[Route]:
    """Buduje trasy POST modyfikujące pojedynczy automat (pod bramką sesji i CSRF)."""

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
        zmieniony = baza.ustaw_grupe(automat_id, surowa.strip())
        if zmieniony is None:
            return _blad("nie_znaleziono_automatu", 404)
        return JSONResponse({"id": zmieniony.id, "grupa": zmieniony.grupa})

    async def ustaw_widocznosc(zadanie: Request, schowany: bool) -> Response:
        automat_id = str(zadanie.path_params["id"])
        zmieniony = baza.ustaw_schowany(automat_id, schowany)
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
        a = baza.automat(automat_id)
        if a is None:
            return _blad("nie_znaleziono_automatu", 404)
        if akcja == "usun" and not a.wstrzymany:
            return _blad("usun_najpierw_wstrzymaj", 409)
        sterownik = sterowniki.get(a.zrodlo)
        if sterownik is None:
            return _blad("nie_zaimplementowane", 501)
        try:
            await asyncio.to_thread(getattr(sterownik, akcja), a)
        except BladSterowania as e:
            return JSONResponse({"blad": str(e)}, status_code=e.kod_http)
        if akcja == "uruchom":
            return JSONResponse({"id": a.id, "uruchomiony": True})
        if akcja == "usun":
            baza.usun_automat(a.id)
            return JSONResponse({"id": a.id, "usuniety": True})
        zmieniony = baza.ustaw_wstrzymany(a.id, akcja == "wstrzymaj")
        return JSONResponse({"id": a.id, "wstrzymany": bool(zmieniony and zmieniony.wstrzymany)})

    async def uruchom(zadanie: Request) -> Response:
        return await steruj(zadanie, "uruchom")

    async def wstrzymaj(zadanie: Request) -> Response:
        return await steruj(zadanie, "wstrzymaj")

    async def wznow(zadanie: Request) -> Response:
        return await steruj(zadanie, "wznow")

    async def usun(zadanie: Request) -> Response:
        return await steruj(zadanie, "usun")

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
                wylacz_sledzenie(baza, polecenia, zegar, automat_id)
                if wylacz
                else wlacz_sledzenie(baza, polecenia, zegar, automat_id, program)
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

    return [
        Route("/api/automat/{id}/grupa", zmien_grupe, methods=["POST"]),
        Route("/api/automat/{id}/schowaj", schowaj, methods=["POST"]),
        Route("/api/automat/{id}/odkryj", odkryj, methods=["POST"]),
        Route("/api/automat/{id}/uruchom", uruchom, methods=["POST"]),
        Route("/api/automat/{id}/wstrzymaj", wstrzymaj, methods=["POST"]),
        Route("/api/automat/{id}/wznow", wznow, methods=["POST"]),
        Route("/api/automat/{id}/usun", usun, methods=["POST"]),
        Route("/api/automat/{id}/sledz", sledz, methods=["POST"]),
        *[
            Route(f"/api/automat/{{id}}/{akcja}", zaslepka, methods=["POST"])
            for akcja in AKCJE_ZASLEPKI
        ],
    ]
