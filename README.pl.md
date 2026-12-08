# Pulsator

**Zobacz, co zrobiły automaty i agenci AI działający według harmonogramu, co pracuje teraz i co ruszy jako następne.**
Pulsator czyta harmonogramy, których już używasz: crona, timery systemd, launchd i Harmonogram zadań Windows. Niczego w nich nie zmienia i pokazuje, które przebiegi się udały, a które nie (przy cronie po włączeniu *Śledź wynik*). O wybranej porze uruchamia też skille Claude Code, czyli gotowe instrukcje dla agenta.

[![CI](https://github.com/lukaszhodorowicz/Pulsator/actions/workflows/ci.yml/badge.svg)](https://github.com/lukaszhodorowicz/Pulsator/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Linux · macOS · Windows](https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-555?style=flat-square)
[![Licencja](https://img.shields.io/github/license/lukaszhodorowicz/Pulsator?style=flat-square)](LICENSE)

[English](README.md) · [Polski](README.pl.md)

![Panel Pulsatora: kafle stanu, oś doby dla każdej grupy i przebiegi każdego automatu](docs/zrzuty/panel-pl.png)

## Po co

Coraz więcej pracy na komputerze dzieje się bez Twojego udziału: cron robi kopię plików, timer wysyła raport, agent AI co noc porządkuje notatki. Gdy któryś z nich się zepsuje, często się o tym nie dowiesz. Cron zapisuje, że zadanie ruszyło, ale nie zapisuje, czy się udało, więc o zepsutej kopii albo nieudanej sesji agenta dowiadujesz się zwykle po kilku dniach i przypadkiem. Usługi monitorujące pomagają dopiero wtedy, gdy przerobisz każdy automat tak, żeby się do nich zgłaszał.

Pulsator nie wymaga przerabiania automatów. Instalujesz go, otwierasz panel i widzisz wpisy crona, timery systemd, agenty launchd i zadania Harmonogramu Windows, ułożone w grupy i na osi doby. Sam niczego nie zmienia. Automat zmieniasz dopiero wtedy, gdy klikniesz przycisk w panelu.

## Co potrafi

- **Sam znajduje automaty.** Czyta crontab, timery i usługi systemd użytkownika, agenty launchd i Harmonogram zadań Windows. Automat, który założysz później w terminalu, pojawi się sam, bez rejestrowania. Pulsator pomija automaty systemu, takie jak timery z pakietów i rotacja logów.
- **Stan na pierwszy rzut oka.** Cztery kafle liczą automaty sprawne, z błędem, spóźnione i bez znanego wyniku. Oś doby dla każdej grupy pokazuje też przebiegi zaplanowane na najbliższe 12 godzin. Każdy automat ma ostatnie przebiegi jako kolorowe słupki, ostatni i następny przebieg oraz odsetek udanych z 7 dni.
- **Prawdziwy wynik automatów z crona.** Cron zapisuje tylko start przebiegu. *Śledź wynik* podmienia wiersz crontaba na wywołanie Pulsatora, które uruchamia oryginalne polecenie. Od tej chwili każdy przebieg zapisuje kod wyjścia, czas trwania i ostatnie linie, które polecenie wypisało; *Śledź wszystkie* robi to jednym kliknięciem dla wszystkich nieśledzonych. Przed każdą zmianą powstaje kopia crontaba, a *Przestań śledzić* przywraca oryginalny wiersz.
- **Teraz pracuje.** Pasek u góry pokazuje z licznikiem czasu trwające przebiegi, także sesje skilli uruchomione przez Pulsatora.
- **Skille Claude Code o wybranej porze.** Wybierasz zainstalowany skill, porę, grupę i poziom zgody (`auto`, `dontAsk`, `acceptEdits` albo `bypassPermissions` z ostrzeżeniem). O tej porze Pulsator uruchamia sesję `claude -p` bez okna, także przy zamkniętym panelu. Sesja, która nie wypisze na końcu linii potwierdzającej sukces, liczy się jako błąd. Gdy poziom zgody zablokuje krok, przebieg podaje powód blokady. Agent AI to w Pulsatorze właśnie taka sesja skilla; wiersz crona, który uruchamia agenta, widać jako zwykły automat.
- **Wiele komputerów, jeden panel.** Dodajesz komputer z Linuksem albo macOS po adresie SSH: Pulsator instaluje się tam sam, a przełącznik w nagłówku pokazuje w panelu automaty tamtego komputera. Komputery zdalne mają tylko zbieracz (program, który co minutę odczytuje harmonogramy), bez serwera WWW i bez otwartego portu.
- **Przyciski.** Uruchom teraz, wstrzymaj i wznów, usuń automat, przeciągnij go do innej grupy.
- **Startuje razem z komputerem.** Usługa użytkownika systemd (działa od włączenia komputera, jeszcze przed logowaniem), agent launchd albo zadanie Harmonogramu Windows. Panel jest chroniony hasłem.
- **Tylko u Ciebie.** Historia leży w pliku SQLite na Twoim komputerze. Pulsator niczego nie wysyła, a panel nie ładuje skryptów ani czcionek z zewnątrz.
- **Po polsku i po angielsku.** Język panelu jest taki jak język systemu; zmienisz go w stopce panelu.

## Czym się różni

- **[Healthchecks](https://github.com/healthchecks/healthchecks) i podobne usługi** czekają, aż każdy automat się do nich zgłosi, więc najpierw przerabiasz każdy automat; za to powiadamiają, gdy zgłoszenie się spóźni. Pulsator czyta harmonogramy, których już używasz, i nie wymaga zmian w automatach.
- **[Cronicle](https://github.com/jhuckaby/Cronicle), [crontab-ui](https://github.com/alseambusher/crontab-ui) i podobne narzędzia** zastępują crona własnym harmonogramem albo edytują crontab za Ciebie. Pulsator korzysta z crona, systemd, launchd i Harmonogramu Windows, których już używasz, a crontab zmienia tylko wtedy, gdy włączysz *Śledź wynik*.

Czego jeszcze nie ma: powiadomień poza panelem (mail, komunikator). Błędy widać na kaflach panelu i w liście Zdarzenia pod dzwonkiem w nagłówku.

## Wymagania

- Linux, macOS albo Windows. Wersja na Windowsa jest nowsza i mniej sprawdzona w prawdziwym użyciu niż na Linuksie i macOS.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) albo [pipx](https://pipx.pypa.io/stable/). uv sam pobierze Pythona 3.12, jeśli go nie masz.
- Do skilli o wybranej porze: [Claude Code](https://code.claude.com/docs/en/overview) zalogowany na tym komputerze.
- Do komputerów zdalnych: polecenie `ssh <adres>` z komputera głównego (tego z panelem) łączy się kluczem, bez pytania o hasło.

## Instalacja

```sh
uv tool install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator zainstaluj
```

Przez pipx: `pipx install git+https://github.com/lukaszhodorowicz/Pulsator && pulsator zainstaluj`.

`pulsator zainstaluj` pyta o hasło panelu, ustawia start Pulsatora razem z komputerem i czeka, aż skończy się pierwsze zbieranie. Potem otwierasz `http://<adres komputera>:8790` na dowolnym urządzeniu w swojej sieci i logujesz się.

- `--port 9000` ustawia inny port. Gdy port jest zajęty, instalacja się zatrzymuje i mówi, który program go trzyma.
- `--host 127.0.0.1` zostawia panel tylko na tym komputerze.
- `--jezyk pl` albo `--jezyk en` ustawia język.
- Na Windowsie uruchom polecenie w wierszu poleceń otwartym jako administrator.

Gdy uruchomisz `pulsator zainstaluj` drugi raz, polecenie zastąpi usługę, a hasło i historię zostawi. Hasło zmienisz poleceniem `pulsator haslo`.

## Pierwsze kroki

1. Otwórz panel. Pulsator pokazuje znalezione automaty w grupach dobranych po nazwie i poleceniu (Poczta, Kopie, Synchronizacja i tak dalej). Automat przeciągniesz do innej grupy.
2. Automaty z crona pokazują, kiedy ruszyły, ale nie, jak się skończyły. Kliknij **Śledź wszystkie** w nagłówku albo **Śledź wynik** przy jednym automacie, a od następnego przebiegu panel zapisze wynik.
3. Kliknij automat, żeby zobaczyć przebiegi, to, co wypisały, i przyciski.
4. Przyciskiem **+ Nowy automat ze skilla** ustawisz, o której porze ma się uruchamiać skill Claude Code.

## Wiele komputerów

```sh
pulsator komputer dodaj <adres> [--nazwa NAZWA]
pulsator komputer lista
pulsator komputer zaktualizuj <nazwa>
pulsator komputer usun <nazwa> [--odinstaluj]
```

`dodaj` sprawdza połączenie i system, instaluje tam uv, jeśli go brakuje, przygotowuje pakiet z tej samej wersji kodu (commita), na której działa komputer główny, instaluje go jako usługę zbieracza i dopisuje komputer do listy. Każdy krok wypisuje jedną linię, a błąd mówi, co zrobić. To samo zrobisz w panelu: kliknij nazwę komputera w nagłówku, potem **+ Dodaj komputer**, i patrz na kroki na żywo. Komputer ze starszą wersją ma przycisk **Zaktualizuj**.

Komputer główny łączy się z komputerem zdalnym kluczem SSH, bez pytania o hasło. Komputer zdalny nie otwiera portu i nie ma własnego panelu: jego automaty oglądasz na komputerze głównym. Zbiera dane także wtedy, gdy główny jest wyłączony. Potrzebuje internetu (uv pobiera Pythona i zależności), ale nie potrzebuje dostępu do tego repozytorium. Na komputerze głównym Pulsator musi być zainstalowany z tego repozytorium, jak wyżej, albo działać z jego klonu.

## Aktualizacja

```sh
uv tool upgrade pulsator && pulsator zainstaluj
```

Przez pipx: `pipx upgrade pulsator && pulsator zainstaluj`. Wersja w pasku na dole panelu i `pulsator --version` pokazują nowy commit. Komputery zdalne dostają przycisk **Zaktualizuj** w przełączniku.

## Odinstalowanie

```sh
pulsator odinstaluj
uv tool uninstall pulsator
```

`pulsator odinstaluj` przywraca oryginalne wiersze crontaba śledzonych automatów, usuwa z harmonogramów automaty założone ze skilli, zatrzymuje panel i usuwa autostart. Historia i hasło zostają w katalogu danych (`~/.local/share/pulsator`, na Windowsie `%APPDATA%\pulsator`); usuń go, jeśli chcesz pozbyć się wszystkiego.

## Bezpieczeństwo

- Panel domyślnie słucha na wszystkich adresach sieciowych, a **Uruchom teraz** wykonuje polecenia na Twoim komputerze. Trzymaj go w sieci, której ufasz, albo instaluj z `--host 127.0.0.1`.
- Z komputerami zdalnymi Pulsator łączy się wyłącznie Twoimi kluczami SSH i nie otwiera na nich portów.
- Sesja skilla z `bypassPermissions` może zrobić wszystko, co Twój użytkownik, także wysłać wiadomość i skasować pliki. Panel pokazuje ostrzeżenie, zanim zapiszesz ten poziom.

Podatność zgłaszasz według [SECURITY.md](SECURITY.md).

## Jak to działa

Zbieracz co minutę czyta harmonogramy i zapisuje automaty oraz przebiegi w SQLite. Śledzony wiersz crona woła `pulsator uruchom <id>`. To polecenie uruchamia oryginalne polecenie z limitem czasu i zapisuje wynik. Oryginalne polecenie zostaje w bazie Pulsatora i wraca do crontaba, gdy przestajesz śledzić. Automat ze skilla uruchamia `claude -p` z wybranym skillem i poziomem zgody. Panel to mała aplikacja na Starlette ze zwykłym HTML, CSS i JavaScriptem, bez kroku budowania.

## Współtworzenie

Zgłoszenia i propozycje zmian są mile widziane, zobacz [CONTRIBUTING.md](CONTRIBUTING.md). Nazwy w kodzie są po polsku (bez polskich znaków); to zasada projektu opisana w tamtym pliku.

## Licencja

[LICENSE](LICENSE)
