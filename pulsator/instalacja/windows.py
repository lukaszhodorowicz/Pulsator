"""Windows: zadanie Harmonogramu uruchamiane przy starcie systemu, bez czekania na logowanie."""

import os
from pathlib import Path
from xml.sax.saxutils import escape

from pulsator.baza import Baza
from pulsator.instalacja import Czekaj, Kontekst, wymagaj
from pulsator.system import Polecenia

ZADANIE = "Pulsator"
RADA = "Otwórz wiersz poleceń jako administrator i powtórz: pulsator zainstaluj"


def _argument(tekst: str) -> str:
    """Argument wiersza poleceń Windows: w cudzysłowie, gdy ma spację albo cudzysłów."""
    if tekst and not any(z in tekst for z in ' \t"'):
        return tekst
    return '"' + tekst.replace('"', '\\"') + '"'


def plik_zadania(kontekst: Kontekst) -> Path:
    return kontekst.dane / "zadanie-pulsator.xml"


def tresc_zadania(kontekst: Kontekst) -> str:
    """Wyzwalacz startu systemu, logowanie S4U (bez hasła i bez sesji), bez limitu czasu."""
    program, *argumenty = kontekst.polecenie_uslugi()
    opis = (
        "Pulsator: zbieracz automatów w tle"
        if kontekst.tylko_zbieracz
        else "Pulsator: panel automatów w tle"
    )
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{opis}</Description>
  </RegistrationInfo>
  <Triggers>
    <BootTrigger>
      <Enabled>true</Enabled>
    </BootTrigger>
  </Triggers>
  <Principals>
    <Principal id="Autor">
      <UserId>{escape(kontekst.uzytkownik)}</UserId>
      <LogonType>S4U</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>999</Count>
    </RestartOnFailure>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Autor">
    <Exec>
      <Command>{escape(program)}</Command>
      <Arguments>{escape(" ".join(_argument(a) for a in argumenty))}</Arguments>
      <WorkingDirectory>{escape(str(kontekst.dane))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def zainstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza, czekaj: Czekaj) -> str:
    """Zakłada (albo podmienia) zadanie z pliku XML, zatrzymuje stare i uruchamia je od nowa."""
    plik = plik_zadania(kontekst)
    plik.parent.mkdir(parents=True, exist_ok=True)
    plik.write_text(tresc_zadania(kontekst), encoding="utf-16")
    try:
        wymagaj(polecenia, ["schtasks", "/Create", "/TN", ZADANIE, "/XML", str(plik), "/F"], RADA)
    finally:
        os.remove(plik)
    polecenia.uruchom(["schtasks", "/End", "/TN", ZADANIE])
    wymagaj(polecenia, ["schtasks", "/Run", "/TN", ZADANIE])
    return f"zadanie Harmonogramu {ZADANIE}"


def odinstaluj(kontekst: Kontekst, polecenia: Polecenia, baza: Baza) -> None:
    polecenia.uruchom(["schtasks", "/End", "/TN", ZADANIE])
    wymagaj(polecenia, ["schtasks", "/Delete", "/TN", ZADANIE, "/F"], RADA)
