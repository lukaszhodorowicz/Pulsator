"""Testy `pulsator komputer dodaj` całą drogą przez udawany ssh: brak uv, zły adres (S38)."""

import json
import platform
from dataclasses import dataclass
from pathlib import Path

import pytest

from pulsator import cli
from pulsator.baza import Baza
from pulsator.schemat import iso_utc
from pulsator.wersja import ZrodloKodu
from pulsator.zdalne.instalacja import ADRES_INSTALATORA_UV
from pulsator.zdalne.komputery import Komputer, lista_komputerow
from pulsator.zdalne.ssh import uruchom_pulsator
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ
from tests.udawany_ssh import UdawanySsh
from tests.udawany_zdalny import PoleceniaGlownego, ZdalnyKomputer, przygotuj_zdalny

COMMIT = "0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"
NOWY_COMMIT = "fedcba98765432100123456789abcdef01234567"
REPOZYTORIUM = Path("/repozytorium/glownego")


@dataclass
class Glowny:
    """Komputer główny w teście: jego baza, polecenia i wydruk poleceń `pulsator komputer`."""

    baza: Baza
    polecenia: PoleceniaGlownego
    ssh: UdawanySsh
    monkeypatch: pytest.MonkeyPatch
    capsys: pytest.CaptureFixture[str]

    def ustaw_commit(self, commit: str | None) -> None:
        zrodlo = ZrodloKodu("0.1.0", commit, katalog=REPOZYTORIUM if commit else None)
        self.monkeypatch.setattr(cli, "zrodlo_pakietu", lambda _polecenia: zrodlo)

    def komputer(self, *argumenty: str) -> tuple[int, str, str]:
        kod = cli.main(["komputer", *argumenty])
        wydruk = self.capsys.readouterr()
        return kod, wydruk.out, wydruk.err

    def wpisy(self) -> list[Komputer]:
        return lista_komputerow(self.baza)

    def zdalna_wersja(self, adres: str) -> dict[str, str]:
        wynik = uruchom_pulsator(self.ssh.polecenia, adres, ["--version", "--json"])
        assert wynik.kod == 0, wynik.stderr
        return json.loads(wynik.stdout)


@pytest.fixture
def glowny(
    udawany_ssh: UdawanySsh,
    baza: Baza,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Glowny:
    polecenia = PoleceniaGlownego(udawany_ssh.polecenia)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "zegar_systemu", lambda: StalyZegar(TERAZ))
    g = Glowny(baza, polecenia, udawany_ssh, monkeypatch, capsys)
    g.ustaw_commit(COMMIT)
    return g


def _pozycje(wydruk: str, *fragmenty: str) -> list[int]:
    linie = wydruk.splitlines()
    return [next(i for i, linia in enumerate(linie) if f in linia) for f in fragmenty]


def test_dodaj_na_czystym_home_instaluje_i_zapisuje_komputer(glowny: Glowny) -> None:
    """S38: pakiet z commita głównego trafia przez SSH, uv go instaluje, komputer jest w tabeli."""
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    kod, wydruk, blad = glowny.komputer("dodaj", "vps", "--nazwa", "Serwer")
    assert kod == 0, blad
    kolejnosc = _pozycje(
        wydruk,
        "Sprawdzam połączenie SSH z vps",
        "uv jest:",
        "Przygotowuję pakiet Pulsatora z commita 0a1b2c3",
        "Kopiuję pakiet",
        "uv tool install --force",
        "pulsator zainstaluj --zdalny",
        "tym samym co tutaj",
        "Komputer »Serwer« (vps) dodany",
    )
    assert kolejnosc == sorted(kolejnosc)
    assert platform.system() in wydruk

    (instalacja,) = zdalny.uv()
    assert instalacja[:3] == ["tool", "install", "--force"]
    assert instalacja[3] == f"{zdalny.home}/.cache/pulsator/pulsator-0a1b2c3.tar.gz"
    assert not Path(instalacja[3]).exists()  # pakiet po instalacji nie zalega
    uslugi = list(zdalny.home.rglob("pulsator.service")) + list(zdalny.home.rglob("*.plist"))
    assert len(uslugi) == 1
    assert "zbieraj" in uslugi[0].read_text(encoding="utf-8")
    assert zdalny.system()  # usługa założona udawanym systemctl albo launchctl
    assert zdalny.curl() == []

    assert glowny.zdalna_wersja("vps")["commit"] == COMMIT[:7]
    (git,) = glowny.polecenia.git
    assert git[:4] == ["git", "-C", str(REPOZYTORIUM), "archive"] and COMMIT in git

    (wpis,) = glowny.wpisy()
    assert (wpis.nazwa, wpis.adres_ssh, wpis.system) == ("Serwer", "vps", platform.system())
    assert (wpis.wersja, wpis.commit) == ("0.1.0", COMMIT[:7])
    assert wpis.ostatni_odczyt == wpis.dodany == iso_utc(TERAZ)
    assert wpis.ostatni_blad is None
    assert json.loads(wpis.migawka_stanu or "")["automaty"] == []


def test_dodaj_bez_nazwy_bierze_host_z_adresu(glowny: Glowny) -> None:
    przygotuj_zdalny(glowny.ssh, "jan@mac-mini.local")
    kod, _wydruk, blad = glowny.komputer("dodaj", "jan@mac-mini.local")
    assert kod == 0, blad
    assert [w.nazwa for w in glowny.wpisy()] == ["mac-mini.local"]


def test_dodaj_gdy_brak_uv_instaluje_go_i_mowi_o_tym(glowny: Glowny) -> None:
    """S38: bez uv Pulsator stawia go oficjalnym instalatorem, wypisuje to i instaluje dalej."""
    zdalny = przygotuj_zdalny(glowny.ssh, "vps", z_uv=False)
    kod, wydruk, blad = glowny.komputer("dodaj", "vps")
    assert kod == 0, blad
    kolejnosc = _pozycje(
        wydruk, "Na vps nie ma uv, instaluję go oficjalnym instalatorem", "uv zainstalowany:"
    )
    assert kolejnosc == sorted(kolejnosc)
    assert ADRES_INSTALATORA_UV in wydruk
    assert zdalny.curl() == [f"-LsSf {ADRES_INSTALATORA_UV}"]
    assert (zdalny.home / ".local" / "bin" / "uv").exists()
    assert glowny.zdalna_wersja("vps")["commit"] == COMMIT[:7]
    assert [w.nazwa for w in glowny.wpisy()] == ["vps"]


def test_dodaj_gdy_uv_nie_da_sie_zainstalowac_przerywa_z_rada(glowny: Glowny) -> None:
    zdalny = przygotuj_zdalny(glowny.ssh, "vps", z_uv=False, z_curl=False)
    kod, wydruk, blad = glowny.komputer("dodaj", "vps")
    assert kod == 1
    assert "Nie udało się zainstalować uv na vps" in blad
    assert "docs.astral.sh/uv" in blad
    assert "Przygotowuję pakiet" not in wydruk
    assert glowny.wpisy() == [] and glowny.polecenia.git == [] and zdalny.uv() == []


@pytest.mark.parametrize("adres", ["vps; id", "moj serwer", "root@host:22", "-oProxyCommand=id"])
def test_dodaj_zly_adres_odmawia_bez_wolania_ssh(glowny: Glowny, adres: str) -> None:
    """S38: adres ze znakami powłoki, spacją albo portem nie trafia do ssh."""
    kod, _wydruk, blad = glowny.komputer("dodaj", "--nazwa=x", "--", adres)
    assert kod == 1
    assert "Nieprawidłowy adres SSH" in blad and "~/.ssh/config" in blad
    assert glowny.ssh.wywolania() == [] and glowny.wpisy() == []


def test_dodaj_adres_bez_polaczenia_mowi_co_sprawdzic(glowny: Glowny) -> None:
    """S38: ssh nie łączy się (kod 255): błąd z poleceniem do sprawdzenia, bez wpisu w tabeli."""
    glowny.ssh.zmien_konfig("niedostepne", ["padniety"])
    kod, wydruk, blad = glowny.komputer("dodaj", "padniety")
    assert kod == 1
    assert "Nie udało się połączyć z padniety" in blad and "Connection refused" in blad
    assert "»ssh padniety« łączy się bez pytania o hasło" in blad
    assert wydruk.splitlines() == ["Sprawdzam połączenie SSH z padniety…"]
    assert glowny.wpisy() == [] and glowny.polecenia.git == []


def test_drugie_dodanie_tego_samego_adresu_nie_dubluje_wpisu(glowny: Glowny) -> None:
    """S38: ponowne dodanie adresu instaluje od nowa i zostawia jeden wpis z pierwszą datą."""
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps", "--nazwa", "Serwer")[0] == 0
    glowny.monkeypatch.setattr(
        cli, "zegar_systemu", lambda: StalyZegar(TERAZ.replace(hour=TERAZ.hour + 1))
    )
    assert glowny.komputer("dodaj", "vps")[0] == 0
    (wpis,) = glowny.wpisy()
    assert (wpis.nazwa, wpis.adres_ssh, wpis.dodany) == ("Serwer", "vps", iso_utc(TERAZ))
    assert wpis.ostatni_odczyt != wpis.dodany
    assert len(zdalny.uv()) == 2

    assert glowny.komputer("dodaj", "vps", "--nazwa", "Nowa nazwa")[0] == 0
    assert [(w.nazwa, w.adres_ssh) for w in glowny.wpisy()] == [("Nowa nazwa", "vps")]


def test_dodaj_nazwa_zajeta_przez_inny_adres_odmawia_przed_polaczeniem(glowny: Glowny) -> None:
    przygotuj_zdalny(glowny.ssh, "vps")
    przygotuj_zdalny(glowny.ssh, "mac")
    assert glowny.komputer("dodaj", "vps", "--nazwa", "Serwer")[0] == 0
    ile = len(glowny.ssh.wywolania())
    kod, _wydruk, blad = glowny.komputer("dodaj", "mac", "--nazwa", "Serwer")
    assert kod == 1 and "Nazwę »Serwer« ma już komputer vps" in blad
    assert len(glowny.ssh.wywolania()) == ile
    assert [w.adres_ssh for w in glowny.wpisy()] == ["vps"]


def test_dodaj_bez_znanego_commita_glownego_odmawia(glowny: Glowny) -> None:
    przygotuj_zdalny(glowny.ssh, "vps")
    glowny.ustaw_commit(None)
    kod, _wydruk, blad = glowny.komputer("dodaj", "vps")
    assert kod == 1 and "z którego commita" in blad
    assert glowny.ssh.wywolania() == []


def test_zdalny_fixture_typ(glowny: Glowny) -> None:
    """Udawany zdalny komputer nie ma w PATH prawdziwego uv ani systemctl."""
    zdalny: ZdalnyKomputer = przygotuj_zdalny(glowny.ssh, "vps", z_uv=False)
    assert not (zdalny.katalog_bin / "uv").exists()
    systemctl = zdalny.katalog_bin / "systemctl"
    assert not systemctl.is_symlink() and "usluga-nie-wstaje" in systemctl.read_text("utf-8")
