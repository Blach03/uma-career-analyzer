# Model wartości oczekiwanej (EV)

## Jak liczy
1. Bierze stan z danej tury: staty, energia, mood, bond, placówki, plansza, boginie, Pure Passion, kto gdzie stoi.
2. Każdą możliwą opcję (5 treningów, odpoczynek, wyjście, każde wyjście z boginią, wyścig; przy gotowej bogini osobno „użyj” i „trzymaj”) wykonuje, a potem rozgrywa resztę kariery do T78 setki razy.
3. Wynik = średnia ocena końcowa. Wszystkie opcje dostają **te same losy**, więc różnice są dokładniejsze niż same średnie.
4. Najpierw 200 przyszłości na opcję, potem do `--proby` (domyślnie 600; `tura` 1600, `doradz` 2000) dla opcji, które mogą wygrać.

Energia, bond, hint, token, pasywa i trzymanie bogini **nie mają stałej ceny**. Ich wartość wychodzi z tego, co dzieje się dalej w symulacji: mniej odpoczynków, wcześniejszy friendship, pewniejszy event itd.

Model zna z góry tylko to, co wie gracz: kalendarz celów, obóz letni, koniec roku. Nie zna przyszłych ofert, eventów ani tokenów.

W przyszłych turach symulator gra strategią z `data/policy.json` (dobraną przez `tools/tune.py`). Jest rozsądna, ale nie idealna.

## Co jest pewne (sprawdzane przez `selftest` na Twoich danych)
- Przyrosty z treningu, koszt energii, % porażki, tokeny → kryształy → bogini.
- Kolory ofert w turze: 5 treningów to zawsze 2+2+1, a odpoczynek / wyjście / wyścig mają trzy różne kolory.
- Dyrektor i dziennikarka na treningu nie dają +5%.
- Nagrody: wyścig zwykły G1 +10 i 45 SP, cel +3 do wszystkiego i 45 SP, koniec roku 10/15/20 (× race bonus, × 1,35 przy czerwonej).

## Co jest szacunkiem (`data/odds.json`, + zliczenia z Twoich karier)
| Zdarzenie | Przyjęte | Źródło |
|---|---|---|
| Event po treningu z Progenitors and Guides | baza ok. 39% × (1 + niebieska%), czyli 39 / 47 / 49 / 51 / 52 / 53% przy niebieskiej 0–5 | [uma.guide](https://uma.guide/guides/grand-masters) ok. 40% (ok. 50% przy Lv2-4), umasim 40%, [kamigame](https://kamigame.jp/umamusume/page/198822727266626511.html) 18/40 (inna karta grupowa, URA); Twoje kariery: 109/240 = 45% średnio |
| Ten event włącza Pure Passion | zawsze, gdy wyjścia są odblokowane | umasim; w Twojej karierze 3/3 |
| Ten event tuż po użyciu niebieskiej albo w Pure Passion | 100% | [GameTora](https://gametora.com/umamusume/grand-masters), kamigame, dane bazy gry |
| Odblokowanie wyjść (też włącza Pure Passion) | na turę: 2,8% przy bondzie < 40, 4,5% przy 40–59, 16,8% od 60 | [uma.guide](https://uma.guide/guides/grand-masters) 4 / 7 / 23%; Twoje kariery 1/54, 3/90, 10/74 |
| Długość Pure Passion | min. 2 tury po turze zdobycia, rzadko ponad 5 | [uma.guide](https://uma.guide/guides/grand-masters) i 99 przypadków z Twoich karier |
| Karta bogini nieobecna na treningach | 21,5% tur, w Pure Passion 10% | [uma.guide](https://uma.guide/guides/grand-masters) 20 / 10%; Twoje kariery 165/760 i 29/289 |
| Podwójny token: odpoczynek / wyjście / wyścig | 20% | umasim, zgodne z Twoimi danymi |
| Podwójny token: friendship na Wit | 45% | umasim |
| Typ tokenu | 80% staty tego treningu lub SP | umasim, zgodne z danymi |
| Poziom placówki | 5 pkt za trening, 3 za fragment, 20 za wyścig roku, próg co 30 | umasim; pojedyncze awanse mylą się o turę |
| Hint | 2,5% + 5% × bonusy karty, na kartę | umasim |
| Hint: skill czy same statystyki | 80% skill do T24, potem 70% | 175 hintów z Twoich karier |
| Odpoczynek 70 / 50 / 30 | 25 / 62,5 / 12,5% | umareference, GameWith |
| Eventy kart | konkretne eventy kart z talii, najwyżej 30% na turę, im mniej ich zostało, tym rzadziej; latem 0 | dopasowane do 12 karier: do T15 średnio 1,67 eventu z mood w górę w grze, 1,73 w modelu |
| Raffle (T49, po ruchu) | 17% / 29% / 42% / 12% (≥20 energii 88%, mood w górę 46%) | [Famitsu](https://www.famitsu.com/news/202106/01222293.html), 138 losowań + 12 z zapisów |
| „Victory!”, wybór ryzykowny: szansa na mniejszą utratę energii | 42% | Famitsu podaje między 1/3 a 1/2 |
| Posiłek z ryzykiem Slow Metabolism | 25% na status | **zgadnięte**, brak źródła |
| Inne eventy z kilkoma wynikami | po równo | założenie |

Im więcej karier w `career_data`, tym dokładniejsze szanse: zliczane są automatycznie. Liczby z internetu wchodzą z wagą 40–100 obserwacji (`a` + `b` w `data/odds.json`), reszta to Twoje kariery, więc z czasem przeważa Twój wynik. uma.guide nie podaje próby ani metody.

## Sprawdzenie
- 98 symulowanych karier, te same losy: gra według rankingu dała średnio **+418 ±108** oceny więcej niż sama strategia bazowa. To test wewnątrz modelu, nie w prawdziwej grze.
- Dwa niezależne losowania całej kariery wskazały tę samą najlepszą opcję w 65 z 70 tur (różnice strat ok. ±18).


## Level ulta i Akikawa (tylko tryb oceny)
Każdy level ulta to +170 oceny (120 przy koniu poniżej 3★). Trzy eventy mogą go dać:

| Event | Tura | Fani (turf / dirt) | Bond z Akikawą |
|---|---|---|---|
| Valentine's Day | 51 | 60 / 40 tys. | – |
| Fan Fest | 55 | 70 / 60 tys. | 60 |
| Holiday Season | 72 | 120 / 80 tys. | – |

- Progi są z poradników (Game8, uma.guide). Zgadzają się z 8 zapisanymi karierami: Fan Fest dał level przy bondzie 67+ (5 razy), a przy 53, 58 i 59 nie. Progi dirtowe nie są sprawdzone na danych; model używa ich, gdy aptitude Dirt jest wyższe niż Turf.
- Nieudany Fan Fest: 25 SP i −5 energii (3 razy w danych).
- Bond z Akikawą (z danych): wspólny trening +7, obowiązkowy wyścig +4, Growth Race / WBC / SWBC +5, wyścig opcjonalny 0. Stoi na treningu w ok. 80% tur, na każdej placówce równie często; latem jej nie ma. Event Extra Training (+5) nie jest przewidywany z góry, ale `--event` liczy go, gdy się pojawi.
- Fani za Growth Race / WBC / SWBC (700 / 10 400 / 20 800 razy bonus) są liczeni tylko w trybie oceny.
- Strategia w symulacji dolicza Akikawie szansę, że to kliknięcie zdecyduje o progu (`aki_value`, `AKI_Q`), a wyścigom opcjonalnym część wartości levelu (`ULT_RACE` = 0,5: najlepsza z prób 0–0,9).
- `talia` tego nie liczy; tryb PvP liczy z Fan Fest tylko mood, bez levelu ulta.

## Fani i wyścigi
- **Progi**: cele „zdobądź X fanów” oraz fani potrzebni na wejście do wyścigów z celów. Kto nie zdąży, kończy karierę z oceną z tej chwili, więc symulacja sama wymusza wyścig na czas i wybiera moment, gdy kosztuje najmniej.
- Cel kariery z tury 24, 48 albo 72 gra sprawdza **przed** Growth Race / WBC / SWBC, więc fani z nich się nie liczą (`wbc_way`). Sprawdzone na Copano Rickey: 2884 z 3000 fanów w T24 = koniec kariery.
- Ile wyścigów trzeba i kiedy (`risk`, `fan_gain`): od progu wstecz liczona jest szansa, że nie uda się zdążyć, także gdy potrzeba kilku wyścigów. Zapas `SLACK` = 25% tur. Copano od początku kariery: niespełniony cel w 0,2% przyszłości zamiast 24% (PvP 1,2% zamiast ok. 35%).
- Cele „N wyścigów danej rangi” (Oguri Cap, Smart Falcon, Agnes Digital, Tamamo Cross, Matikanetannhauser, Twin Turbo) **nie są liczone**; pod fanami jest wtedy linia „UWAGA”.
- **Miejsce w wyścigu** (`tools/raceodds.py`): czas biegu ze statystyk, stylu i aptitude (dystans, nawierzchnia, styl) kontra rywale. Rywale pochodzą z wyścigów zapisanych w karierach (`data/rivals.json`), skalowani do tury i rangi.
- Gra dodaje w karierze ukryte **+400 do każdej statystyki** wszystkim koniom. Sprawdzone na 308 prawdziwych czasach rywali: bez premii błąd 2,4 s/km, z premią 0,0 ±0,2 s/km.
- **Przewaga konia gracza** (`SKILL` 0,35 s/km, głównie skille, których rywale prawie nie mają): w 198 zapisanych wyścigach wygrane 97%, bez poprawki model dawał 80%. Najlepiej pasuje 0,45 (95%: 0,30–0,55), przyjęte ostrożniej; na karierach spoza dopasowania średnia szansa 96,5%.
- **Hinty przy niebieskiej** (`blue_hints`): każda zwykła karta na treningu daje swój hint z pełnym poziomem i swoje statystyki (Speed 6+2 Power, Stamina 6+2 Guts, Power 6+2 Stamina, Guts 6+1 Speed+1 Power, Wit 6+5 SP; Haru Urara SSR podwójnie) oraz 20 SP, a każda podbita statystyka dostaje jeszcze raz swój bonus z tokenów na planszy. Wzór zgadza się z zapisami; wcześniej model zaniżał jedno użycie o ok. 3 poziomy hintu i 13 statystyk.
- Fani = wartość z bazy za dane miejsce × premia kart × 1,06 za zwycięstwo (w zapisach 1,06–1,12).
- Nagrody za 1. miejsce są sprawdzone. Za miejsca 2–5 i dalsze to szacunki z wiki (np. G1 6,5 / 4 punktu, −20 / −25 energii).
- Nieudany wyścig z celu można powtórzyć do 3 razy (`CLOCKS` w `sim.py`), opcjonalnego model nie powtarza.
- Brak zapisanych stawek G3/OP: przyjęta siła jak w G2, więc szanse w nich są raczej zaniżone. Porażek jest w zapisach tylko kilka (6 na ok. 200), więc niskich szans nie da się dokładnie sprawdzić.

## Eventy z wyborem (`--event`, `tools/events.py`)
- Nagrody każdego wyboru są w zapisie gry, zanim klikniesz. Każdy możliwy wynik jest dopisywany do stanu, a reszta kariery rozgrywana na tych samych losach. Gdy gra zna tylko listę wyników bez szans, szanse są z tabeli wyżej; program podaje wtedy próg opłacalności.
- Ok. 1/5 wyborów (107 z 481) gra zapisuje tylko w `events.json`, bez śladu w zapisie tury. `events.waiting` szuka ich w obu miejscach; w `tura` stan sprzed takiego wyboru jest odtwarzany ze zmiany statystyk (zgadza się dokładnie w 105 ze 107).
- `data/event_catalog.json`: nagrody eventów kart i koni zebrane ze skończonych karier (dopisuje się samo). Karta bez zapisu dostaje średnią z pozostałych.
- W przewidywaniach strategia wybiera sama: Nowy Rok w 2. roku (T25: statystyka +25 / energia +20 / SP +20), obóz (T40), Nowy Rok w 3. roku (T49: energia +30 / wszystkie +8 / SP +35) oraz eventy kart. Jej wybór to przybliżenie: na 24 sprawdzone przypadki wskazała inny wybór niż pełne liczenie w 13, zwykle przy remisie, ale przy bardzo niskiej lub średniej energii strata sięgała ok. 140. Gdy event naprawdę się pojawi, `--event` liczy wszystkie wybory do końca.
- Event karty bogini („A Change of Pace…”): każdy kolor daje token w tym kolorze, jeśli na planszy jest miejsce i bogini nie była użyta w tej turze (sprawdzone na planszach z zapisów); do tego 🔴 SP +4, 🔵 Speed +4, 🟡 Stamina +4. Linia „Jeśli wypadnie event bogini” liczy to samo co ranking w evencie: w 39 turach 26 razy ten sam najlepszy kolor, 13 razy remis, 0 sprzeczności.
- Rozpoznanie, co wybrał gracz: 480 z 480 eventów w zapisach.

## Eventy o stałej dacie
- T25: energia od bogini przy odblokowanych wyjściach (15 × bonus karty, u Ciebie ok. 19).
- T31 i T55: inspiracje. Niebieskie sparki rodziców są czytane z tury 1 (5 / 12 / 21 punktów za ★ / ★★ / ★★★). W 12 karierach aktywowały się 144 na 144 razy, więc affinity nie jest potrzebne. Hinty z inspiracji nie są liczone, bo są takie same dla każdej opcji.
- T49 po ruchu: raffle. T55: Fan Fest z mood w górę przy bondzie 60 z Akikawą i fanach (też w PvP).

## Ograniczenia
- Suma strat w raporcie to górny szacunek: najlepsza opcja jest wybierana z tych samych losów, z których liczona jest strata.
- „±” to tylko błąd losowania. Niepewność szans i strategii jest dodatkowa, dlatego poniżej ok. 40–60 pkt mów „remis”.
- 1 SP i 1 poziom hintu mają stałą wartość (`sp_rate`, `hint_level_sp` w `config.json`).
- Nie ma: epitetów, skilli z wyścigów, statusów poza Charming, Practice Perfect / Poor i Pure Passion (reszta ma stałą, przyjętą wartość). Wyścigi opcjonalne są przez to zaniżone.
- Efekt karty zależny od liczby skilli (np. Mejiro Ramonu) liczy skille, które masz teraz; model nie proponuje wcześniejszego zakupu.
- Strategia dobrana na 4 ostatnich karierach naraz. Na wszystkich 12 dała średnio +65 oceny (lepsza u 10); w PvP lepsza u wszystkich 12. Po zmianie talii uruchom `python tools/tune.py`.
- `selftest` „prawdziwe staty w zakresie symulacji” nie przechodzi dla 1567 (Speed, odchylenie 3,7 przy progu 3). Kariera 1566: ocena z wyliczenia 24762, z gry 24899, przyczyna nieznana.
- Prognoza oceny (12 karier od T3): średni błąd Stamina −38, Power −64, SP −90; pojedyncza kariera odbiega typowo o 70–110 na statystykę i ok. 200 SP.

## Secret eventy (na razie tylko Narita Taishin, obie wersje)
Dane: `data/secret_events.json`. Nikkei Sho (T54, trzeba wygrać): podstawa 25 do statystyk / 80 SP (sprawdzone na zapisie: 35 / 112 przy race bonusie 40%), a z niewyleczonym Practice Poor 15 / 60 (tylko z poradników). Mnożone przez race bonus talii (w dół), potem ×1,35 przy czerwonej bogini (w dół); mnożnika czerwonej na tym evencie nie ma jeszcze w żadnym zapisie, `selftest` porówna go sam.
- Practice Poor przychodzi na pewno (model: początek T43, razem z −2 nastroju; poradnik podaje koniec września albo początek października). +2 pkt proc. do szansy porażki. Practice Perfect ○ / ◎: −2 / −4.
- Leczenie: wyjście z Godolphin (na pewno; potwierdzone w zapisie) albo infirmary (85%, +20 energii; model zakłada, że bez fragmentu).
- Strategia w losowanych przyszłościach zachowuje Godolphin do T43, zbiera czerwoną od 10 tur przed wyścigiem i trzyma ją do 9 tur (`secW`, `secH`, `secK`, dobrane na 5000 karier).
- Nie ma: Practice Poor z nieudanych treningów i losowych eventów, wyjść z innymi kartami friend, które też leczą.

## Tryb PvP (`--pvp STAMINA`)
Wynik przyszłości = ocena + cele, liczone na końcowych statystykach:
- Stamina: za każdy punkt poniżej celu −12, a poniżej (cel − 50) −30. Nadwyżka nie jest karana. Rezerwy na recovery nie ma, bo skille dobiera gracz.
- Power: −8 za każdy punkt poniżej celu (1000), +0,5 za punkt między celem a 1201.
- Wit (cel 1000, `--wit`): kolejny brakujący punkt kosztuje 3 + 0,06 × brak. Razem: brak 50 = 225, 100 = 600, 200 = 1800. Powyżej celu 0.
- SP (cel 3300, `--sp`): kolejny brakujący punkt kosztuje 0,5 + 0,015 × brak (najwyżej 6,5). Razem: brak 50 = 44, 100 = 125, 200 = 400, 400 = 1400. Powyżej celu 0. Liczą się SP zdobyte w całej karierze: posiadane + wydane na skille.
- Każde SP (i hint) jest dodatkowo warte ×2 (`--waga-sp`). Kalibracja symulatorem PvP na 4 zapisanych koniach: 1 SP pod koniec budżetu daje tyle co 0,8 / 2,3 / 2,4 / 4,1 × jego wartość w ocenie (duży rozrzut, symulator nie widzi rywali).
- Siła kary za SP to kompromis: przy 2–4 razy mocniejszej średnie SP rośnie o 60–120, ale strategia biegnie 8–24 wyścigi opcjonalne i traci 50–300 Speed.
- Prognoza SP (w obu trybach) zawiera dodatek 2,7 na turę i 50 po finale (`SP_TURN`, `SP_END`). Przy tych samych wyborach gra tych 2,7 nie daje (sprawdzone tura po turze na 15 karierach): dodatek wyrównuje to, że gracz zbiera o ok. 290 SP więcej niż uproszczona strategia symulatora. Jest taki sam dla każdej opcji, więc nie zmienia rankingu w trybie oceny.
Strategia w losowanych przyszłościach waży Staminę, Power, Wit i SP według prognozy końca (obecny stan + typowy dalszy przyrost), więc odpuszcza, gdy cel jest bezpieczny.
Sprawdzone (przed dodaniem celów Wit i SP) na 800 karierach od T4 dla każdego przypadku (talia Agnes Tachyon / Daiichi Ruby, cel 900): Stamina co najmniej 850 w 99% / 94%. Strategia bez trybu kończyła na 674 / 497.
