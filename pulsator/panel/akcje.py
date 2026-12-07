"""Trasy POST akcji automatu: grupa, widoczność, uruchom, wstrzymaj, wznów, usuń i śledź."""

import asyncio
import json
from collections.abc import Mapping

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.operacje import (
    BladOperacji,
    steruj,
    ustaw_widocznosc,
    zmien_grupe,
    zmien_sledzenie,
)
from pulsator.sterowanie import Sterownik
from pulsator.system import Polecenia
from pulsator.zegar import Zegar

AKCJE_ZASLEPKI = [
    "poziom-zgody",
]


def _blad(klucz: str, kod: int) -> JSONResponse:
    return JSONResponse({"blad": napisy()[klucz]}, status_code=kod)


def _odpowiedz_bledu(blad: BladOperacji) -> JSONResponse:
    return JSONResponse({"blad": blad.komunikat}, status_code=blad.kod_http)


def trasy_akcji(
    baza: Baza,
    sterowniki: Mapping[str, Sterownik],
    polecenia: Polecenia,
    zegar: Zegar,
    program: str,
) -> list[Route]:
    """Buduje trasy POST modyfikujące pojedynczy automat (pod bramką sesji i CSRF)."""

    async def grupa(zadanie: Request) -> Response:
        try:
            dane = await zadanie.json()
        except ValueError:
            return _blad("nieprawidlowe_dane", 400)
        if not isinstance(dane, dict):
            return _blad("nieprawidlowe_dane", 400)
        try:
            wynik = zmien_grupe(baza, str(zadanie.path_params["id"]), dane.get("grupa"))
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def widocznosc(zadanie: Request, schowany: bool) -> Response:
        try:
            wynik = ustaw_widocznosc(baza, str(zadanie.path_params["id"]), schowany)
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def schowaj(zadanie: Request) -> Response:
        return await widocznosc(zadanie, True)

    async def odkryj(zadanie: Request) -> Response:
        return await widocznosc(zadanie, False)

    async def trasa_sterowania(zadanie: Request, akcja: str) -> Response:
        """Przycisk w szczegółach: polecenie dla źródła automatu (S30, S31), po kliknięciu."""
        try:
            wynik = await asyncio.to_thread(
                steruj, baza, sterowniki, str(zadanie.path_params["id"]), akcja
            )
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def uruchom(zadanie: Request) -> Response:
        return await trasa_sterowania(zadanie, "uruchom")

    async def wstrzymaj(zadanie: Request) -> Response:
        return await trasa_sterowania(zadanie, "wstrzymaj")

    async def wznow(zadanie: Request) -> Response:
        return await trasa_sterowania(zadanie, "wznow")

    async def usun(zadanie: Request) -> Response:
        return await trasa_sterowania(zadanie, "usun")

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
        try:
            wynik = zmien_sledzenie(
                baza, polecenia, zegar, str(zadanie.path_params["id"]), program, wylacz=wylacz
            )
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def zaslepka(_: Request) -> Response:
        return _blad("nie_zaimplementowane", 501)

    return [
        Route("/api/automat/{id}/grupa", grupa, methods=["POST"]),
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
