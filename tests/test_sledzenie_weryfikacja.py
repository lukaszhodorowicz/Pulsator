"""Testy »Śledź wynik« na prawdziwych wierszach crona i sprawdzenia nakładki po zapisie (S16)."""

from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.sledzenie import BladSledzenia, wlacz_sledzenie
from pulsator.system import WynikPolecenia
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import rozbierz_wiersz_crona
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.test_sledzenie import PROGRAM, UdawanyCrontab, _przygotuj, _zrodlo

NOTATKI = (
    "* * * * * PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin python3 "
    "$HOME/.claude/skills/notatki/bin/notatki.py cykl >> $HOME/.claude/logs/notatki-cykl.log 2>&1"
)
SPORY = (
    "4-59/5 * * * * cd $HOME && nice -n 10 /usr/bin/python3 "
    "$HOME/.claude/skills/synchronizacja/bin/scal_konflikty.py >> $HOME/.claude/logs/spory.log 2>&1"
)
BLEDY = (
    "6-59/10 * * * * cd $HOME && nice -n 10 /usr/bin/python3 "
    "$HOME/.claude/skills/synchronizacja/bin/bledy_synchronizacji.py "
    ">> $HOME/.claude/logs/bledy-synchronizacji.log 2>&1"
)
KOD = "*/5 * * * * cd $HOME && python3 $HOME/.claude/scripts/aktualizuj-repo.py pobierz"
CRONTAB = f"SHELL=/bin/bash\n{KOD}\n{NOTATKI}\n{SPORY}\n{BLEDY}\n"
PRAWDZIWE = {"notatki": NOTATKI, "scal_konflikty": SPORY, "bledy_synchronizacji": BLEDY}


class NieruchomyCrontab(UdawanyCrontab):
    """`crontab -` kończy się kodem 0, ale treść crontaba się nie zmienia."""

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        przed = self.crontab
        wynik = super().uruchom(polecenie, kodowanie, limit_s, wejscie)
        self.crontab = przed
        return wynik


def _wiersze_automatu(crontab: str, automat_id: str) -> list[str]:
    return [
        w
        for w in crontab.splitlines()
        if (r := rozbierz_wiersz_crona(w)) is not None and r.id == automat_id
    ]


def test_S16_trzy_prawdziwe_wiersze_dostaja_nakladke(baza: Baza) -> None:
    """S16: krok 4-59/5 i 6-59/10, PATH= na początku i `cd $HOME &&` przepinają się na nakładkę."""
    klient, polecenia, mapa = _przygotuj(baza, crontab=CRONTAB)
    for nazwa, wiersz in PRAWDZIWE.items():
        cel = mapa[nazwa]
        odp = klient.post(f"/api/automat/{cel.id}/sledz")
        assert odp.status_code == 200, (nazwa, odp.text)
        wzor = wiersz.split(" ", 5)[:5]
        assert f"{' '.join(wzor)} {PROGRAM} uruchom {cel.id}" in polecenia.crontab.splitlines()
        assert wiersz not in polecenia.crontab.splitlines()
        z_bazy = baza.automat(cel.id)
        assert z_bazy is not None and z_bazy.sledzony is True
        assert z_bazy.polecenie == wiersz.split(" ", 5)[5]
    assert KOD in polecenia.crontab.splitlines()

    raport = zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ + timedelta(minutes=1))
    assert (raport.nowe, raport.znikniete) == (0, 0)
    assert all(baza.automat(mapa[n].id).sledzony for n in PRAWDZIWE)  # type: ignore[union-attr]


def test_S16_api_nie_zglasza_sukcesu_bez_zmiany_crontaba(baza: Baza) -> None:
    """S16: zapis crontaba bez skutku daje 409 z komunikatem i nie zmienia bazy."""
    _, _, mapa = _przygotuj(baza, crontab=CRONTAB)
    nieruchomy = NieruchomyCrontab(CRONTAB, baza.sciezka.parent / "kopie-crontaba")
    cel = mapa["scal_konflikty"]
    with pytest.raises(BladSledzenia) as blad:
        wlacz_sledzenie(baza, nieruchomy, StalyZegar(TERAZ), cel.id, PROGRAM)
    assert (blad.value.klucz, blad.value.kod_http) == ("nie_przepieto_wpisu", 409)
    assert nieruchomy.crontab == CRONTAB
    z_bazy = baza.automat(cel.id)
    assert z_bazy is not None and z_bazy.sledzony is False
    assert z_bazy.polecenie == SPORY.split(" ", 5)[5]


def test_S16_api_409_z_komunikatem_gdy_zapis_bez_skutku(baza: Baza) -> None:
    """S16: POST /sledz zwraca 409 z napisem panelu, gdy po zapisie nie ma wiersza z nakładką."""
    polecenia = NieruchomyCrontab(CRONTAB, baza.sciezka.parent / "kopie-crontaba")
    zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ)
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                zrodla=lambda: {"cron": _zrodlo(polecenia)},
                polecenia=polecenia,
                dostep=nowy_dostep(),
                program=PROGRAM,
            )
        )
    )
    cel = next(a for a in baza.automaty() if a.nazwa == "bledy_synchronizacji")
    odp = klient.post(f"/api/automat/{cel.id}/sledz")
    assert odp.status_code == 409
    assert odp.json()["blad"] == napisy()["nie_przepieto_wpisu"]
    z_bazy = baza.automat(cel.id)
    assert z_bazy is not None and z_bazy.sledzony is False
    assert klient.get(f"/api/automat/{cel.id}").json()["przyciski"]["sledz"] is True


def test_S16_wiersz_dopisany_z_powrotem_obok_nakladki(baza: Baza) -> None:
    """S16: skrypt dopisał swój wiersz obok nakładki; zbieracz pokazuje brak śledzenia, a
    »Śledź wynik« usuwa dubel zamiast zgłaszać sukces bez zmiany crontaba."""
    klient, polecenia, mapa = _przygotuj(baza, crontab=CRONTAB)
    cel = mapa["notatki"]
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200
    baza.ustaw_grupe(cel.id, "Moja")
    polecenia.crontab += NOTATKI + "\n"

    for minuty in (1, 2):
        raport = zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ + timedelta(minutes=minuty))
        assert (raport.nowe, raport.znikniete) == (0, 0)
        z_bazy = baza.automat(cel.id)
        assert z_bazy is not None and z_bazy.sledzony is False
        assert z_bazy.grupa == "Moja"
        assert z_bazy.polecenie == NOTATKI.split(" ", 5)[5]

    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200
    assert _wiersze_automatu(polecenia.crontab, cel.id) == [f"* * * * * {PROGRAM} uruchom {cel.id}"]
    z_bazy = baza.automat(cel.id)
    assert z_bazy is not None and z_bazy.sledzony is True

    assert klient.post(f"/api/automat/{cel.id}/sledz", json={"wylacz": True}).status_code == 200
    assert polecenia.crontab == CRONTAB


def test_S16_zbieracz_cofa_sledzony_bez_wiersza_z_nakladka(baza: Baza) -> None:
    """S16: automat z sledzony = 1 bez wiersza z nakładką wraca po obiegu do sledzony = 0."""
    _, polecenia, mapa = _przygotuj(baza, crontab=CRONTAB)
    for nazwa in PRAWDZIWE:
        cel = mapa[nazwa]
        with baza.polaczenie:
            baza.polaczenie.execute("UPDATE automat SET sledzony = 1 WHERE id = ?", (cel.id,))
    zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ + timedelta(minutes=1))
    for nazwa in PRAWDZIWE:
        z_bazy = baza.automat(mapa[nazwa].id)
        assert isinstance(z_bazy, Automat) and z_bazy.sledzony is False
