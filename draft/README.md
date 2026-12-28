# Uma Draft Advisor (baza wiedzy + narzędzie dla Claude Code)

Podajesz 7 map z draftu → dostajesz 10–15 najlepszych koni pod ten zestaw (z rozbiciem na tory), ich unikat i czy trafia w geometrię torów, brakujące aptitudy do podbicia sparkami, proponowane dziedziczone unikaty (Angling and Scheming, Let's Pump Some Iron!, Red Shift/LP1211-M, …), szkic drużyny 5+1 i pomoc przy pick/veto torów.

## Jak używać z Claude Code (zalecane)
1. Rozpakuj folder, wejdź do niego w terminalu i uruchom `claude`.
2. Wpisz np.:
   ```
   /draft Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Kyoto 3200, Hakodate 1800, Chukyo 1200, Kyoto 2200
   ```
   Claude uruchomi skrypt, przeczyta notatki z guide'ów dla tych torów, skoryguje ranking i odpowie po polsku.
3. Inne komendy:
   - `/mapy tory: Nakayama 2000, Kyoto 2200, Tokyo 1600, Hanshin 2400 | my: Seiun Sky, Admire Vega, Oguri Cap (Christmas) | oni: Mr. C.B., Mihono Bourbon (Valentine)`
   - `/kon XOguri`
   - albo po prostu pisz normalnie („mamy już Vegę i Teio, kogo dobrać pod te mapy?”).

## Bez Claude Code (sam Python 3.8+)
```
pip install openpyxl            # tylko do przebudowy bazy
python3 tools/rank.py umas "Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Kyoto 3200, Hakodate 1800, Chukyo 1200, Kyoto 2200"
python3 tools/rank.py track "Kyoto 2200"
python3 tools/rank.py uma "Mihono Bourbon (Valentine)"
python3 tools/rank.py maps "Nakayama 2000, Kyoto 2200, Tokyo 1600" --roster "Seiun Sky, Admire Vega" --enemy "Mr. C.B."
```
Opcje `umas`: `--top 20`, `--exclude "Oguri Cap (Christmas), Mr. C.B."` (bany/zajęte), `--only ...` (Twoja pula), `--sparks 3` (ile rang aptitude zakładasz z pink sparków), `--json`.

Nazwy torów: hipodrom + dystans, opcjonalnie `dirt`, `inner`/`outer` (np. `Kyoto 1600 outer`, `Chukyo 1800 dirt`, `Oi 2000`). Konie: nazwy jak na drafter.uma.guide (`Oguri Cap (Christmas)`) albo skróty (`XOguri`, `SMaru`, `VBourbon`, `Fantasy Pasa`).

## Samodzielny skrypt bez Claude'a: `draft.py`
```
python draft.py "Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Kyoto 3200, Hakodate 1800, Chukyo 1200, Kyoto 2200"
python draft.py "..." --exclude "Oguri Cap (Christmas), Mr. C.B."     # bany / zajęte
python draft.py "..." --only "Seiun Sky, Admire Vega"                 # Twoja pula
python draft.py "..." --moje                                          # tylko Twoje konie (python tools/import_owned.py wczytuje je z umadump)
python draft.py "..." --top 20 --inherit 5 --json                     # JSON
```
Na Windowsie użyj `python` albo `py`. Wynik: (1) TOP 20 koni posortowane od najlepszego (oczekiwane punkty 4/2/1, najlepszy styl, rozdział sparków, score i punkty na każdym torze), (2) dla każdego stylu Front/Pace/Late/End TOP 5 skilli do dziedziczenia, posortowane od najlepszego.
Statystyki ranked (win/podium per koń × tor) i guide'y CM (`data/cm_guides.json`) są wliczone w ranking; odświeżenie statystyk: `python tools/fetch_drafter.py` + `python tools/build_kb.py`. Dodatkowe opcje: `--meta-w` (waga statystyk, 0 = wyłącz), `--track-w` (waga składnika torowego).
W pełni deterministyczny (to samo wejście = to samo wyjście, bez losowości i bez sieci); sam Python 3.8+, bez pakietów. Nie robi krytycznej weryfikacji z guide'ami, którą robi Claude – korekty z guide'ów dopisuj do `data/expert_adjustments.json`.

## Jak liczony jest wynik (skrót)
Dla każdego konia, stylu i toru:
`100 × aptitude(dystans, nawierzchnia, styl – po 2 podbiciach sparkami) × (1 + 0.3·trafienie unikatu w tor + bias stylu od długości prostej + dostęp do dziedziczonych acceli dla stylu + 0.2·statystyki draftu S3 + złote skille + korekty z guide'ów)`.
Timing unikatów i inheritów jest liczony z prawdziwych warunków aktywacji (dane gry) i geometrii torów: gdzie zaczyna się late-race (2/3 dystansu), gdzie final corner i prosta. To heurystyka, nie symulacja – dlatego ostatnie słowo ma Claude, który porównuje wynik z guide'ami.

## Co jest w środku
- `data/` – baza: konie (118 strojów Global), tory (119 Global + wiersze Twojego Excela), dziedziczone unikaty z timingiem na każdym torze, statystyki draftu S3, skille z Excela, korekty eksperckie.
- `knowledge/` – format draftu i meta S3, mechaniki (fazy, accel zone, aptitudy, stat targety), notatki per tor z guide'ów CM, guide dziedziczenia, źródła.
- `tools/build_kb.py` – przebudowa bazy po aktualizacji danych (instrukcja w `knowledge/sources.md`).
- `CLAUDE.md`, `.claude/commands/` – instrukcje i komendy dla Claude Code.
