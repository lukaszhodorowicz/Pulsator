"""Co trwa teraz (GET /api/trwa): przebiegi nakładki bez końca i automaty pracujące w systemie."""

import asyncio
import logging
import platform
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from pulsator.baza import Baza
from pulsator.model import Automat
from pulsator.nakladka import limit_s
from pulsator.schemat import iso_utc
from pulsator.system import Polecenia
from pulsator.zegar import Zegar
from pulsator.zrodla.harmonogram_windows import ZrodloHarmonogramWindows
from pulsator.zrodla.trwajace import Trwajace, trwajace_launchd, trwajace_systemd

# Odpowiedź ma przyjść poniżej 50 ms: tyle najwyżej czekam na odczyt systemu. Wolniejszy odczyt
# (schtasks na Windowsie) kończy się w tle, a odpowiedź dostaje poprzedni znany stan.
BUDZET_S = 0.03
ZRODLA_SYSTEMU = ("systemd", "launchd", "harmonogram")
log = logging.getLogger(__name__)

_TRWAJACE = (
    "SELECT p.automat_id AS id, MAX(p.start) AS start FROM automat a"
    " JOIN przebieg p ON p.automat_id = a.id AND p.start >= ?"
    " WHERE p.pochodzenie = 'nakladka' AND p.wynik = 'ruszyl' AND p.koniec IS NULL"
)


def trwajace_nakladki(
    baza: Baza, teraz: datetime, automat_id: str | None = None
) -> dict[str, datetime]:
    """Automaty z przebiegiem nakładki bez końca, młodszym niż limit czasu przebiegu.

    Automat z crona bez śledzenia nie ma nakładki, więc tu nie trafia: jego koniec jest nieznany.
    Przebieg starszy niż limit to nakładka, która padła bez zapisu końca.
    """
    parametry = [iso_utc(teraz - timedelta(seconds=limit_s(baza)))]
    zapytanie = _TRWAJACE
    if automat_id is not None:
        zapytanie += " AND a.id = ?"
        parametry.append(automat_id)
    wiersze = baza.polaczenie.execute(zapytanie + " GROUP BY p.automat_id", parametry)
    return {str(w["id"]): datetime.fromisoformat(w["start"]) for w in wiersze}


def _pozycja(automat: Automat, od: datetime | None) -> dict[str, Any]:
    return {
        "id": automat.id,
        "nazwa": automat.nazwa,
        "od": od.isoformat() if od else None,
        "agent": bool(automat.skill),
    }


@dataclass
class CzujnikTrwania:
    """Składa listę trwających automatów; odczyt systemu idzie w wątku z budżetem czasu."""

    baza: Baza
    polecenia: Polecenia
    zegar: Zegar
    budzet_s: float | None = None
    _systemowe: Trwajace = field(default_factory=dict)
    _pierwszy_raz: dict[str, datetime] = field(default_factory=dict)
    _odczyt: "asyncio.Future[None] | None" = None
    _windows: ZrodloHarmonogramWindows | None = None

    def _odczytaj(self, automaty: list[Automat], teraz: datetime) -> None:
        """Pyta systemd, launchd i Harmonogram o automaty tych źródeł, które są w bazie."""
        try:
            po_zrodle: dict[str, list[Automat]] = {}
            for a in automaty:
                po_zrodle.setdefault(a.zrodlo, []).append(a)
            wynik: Trwajace = {}
            if "systemd" in po_zrodle:
                wynik |= trwajace_systemd(self.polecenia, po_zrodle["systemd"])
            if "launchd" in po_zrodle:
                wynik |= trwajace_launchd(self.polecenia, po_zrodle["launchd"], teraz)
            if "harmonogram" in po_zrodle:
                if self._windows is None:
                    self._windows = ZrodloHarmonogramWindows(self.polecenia, platform.node())
                znane = {a.id for a in po_zrodle["harmonogram"]}
                wynik |= {i: od for i, od in self._windows.trwajace().items() if i in znane}
            # Bez znanej chwili startu liczę od pierwszego odczytu, w którym automat pracował.
            self._pierwszy_raz = {i: self._pierwszy_raz.get(i, teraz) for i in wynik}
            self._systemowe = {i: od or self._pierwszy_raz[i] for i, od in wynik.items()}
        except Exception:
            log.exception("odczyt trwających automatów z systemu zawiódł")

    async def _stan_systemu(self, automaty: list[Automat], teraz: datetime) -> Trwajace:
        if not automaty:
            self._systemowe = {}
            return {}
        if self._odczyt is None or self._odczyt.done():
            self._odczyt = asyncio.ensure_future(asyncio.to_thread(self._odczytaj, automaty, teraz))
        await asyncio.wait({self._odczyt}, timeout=self.budzet_s or BUDZET_S)
        return self._systemowe

    async def trwajace(self) -> dict[str, Any]:
        """Trwające automaty od najdawniej pracującego; schowanych panel nie pokazuje."""
        teraz = self.zegar.teraz()
        automaty = {a.id: a for a in self.baza.automaty() if not a.schowany}
        systemowe = [a for a in automaty.values() if a.zrodlo in ZRODLA_SYSTEMU]
        od: Trwajace = dict(await self._stan_systemu(systemowe, teraz))
        od.update(trwajace_nakladki(self.baza, teraz))
        lista = [_pozycja(automaty[i], chwila) for i, chwila in od.items() if i in automaty]
        lista.sort(key=lambda p: (p["od"] or "", p["nazwa"]))
        return {"teraz": teraz.isoformat(), "trwa": lista}
