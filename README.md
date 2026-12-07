# Pulsator

Pulsator pokazuje w jednym panelu w przeglądarce wszystkie automaty, które chodzą na Twoim komputerze w tle (cron, systemd, launchd, Harmonogram zadań Windows). Pozwala też zakładać nowe automaty ze skilli Claude Code.

## Instalacja

Potrzebujesz [uv](https://docs.astral.sh/uv/getting-started/installation/). Pulsator instaluje się jednym poleceniem, takim samym na Linuksie, Macu i Windowsie:

```sh
uv tool install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator zainstaluj
```

Zamiast uv możesz użyć pipx: `pipx install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator zainstaluj`.

Przy pierwszej instalacji `pulsator zainstaluj` pyta o hasło panelu (zmienisz je później poleceniem `pulsator haslo`); tym hasłem logujesz się do panelu. Potem panel otwiera się z każdego urządzenia w Twojej sieci pod adresem `http://<adres komputera>:8790`. Inny port ustawisz poleceniem `pulsator zainstaluj --port 9000`.

Pulsator startuje razem z komputerem:

- **Linux:** usługa użytkownika systemd `pulsator.service`. Instalacja włącza `loginctl enable-linger`, dzięki czemu panel działa po restarcie, zanim ktokolwiek się zaloguje. Jeśli system odmówi, uruchom `sudo loginctl enable-linger $USER` i powtórz `pulsator zainstaluj`.
- **Mac:** agent `~/Library/LaunchAgents/pl.pulsator.panel.plist`. Startuje przy starcie sesji i wraca, gdy panel padnie.
- **Windows:** zadanie `Pulsator` w Harmonogramie zadań, uruchamiane przy starcie systemu bez logowania. Zakłada je tylko wiersz poleceń otwarty jako administrator.

Instalację możesz powtórzyć: zastępuje poprzednią usługę i zostawia hasło.

Instalacja przez SSH na innym komputerze: `pulsator zainstaluj --zdalny`. Nie pyta o hasło (losuje je i zapisuje sam skrót; własne ustawisz poleceniem `pulsator haslo`), panel słucha tylko na `127.0.0.1`, a ostatnia linia wydruku to JSON z wersją, commitem, systemem i maszyną.

## Aktualizacja

```sh
uv tool upgrade pulsator && pulsator zainstaluj
```

Zamiast uv możesz użyć pipx: `pipx upgrade pulsator && pulsator zainstaluj`.

Ponowna instalacja uruchamia panel od nowa na nowej wersji, zostawia hasło i historię, a panel po starcie sam naprawia wpisy crontaba założone przez starsze wersje.

Po aktualizacji commit w pasku na dole panelu (i na stronie logowania) ma się zmienić na nowy; tę samą wersję wypisuje `pulsator --version`.

## Odinstalowanie

```sh
pulsator odinstaluj
uv tool uninstall pulsator
```

`pulsator odinstaluj` zatrzymuje panel i usuwa autostart. Wyłącza też linger, jeśli włączyła go instalacja. Baza z historią przebiegów i hasło zostają w katalogu danych (`~/.local/share/pulsator` albo `%APPDATA%\pulsator`).

## Dla programistów

Sprawdzenie projektu: `sh skrypty/sprawdz.sh`. Zasady pracy: `AGENTS.md`, wymagania: `docs/wymagania.md`.
