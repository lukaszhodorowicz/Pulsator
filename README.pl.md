# Pulsator

**Jeden panel na wszystkie automaty, które chodzą na Twoich komputerach: cron, timery systemd, launchd i Harmonogram zadań Windows.**
Pulsator sam znajduje automaty, które już działają, pokazuje, jak poszedł każdy przebieg i kiedy będzie następny, a skille Claude Code uruchamia o wybranej porze.

[![CI](https://github.com/lukaszhodorowicz/Pulsator/actions/workflows/ci.yml/badge.svg)](https://github.com/lukaszhodorowicz/Pulsator/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Linux · macOS · Windows](https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-555?style=flat-square)
[![Licencja](https://img.shields.io/github/license/lukaszhodorowicz/Pulsator?style=flat-square)](LICENSE)

[English](README.md) · [Polski](README.pl.md)

![Panel Pulsatora: kafle stanu, oś doby dla każdej grupy i przebiegi każdego automatu](docs/zrzuty/panel-pl.png)

## Po co

Automaty w tle psują się po cichu. Cron zapisuje, że zadanie ruszyło, ale nie zapisuje, czy się udało, więc o zepsutej kopii albo raporcie dowiadujesz się zwykle po kilku dniach i przypadkiem. Usługi monitorujące pomagają dopiero wtedy, gdy przerobisz każdy automat tak, żeby się do nich zgłaszał.

Pulsator zaczyna od tego, co już masz. Instalujesz go, otwierasz panel i widzisz wpisy crona, timery systemd, agenty launchd i zadania Harmonogramu Windows, ułożone w grupy i na osi doby. Sam niczego nie zmienia: automat zmienia się tylko wtedy, gdy klikniesz przy nim przycisk.

## Co potrafi

- **Sam znajduje automaty.** Czyta crontab, timery i usługi systemd użytkownika, agenty launchd i Harmonogram zadań Windows. Automat założony później w terminalu pojawia się bez rejestrowania. Automaty systemu, takie jak timery z pakietów i rotacja logów, są pominięte.
- **Stan na pierwszy rzut oka.** Cztery kafle liczą automaty, które działają, padły, spóźniają się i nie mają znanego wyniku. Oś doby dla każdej grupy pokazuje też przebiegi zaplanowane na najbliższe 12 godzin. Każdy automat ma ostatnie przebiegi jako kolorowe słupki, ostatni i następny przebieg oraz odsetek udanych z 7 dni.
- **Prawdziwy wynik automatów z crona.** Cron zapisuje tylko start przebiegu. *Śledź wynik* owija wiersz crontaba, więc każdy przebieg zapisuje kod wyjścia, czas trwania i ostatnie linie wydruku; *Śledź wszystkie* robi to jednym kliknięciem dla wszystkich nieśledzonych. Przed każdą zmianą powstaje kopia crontaba, a *Przestań śledzić* przywraca oryginalny wiersz.
- **Teraz pracuje.** Pasek u góry pokazuje trwające przebiegi i sesje agenta z licznikiem czasu.
- **Skille Claude Code o wybranej porze.** Wybierasz zainstalowany skill, porę, grupę i poziom zgody (`auto`, `dontAsk`, `acceptEdits` albo `bypassPermissions` z ostrzeżeniem). O tej porze Pulsator uruchamia sesję `claude -p` bez okna, także przy zamkniętym panelu. Sesja, która skończy się bez potwierdzenia, że zadanie się udało, liczy się jako błąd, a krok zablokowany przez poziom zgody ma w przebiegu powód.
- **Wiele komputerów, jeden panel.** Dodajesz komputer z Linuksem albo macOS po adresie SSH: Pulsator instaluje się tam sam, a przełącznik w nagłówku przenosi cały panel na ten komputer. Komputery zdalne mają tylko zbieracz, bez serwera WWW i bez otwartego portu.
- **Przyciski.** Uruchom teraz, wstrzymaj i wznów, usuń automat, przeciągnij go do innej grupy.
- **Startuje razem z komputerem.** Usługa użytkownika systemd (z linger, więc działa, zanim ktokolwiek się zaloguje), agent launchd albo zadanie Harmonogramu Windows. Panel jest chroniony hasłem.
- **Tylko u Ciebie.** Historia leży w pliku SQLite na Twoim komputerze. Pulsator niczego nie wysyła, a panel nie ładuje skryptów ani czcionek z zewnątrz.
- **Po polsku i po angielsku.** Język idzie za ustawieniem systemu; zmienisz go w stopce panelu.

## Czym się różni

- **[Healthchecks](https://github.com/healthchecks/healthchecks) i podobne usługi** czekają, aż każdy automat się do nich zgłosi, więc najpierw przerabiasz każdy automat; za to powiadamiają, gdy zgłoszenie się spóźni. Pulsator czyta harmonogramy, których już używasz, i nie wymaga zmian w automatach.
- **[Cronicle](https://github.com/jhuckaby/Cronicle), [crontab-ui](https://github.com/alseambusher/crontab-ui) i podobne narzędzia** zastępują crona własnym harmonogramem albo edytują crontab za Ciebie. Pulsator patrzy na crona, systemd, launchd i Harmonogram Windows takie, jakie są.

Czego jeszcze nie ma: powiadomień poza panelem (mail, komunikator). Błędy widać na kaflach panelu i w liście Zdarzenia.

## Wymagania

- Linux, macOS albo Windows. Wersja na Windowsa jest nowsza i mniej sprawdzona w prawdziwym użyciu niż na Linuksie i macOS.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) albo [pipx](https://pipx.pypa.io/stable/). uv sam pobierze Pythona 3.12, jeśli go nie masz.
- Do skilli o wybranej porze: [Claude Code](https://code.claude.com/docs/en/overview) zalogowany na tym komputerze.
- Do komputerów zdalnych: polecenie `ssh <adres>` z komputera głównego łączy się kluczem, bez pytania o hasło.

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

Ponowne `pulsator zainstaluj` zastępuje usługę i zostawia hasło oraz historię. Hasło zmienisz poleceniem `pulsator haslo`.

## Pierwsze kroki

1. Otwórz panel. Pulsator pokazuje znalezione automaty w grupach dobranych po nazwie i poleceniu (Poczta, Kopie, Synchronizacja i tak dalej). Automat przeciągniesz do innej grupy.
2. Automaty z crona pokazują, kiedy ruszyły, ale nie, jak się skończyły. Kliknij **Śledź wszystkie** w nagłówku albo **Śledź wynik** przy jednym automacie, a od następnego przebiegu panel zapisze wynik.
3. Kliknij automat, żeby zobaczyć przebiegi, ich wydruk i przyciski.
4. **+ Nowy automat ze skilla** ustawia skill Claude Code o wybranej porze.

## Wiele komputerów

```sh
pulsator komputer dodaj <adres> [--nazwa NAZWA]
pulsator komputer lista
pulsator komputer zaktualizuj <nazwa>
pulsator komputer usun <nazwa> [--odinstaluj]
```

`dodaj` sprawdza połączenie i system, instaluje tam uv, jeśli go brakuje, przygotowuje pakiet z tego samego commita, na którym działa komputer główny, instaluje go jako usługę zbieracza i dopisuje komputer do listy. Każdy krok wypisuje jedną linię, a błąd mówi, co zrobić. To samo zrobisz w panelu: kliknij nazwę komputera w nagłówku, potem **+ Dodaj komputer**, i patrz na kroki na żywo. Komputer ze starszą wersją ma przycisk **Zaktualizuj**.

Komputer główny łączy się z komputerem zdalnym kluczem SSH, bez pytania o hasło. Komputer zdalny nie otwiera portu i nie ma własnego panelu: jego automaty oglądasz na komputerze głównym. Zbiera dane także wtedy, gdy główny jest wyłączony. Potrzebuje internetu (uv pobiera Pythona i zależności), ale nie potrzebuje dostępu do tego repozytorium. Komputer główny musi być zainstalowany z tego repozytorium, jak wyżej, albo działać z jego klonu.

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

Zbieracz co minutę czyta harmonogramy i zapisuje automaty oraz przebiegi w SQLite. Śledzony wiersz crona woła `pulsator uruchom <id>`, który uruchamia oryginalne polecenie z limitem czasu i zapisuje wynik; oryginalne polecenie zostaje w bazie Pulsatora i wraca do crontaba, gdy przestajesz śledzić. Automat ze skilla uruchamia `claude -p` z wybranym skillem i poziomem zgody. Panel to mała aplikacja na Starlette ze zwykłym HTML, CSS i JavaScriptem, bez kroku budowania.

## Współtworzenie

Zgłoszenia i propozycje zmian są mile widziane, zobacz [CONTRIBUTING.md](CONTRIBUTING.md). Nazwy w kodzie są po polsku (bez polskich znaków); to zasada projektu opisana w tamtym pliku.

## Licencja

[LICENSE](LICENSE)
