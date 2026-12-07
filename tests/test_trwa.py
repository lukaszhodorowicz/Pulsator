"""Testy GET /api/trwa: nakładka w toku, systemd, launchd, Harmonogram, cron bez śledzenia (S36)."""

import time
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.nakladka import KLUCZ_LIMITU
from pulsator.panel import utworz_aplikacje
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar
from pulsator.zrodla.trwajace import LAUNCHCTL, POLA_TRWANIA, SYSTEMCTL
from tests.conftest import TERAZ, nowy_dostep, zaloguj
from tests.test_wydajnosc import wypelnij_duza_baze

START = TERAZ - timedelta(seconds=12)


@pytest.fixture(autouse=True)
def dlugi_budzet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Odczyt udawanego systemu ma zdążyć także na zajętej maszynie testów."""
    monkeypatch.setattr("pulsator.trwa.BUDZET_S", 5.0)


def klient(baza: Baza, polecenia: UdawanePolecenia | None = None) -> TestClient:
    aplikacja = utworz_aplikacje(
        baza=baza,
        zegar=StalyZegar(TERAZ),
        dostep=nowy_dostep(),
        polecenia=polecenia or UdawanePolecenia(),
    )
    return zaloguj(TestClient(aplikacja))


def automat(baza: Baza, ident: str, zrodlo: str = "cron", **pola: object) -> Automat:
    a = Automat(id=ident, maszyna="m", zrodlo=zrodlo, nazwa=ident, polecenie="x", **pola)  # type: ignore[arg-type]
    baza.zapisz_automat(a)
    return a


def w_toku(baza: Baza, ident: str, start: object = START) -> int:
    numer = baza.zacznij_przebieg(Przebieg(ident, start, "ruszyl"), TERAZ - timedelta(hours=1))  # type: ignore[arg-type]
    assert numer is not None
    return numer


def trwa(k: TestClient) -> list[dict[str, object]]:
    odp = k.get("/api/trwa")
    assert odp.status_code == 200
    assert odp.json()["teraz"] == TERAZ.isoformat()
    return odp.json()["trwa"]


def show(*bloki: str) -> WynikPolecenia:
    return WynikPolecenia(0, "\n\n".join(bloki) + "\n", "")


def blok(jednostka: str, typ: str, stan: str, podstan: str, od: object = START) -> str:
    znacznik = f"@{int(od.timestamp())}" if od else ""  # type: ignore[attr-defined]
    return (
        f"Type={typ}\nId={jednostka}\nActiveState={stan}\nSubState={podstan}\n"
        f"InactiveExitTimestamp={znacznik}"
    )


def test_S36_nakladka_w_toku_jest_na_liscie_i_znika_po_koncu(baza: Baza) -> None:
    """S36: przebieg nakładki bez końca daje pozycję z id, nazwą, startem i znakiem agenta."""
    automat(baza, "cron:kopia", sledzony=True)
    automat(baza, "pulsator:raport", zrodlo="pulsator", skill="statystyki")
    numer = w_toku(baza, "cron:kopia")
    w_toku(baza, "pulsator:raport", TERAZ - timedelta(seconds=105))
    k = klient(baza)
    assert trwa(k) == [
        {
            "id": "pulsator:raport",
            "nazwa": "pulsator:raport",
            "od": (TERAZ - timedelta(seconds=105)).isoformat(),
            "agent": True,
        },
        {"id": "cron:kopia", "nazwa": "cron:kopia", "od": START.isoformat(), "agent": False},
    ]
    baza.zakoncz_przebieg(numer, Przebieg("cron:kopia", START, "udany", koniec=TERAZ, kod=0))
    assert [p["id"] for p in trwa(k)] == ["pulsator:raport"]


def test_S36_nakladka_starsza_niz_limit_juz_nie_trwa(baza: Baza) -> None:
    """S36: przebieg bez końca starszy niż limit czasu to padła nakładka, nie praca w toku."""
    automat(baza, "cron:kopia", sledzony=True)
    w_toku(baza, "cron:kopia", TERAZ - timedelta(minutes=11))
    k = klient(baza)
    assert [p["id"] for p in trwa(k)] == ["cron:kopia"]
    baza.ustaw(KLUCZ_LIMITU, "10")
    assert trwa(k) == []


def test_S37_cron_bez_sledzenia_nie_trwa(baza: Baza) -> None:
    """S37: start z dziennika crona (»ruszył«, bez nakładki) nie daje stanu »trwa«."""
    automat(baza, "cron:stary")
    baza.dodaj_przebieg(Przebieg("cron:stary", START, "ruszyl"))
    polecenia = UdawanePolecenia()
    assert trwa(klient(baza, polecenia)) == []
    assert polecenia.wywolania == []


def test_S36_schowany_automat_nie_trafia_na_liste(baza: Baza) -> None:
    automat(baza, "cron:kopia", sledzony=True, schowany=True)
    w_toku(baza, "cron:kopia")
    assert trwa(klient(baza)) == []


def test_S36_systemd_activating_oneshot_i_timer_w_stanie_running(baza: Baza) -> None:
    """S36: usługa oneshot w activating i usługa timera w active/running trwają; reszta nie."""
    automat(baza, "systemd:kopia.service", zrodlo="systemd")
    automat(baza, "systemd:raport.service", zrodlo="systemd")
    automat(baza, "systemd:spi.service", zrodlo="systemd")
    automat(baza, "systemd:serwer.service", zrodlo="systemd", rodzaj="ciagly")
    automat(baza, "systemd:pada.service", zrodlo="systemd", rodzaj="ciagly")
    automat(baza, "systemd:start.service", zrodlo="systemd", rodzaj="ciagly")
    jednostki = ["kopia", "pada", "raport", "serwer", "spi", "start"]
    polecenie = (*SYSTEMCTL, POLA_TRWANIA, *(f"{j}.service" for j in jednostki))
    wczesniej = TERAZ - timedelta(seconds=100)
    polecenia = UdawanePolecenia(
        {
            polecenie: show(
                blok("kopia.service", "oneshot", "activating", "start"),
                blok("pada.service", "simple", "activating", "auto-restart"),
                blok("raport.service", "simple", "active", "running", wczesniej),
                blok("serwer.service", "simple", "active", "running", wczesniej),
                blok("spi.service", "oneshot", "inactive", "dead", wczesniej),
                blok("start.service", "oneshot", "activating", "start", None),
            )
        }
    )
    lista = trwa(klient(baza, polecenia))
    assert [(p["id"], p["od"]) for p in lista] == [
        ("systemd:raport.service", wczesniej.isoformat()),
        ("systemd:kopia.service", START.isoformat()),
        ("systemd:start.service", TERAZ.isoformat()),
    ]
    assert polecenia.wywolania == [list(polecenie)]


def test_S36_agent_launchd_z_pid_przy_automacie_porowym(baza: Baza) -> None:
    """S36: agent launchd z porą i PID-em trwa od startu procesu; usługa ciągła z PID-em nie."""
    automat(baza, "launchd:pl.kopia", zrodlo="launchd")
    automat(baza, "launchd:pl.czeka", zrodlo="launchd")
    automat(baza, "launchd:pl.serwer", zrodlo="launchd", rodzaj="ciagly")
    lista_launchctl = "PID\tStatus\tLabel\n812\t0\tpl.kopia\n-\t0\tpl.czeka\n99\t0\tpl.serwer\n"
    polecenia = UdawanePolecenia(
        {
            tuple(LAUNCHCTL): WynikPolecenia(0, lista_launchctl, ""),
            ("ps", "-o", "etime=", "-p", "812"): WynikPolecenia(0, "   01:45\n", ""),
        }
    )
    assert trwa(klient(baza, polecenia)) == [
        {
            "id": "launchd:pl.kopia",
            "nazwa": "launchd:pl.kopia",
            "od": (TERAZ - timedelta(seconds=105)).isoformat(),
            "agent": False,
        }
    ]


def test_S36_zadanie_harmonogramu_windows_w_stanie_running(baza: Baza) -> None:
    """S36: zadanie Harmonogramu z wynikiem 0x41301 (pracuje) trwa od ostatniego uruchomienia."""
    from pulsator.zrodla.harmonogram_windows import SCHTASKS, ZrodloHarmonogramWindows
    from tests.test_zrodlo_windows import NAGLOWEK_EN, wiersz

    wydruk = "\r\n".join(
        [
            NAGLOWEK_EN,
            wiersz("\\Kopia", "N/A", "12/6/2026 10:59:48 AM", "267009", "jan", "k.exe"),
            wiersz("\\Raport", "N/A", "12/6/2026 10:00:00 AM", "0", "jan", "r.exe"),
        ]
    )
    polecenia = UdawanePolecenia({tuple(SCHTASKS): WynikPolecenia(0, wydruk, "")})
    zrodlo = ZrodloHarmonogramWindows(
        polecenia, "pc", uzytkownik="PC\\jan", strefa=TERAZ.tzinfo, system="Windows"
    )
    assert zrodlo.trwajace() == {"harmonogram:\\Kopia": START}


def test_S36_api_trwa_ponizej_50_ms_na_duzej_bazie(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """S36: GET /api/trwa na 60 automatach i 30 dniach historii liczy się poniżej 50 ms."""
    baza = Baza(tmp_path_factory.mktemp("trwa") / "pulsator.sqlite")
    wypelnij_duza_baze(baza)
    w_toku(baza, "cron:notatki")
    k = klient(baza)
    trwa(k)
    start = time.perf_counter()
    lista = trwa(k)
    czas_s = time.perf_counter() - start
    baza.zamknij()
    assert [p["id"] for p in lista] == ["cron:notatki"]
    assert czas_s < 0.05, f"GET /api/trwa trwał {czas_s:.3f} s (limit 0,05 s)"


def test_szczegoly_pokazuja_przebieg_nakladki_w_toku_jako_trwa(baza: Baza) -> None:
    """Lista przebiegów w szczegółach: przebieg w toku ma wynik »trwa«, start z dziennika nie."""
    automat(baza, "cron:kopia", sledzony=True)
    baza.dodaj_przebieg(Przebieg("cron:kopia", TERAZ - timedelta(minutes=30), "ruszyl"))
    w_toku(baza, "cron:kopia")
    przebiegi = klient(baza).get("/api/automat/cron:kopia").json()["przebiegi"]
    assert [p["wynik"] for p in przebiegi] == ["trwa", "ruszyl"]
