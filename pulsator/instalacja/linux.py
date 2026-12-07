"""Linux: usługa użytkownika systemd z panelem i włączony linger, żeby panel ruszał z maszyną."""

import os
from pathlib import Path

from pulsator.baza import Baza
from pulsator.instalacja import Czekaj, Kontekst, wymagaj
from pulsator.system import Polecenia

JEDNOSTKA = "pulsator.service"
SYSTEMCTL = ["systemctl", "--user"]
RADA_SZYNY = (
    "Menedżer użytkownika systemd nie odpowiada. Uruchom: sudo loginctl enable-linger {kto}"
    " i powtórz instalację."
)
KLUCZ_LINGER = "instalacja_linger_wlaczyl_pulsator"


def plik_jednostki(kontekst: Kontekst) -> Path:
    konfiguracja = kontekst.srodowisko.get("XDG_CONFIG_HOME")
    katalog = Path(konfiguracja) if konfiguracja else kontekst.dom / ".config"
    return katalog / "systemd" / "user" / JEDNOSTKA


def _cudzyslow(tekst: str) -> str:
    """Słowo w cudzysłowie systemd; % podwojony, żeby systemd nie brał go za specyfikator."""
    tekst = tekst.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{tekst}"'


def tresc_jednostki(kontekst: Kontekst) -> str:
    """Usługa Pulsatora (panelu albo samego zbieracza): rusza z menedżerem użytkownika."""
    srodowisko = "".join(
        f"Environment={_cudzyslow(f'{k}={v}')}\n" for k, v in sorted(kontekst.srodowisko.items())
    )
    polecenie = " ".join(_cudzyslow(s) for s in kontekst.polecenie_uslugi())
    opis = (
        "Pulsator: zbieracz automatów w tle"
        if kontekst.tylko_zbieracz
        else "Pulsator: panel automatów w tle"
    )
    return (
        "[Unit]\n"
        f"Description={opis}\n"
        "After=network-online.target\n"
        "Wants=network-online.target\n"
        "\n"
        "[Service]\n"
        f"{srodowisko}"
        f"ExecStart={polecenie}\n"
        "Restart=on-failure\n"
        "RestartSec=5\n"
        "\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def systemctl(kontekst: Kontekst) -> list[str]:
    """systemctl --user; sesja SSH bez XDG_RUNTIME_DIR dostaje go, gdy /run/user/<uid> istnieje."""
    katalog = kontekst.katalog_sesji
    if katalog is not None and katalog.is_dir():
        return ["env", f"XDG_RUNTIME_DIR={katalog}", *SYSTEMCTL]
    return list(SYSTEMCTL)


def _linger_wlaczony(kontekst: Kontekst, polecenia: Polecenia) -> bool:
    wynik = polecenia.uruchom(
        ["loginctl", "show-user", kontekst.uzytkownik, "--property=Linger", "--value"]
    )
    return wynik.kod == 0 and wynik.wyjscie.strip() == "yes"


def _ustaw(baza: Baza, klucz: str, wartosc: str | None) -> None:
    with baza.polaczenie:
        if wartosc is None:
            baza.polaczenie.execute("DELETE FROM ustawienia WHERE klucz = ?", (klucz,))
        else:
            baza.polaczenie.execute(
                "INSERT OR REPLACE INTO ustawienia (klucz, wartosc) VALUES (?, ?)",
                (klucz, wartosc),
            )


def zainstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza, czekaj: Czekaj) -> str:
    """Linger przed usługą: bez niego menedżer użytkownika nie rusza przed zalogowaniem (S35)."""
    if not _linger_wlaczony(kontekst, polecenia):
        wymagaj(
            polecenia,
            ["loginctl", "enable-linger", kontekst.uzytkownik],
            f"Uruchom: sudo loginctl enable-linger {kontekst.uzytkownik} i powtórz instalację.",
        )
        _ustaw(baza, KLUCZ_LINGER, "1")
    plik = plik_jednostki(kontekst)
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(tresc_jednostki(kontekst), encoding="utf-8")
    polecenie = systemctl(kontekst)  # po lingerze: dopiero on zakłada /run/user/<uid>
    rada = RADA_SZYNY.replace("{kto}", kontekst.uzytkownik)
    wymagaj(polecenia, [*polecenie, "daemon-reload"], rada)
    wymagaj(polecenia, [*polecenie, "enable", JEDNOSTKA], rada)
    wymagaj(polecenia, [*polecenie, "restart", JEDNOSTKA], rada)
    return str(plik)


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    """Zatrzymuje i usuwa usługę; linger wyłącza tylko, jeśli włączył go Pulsator."""
    polecenie = systemctl(kontekst)
    polecenia.uruchom([*polecenie, "disable", "--now", JEDNOSTKA])
    plik = plik_jednostki(kontekst)
    if plik.exists():
        os.remove(plik)
    polecenia.uruchom([*polecenie, "daemon-reload"])
    if baza.ustawienie(KLUCZ_LINGER):
        wymagaj(polecenia, ["loginctl", "disable-linger", kontekst.uzytkownik])
        _ustaw(baza, KLUCZ_LINGER, None)
