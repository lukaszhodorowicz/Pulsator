"""Testy języka panelu: zgodność pl.json i en.json, kolejność wyboru języka i jego zapis."""

import json
import plistlib
import re
from dataclasses import replace
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator import cli
from pulsator.baza import Baza
from pulsator.grupy import zapisz_wykryty
from pulsator.harmonogram.pora import Pora as PoraHarmonogramu
from pulsator.instalacja import kontekst_systemu
from pulsator.instalacja.linux import tresc_jednostki
from pulsator.instalacja.macos import tresc_plist
from pulsator.instalacja.windows import tresc_zadania
from pulsator.model import Automat
from pulsator.napisy import KATALOG, napisy, slownik_grup
from pulsator.napisy.jezyk import (
    BladJezyka,
    biezacy_jezyk,
    jezyk_instalacji,
    jezyk_systemu,
    sciezka_jezyka,
    zapisany_jezyk,
    zapisz_jezyk,
)
from pulsator.panel import strona_z_napisami, utworz_aplikacje
from pulsator.panel.bramka import strona_logowania
from pulsator.pora import kiedy_do_panelu, rozbierz_pore
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.test_instalacja import PROGRAM, _kontekst

POLE = re.compile(r"\{(\w+)\}")
POLSKIE = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]")


def _plik(nazwa: str) -> dict[str, object]:
    return json.loads((KATALOG / nazwa).read_text(encoding="utf-8"))


def ustaw_system(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, lang: str) -> Path:
    """Środowisko bez PULSATOR_LANG, z podanym LANG i pustym katalogiem danych w tmp_path."""
    monkeypatch.delenv("PULSATOR_LANG", raising=False)
    for nazwa in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(nazwa, raising=False)
    monkeypatch.setenv("LANG", lang)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    return tmp_path / "xdg" / "pulsator"


def test_pl_i_en_maja_te_same_klucze_i_pola() -> None:
    """Każdy klucz pl.json ma odpowiednik w en.json z tymi samymi polami {…} i odwrotnie."""
    pl, en = _plik("pl.json"), _plik("en.json")
    assert set(pl) == set(en)
    for klucz, tekst in pl.items():
        assert set(POLE.findall(str(tekst))) == set(POLE.findall(str(en[klucz]))), klucz


def test_en_bez_polskich_znakow() -> None:
    en = _plik("en.json")
    assert [k for k, v in en.items() if POLSKIE.search(str(v))] == []


def test_en_mowi_job_i_uzywa_angielskich_cudzyslowow() -> None:
    """Napisy en.json mówią »job«, nie »automation«, i nie mają polskich cudzysłowów » «."""
    en = _plik("en.json")
    zle = re.compile(r"automation|[»«]", re.IGNORECASE)
    assert [k for k, v in en.items() if zle.search(str(v))] == []


def test_slowniki_grup_maja_te_same_klucze_glowne() -> None:
    pl, en = _plik("grupy-pl.json"), _plik("grupy-en.json")
    assert set(pl) == set(en) == {"domyslna", "grupy"}
    assert slownik_grup("en")[0] == "Other"
    assert slownik_grup("pl")[0] == "Inne"


def test_pulsator_lang_wygrywa_z_zapisanym_jezykiem(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dane = ustaw_system(monkeypatch, tmp_path, "en_US.UTF-8")
    zapisz_jezyk("en", dane)
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    assert biezacy_jezyk() == "pl"
    assert napisy()["kafel_padlo"] == "padło"
    monkeypatch.setenv("PULSATOR_LANG", "en")
    zapisz_jezyk("pl", dane)
    assert biezacy_jezyk() == "en"


def test_zapisany_jezyk_wygrywa_z_jezykiem_systemu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dane = ustaw_system(monkeypatch, tmp_path, "pl_PL.UTF-8")
    assert biezacy_jezyk() == "pl"
    zapisz_jezyk("en", dane)
    assert sciezka_jezyka(dane).read_text(encoding="utf-8").strip() == "en"
    assert biezacy_jezyk() == "en"
    assert napisy()["kafel_padlo"] == "Failed"


@pytest.mark.parametrize(
    ("srodowisko", "jezyk"),
    [
        ({"LANG": "pl_PL.UTF-8"}, "pl"),
        ({"LANG": "en_US.UTF-8"}, "en"),
        ({"LANG": "de_DE.UTF-8"}, "en"),
        ({"LANG": "C.UTF-8"}, "en"),
        ({"LC_MESSAGES": "pl_PL", "LANG": "en_US"}, "pl"),
        ({"LC_ALL": "en_GB", "LC_MESSAGES": "pl_PL", "LANG": "pl_PL"}, "en"),
        ({}, "en"),
    ],
)
def test_jezyk_systemu_z_lc_all_lc_messages_lang(srodowisko: dict[str, str], jezyk: str) -> None:
    assert jezyk_systemu(srodowisko, system="Linux") == jezyk


def test_jezyk_systemu_na_windowsie_z_locale() -> None:
    assert jezyk_systemu({}, "Windows", lambda: "Polish_Poland") == "pl"
    assert jezyk_systemu({}, "Windows", lambda: "English_United States") == "en"
    assert jezyk_systemu({}, "Windows", lambda: None) == "en"


def test_nieznany_jezyk_nie_jest_zapisywany(tmp_path: Path) -> None:
    with pytest.raises(BladJezyka):
        zapisz_jezyk("de", tmp_path)
    assert zapisany_jezyk(tmp_path) is None


def test_instalacja_bez_flagi_zapisuje_system_a_powtorna_zostawia(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dane = ustaw_system(monkeypatch, tmp_path, "pl_PL.UTF-8")
    assert jezyk_instalacji(None, dane) == "pl"
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    assert jezyk_instalacji(None, dane) == "pl"
    assert jezyk_instalacji("en", dane) == "en"
    assert zapisany_jezyk(dane) == "en"


def test_usluga_nie_bierze_jezyka_ze_srodowiska(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """S8: proces z flagą usługi pomija PULSATOR_LANG i bierze język zapisany w katalogu danych."""
    ustaw_system(monkeypatch, tmp_path, "pl_PL.UTF-8")
    zapisz_jezyk("en")
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    jezyki: list[str] = []
    monkeypatch.setattr(cli, "uruchom_zbieracz", lambda: jezyki.append(biezacy_jezyk()) or 0)
    assert cli.main(["--jezyk-z-danych", "zbieraj"]) == 0
    assert jezyki == ["en"]
    assert "PULSATOR_LANG" not in kontekst_systemu().srodowisko


@pytest.mark.parametrize("system", ["Linux", "Darwin", "Windows"])
@pytest.mark.parametrize("tylko_zbieracz", [False, True])
def test_usluga_kazdego_systemu_startuje_z_flaga_jezyka(
    tmp_path: Path, system: str, tylko_zbieracz: bool
) -> None:
    """S8: jednostka systemd, plist i zadanie Harmonogramu wołają Pulsatora z flagą usługi,
    więc PULSATOR_LANG z ustawień systemu (np. zmiennych Windows) nie wygrywa z zapisanym."""
    kontekst = _kontekst(tmp_path, system, tylko_zbieracz=tylko_zbieracz)
    polecenie = ["zbieraj"] if tylko_zbieracz else ["panel", "--host", "0.0.0.0"]
    if system == "Linux":
        tresc = tresc_jednostki(kontekst)
        assert " ".join(f'"{s}"' for s in [*PROGRAM, "--jezyk-z-danych", *polecenie]) in tresc
    elif system == "Darwin":
        argumenty = plistlib.loads(tresc_plist(kontekst))["ProgramArguments"]
        assert argumenty[: 4 + len(polecenie)] == [*PROGRAM, "--jezyk-z-danych", *polecenie]
    else:
        assert "-m pulsator --jezyk-z-danych " + " ".join(polecenie) in tresc_zadania(kontekst)
    assert "PULSATOR_LANG" not in json.dumps(kontekst.srodowisko)


def test_strona_i_logowanie_maja_lang_zgodny_z_jezykiem(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ustaw_system(monkeypatch, tmp_path, "en_US.UTF-8")
    strona = strona_z_napisami()
    assert '<html lang="en">' in strona and "Last 24 hours" in strona
    logowanie = bytes(strona_logowania().body).decode("utf-8")
    assert '<html lang="en">' in logowanie and "Sign in" in logowanie
    monkeypatch.setenv("LANG", "pl_PL.UTF-8")
    assert '<html lang="pl">' in strona_z_napisami()
    assert "Zaloguj" in bytes(strona_logowania().body).decode("utf-8")


def test_api_jezyk_zapisuje_jezyk_za_logowaniem(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    dane = ustaw_system(monkeypatch, tmp_path, "pl_PL.UTF-8")
    aplikacja = utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep())
    bez_logowania = TestClient(aplikacja)
    assert bez_logowania.post("/api/jezyk", json={"jezyk": "en"}).status_code == 401
    assert zapisany_jezyk(dane) is None
    klient = zaloguj(TestClient(aplikacja))
    assert klient.get("/api/napisy").json()["kafel_padlo"] == "padło"
    odp = klient.post("/api/jezyk", json={"jezyk": "en"})
    assert odp.status_code == 200 and odp.json() == {"jezyk": "en"}
    assert zapisany_jezyk(dane) == "en"
    assert klient.get("/api/napisy").json()["kafel_padlo"] == "Failed"
    assert '<html lang="en">' in klient.get("/").text
    zly = klient.post("/api/jezyk", json={"jezyk": "de"})
    assert zly.status_code == 400 and zly.json()["blad"] == napisy()["jezyk_nieznany"]


def test_grupa_z_wykrycia_zostaje_w_jezyku_wykrycia(
    monkeypatch: pytest.MonkeyPatch, baza: Baza
) -> None:
    """Grupa dobrana przy wykryciu trafia do bazy i nie zmienia się po zmianie języka."""
    monkeypatch.setenv("PULSATOR_LANG", "en")
    kopia = Automat(id="cron:1", maszyna="m", zrodlo="cron", nazwa="restic", polecenie="restic")
    poczta = Automat(id="cron:2", maszyna="m", zrodlo="cron", nazwa="raport", polecenie="x")
    assert zapisz_wykryty(baza, kopia).grupa == "Backups"
    assert zapisz_wykryty(baza, poczta).grupa == "Other"
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    assert zapisz_wykryty(baza, kopia).grupa == "Backups"
    assert {a.id: a.grupa for a in baza.automaty()} == {"cron:1": "Backups", "cron:2": "Other"}


def test_pora_automatu_pulsatora_w_bazie_po_polsku_a_w_panelu_w_biezacym_jezyku(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opis pory nowego automatu w bazie jest po polsku (harmonogram go czyta), panel tłumaczy."""
    monkeypatch.setenv("PULSATOR_LANG", "en")
    pora = rozbierz_pore({"tryb": "dni", "dni": ["pn", "sr"], "godzina": "08:30"})
    assert pora.slowami == "w poniedziałki, w środy 08:30"
    assert PoraHarmonogramu.z_opisu(pora.slowami).na_cron() == "30 8 * * 1,3"
    automat = Automat(
        id="pulsator:abc",
        maszyna="m",
        zrodlo="pulsator",
        nazwa="n",
        polecenie="pulsator uruchom pulsator:abc",
        harmonogram_slowami=pora.slowami,
    )
    assert kiedy_do_panelu(automat) == "on Mondays, on Wednesdays at 08:30"
    monkeypatch.setenv("PULSATOR_LANG", "pl")
    assert kiedy_do_panelu(automat) == "w poniedziałki, w środy 08:30"
    cudzy = Automat(id="c", maszyna="m", zrodlo="cron", nazwa="n", polecenie="x")
    assert kiedy_do_panelu(replace(cudzy, harmonogram_slowami="co 5 min")) == "co 5 min"
