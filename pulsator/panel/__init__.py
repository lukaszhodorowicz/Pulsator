"""Aplikacja starlette panelu: strona, stan w /api/stan i zaślepki 501 pod kolejne zadania."""

from html import escape

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.widok import stan_panelu
from pulsator.zegar import SystemowyZegar, Zegar

AKCJE_AUTOMATU = [
    "grupa",
    "schowaj",
    "odkryj",
    "uruchom",
    "wstrzymaj",
    "wznow",
    "sledz",
    "poziom-zgody",
]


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

    async def zaslepka(_: Request) -> Response:
        return JSONResponse({"blad": napisy()["nie_zaimplementowane"]}, status_code=501)

    trasy = [
        Route("/", strona),
        Route("/api/stan", stan),
        Route("/api/automat/{id}", zaslepka),
        Route("/api/skille", zaslepka),
        Route("/api/automaty", zaslepka, methods=["POST"]),
    ] + [
        Route(f"/api/automat/{{id}}/{akcja}", zaslepka, methods=["POST"])
        for akcja in AKCJE_AUTOMATU
    ]
    return Starlette(routes=trasy)
