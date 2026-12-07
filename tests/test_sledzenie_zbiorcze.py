"""Testy »Śledź wszystkie nieśledzone«: jeden przebieg po crontabie, podgląd i API (S45)."""

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.sledzenie import KATALOG_KOPII, BladSledzenia
from pulsator.sledzenie_zbiorcze import podglad_sledzenia, sledz_wszystkie
from pulsator.sterowanie.cron import DOPISEK
from pulsator.system import WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import rozbierz_wiersz_crona
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.test_sledzenie import PROGRAM, UdawanyCrontab

ZWYKLE = (
    "*/15 * * * * ~/bin/pobierz.sh -q >> ~/pobierz.log 2>&1",
    "  15   3 * * *   cd ~/kopie && kopia.py --pelna  # Nocna kopia",
    "@daily /home/u/dzienny.sh > /tmp/d.log 2>&1",
)
PRZEPIETY = f"0 9 1 * * {PROGRAM} uruchom cron:faktury"
WSTRZYMANY = "30 6 * * * /bin/raport.sh  # Raport"
CRONTAB = (
    "SHELL=/bin/bash\n"
    + "\n".join(ZWYKLE)
    + f"\n{PRZEPIETY}\n#{WSTRZYMANY}{DOPISEK}\n# zwykly komentarz\n"
)


def ident(wiersz: str) -> str:
    rozbity = rozbierz_wiersz_crona(wiersz)
    assert rozbity is not None
    return rozbity.id


def wstaw(baza: Baza, wiersz: str, nazwa: str, **pola: bool) -> str:
    """Zapisuje w bazie automat crona o id liczonym z wiersza, tak jak robi to zbieracz."""
    rozbity = rozbierz_wiersz_crona(wiersz)
    assert rozbity is not None
    baza.zapisz_automat(
        Automat(id=rozbity.id, maszyna="m", zrodlo="cron", nazwa=nazwa, polecenie=rozbity.polecenie)
    )
    if pola.get("wstrzymany"):
        baza.ustaw_wstrzymany(rozbity.id, True)
    if pola.get("schowany"):
        baza.ustaw_schowany(rozbity.id, True)
    if pola.get("sledzony"):
        with baza.polaczenie:
            baza.polaczenie.execute("UPDATE automat SET sledzony = 1 WHERE id = ?", (rozbity.id,))
    return rozbity.id


def przygotuj(
    baza: Baza, crontab: str = CRONTAB, kod_zapisu: int = 0
) -> tuple[UdawanyCrontab, list[str], str]:
    """Baza z 3 zwykłymi, 1 przepiętym i 1 wstrzymanym; zwraca id zwykłych i wstrzymanego."""
    polecenia = UdawanyCrontab(crontab, baza.sciezka.parent / KATALOG_KOPII, kod_zapisu=kod_zapisu)
    zwykle = [wstaw(baza, w, f"Zwykły {i}") for i, w in enumerate(ZWYKLE, 1)]
    wstaw(baza, PRZEPIETY, "Faktury", sledzony=True)
    wstrzymany = wstaw(baza, WSTRZYMANY, "Raport", wstrzymany=True)
    return polecenia, zwykle, wstrzymany


def klient_panelu(baza: Baza, polecenia: UdawanyCrontab) -> TestClient:
    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        zrodla=lambda: {},
        polecenia=polecenia,
        dostep=nowy_dostep(),
        program=PROGRAM,
    )
    return zaloguj(TestClient(aplikacja))


def zapisy(polecenia: UdawanyCrontab) -> int:
    return polecenia.wywolania.count(["crontab", "-"])


def sledzone(baza: Baza) -> set[str]:
    return {a.id for a in baza.automaty() if a.sledzony}


def oryginaly(baza: Baza) -> dict[str, str]:
    wiersze = baza.polaczenie.execute("SELECT automat_id, oryginalny_wiersz FROM sledzenie_cron")
    return {str(w["automat_id"]): str(w["oryginalny_wiersz"]) for w in wiersze}


def test_S45_jeden_przebieg_daje_jedna_kopie_jeden_zapis_i_przepina_wszystkie(baza: Baza) -> None:
    """S45: 3 zwykłe, 1 przepięty i 1 wstrzymany: jedna kopia, jeden zapis, wstrzymany zostaje."""
    polecenia, zwykle, wstrzymany = przygotuj(baza)

    wynik = sledz_wszystkie(baza, polecenia, StalyZegar(TERAZ), [*zwykle, wstrzymany], PROGRAM)

    assert zapisy(polecenia) == 1
    kopie = sorted((baza.sciezka.parent / KATALOG_KOPII).glob("*"))
    assert len(kopie) == 1 and wynik.kopia == kopie[0]
    assert kopie[0].read_text(encoding="utf-8") == CRONTAB
    assert polecenia.kopie_przed_zapisem == [kopie]  # kopia powstała przed zapisem

    assert [p.id for p in wynik.sledzone] == [*zwykle, wstrzymany]
    assert wynik.pominiete == [] and wynik.bledy == []
    wiersze = polecenia.crontab.splitlines()
    assert wiersze[0] == "SHELL=/bin/bash" and wiersze[-1] == "# zwykly komentarz"
    assert wiersze[1] == f"*/15 * * * * {PROGRAM} uruchom {zwykle[0]}"
    assert wiersze[2] == f"  15   3 * * *   {PROGRAM} uruchom {zwykle[1]}  # Nocna kopia"
    assert wiersze[3] == f"@daily {PROGRAM} uruchom {zwykle[2]}"
    assert wiersze[4] == PRZEPIETY  # przepięty bez zmian
    # wstrzymany dostaje nakładkę i dalej jest wyłączonym wierszem z dopiskiem panelu
    assert wiersze[5] == f"#30 6 * * * {PROGRAM} uruchom {wstrzymany}  # Raport{DOPISEK}"

    assert sledzone(baza) == {*zwykle, wstrzymany, "cron:faktury"}
    assert oryginaly(baza) == {**dict(zip(zwykle, ZWYKLE, strict=True)), wstrzymany: WSTRZYMANY}
    po = baza.automat(wstrzymany)
    assert po is not None and po.wstrzymany and po.polecenie == "/bin/raport.sh"


def test_S45_wstrzymany_bez_wiersza_jest_pominiety_a_blad_jednego_nie_zatrzymuje_reszty(
    baza: Baza,
) -> None:
    """S45: wstrzymany bez wiersza w crontabie jest pominięty z powodem; reszta się przepina."""
    bez_wstrzymanego = CRONTAB.replace(f"#{WSTRZYMANY}{DOPISEK}\n", "")
    polecenia, zwykle, wstrzymany = przygotuj(baza, bez_wstrzymanego.replace(ZWYKLE[2] + "\n", ""))
    baza.zapisz_automat(
        Automat(id="systemd:x", maszyna="m", zrodlo="systemd", nazwa="Usługa", polecenie="x")
    )

    wynik = sledz_wszystkie(
        baza,
        polecenia,
        StalyZegar(TERAZ),
        [zwykle[0], "cron:nieznany", "systemd:x", zwykle[2], wstrzymany, zwykle[1]],
        PROGRAM,
    )

    assert zapisy(polecenia) == 1
    assert [p.id for p in wynik.sledzone] == [zwykle[0], zwykle[1]]
    assert [(p.id, p.nazwa, p.powod) for p in wynik.pominiete] == [
        (wstrzymany, "Raport", "sledz_wstrzymany_bez_wiersza")
    ]
    assert [(p.id, p.powod) for p in wynik.bledy] == [
        ("cron:nieznany", "nie_znaleziono_automatu"),
        ("systemd:x", "sledz_tylko_cron"),
        (zwykle[2], "brak_wpisu_w_crontabie"),
    ]
    assert sledzone(baza) == {zwykle[0], zwykle[1], "cron:faktury"}
    assert set(oryginaly(baza)) == {zwykle[0], zwykle[1]}


def test_S45_nieudany_zapis_crontaba_nie_zmienia_bazy(baza: Baza) -> None:
    """S45: gdy `crontab -` zwraca błąd, baza nie dostaje ani sledzony = 1, ani oryginałów."""
    polecenia, zwykle, wstrzymany = przygotuj(baza, kod_zapisu=1)

    with pytest.raises(BladSledzenia) as blad:
        sledz_wszystkie(baza, polecenia, StalyZegar(TERAZ), [*zwykle, wstrzymany], PROGRAM)

    assert blad.value.klucz == "blad_zapisu_crontaba"
    assert polecenia.crontab == CRONTAB
    assert sledzone(baza) == {"cron:faktury"}
    assert oryginaly(baza) == {}


class GubiacyWiersz(UdawanyCrontab):
    """Crontab, który przy zapisie zostawia wiersz drugiego automatu w starej postaci."""

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        if polecenie == ["crontab", "-"] and wejscie is not None:
            nowe = wejscie.splitlines()
            nowe[2] = ZWYKLE[1]
            wejscie = "\n".join(nowe) + "\n"
        return super().uruchom(polecenie, kodowanie, limit_s, wejscie)


def test_S45_odczyt_po_zapisie_decyduje_o_bazie(baza: Baza) -> None:
    """S45: baza dostaje sledzony = 1 tylko dla automatów, które potwierdził odczyt po zapisie."""
    polecenia, zwykle, _ = przygotuj(baza)

    gubiacy = GubiacyWiersz(CRONTAB, polecenia.katalog_kopii)

    wynik = sledz_wszystkie(baza, gubiacy, StalyZegar(TERAZ), zwykle, PROGRAM)

    assert [p.id for p in wynik.sledzone] == [zwykle[0], zwykle[2]]
    assert [(p.id, p.powod) for p in wynik.bledy] == [(zwykle[1], "nie_przepieto_wpisu")]
    assert sledzone(baza) == {zwykle[0], zwykle[2], "cron:faktury"}
    assert set(oryginaly(baza)) == {zwykle[0], zwykle[2]}


def test_S45_podglad_nie_liczy_schowanych_i_niczego_nie_zapisuje(baza: Baza) -> None:
    """S45: podgląd pokazuje nieśledzone widoczne automaty crona; schowany się nie liczy."""
    schowany_wiersz = "5 5 * * * /bin/schowany.sh"
    polecenia, zwykle, wstrzymany = przygotuj(baza, CRONTAB + schowany_wiersz + "\n")
    schowany = wstaw(baza, schowany_wiersz, "Schowany", schowany=True)
    zgubiony = wstaw(baza, "1 1 * * * /bin/zgubiony.sh", "Zgubiony", wstrzymany=True)

    podglad = podglad_sledzenia(baza, polecenia)

    assert {p.id for p in podglad.do_przepiecia} == {*zwykle, wstrzymany}
    assert schowany not in {p.id for p in [*podglad.do_przepiecia, *podglad.pominiete]}
    assert [(p.id, p.powod) for p in podglad.pominiete] == [
        (zgubiony, "sledz_wstrzymany_bez_wiersza")
    ]
    assert podglad.katalog_kopii == baza.sciezka.parent / KATALOG_KOPII
    assert zapisy(polecenia) == 0 and not podglad.katalog_kopii.exists()

    klient = klient_panelu(baza, polecenia)
    stan = klient.get("/api/stan").json()
    niesledzone = [a for a in stan["automaty"] if a["zrodlo"] == "cron" and not a["sledzony"]]
    assert {a["id"] for a in niesledzone} == {*zwykle, wstrzymany, zgubiony}


def test_S45_api_podglad_i_zmiana_zwracaja_nazwy_powody_i_kopie(baza: Baza) -> None:
    """S45: GET daje listę do okna, POST przepina dokładnie podane id i zwraca wynik słowami."""
    polecenia, zwykle, wstrzymany = przygotuj(baza)
    zgubiony = wstaw(baza, "1 1 * * * /bin/zgubiony.sh", "Zgubiony", wstrzymany=True)
    klient = klient_panelu(baza, polecenia)
    n = napisy()

    podglad = klient.get("/api/sledzenie/wszystkie")
    assert podglad.status_code == 200
    dane = podglad.json()
    assert sorted(p["nazwa"] for p in dane["do_przepiecia"]) == [
        "Raport", "Zwykły 1", "Zwykły 2", "Zwykły 3",
    ]  # fmt: skip
    assert dane["pominiete"] == [
        {"id": zgubiony, "nazwa": "Zgubiony", "powod": n["sledz_wstrzymany_bez_wiersza"]}
    ]
    assert dane["katalog_kopii"] == str(baza.sciezka.parent / KATALOG_KOPII)
    assert zapisy(polecenia) == 0  # zasada 6: sam podgląd niczego nie zmienia

    for zle in ({}, {"id": []}, {"id": "cron:x"}, {"id": [1]}, []):
        assert klient.post("/api/sledzenie/wszystkie", json=zle).status_code == 400
    assert zapisy(polecenia) == 0

    odp = klient.post("/api/sledzenie/wszystkie", json={"id": [zwykle[0], zwykle[2], zgubiony]})
    assert odp.status_code == 200
    wynik = odp.json()
    assert wynik["sledzone"] == [
        {"id": zwykle[0], "nazwa": "Zwykły 1"},
        {"id": zwykle[2], "nazwa": "Zwykły 3"},
    ]
    assert wynik["pominiete"] == dane["pominiete"] and wynik["bledy"] == []
    assert Path(wynik["kopia"]).read_text(encoding="utf-8") == CRONTAB
    assert zapisy(polecenia) == 1
    assert ZWYKLE[1] in polecenia.crontab  # automat spoza listy zostaje bez zmian
    assert sledzone(baza) == {zwykle[0], zwykle[2], "cron:faktury"}


def test_S45_api_blad_zapisu_daje_500_i_nie_zmienia_bazy(baza: Baza) -> None:
    """S45: nieudany zapis crontaba wraca jako błąd słowami z pl.json, baza bez zmian."""
    polecenia, zwykle, _ = przygotuj(baza, kod_zapisu=1)
    klient = klient_panelu(baza, polecenia)

    odp = klient.post("/api/sledzenie/wszystkie", json={"id": zwykle})

    assert odp.status_code == 500
    assert odp.json() == {"blad": napisy()["blad_zapisu_crontaba"]}
    assert sledzone(baza) == {"cron:faktury"}
