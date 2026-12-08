# Zasady pracy nad Pulsatorem

Wymagania i lista skutków (S1..S38): `docs/wymagania.md`. Wzór wyglądu i zachowania panelu: bieżący panel i zrzuty w `docs/zrzuty/` (robią je skrypty `skrypty/zrzut_*.py`).

1. **Krótkie pliki z opisem.** Plik z logiką (`*.py` w `pulsator/` i `tests/`) ma najwyżej 300 linii i zaczyna się jednozdaniowym opisem (docstring modułu).
   Sprawdzenie: `wc -l pulsator/**/*.py tests/*.py` nie pokazuje pliku ponad 300 linii, a pierwsza linia każdego pliku to docstring.
2. **Nazwy po polsku bez polskich znaków.** Nazwy w kodzie (moduły, klasy, funkcje, zmienne, klucze danych) są po polsku i bez znaków ą, ć, ę, ł, ń, ó, ś, ź, ż.
   Sprawdzenie: `grep -nP '[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]' pulsator tests -r` trafia tylko w napisy, komentarze i docstringi, nie w nazwy.
3. **System tylko przez `pulsator/system`.** Każdy dostęp do systemu (crontab, systemctl, journalctl, launchctl, schtasks, claude) idzie przez interfejs `Polecenia` (uruchom polecenie, zwróć kod, wyjście, błąd). W testach używasz `UdawanePolecenia`; testy nie wołają prawdziwych poleceń. Strażnik testów (`tests/straznik_systemu.py`, zakładany w `tests/conftest.py`) daje tymczasowy HOME, `pulsator` z testowanego kodu i atrapy systemctl, crontab, ssh itd. na początku PATH; każde ich wywołanie oblewa cały przebieg testów.
   Sprawdzenie: `grep -rn 'subprocess\|os.system\|os.popen' pulsator` trafia tylko w `pulsator/system/`.
4. **Czas tylko z `pulsator/zegar.py`.** Bieżący czas bierzesz z `Zegar` (w testach `StalyZegar`); nigdzie indziej `datetime.now`, `time.time` ani `date.today`.
   Sprawdzenie: `grep -rn 'datetime.now\|time.time\|date.today' pulsator` trafia tylko w `pulsator/zegar.py`.
5. **Napisy panelu tylko w `pulsator/napisy/pl.json` i `pulsator/napisy/en.json`.** Tekst widoczny w panelu nie jest wpisany w kod ani szablon, tylko brany z tych plików; nowy napis ma klucz w obu (te same pola `{...}`). Słownik grup jest w `grupy-pl.json` i `grupy-en.json`.
   Sprawdzenie: nowy napis panelu w przeglądzie zmiany ma swój klucz w `pl.json` i `en.json`, kod panelu odwołuje się do klucza, a `tests/test_jezyk.py` pilnuje tego samego zbioru kluczy i pól.
6. **Cudzych automatów nie zmieniasz bez kliknięcia.** Pulsator nie zmienia automatu, którego nie założył (zrodlo inne niż `pulsator`), dopóki użytkownik nie kliknie przycisku w panelu („Śledź wynik”, „Wstrzymaj” itp.).
   Sprawdzenie: test z `UdawanePolecenia` pokazuje, że bez kliknięcia nie pada żadne polecenie zapisu (np. `crontab -`, `systemctl edit`).
7. **Każdy skutek ma test.** Każde zachowanie z listy skutków w `docs/wymagania.md` ma test, który je sprawdza; nazwa albo docstring testu podaje numer skutku (np. `S16`).
   Sprawdzenie: `grep -rn 'S16' tests` znajduje test dla skutku zaimplementowanego w zmianie.
8. **Sprawdzenie projektu.** Zmianę uznajesz za gotową, gdy `sh skrypty/sprawdz.sh` kończy się kodem 0 (ruff check, ruff format --check, pyright, pytest).
   Sprawdzenie: `sh skrypty/sprawdz.sh; echo $?` wypisuje 0.
