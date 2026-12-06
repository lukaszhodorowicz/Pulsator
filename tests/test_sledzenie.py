"""Testy przepięcia wpisu crona na nakładkę, kopii crontaba i cofnięcia (S16, S17)."""

from datetime import timedelta
from pathlib import Path

from starlette.testclient import TestClient

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.nakladka import uruchom_automat
from pulsator.panel import utworz_aplikacje
from pulsator.sesja_agenta import polecenie_powloki
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zbieracz import zbierz
from pulsator.zegar import StalyZegar
from pulsator.zrodla.cron import ZrodloCron
from tests.conftest import TERAZ, nowy_dostep, zaloguj

OK = WynikPolecenia
PROGRAM = "/opt/pulsator/bin/pulsator"
CRONTAB = (
    "# m h dom mon dow command\n"
    "SHELL=/bin/bash\n"
    'MAILTO=""\n'
    "\n"
    "*/15 * * * * ~/bin/pobierz.sh -q >> ~/pobierz.log 2>&1\n"
    "  15   3 * * *   cd ~/kopie && kopia.py --pelna >> ~/kopia.log 2>&1  # Nocna kopia\n"
    "0 8 * * * /bin/x.sh\n"
    "30 11 * * * /bin/x.sh\n"
    "@daily /home/u/dzienny.sh > /tmp/d.log 2>&1\n"
    "  # 0 4 * * * wylaczony.sh\n"
)


class UdawanyCrontab(UdawanePolecenia):
    """Udawane polecenia utrzymujące treść crontaba i sprawdzające kopię przed zapisem."""

    def __init__(self, tresc: str, katalog_kopii: Path, kod_zapisu: int = 0) -> None:
        super().__init__()
        self.crontab = tresc
        self.katalog_kopii = katalog_kopii
        self.kod_zapisu = kod_zapisu
        self.kopie_przed_zapisem: list[list[Path]] = []

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        self.wywolania.append(list(polecenie))
        self.limity.append(limit_s)
        self.wejscia.append(wejscie)
        if polecenie == ["crontab", "-l"]:
            return OK(0, self.crontab, "")
        if polecenie == ["crontab", "-"]:
            kopie = sorted(self.katalog_kopii.glob("*")) if self.katalog_kopii.exists() else []
            self.kopie_przed_zapisem.append(kopie)
            if self.kod_zapisu == 0 and wejscie is not None:
                self.crontab = wejscie
            return OK(self.kod_zapisu, "", "" if self.kod_zapisu == 0 else "blad crontaba")
        return self.wyniki.get(tuple(polecenie), OK(127, "", "nieznane polecenie"))


def _zrodlo(polecenia: UdawanyCrontab) -> ZrodloCron:
    return ZrodloCron(polecenia, StalyZegar(TERAZ), maszyna="m", uzytkownik="u")


def _przygotuj(
    baza: Baza, crontab: str = CRONTAB, kod_zapisu: int = 0
) -> tuple[TestClient, UdawanyCrontab, dict[str, Automat]]:
    katalog_kopii = baza.sciezka.parent / "kopie-crontaba"
    polecenia = UdawanyCrontab(crontab, katalog_kopii, kod_zapisu=kod_zapisu)
    zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ)
    klient = zaloguj(
        TestClient(
            utworz_aplikacje(
                baza=baza,
                zegar=StalyZegar(TERAZ),
                zrodla=lambda: {"cron": _zrodlo(polecenia)},
                polecenia=polecenia,
                dostep=nowy_dostep(),
                program=PROGRAM,
            )
        )
    )
    mapa = {a.nazwa: a for a in baza.automaty()}
    return klient, polecenia, mapa


def test_S17_bez_klikniecia_crontab_i_kopie_nietkniete(baza: Baza) -> None:
    """S17: odczyt panelu, szczegółów i zbieracza nie zapisuje crontaba ani nie tworzy kopii."""
    klient, polecenia, mapa = _przygotuj(baza)
    assert klient.get("/api/stan").status_code == 200
    assert klient.get(f"/api/automat/{mapa['pobierz'].id}").status_code == 200
    assert all(w != ["crontab", "-"] for w in polecenia.wywolania)
    assert polecenia.crontab == CRONTAB
    assert not polecenia.katalog_kopii.exists()


def test_S16_sledz_tworzy_kopie_przed_zmiana_i_zmienia_jeden_wiersz(baza: Baza) -> None:
    """S16: kopia crontaba powstaje przed zapisem, zmienia się dokładnie jeden wiersz."""
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["pobierz"]

    odp = klient.post(f"/api/automat/{cel.id}/sledz")
    assert odp.status_code == 200
    dane = odp.json()
    assert dane["id"] == cel.id and dane["sledzony"] is True

    # Kopia powstała PRZED wywołaniem `crontab -` i zawiera dokładny oryginał
    assert len(polecenia.kopie_przed_zapisem) == 1
    assert len(polecenia.kopie_przed_zapisem[0]) == 1
    kopia = polecenia.kopie_przed_zapisem[0][0]
    assert kopia.parent == baza.sciezka.parent / "kopie-crontaba"
    assert kopia.read_text(encoding="utf-8") == CRONTAB

    # Dokładnie jeden wiersz się zmienił; wzór czasu i inne wpisy bez zmian
    stare = CRONTAB.splitlines(keepends=True)
    nowe = polecenia.crontab.splitlines(keepends=True)
    assert len(nowe) == len(stare)
    roznice = [(i, s, n) for i, (s, n) in enumerate(zip(stare, nowe, strict=True)) if s != n]
    assert len(roznice) == 1
    idx, _, zmieniony = roznice[0]
    assert idx == 4
    assert zmieniony == f"*/15 * * * * {PROGRAM} uruchom {cel.id}\n"

    # W bazie zostało oryginalne polecenie (z przekierowaniem) i flaga sledzony=True
    z_bazy = baza.automat(cel.id)
    assert z_bazy is not None
    assert z_bazy.sledzony is True
    assert z_bazy.polecenie == "~/bin/pobierz.sh -q >> ~/pobierz.log 2>&1"
    assert klient.get(f"/api/automat/{cel.id}").json()["przyciski"]["sledz"] is False


def test_S16_przepiety_wpis_zachowuje_wzor_komentarz_i_dziala_z_nakladka(baza: Baza) -> None:
    """S16: źródło cron nie dubluje wpisu; nakładka wykonuje oryginał z przekierowaniem."""
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["Nocna kopia"]
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200

    # Wzór czasu (z wcięciem i odstępami) i komentarz bez zmian
    assert (
        f"  15   3 * * *   {PROGRAM} uruchom {cel.id}  # Nocna kopia\n"
        in polecenia.crontab.splitlines(keepends=True)
    )

    # Źródło cron rozpoznaje wpis przepięty i nie liczy go jako nowego automatu
    z = _zrodlo(polecenia)
    przed_ids = {a.id for a in baza.automaty()}
    ids = [a.id for a in z.automaty()]
    assert set(ids) == przed_ids and len(ids) == len(przed_ids)
    raport = zbierz(baza, {"cron": z}, TERAZ + timedelta(minutes=1))
    assert (raport.nowe, raport.znikniete) == (0, 0)

    # Po kolejnym obiegu zbieracza oryginalne polecenie i nazwa nadal są w bazie
    z_bazy = baza.automat(cel.id)
    assert z_bazy is not None
    assert z_bazy.sledzony is True
    assert z_bazy.nazwa == "Nocna kopia"
    assert z_bazy.polecenie == "cd ~/kopie && kopia.py --pelna >> ~/kopia.log 2>&1"

    # Nakładka wykonuje oryginał w powłoce z tym samym przekierowaniem, wynik widać w panelu
    wykonanie = UdawanePolecenia({tuple(polecenie_powloki(z_bazy.polecenie)): OK(0, "ok\n", "")})
    zwrot = uruchom_automat(baza, wykonanie, StalyZegar(TERAZ + timedelta(minutes=5)), cel.id, 600)
    assert zwrot.wynik == "udany"
    assert wykonanie.wywolania == [polecenie_powloki(z_bazy.polecenie)]

    stan = klient.get("/api/stan").json()
    wiersz = next(a for a in stan["automaty"] if a["id"] == cel.id)
    assert wiersz["stan"] == "dziala"
    assert wiersz["ok7"] == 1


def test_S16_zrodlo_i_zbieracz_dla_wpisu_bez_komentarza_nie_traca_nazwy_ani_polecenia(
    baza: Baza,
) -> None:
    """S16: wpis bez komentarza po przepięciu zachowuje nazwę i oryginalne polecenie w zbieraczu."""
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["pobierz"]
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200

    raport = zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ + timedelta(minutes=1))
    assert (raport.nowe, raport.zmienione, raport.znikniete) == (0, 0, 0)
    z_bazy = baza.automat(cel.id)
    assert z_bazy is not None
    assert z_bazy.nazwa == "pobierz"
    assert z_bazy.polecenie == "~/bin/pobierz.sh -q >> ~/pobierz.log 2>&1"
    assert z_bazy.sledzony is True


def test_S16_cofniecie_przywraca_identyczny_crontab_i_zostawia_inne_wpisy(baza: Baza) -> None:
    """S16, S17: POST /sledz z wylacz=True daje crontab identyczny z oryginałem."""
    klient, polecenia, mapa = _przygotuj(baza)
    for nazwa in ("pobierz", "Nocna kopia", "dzienny"):
        cel = mapa[nazwa]
        assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200
        assert polecenia.crontab != CRONTAB

        odp = klient.post(f"/api/automat/{cel.id}/sledz", json={"wylacz": True})
        assert odp.status_code == 200
        assert odp.json()["sledzony"] is False
        assert polecenia.crontab == CRONTAB

        z_bazy = baza.automat(cel.id)
        assert z_bazy is not None and z_bazy.sledzony is False
        raport = zbierz(baza, {"cron": _zrodlo(polecenia)}, TERAZ + timedelta(minutes=2))
        assert (raport.nowe, raport.znikniete) == (0, 0)


def test_cofniecie_nie_usuwa_innych_wpisow_dodanych_w_miedzyczasie(baza: Baza) -> None:
    """Cofnięcie zamienia tylko wiersz tego automatu, inne wpisy dodane później zostają."""
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["pobierz"]
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200

    dodany = "5 6 * * * ~/nowy.sh\n"
    polecenia.crontab += dodany
    assert klient.post(f"/api/automat/{cel.id}/sledz", json={"wylacz": True}).status_code == 200
    assert polecenia.crontab == CRONTAB + dodany


def test_blizniacze_polecenia_zmieniaja_sie_niezaleznie(baza: Baza) -> None:
    """Dwa wpisy z tym samym poleceniem o różnych porach: przepina się tylko wybrany."""
    klient, polecenia, _ = _przygotuj(baza)
    x_y = [a for a in baza.automaty() if a.polecenie == "/bin/x.sh"]
    assert len(x_y) == 2
    wybrany = next(a for a in x_y if "08:00" in a.harmonogram_slowami)

    assert klient.post(f"/api/automat/{wybrany.id}/sledz").status_code == 200
    linie = polecenia.crontab.splitlines()
    assert f"0 8 * * * {PROGRAM} uruchom {wybrany.id}" in linie
    assert "30 11 * * * /bin/x.sh" in linie


def test_ponowne_wlaczenie_jest_idempotentne_i_nie_psuje_cofniecia(baza: Baza) -> None:
    """Drugie POST /sledz nie nadpisuje oryginału i pozwala nadal cofnąć do oryginału."""
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["pobierz"]
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200
    zapisow = sum(1 for w in polecenia.wywolania if w == ["crontab", "-"])

    odp2 = klient.post(f"/api/automat/{cel.id}/sledz")
    assert odp2.status_code == 200
    assert odp2.json()["sledzony"] is True
    assert sum(1 for w in polecenia.wywolania if w == ["crontab", "-"]) == zapisow

    assert klient.post(f"/api/automat/{cel.id}/sledz", json={"wylacz": True}).status_code == 200
    assert polecenia.crontab == CRONTAB


def test_bledy_walidacji_i_bledny_zapis_crontaba(baza: Baza) -> None:
    """Błędy: brak automatu (404), nie-cron/JSON (400), brak wpisu (409), zapis (500)."""
    baza.zapisz_automat(Automat(id="s1", maszyna="m", zrodlo="systemd", nazwa="sys", polecenie="x"))
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["pobierz"]

    assert klient.post("/api/automat/nie-ma/sledz").status_code == 404
    assert klient.post("/api/automat/s1/sledz").status_code == 400
    assert klient.post(f"/api/automat/{cel.id}/sledz", content="zly json").status_code == 400
    assert klient.post(f"/api/automat/{cel.id}/sledz", json={"wylacz": "tak"}).status_code == 400
    assert all(w != ["crontab", "-"] for w in polecenia.wywolania)

    # Brak wpisu w crontabie -> 409, brak zapisu
    polecenia.crontab = "SHELL=/bin/bash\n"
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 409
    assert all(w != ["crontab", "-"] for w in polecenia.wywolania)

    # Błąd `crontab -` -> 500, kopia powstała, baza niezmieniona
    polecenia.crontab = CRONTAB
    polecenia.kod_zapisu = 1
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 500
    assert len(polecenia.kopie_przed_zapisem) == 1
    assert len(polecenia.kopie_przed_zapisem[0]) == 1
    z_bazy = baza.automat(cel.id)
    assert z_bazy is not None and z_bazy.sledzony is False


def test_cofniecie_bez_zapisanego_oryginalu_daje_409(baza: Baza) -> None:
    """Wpis przepięty ręcznie poza Pulsatorem nie ma zapisanego oryginału -> 409 bez zapisu."""
    crontab = "0 9 1 * * pulsator uruchom cron:faktury -- ~/faktury.sh\n"
    klient, polecenia, _ = _przygotuj(baza, crontab=crontab)
    odp = klient.post("/api/automat/cron:faktury/sledz", json={"wylacz": True})
    assert odp.status_code == 409
    assert polecenia.crontab == crontab
    assert all(w != ["crontab", "-"] for w in polecenia.wywolania)


def test_kolejne_kopie_w_tej_samej_sekundzie_nie_nadpisuja_sie(baza: Baza) -> None:
    """Każda zmiana crontaba w tej samej sekundzie dostaje osobny plik kopii."""
    klient, polecenia, mapa = _przygotuj(baza)
    cel = mapa["pobierz"]
    assert klient.post(f"/api/automat/{cel.id}/sledz").status_code == 200
    assert klient.post(f"/api/automat/{cel.id}/sledz", json={"wylacz": True}).status_code == 200
    kopie = sorted((baza.sciezka.parent / "kopie-crontaba").glob("crontab-*.txt"))
    assert len(kopie) == 2
    assert kopie[0].read_text(encoding="utf-8") == CRONTAB
    assert f"pulsator uruchom {cel.id}" in kopie[1].read_text(encoding="utf-8")
    assert polecenia.crontab == CRONTAB
