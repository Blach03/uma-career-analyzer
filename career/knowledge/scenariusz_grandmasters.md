# Grand Masters – zasady używane przez narzędzie

Źródła: [GameTora](https://gametora.com/umamusume/grand-masters), [umamusu.wiki](https://umamusu.wiki/Game:Grandmasters). ✔ = sprawdzone też na danych z kariery (`selftest`).

## Tokeny
- 8 fragmentów → 4 + 2 kryształy → mądrość bogini. Fragment +1 do każdego treningu dającego tę statystykę (SP zawsze).
- ✔ Kryształ: kolor z LEWEGO elementu; +2 przy tych samych kolorach, +3 przy różnych. Typ: ok. 80% z lewego, 20% z prawego.
- ✔ **Bogini: liczą się tylko kolory 1. i 5. fragmentu.** Takie same → na pewno ta. Różne → ta z nich, której fragmentów jest więcej w całej ósemce; remis → losowo. Trzeci kolor nigdy nie wygra.
- Podwójny token: wyścig obowiązkowy i friendship training zawsze (Wit losowo), odpoczynek / wyjście / inne wyścigi losowo, zwykły trening nigdy. Przy 7 fragmentach wpada tylko 1, przy 8 nic.
- Progenitors and Guides: event po treningu pozwala wybrać kolor dodatkowego tokenu.

## Boginie
| | W turze użycia | Poziom daje na stałe |
|---|---|---|
| 🔴 Darley | +50 energii, mood na maks., lepsze treningi, +35% z wyścigów (też koniec roku) | % treningu, tańsza energia |
| 🔵 Godolphin | hint i małe staty/SP od każdej karty na treningu; **event karty Progenitors na pewno** (czyli Pure Passion, gdy wyjścia są odblokowane) | % treningu, częstsze hinty |
| 🟡 Byerley | każda karta na treningu działa jak friendship | % treningu, lepsze eventy kart |

- % treningu za poziom 1–5: 5 / 8 / 11 / 13 / 15, boginie się sumują. Pierwszy poziom każdej jest wart najwięcej.
- Koniec roku (T24 / T48 / T72): dodatek, jeśli poziom bogini ≥ 1 / 2 / 3, **osobno za każdą boginię** (sprawdzone na 37 końcach roku; za komplet nie ma nic ponad sumę): 🔴 SP 20 / 30 / 45, 🔵 1 / 2 / 3 losowe hinty, 🟡 +10 do 1 / 2 / 3 losowych statystyk (SP i statystyki × race bonus). Po finale wszystkie trzy na co najmniej 3 dają 1 hint (Firm Course Menace). Czerwona użyta w T24/T48/T72 daje +35% do tych nagród.
- Finał (T77): poziom 4 daje rzadki hint, staty i SP; poziom 5 dodatkowo zwykły hint.

## Jak liczona jest wartość tokenu w komendzie `tokeny`
Decyzje w `score`, `ev`, `tura` i `doradz` liczy model z `model_ev.md`; poniższe dotyczy tylko `tokeny`.

1. **W turze**: symulacja reszty cyklu (losowe przyszłe tokeny, część kolorów sterowana), z sumą: płaskie bonusy typów + spodziewana bogini − koszt dłuższego cyklu.
2. **Po fakcie**: przeszukanie faktycznych ofert w cyklu. Założenie: inny wybór nie zmienia późniejszych ofert (w grze może).
3. Wartość bogini jest przyrostowa: późniejsze wchłonięcia zostają takie, jak były. Mnożniki czerwonej i żółtej są mierzone z tej samej kariery (przed/po użyciu), niebieska z kilku przypadków, więc jest najmniej pewna.
