"""Trasy panelu dla zdalnych komputerów: lista, dodanie i aktualizacja z postępem, usunięcie."""

import itertools
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from pulsator.baza import Baza
from pulsator.napisy import napisy
from pulsator.system import Polecenia
from pulsator.wersja import Wersja, ZrodloKodu
from pulsator.zdalne import instalacja
from pulsator.zdalne.komputery import (
    BladKomputera,
    komputery_do_panelu,
    usun_komputer,
    znajdz_komputer,
)
from pulsator.zdalne.ssh import BladAdresuSsh, sprawdz_adres
from pulsator.zegar import Zegar

log = logging.getLogger(__name__)


@dataclass
class Praca:
    """Instalacja albo aktualizacja w tle: linie postępu, koniec, błąd i nazwa komputera."""

    numer: str
    adres: str
    linie: list[str] = field(default_factory=list)
    koniec: bool = False
    blad: str | None = None
    komputer: str | None = None

    def do_slownika(self) -> dict[str, Any]:
        return {
            "praca": self.numer,
            "linie": list(self.linie),
            "koniec": self.koniec,
            "blad": self.blad,
            "komputer": self.komputer,
        }


class Prace:
    """Prace instalacji w wątkach; na jeden adres SSH naraz idzie najwyżej jedna."""

    def __init__(self) -> None:
        self._prace: dict[str, Praca] = {}
        self._licznik = itertools.count(1)
        self._zamek = threading.Lock()

    def daj(self, numer: str) -> Praca | None:
        with self._zamek:
            return self._prace.get(numer)

    def zacznij(self, adres: str, robota: Callable[[Callable[[str], None]], str]) -> Praca | None:
        """Zaczyna robotę w wątku; None, gdy na ten adres już trwa inna praca."""
        with self._zamek:
            if any(p.adres == adres and not p.koniec for p in self._prace.values()):
                return None
            praca = Praca(str(next(self._licznik)), adres)
            self._prace[praca.numer] = praca

        def postep(linia: str) -> None:
            with self._zamek:
                praca.linie.append(linia)

        def watek() -> None:
            komputer: str | None = None
            blad: str | None = None
            try:
                komputer = robota(postep)
            except BladKomputera as b:
                blad = str(b)
            except Exception as b:
                log.exception("praca na komputerze %s zawiodła", adres)
                blad = napisy()["komputer_blad_nieoczekiwany"].replace("{opis}", str(b) or "?")
            with self._zamek:
                praca.komputer, praca.blad, praca.koniec = komputer, blad, True

        threading.Thread(target=watek, name=f"pulsator-komputer-{adres}", daemon=True).start()
        return praca


def _blad(klucz: str, kod: int, **pola: str) -> JSONResponse:
    tekst = napisy()[klucz]
    for nazwa, wartosc in pola.items():
        tekst = tekst.replace("{" + nazwa + "}", wartosc)
    return JSONResponse({"blad": tekst}, status_code=kod)


def trasy_komputerow(
    baza: Baza,
    polecenia: Polecenia,
    zegar: Zegar,
    wersja: Wersja,
    zrodlo_pakietu: Callable[[], ZrodloKodu],
) -> list[Route]:
    """GET/POST /api/komputery, postęp pracy, aktualizacja i usunięcie komputera z panelu."""
    prace = Prace()

    def w_osobnej_bazie(robota: Callable[[Baza], str]) -> str:
        """Wątek pracy pisze przez własne połączenie z bazą panelu."""
        wlasna = Baza(baza.sciezka)
        try:
            return robota(wlasna)
        finally:
            wlasna.zamknij()

    def odpowiedz_pracy(praca: Praca | None) -> Response:
        if praca is None:
            return _blad("komputer_praca_trwa", 409)
        return JSONResponse(praca.do_slownika(), status_code=202)

    async def lista(_: Request) -> Response:
        return JSONResponse({"komputery": komputery_do_panelu(baza, zegar.teraz(), wersja)})

    async def dodaj(zadanie: Request) -> Response:
        try:
            dane = await zadanie.json()
        except ValueError:
            return _blad("nieprawidlowe_dane", 400)
        adres = dane.get("adres") if isinstance(dane, dict) else None
        nazwa = dane.get("nazwa") if isinstance(dane, dict) else None
        if not isinstance(adres, str) or not (nazwa is None or isinstance(nazwa, str)):
            return _blad("nieprawidlowe_dane", 400)
        adres = adres.strip()
        try:
            sprawdz_adres(adres)
        except BladAdresuSsh:
            return _blad("komputer_blad_adresu", 400, adres=adres)
        try:  # zasady nazwy przed pracą: błąd wraca od razu i wskazuje pole okna
            instalacja.ustal_nazwe(baza, adres, nazwa, z_panelu=True)
        except BladKomputera as b:
            return JSONResponse({"blad": str(b), "pole": "nazwa"}, status_code=400)

        def robota(postep: Callable[[str], None]) -> str:
            return w_osobnej_bazie(
                lambda b: (
                    instalacja.dodaj(
                        b, polecenia, zegar.teraz(), zrodlo_pakietu(), adres, nazwa, postep, True
                    ).nazwa
                )
            )

        return odpowiedz_pracy(prace.zacznij(adres, robota))

    async def postep(zadanie: Request) -> Response:
        praca = prace.daj(str(zadanie.path_params["numer"]))
        if praca is None:
            return _blad("komputer_praca_nieznana", 404)
        return JSONResponse(praca.do_slownika())

    async def zaktualizuj(zadanie: Request) -> Response:
        nazwa = str(zadanie.path_params["nazwa"])
        wpis = znajdz_komputer(baza, nazwa)
        if wpis is None:
            return _blad("komputer_nieznany_panel", 404, nazwa=nazwa)

        def robota(postep: Callable[[str], None]) -> str:
            return w_osobnej_bazie(
                lambda b: (
                    instalacja.zaktualizuj(
                        b, polecenia, zegar.teraz(), zrodlo_pakietu(), nazwa, postep
                    ).nazwa
                )
            )

        return odpowiedz_pracy(prace.zacznij(wpis.adres_ssh, robota))

    async def usun(zadanie: Request) -> Response:
        nazwa = str(zadanie.path_params["nazwa"])
        if znajdz_komputer(baza, nazwa) is None:
            return _blad("komputer_nieznany_panel", 404, nazwa=nazwa)
        usun_komputer(baza, nazwa)
        return JSONResponse({"usuniety": nazwa})

    return [
        Route("/api/komputery", lista),
        Route("/api/komputery", dodaj, methods=["POST"]),
        Route("/api/komputery/praca/{numer}", postep),
        Route("/api/komputery/{nazwa}/zaktualizuj", zaktualizuj, methods=["POST"]),
        Route("/api/komputery/{nazwa}/usun", usun, methods=["POST"]),
    ]
