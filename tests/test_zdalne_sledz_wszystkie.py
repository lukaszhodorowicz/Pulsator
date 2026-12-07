"""Testy »Śledź wszystkie nieśledzone« na zdalnym komputerze przez udawany ssh (S45)."""

import json
from pathlib import Path

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.zrodla.cron import rozbierz_wiersz_crona
from tests.test_zdalne_api import (
    WIERSZ_CRONA,
    klient_panelu,
    przygotuj_zdalnego_crona,
    wstaw_komputer,
)
from tests.udawany_ssh import UdawanySsh

DRUGI = "*/10 * * * * /usr/local/bin/poczta.sh"
TRZECI = "15 4 * * 1 /usr/local/bin/porzadki.sh # Porządki"


def _dodaj_zdalne(sciezka_bazy: Path, plik_crona: Path) -> list[str]:
    """Dopisuje na zdalnym dwa kolejne wiersze crona i ich automaty; zwraca ich id."""
    plik_crona.write_text(f"{WIERSZ_CRONA}{DRUGI}\n{TRZECI}\n", encoding="utf-8")
    zdalna = Baza(sciezka_bazy)
    identyfikatory: list[str] = []
    try:
        for wiersz, nazwa in ((DRUGI, "Poczta"), (TRZECI, "Porządki")):
            rozbity = rozbierz_wiersz_crona(wiersz)
            assert rozbity is not None
            zdalna.zapisz_automat(
                Automat(
                    id=rozbity.id,
                    maszyna="vps",
                    zrodlo="cron",
                    nazwa=nazwa,
                    polecenie=rozbity.polecenie,
                )
            )
            identyfikatory.append(rozbity.id)
    finally:
        zdalna.zamknij()
    return identyfikatory


def test_S45_sledz_wszystkie_na_zdalnym_przepina_podane_id_i_odswieza_migawke(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S45: panel główny woła przez SSH `akcja-wszystkie sledz --json` na wybranym komputerze."""
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    pierwszy, sciezka_zdalnej, plik_crona = przygotuj_zdalnego_crona(home_vps, dane_vps)
    drugi, trzeci = _dodaj_zdalne(sciezka_zdalnej, plik_crona)
    wstaw_komputer(baza, "vps", "vps")
    klient = klient_panelu(baza, udawany_ssh)

    podglad = klient.get("/api/sledzenie/wszystkie?komputer=vps")
    assert podglad.status_code == 200
    dane = podglad.json()
    assert [p["nazwa"] for p in dane["do_przepiecia"]] == ["Kopia na VPS", "Poczta", "Porządki"]
    assert dane["pominiete"] == []
    katalog_kopii = Path(dane["katalog_kopii"])
    assert katalog_kopii == sciezka_zdalnej.parent / "kopie-crontaba"
    assert "--podglad" in udawany_ssh.wywolania()[-1]["polecenie"]
    assert plik_crona.read_text(encoding="utf-8") == f"{WIERSZ_CRONA}{DRUGI}\n{TRZECI}\n"

    # Zmienia się dokładnie to, co poszło w liście id: trzeci automat zostaje bez śledzenia.
    odp = klient.post("/api/sledzenie/wszystkie?komputer=vps", json={"id": [pierwszy, drugi]})
    assert odp.status_code == 200, odp.text
    wynik = odp.json()
    assert [p["id"] for p in wynik["sledzone"]] == [pierwszy, drugi]
    assert wynik["pominiete"] == [] and wynik["bledy"] == []
    polecenia_ssh = [w["polecenie"] for w in udawany_ssh.wywolania()]
    zmiany = [p for p in polecenia_ssh if "akcja-wszystkie sledz" in p and "--podglad" not in p]
    assert len(zmiany) == 1

    crontab = plik_crona.read_text(encoding="utf-8").splitlines()
    assert f"uruchom {pierwszy}" in crontab[0] and crontab[0].endswith("# Kopia na VPS")
    assert f"uruchom {drugi}" in crontab[1]
    assert crontab[2] == TRZECI
    kopie = list(katalog_kopii.glob("*"))
    assert len(kopie) == 1 and str(kopie[0]) == wynik["kopia"]
    zdalna = Baza(sciezka_zdalnej)
    try:
        assert {a.id for a in zdalna.automaty() if a.sledzony} == {pierwszy, drugi}
    finally:
        zdalna.zamknij()
    assert not any(a.sledzony for a in baza.automaty())  # baza komputera głównego bez zmian

    # Migawka odświeżona od razu po akcji: stan pokazuje śledzone bez kolejnego SSH.
    ile = len(udawany_ssh.wywolania())
    stan = klient.get("/api/stan?komputer=vps").json()
    assert len(udawany_ssh.wywolania()) == ile
    assert {a["id"]: a["sledzony"] for a in stan["automaty"]} == {
        pierwszy: True,
        drugi: True,
        trzeci: False,
    }


def test_S45_bledne_dane_i_nieznany_komputer_nie_wolaja_ssh(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S45: zła lista id daje 400, nieznany komputer 404; żadne nie woła SSH."""
    udawany_ssh.dodaj_host("vps")
    wstaw_komputer(baza, "vps", "vps")
    klient = klient_panelu(baza, udawany_ssh)

    assert klient.post("/api/sledzenie/wszystkie?komputer=vps", json={"id": []}).status_code == 400
    zle = klient.post(
        "/api/sledzenie/wszystkie?komputer=vps",
        content=b"{",
        headers={"Content-Type": "application/json"},
    )
    assert zle.status_code == 400
    assert klient.get("/api/sledzenie/wszystkie?komputer=nieznany").status_code == 404
    nieznany = klient.post("/api/sledzenie/wszystkie?komputer=nieznany", json={"id": ["cron:x"]})
    assert nieznany.status_code == 404
    assert udawany_ssh.wywolania() == []
    assert json.loads(zle.text)["blad"]
