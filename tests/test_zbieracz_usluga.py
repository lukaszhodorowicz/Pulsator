"""Testy usługi samego zbieracza (`pulsator zbieraj`) i instalacji `--zdalny` bez portu (S46)."""

import asyncio
import json
import platform
import plistlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pulsator import cli, tlo
from pulsator.baza import Baza
from pulsator.dostep import haslo_pasuje, ma_haslo, sciezka_ustawien, wczytaj_ustawienia
from pulsator.instalacja import odinstaluj
from pulsator.instalacja.kontrola import usluga_dziala
from pulsator.instalacja.pelna import zainstaluj_i_sprawdz
from pulsator.model import Automat, Przebieg
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zbieracz import ostatni_obieg, zapisz_obieg
from pulsator.zdalne.odpytywacz import obieg_zdalnych
from pulsator.zegar import StalyZegar
from tests.conftest import TERAZ, TESTOWA_WERSJA
from tests.test_instalacja import (
    LINUX_OK,
    OK,
    UdawanaUsluga,
    _bez_pytania,
    _kontekst,
    _z_haslem,
)
from tests.test_komputer_dodaj import COMMIT, NOWY_COMMIT, Glowny, glowny  # noqa: F401
from tests.test_zdalne_odpytywanie import uruchom_async
from tests.udawany_zdalny import przygotuj_zdalny

JEDNOSTKA = Path("dom") / ".config" / "systemd" / "user" / "pulsator.service"
KATALOG_LAUNCHD = Path("dom") / "Library" / "LaunchAgents"
PLIST_PANEL = "pl.pulsator.panel.plist"
PLIST_ZBIERACZ = "pl.pulsator.zbieracz.plist"
README = Path(__file__).resolve().parent.parent / "README.pl.md"


class UdawaneZrodlo:
    """Proste źródło z jedną listą automatów, żeby sprawdzić pierwszy obieg `pulsator zbieraj`."""

    def __init__(self, automaty: list[Automat]) -> None:
        self._automaty = automaty

    def dostepne(self) -> bool:
        return True

    def automaty(self) -> list[Automat]:
        return list(self._automaty)

    def przebiegi(self, automat: Automat, od: datetime) -> list[Przebieg]:
        return []

    def nastepny(self, automat: Automat) -> datetime | None:
        return None


def test_S46_pulsator_zbieraj_pierwszy_obieg_zapisuje_maszyne_i_automaty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, baza: Baza
) -> None:
    """S46: `pulsator zbieraj` zapisuje maszynę i automaty bez serwera WWW i bez hasła."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    automat = Automat("cron:kopia", "vps", "cron", "Kopia bazy", "/usr/local/bin/kopia.sh")
    serwer_uruchomiony = False

    def zabroniony_serwer(*_a: object, **_k: object) -> None:
        nonlocal serwer_uruchomiony
        serwer_uruchomiony = True

    async def zatrzymaj_po_obiegu(_stop: asyncio.Event | None = None) -> None:
        sprawdz = Baza(baza.sciezka)
        try:
            for _ in range(200):
                if ostatni_obieg(sprawdz) is not None:
                    return
                await asyncio.sleep(0.01)
            raise AssertionError("zbieracz nie skończył pierwszego obiegu")
        finally:
            sprawdz.zamknij()

    monkeypatch.setattr(cli, "uruchom_serwer", zabroniony_serwer)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: UdawanePolecenia())
    monkeypatch.setattr(cli, "zegar_systemu", lambda: StalyZegar(TERAZ))
    monkeypatch.setattr(
        cli, "zrodla_systemu", lambda _z, _p: lambda: {"cron": UdawaneZrodlo([automat])}
    )
    monkeypatch.setattr(tlo, "czekaj_na_koniec", zatrzymaj_po_obiegu)

    with ThreadPoolExecutor(max_workers=1) as pula:
        kod = pula.submit(cli.main, ["zbieraj"]).result()

    assert kod == 0
    assert not serwer_uruchomiony
    assert not ma_haslo()
    assert ostatni_obieg(baza) == TERAZ
    assert baza.polaczenie.execute("SELECT COUNT(*) FROM maszyna").fetchone()[0] == 1
    assert [a.id for a in baza.automaty()] == ["cron:kopia"]


def test_S46_zainstaluj_zdalny_linux_bez_panel_host_port_i_bez_sprawdzania_portu(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    baza: Baza,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S46: `zainstaluj --zdalny` zapisuje usługę `zbieraj` bez `panel`, `--host` i `--port`."""
    dane = tmp_path / "xdg" / "pulsator"
    polecenia = UdawanaUsluga(baza.sciezka, *LINUX_OK)
    monkeypatch.setattr(cli, "czekaj", lambda _s: None)
    monkeypatch.setattr(cli, "polecenia_systemu", lambda: polecenia)
    monkeypatch.setattr(cli, "otworz_baze", lambda: Baza(baza.sciezka))
    monkeypatch.setattr(cli, "pytaj_o_haslo", _bez_pytania)
    monkeypatch.setattr(
        cli,
        "kontekst_instalacji",
        lambda host, port: _kontekst(
            tmp_path, "Linux", dane=dane, host=host, port=port, maszyna="x86_64"
        ),
    )

    assert cli.main(["zainstaluj", "--zdalny", "--host", "0.0.0.0", "--port", "9000"]) == 0

    tresc = (tmp_path / JEDNOSTKA).read_text(encoding="utf-8")
    assert '"zbieraj"' in tresc
    for zakazane in ("panel", "--host", "--port", "0.0.0.0", "127.0.0.1", "9000"):
        assert zakazane not in tresc
    assert not any(w[0] in ("ss", "lsof", "ps") for w in polecenia.wywolania)
    assert not ma_haslo(sciezka_ustawien(dane))

    opis = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert opis == {
        "wersja": TESTOWA_WERSJA.numer,
        "commit": TESTOWA_WERSJA.commit,
        "system": "Linux",
        "maszyna": "x86_64",
        "komunikaty": [],
    }


def test_S46_aktualizacja_z_dawnej_uslugi_panelu_zostawia_jedna_usluge_zbieracza_linux(
    tmp_path: Path, baza: Baza
) -> None:
    """S46: aktualizacja na Linuksie zastępuje dawną usługę panelu jedną usługą zbieracza."""
    kontekst_panelu = _z_haslem(_kontekst(tmp_path, "Linux", host="127.0.0.1", port=8790))
    pierwsze = UdawanaUsluga(baza.sciezka, *LINUX_OK)
    zainstaluj_i_sprawdz(
        kontekst_panelu, pierwsze, baza, StalyZegar(TERAZ), _bez_pytania, lambda _: None
    )
    stara = (tmp_path / JEDNOSTKA).read_text(encoding="utf-8")
    assert '"panel" "--host" "127.0.0.1" "--port" "8790"' in stara

    linger_jest = (LINUX_OK[0][0], WynikPolecenia(0, "yes\n", ""))
    aktualizacja = UdawanaUsluga(baza.sciezka, *LINUX_OK[2:], linger_jest)
    zainstaluj_i_sprawdz(
        _kontekst(tmp_path, "Linux"),
        aktualizacja,
        baza,
        StalyZegar(TERAZ),
        _bez_pytania,
        lambda _: None,
        zdalny=True,
    )

    jednostki = list((tmp_path / JEDNOSTKA).parent.glob("*.service"))
    assert jednostki == [tmp_path / JEDNOSTKA]
    tresc = jednostki[0].read_text(encoding="utf-8")
    assert '"zbieraj"' in tresc
    assert all(s not in tresc for s in ("panel", "--host", "--port"))
    assert ["systemctl", "--user", "restart", "pulsator.service"] in aktualizacja.wywolania
    skrot = wczytaj_ustawienia(sciezka_ustawien(kontekst_panelu.dane))["haslo_skrot"]
    assert haslo_pasuje("stare-haslo-1", skrot)


class UdawanyLaunchd(UdawanePolecenia):
    """Udawany launchctl dla Maca: po bootstrap zapisuje obieg zbieracza i zgłasza running."""

    def __init__(self, sciezka_bazy: Path, *wyniki: tuple[tuple[str, ...], WynikPolecenia]) -> None:
        super().__init__(dict(wyniki))
        self.sciezka_bazy = sciezka_bazy

    def uruchom(
        self,
        polecenie: list[str],
        kodowanie: str | None = None,
        limit_s: float | None = None,
        wejscie: str | None = None,
    ) -> WynikPolecenia:
        wynik = super().uruchom(polecenie, kodowanie, limit_s, wejscie)
        if polecenie[:2] == ["launchctl", "bootstrap"] and wynik.kod == 0:
            zdalna = Baza(self.sciezka_bazy)
            zapisz_obieg(zdalna, TERAZ + timedelta(seconds=1))
            zdalna.zamknij()
        if polecenie[:2] == ["launchctl", "print"] and polecenie[-1].count("/") == 2:
            return WynikPolecenia(0, "state = running\n", "")
        return wynik


def test_S46_aktualizacja_z_dawnej_uslugi_panelu_zostawia_jedna_usluge_zbieracza_mac(
    tmp_path: Path, baza: Baza
) -> None:
    """S46: aktualizacja na Macu wyładowuje i usuwa plist panelu, zostawia jeden plist zbieracza."""
    plik_panelu = tmp_path / KATALOG_LAUNCHD / PLIST_PANEL
    plik_zbieracza = tmp_path / KATALOG_LAUNCHD / PLIST_ZBIERACZ
    pierwsze = UdawanyLaunchd(
        baza.sciezka,
        (("launchctl", "print", "gui/501"), OK),
        (("launchctl", "bootstrap", "gui/501", str(plik_panelu)), OK),
    )
    zainstaluj_i_sprawdz(
        _z_haslem(_kontekst(tmp_path, "Darwin")),
        pierwsze,
        baza,
        StalyZegar(TERAZ),
        _bez_pytania,
        lambda _: None,
    )
    assert plik_panelu.exists()

    drugie = UdawanyLaunchd(
        baza.sciezka,
        (("launchctl", "print", "gui/501"), OK),
        (("launchctl", "bootstrap", "gui/501", str(plik_zbieracza)), OK),
    )
    zainstaluj_i_sprawdz(
        _kontekst(tmp_path, "Darwin"),
        drugie,
        baza,
        StalyZegar(TERAZ),
        _bez_pytania,
        lambda _: None,
        zdalny=True,
    )

    assert sorted(p.name for p in (tmp_path / KATALOG_LAUNCHD).glob("*.plist")) == [PLIST_ZBIERACZ]
    surowe = plik_zbieracza.read_text(encoding="utf-8")
    assert all(s not in surowe for s in ("panel", "--host", "--port"))
    dane = plistlib.loads(plik_zbieracza.read_bytes())
    assert dane["Label"] == "pl.pulsator.zbieracz"
    assert dane["ProgramArguments"][-1] == "zbieraj"
    assert ["launchctl", "bootout", "gui/501/pl.pulsator.panel"] in drugie.wywolania
    assert ["launchctl", "bootout", "user/501/pl.pulsator.panel"] in drugie.wywolania
    assert usluga_dziala(_kontekst(tmp_path, "Darwin"), drugie) is True
    odinstaluj(_kontekst(tmp_path, "Darwin"), drugie, baza)
    assert not plik_zbieracza.exists()


def test_S46_zaktualizuj_przez_ssh_zastepuje_panel_i_odczyt_dziala(glowny: Glowny) -> None:  # noqa: F811
    """S46: `komputer zaktualizuj` podmienia dawną usługę panelu na zbieracza, odczyt SSH działa."""
    zdalny = przygotuj_zdalny(glowny.ssh, "vps")
    assert glowny.komputer("dodaj", "vps", "--nazwa", "Serwer")[0] == 0

    # Symulacja dawnej usługi panelu (sprzed Pulsator-47) na zdalnym komputerze.
    if platform.system() == "Darwin":
        stara = zdalny.home / "Library" / "LaunchAgents" / PLIST_PANEL
        stara.parent.mkdir(parents=True, exist_ok=True)
        stara.write_text("panel --host 127.0.0.1 --port 8790", encoding="utf-8")
    else:
        stara = zdalny.home / ".config" / "systemd" / "user" / "pulsator.service"
        exec_stary = (
            'ExecStart="/usr/bin/python" "-m" "pulsator" "panel" "--host" "127.0.0.1"'
            ' "--port" "8790"\n'
        )
        stara.write_text(exec_stary, encoding="utf-8")

    # Zapisz automat w bazie zdalnego komputera, żeby potwierdzić odczyt przez udawany SSH.
    zdalna_baza = Baza(zdalny.dane / "pulsator" / "pulsator.sqlite")
    zdalna_baza.zapisz_automat(Automat("cron:a1", "vps", "cron", "Kopia", "/bin/true"))
    zdalna_baza.zamknij()

    glowny.ustaw_commit(NOWY_COMMIT)
    kod, _wydruk, blad = glowny.komputer("zaktualizuj", "Serwer")
    assert kod == 0, blad

    uslugi = list(zdalny.home.rglob("pulsator.service")) + list(zdalny.home.rglob("*.plist"))
    assert len(uslugi) == 1
    tresc = uslugi[0].read_text(encoding="utf-8")
    assert "zbieraj" in tresc
    assert all(s not in tresc for s in ("panel", "--host", "--port"))

    wyniki = uruchom_async(obieg_zdalnych(glowny.baza, glowny.ssh.polecenia, StalyZegar(TERAZ)))
    assert wyniki == {"Serwer": True}
    (wpis,) = glowny.wpisy()
    assert wpis.ostatni_blad is None
    assert [a["id"] for a in json.loads(wpis.migawka_stanu or "")["automaty"]] == ["cron:a1"]


def test_S46_readme_zdalny_bez_portu_i_bez_wlasnego_panelu() -> None:
    """S46: README wyjaśnia, że komputer dodany przez SSH nie otwiera portu i nie ma panelu."""
    tekst = README.read_text(encoding="utf-8").lower()
    assert "nie otwiera" in tekst and "portu" in tekst
    assert "nie ma własnego panelu" in tekst
    assert "na komputerze głównym" in tekst
