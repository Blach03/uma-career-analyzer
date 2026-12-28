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
| Event po treningu z Progenitors and Guides | 45% × (1 + niebieska%) | [kamigame](https://kamigame.jp/umamusume/page/198822727266626511.html) 18/40; [umareference](https://www.umareference.com/guide/percentages-of-events) 40% |
| Ten event włącza Pure Passion | zawsze, gdy wyjścia są odblokowane | umasim; w Twojej karierze 3/3 |
| Ten event tuż po użyciu niebieskiej albo w Pure Passion | 100% | [GameTora](https://gametora.com/umamusume/grand-masters), kamigame, dane bazy gry |
| Odblokowanie wyjść (też włącza Pure Passion) | ok. 5% na turę poniżej 60 bondu, ok. 24% od 60 | relacja gracza, mała próba |
| Długość Pure Passion | najczęściej 3 tury razem z turą zdobycia, do 6 | [umasim](https://github.com/mee1080/umasim), 5/5 w Twojej karierze |
| Podwójny token: odpoczynek / wyjście / wyścig | 20% | umasim, zgodne z Twoimi danymi |
| Podwójny token: friendship na Wit | 45% | umasim |
| Typ tokenu | 80% staty tego treningu lub SP | umasim, zgodne z danymi |
| Poziom placówki | 5 pkt za trening, 3 za fragment, 20 za wyścig roku, próg co 30 | umasim; pojedyncze awanse mylą się o turę |
| Hint | 2,5% + 5% × bonusy karty, na kartę | umasim |
| Odpoczynek 70 / 50 / 30 | 25 / 62,5 / 12,5% | umareference, GameWith |
| Eventy kart i konia | średnia nagroda, nie konkretne eventy | liczba eventów z umasim |

Im więcej karier w `career_data`, tym dokładniejsze szanse: zliczane są automatycznie.

## Sprawdzenie
- 98 symulowanych karier, te same losy: gra według rankingu dała średnio **+418 ±108** oceny więcej niż sama strategia bazowa. To test wewnątrz modelu, nie w prawdziwej grze.
- Dwa niezależne losowania całej kariery wskazały tę samą najlepszą opcję w 65 z 70 tur (różnice strat ok. ±18).

## Fani i wyścigi
- **Progi**: cele „zdobądź X fanów” oraz fani potrzebni na wejście do wyścigów z celów. Kto nie zdąży, kończy karierę z oceną z tej chwili, więc symulacja sama wymusza wyścig na czas i wybiera moment, gdy kosztuje najmniej.
- **Miejsce w wyścigu** (`tools/raceodds.py`): czas biegu ze statystyk, stylu i aptitude (dystans, nawierzchnia, styl) kontra rywale. Rywale pochodzą z wyścigów zapisanych w karierach (`data/rivals.json`), skalowani do tury i rangi.
- Gra dodaje w karierze ukryte **+400 do każdej statystyki** wszystkim koniom. Sprawdzone na 308 prawdziwych czasach rywali: bez premii błąd 2,4 s/km, z premią 0,0 ±0,2 s/km.
- Fani = wartość z bazy za dane miejsce × premia kart × 1,06 za zwycięstwo (w zapisach 1,06–1,12).
- Nagrody za 1. miejsce są sprawdzone. Za miejsca 2–5 i dalsze to szacunki z wiki (np. G1 6,5 / 4 punktu, −20 / −25 energii).
- Nieudany wyścig z celu można powtórzyć do 3 razy (`CLOCKS` w `sim.py`), opcjonalnego model nie powtarza.
- Brak zapisanych stawek G3/OP: przyjęta siła jak w G2, więc szanse w nich są raczej zaniżone. Jak dotąd wszystkie zapisane wyścigi były wygrane, więc szans przy porażkach nie dało się sprawdzić.

## Ograniczenia
- Suma strat w raporcie to górny szacunek: najlepsza opcja jest wybierana z tych samych losów, z których liczona jest strata.
- „±” to tylko błąd losowania. Niepewność szans i strategii jest dodatkowa, dlatego poniżej ok. 40–60 pkt mów „remis”.
- 1 SP i 1 poziom hintu mają stałą wartość (`sp_rate`, `hint_level_sp` w `config.json`).
- Nie ma: epitetów, skilli z wyścigów, statusów poza Charming, konkretnych nagród eventów. Wyścigi opcjonalne są przez to zaniżone.
- Efekt karty zależny od liczby skilli (np. Mejiro Ramonu) liczy skille, które masz teraz; model nie proponuje wcześniejszego zakupu.
- Strategia dobrana na jednej talii. Po zmianie talii uruchom `python tools/tune.py` (ok. 5 min).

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
- SP (cel 3200, `--sp`): kolejny brakujący punkt kosztuje 0,5 + 0,015 × brak (najwyżej 6,5). Razem: brak 50 = 44, 100 = 125, 200 = 400, 400 = 1400. Powyżej celu 0. Liczą się SP zdobyte w całej karierze: posiadane + wydane na skille.
- Każde SP (i hint) jest dodatkowo warte ×2 (`--waga-sp`). Kalibracja symulatorem PvP na 4 zapisanych koniach: 1 SP pod koniec budżetu daje tyle co 0,8 / 2,3 / 2,4 / 4,1 × jego wartość w ocenie (duży rozrzut, symulator nie widzi rywali).
- Siła kary za SP to kompromis: przy 2–4 razy mocniejszej średnie SP rośnie o 60–120, ale strategia biegnie 8–24 wyścigi opcjonalne i traci 50–300 Speed.
- Prognoza SP w tym trybie zawiera dodatek 2,7 na turę i 50 po finale (`SP_TURN`, `SP_END`): eventy kart, Fan Letter, Director's Appraisal itd., których symulator nie rozpisuje. Dopasowane do 6 zapisanych karier (bez dodatku model zaniżał SP o 60–467, średnio 260); po dodaniu pojedyncza kariera odbiega typowo o ok. ±140.
Strategia w losowanych przyszłościach waży Staminę, Power, Wit i SP według prognozy końca (obecny stan + typowy dalszy przyrost), więc odpuszcza, gdy cel jest bezpieczny.
Sprawdzone (przed dodaniem celów Wit i SP) na 800 karierach od T4 dla każdego przypadku (talia Agnes Tachyon / Daiichi Ruby, cel 900): Stamina co najmniej 850 w 99% / 94%. Strategia bez trybu kończyła na 674 / 497.
