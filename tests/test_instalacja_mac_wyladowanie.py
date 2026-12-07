"""Testy przeładowania usługi na Macu: bootstrap dopiero po zamknięciu starej usługi (S47)."""

from pathlib import Path

import pytest

from pulsator.baza import Baza
from pulsator.instalacja import BladInstalacji, zainstaluj
from pulsator.napisy import napisy
from pulsator.system import WynikPolecenia
from tests.test_instalacja import _bez_pytania, _kontekst, _z_haslem
from tests.udawany_launchd import BLAD_5, BLAD_37, UdawanyLaunchd

PANEL = "pl.pulsator.panel"
ZBIERACZ = "pl.pulsator.zbieracz"


def _plik(tmp_path: Path, etykieta: str) -> Path:
    return tmp_path / "dom" / "Library" / "LaunchAgents" / f"{etykieta}.plist"


def test_S47_bootstrap_dopiero_gdy_stara_usluga_zniknie(tmp_path: Path, baza: Baza) -> None:
    """S47: komputer główny; print trzy razy zwraca 0, potem 113 i dopiero wtedy idzie bootstrap."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    plik = _plik(tmp_path, PANEL)
    launchd = UdawanyLaunchd(zaladowane={f"gui/501/{PANEL}"}, zwloka=3)
    assert zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj) == str(plik)
    assert launchd.wywolania == [
        ["launchctl", "print", "gui/501"],
        ["launchctl", "bootout", f"gui/501/{PANEL}"],
        ["launchctl", "bootout", f"user/501/{PANEL}"],
        *[["launchctl", "print", f"gui/501/{PANEL}"]] * 4,
        ["launchctl", "print", f"user/501/{PANEL}"],
        ["launchctl", "bootstrap", "gui/501", str(plik)],
        ["launchctl", "print", f"gui/501/{PANEL}"],
    ]
    assert launchd.przerwy == [0.2, 0.2, 0.2]
    assert launchd.zaladowane == {f"gui/501/{PANEL}"}


def test_S47_zdalny_czeka_na_zamkniecie_dawnego_panelu_w_domenie_user(
    tmp_path: Path, baza: Baza
) -> None:
    """S47: `--zdalny` przez SSH: dawny panel znika z user/<uid>, zanim ruszy bootstrap."""
    kontekst = _kontekst(tmp_path, "Darwin", tylko_zbieracz=True)
    stary = _plik(tmp_path, PANEL)
    stary.parent.mkdir(parents=True)
    stary.write_bytes(b"")
    launchd = UdawanyLaunchd(przy_ekranie=False, zaladowane={f"user/501/{PANEL}"}, zwloka=2)
    zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj)
    ostatni_print_panelu = max(
        i
        for i, w in enumerate(launchd.wywolania)
        if w == ["launchctl", "print", f"user/501/{PANEL}"]
    )
    (bootstrap,) = launchd.bootstrapy()
    assert bootstrap == ["launchctl", "bootstrap", "user/501", str(_plik(tmp_path, ZBIERACZ))]
    assert launchd.wywolania.index(bootstrap) > ostatni_print_panelu
    assert launchd.przerwy == [0.2, 0.2]
    assert launchd.zaladowane == {f"user/501/{ZBIERACZ}"} and not stary.exists()


def test_S47_czekanie_na_stara_usluge_ma_granice_15_s(tmp_path: Path, baza: Baza) -> None:
    """S47: usługa, która nie znika, nie wiesza instalacji: 75 odpytań co 0,2 s i czytelny błąd."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    launchd = UdawanyLaunchd(zaladowane={f"gui/501/{PANEL}"}, zwloka=10_000)
    with pytest.raises(BladInstalacji, match="Operation already in progress"):
        zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj)
    assert launchd.przerwy == [0.2] * 75 + [1.0] * 3


def test_S47_bootstrap_z_bledem_37_powtorzony_konczy_sie_sukcesem(
    tmp_path: Path, baza: Baza
) -> None:
    """S47: bootstrap zwraca 37 za pierwszym razem i 0 za drugim; instalacja się udaje."""
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    launchd = UdawanyLaunchd(bledy_bootstrapu=[BLAD_37])
    plik = _plik(tmp_path, PANEL)
    assert zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj) == str(plik)
    assert len(launchd.bootstrapy()) == 2 and launchd.przerwy == [1.0]
    assert launchd.zaladowane == {f"gui/501/{PANEL}"}


def test_S47_bootstrap_z_bledem_5_powtarzany_najwyzej_3_razy(tmp_path: Path, baza: Baza) -> None:
    """S47: uparty błąd 5 kończy się po trzech powtórkach, a rada podaje `zainstaluj --zdalny`."""
    kontekst = _kontekst(tmp_path, "Darwin", tylko_zbieracz=True)
    launchd = UdawanyLaunchd(bledy_bootstrapu=[BLAD_5] * 4)
    with pytest.raises(BladInstalacji, match="Input/output error") as blad:
        zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj)
    assert len(launchd.bootstrapy()) == 4 and launchd.przerwy == [1.0, 1.0, 1.0]
    assert str(blad.value).endswith("Powtórz: pulsator zainstaluj --zdalny")


def test_S47_inny_blad_bootstrapu_nie_jest_powtarzany(tmp_path: Path, baza: Baza) -> None:
    kontekst = _z_haslem(_kontekst(tmp_path, "Darwin"))
    odmowa = WynikPolecenia(1, "", "Bootstrap failed: 1: Operation not permitted")
    launchd = UdawanyLaunchd(bledy_bootstrapu=[odmowa])
    with pytest.raises(BladInstalacji, match="Operation not permitted") as blad:
        zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj)
    assert len(launchd.bootstrapy()) == 1 and launchd.przerwy == []
    assert str(blad.value).endswith("Powtórz: pulsator zainstaluj")


def test_S47_usluga_niezaladowana_po_bootstrapie_daje_blad(tmp_path: Path, baza: Baza) -> None:
    """S47: bootstrap zwrócił 0, ale launchctl print nie widzi usługi; instalacja kończy błędem."""
    kontekst = _kontekst(tmp_path, "Darwin", tylko_zbieracz=True)
    launchd = UdawanyLaunchd(przy_ekranie=False, laduje=False)
    with pytest.raises(BladInstalacji, match="nie ma w launchd") as blad:
        zainstaluj(kontekst, launchd, baza, _bez_pytania, launchd.czekaj)
    assert f"user/501/{ZBIERACZ}" in str(blad.value)
    assert "Zaloguj się przy ekranie i powtórz: pulsator zainstaluj --zdalny" in str(blad.value)


def test_S47_blad_uslugi_zdalnej_podaje_polecenie_ktore_naprawia() -> None:
    """S47: błąd instalacji przez SSH każe uruchomić tam `pulsator zainstaluj --zdalny`."""
    tekst = napisy()["komputer_blad_uslugi"]
    rada = tekst.split("{opis}", 1)[1]
    assert "pulsator zainstaluj --zdalny" in rada and "{adres}" in rada
