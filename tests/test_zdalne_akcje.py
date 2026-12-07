"""Testy zdalnych akcji POST z ?komputer=X przez SSH, odświeżania migawki i 404."""

import platform
import stat

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from tests.conftest import TERAZ
from tests.test_zdalne_api import klient_panelu, przygotuj_zdalnego_crona, wstaw_komputer
from tests.udawany_ssh import UdawanySsh


def test_S31_wstrzymaj_i_wznow_na_zdalnym_zmieniaja_stan_tam_i_odswiezaja_migawke(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S31: POST wstrzymaj?komputer=X zmienia automat na zdalnym i od razu odświeża migawkę."""
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    automat_id, sciezka_zdalnej, plik_crona = przygotuj_zdalnego_crona(home_vps, dane_vps)
    wstaw_komputer(baza, "vps", "vps")

    klient = klient_panelu(baza, udawany_ssh)
    odp = klient.post(f"/api/automat/{automat_id}/wstrzymaj?komputer=vps")
    assert odp.status_code == 200
    assert odp.json() == {"id": automat_id, "wstrzymany": True}

    # Zmiana zaszła na zdalnym komputerze (baza + crontab)
    zdalna = Baza(sciezka_zdalnej)
    try:
        zmieniony = zdalna.automat(automat_id)
        assert zmieniony is not None and zmieniony.wstrzymany is True
    finally:
        zdalna.zamknij()
    assert "# pulsator-wstrzymany" in plik_crona.read_text(encoding="utf-8")

    # Migawka w głównym została od razu odświeżona (bez kolejnego SSH przy GET /api/stan)
    ile_po_akcji = len(udawany_ssh.wywolania())
    stan = klient.get("/api/stan?komputer=vps").json()
    assert len(udawany_ssh.wywolania()) == ile_po_akcji
    assert stan["automaty"][0]["wstrzymany"] is True
    assert stan["odczyt"] == TERAZ.isoformat()

    # Wznów przywraca stan na zdalnym i w migawce
    odp_wznow = klient.post(f"/api/automat/{automat_id}/wznow?komputer=vps")
    assert odp_wznow.status_code == 200
    assert odp_wznow.json() == {"id": automat_id, "wstrzymany": False}
    assert klient.get("/api/stan?komputer=vps").json()["automaty"][0]["wstrzymany"] is False


def test_S11_S12_S23_S16_akcje_zdalne_zmieniaja_zdalny_i_odswiezaja_migawke(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S11, S12, S23, S16: grupa, schowaj, odkryj i sledz działają na zdalnym i odświeżają stan."""
    home_vps, dane_vps = udawany_ssh.dodaj_host("vps")
    automat_id, _, _ = przygotuj_zdalnego_crona(home_vps, dane_vps)
    wstaw_komputer(baza, "vps", "vps")
    klient = klient_panelu(baza, udawany_ssh)

    odp_g = klient.post(f"/api/automat/{automat_id}/grupa?komputer=vps", json={"grupa": "Zdalne"})
    assert odp_g.status_code == 200
    assert odp_g.json() == {"id": automat_id, "grupa": "Zdalne"}
    assert klient.get("/api/stan?komputer=vps").json()["automaty"][0]["grupa"] == "Zdalne"

    assert klient.post(f"/api/automat/{automat_id}/schowaj?komputer=vps").status_code == 200
    stan_sch = klient.get("/api/stan?komputer=vps").json()
    assert stan_sch["automaty"] == []
    assert [s["id"] for s in stan_sch["schowane"]] == [automat_id]

    assert klient.post(f"/api/automat/{automat_id}/odkryj?komputer=vps").status_code == 200
    assert [a["id"] for a in klient.get("/api/stan?komputer=vps").json()["automaty"]] == [
        automat_id
    ]

    odp_s = klient.post(f"/api/automat/{automat_id}/sledz?komputer=vps")
    assert odp_s.status_code == 200
    assert odp_s.json()["sledzony"] is True

    odp_ns = klient.post(f"/api/automat/{automat_id}/sledz?komputer=vps", json={"wylacz": True})
    assert odp_ns.status_code == 200
    assert odp_ns.json()["sledzony"] is False

    # Próba usunięcia bez wstrzymania zwraca 409 z komunikatem ze zdalnego
    odp_usun = klient.post(f"/api/automat/{automat_id}/usun?komputer=vps")
    assert odp_usun.status_code == 409
    assert odp_usun.json() == {"blad": napisy()["usun_najpierw_wstrzymaj"]}


def test_blad_ssh_przy_akcji_zwraca_502(baza: Baza, udawany_ssh: UdawanySsh) -> None:
    """Błąd SSH przy akcji na zdalnym komputerze daje 502 z komunikatem i bez odświeżania."""
    home_vps, _ = udawany_ssh.dodaj_host("vps")
    skrypt = home_vps / ".local" / "bin" / "pulsator"
    skrypt.parent.mkdir(parents=True, exist_ok=True)
    skrypt.write_text("#!/bin/sh\necho 'Permission denied' >&2\nexit 255\n", encoding="utf-8")
    skrypt.chmod(skrypt.stat().st_mode | stat.S_IXUSR)
    wstaw_komputer(baza, "vps", "vps")

    klient = klient_panelu(baza, udawany_ssh)
    odp = klient.post("/api/automat/cron:x/wstrzymaj?komputer=vps")
    assert odp.status_code == 502
    assert "Permission denied" in odp.json()["blad"]
    assert len(udawany_ssh.wywolania()) == 1


def test_nieznany_komputer_404_a_bez_parametru_i_glowny_dzialaja_lokalnie(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """Nieznany ?komputer= daje 404 bez SSH; bez parametru i dla głównego działa lokalnie."""
    baza.zapisz_automat(
        Automat(id="cron:lok", maszyna=platform.node(), zrodlo="cron", nazwa="Lokal", polecenie="x")
    )
    klient = klient_panelu(baza, udawany_ssh)

    assert klient.get("/api/stan?komputer=nieznany").status_code == 404
    assert klient.get("/api/automat/cron:lok?komputer=nieznany").status_code == 404
    for akcja in (
        "wstrzymaj",
        "wznow",
        "uruchom",
        "usun",
        "schowaj",
        "odkryj",
        "sledz",
        "poziom-zgody",
    ):
        assert klient.post(f"/api/automat/cron:lok/{akcja}?komputer=nieznany").status_code == 404
    assert (
        klient.post(
            "/api/automat/cron:lok/grupa?komputer=nieznany", json={"grupa": "X"}
        ).status_code
        == 404
    )
    assert udawany_ssh.wywolania() == []

    # Bez parametru działa jak dziś (bez dodatkowych pól odczyt/blad)
    lokalny = klient.get("/api/stan").json()
    assert [a["id"] for a in lokalny["automaty"]] == ["cron:lok"]
    assert "odczyt" not in lokalny
    assert "blad" not in lokalny

    # Z nazwą komputera głównego działa lokalnie bez SSH
    glowny_stan = klient.get(f"/api/stan?komputer={platform.node()}").json()
    assert [a["id"] for a in glowny_stan["automaty"]] == ["cron:lok"]
    assert glowny_stan["blad"] is None
    assert klient.get(f"/api/automat/cron:lok?komputer={platform.node()}").status_code == 200
    assert (
        klient.post(
            f"/api/automat/cron:lok/grupa?komputer={platform.node()}", json={"grupa": "Lokalne"}
        ).status_code
        == 200
    )
    assert udawany_ssh.wywolania() == []
