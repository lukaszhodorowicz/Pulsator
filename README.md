# Pulsator

Pulsator pokazuje w jednym panelu w przeglądarce wszystkie automaty, które chodzą na Twoim komputerze w tle (cron, systemd, launchd, Harmonogram zadań Windows). Pozwala też zakładać nowe automaty ze skilli Claude Code.

## Instalacja

Potrzebujesz [uv](https://docs.astral.sh/uv/getting-started/installation/). Pulsator instaluje się jednym poleceniem, takim samym na Linuksie, Macu i Windowsie:

```sh
uv tool install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator zainstaluj
```

Zamiast uv możesz użyć pipx: `pipx install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator zainstaluj`.

Przy pierwszej instalacji `pulsator zainstaluj` pyta o hasło panelu (zmienisz je później poleceniem `pulsator haslo`); tym hasłem logujesz się do panelu. Potem panel otwiera się z każdego urządzenia w Twojej sieci pod adresem `http://<adres komputera>:8790`. Inny port ustawisz poleceniem `pulsator zainstaluj --port 9000`. Gdy port jest zajęty przez inny program, instalacja kończy się błędem i mówi, co go trzyma. Instalacja czeka do 30 s, aż usługa ruszy i zbierze pierwsze dane; jeśli nie ruszy, pokazuje ostatnie linie jej dziennika.

Język panelu i komunikatów (polski albo angielski): `pulsator zainstaluj --jezyk pl` albo `--jezyk en` zapisuje go w katalogu danych. Bez flagi pierwsza instalacja zapisuje język systemu (`LC_ALL`, `LC_MESSAGES`, `LANG`; na Windowsie ustawienia regionalne), a kolejna zostawia zapisany. Język zmienisz też przełącznikiem „English · Polski” w stopce panelu, bez restartu. Zmienna `PULSATOR_LANG=pl|en` wygrywa z zapisanym językiem (usługa systemd, launchd i Harmonogramu Windows startuje z flagą `--jezyk-z-danych`, która ją pomija, więc używa zapisanego). Grupa dobrana przy wykryciu automatu zostaje w języku z chwili wykrycia, więc po zmianie języka stara grupa (np. „Inne”) stoi obok nowej („Other”) jako zwykła grupa; przenieś automaty do nowej, jeśli chcesz.

Każde polecenie ma też nazwę angielską, która działa tak samo jak polska: `install` (`zainstaluj`), `uninstall`, `password`, `collect`, `run`, `status`, `job`, `action`, `action-all`, `skills`, `new`, `computer add|list|update|remove`; flagi `--name`, `--uninstall`, `--remote`, `--lang`, `--timeout-min`, `--group`, `--skip`; czynności akcji `run`, `pause`, `resume`, `remove`, `track`, `group`. `pulsator --help` i pomoc podpoleceń wypisują się w bieżącym języku. Pulsator sam zapisuje w crontabie i wysyła przez SSH tylko nazwy polskie, więc starsze instalacje i wpisy działają bez zmian.

Pulsator startuje razem z komputerem:

- **Linux:** usługa użytkownika systemd `pulsator.service`. Instalacja włącza `loginctl enable-linger`, dzięki czemu panel działa po restarcie, zanim ktokolwiek się zaloguje. Jeśli system odmówi, uruchom `sudo loginctl enable-linger $USER` i powtórz `pulsator zainstaluj`.
- **Mac:** agent `~/Library/LaunchAgents/pl.pulsator.panel.plist`. Startuje przy starcie sesji i wraca, gdy panel padnie.
- **Windows:** zadanie `Pulsator` w Harmonogramie zadań, uruchamiane przy starcie systemu bez logowania. Zakłada je tylko wiersz poleceń otwarty jako administrator.

Instalację możesz powtórzyć: zastępuje poprzednią usługę i zostawia hasło.

Instalacja przez SSH na innym komputerze: `pulsator zainstaluj --zdalny`. Zakłada usługę samego zbieracza (`pulsator zbieraj`), bez serwera WWW, bez otwierania żadnego portu i bez pytania o hasło; ostatnia linia wydruku to JSON z wersją, commitem, systemem i maszyną. Komputer dodany przez SSH nie otwiera portu i nie ma własnego panelu — jego automaty ogląda się na komputerze głównym. Aktualizacja komputera z dawną usługą panelu zastępuje ją usługą zbieracza i zwalnia zajmowany wcześniej port.

## Aktualizacja

```sh
uv tool upgrade pulsator && pulsator zainstaluj
```

Zamiast uv możesz użyć pipx: `pipx upgrade pulsator && pulsator zainstaluj`.

Ponowna instalacja uruchamia panel od nowa na nowej wersji, zostawia hasło i historię, a panel po starcie sam naprawia wpisy crontaba założone przez starsze wersje.

Po aktualizacji commit w pasku na dole panelu (i na stronie logowania) ma się zmienić na nowy; tę samą wersję wypisuje `pulsator --version`.

## Wiele komputerów

Jeden Pulsator (komputer główny) może zainstalować Pulsatora na drugim komputerze przez SSH i zapisać go na swojej liście. Tamten Pulsator zbiera automaty i przebiegi u siebie, także gdy komputer główny jest wyłączony; nie otwiera żadnego portu i nie ma własnego panelu — jego automaty ogląda się na komputerze głównym.

Wymaganie: z komputera głównego polecenie `ssh <adres>` łączy się kluczem SSH, bez pytania o hasło. Adres to nazwa z `~/.ssh/config` (np. `vps`) albo `użytkownik@host`; inny port ustawiasz w `~/.ssh/config`. Tamten komputer to Linux albo Mac; nie potrzebuje dostępu do repozytorium Pulsatora, tylko internetu (uv pobiera Pythona i zależności).

```sh
pulsator komputer dodaj <adres> [--nazwa NAZWA]
pulsator komputer lista
pulsator komputer zaktualizuj <nazwa>
pulsator komputer usun <nazwa> [--odinstaluj]
```

- `dodaj` sprawdza połączenie i system, a gdy na tamtym komputerze nie ma uv, instaluje go oficjalnym instalatorem uv i mówi o tym w wydruku. Potem przygotowuje pakiet z tego samego commita, na którym działa komputer główny (swoim dostępem do repozytorium), kopiuje go, instaluje przez `uv tool install --force` i woła tam `pulsator zainstaluj --zdalny --jezyk <język komputera głównego>`. Na końcu sprawdza, że tamten Pulsator zgłasza ten sam commit, pobiera jego stan i zapisuje komputer. Każdy krok wypisuje jedną linię; błąd przerywa i mówi, co zrobić. Ponowne dodanie tego samego adresu instaluje od nowa i nie dubluje wpisu. Własną nazwę komputera (do 40 znaków, bez »/«, np. »Mac w biurze«) podajesz w oknie panelu w polu »Nazwa w panelu« albo przez `--nazwa`; bez niej nazwą jest część adresu po `@`.
- `zaktualizuj` idzie tą samą drogą, gdy commit tamtego komputera różni się od commita komputera głównego. Gdy commit się zgadza, a usługa Pulsatora tam nie działa, zakłada samą usługę od nowa (`pulsator zainstaluj --zdalny`).
- `usun` wypisuje komputer z listy. Z `--odinstaluj` najpierw woła tam `pulsator odinstaluj`; dane i hasło tam zostają.

To samo zrobisz w panelu. Nazwa komputera u góry panelu to przełącznik: lista komputerów z kropką stanu (zielona: połączony, czerwona: brak połączenia od podanej godziny, pomarańczowa: starsza wersja). Wybór przełącza kafle, oś doby, grupy, dzwonek i szczegóły na ten komputer, a przyciski w szczegółach działają na nim; panel pamięta wybór w przeglądarce i pokazuje go w adresie (`?komputer=<nazwa>`). Pod nagłówkiem zdalnego komputera cienka linia mówi, jak stary jest odczyt („Odczyt sprzed 40 s”) albo od kiedy nie ma połączenia. Na końcu listy jest »Dodaj komputer«: okno z adresem SSH, nieobowiązkowym polem »Nazwa w panelu« i przyciskiem »Zainstaluj«, które pokazuje na żywo te same kroki co `pulsator komputer dodaj`. Komputer ze starszą wersją albo z niedziałającą usługą Pulsatora ma na liście przycisk »Zaktualizuj«, a każdy zdalny »Usuń z panelu« (bez odinstalowania tam).

Komputer główny musi być zainstalowany z repozytorium (jak w rozdziale Instalacja) albo działać z jego klonu; Pulsator wgrany przez SSH nie przygotuje pakietu dla kolejnego komputera, jeśli nie zna adresu repozytorium.

## Odinstalowanie

```sh
pulsator odinstaluj
uv tool uninstall pulsator
```

`pulsator odinstaluj` zatrzymuje panel i usuwa autostart. Wyłącza też linger, jeśli włączyła go instalacja. Baza z historią przebiegów i hasło zostają w katalogu danych (`~/.local/share/pulsator` albo `%APPDATA%\pulsator`).

## Dla programistów

Sprawdzenie projektu: `sh skrypty/sprawdz.sh`. Zasady pracy: `AGENTS.md`, wymagania: `docs/wymagania.md`.
