# Uma Draft Advisor – instrukcje dla Claude Code

Ten folder to baza wiedzy + narzędzie do doradzania w **Uma Draft** (Umamusume: Pretty Derby, serwer Global).
Użytkownik pisze po polsku – odpowiadaj po polsku, nazwy koni/skilli zostawiaj po angielsku (tak jak w grze).

## Pliki
- `tools/rank.py` – heurystyczny scorer. Komendy: `umas <7 torów>`, `maps <tory> --roster ... --enemy ...`, `track "<tor>"`, `uma "<koń>"`. Dodaj `--json`, gdy chcesz surowe liczby. Score zawiera składnik evolution skilli (`EVO_W` w `rank.py`, flaga `--evo-w`, `--evo-w 0` = wyłącz); kolumna `Evo` w tabeli = średnia wartość evo na torach. **Ranking = oczekiwane punkty (4/2/1 za top 3 z 10), nie średni score**: score toru → punkty względem pola rywali (`prepare_field`, `FIELD_RANKS`, szum `--noise`), a pink sparki są rozdzielane przeszukaniem wszystkich kombinacji pod max punktów (koń może „odpuścić” tory i skupić się na jednym dystansie; kolumna `Pkt`, w opisie `fokus`/`odpuszczone`). `maps` i szkic składu też liczą punkty. Strojenie (skala punktów skalibrowana na rankedzie: `NOISE=60`, najlepszy koń ≈1,1 pkt/tor; `exp_points` liczy dokładnie – całkowanie po wyniku konia, suma punktów 10 koni = 7): `--field-shift` (jak mocne jest pole rywali), `--noise`, `--sparks`, `--dist-exp` (stromość kary za aptitude dystansu). `python3 tools/rank.py backtest` porównuje predykcję z wynikami meczów z `data/matches.json` – **po każdym rozegranym meczu dopisuj tam wynik** (tory, style koni, podia, punkty), żeby kalibrować model.
- `draft.py` (korzeń projektu) – samodzielny, deterministyczny wrapper na `tools/rank.py`: `python draft.py "<tory>"` → TOP 20 koni + TOP 5 skilli dziedziczenia na styl; działa bez Claude'a (`--exclude`, `--only`, `--top`, `--inherit`, `--json`).
- `data/raw/drafter_ranked_s3.json` + pole `ranked_s3` w `umas.json` + `data/ranked_meta.json` – statystyki RANKED z drafter.uma.guide (S3, 643 meczów): per koń pkt/mecz, 1. miejsca i podia **per tor** (wyścigi/1./podium), per typ dystansu, per styl, pick/ban. `meta_prior` w `rank.py` = siła ogólna (pkt/mecz) + odchylenie na torze (wygładzanie hierarchiczne ogółem→typ→tor; `--meta-w`, `--track-w`). Odświeżanie: `python tools/fetch_drafter.py` → `python tools/build_kb.py` (strona jest JS-em, ale dane idą z publicznego API `drafter-api.uma.guide`). Uwaga: w API per tor `wins`=1. miejsca, `losses`=podia (nazwa myląca).
- `data/owned_umas.json` – konie, które MASZ (import z umadump: `python tools/import_owned.py` czyta `Downloads\card_data.json`; `--add/--remove/--lista`). Opcja `--moje` (`draft.py`, `rank.py umas`, `rank.py maps`) ogranicza ranking do tej listy, a dziedziczenie do unikatów kart, które masz (pole `from_outfit`). Gdy użytkownik mówi „moje konie / tylko te, które mam” – użyj `--moje` (najpierw sprawdź, czy lista jest aktualna).
- `data/cm_guides.json` – guide'y Champions Meeting w formie strukturalnej (z `knowledge/track_guides.md`): `style_adj` (małe korekty stylu per tor), `inherit_adj` (mnożniki wartości dziedziczonych skilli: <1 = guide odradza, >1 = polecany), `stat_targets`, `notes`. Używane w `score` (`cm_style_adj`), w rankingu skilli dziedziczenia (`cm_inherit_mult`) oraz w `rank.py track` / `draft.py`. Nową wiedzę z guide'ów dopisuj tu (i opisowo do `track_guides.md`); korekty per koń nadal w `expert_adjustments.json`.
- `data/umas.json` – 118 strojów Global: aptitudy, unikat (efekty + warunek + timing na każdym torze), potential skille, notatki z Excela, statystyki draftu S3. Pole `evolutions` = 2 evolution skille stroju (efekty, warunek, wartość 0..1 per tor × styl w `fit`; uwzględnia dystans/nawierzchnię/track_id/styl i timing).
- `data/tracks.json` – 119 torów Global (+ wiersze Excela spoza Global): geometria late-race, prosta, łuki, threshold stat, kolumny Excela.
- `data/inherit_uniques.json` + `data/inherit_notes.json` – dziedziczone unikaty, ich timing na każdym torze, dopasowanie do stylów, tiery i opisy.
- `data/expert_adjustments.json` – ręczne korekty z guide'ów (możesz dopisywać).
- `data/skills_green.csv`, `skills_blue.csv`, `skills_yellow.csv` – skille z Excela.
- `knowledge/*.md` – format draftu, mechaniki, notatki per tor z guide'ów CM, guide dziedziczenia, źródła.

## Procedura: „mam 7 map – kogo brać?” (/draft)
1. Rozpoznaj tory. Jeśli nazwa jest niejednoznaczna (Kyoto 1400/1600 inner vs outer, Niigata 2000, turf vs dirt) – zapytaj albo przyjmij wariant z ostrzeżeniem `rank.py`.
2. Uruchom `python3 tools/rank.py umas <tory> --top 25` (i ewentualnie `--json`). Jeśli użytkownik podał bany/zajęte konie – `--exclude`. Jeśli podał tylko pulę dostępnych koni – `--only`.
3. Dla każdego toru uruchom `python3 tools/rank.py track "<tor>"` i przeczytaj sekcję toru w `knowledge/track_guides.md` (jeśli jest) + kolumny Excela (Recc Accels, Pot Umas).
4. **Zweryfikuj ranking krytycznie** – skrypt jest heurystyką. Popraw kolejność, gdy:
   - koń ma unikat, który na większości torów odpala poza strefą accela / wymaga pozycji niezgodnej ze stylem;
   - guide CM dla danego toru mówi coś innego niż skrypt;
   - skład miałby za dużo Frontów (walka o 1. miejsce) albo żadnego konia na sprint/dirt, jeśli są w zestawie;
   - koń potrzebuje >2 podniesień aptitude, żeby być użytecznym na 3+ torach.
   Zaznacz, gdzie się nie zgadzasz ze skryptem i dlaczego. Wynik nie musi być deterministyczny – chodzi o rozsądną rekomendację.
5. Odpowiedź (Markdown, zwięźle):
   - **Shortlista 10–15 koni** (tabela): koń, styl, na których torach „ciągnie” (top-3 szansa), unikat + czy trafia w te tory, kluczowe złote/potential skille, czego brakuje w aptitude (pink sparki).
   - **Dziedziczenie per koń**: 2 unikaty dla rodziców (accel + accel/velocity), 1–2 zapasowe; białe/złote skille do hintów (`knowledge/inherit_guide.md`).
   - **Szkic drużyny** (5 + ławka) z pokryciem torów, plus 2–3 konie do zbanowania/vetowania u rywala.
   - **Stat targety** dla najdłuższego/najtrudniejszego toru z zestawu (`knowledge/mechanics.md`).
   - Krótko: niepewności (np. dane S3 mało próbek na sprint, unikaty zależne od pozycji).
6. Nie wymyślaj efektów skilli – sprawdzaj w `data/umas.json` / `data/inherit_uniques.json` (pole `condition`). Jeśli czegoś brak w danych, powiedz to.

## Procedura: wybór/veto torów (/mapy)
- `python3 tools/rank.py maps <kandydaci> --roster <nasze konie> [--enemy <ich konie>]` → pickuj tory z najwyższą deltą, vetuj najniższą. Uwzględnij tiebreaker (zawsze biegany) i to, że rywal zvetuje 1 Twój tor – nie opieraj planu na jednym torze (zwłaszcza dirt/sprint).

## Aktualizacja wiedzy
- Po zmianie czegokolwiek w `data/raw/` lub CSV ze statystykami: `python3 tools/build_kb.py`.
- Nową wiedzę od użytkownika („X jest świetna na Y”) zapisuj jako wpis w `data/expert_adjustments.json` (bonus 0.03–0.15) z polem `reason` i `source`.
- Możesz szukać w sieci aktualnych guide'ów (uma.guide CM guides, drafter.uma.guide stats, game8) i dopisywać wnioski do `knowledge/track_guides.md` z datą i źródłem.
