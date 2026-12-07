"""Testy przycisków Uruchom teraz, Wstrzymaj i Wznów w API panelu i stanu wstrzymania (S30, S31)."""

from dataclasses import dataclass, field
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.harmonogram import BladHarmonogramu, UdawanyHarmonogram
from pulsator.harmonogram.cron import URUCHOM_W_TLE
from pulsator.model import Automat, Zrodlo
from pulsator.panel import utworz_aplikacje
from pulsator.sterowanie import BladSterowania, Sterownik
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.widok import stan_panelu
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla import UdawaneZrodlo
from tests.conftest import TERAZ, nowy_dostep, zaloguj


@dataclass
class UdawanySterownik:
    wywolania: list[tuple[str, str]] = field(default_factory=list)
    blad: str | None = None

    def _zapisz(self, akcja: str, automat: Automat) -> None:
        if self.blad:
            raise BladSterowania(self.blad)
        self.wywolania.append((akcja, automat.id))

    def uruchom(self, automat: Automat) -> None:
        self._zapisz("uruchom", automat)

    def wstrzymaj(self, automat: Automat) -> None:
        self._zapisz("wstrzymaj", automat)

    def wznow(self, automat: Automat) -> None:
        self._zapisz("wznow", automat)

    def usun(self, automat: Automat) -> None:
        self._zapisz("usun", automat)


def _dodaj(baza: Baza, id_: str = "a1", zrodlo: Zrodlo = "cron", **pola: object) -> Automat:
    a = Automat(id=id_, maszyna="m", zrodlo=zrodlo, nazwa=id_, polecenie="x", **pola)  # type: ignore[arg-type]
    baza.zapisz_automat(a)
    return a


def _klient(baza: Baza, sterowniki: dict[str, Sterownik]) -> TestClient:
    return zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza, zegar=StalyZegar(TERAZ), sterowniki=sterowniki, dostep=nowy_dostep()
            )
        )
    )


@pytest.mark.parametrize("zrodlo", ["cron", "systemd", "launchd", "harmonogram"])
def test_S30_uruchom_idzie_do_sterownika_zrodla(baza: Baza, zrodlo: Zrodlo) -> None:
    """S30: przycisk »Uruchom teraz« woła sterownik źródła automatu."""
    sterownik = UdawanySterownik()
    _dodaj(baza, zrodlo=zrodlo)
    odp = _klient(baza, {zrodlo: sterownik}).post("/api/automat/a1/uruchom")
    assert odp.status_code == 200
    assert odp.json() == {"id": "a1", "uruchomiony": True}
    assert sterownik.wywolania == [("uruchom", "a1")]


def test_S31_wstrzymaj_i_wznow_zmieniaja_stan_w_stan_panelu(baza: Baza) -> None:
    """S31: po »Wstrzymaj« stan_panelu i szczegóły pokazują wstrzymanie; »Wznów« je zdejmuje."""
    sterownik = UdawanySterownik()
    _dodaj(baza, zrodlo="systemd")
    klient = _klient(baza, {"systemd": sterownik})

    odp = klient.post("/api/automat/a1/wstrzymaj")
    assert odp.json() == {"id": "a1", "wstrzymany": True}
    assert klient.get("/api/stan").json()["automaty"][0]["wstrzymany"] is True
    przyciski = klient.get("/api/automat/a1").json()["przyciski"]
    assert (przyciski["wstrzymaj"], przyciski["wznow"]) == (False, True)

    odp = klient.post("/api/automat/a1/wznow")
    assert odp.json() == {"id": "a1", "wstrzymany": False}
    assert klient.get("/api/stan").json()["automaty"][0]["wstrzymany"] is False
    assert sterownik.wywolania == [("wstrzymaj", "a1"), ("wznow", "a1")]


def test_nieudane_polecenie_nie_zmienia_stanu(baza: Baza) -> None:
    _dodaj(baza)
    klient = _klient(baza, {"cron": UdawanySterownik(blad="crontab: odmowa")})
    odp = klient.post("/api/automat/a1/wstrzymaj")
    assert odp.status_code == 502
    assert "crontab: odmowa" in odp.json()["blad"]
    assert baza.automat("a1").wstrzymany is False  # type: ignore[union-attr]


def test_akcje_404_dla_nieznanego_automatu(baza: Baza) -> None:
    klient = _klient(baza, {"cron": UdawanySterownik()})
    for akcja in ("uruchom", "wstrzymaj", "wznow"):
        assert klient.post(f"/api/automat/brak/{akcja}").status_code == 404


def test_automat_pulsatora_bez_sterownika_daje_501(baza: Baza) -> None:
    _dodaj(baza, zrodlo="pulsator")
    klient = _klient(baza, {"cron": UdawanySterownik()})
    assert klient.post("/api/automat/a1/uruchom").status_code == 501


def test_S30_S31_automat_pulsatora_przez_harmonogram_aplikacji(baza: Baza) -> None:
    """Automaty Pulsatora delegują do Harmonogram podanego aplikacji."""
    harmonogram = UdawanyHarmonogram()
    _dodaj(baza, zrodlo="pulsator")
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                harmonogram=harmonogram,
                dostep=nowy_dostep(),
            )
        )
    )
    assert klient.post("/api/automat/a1/uruchom").status_code == 200
    assert klient.post("/api/automat/a1/wstrzymaj").status_code == 200
    assert harmonogram.wywolania == [("uruchom_teraz", "a1"), ("wstrzymaj", "a1")]


class OdmawiajacyHarmonogram(UdawanyHarmonogram):
    def uruchom_teraz(self, automat_id: str) -> None:
        raise BladHarmonogramu("crontab: odmowa")


def test_S30_blad_harmonogramu_pulsatora_daje_komunikat(baza: Baza) -> None:
    """S30: błąd Harmonogramu wraca do panelu jako 502 z treścią, a nie błąd serwera."""
    _dodaj(baza, zrodlo="pulsator")
    harmonogram = OdmawiajacyHarmonogram()
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza, zegar=StalyZegar(TERAZ), harmonogram=harmonogram, dostep=nowy_dostep()
            )
        )
    )
    odp = klient.post("/api/automat/a1/uruchom")
    assert odp.status_code == 502
    assert "crontab: odmowa" in odp.json()["blad"]


def test_S30_S31_automat_zalozony_w_panelu_sterowany_tym_samym_harmonogramem(
    baza: Baza,
) -> None:
    """Automat z POST /api/automaty ma Uruchom, Wstrzymaj i Wznów przez Harmonogram panelu."""
    harmonogram = UdawanyHarmonogram()
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza, zegar=StalyZegar(TERAZ), harmonogram=harmonogram, dostep=nowy_dostep()
            )
        )
    )
    nowy = klient.post(
        "/api/automaty",
        json={"skill": "inbox", "co_ma_zrobic": "x", "pora": {"tryb": "dzien", "godzina": "07:00"}},
    ).json()
    for akcja in ("uruchom", "wstrzymaj", "wznow"):
        assert klient.post(f"/api/automat/{nowy['id']}/{akcja}").status_code == 200
    assert [w[0] for w in harmonogram.wywolania] == [
        "zapisz",
        "uruchom_teraz",
        "wstrzymaj",
        "wznow",
    ]


def test_S31_wstrzymany_nie_ma_nastepnego_przebiegu(baza: Baza) -> None:
    """S31: wstrzymany automat nie pokazuje następnego ani zaplanowanych przebiegów."""
    _dodaj(baza, wstrzymany=True)
    baza.zapisz_terminy("a1", [TERAZ + timedelta(minutes=30)], TERAZ)
    (wiersz,) = stan_panelu(baza, TERAZ)["automaty"]
    assert wiersz["wstrzymany"] is True
    assert wiersz["nastepny"] is None
    assert sum(wiersz["przyszle"]) == 0


def test_S31_wstrzymany_automat_zostaje_gdy_zrodlo_go_nie_podaje(baza: Baza) -> None:
    """Zakomentowany wpis crona albo wyłączony timer znika ze źródła; automat czeka na Wznów."""
    _dodaj(baza, "a1", wstrzymany=True)
    _dodaj(baza, "a2")
    raport = zbierz(baza, {"cron": UdawaneZrodlo([])}, TERAZ)
    assert [a.id for a in baza.automaty()] == ["a1"]
    assert raport.znikniete == 1


def test_S17_bez_klikniecia_nie_pada_polecenie_zapisu(baza: Baza) -> None:
    """S17: odczyt stanu i szczegółów nie woła sterownika żadnego źródła."""
    sterownik = UdawanySterownik()
    _dodaj(baza)
    klient = _klient(baza, {"cron": sterownik})
    klient.get("/api/stan")
    klient.get("/api/automat/a1")
    assert sterownik.wywolania == []


def test_S30_S31_panel_bez_harmonogramu_uzywa_domyslnego_harmonogramu(
    baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S30, S31: utworz_aplikacje bez harmonogramu deleguje automaty Pulsatora do systemu."""
    monkeypatch.setattr("platform.system", lambda: "Linux")
    monkeypatch.setattr("pulsator.panel.sciezka_pulsatora", lambda: "/opt/venv/bin/pulsator")
    crontab = [""]

    class UdawanyCrontab(UdawanePolecenia):
        def uruchom(
            self,
            polecenie: list[str],
            kodowanie: str | None = None,
            limit_s: float | None = None,
            wejscie: str | None = None,
        ) -> WynikPolecenia:
            self.wywolania.append(list(polecenie))
            if polecenie == ["crontab", "-l"]:
                return WynikPolecenia(0, crontab[0], "")
            if polecenie == ["crontab", "-"]:
                crontab[0] = wejscie or ""
                return WynikPolecenia(0, "", "")
            return WynikPolecenia(0, "", "")

    polecenia = UdawanyCrontab()
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza, zegar=StalyZegar(TERAZ), polecenia=polecenia, dostep=nowy_dostep()
            )
        )
    )
    assert polecenia.wywolania == []

    nowy = klient.post(
        "/api/automaty",
        json={"skill": "inbox", "co_ma_zrobic": "x", "pora": {"tryb": "dzien", "godzina": "07:00"}},
    )
    assert nowy.status_code == 201
    aid = nowy.json()["id"]
    assert f"/opt/venv/bin/pulsator uruchom {aid}" in crontab[0]

    assert klient.post(f"/api/automat/{aid}/uruchom").status_code == 200
    assert ["sh", "-c", URUCHOM_W_TLE, "/opt/venv/bin/pulsator", aid] in polecenia.wywolania

    assert klient.post(f"/api/automat/{aid}/wstrzymaj").status_code == 200
    assert crontab[0].startswith("# pulsator-wstrzymany: ")
    assert klient.get("/api/stan").json()["automaty"][0]["wstrzymany"] is True

    assert klient.post(f"/api/automat/{aid}/wznow").status_code == 200
    assert not crontab[0].startswith("#")
    assert klient.get("/api/stan").json()["automaty"][0]["wstrzymany"] is False


def test_S17_utworz_aplikacje_nie_wola_polecen_na_macu_bez_akcji(
    baza: Baza, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S17: samo utworzenie aplikacji i GET /api/stan nie woła launchctl ani crontaba."""
    monkeypatch.setattr("platform.system", lambda: "Darwin")
    polecenia = UdawanePolecenia()
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza, zegar=StalyZegar(TERAZ), polecenia=polecenia, dostep=nowy_dostep()
            )
        )
    )
    assert klient.get("/api/stan").status_code == 200
    assert polecenia.wywolania == []
