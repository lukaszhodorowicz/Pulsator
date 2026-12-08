"""Testy HTTP strony panelu: pliki statyczne, napisy z pl.json i zmiana grupy przez API."""

import re
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.napisy import napisy
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, nowy_dostep, zaloguj

STATYCZNE = Path(__file__).parent.parent / "pulsator" / "panel" / "statyczne"


@pytest.fixture
def klient(baza: Baza) -> TestClient:
    return zaloguj(
        TestClient(utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ), dostep=nowy_dostep()))
    )


def _automat(baza: Baza, ident: str, grupa: str = "Poczta") -> None:
    baza.zapisz_automat(
        Automat(
            id=ident,
            maszyna="m",
            zrodlo="cron",
            nazwa=f"Automat {ident}",
            polecenie="x",
            grupa=grupa,
        )
    )


def test_strona_ma_napisy_z_pliku_i_wczytuje_skrypt(klient: TestClient) -> None:
    """S8: strona bierze napisy z pl.json, nie zostawia kluczy i dołącza CSS i JS panelu."""
    odp = klient.get("/")
    assert odp.status_code == 200
    assert "{{" not in odp.text
    assert f"<title>{napisy()['tytul']}</title>" in odp.text
    assert napisy()["szukaj"] in odp.text
    assert "/statyczne/panel.js" in odp.text and "/statyczne/panel.css" in odp.text


def test_pliki_statyczne_sa_podawane(klient: TestClient) -> None:
    for plik in ["panel.js", "narzedzia.js", "panel.css"]:
        odp = klient.get(f"/statyczne/{plik}")
        assert odp.status_code == 200, plik
    css = klient.get("/statyczne/panel.css").text
    assert "<style" not in css and "</style>" not in css
    js = klient.get("/statyczne/panel.js").text
    assert "/api/stan" in js and "/api/napisy" in js


def test_api_napisy_zwraca_plik_napisow(klient: TestClient) -> None:
    assert klient.get("/api/napisy").json() == napisy()


def test_kazdy_klucz_uzyty_w_panelu_jest_w_pl_json() -> None:
    """S8: każdy napis panelu (N('…') w JS, {{…}} w HTML) ma klucz w pulsator/napisy/pl.json."""
    pliki = ["panel.js", "narzedzia.js", "trwa.js", "jezyk.js"]
    js = "".join((STATYCZNE / p).read_text(encoding="utf-8") for p in pliki)
    html = (STATYCZNE / "index.html").read_text(encoding="utf-8")
    klucze = set(re.findall(r"\bN\('(\w+)'\s*[,)]", js))
    for para in re.findall(r"\bN\([^()']*\? '(\w+)' : '(\w+)'", js):
        klucze |= set(para)
    klucze |= set(re.findall(r"{{(\w+)}}", html)) - {"jezyk"}  # {{jezyk}} to kod pl/en
    assert len(klucze) > 30
    assert klucze - napisy().keys() == set()


@pytest.mark.parametrize(
    ("przedrostek", "konce"),
    [
        ("dzien_krotki_", [str(i) for i in range(7)]),
        ("nastepny_dzien_", [str(i) for i in range(7)]),
        ("miesiac_", [str(i) for i in range(1, 13)]),
        ("kafel_", ["dziala", "padlo", "spozniony", "bez_wyniku"]),
        ("kafel_tip_", ["dziala", "padlo", "spozniony", "bez_wyniku"]),
        ("stan_", ["dziala", "padlo", "spozniony", "bez_wyniku", "czeka", "chodzi", "stoi"]),
        ("wynik_", ["udany", "blad", "zablokowany", "ruszyl", "pominiety"]),
        ("zgoda_", ["auto", "dontAsk", "acceptEdits", "bypassPermissions", "manual", "plan"]),
    ],
)
def test_klucze_skladane_w_js_sa_w_pl_json(przedrostek: str, konce: list[str]) -> None:
    """S8: napisy z kluczem składanym w JS (np. 'stan_' + stan) mają komplet wariantów."""
    assert {przedrostek + k for k in konce} <= napisy().keys()


def test_js_nie_ma_wpisanych_polskich_napisow() -> None:
    """S8: polskie słowa siedzą w pl.json; w JS nie ma tekstu z polskimi znakami."""
    for plik in ["panel.js", "narzedzia.js", "trwa.js"]:
        tekst = (STATYCZNE / plik).read_text(encoding="utf-8")
        tekst = re.sub(r"/\*.*?\*/|//[^\n]*", "", tekst, flags=re.S)
        assert not re.search(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", tekst), plik


def test_przeniesienie_do_grupy_zostaje_po_odswiezeniu(klient: TestClient, baza: Baza) -> None:
    """S23: POST /api/automat/{id}/grupa zapisuje grupę, a /api/stan pokazuje ją po odświeżeniu."""
    _automat(baza, "a1")
    odp = klient.post("/api/automat/a1/grupa", json={"grupa": "Forum"})
    assert odp.status_code == 200
    assert odp.json() == {"id": "a1", "grupa": "Forum"}
    (a,) = klient.get("/api/stan").json()["automaty"]
    assert a["grupa"] == "Forum"


def test_przeniesienie_nie_rusza_innych_pol(klient: TestClient, baza: Baza) -> None:
    """S23: zmiana grupy zmienia tylko grupę automatu i oznacza wybór użytkownika."""
    _automat(baza, "a1")
    przed = baza.automaty()[0]
    klient.post("/api/automat/a1/grupa", json={"grupa": "Forum"})
    po = baza.automaty()[0]
    assert po.grupa == "Forum"
    assert po.grupa_uzytkownika is True
    przed.grupa = "Forum"
    przed.grupa_uzytkownika = True
    assert po == przed


def test_przeniesienie_nieznanego_automatu_daje_404(klient: TestClient) -> None:
    assert klient.post("/api/automat/brak/grupa", json={"grupa": "Forum"}).status_code == 404


@pytest.mark.parametrize("cialo", [{"grupa": ""}, {"grupa": "   "}, {}, {"grupa": 5}])
def test_przeniesienie_bez_nazwy_grupy_daje_400(
    klient: TestClient, baza: Baza, cialo: dict[str, object]
) -> None:
    _automat(baza, "a1")
    assert klient.post("/api/automat/a1/grupa", json=cialo).status_code == 400
    assert baza.automaty()[0].grupa == "Poczta"
