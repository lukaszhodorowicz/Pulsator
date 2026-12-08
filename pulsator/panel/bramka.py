"""Bramka panelu: bez sesji tylko /logowanie, sesja w podpisanym ciasteczku, POST z tokenem CSRF."""

import re
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from pulsator.dostep import CZAS_SESJI, Dostep
from pulsator.napisy import napisy
from pulsator.napisy.jezyk import biezacy_jezyk
from pulsator.wersja import Wersja, pasek_html

CIASTKO_SESJI = "pulsator_sesja"
CIASTKO_CSRF = "pulsator_csrf"
NAGLOWEK_CSRF = "x-csrf-token"
LOGOWANIE = "/logowanie"
SZABLON = Path(__file__).parent / "logowanie.html"
KLUCZ_NAPISU = re.compile(r"{{(\w+)}}")
BEZPIECZNE = {"GET", "HEAD", "OPTIONS"}


def _blad(klucz: str, kod: int) -> JSONResponse:
    return JSONResponse({"blad": napisy()[klucz]}, status_code=kod)


def strona_logowania(
    komunikat: str = "", kod: int = 200, wersja: Wersja | None = None
) -> HTMLResponse:
    """Okno logowania w bieżącym języku z paskiem wersji; komunikat: klucz napisu albo pusty."""
    jezyk = biezacy_jezyk()
    n = napisy(jezyk)
    wartosci = {**n, "jezyk": jezyk, "komunikat": n[komunikat] if komunikat else ""}
    pasek = pasek_html(wersja) if wersja else ""
    szablon = SZABLON.read_text(encoding="utf-8").replace("{{pasek_wersji}}", pasek)
    tresc = KLUCZ_NAPISU.sub(lambda m: escape(wartosci[m.group(1)]), szablon)
    return HTMLResponse(tresc, status_code=kod, headers={"cache-control": "no-store"})


def _obce_zrodlo(zapytanie: Request) -> bool:
    """Origin z innego hosta niż ten, do którego przyszło żądanie (żądanie z cudzej strony)."""
    zrodlo = zapytanie.headers.get("origin")
    if not zrodlo:
        return False
    return urlsplit(zrodlo).netloc != zapytanie.headers.get("host", "")


class Bramka:
    """Middleware ASGI: przepuszcza zalogowanych, resztę kieruje do okna logowania."""

    def __init__(self, app: ASGIApp, dostep: Dostep) -> None:
        self.app = app
        self.dostep = dostep

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        zapytanie = Request(scope)
        odmowa = self._odmowa(zapytanie)
        if odmowa is None:
            await self.app(scope, receive, send)
        else:
            await odmowa(scope, receive, send)

    def _odmowa(self, zapytanie: Request) -> Response | None:
        metoda = zapytanie.method
        if metoda not in BEZPIECZNE and _obce_zrodlo(zapytanie):
            return _blad("dostep_zle_zrodlo", 403)
        if zapytanie.url.path == LOGOWANIE:
            return None
        sesja = zapytanie.cookies.get(CIASTKO_SESJI)
        if not self.dostep.sesja_wazna(sesja):
            if zapytanie.url.path.startswith("/api/") or metoda not in BEZPIECZNE:
                return _blad("dostep_wymagane_logowanie", 401)
            return RedirectResponse(LOGOWANIE, status_code=303)
        if metoda not in BEZPIECZNE and not self.dostep.csrf_pasuje(
            str(sesja), zapytanie.headers.get(NAGLOWEK_CSRF)
        ):
            return _blad("dostep_zly_token", 403)
        return None


def trasy_logowania(dostep: Dostep, wersja: Wersja | None = None) -> list[Route]:
    async def pokaz(zapytanie: Request) -> Response:
        if dostep.sesja_wazna(zapytanie.cookies.get(CIASTKO_SESJI)):
            return RedirectResponse("/", status_code=303)
        return strona_logowania(wersja=wersja)

    async def zaloguj(zapytanie: Request) -> Response:
        pola = parse_qs((await zapytanie.body()).decode("utf-8", "replace"))
        haslo = (pola.get("haslo") or [""])[0]
        adres = zapytanie.client.host if zapytanie.client else "?"
        wynik = dostep.sprawdz_haslo(adres, haslo)
        if wynik == "przerwa":
            return strona_logowania("logowanie_przerwa", 429, wersja)
        if wynik == "zle":
            return strona_logowania("logowanie_zle_haslo", 401, wersja)
        sesja = dostep.nowa_sesja()
        odp = RedirectResponse("/", status_code=303)
        wiek = int(CZAS_SESJI.total_seconds())
        odp.set_cookie(
            CIASTKO_SESJI, sesja, max_age=wiek, httponly=True, samesite="strict", path="/"
        )
        odp.set_cookie(
            CIASTKO_CSRF,
            dostep.token_csrf(sesja),
            max_age=wiek,
            httponly=False,
            samesite="strict",
            path="/",
        )
        return odp

    return [
        Route(LOGOWANIE, pokaz, methods=["GET"]),
        Route(LOGOWANIE, zaloguj, methods=["POST"]),
    ]
