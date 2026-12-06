"""Testy harmonogramu cron (Linux i Mac bez launchd): zapis, kopia, wstrzymanie i uruchomienie."""

from datetime import UTC
from pathlib import Path

import pytest

from pulsator.harmonogram import (
    BladHarmonogramu,
    Harmonogram,
    HarmonogramCron,
    Pora,
    domyslny_harmonogram,
)
from pulsator.harmonogram.cron import URUCHOM_W_TLE
from pulsator.model import Automat
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from tests.conftest import TERAZ

CUDZY_CRONTAB = (
    "SHELL=/bin/bash\n"
    "# mój własny wpis\n"
    "*/10 * * * * /home/jan/kopia.sh\n"
    "0 9 * * * pulsator uruchom cron:stary -- ~/faktury.sh\n"
)


def _automat(id_: str = "raport", kiedy: str = "codziennie o 07:00", **pola: object) -> Automat:
    return Automat(
        id=id_,
        maszyna="komputer",
        zrodlo="pulsator",
        nazwa="Raport",
        polecenie=f"pulsator uruchom {id_}",
        harmonogram_slowami=kiedy,
        **pola,  # type: ignore[arg-type]
    )


def _system(crontab: str = CUDZY_CRONTAB) -> UdawanePolecenia:
    return UdawanePolecenia(
        {
            ("crontab", "-l"): WynikPolecenia(0, crontab, ""),
            ("crontab", "-"): WynikPolecenia(0, "", ""),
            ("sh", "-c", URUCHOM_W_TLE, "pulsator", "raport"): WynikPolecenia(0, "", ""),
        }
    )


@pytest.mark.parametrize(
    ("kiedy", "oczekiwany_wiersz"),
    [
        ("codziennie o 07:30", "30 7 * * * pulsator uruchom raport # pulsator:raport"),
        ("co 15 min", "*/15 * * * * pulsator uruchom raport # pulsator:raport"),
        ("co 2 godz.", "0 */2 * * * pulsator uruchom raport # pulsator:raport"),
        (
            "w dni: pn, śr, pt o 08:15",
            "15 8 * * 1,3,5 pulsator uruchom raport # pulsator:raport",
        ),
    ],
)
def test_cron_zapisuje_trzy_tryby_pory_i_zostawia_cudze_wpisy(
    tmp_path: Path, kiedy: str, oczekiwany_wiersz: str
) -> None:
    """S26, S27, S17: wpis crona ma `pulsator uruchom <id>`, komentarz i nie rusza cudzych."""
    polecenia = _system()
    h: Harmonogram = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)

    h.zapisz(_automat(kiedy=kiedy))

    assert polecenia.wywolania == [["crontab", "-l"], ["crontab", "-"]]
    zapisany = polecenia.wejscia[1]
    assert zapisany is not None
    assert zapisany.startswith(CUDZY_CRONTAB)
    assert zapisany.splitlines()[-1] == oczekiwany_wiersz
    assert zapisany.endswith("\n")

    kopie = sorted(tmp_path.glob("crontab-*.bak"))
    assert len(kopie) == 1
    assert kopie[0].read_text(encoding="utf-8") == CUDZY_CRONTAB


def test_cron_zapisuje_do_pustego_crontaba(tmp_path: Path) -> None:
    """S27: gdy użytkownik nie ma jeszcze crontaba (`no crontab`), zakłada pierwszy wpis."""
    polecenia = UdawanePolecenia(
        {
            ("crontab", "-l"): WynikPolecenia(1, "", "no crontab for jan\n"),
            ("crontab", "-"): WynikPolecenia(0, "", ""),
        }
    )
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)

    h.zapisz(_automat(kiedy="co 30 min"))

    assert polecenia.wejscia[1] == "*/30 * * * * pulsator uruchom raport # pulsator:raport\n"


def test_cron_aktualizuje_istniejacy_wpis_bez_ruszania_podobnego_id(tmp_path: Path) -> None:
    """Zmiana wpisu podmienia tylko dokładnie pasujący `# pulsator:<id>` i nie duplikuje go."""
    stary = (
        CUDZY_CRONTAB
        + "0 7 * * * pulsator uruchom raport # pulsator:raport\n"
        + "0 8 * * * pulsator uruchom raport-2 # pulsator:raport-2\n"
    )
    polecenia = _system(stary)
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)

    h.zapisz(_automat(id_="raport"), Pora.codziennie(9, 45))

    zapisany = polecenia.wejscia[1]
    assert zapisany is not None
    wiersze = zapisany.splitlines()
    assert "45 9 * * * pulsator uruchom raport # pulsator:raport" in wiersze
    assert "0 7 * * * pulsator uruchom raport # pulsator:raport" not in wiersze
    assert "0 8 * * * pulsator uruchom raport-2 # pulsator:raport-2" in wiersze
    assert wiersze[:4] == CUDZY_CRONTAB.splitlines()


def test_cron_wstrzymaj_i_wznow_zatrzymuje_i_przywraca_wpis(tmp_path: Path) -> None:
    """S31: wstrzymany wpis jest zakomentowany i nie rusza, a wznowienie go przywraca."""
    aktywny = CUDZY_CRONTAB + "0 7 * * * pulsator uruchom raport # pulsator:raport\n"
    polecenia = _system(aktywny)
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)

    h.wstrzymaj("raport")
    po_wstrzymaniu = polecenia.wejscia[1]
    assert po_wstrzymaniu is not None
    wiersze_wstrzymane = po_wstrzymaniu.splitlines()
    assert wiersze_wstrzymane[:4] == CUDZY_CRONTAB.splitlines()
    assert wiersze_wstrzymane[4].startswith("#")
    assert "# pulsator:raport" in wiersze_wstrzymane[4]

    # Wznowienie na crontabie po wstrzymaniu przywraca dokładnie aktywny wiersz.
    polecenia_wznow = _system(po_wstrzymaniu)
    h2 = HarmonogramCron(polecenia_wznow, StalyZegar(TERAZ), katalog_kopii=tmp_path)
    h2.wznow("raport")
    assert polecenia_wznow.wejscia[1] == aktywny


def test_cron_usun_usuwa_tylko_wpis_pulsatora(tmp_path: Path) -> None:
    stary = (
        CUDZY_CRONTAB
        + "0 7 * * * pulsator uruchom raport # pulsator:raport\n"
        + "0 8 * * * pulsator uruchom inny # pulsator:inny\n"
    )
    polecenia = _system(stary)
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)

    h.usun("raport")

    assert polecenia.wejscia[1] == (
        CUDZY_CRONTAB + "0 8 * * * pulsator uruchom inny # pulsator:inny\n"
    )


def test_cron_nie_zmienia_crontaba_dla_nieistniejacego_lub_cudzego_wpisu(tmp_path: Path) -> None:
    """S17: brak pasującego `# pulsator:<id>` nie wywołuje `crontab -` ani nie tworzy kopii."""
    z_nakladka = CUDZY_CRONTAB + "0 9 * * * pulsator uruchom stary -- ~/faktury.sh\n"
    polecenia = _system(z_nakladka)
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)

    h.usun("stary")
    assert polecenia.wywolania == [["crontab", "-l"]]
    assert list(tmp_path.glob("*.bak")) == []

    with pytest.raises(BladHarmonogramu):
        h.usun("cron:stary")
    with pytest.raises(BladHarmonogramu):
        h.wstrzymaj("nieznany")
    assert ["crontab", "-"] not in polecenia.wywolania

    cudzy = Automat(
        id="obcy",
        maszyna="m",
        zrodlo="cron",
        nazwa="Obcy",
        polecenie="/bin/true",
        harmonogram_slowami="codziennie o 07:00",
    )
    with pytest.raises(BladHarmonogramu):
        h.zapisz(cudzy)
    assert ["crontab", "-"] not in polecenia.wywolania


def test_cron_uruchom_teraz_wola_pulsator_uruchom(tmp_path: Path) -> None:
    """S30: `uruchom_teraz` wywołuje `pulsator uruchom <id>` natychmiast, w tle."""
    polecenia = _system()
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)

    h.uruchom_teraz("raport")

    assert polecenia.wywolania == [["sh", "-c", URUCHOM_W_TLE, "pulsator", "raport"]]


def test_cron_wpis_jest_czytelny_dla_zrodla_cron(tmp_path: Path) -> None:
    """Wpis zapisany przez HarmonogramCron jest poprawnie czytany przez ZrodloCron."""
    polecenia = _system("")
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)
    h.zapisz(_automat(kiedy="w dni: pn, wt, śr, cz, pt o 07:00"))
    zapisany = polecenia.wejscia[1]
    assert zapisany is not None

    odczyt = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, zapisany, "")})
    zrodlo = ZrodloCron(odczyt, StalyZegar(TERAZ), strefa=UTC, maszyna="m", uzytkownik="u")
    automaty = zrodlo.automaty()
    assert len(automaty) == 1
    assert automaty[0].id == "raport"
    assert automaty[0].sledzony is True
    assert automaty[0].harmonogram_slowami == "w dni robocze 07:00"


def test_domyslny_harmonogram_wybiera_cron_na_linuksie_i_macu_bez_launchd(tmp_path: Path) -> None:
    polecenia = UdawanePolecenia({("launchctl", "print", "gui/501"): WynikPolecenia(127, "", "")})
    h_linux = domyslny_harmonogram(
        polecenia=polecenia,
        zegar=StalyZegar(TERAZ),
        system="Linux",
        katalog_kopii=tmp_path,
    )
    assert isinstance(h_linux, HarmonogramCron)

    h_mac_bez = domyslny_harmonogram(
        polecenia=polecenia,
        zegar=StalyZegar(TERAZ),
        system="Darwin",
        uid=501,
        katalog_kopii=tmp_path,
    )
    assert isinstance(h_mac_bez, HarmonogramCron)


def test_cron_obsluguje_realne_id_z_prefiksem_pulsator(tmp_path: Path) -> None:
    """S26, S27, S30, S31: ID `pulsator:<slug>` trafia w całości do `pulsator uruchom`,
    a komentarz crona nie dubluje prefiksu `# pulsator:`."""
    pelne_id = "pulsator:a1b2c3d4e5f6"
    oczekiwany = f"0 7 * * * pulsator uruchom {pelne_id} # pulsator:a1b2c3d4e5f6"
    polecenia = UdawanePolecenia(
        {
            ("crontab", "-l"): WynikPolecenia(0, CUDZY_CRONTAB, ""),
            ("crontab", "-"): WynikPolecenia(0, "", ""),
            ("sh", "-c", URUCHOM_W_TLE, "pulsator", pelne_id): WynikPolecenia(0, "", ""),
        }
    )
    h = HarmonogramCron(polecenia, StalyZegar(TERAZ), katalog_kopii=tmp_path)
    h.zapisz(_automat(id_=pelne_id, kiedy="codziennie 07:00"))
    zapisany = polecenia.wejscia[1]
    assert zapisany is not None
    assert zapisany.splitlines()[-1] == oczekiwany

    odczyt = UdawanePolecenia({("crontab", "-l"): WynikPolecenia(0, zapisany, "")})
    zrodlo = ZrodloCron(odczyt, StalyZegar(TERAZ), strefa=UTC, maszyna="m", uzytkownik="u")
    wpis_pulsatora = next(a for a in zrodlo.automaty() if a.id == pelne_id)
    assert wpis_pulsatora.sledzony is True

    polecenia_wstrzymaj = UdawanePolecenia(
        {
            ("crontab", "-l"): WynikPolecenia(0, zapisany, ""),
            ("crontab", "-"): WynikPolecenia(0, "", ""),
        }
    )
    HarmonogramCron(polecenia_wstrzymaj, StalyZegar(TERAZ), katalog_kopii=tmp_path).wstrzymaj(
        pelne_id
    )
    po_wstrzymaniu = polecenia_wstrzymaj.wejscia[1]
    assert po_wstrzymaniu is not None
    assert po_wstrzymaniu.splitlines()[-1] == f"# pulsator-wstrzymany: {oczekiwany}"

    polecenia_wznow = UdawanePolecenia(
        {
            ("crontab", "-l"): WynikPolecenia(0, po_wstrzymaniu, ""),
            ("crontab", "-"): WynikPolecenia(0, "", ""),
        }
    )
    HarmonogramCron(polecenia_wznow, StalyZegar(TERAZ), katalog_kopii=tmp_path).wznow(pelne_id)
    assert polecenia_wznow.wejscia[1] == zapisany

    polecenia_usun = UdawanePolecenia(
        {
            ("crontab", "-l"): WynikPolecenia(0, zapisany, ""),
            ("crontab", "-"): WynikPolecenia(0, "", ""),
            ("sh", "-c", URUCHOM_W_TLE, "pulsator", pelne_id): WynikPolecenia(0, "", ""),
        }
    )
    h_koniec = HarmonogramCron(polecenia_usun, StalyZegar(TERAZ), katalog_kopii=tmp_path)
    h_koniec.uruchom_teraz(pelne_id)
    h_koniec.usun(pelne_id)
    assert polecenia_usun.wywolania[0] == ["sh", "-c", URUCHOM_W_TLE, "pulsator", pelne_id]
    assert polecenia_usun.wejscia[-1] == CUDZY_CRONTAB
