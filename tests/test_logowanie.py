"""Testy bramki panelu (S33): bez logowania 401 albo przekierowanie, logowanie, CSRF i przerwa."""

from datetime import timedelta
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.dostep import BrakHasla, Dostep, haslo_pasuje, skrot_hasla, ustaw_haslo
from pulsator.model import Automat
from pulsator.panel import utworz_aplikacje
from pulsator.zegar import StalyZegar
from tests.conftest import HASLO, TERAZ, nowy_dostep, zaloguj

STRONY = ["/", "/statyczne/panel.js", "/statyczne/panel.css", "/nieznana"]
API_GET = ["/api/stan", "/api/napisy", "/api/skille", "/api/automat/a1"]
API_POST = [
    ("/api/automaty", {"skill": "x"}),
    ("/api/automat/a1/grupa", {"grupa": "Obca"}),
    ("/api/automat/a1/schowaj", None),
    ("/api/automat/a1/uruchom", None),
    ("/api/automat/a1/wstrzymaj", None),
    ("/api/automat/a1/wznow", None),
    ("/api/automat/a1/usun", None),
]


@pytest.fixture
def zegar() -> StalyZegar:
    return StalyZegar(TERAZ)


@pytest.fixture
def klient(baza: Baza, zegar: StalyZegar) -> TestClient:
    baza.zapisz_automat(Automat("a1", "m", "cron", "Kopia", "x", grupa="Kopie"))
    return TestClient(utworz_aplikacje(baza=baza, zegar=zegar, dostep=nowy_dostep(zegar)))


@pytest.mark.parametrize("sciezka", STRONY)
def test_S33_strony_bez_logowania_przekierowuja_do_logowania(
    klient: TestClient, sciezka: str
) -> None:
    odp = klient.get(sciezka, follow_redirects=False)
    assert odp.status_code == 303
    assert odp.headers["location"] == "/logowanie"


@pytest.mark.parametrize("sciezka", API_GET)
def test_S33_api_bez_logowania_daje_401(klient: TestClient, sciezka: str) -> None:
    odp = klient.get(sciezka)
    assert odp.status_code == 401
    assert "automaty" not in odp.text


@pytest.mark.parametrize(("sciezka", "dane"), API_POST)
def test_S33_post_bez_logowania_daje_401_i_nic_nie_zmienia(
    klient: TestClient, baza: Baza, sciezka: str, dane: object
) -> None:
    assert klient.post(sciezka, json=dane).status_code == 401
    automat = baza.automat("a1")
    assert (
        automat is not None
        and automat.grupa == "Kopie"
        and not automat.schowany
        and not automat.wstrzymany
    )


def test_S33_okno_logowania_bez_danych_panelu(klient: TestClient) -> None:
    odp = klient.get("/logowanie")
    assert odp.status_code == 200
    assert 'type="password"' in odp.text
    assert "Hasło panelu" in odp.text
    assert "Kopia" not in odp.text and "kafle" not in odp.text


def test_S33_po_logowaniu_strony_i_api_daja_200(klient: TestClient) -> None:
    odp = klient.post("/logowanie", data={"haslo": HASLO}, follow_redirects=False)
    assert odp.status_code == 303 and odp.headers["location"] == "/"
    for sciezka in ["/", "/statyczne/panel.js", *API_GET]:
        assert klient.get(sciezka).status_code == 200, sciezka
    assert klient.get("/logowanie", follow_redirects=False).headers["location"] == "/"


def test_ciasteczko_sesji_httponly_i_podpisane(klient: TestClient) -> None:
    odp = klient.post("/logowanie", data={"haslo": HASLO}, follow_redirects=False)
    ciastka = odp.headers.get_list("set-cookie")
    sesja = next(c for c in ciastka if c.startswith("pulsator_sesja="))
    assert "HttpOnly" in sesja and "SameSite=strict" in sesja
    csrf = next(c for c in ciastka if c.startswith("pulsator_csrf="))
    assert "HttpOnly" not in csrf
    wartosc = klient.cookies["pulsator_sesja"]
    klient.cookies.set("pulsator_sesja", wartosc[:-1] + ("0" if wartosc[-1] != "0" else "1"))
    assert klient.get("/api/stan").status_code == 401


def test_sesja_wygasa(klient: TestClient, zegar: StalyZegar) -> None:
    zaloguj(klient)
    zegar.chwila = TERAZ + timedelta(days=31)
    assert klient.get("/api/stan").status_code == 401


def test_zle_haslo_nie_loguje(klient: TestClient) -> None:
    odp = klient.post("/logowanie", data={"haslo": "zle-haslo"}, follow_redirects=False)
    assert odp.status_code == 401
    assert "Złe hasło" in odp.text
    assert "pulsator_sesja" not in klient.cookies
    assert klient.get("/api/stan").status_code == 401


def test_przerwa_po_5_zlych_haslach_w_minute(klient: TestClient, zegar: StalyZegar) -> None:
    for _ in range(4):
        assert klient.post("/logowanie", data={"haslo": "zle"}).status_code == 401
    odp = klient.post("/logowanie", data={"haslo": "zle"})
    assert odp.status_code == 429
    assert "Spróbuj ponownie za minutę" in odp.text
    zegar.chwila = TERAZ + timedelta(seconds=30)
    dobre = klient.post("/logowanie", data={"haslo": HASLO}, follow_redirects=False)
    assert dobre.status_code == 429, "w czasie przerwy nawet dobre hasło nie wpuszcza"
    zegar.chwila = TERAZ + timedelta(seconds=61)
    zaloguj(klient)


def test_zle_hasla_rozlozone_ponad_minute_nie_daja_przerwy(
    klient: TestClient, zegar: StalyZegar
) -> None:
    for i in range(6):
        zegar.chwila = TERAZ + timedelta(seconds=20 * i)
        assert klient.post("/logowanie", data={"haslo": "zle"}).status_code == 401


def test_csrf_post_bez_tokenu_albo_z_obcym_odrzucony(klient: TestClient, baza: Baza) -> None:
    zaloguj(klient)
    token = klient.headers.pop("X-CSRF-Token")
    assert klient.post("/api/automat/a1/schowaj").status_code == 403
    zly = {"X-CSRF-Token": "0" * len(token)}
    assert klient.post("/api/automat/a1/schowaj", headers=zly).status_code == 403
    automat = baza.automat("a1")
    assert automat is not None and not automat.schowany
    dobry = {"X-CSRF-Token": token}
    assert klient.post("/api/automat/a1/schowaj", headers=dobry).status_code == 200


def test_csrf_post_z_obcej_strony_odrzucony(klient: TestClient) -> None:
    zaloguj(klient)
    obcy = {"origin": "http://zly.example"}
    assert klient.post("/api/automat/a1/schowaj", headers=obcy).status_code == 403
    assert klient.post("/logowanie", data={"haslo": HASLO}, headers=obcy).status_code == 403
    swoj = {"origin": "http://testserver"}
    assert klient.post("/api/automat/a1/schowaj", headers=swoj).status_code == 200


def test_panel_bez_ustawionego_hasla_nie_powstaje(
    baza: Baza, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    with pytest.raises(BrakHasla):
        utworz_aplikacje(baza=baza, zegar=StalyZegar(TERAZ))


def test_skrot_hasla_z_sola_i_zmiana_hasla_uniewaznia_sesje(tmp_path: Path) -> None:
    assert skrot_hasla(HASLO) != skrot_hasla(HASLO)
    assert not haslo_pasuje(HASLO, "md5$abc")
    plik = tmp_path / "ustawienia.json"
    plik.write_text('{"limit_min": 15}', encoding="utf-8")
    ustaw_haslo("pierwsze-haslo", plik)
    pierwszy = Dostep.z_pliku(StalyZegar(TERAZ), plik)
    sesja = pierwszy.nowa_sesja()
    ustaw_haslo("drugie-haslo-1", plik)
    drugi = Dostep.z_pliku(StalyZegar(TERAZ), plik)
    assert '"limit_min": 15' in plik.read_text(encoding="utf-8")
    assert drugi.sprawdz_haslo("a", "drugie-haslo-1") == "ok"
    assert not drugi.sesja_wazna(sesja)
