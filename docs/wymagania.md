# Pulsator: dokument projektu

Opis wymagań projektu, ustalony w rozmowie z właścicielem projektu 6.12.2026.

## Zamiar i dlaczego

Na komputerze użytkownika Claude Code chodzi w tle wiele automatów: wpisy crona, timery systemu, zadania Harmonogramu Windows, LaunchAgents na Macu, w tym sesje `claude -p`, które o stałej porze używają skilla. Dziś nie widać, czy ruszyły, czy się udały i kiedy ruszą znowu; o awarii właściciel dowiaduje się przypadkiem („codziennie tak się dzieje”). Zakładanie automatu wymaga rozmowy z agentem w terminalu.

Pulsator to program instalowany na komputerze użytkownika, który:

1. sam znajduje automaty właściciela komputera i pokazuje je w jednym panelu w przeglądarce;
2. pokazuje obrazem, czy każdy automat działa, jak szły jego przebiegi i kiedy ruszy następny;
3. pozwala założyć nowy automat na bazie skilla bez znajomości skryptów: wybierasz skill, porę, grupę i poziom zgody.

## Dla kogo

Każdy, kto używa Claude Code na własnej subskrypcji: właściciel projektu i inni użytkownicy Claude. Każdy instaluje Pulsatora u siebie; sesje agenta idą na jego logowaniu Claude Code. Użytkownicy „nie będą rozumieli, który skrypt wybrać”, więc panel operuje na skillach i prostych słowach, a szczegóły techniczne są schowane.

## Cele

- Jeden rzut oka na panel mówi, ile automatów działa, ile padło, ile się spóźnia i ile nie ma znanego wyniku.
- Każdy automat ma historię przebiegów, następny przebieg i odsetek udanych z 7 dni.
- Automat założony w terminalu (w sesji z agentem) pojawia się w panelu sam, bez rejestrowania.
- Nowy automat ze skilla zakłada się w panelu w kilku kliknięciach.
- Działa na Windowsie, Macu i Linuksie.
- Wiele maszyn pod jednym panelem (dodane 7.12.2026): zdalne komputery dodawane i obsługiwane przez SSH z jednego panelu.

## Niecele (nie w pierwszej wersji)

- Powiadomienia poza panelem (Telegram, mail): „na razie tylko panel”.
- Automaty systemu (aktualizacje, rotacja logów, timery z pakietów).
- Edycja poleceń cudzych automatów w panelu.

## Antycele (porażka, nawet gdy technicznie działa)

- Pulsator po cichu zmienia automaty, których nie założył.
- Automat ze skilla ma pełną swobodę bez świadomej decyzji użytkownika.
- Panel ze ścianą tekstu zamiast obrazu stanu (szkic z samymi pudełkami został odrzucony).
- Panel dostępny z sieci bez wiedzy użytkownika (przycisk „Uruchom teraz” wykonuje polecenia na komputerze).

## Ograniczenia

- Pulsator nie trzyma kluczy ani haseł Claude: sesje `claude -p` korzystają z logowania użytkownika.
- Cron nie zapisuje wyniku przebiegu, tylko start (sprawdzone na Linuksie: `journalctl -u cron` ma wiersze `CMD (...)`, zero wierszy z kodem wyjścia w ciągu doby). Timery systemd zapisują wynik (`Result`, `ExecMainStatus`).
- Claude Code 2.1.337 ma poziomy zgody: acceptEdits, auto, bypassPermissions, manual, dontAsk, plan.

## Co ustalone (decyzje właściciela projektu)

1. **Które automaty widać:** tylko automaty właściciela komputera; logi, aktualizacje i automaty systemu schowane. „Wszystko, co jest związane z moimi zadaniami, musi być widoczne.”
2. **Wynik automatów z crona:** Pulsator domyślnie tylko patrzy i pokazuje „ruszył o”. Przy automacie z crona jest przycisk „Śledź wynik”; po kliknięciu Pulsator przerabia ten jeden wpis tak, żeby wynik każdego przebiegu się zapisywał.
3. **Grupy:** Pulsator sam przypisuje grupę (po nazwie, poleceniu, skillu), np. poczta → „Poczta”, forum → „Forum”; bez dopasowania → „Inne”. Użytkownik przenosi automat do innej grupy przeciągnięciem i dodaje własne grupy.
4. **Automat ze skilla:** sesja `claude -p`, która o ustalonej porze używa wskazanego skilla. Lista skilli czytana przez Pulsatora sama.
5. **Wygląd panelu:** wzorem jest przyjęty szkic panelu („teraz to ma sens, akceptuję”):
   - cztery kafle stanu (działa, padło, spóźnione, bez wyniku), ikona i liczba, klik filtruje listę;
   - oś „ostatnia doba i najbliższe 12 godzin”: pas na grupę, kratka co 15 min w kolorze wyniku, kreska „teraz”, zaplanowane przebiegi na niebiesko; klik rozwija pasy automatów grupy;
   - grupy z paskiem zdrowia, grupy z problemem na górze, przeciąganie za uchwyt;
   - wiersz automatu: ikona stanu, znak „skill” przy sesjach agenta, 30 ostatnich przebiegów jako słupki (kolor = wynik, wysokość = czas trwania), „ostatni: 3 min temu”, pierścień odliczania do następnego przebiegu, odsetek udanych z 7 dni;
   - bez kolumny bocznej (decyzja właściciela projektu 6.12.2026, odchodzi od szkicu): „Najbliżej” usunięte; „Zdarzenia” (błędy z ostatnich 24 godzin i spóźnione automaty) to dzwonek z liczbą w prawym górnym rogu nagłówka, rozwijany kliknięciem; grupy i oś doby na całą szerokość; oś od 1024 px mieści się bez poziomego paska; przy grupie na osi plakietka z liczbą i słowem („1 padło”, „3 spóźnione”);
   - klik w automat: szczegóły z przyciskami Uruchom teraz, Śledź wynik, Wstrzymaj, liczby z 7 dni, wykres i lista przebiegów, szczegóły techniczne pod rozwinięciem;
   - „+ Nowy automat ze skilla”: skill, pora (codziennie o; co N minut albo godzin; w wybrane dni o), grupa, poziom zgody, zdanie podsumowania.
6. **Powiadomienia:** w pierwszej wersji żadnych poza panelem.
7. **Poziom zgody ustawiany przy każdym automacie w panelu** (pomysł właściciela projektu po sprzeciwie bezpieczeństwa). Do wyboru: auto (domyślny), dontAsk, acceptEdits, bypassPermissions (z czerwonym ostrzeżeniem). manual i plan schowane, bo bez człowieka nie mają sensu. Poziom widać ikoną tarczy w wierszu. Właściciel projektu: „auto działa na każdej subskrypcji”.

## Decyzje agenta (do sprawdzenia przez właściciela projektu)

- **Co znaczy „mój automat”:** Linux: crontab użytkownika i timery użytkownika z jego katalogu (`~/.config/systemd/user`), bez jednostek z `/usr/`; Mac: `~/Library/LaunchAgents`; Windows: zadania Harmonogramu założone przez konto użytkownika. Każdy automat da się ręcznie schować albo odkryć.
- **Gdzie żyją automaty założone w panelu:** w harmonogramie systemu (cron, launchd, Harmonogram zadań), wywołują nakładkę Pulsatora, która zapisuje start, koniec, kod wyjścia, czas i ostatnie linie wydruku. Dzięki temu chodzą przy zamkniętym panelu. Ta sama nakładka obsługuje „Śledź wynik”.
- **Automaty założone w terminalu:** Pulsator odczytuje ich poziom zgody z polecenia i tylko go pokazuje.
- **Skille:** czytane z `~/.claude/skills/*/SKILL.md` i ze skilli wtyczek (nazwa i opis z nagłówka).
- **Dostęp do panelu (decyzja właściciela projektu po kontroli budowniczego):** panel widoczny w sieci pod zwykłym adresem komputera, w pierwszej wersji; otwiera się z każdego urządzenia, które widzi ten komputer (sieć domowa, VPN). Wcześniejsza decyzja agenta „tylko z tego komputera” odrzucona. Panel jest zabezpieczony hasłem: bez zalogowania nie widać ani panelu, ani danych, ani przycisków („każdy w sieci może [dojść do] tego panelu, ale panel ma być zabezpieczony hasłem”).
- **Technologia:** Python, panel w przeglądarce podawany przez sam program, dane w SQLite, instalacja jednym poleceniem; Pulsator startuje w tle przy logowaniu użytkownika.
- **Stan „spóźniony”:** automat nie ruszył w ciągu 2 minut po porze z harmonogramu. Liczy się względem chwili ostatniego udanego odczytu dziennika źródła, nie bieżącej chwili: pora plus 2 minuty minęła przed tym odczytem, a startu z tej pory w odczycie nie ma.
- **Czas:** w strefie czasowej komputera użytkownika.
- **Kiedy przebieg sesji agenta jest udany (po kontroli budowniczego):** kod wyjścia 0 to za mało, bo sesja może skończyć się zerem, choć skill nic nie zrobił. Nakładka dopisuje do polecenia prośbę o ostatnią linię wyniku (udany albo nieudany z powodem) i czyta z wydruku kroki zablokowane przez poziom zgody. Przebieg jest udany przy kodzie 0, linii „udany” i braku zablokowanych kroków. Zablokowany krok daje błąd z powodem „brak zgody na X”, a w szczegółach jest przycisk „Zmień poziom zgody”.
- **Pole „Co ma zrobić” (opcjonalne) w oknie nowego automatu:** dane dla skilla, np. co zablokować i na jak długo. Jeden skill może mieć kilka automatów z różnymi poleceniami. Bez tego pola skill, który potrzebuje danych, przy każdym przebiegu pytałby o nie i nikt by nie odpowiedział.
- **Automaty bez pory** (usługi działające bez przerwy, zadania przy logowaniu): domyślnie w osobnej grupie „Działają cały czas” (decyzja właściciela projektu 7.12.2026; użytkownik może przenieść automat do innej grupy), z innym wierszem: stan „chodzi” albo „stoi”, od kiedy chodzi, ile razy się restartował; „stoi” liczy się jako „padło”.
- **Język:** panel i komunikaty po polsku albo po angielsku (`pulsator/napisy/pl.json`, `en.json`). Kolejność wyboru: zmienna `PULSATOR_LANG`, język zapisany w katalogu danych (`pulsator zainstaluj --jezyk`, przełącznik „English · Polski” w stopce panelu), język systemu (`LC_ALL`, `LC_MESSAGES`, `LANG`, na Windowsie `locale`), w pozostałych przypadkach angielski. Nazwa grupy dobranej przy wykryciu zostaje w języku z chwili wykrycia (automat ciągły bez grupy użytkownika dostaje grupę od nowa przy każdym obiegu, więc w bieżącym języku); usługa startuje z flagą `--jezyk-z-danych` i pomija `PULSATOR_LANG`; opisy liczone przy wyświetlaniu idą w bieżącym języku.
- **Komputer bez ekranu (np. serwer przez SSH):** Pulsator startuje razem z maszyną (usługa użytkownika, która działa bez logowania), nie dopiero przy logowaniu do pulpitu.
- Szczegóły do decyzji budowniczego niżej.

## Zostaje budowniczemu

- Biblioteka serwera i sposób odświeżania panelu.
- Jak dokładnie odczytać historię przebiegów z każdego systemu (dziennik systemd, launchd, dziennik Harmonogramu Windows).
- Polecenie sesji agenta ze skillem i katalog, w którym rusza.
- Limit czasu przebiegu, zachowanie przy nakładających się przebiegach, jak długo trzymać historię.
- Sposób instalacji na każdym systemie i autostart.
- Testy: wszystko, co czyta systemy, za warstwą, którą da się w testach podmienić na udawany system.

## Dziennik decyzji

| Sprawa | Przebieg | Rozstrzygnięcie |
| --- | --- | --- |
| Pierwsza wersja: jedna maszyna czy wiele | Właściciel projektu: „docelowo kilka maszyn”. | Jedna maszyna; wiele później, pole „maszyna” w danych od początku. |
| Kim są użytkownicy | Pytanie agenta „kim są ci ludzie” za ogólne; właściciel projektu: „to są po prostu użytkownicy Claude, płacą ze swojej subskrypcji”. | Każdy instaluje u siebie, własne logowanie. |
| Wynik crona | Agent: cron nie zapisuje wyniku; rozwidlenie: tylko patrzeć albo przerabiać wpisy. | Właściciel projektu: patrzy domyślnie, przerabia jeden wpis po kliknięciu „Śledź wynik”. |
| Wygląd panelu | Szkic 1 (trzy układy pudełek z tekstem) odrzucony ostro: brak wskaźników graficznych, przebiegów, następnych uruchomień. Skill od wyglądu zakazany: „ma spełniać swoją funkcję”. | Szkic 2 przyjęty. |
| Powiadomienia | Agent: błędy na Telegram, udane w panelu. | Właściciel projektu: „na razie tylko panel”. |
| Bezpieczeństwo sesji bez nadzoru | Sprzeciw agenta: skill o 3 w nocy z pełną swobodą może wysłać maila albo skasować pliki. Agent proponował jedną regułę (zgody z ustawień Claude Code). | Właściciel projektu: poziom zgody wybierany przy każdym automacie w panelu; domyślnie auto, bypass z ostrzeżeniem. |

## Lista skutków

Co człowiek widzi, gdy Pulsator działa. Każde zdanie dostaje test.

Panel
1. Panel pokazuje u góry cztery kafle: ile automatów działa, ile padło, ile się spóźnia i ile nie ma znanego wyniku.
2. Gdy klikasz kafel, lista pokazuje tylko automaty w tym stanie.
3. Wiersz automatu pokazuje ostatnie przebiegi jako słupki w kolorze wyniku.
4. Wiersz automatu pokazuje, kiedy automat ruszył ostatnio.
5. Wiersz automatu pokazuje, za ile automat ruszy następny raz.
6. Oś doby pokazuje dla każdej grupy przebiegi z ostatniej doby i przebiegi zaplanowane na najbliższe godziny.
7. Gdy klikasz automat, otwierają się jego szczegóły z wykresem i listą przebiegów.
8. Panel ma napisy po polsku albo po angielsku: język z ustawień systemu, do zmiany przełącznikiem w stopce.

Wykrywanie
9. Gdy użytkownik zakłada automat w terminalu, panel pokazuje go bez rejestrowania.
10. Automaty systemu (aktualizacje, rotacja logów, jednostki z pakietów) nie pojawiają się w panelu.
11. Gdy chowasz automat, znika on z listy.
12. Schowany automat da się odkryć.
13. Dopóki usługa bez pory chodzi, jej wiersz pokazuje „chodzi” i od kiedy.
14. Jeśli usługa bez pory stoi, to panel liczy ją jako padłą.

Wynik
15. Dopóki automat z crona nie jest śledzony, panel pokazuje przy nim „ruszył o” i przycisk „Śledź wynik”.
16. Gdy klikasz „Śledź wynik”, każdy następny przebieg tego automatu ma w panelu wynik.
17. Jeśli nikt nie kliknął „Śledź wynik” ani „Wstrzymaj”, to wpisy crona zostają bez zmian.
18. Jeśli automat nie ruszył o swojej porze, to panel pokazuje go jako spóźniony.
19. Jeśli sesja agenta skończyła się bez potwierdzenia, że zadanie się udało, to przebieg ma błąd z powodem.
20. Jeśli poziom zgody zablokował krok sesji, to przebieg ma błąd „brak zgody na …” i przycisk „Zmień poziom zgody”.

Grupy
21. Wykryty automat trafia do grupy dobranej po nazwie, poleceniu albo skillu.
22. Automat bez dopasowania trafia do grupy „Inne”.
23. Gdy przeciągasz automat do innej grupy, zostaje w niej także po odświeżeniu panelu.

Automat ze skilla
24. Okno nowego automatu pokazuje skille zainstalowane na tym komputerze.
25. Gdy dodajesz automat ze skilla, pojawia się on w wybranej grupie jako czekający na pierwszy przebieg.
26. O wybranej porze automat uruchamia sesję agenta z wybranym skillem i treścią pola „Co ma zrobić”.
27. Automat ze skilla rusza o swojej porze także wtedy, gdy panel jest zamknięty.
28. Nowy automat ma poziom zgody auto, dopóki użytkownik go nie zmieni.
29. Gdy użytkownik wybiera „wszystko bez pytania”, panel pokazuje ostrzeżenie przed zapisaniem.

Przyciski
30. Gdy klikasz „Uruchom teraz”, automat rusza od razu, a przebieg pojawia się w panelu.
31. Gdy klikasz „Wstrzymaj”, automat nie rusza o swoich porach, dopóki go nie wznowisz.

Dostęp i instalacja
32. Panel otwiera się z innego urządzenia w sieci pod adresem komputera.
33. Dopóki nie podasz hasła, panel pokazuje tylko okno logowania.
34. Pulsator instaluje się jednym poleceniem na Windowsie, Macu i Linuksie.
35. Po restarcie komputera panel działa, zanim ktokolwiek zaloguje się do pulpitu.

Co trwa teraz
36. Dopóki automat pracuje, panel pokazuje go na pasku „Teraz pracuje” z licznikiem czasu, a jego wiersz ma poświatę i ikonę „trwa”.
37. Automat z crona bez śledzenia nie jest pokazywany jako trwający, bo nie wiadomo, kiedy kończy.

Wiele komputerów
38. Gdy dodajesz komputer poleceniem `pulsator komputer dodaj <adres SSH>`, Pulsator instaluje się na nim przez SSH z tego samego commita co na komputerze głównym, a komputer trafia na listę.
39. Gdy wybierasz komputer w przełączniku u góry panelu, kafle, oś doby, grupy, dzwonek i szczegóły pokazują automaty tamtego komputera, a przyciski działają na nim.
40. Jeśli panel nie może odczytać zdalnego komputera, to pod nagłówkiem pokazuje, od której godziny nie ma połączenia, i ostatni odczyt.
41. Gdy dodajesz komputer w oknie „Dodaj komputer” (adres SSH i nieobowiązkowa własna nazwa), panel pokazuje na żywo kroki instalacji, a na końcu komputer jest na liście i wybrany.
42. Komputer ze starszą wersją ma przycisk „Zaktualizuj” z postępem jak przy dodawaniu, a każdy zdalny komputer da się usunąć z panelu po potwierdzeniu.
43. Instalacja (`pulsator zainstaluj`, `pulsator komputer dodaj`, „Zaktualizuj”) kończy się sukcesem dopiero wtedy, gdy usługa Pulsatora działa, a zbieracz skończył pierwszy obieg (czeka na to do 30 s); inaczej pokazuje błąd z ostatnimi liniami dziennika usługi. Gdy port panelu zajmuje inny program, instalacja na komputerze głównym kończy się błędem z opisem tego programu i podpowiedzią `--port`; obcego programu nie zatrzymuje.
44. Gdy Pulsator na zdalnym komputerze nie zbiera danych (usługa nie działa, nie było obiegu zbieracza albo ostatni jest starszy niż 3 minuty), przełącznik i widok tego komputera pokazują czerwony stan z powodem i ostatnią linią dziennika usługi zamiast pustej listy automatów.
45. Gdy na wybranym komputerze są automaty z crona bez śledzenia, w nagłówku obok „+ Nowy automat ze skilla” jest przycisk „Śledź wszystkie (N)”; jedno kliknięcie przepina je jednym zapisem crontaba z jedną kopią, a automaty mają plakietkę „Śledzony”.
46. Komputer dodany przez SSH (`pulsator zainstaluj --zdalny`) uruchamia usługę samego zbieracza (`pulsator zbieraj`) bez serwera WWW i bez otwierania żadnego portu; „Zaktualizuj” na komputerze z dawną usługą panelu zastępuje ją jedną usługą zbieracza i zwalnia zajmowany wcześniej port.
47. Ponowna instalacja na Macu (`pulsator zainstaluj`, także `--zdalny` z „Zaktualizuj”) czeka do 15 s, aż launchd zamknie starą usługę, zanim załaduje nową; bootstrap z błędem 5 albo 37 powtarza do 3 razy co 1 s i kończy się sukcesem dopiero, gdy `launchctl print` widzi usługę. Błąd instalacji na zdalnym komputerze każe uruchomić tam `pulsator zainstaluj --zdalny`. Gdy commit zdalnego komputera się zgadza, a usługa Pulsatora tam nie działa, przełącznik pokazuje przy nim „Zaktualizuj”, a „Zaktualizuj” (i `pulsator komputer zaktualizuj`) zakłada usługę od nowa.
48. Odinstalowanie (`pulsator odinstaluj`, także `pulsator komputer usun <nazwa> --odinstaluj`) zostawia automaty użytkownika w stanie sprzed Pulsatora: najpierw przywraca oryginalne wiersze wszystkich śledzonych automatów jednym zapisem crontaba z jedną kopią (wstrzymany wraca jako zakomentowany oryginał), usuwa z crona, launchd i Harmonogramu Windows wpisy automatów założonych ze skilli (definicje zostają w bazie), a dopiero potem usługę. Gdy któryś krok się nie uda, usługa zostaje, polecenie kończy się błędem i mówi, czego nie zrobiło, gdzie jest kopia crontaba i co zrobić ręcznie. Ponowne `pulsator zainstaluj` niczego samo nie przepina.
