"""Testy harmonogramu Windows opartego o `schtasks` dla automatów Pulsatora."""

import pytest

from pulsator.harmonogram import (
    BladHarmonogramu,
    Harmonogram,
    HarmonogramWindows,
    domyslny_harmonogram,
)
from pulsator.model import Automat
from pulsator.system import UdawanePolecenia, WynikPolecenia


def _automat(id_: str = "raport", kiedy: str = "codziennie o 07:00", **pola: object) -> Automat:
    return Automat(
        id=id_,
        maszyna="PC",
        zrodlo="pulsator",
        nazwa="Raport",
        polecenie=f"pulsator uruchom {id_}",
        harmonogram_slowami=kiedy,
        **pola,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    ("kiedy", "oczekiwane_polecenie"),
    [
        (
            "codziennie o 07:30",
            [
                "schtasks",
                "/create",
                "/f",
                "/tn",
                "\\Pulsator\\raport",
                "/tr",
                "pulsator uruchom raport",
                "/sc",
                "DAILY",
                "/st",
                "07:30",
            ],
        ),
        (
            "co 15 min",
            [
                "schtasks",
                "/create",
                "/f",
                "/tn",
                "\\Pulsator\\raport",
                "/tr",
                "pulsator uruchom raport",
                "/sc",
                "MINUTE",
                "/mo",
                "15",
            ],
        ),
        (
            "co 2 godz.",
            [
                "schtasks",
                "/create",
                "/f",
                "/tn",
                "\\Pulsator\\raport",
                "/tr",
                "pulsator uruchom raport",
                "/sc",
                "HOURLY",
                "/mo",
                "2",
            ],
        ),
        (
            "w dni: pn, śr, pt o 08:15",
            [
                "schtasks",
                "/create",
                "/f",
                "/tn",
                "\\Pulsator\\raport",
                "/tr",
                "pulsator uruchom raport",
                "/sc",
                "WEEKLY",
                "/d",
                "MON,WED,FRI",
                "/st",
                "08:15",
            ],
        ),
    ],
)
def test_windows_schtasks_create_dla_trzech_trybow_pory(
    kiedy: str, oczekiwane_polecenie: list[str]
) -> None:
    """S26, S27: `schtasks /create` zakłada zadanie \\Pulsator\\<id> z `pulsator uruchom <id>`."""
    polecenia = UdawanePolecenia({tuple(oczekiwane_polecenie): WynikPolecenia(0, "SUCCESS", "")})
    h: Harmonogram = HarmonogramWindows(polecenia=polecenia, system="Windows")

    h.zapisz(_automat(kiedy=kiedy))

    assert polecenia.wywolania == [oczekiwane_polecenie]


def test_windows_zapisz_wstrzymanego_wylacza_zadanie() -> None:
    """S31: zapis automatu utworzonego jako wstrzymany wywołuje od razu `/change /disable`."""
    utworz = (
        "schtasks",
        "/create",
        "/f",
        "/tn",
        "\\Pulsator\\raport",
        "/tr",
        "pulsator uruchom raport",
        "/sc",
        "DAILY",
        "/st",
        "07:00",
    )
    wylacz = ("schtasks", "/change", "/tn", "\\Pulsator\\raport", "/disable")
    polecenia = UdawanePolecenia(
        {
            utworz: WynikPolecenia(0, "SUCCESS", ""),
            wylacz: WynikPolecenia(0, "SUCCESS", ""),
        }
    )
    h = HarmonogramWindows(polecenia=polecenia, system="Windows")

    h.zapisz(_automat(wstrzymany=True))

    assert polecenia.wywolania == [list(utworz), list(wylacz)]


def test_windows_wstrzymaj_wznow_usun_i_uruchom_teraz() -> None:
    """S30, S31: schtasks obsługuje wstrzymanie, wznowienie, usunięcie i uruchomienie od razu."""
    wylacz = ("schtasks", "/change", "/tn", "\\Pulsator\\raport", "/disable")
    wlacz = ("schtasks", "/change", "/tn", "\\Pulsator\\raport", "/enable")
    uruchom = ("schtasks", "/run", "/tn", "\\Pulsator\\raport")
    usun = ("schtasks", "/delete", "/tn", "\\Pulsator\\raport", "/f")
    polecenia = UdawanePolecenia(
        {
            wylacz: WynikPolecenia(0, "SUCCESS", ""),
            wlacz: WynikPolecenia(0, "SUCCESS", ""),
            uruchom: WynikPolecenia(0, "SUCCESS", ""),
            usun: WynikPolecenia(0, "SUCCESS", ""),
        }
    )
    h = HarmonogramWindows(polecenia=polecenia, system="Windows")

    h.wstrzymaj("raport")
    h.wznow("raport")
    h.uruchom_teraz("raport")
    h.usun("raport")

    assert polecenia.wywolania == [list(wylacz), list(wlacz), list(uruchom), list(usun)]


def test_windows_odrzuca_cudzy_automat_i_blad_schtasks() -> None:
    """S17: cudzy automat z Harmonogramu Windows nie jest zapisywany przez HarmonogramWindows."""
    polecenia = UdawanePolecenia()
    h = HarmonogramWindows(polecenia=polecenia, system="Windows")
    cudzy = Automat(
        id="obcy",
        maszyna="PC",
        zrodlo="harmonogram",
        nazwa="Obcy",
        polecenie="cmd.exe",
        harmonogram_slowami="codziennie o 07:00",
    )
    with pytest.raises(BladHarmonogramu):
        h.zapisz(cudzy)
    assert polecenia.wywolania == []

    with pytest.raises(BladHarmonogramu):
        h.uruchom_teraz("raport")


def test_windows_cytuje_sciezke_pulsatora_ze_spacja() -> None:
    cmd = (
        "schtasks",
        "/create",
        "/f",
        "/tn",
        "\\Pulsator\\raport",
        "/tr",
        '"C:\\Program Files\\Pulsator\\pulsator.exe" uruchom raport',
        "/sc",
        "DAILY",
        "/st",
        "07:00",
    )
    polecenia = UdawanePolecenia({cmd: WynikPolecenia(0, "SUCCESS", "")})
    h = HarmonogramWindows(
        polecenia=polecenia,
        system="Windows",
        polecenie_pulsatora="C:\\Program Files\\Pulsator\\pulsator.exe",
    )
    h.zapisz(_automat())
    assert polecenia.wywolania == [list(cmd)]


def test_domyslny_harmonogram_wybiera_windows() -> None:
    h = domyslny_harmonogram(polecenia=UdawanePolecenia(), system="Windows")
    assert isinstance(h, HarmonogramWindows)
    assert h.dostepne() is True


def test_windows_obsluguje_realne_id_z_prefiksem_pulsator() -> None:
    """S26, S27, S30, S31: ID `pulsator:<slug>` daje zadanie `\\Pulsator\\<slug>` bez `:`
    oraz `/tr` z pełnym `pulsator uruchom pulsator:<slug>`."""
    pelne_id = "pulsator:a1b2c3d4e5f6"
    zadanie = "\\Pulsator\\a1b2c3d4e5f6"
    utworz = (
        "schtasks",
        "/create",
        "/f",
        "/tn",
        zadanie,
        "/tr",
        f"pulsator uruchom {pelne_id}",
        "/sc",
        "DAILY",
        "/st",
        "07:00",
    )
    wylacz = ("schtasks", "/change", "/tn", zadanie, "/disable")
    wlacz = ("schtasks", "/change", "/tn", zadanie, "/enable")
    uruchom = ("schtasks", "/run", "/tn", zadanie)
    usun = ("schtasks", "/delete", "/tn", zadanie, "/f")
    polecenia = UdawanePolecenia(
        {cmd: WynikPolecenia(0, "SUCCESS", "") for cmd in (utworz, wylacz, wlacz, uruchom, usun)}
    )
    h = HarmonogramWindows(polecenia=polecenia, system="Windows")

    h.zapisz(_automat(id_=pelne_id, kiedy="codziennie 07:00"))
    h.wstrzymaj(pelne_id)
    h.wznow(pelne_id)
    h.uruchom_teraz(pelne_id)
    h.usun(pelne_id)

    assert polecenia.wywolania == [list(c) for c in (utworz, wylacz, wlacz, uruchom, usun)]
    with pytest.raises(BladHarmonogramu):
        h.usun("harmonogram:\\Zadanie")
