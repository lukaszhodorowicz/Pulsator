"""Aplikacja starlette panelu: strona, stan w /api/stan, grupy, chowanie i zaślepki 501."""

from html import escape

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.widok import stan_panelu
from pulsator.zegar import SystemowyZegar, Zegar

AKCJE_ZASLEPKI = [
    "uruchom",
    "wstrzymaj",
    "wznow",
    "sledz",
    "poziom-zgody",
]


def _blad(klucz: str, kod: int) -> JSONResponse:
    return JSONResponse({"blad": napisy()[klucz]}, status_code=kod)


def utworz_aplikacje(baza: Baza | None = None, zegar: Zegar | None = None) -> Starlette:
    baza_panelu = baza or Baza()
    zegar_panelu = zegar or SystemowyZegar()

    async def strona(_: Request) -> Response:
        tytul = escape(napisy()["tytul"])
        return HTMLResponse(
            f'<!doctype html><html lang="pl"><head><meta charset="utf-8">'
            f"<title>{tytul}</title></head><body><h1>{tytul}</h1></body></html>"
        )

    async def stan(_: Request) -> Response:
        return JSONResponse(stan_panelu(baza_panelu, zegar_panelu.teraz()))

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

    async def zaslepka(_: Request) -> Response:
        return _blad("nie_zaimplementowane", 501)

    trasy = [
        Route("/", strona),
        Route("/api/stan", stan),
        Route("/api/automat/{id}", zaslepka),
        Route("/api/automat/{id}/grupa", zmien_grupe, methods=["POST"]),
        Route("/api/automat/{id}/schowaj", schowaj, methods=["POST"]),
        Route("/api/automat/{id}/odkryj", odkryj, methods=["POST"]),
        Route("/api/skille", zaslepka),
        Route("/api/automaty", zaslepka, methods=["POST"]),
    ] + [
        Route(f"/api/automat/{{id}}/{akcja}", zaslepka, methods=["POST"])
        for akcja in AKCJE_ZASLEPKI
    ]
    return Starlette(routes=trasy)
