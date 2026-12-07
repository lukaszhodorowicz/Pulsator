"""Testy nakładki przebiegu pulsator uruchom: wynik, limit czasu, nakładanie, sesja ze skillem."""

import json
from datetime import UTC, datetime, timedelta

from pulsator.baza import Baza
from pulsator.model import Automat, Przebieg
from pulsator.nakladka import uruchom_automat
from pulsator.sesja_agenta import polecenie_powloki, polecenie_sesji
from pulsator.system import UdawanePolecenia, WynikPolecenia
from pulsator.zegar import StalyZegar

TERAZ = datetime(2026, 12, 6, 11, 0, tzinfo=UTC)
GODZINA = 3600.0


class KrokowyZegar:
    """Każde pytanie o czas przesuwa zegar o 90 sekund."""

    def __init__(self) -> None:
        self.chwila = TERAZ - timedelta(seconds=90)

    def teraz(self) -> datetime:
        self.chwila += timedelta(seconds=90)
        return self.chwila


def _skrypt(baza: Baza) -> Automat:
    a = Automat(id="a1", maszyna="m", zrodlo="cron", nazwa="kopia", polecenie="kopia.sh --noc")
    baza.zapisz_automat(a)
    return a


def _skill(baza: Baza, poziom: str = "auto") -> Automat:
    a = Automat(
        id="s1",
        maszyna="m",
        zrodlo="pulsator",
        nazwa="poczta",
        polecenie="",
        poziom_zgody=poziom,
        skill="poczta",
        co_ma_zrobic="Posprzątaj skrzynkę z reklam.",
    )
    baza.zapisz_automat(a)
    return a


def _json(tekst: str, odmowy: list[str] | None = None) -> str:
    dane = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": tekst,
        "permission_denials": [
            {"tool_name": n, "tool_use_id": f"t{i}", "tool_input": {}}
            for i, n in enumerate(odmowy or [])
        ],
    }
    return json.dumps(dane, ensure_ascii=False)


def _polecenia(automat: Automat, wynik: WynikPolecenia) -> UdawanePolecenia:
    return UdawanePolecenia({tuple(polecenie_sesji(automat)): wynik})


def _powloka(automat: Automat, wynik: WynikPolecenia) -> UdawanePolecenia:
    return UdawanePolecenia({tuple(polecenie_powloki(automat.polecenie)): wynik})


def _ostatni(baza: Baza, automat_id: str) -> Przebieg:
    return baza.przebiegi(automat_id)[-1]


def test_skrypt_zapisuje_start_koniec_kod_czas_i_wydruk(baza: Baza) -> None:
    a = _skrypt(baza)
    p = _powloka(a, WynikPolecenia(0, "zrobione\n", ""))
    zwrot = uruchom_automat(baza, p, KrokowyZegar(), "a1", GODZINA)
    assert zwrot.wynik == "udany"
    przebieg = _ostatni(baza, "a1")
    assert przebieg.start == TERAZ
    assert przebieg.koniec == TERAZ + timedelta(seconds=90)
    assert (przebieg.wynik, przebieg.kod, przebieg.czas_s) == ("udany", 0, 90.0)
    assert przebieg.koniec_wydruku == "zrobione"
    assert przebieg.pochodzenie == "nakladka"
    assert len(baza.przebiegi("a1")) == 1


def test_skrypt_z_kodem_bledu_ma_blad(baza: Baza) -> None:
    a = _skrypt(baza)
    p = _powloka(a, WynikPolecenia(3, "", "brak dysku"))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "a1", GODZINA)
    przebieg = _ostatni(baza, "a1")
    assert (przebieg.wynik, przebieg.kod) == ("blad", 3)
    assert przebieg.powod == "kod wyjścia 3"
    assert przebieg.koniec_wydruku == "brak dysku"


def test_wydruk_obciety_do_200_ostatnich_linii(baza: Baza) -> None:
    a = _skrypt(baza)
    wydruk = "".join(f"linia {i}\n" for i in range(500))
    p = _powloka(a, WynikPolecenia(0, wydruk, ""))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "a1", GODZINA)
    linie = (_ostatni(baza, "a1").koniec_wydruku or "").splitlines()
    assert len(linie) == 200
    assert (linie[0], linie[-1]) == ("linia 300", "linia 499")


def test_polecenie_sesji_ze_skillem_i_poziomem_zgody(baza: Baza) -> None:
    """S26: sesja agenta z wybranym skillem, treścią pola „Co ma zrobić” i poziomem zgody."""
    polecenie = polecenie_sesji(_skill(baza, "dontAsk"))
    assert polecenie[:2] == ["claude", "-p"]
    assert polecenie[3:] == ["--permission-mode", "dontAsk", "--output-format", "json"]
    prosba = polecenie[2]
    assert "skilla poczta" in prosba
    assert "Posprzątaj skrzynkę z reklam." in prosba
    assert "WYNIK: udany" in prosba
    assert "WYNIK: nieudany" in prosba


def test_sesja_udana_przy_kodzie_0_i_linii_wyniku(baza: Baza) -> None:
    """S19: kod 0, linia »WYNIK: udany« i brak zablokowanych kroków dają przebieg udany."""
    a = _skill(baza)
    p = _polecenia(a, WynikPolecenia(0, _json("Usunięto 12 reklam.\nWYNIK: udany"), ""))
    assert uruchom_automat(baza, p, StalyZegar(TERAZ), "s1", GODZINA).wynik == "udany"
    przebieg = _ostatni(baza, "s1")
    assert (przebieg.wynik, przebieg.powod) == ("udany", None)
    assert przebieg.koniec_wydruku == "Usunięto 12 reklam.\nWYNIK: udany"


def test_sesja_z_kodem_bledu_ma_blad_z_powodem(baza: Baza) -> None:
    """S19: kod wyjścia różny od 0 daje błąd z powodem, nawet przy linii »udany«."""
    a = _skill(baza)
    p = _polecenia(a, WynikPolecenia(1, _json("WYNIK: udany"), "błąd API"))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "s1", GODZINA)
    przebieg = _ostatni(baza, "s1")
    assert (przebieg.wynik, przebieg.kod, przebieg.powod) == ("blad", 1, "kod wyjścia 1")


def test_sesja_bez_linii_wyniku_ma_blad_z_powodem(baza: Baza) -> None:
    """S19: sesja zakończona zerem bez potwierdzenia ma błąd z powodem."""
    a = _skill(baza)
    p = _polecenia(a, WynikPolecenia(0, _json("Gotowe, chyba."), ""))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "s1", GODZINA)
    przebieg = _ostatni(baza, "s1")
    assert (przebieg.wynik, przebieg.powod) == ("blad", "brak linii wyniku")


def test_sesja_nieudana_podaje_powod_z_linii_wyniku(baza: Baza) -> None:
    """S19: linia »WYNIK: nieudany — powód« daje błąd z tym powodem."""
    a = _skill(baza)
    tekst = "Próbowałem.\n**WYNIK: nieudany — brak dostępu do skrzynki**"
    p = _polecenia(a, WynikPolecenia(0, _json(tekst), ""))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "s1", GODZINA)
    przebieg = _ostatni(baza, "s1")
    assert (przebieg.wynik, przebieg.powod) == ("blad", "brak dostępu do skrzynki")


def test_sesja_z_wydrukiem_nie_json_ma_blad(baza: Baza) -> None:
    """S19: nieczytelny wydruk sesji to brak potwierdzenia."""
    a = _skill(baza)
    p = _polecenia(a, WynikPolecenia(0, "coś nie tak", ""))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "s1", GODZINA)
    assert _ostatni(baza, "s1").powod == "brak linii wyniku"


def test_zablokowany_krok_daje_brak_zgody(baza: Baza) -> None:
    """S20: krok zablokowany przez poziom zgody daje wynik zablokowany »brak zgody na …«."""
    a = _skill(baza)
    wydruk = _json("Nie mogłem wysłać.\nWYNIK: udany", ["Bash", "WebFetch", "Bash"])
    p = _polecenia(a, WynikPolecenia(0, wydruk, ""))
    assert uruchom_automat(baza, p, StalyZegar(TERAZ), "s1", GODZINA).wynik == "zablokowany"
    przebieg = _ostatni(baza, "s1")
    assert przebieg.wynik == "zablokowany"
    assert przebieg.powod == "brak zgody na Bash, WebFetch"


def test_limit_czasu_zabija_proces_i_zapisuje_blad(baza: Baza) -> None:
    a = _skrypt(baza)
    p = _powloka(a, WynikPolecenia(-9, "w trakcie\n", "", przekroczony_czas=True))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "a1", 120.0)
    assert p.limity == [120.0]
    przebieg = _ostatni(baza, "a1")
    assert (przebieg.wynik, przebieg.powod) == ("blad", "przekroczony czas")
    assert przebieg.koniec_wydruku == "w trakcie"


def test_limit_czasu_sesji_agenta(baza: Baza) -> None:
    a = _skill(baza)
    p = _polecenia(a, WynikPolecenia(-9, "", "", przekroczony_czas=True))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "s1", GODZINA)
    assert _ostatni(baza, "s1").powod == "przekroczony czas"


def test_start_z_dziennika_sprzed_2_minut_nie_blokuje_nakladki(baza: Baza) -> None:
    """S16: start odczytany z dziennika crona (bez końca) nie blokuje przebiegu nakładki."""
    a = _skrypt(baza)
    baza.dopisz_przebiegi([Przebieg("a1", TERAZ - timedelta(minutes=2), "ruszyl")])
    p = _powloka(a, WynikPolecenia(0, "ok\n", ""))
    zwrot = uruchom_automat(baza, p, StalyZegar(TERAZ), "a1", GODZINA)
    assert zwrot.wynik == "udany"
    assert p.wywolania == [polecenie_powloki(a.polecenie)]
    przebiegi = baza.przebiegi("a1")
    assert [(x.wynik, x.pochodzenie) for x in przebiegi] == [
        ("ruszyl", "zrodlo"),
        ("udany", "nakladka"),
    ]


def test_nakladanie_pomija_nowy_przebieg(baza: Baza) -> None:
    """Przebieg nakładki bez końca sprzed 2 minut pomija kolejny start z wynikiem »pominiety«."""
    a = _skrypt(baza)
    baza.dodaj_przebieg(
        Przebieg("a1", TERAZ - timedelta(minutes=2), "ruszyl", pochodzenie="nakladka")
    )
    p = _powloka(a, WynikPolecenia(0, "", ""))
    zwrot = uruchom_automat(baza, p, StalyZegar(TERAZ), "a1", GODZINA)
    assert p.wywolania == []
    assert (zwrot.wynik, zwrot.powod) == ("pominiety", "pominięty, poprzedni trwa")
    przebiegi = baza.przebiegi("a1")
    assert len(przebiegi) == 2
    assert przebiegi[-1].koniec == TERAZ
    assert (przebiegi[-1].wynik, przebiegi[-1].powod) == ("pominiety", "pominięty, poprzedni trwa")
    assert przebiegi[-1].pochodzenie == "nakladka"
    assert przebiegi[0].wynik == "ruszyl"


def test_porzucony_przebieg_starszy_niz_limit_nie_blokuje(baza: Baza) -> None:
    """Przebieg nakładki bez końca starszy niż limit nie blokuje nowego startu."""
    a = _skrypt(baza)
    baza.dodaj_przebieg(
        Przebieg("a1", TERAZ - timedelta(hours=2), "ruszyl", pochodzenie="nakladka")
    )
    p = _powloka(a, WynikPolecenia(0, "", ""))
    assert uruchom_automat(baza, p, StalyZegar(TERAZ), "a1", GODZINA).wynik == "udany"


def test_zakonczony_przebieg_nie_blokuje(baza: Baza) -> None:
    a = _skrypt(baza)
    p = _powloka(a, WynikPolecenia(0, "", ""))
    uruchom_automat(baza, p, StalyZegar(TERAZ), "a1", GODZINA)
    uruchom_automat(baza, p, StalyZegar(TERAZ + timedelta(minutes=1)), "a1", GODZINA)
    assert [x.wynik for x in baza.przebiegi("a1")] == ["udany", "udany"]


def test_nieznany_automat(baza: Baza) -> None:
    zwrot = uruchom_automat(baza, UdawanePolecenia(), StalyZegar(TERAZ), "brak", GODZINA)
    assert zwrot.wynik == "blad"
    assert zwrot.powod == "nie ma automatu brak"


def test_polecenie_powloki_na_kazdym_systemie() -> None:
    assert polecenie_powloki("a && b", "posix") == ["sh", "-c", "a && b"]
    assert polecenie_powloki("a && b", "nt") == ["cmd", "/c", "a && b"]
