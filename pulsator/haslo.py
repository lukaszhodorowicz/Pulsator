"""Hasło panelu: skrót PBKDF2 w ustawieniach bazy, sprawdzanie i zapis."""

import hashlib
import hmac
import secrets

from pulsator.baza import Baza

KLUCZ_HASLA = "haslo_panelu"
POWTORZENIA = 600_000


def skrot_hasla(haslo: str, powtorzenia: int | None = None) -> str:
    """Zapis `pbkdf2_sha256$powtorzenia$sol$skrot`; samego hasła nigdzie nie trzymamy."""
    powtorzenia = powtorzenia or POWTORZENIA
    sol = secrets.token_hex(16)
    skrot = hashlib.pbkdf2_hmac("sha256", haslo.encode(), bytes.fromhex(sol), powtorzenia)
    return f"pbkdf2_sha256${powtorzenia}${sol}${skrot.hex()}"


def zgodne_haslo(zapis: str, haslo: str) -> bool:
    """Prawda, gdy hasło pasuje do zapisanego skrótu."""
    try:
        rodzaj, powtorzenia, sol, skrot = zapis.split("$")
        policzony = hashlib.pbkdf2_hmac(
            "sha256", haslo.encode(), bytes.fromhex(sol), int(powtorzenia)
        )
    except ValueError:
        return False
    return rodzaj == "pbkdf2_sha256" and hmac.compare_digest(policzony.hex(), skrot)


def ma_haslo(baza: Baza) -> bool:
    return bool(baza.ustawienie(KLUCZ_HASLA))


def zapisz_haslo(baza: Baza, haslo: str, powtorzenia: int | None = None) -> None:
    with baza.polaczenie:
        baza.polaczenie.execute(
            "INSERT OR REPLACE INTO ustawienia (klucz, wartosc) VALUES (?, ?)",
            (KLUCZ_HASLA, skrot_hasla(haslo, powtorzenia)),
        )
