"""Testy kondycji zbieracza: `stan --json` podaje obieg, a komputer główny zapisuje błąd (S44)."""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.kondycja import powod_bez_danych
from pulsator.napisy import napisy
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zbieracz import ostatni_obieg, zbierz
from pulsator.zdalne.komputery import komputery_do_panelu, stan_z_migawki, znajdz_komputer
from pulsator.zdalne.odpytywacz import obieg_zdalnych
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, TESTOWA_WERSJA
from tests.przegladarka import otworz_z_klientem
from tests.test_instalacja import _kontekst
from tests.test_komputer_dodaj import Glowny, glowny  # noqa: F401
from tests.test_komputery_panel_api import aplikacja_glownego
from tests.test_zdalne_api import wstaw_komputer
from tests.test_zdalne_odpytywanie import uruchom_async
from tests.udawany_ssh import UdawanySsh
from tests.udawany_zdalny import przygotuj_zdalny

BLAD_PORTU = "ERROR: [Errno 98] address already in use"
AKTYWNA = ("systemctl", "--user", "is-active", "pulsator.service")
DZIENNIK = ("journalctl", "--user", "-u", "pulsator.service", "-n", "1", "--no-pager", "-o", "cat")


def _stan_cli(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
    *wyniki: tuple[tuple[str, ...], WynikPolecenia],
) -> dict[str, Any]:
    polecenia = UdawanePolecenia(dict(wyniki))
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "zegar_systemu", lambda: StalyZegar(TERAZ))
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "kontekst_instalacji", lambda *_a: _kontekst(tmp_path, "Linux"))
    assert cli.main(["stan", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_obieg_zbieracza_zapisuje_wiersz_maszyny_i_chwile(baza: Baza) -> None:
    """S44: skończony obieg zostawia wiersz maszyny i chwilę obiegu, po których widać, że działa."""
    assert ostatni_obieg(baza) is None
    zbierz(baza, {}, TERAZ)
    assert ostatni_obieg(baza) == TERAZ
    assert baza.polaczenie.execute("SELECT COUNT(*) FROM maszyna").fetchone()[0] == 1


def test_stan_json_na_pustej_bazie_zglasza_brak_obiegu(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S44: pusta baza i padająca usługa: stan mówi to wprost zamiast udawać zero automatów."""
    stan = _stan_cli(
        monkeypatch, tmp_path, baza, capsys,
        (AKTYWNA, WynikPolecenia(3, "activating\n", "")),
        (DZIENNIK, WynikPolecenia(0, BLAD_PORTU + "\n", "")),
    )  # fmt: skip
    assert stan["automaty"] == []
    assert stan["zbieracz"] == {
        "ostatni_obieg": None,
        "usluga_dziala": False,
        "dziennik": BLAD_PORTU,
    }
    n = napisy()
    powod = powod_bez_danych(stan, TERAZ)
    assert powod is not None
    assert n["zbieracz_usluga_nie_dziala"] in powod and BLAD_PORTU in powod


def test_stan_json_po_obiegu_podaje_jego_chwile_i_dzialajaca_usluge(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    zbierz(baza, {}, TERAZ - timedelta(seconds=50))
    stan = _stan_cli(
        monkeypatch, tmp_path, baza, capsys, (AKTYWNA, WynikPolecenia(0, "active\n", ""))
    )
    assert stan["zbieracz"] == {
        "ostatni_obieg": (TERAZ - timedelta(seconds=50)).isoformat(),
        "usluga_dziala": True,
        "dziennik": None,
    }
    assert powod_bez_danych(stan, TERAZ) is None


def test_powod_bez_danych_dla_starego_obiegu_i_starej_wersji() -> None:
    """Obieg starszy niż 3 minuty to brak danych; stan bez pola `zbieracz` niczego nie zgłasza."""
    n = napisy()
    zbieracz = {"usluga_dziala": True, "dziennik": None}
    stary = (TERAZ - timedelta(minutes=5)).isoformat()
    swiezy = (TERAZ - timedelta(minutes=2)).isoformat()
    stan = {"teraz": TERAZ.isoformat(), "zbieracz": {**zbieracz, "ostatni_obieg": stary}}
    powod = powod_bez_danych(stan, TERAZ)
    assert powod is not None and n["zbieracz_stary_obieg"].replace("{minuty}", "5") in powod
    assert (
        powod_bez_danych({**stan, "zbieracz": {**zbieracz, "ostatni_obieg": swiezy}}, TERAZ) is None
    )
    brak = powod_bez_danych({**stan, "zbieracz": {**zbieracz, "ostatni_obieg": None}}, TERAZ)
    assert brak is not None and n["zbieracz_brak_obiegu"] in brak
    assert powod_bez_danych({"teraz": TERAZ.isoformat(), "automaty": []}, TERAZ) is None


def test_odczyt_przez_ssh_stanu_bez_obiegu_zapisuje_blad_komputera(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S44: tamta usługa pada, baza pusta: komputer dostaje błąd z powodem i linią dziennika."""
    home, _ = udawany_ssh.dodaj_host("vps")
    udawany_ssh.zmien_konfig("zbieracz", False, "vps")
    udawany_ssh.ustaw_usluge(home, "activating", "start\n" + BLAD_PORTU + "\n")
    wstaw_komputer(baza, "vps", "vps", commit=TESTOWA_WERSJA.commit)

    wyniki = uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, StalyZegar(TERAZ)))

    assert wyniki == {"vps": False}
    wpis = znajdz_komputer(baza, "vps")
    assert wpis is not None and wpis.ostatni_blad is not None
    n = napisy()
    assert n["zbieracz_usluga_nie_dziala"] in wpis.ostatni_blad
    assert wpis.ostatni_blad.endswith(BLAD_PORTU)
    assert wpis.ostatni_odczyt == TERAZ.isoformat() and wpis.migawka_stanu is not None
    (zdalny,) = [k for k in komputery_do_panelu(baza, TERAZ, TESTOWA_WERSJA) if not k["glowny"]]
    assert zdalny["blad"] == wpis.ostatni_blad and zdalny["nie_zbiera"] is True
    stan = stan_z_migawki(wpis, TERAZ)
    assert stan["nie_zbiera"] is True and stan["automaty"] == []


def test_odczyt_przez_ssh_zdrowego_komputera_czysci_blad_a_brak_polaczenia_to_nie_zbieracz(
    baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S44: po naprawie błąd znika; zwykły błąd SSH zostaje »brakiem połączenia«."""
    udawany_ssh.dodaj_host("vps")
    udawany_ssh.zmien_konfig("zbieracz", False, "vps")
    wstaw_komputer(baza, "vps", "vps", commit=TESTOWA_WERSJA.commit)
    zegar = StalyZegar(TERAZ)
    assert uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, zegar)) == {"vps": False}

    udawany_ssh.zmien_konfig("zbieracz", True, "vps")
    assert uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, zegar)) == {"vps": True}
    wpis = znajdz_komputer(baza, "vps")
    assert wpis is not None and wpis.ostatni_blad is None

    udawany_ssh.zmien_konfig("niedostepne", ["vps"])
    assert uruchom_async(obieg_zdalnych(baza, udawany_ssh.polecenia, zegar)) == {"vps": False}
    (zdalny,) = [k for k in komputery_do_panelu(baza, TERAZ, TESTOWA_WERSJA) if not k["glowny"]]
    assert "Connection refused" in zdalny["blad"] and zdalny["nie_zbiera"] is False


def test_dodaj_przy_zajetym_porcie_tam_mowi_w_postepie_ktory_port_wzial(
    glowny: Glowny,  # noqa: F811
) -> None:
    """S43: »komputer dodaj« przekazuje zdanie o porcie z tamtego komputera i kończy sukcesem."""
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    ss = zdalny.katalog_bin / "ss"
    linia = 'LISTEN 0 5 127.0.0.1:8790 0.0.0.0:* users:(("python",pid=41,fd=3))'
    ss.write_text(f"#!/bin/sh\ncase \"$*\" in *:8790) echo '{linia}';; esac\n", encoding="utf-8")
    ps = zdalny.katalog_bin / "ps"
    ps.write_text("#!/bin/sh\necho 'python3 -m http.server 8790'\n", encoding="utf-8")
    for plik in (ss, ps):
        plik.chmod(0o755)

    kod, wydruk, blad = glowny.komputer("dodaj", "vps")

    assert kod == 0, blad
    (zdanie,) = [w for w in wydruk.splitlines() if "8791" in w]
    assert "python3 -m http.server 8790" in zdanie and "PID 41" in zdanie
    jednostki = list(zdalny.home.rglob("pulsator.service")) + list(zdalny.home.rglob("*.plist"))
    assert any("8791" in j.read_text(encoding="utf-8", errors="replace") for j in jednostki)
    (wpis,) = glowny.wpisy()
    assert wpis.ostatni_blad is None


def test_przelacznik_pokazuje_czerwony_stan_z_powodem_gdy_zbieracz_nie_pracuje(
    przegladarka: Any, baza: Baza, udawany_ssh: UdawanySsh
) -> None:
    """S44: komputer bez obiegu zbieracza jest czerwony z powodem, a nie z pustą listą."""
    home, _ = udawany_ssh.dodaj_host("vps")
    udawany_ssh.zmien_konfig("zbieracz", False, "vps")
    udawany_ssh.ustaw_usluge(home, "activating", BLAD_PORTU + "\n")
    wstaw_komputer(baza, "vps", "vps", commit=TESTOWA_WERSJA.commit)
    klient, polecenia = aplikacja_glownego(baza, udawany_ssh)
    uruchom_async(obieg_zdalnych(baza, polecenia, StalyZegar(TERAZ)))
    n = napisy()
    powod = n["zbieracz_nie_zbiera"].replace("{powod}", n["zbieracz_usluga_nie_dziala"])
    strona = otworz_z_klientem(przegladarka, klient)
    try:
        strona.click("#przelacznik-komputerow")
        strona.wait_for_selector("#lista-komputerow .komputer-poz")
        vps = strona.locator('.komputer-poz[data-komputer="vps"]')
        assert "k-brak" in (vps.locator(".kropka").get_attribute("class") or "")
        opis = vps.inner_text()
        assert powod in opis and BLAD_PORTU in opis
        assert "brak połączenia" not in opis

        strona.click('.komputer-poz[data-komputer="vps"] .komputer-opis')
        strona.wait_for_selector("#grupy .bez-danych")
        assert "k-brak" in (strona.get_attribute("#kropka-maszyny", "class") or "")
        pasek = strona.inner_text("#pasek-odczytu")
        assert powod in pasek and BLAD_PORTU in pasek
        assert "blad" in (strona.get_attribute("#pasek-odczytu", "class") or "")
        widok = strona.inner_text("#grupy")
        assert powod in widok and n["brak_automatow"] not in widok
    finally:
        strona.close()
