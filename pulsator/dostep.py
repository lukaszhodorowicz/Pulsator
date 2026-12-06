"""Hasło panelu (skrót w pliku ustawień), podpisane sesje, tokeny CSRF i przerwa po złym haśle."""

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pulsator.baza import domyslna_sciezka
from pulsator.zegar import Zegar

DOMYSLNY_HOST = "0.0.0.0"
DOMYSLNY_PORT = 8790
PLIK_USTAWIEN = "ustawienia.json"
CZAS_SESJI = timedelta(days=30)
LIMIT_ZLYCH = 5
OKNO_ZLYCH = timedelta(minutes=1)
PRZERWA = timedelta(minutes=1)
MIN_DLUGOSC_HASLA = 8
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1

WynikHasla = Literal["ok", "zle", "przerwa"]


class BrakHasla(Exception):
    """Hasło panelu nie jest ustawione; panel nie może wystartować."""


def sciezka_ustawien(katalog: Path | None = None) -> Path:
    """Plik ustawień w katalogu danych Pulsatora, obok bazy."""
    return (katalog or domyslna_sciezka().parent) / PLIK_USTAWIEN


def wczytaj_ustawienia(sciezka: Path | None = None) -> dict[str, Any]:
    plik = sciezka or sciezka_ustawien()
    if not plik.exists():
        return {}
    dane = json.loads(plik.read_text(encoding="utf-8") or "{}")
    return dane if isinstance(dane, dict) else {}


def ma_haslo(sciezka: Path | None = None) -> bool:
    """Prawda, gdy w pliku ustawień jest zapisany skrót hasła i klucz sesji."""
    dane = wczytaj_ustawienia(sciezka)
    skrot, klucz = dane.get("haslo_skrot"), dane.get("klucz_sesji")
    return isinstance(skrot, str) and isinstance(klucz, str) and bool(skrot) and bool(klucz)


def skrot_hasla(haslo: str, sol: bytes | None = None) -> str:
    """Skrót scrypt w postaci scrypt$n$r$p$sol$skrot; samego hasła nigdzie nie zapisujemy."""
    sol = sol if sol is not None else secrets.token_bytes(16)
    skrot = hashlib.scrypt(
        haslo.encode("utf-8"), salt=sol, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${sol.hex()}${skrot.hex()}"


def haslo_pasuje(haslo: str, zapisany: str) -> bool:
    try:
        nazwa, n, r, p, sol, skrot = zapisany.split("$")
        if nazwa != "scrypt":
            return False
        policzony = hashlib.scrypt(
            haslo.encode("utf-8"),
            salt=bytes.fromhex(sol),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(skrot)),
        )
    except ValueError:
        return False
    return hmac.compare_digest(policzony.hex(), skrot)


def ustaw_haslo(haslo: str, sciezka: Path | None = None) -> Path:
    """Zapisuje skrót hasła i nowy klucz sesji (stare sesje wygasają); reszta ustawień zostaje."""
    if len(haslo) < MIN_DLUGOSC_HASLA:
        raise ValueError(f"hasło musi mieć co najmniej {MIN_DLUGOSC_HASLA} znaków")
    plik = sciezka or sciezka_ustawien()
    plik.parent.mkdir(parents=True, exist_ok=True)
    dane = wczytaj_ustawienia(plik)
    dane["haslo_skrot"] = skrot_hasla(haslo)
    dane["klucz_sesji"] = secrets.token_hex(32)
    tymczasowy = plik.with_suffix(".tmp")
    deskryptor = os.open(tymczasowy, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(deskryptor, "w", encoding="utf-8") as wyjscie:
        json.dump(dane, wyjscie, ensure_ascii=False, indent=2)
    os.replace(tymczasowy, plik)
    return plik


@dataclass
class Dostep:
    """Stan ochrony panelu: skrót hasła, klucz podpisu i licznik złych prób na adres."""

    skrot: str
    klucz: bytes
    zegar: Zegar
    zle_proby: dict[str, list[datetime]] = field(default_factory=dict)
    blokady: dict[str, datetime] = field(default_factory=dict)

    @classmethod
    def z_pliku(cls, zegar: Zegar, sciezka: Path | None = None) -> "Dostep":
        dane = wczytaj_ustawienia(sciezka)
        skrot, klucz = dane.get("haslo_skrot"), dane.get("klucz_sesji")
        if not isinstance(skrot, str) or not isinstance(klucz, str) or not skrot or not klucz:
            raise BrakHasla("brak hasła panelu")
        return cls(skrot=skrot, klucz=bytes.fromhex(klucz), zegar=zegar)

    def _podpis(self, tresc: str) -> str:
        return hmac.new(self.klucz, tresc.encode("utf-8"), hashlib.sha256).hexdigest()

    def nowa_sesja(self) -> str:
        wygasa = int((self.zegar.teraz() + CZAS_SESJI).timestamp())
        tresc = f"{wygasa}.{secrets.token_hex(16)}"
        return f"{tresc}.{self._podpis(tresc)}"

    def sesja_wazna(self, sesja: str | None) -> bool:
        if not sesja or sesja.count(".") != 2:
            return False
        tresc, _, podpis = sesja.rpartition(".")
        if not hmac.compare_digest(self._podpis(tresc), podpis):
            return False
        wygasa = tresc.split(".")[0]
        return wygasa.isdigit() and int(wygasa) > self.zegar.teraz().timestamp()

    def token_csrf(self, sesja: str) -> str:
        return self._podpis(f"csrf:{sesja}")

    def csrf_pasuje(self, sesja: str, token: str | None) -> bool:
        return bool(token) and hmac.compare_digest(self.token_csrf(sesja), token or "")

    def sprawdz_haslo(self, adres: str, haslo: str) -> WynikHasla:
        """Po LIMIT_ZLYCH złych hasłach w OKNO_ZLYCH adres czeka PRZERWA, nawet z dobrym hasłem."""
        teraz = self.zegar.teraz()
        if adres in self.blokady:
            if teraz < self.blokady[adres]:
                return "przerwa"
            del self.blokady[adres]
        if haslo_pasuje(haslo, self.skrot):
            self.zle_proby.pop(adres, None)
            return "ok"
        proby = [p for p in self.zle_proby.get(adres, []) if teraz - p < OKNO_ZLYCH] + [teraz]
        self.zle_proby[adres] = proby
        if len(proby) >= LIMIT_ZLYCH:
            self.blokady[adres] = teraz + PRZERWA
            self.zle_proby.pop(adres, None)
            return "przerwa"
        return "zle"
