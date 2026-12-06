"""Testy harmonogramu launchd na macOS: pliki plist, launchctl bootstrap, wstrzymanie i start."""

import plistlib
from pathlib import Path

import pytest

from pulsator.harmonogram import (
    BladHarmonogramu,
    Harmonogram,
    HarmonogramLaunchd,
    domyslny_harmonogram,
)
from pulsator.model import Automat
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zrodla.launchd_odczyt import wczytaj_plik_plist


def _automat(id_: str = "raport", kiedy: str = "codziennie o 07:00", **pola: object) -> Automat:
    return Automat(
        id=id_,
        maszyna="macbook",
        zrodlo="pulsator",
        nazwa="Raport",
        polecenie=f"pulsator uruchom {id_}",
        harmonogram_slowami=kiedy,
        **pola,  # type: ignore[arg-type]
    )


def _plist_sciezka(tmp_path: Path, automat_id: str = "raport") -> Path:
    return tmp_path / f"pl.pulsator.{automat_id}.plist"


@pytest.mark.parametrize(
    ("kiedy", "klucz", "wartosc"),
    [
        ("codziennie o 07:30", "StartCalendarInterval", {"Hour": 7, "Minute": 30}),
        ("co 15 min", "StartInterval", 900),
        ("co 3 godz.", "StartInterval", 10800),
        (
            "w dni: pn, śr, pt o 08:15",
            "StartCalendarInterval",
            [
                {"Weekday": 1, "Hour": 8, "Minute": 15},
                {"Weekday": 3, "Hour": 8, "Minute": 15},
                {"Weekday": 5, "Hour": 8, "Minute": 15},
            ],
        ),
    ],
)
def test_launchd_zapisuje_plist_i_wola_bootstrap_dla_trzech_trybow(
    tmp_path: Path, kiedy: str, klucz: str, wartosc: object
) -> None:
    """S26, S27: plik pl.pulsator.<id>.plist ma ProgramArguments, porę i launchctl bootstrap."""
    sciezka = _plist_sciezka(tmp_path)
    polecenia = UdawanePolecenia(
        {("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(0, "", "")}
    )
    h: Harmonogram = HarmonogramLaunchd(
        katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin"
    )

    h.zapisz(_automat(kiedy=kiedy))

    assert sciezka.is_file()
    dane = plistlib.loads(sciezka.read_bytes())
    assert dane["Label"] == "pl.pulsator.raport"
    assert dane["ProgramArguments"] == ["pulsator", "uruchom", "raport"]
    assert dane[klucz] == wartosc
    assert "Disabled" not in dane
    assert polecenia.wywolania == [["launchctl", "bootstrap", "gui/501", str(sciezka)]]

    wpis = wczytaj_plik_plist(sciezka)
    assert wpis is not None
    assert wpis.etykieta == "pl.pulsator.raport"
    assert wpis.polecenie == "pulsator uruchom raport"
    assert wpis.wstrzymany is False


def test_launchd_ponowny_zapis_najpierw_robi_bootout(tmp_path: Path) -> None:
    sciezka = _plist_sciezka(tmp_path)
    polecenia = UdawanePolecenia(
        {
            ("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(0, "", ""),
            ("launchctl", "bootout", "gui/501/pl.pulsator.raport"): WynikPolecenia(0, "", ""),
        }
    )
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin")

    h.zapisz(_automat(kiedy="codziennie o 07:00"))
    h.zapisz(_automat(kiedy="co 20 min"))

    assert polecenia.wywolania == [
        ["launchctl", "bootstrap", "gui/501", str(sciezka)],
        ["launchctl", "bootout", "gui/501/pl.pulsator.raport"],
        ["launchctl", "bootstrap", "gui/501", str(sciezka)],
    ]
    dane = plistlib.loads(sciezka.read_bytes())
    assert dane["StartInterval"] == 1200
    assert "StartCalendarInterval" not in dane


def test_launchd_wstrzymaj_i_wznow(tmp_path: Path) -> None:
    """S31: wstrzymaj robi bootout i Disabled=True; wznow zdejmuje Disabled i robi bootstrap."""
    sciezka = _plist_sciezka(tmp_path)
    polecenia = UdawanePolecenia(
        {
            ("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(0, "", ""),
            ("launchctl", "bootout", "gui/501/pl.pulsator.raport"): WynikPolecenia(0, "", ""),
        }
    )
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin")
    h.zapisz(_automat())

    h.wstrzymaj("raport")
    dane_wstrzymane = plistlib.loads(sciezka.read_bytes())
    assert dane_wstrzymane["Disabled"] is True
    assert polecenia.wywolania[-1] == ["launchctl", "bootout", "gui/501/pl.pulsator.raport"]

    h.wznow("raport")
    dane_wznowione = plistlib.loads(sciezka.read_bytes())
    assert "Disabled" not in dane_wznowione
    assert polecenia.wywolania[-1] == ["launchctl", "bootstrap", "gui/501", str(sciezka)]


def test_launchd_usun_wyrejestrowuje_i_kasuje_plist(tmp_path: Path) -> None:
    sciezka = _plist_sciezka(tmp_path)
    polecenia = UdawanePolecenia(
        {
            ("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(0, "", ""),
            ("launchctl", "bootout", "gui/501/pl.pulsator.raport"): WynikPolecenia(0, "", ""),
        }
    )
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin")
    h.zapisz(_automat())

    h.usun("raport")

    assert not sciezka.exists()
    assert polecenia.wywolania[-1] == ["launchctl", "bootout", "gui/501/pl.pulsator.raport"]


def test_launchd_uruchom_teraz_wola_kickstart(tmp_path: Path) -> None:
    """S30: `uruchom_teraz` uruchamia LaunchAgenta poleceniem `launchctl kickstart`."""
    polecenia = UdawanePolecenia(
        {("launchctl", "kickstart", "gui/501/pl.pulsator.raport"): WynikPolecenia(0, "", "")}
    )
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin")

    h.uruchom_teraz("raport")

    assert polecenia.wywolania == [["launchctl", "kickstart", "gui/501/pl.pulsator.raport"]]


def test_launchd_odrzuca_cudzy_automat_i_bledy_launchctl(tmp_path: Path) -> None:
    """S17: cudzy automat (zrodlo != pulsator) nie tworzy pliku plist ani nie woła launchctl."""
    polecenia = UdawanePolecenia()
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin")
    cudzy = Automat(
        id="obcy",
        maszyna="m",
        zrodlo="launchd",
        nazwa="Obcy",
        polecenie="/bin/true",
        harmonogram_slowami="codziennie o 07:00",
    )
    with pytest.raises(BladHarmonogramu):
        h.zapisz(cudzy)
    assert polecenia.wywolania == []
    assert list(tmp_path.glob("*.plist")) == []

    with pytest.raises(BladHarmonogramu):
        h.zapisz(_automat())
    assert not _plist_sciezka(tmp_path).exists()


def test_launchd_zapisz_cofa_poprzedni_plist_przy_bledzie_bootstrap(tmp_path: Path) -> None:
    """Błąd `launchctl bootstrap` przy aktualizacji przywraca poprzednią treść pliku plist."""
    sciezka = _plist_sciezka(tmp_path)
    polecenia_ok = UdawanePolecenia(
        {("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(0, "", "")}
    )
    HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia_ok, uid=501, system="Darwin").zapisz(
        _automat(kiedy="codziennie o 07:00")
    )
    przed = sciezka.read_bytes()

    polecenia_blad = UdawanePolecenia(
        {
            ("launchctl", "bootout", "gui/501/pl.pulsator.raport"): WynikPolecenia(0, "", ""),
            ("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(5, "", "błąd"),
        }
    )
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia_blad, uid=501, system="Darwin")
    with pytest.raises(BladHarmonogramu):
        h.zapisz(_automat(kiedy="co 15 min"))
    assert sciezka.read_bytes() == przed


def test_launchd_wznow_jest_idempotentne_dla_aktywnego_wpisu(tmp_path: Path) -> None:
    """S31: ponowne `wznow` na aktywnym pliku plist bez `Disabled` nie woła `bootstrap`."""
    sciezka = _plist_sciezka(tmp_path)
    polecenia = UdawanePolecenia(
        {("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(0, "", "")}
    )
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin")
    h.zapisz(_automat())
    polecenia.wywolania.clear()

    h.wznow("raport")

    assert polecenia.wywolania == []


def test_launchd_obsluguje_realne_id_z_prefiksem_pulsator(tmp_path: Path) -> None:
    """S26, S27, S30, S31: ID `pulsator:<slug>` daje plik `pl.pulsator.<slug>.plist` bez `:`
    oraz `ProgramArguments` z pełnym ID."""
    pelne_id = "pulsator:a1b2c3d4e5f6"
    sciezka = tmp_path / "pl.pulsator.a1b2c3d4e5f6.plist"
    cel = "gui/501/pl.pulsator.a1b2c3d4e5f6"
    polecenia = UdawanePolecenia(
        {
            ("launchctl", "bootstrap", "gui/501", str(sciezka)): WynikPolecenia(0, "", ""),
            ("launchctl", "bootout", cel): WynikPolecenia(0, "", ""),
            ("launchctl", "kickstart", cel): WynikPolecenia(0, "", ""),
        }
    )
    h = HarmonogramLaunchd(katalog=tmp_path, polecenia=polecenia, uid=501, system="Darwin")

    h.zapisz(_automat(id_=pelne_id, kiedy="codziennie 07:00"))
    dane = plistlib.loads(sciezka.read_bytes())
    assert dane["Label"] == "pl.pulsator.a1b2c3d4e5f6"
    assert dane["ProgramArguments"] == ["pulsator", "uruchom", pelne_id]

    h.wstrzymaj(pelne_id)
    assert plistlib.loads(sciezka.read_bytes())["Disabled"] is True
    h.wznow(pelne_id)
    assert "Disabled" not in plistlib.loads(sciezka.read_bytes())
    h.uruchom_teraz(pelne_id)
    h.usun(pelne_id)
    assert not sciezka.exists()

    with pytest.raises(BladHarmonogramu):
        h.usun("launchd:com.user.job")


def test_domyslny_harmonogram_wybiera_launchd_na_macu_z_launchd(tmp_path: Path) -> None:
    polecenia = UdawanePolecenia({("launchctl", "print", "gui/501"): WynikPolecenia(0, "", "")})
    h = domyslny_harmonogram(
        polecenia=polecenia, system="Darwin", uid=501, katalog_launchd=tmp_path
    )
    assert isinstance(h, HarmonogramLaunchd)
