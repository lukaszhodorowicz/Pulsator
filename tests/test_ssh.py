"""Testy modułu SSH (walidacja adresu, cytowanie argumentów, limit) i pomocnika udawany_ssh."""

import json
import shlex

import pytest

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zdalne.ssh import (
    BladAdresuSsh,
    WynikSsh,
    sprawdz_adres,
    uruchom_pulsator,
    uruchom_ssh,
    zbuduj_polecenie_ssh,
)
from tests.udawany_ssh import UdawanySsh


@pytest.mark.parametrize(
    "adres",
    [
        "vps",
        "mac-dom",
        "serwer_01",
        "jan@192.0.2.10",
        "root@vps.example.com",
        "jan.kowalski@mac-mini.local",
    ],
)
def test_sprawdz_adres_przepuszcza_poprawne_adresy(adres: str) -> None:
    assert sprawdz_adres(adres) == adres


@pytest.mark.parametrize(
    "zly_adres",
    [
        "",
        "vps; id",
        "vps;rm",
        "user host",
        "vps\nid",
        "-oProxyCommand=id",
        "user@-host",
        "$(id)",
        "`id`",
        "host|cat",
        "host&id",
        "user@host:22",
        "a@b@c",
        "@host",
        "user@",
        "host'a",
        'host"a',
    ],
)
def test_sprawdz_adres_odrzuca_srednik_spacje_i_znaki_powloki(zly_adres: str) -> None:
    with pytest.raises(BladAdresuSsh) as blad:
        sprawdz_adres(zly_adres)
    assert str(blad.value) == napisy()["ssh_zly_adres"]


def test_uruchom_pulsator_odrzuca_zly_adres_bez_wolania_ssh() -> None:
    polecenia = UdawanePolecenia()
    with pytest.raises(BladAdresuSsh):
        uruchom_pulsator(polecenia, "vps; rm -rf /", ["stan", "--json"])
    with pytest.raises(BladAdresuSsh):
        uruchom_pulsator(polecenia, "moj serwer", ["stan", "--json"])
    assert polecenia.wywolania == []


def test_uruchom_pulsator_ustawia_batch_mode_timeout_limit_i_cytuje_cudzyslow() -> None:
    id_z_cudzyslowem = 'cron:echo "hej" $(id)'
    polecenia = UdawanePolecenia()
    wynik = uruchom_pulsator(
        polecenia,
        "jan@192.0.2.10",
        ["automat", id_z_cudzyslowem, "--json"],
        limit_s=15.0,
    )
    assert isinstance(wynik, WynikSsh)
    assert len(polecenia.wywolania) == 1
    wywolanie = polecenia.wywolania[0]
    assert wywolanie[0] == "ssh"
    assert "-o" in wywolanie
    pary_opcji = [wywolanie[i + 1] for i, a in enumerate(wywolanie[:-1]) if a == "-o"]
    assert "BatchMode=yes" in pary_opcji
    assert "ConnectTimeout=10" in pary_opcji
    assert "jan@192.0.2.10" in wywolanie
    assert shlex.quote(id_z_cudzyslowem) in wywolanie[-1]
    assert polecenia.limity == [15.0]


def test_uruchom_pulsator_zwraca_kod_stdout_stderr() -> None:
    zdalne = zbuduj_polecenie_ssh("vps", "x")
    assert zdalne[-2:] == ["vps", "x"]

    class StalowePolecenia(UdawanePolecenia):
        def uruchom(
            self,
            polecenie: list[str],
            kodowanie: str | None = None,
            limit_s: float | None = None,
            wejscie: str | None = None,
        ) -> WynikPolecenia:
            super().uruchom(polecenie, kodowanie, limit_s, wejscie)
            return WynikPolecenia(0, '{"ok": true}\n', "ostrzezenie\n")

    st = StalowePolecenia()
    wynik = uruchom_pulsator(st, "vps", ["stan", "--json"])
    assert wynik == WynikSsh(kod=0, stdout='{"ok": true}\n', stderr="ostrzezenie\n")


def test_udawany_ssh_uruchamia_pulsator_lokalnie_z_osobna_baza(udawany_ssh: UdawanySsh) -> None:
    """Cała droga przez skrypt ssh w PATH na osobnym HOME i XDG_DATA_HOME, także z cudzysłowem."""
    id_z_cudzyslowem = 'cron:echo "hej"'
    zdalna_baza = Baza(udawany_ssh.sciezka_bazy)
    try:
        zdalna_baza.zapisz_automat(
            Automat(
                id=id_z_cudzyslowem,
                maszyna="zdalny",
                zrodlo="cron",
                nazwa="Zdalna kopia",
                polecenie='echo "hej"',
            )
        )
    finally:
        zdalna_baza.zamknij()

    stan = uruchom_pulsator(udawany_ssh.polecenia, "vps", ["stan", "--json"])
    assert stan.kod == 0, stan.stderr
    dane_stanu = json.loads(stan.stdout)
    assert [a["id"] for a in dane_stanu["automaty"]] == [id_z_cudzyslowem]

    szczegoly = uruchom_pulsator(
        udawany_ssh.polecenia, "vps", ["automat", id_z_cudzyslowem, "--json"]
    )
    assert szczegoly.kod == 0, szczegoly.stderr
    assert json.loads(szczegoly.stdout)["id"] == id_z_cudzyslowem

    akcja = uruchom_pulsator(
        udawany_ssh.polecenia, "vps", ["akcja", id_z_cudzyslowem, "grupa", "--grupa", "Zdalne"]
    )
    assert akcja.kod == 0, akcja.stderr
    assert json.loads(akcja.stdout) == {"id": id_z_cudzyslowem, "grupa": "Zdalne"}

    wersja = uruchom_pulsator(udawany_ssh.polecenia, "vps", ["--version", "--json"])
    assert wersja.kod == 0, wersja.stderr
    dane_wersji = json.loads(wersja.stdout)
    assert {"numer", "commit", "data"} == set(dane_wersji)

    assert len(udawany_ssh.wywolania()) == 4


def test_udawany_ssh_izoluje_home_i_xdg_dla_roznych_hostow(udawany_ssh: UdawanySsh) -> None:
    """Każdy zarejestrowany host dostaje własny HOME i XDG_DATA_HOME poza katalogiem testu."""
    home_mac, dane_mac = udawany_ssh.dodaj_host("mac")
    wynik = uruchom_ssh(
        udawany_ssh.polecenia,
        "mac",
        ["sh", "-c", 'printf "%s|%s" "$HOME" "$XDG_DATA_HOME"'],
    )
    assert wynik.kod == 0, wynik.stderr
    assert wynik.stdout == f"{home_mac}|{dane_mac}"

    domyslny = uruchom_ssh(
        udawany_ssh.polecenia,
        "vps",
        ["sh", "-c", 'printf "%s|%s" "$HOME" "$XDG_DATA_HOME"'],
    )
    assert domyslny.kod == 0, domyslny.stderr
    assert domyslny.stdout == f"{udawany_ssh.home}|{udawany_ssh.xdg_data_home}"
