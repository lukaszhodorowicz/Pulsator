"""Testy `pulsator komputer zaktualizuj`, `usun`, `lista` oraz pakietu z plikiem wydania (S38)."""

import io
import json
import tarfile
from pathlib import Path

import pytest

from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.wersja import Wersja, ZrodloKodu, ustal_wersje, zrodlo_kodu
from pulsator.zdalne.pakiet import BladPakietu, przygotuj_pakiet
from tests.test_komputer_dodaj import COMMIT, NOWY_COMMIT, Glowny, glowny  # noqa: F401
from tests.udawany_zdalny import przygotuj_zdalny


def test_zaktualizuj_przy_tym_samym_commicie_nic_nie_instaluje(glowny: Glowny) -> None:  # noqa: F811
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps")[0] == 0
    kod, wydruk, blad = glowny.komputer("zaktualizuj", "vps")
    assert kod == 0, blad
    assert "ma już ten sam commit co tutaj (0a1b2c3)" in wydruk
    assert len(zdalny.uv()) == 1 and len(glowny.polecenia.git) == 1


def test_zaktualizuj_przy_innym_commicie_instaluje_ta_sama_droga(glowny: Glowny) -> None:  # noqa: F811
    """S38: commit główny się zmienił, więc tamten komputer dostaje nowy pakiet i nowy commit."""
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps", "--nazwa", "Serwer")[0] == 0
    glowny.ustaw_commit(NOWY_COMMIT)
    kod, wydruk, blad = glowny.komputer("zaktualizuj", "Serwer")
    assert kod == 0, blad
    assert "Na komputerze »Serwer« jest 0a1b2c3, tutaj fedcba9; aktualizuję." in wydruk
    assert "Komputer »Serwer« zaktualizowany do fedcba9." in wydruk
    assert zdalny.uv()[-1][3].endswith("pulsator-fedcba9.tar.gz") and len(zdalny.uv()) == 2
    assert glowny.zdalna_wersja("vps")["commit"] == "fedcba9"
    (wpis,) = glowny.wpisy()
    assert (wpis.nazwa, wpis.commit) == ("Serwer", "fedcba9")


def test_zaktualizuj_nieznany_komputer(glowny: Glowny) -> None:  # noqa: F811
    kod, _wydruk, blad = glowny.komputer("zaktualizuj", "nie-ma")
    assert kod == 1 and "Nie ma komputera »nie-ma«" in blad and "komputer lista" in blad
    assert glowny.ssh.wywolania() == []


def test_usun_wypisuje_z_tabeli_bez_laczenia(glowny: Glowny) -> None:  # noqa: F811
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps")[0] == 0
    ile = len(glowny.ssh.wywolania())
    kod, wydruk, blad = glowny.komputer("usun", "vps")
    assert kod == 0, blad
    assert "Komputer »vps« wypisany z listy." in wydruk
    assert glowny.wpisy() == [] and len(glowny.ssh.wywolania()) == ile
    assert (zdalny.home / ".local" / "bin" / "pulsator").exists()


def test_usun_z_odinstaluj_wola_tam_pulsator_odinstaluj_i_zostawia_dane(glowny: Glowny) -> None:  # noqa: F811
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps")[0] == 0
    przed = len(zdalny.system())
    kod, wydruk, blad = glowny.komputer("usun", "vps", "--odinstaluj")
    assert kod == 0, blad
    assert glowny.ssh.wywolania()[-1]["polecenie"].endswith("pulsator odinstaluj")
    assert len(zdalny.system()) > przed
    assert "dane i hasło tam zostały" in wydruk
    assert (zdalny.dane / "pulsator" / "pulsator.sqlite").exists()
    assert glowny.wpisy() == []


def test_usun_z_odinstaluj_bez_polaczenia_zostawia_wpis(glowny: Glowny) -> None:  # noqa: F811
    przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps")[0] == 0
    glowny.ssh.zmien_konfig("niedostepne", ["vps"])
    kod, _wydruk, blad = glowny.komputer("usun", "vps", "--odinstaluj")
    assert kod == 1
    assert "Wpis zostaje" in blad and "pulsator komputer usun vps" in blad
    assert [w.nazwa for w in glowny.wpisy()] == ["vps"]


def test_lista_pusta_i_z_komputerem(glowny: Glowny) -> None:  # noqa: F811
    kod, wydruk, _blad = glowny.komputer("lista")
    assert kod == 0 and "pulsator komputer dodaj" in wydruk
    przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps", "--nazwa", "Serwer")[0] == 0
    kod, wydruk, _blad = glowny.komputer("lista")
    (wiersz,) = wydruk.splitlines()
    assert kod == 0
    assert all(f in wiersz for f in ("Serwer", "vps", "Pulsator 0.1.0", "0a1b2c3"))


def _nazwy_i_wydanie(plik: Path) -> tuple[list[str], dict[str, str]]:
    with tarfile.open(plik) as tar:
        nazwy = tar.getnames()
        wydanie = tar.extractfile("pulsator-0a1b2c3/pulsator/wydanie.json")
        assert wydanie is not None
        return nazwy, json.loads(wydanie.read())


def test_pakiet_z_klonu_wola_git_archive_i_doklada_plik_wydania(tmp_path: Path) -> None:
    """Kod z klonu: archiwum prosto z tego repozytorium, commit główny w pulsator/wydanie.json."""
    polecenia = UdawanePolecenia()
    archiwum = [
        "git",
        "-C",
        "/repo",
        "archive",
        "--format=tar",
        "--prefix=pulsator-0a1b2c3/",
        "-o",
        str(tmp_path / "pulsator-0a1b2c3.tar"),
        COMMIT,
        "pyproject.toml",
        "README.md",
        "pulsator",
    ]
    polecenia.wyniki[tuple(archiwum)] = WynikPolecenia(0, "", "")
    zrodlo = ZrodloKodu("0.1.0", COMMIT, katalog=Path("/repo"))
    pakiet = przygotuj_pakiet(polecenia, zrodlo, tmp_path)
    assert polecenia.wywolania == [archiwum]
    assert pakiet.plik == tmp_path / "pulsator-0a1b2c3.tar.gz" and pakiet.krotki_commit == "0a1b2c3"
    _nazwy, wydanie = _nazwy_i_wydanie(pakiet.plik)
    assert wydanie == {"commit": COMMIT, "url": None}


def test_pakiet_z_instalacji_z_gita_klonuje_adres_repozytorium(tmp_path: Path) -> None:
    """Instalacja z adresu gita: klon tego adresu dostępem komputera głównego, potem archiwum."""
    url = "https://github.com/lukaszhodorowicz/Pulsator"

    class Git(UdawanePolecenia):
        def uruchom(
            self,
            polecenie: list[str],
            kodowanie: str | None = None,
            limit_s: float | None = None,
            wejscie: str | None = None,
        ) -> WynikPolecenia:
            super().uruchom(polecenie, kodowanie, limit_s, wejscie)
            return WynikPolecenia(0, "", "")

    polecenia = Git()
    pakiet = przygotuj_pakiet(polecenia, ZrodloKodu("0.1.0", COMMIT, url=f"git+{url}"), tmp_path)
    klon = str(tmp_path / "repozytorium")
    assert polecenia.wywolania[0] == ["git", "clone", "--quiet", "--no-checkout", url, klon]
    assert polecenia.wywolania[1][:4] == ["git", "-C", klon, "archive"]
    assert _nazwy_i_wydanie(pakiet.plik)[1] == {"commit": COMMIT, "url": f"git+{url}"}


def test_pakiet_bez_dostepu_do_repozytorium_mowi_co_zrobic(tmp_path: Path) -> None:
    odmowa = WynikPolecenia(128, "", "fatal: could not read Username")
    polecenia = UdawanePolecenia()
    with pytest.raises(BladPakietu, match="zainstalowany z pakietu"):
        przygotuj_pakiet(polecenia, ZrodloKodu("0.1.0", COMMIT), tmp_path)
    assert polecenia.wywolania == []
    url = "https://github.com/lukaszhodorowicz/Pulsator"
    zrodlo = ZrodloKodu("0.1.0", COMMIT, url=url)
    klon = ("git", "clone", "--quiet", "--no-checkout", url, str(tmp_path / "repozytorium"))
    polecenia.wyniki[klon] = odmowa
    with pytest.raises(BladPakietu, match="could not read Username") as blad:
        przygotuj_pakiet(polecenia, zrodlo, tmp_path)
    assert "dostęp do repozytorium" in str(blad.value)


def test_wersja_z_pliku_wydania_w_pakiecie_wygrywa_bez_wolania_gita(tmp_path: Path) -> None:
    """Pakiet wgrany przez SSH: commit z pulsator/wydanie.json, choć obok leży katalog .git."""
    (tmp_path / ".git").mkdir()
    (tmp_path / "pulsator").mkdir()
    url = "https://github.com/lukaszhodorowicz/Pulsator"
    wydanie = io.StringIO()
    json.dump({"commit": COMMIT, "url": url}, wydanie)
    (tmp_path / "pulsator" / "wydanie.json").write_text(wydanie.getvalue(), encoding="utf-8")
    polecenia = UdawanePolecenia()
    assert zrodlo_kodu(polecenia, lambda: None, tmp_path) == ZrodloKodu("?", COMMIT, url=url)
    assert ustal_wersje(polecenia, lambda: None, tmp_path) == Wersja(
        "?", "0a1b2c3", None, f"{url}/commit/{COMMIT}"
    )
    assert polecenia.wywolania == []


def test_zepsuty_plik_wydania_jest_pomijany(tmp_path: Path) -> None:
    (tmp_path / "pulsator").mkdir()
    (tmp_path / "pulsator" / "wydanie.json").write_text("{zle", encoding="utf-8")
    assert ustal_wersje(UdawanePolecenia(), lambda: None, tmp_path).commit is None
