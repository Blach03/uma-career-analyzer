# PvP – co liczy symulator

Wzory z publicznego opisu mechanik i [uma-skill-tools](https://github.com/alpha123/uma-skill-tools) (GPL; tu jest własna implementacja, bez kopiowania kodu).

**Liczone:** prędkość i przyspieszenie w fazach, HP i last spurt, sekcje wit, rushing, zjazdy i podbiegi, aptitude, mood, stan toru, progi statystyk toru, staty >1200 w połowie, miejsce i szansa odpalenia skilli, czas skilli zależny od dystansu.

**Nie liczone:** rywale, blokowanie, zmiana toru jazdy, position keep, spot struggle / dueling, debuffy, dodatkowe bonusy za power i stamina powyżej 1200. Warunki zależne od innych koni (pozycja, wyprzedzanie, blokada) mają stałą szansę z tabel `ORD` i `SIT` w `tools/race.py` – to szacunki.

**Stan sprawdzenia**
- Bezwzględne czasy przy średnich statystykach, względem dolnej granicy zakresu z gry (po skali 1,18): turf średnio 0–2% szybciej (pojedyncze tory do ok. 4%), dirt średnio 3–8% szybciej. Dlatego podawane są tylko różnice między wariantami.
- Symulator **nie został** porównany skill po skillu z umalatorem. Przed ważną decyzją sprawdź tam 2–3 najdroższe skille.
- „Lepszy rozkład statystyk” nie ma zapasu staminy na rushing w tłoku i debuffy rywali. Zostaw margines.
- Wagi tur pod PvP zależą od toru, więc podawaj `--tor`.
