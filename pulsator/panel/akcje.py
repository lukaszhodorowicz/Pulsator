"""Trasy akcji automatu: grupa, widoczność, sterowanie, śledź i »Śledź wszystkie nieśledzone«."""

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
    lista_id,
    podglad_sledzenia_wszystkich,
    sledz_wszystkie_automaty,
    steruj,
    ustaw_widocznosc,
    zmien_grupe,
    zmien_sledzenie,
)
from pulsator.sterowanie import Sterownik
from pulsator.system import Polecenia
from pulsator.zdalne import (
    Komputer,
    odswiez_komputer,
    rozpoznaj_komputer,
    sledz_wszystkie_zdalne,
    wykonaj_akcje_zdalna,
)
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

    async def _wykonaj_na_zdalnym(
        zdalny: Komputer, automat_id: str, czynnosc: str, *, grupa: str | None = None
    ) -> JSONResponse:
        wynik = await asyncio.to_thread(
            wykonaj_akcje_zdalna, polecenia, zdalny, automat_id, czynnosc, grupa=grupa
        )
        await odswiez_komputer(baza, polecenia, zegar, zdalny)
        return JSONResponse(wynik)

    async def grupa(zadanie: Request) -> Response:
        try:
            zdalny = rozpoznaj_komputer(baza, zadanie.query_params.get("komputer"))
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        try:
            dane = await zadanie.json()
        except ValueError:
            return _blad("nieprawidlowe_dane", 400)
        if not isinstance(dane, dict):
            return _blad("nieprawidlowe_dane", 400)
        automat_id = str(zadanie.path_params["id"])
        try:
            if zdalny is not None:
                wartosc = dane.get("grupa")
                if not isinstance(wartosc, str) or not wartosc.strip():
                    raise BladOperacji.z_klucza("pusta_nazwa_grupy", 400)
                return await _wykonaj_na_zdalnym(zdalny, automat_id, "grupa", grupa=wartosc.strip())
            wynik = zmien_grupe(baza, automat_id, dane.get("grupa"))
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def widocznosc(zadanie: Request, schowany: bool) -> Response:
        automat_id = str(zadanie.path_params["id"])
        try:
            zdalny = rozpoznaj_komputer(baza, zadanie.query_params.get("komputer"))
            if zdalny is not None:
                czynnosc = "schowaj" if schowany else "odkryj"
                return await _wykonaj_na_zdalnym(zdalny, automat_id, czynnosc)
            wynik = ustaw_widocznosc(baza, automat_id, schowany)
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def schowaj(zadanie: Request) -> Response:
        return await widocznosc(zadanie, True)

    async def odkryj(zadanie: Request) -> Response:
        return await widocznosc(zadanie, False)

    async def trasa_sterowania(zadanie: Request, akcja: str) -> Response:
        """Przycisk w szczegółach: polecenie dla źródła automatu (S30, S31), po kliknięciu."""
        automat_id = str(zadanie.path_params["id"])
        try:
            zdalny = rozpoznaj_komputer(baza, zadanie.query_params.get("komputer"))
            if zdalny is not None:
                return await _wykonaj_na_zdalnym(zdalny, automat_id, akcja)
            wynik = await asyncio.to_thread(steruj, baza, sterowniki, automat_id, akcja)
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
        try:
            zdalny = rozpoznaj_komputer(baza, zadanie.query_params.get("komputer"))
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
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
            if zdalny is not None:
                czynnosc = "wylacz-sledzenie" if wylacz else "sledz"
                return await _wykonaj_na_zdalnym(zdalny, automat_id, czynnosc)
            wynik = zmien_sledzenie(baza, polecenia, zegar, automat_id, program, wylacz=wylacz)
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def podglad_wszystkich(zadanie: Request) -> Response:
        """Lista do okna »Śledź wszystkie nieśledzone« wybranego komputera; niczego nie zmienia."""
        try:
            zdalny = rozpoznaj_komputer(baza, zadanie.query_params.get("komputer"))
            if zdalny is not None:
                wynik = await asyncio.to_thread(sledz_wszystkie_zdalne, polecenia, zdalny, None)
            else:
                wynik = podglad_sledzenia_wszystkich(baza, polecenia)
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def sledz_wszystkie(zadanie: Request) -> Response:
        """Kliknięcie »Śledź wszystkie«: przepina dokładnie te automaty, które pokazało okno."""
        try:
            zdalny = rozpoznaj_komputer(baza, zadanie.query_params.get("komputer"))
            try:
                identyfikatory = lista_id(await zadanie.json())
            except ValueError:
                return _blad("nieprawidlowe_dane", 400)
            if zdalny is not None:
                wynik = await asyncio.to_thread(
                    sledz_wszystkie_zdalne, polecenia, zdalny, identyfikatory
                )
                await odswiez_komputer(baza, polecenia, zegar, zdalny)
            else:
                wynik = sledz_wszystkie_automaty(baza, polecenia, zegar, program, identyfikatory)
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
        return JSONResponse(wynik)

    async def zaslepka(zadanie: Request) -> Response:
        try:
            rozpoznaj_komputer(baza, zadanie.query_params.get("komputer"))
        except BladOperacji as blad:
            return _odpowiedz_bledu(blad)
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
        Route("/api/sledzenie/wszystkie", podglad_wszystkich),
        Route("/api/sledzenie/wszystkie", sledz_wszystkie, methods=["POST"]),
        *[
            Route(f"/api/automat/{{id}}/{akcja}", zaslepka, methods=["POST"])
            for akcja in AKCJE_ZASLEPKI
        ],
    ]
