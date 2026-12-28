# Źródła (stan na 16.12.2026)

- SLS Friends Draft Cheat Sheet v1.1 (Excel użytkownika; autorzy w zakładce Credits: Ridjer i in.) → `data/raw/`, `data/skills_*.csv`, pola `excel` w tracks.json i `excel_notes` w umas.json.
- Dane gry Global (postacie, aptitudy, unikaty z warunkami, geometria torów): repozytorium alpha123/uma-tools (Umalator Global), commit z 3.12.2026 → `data/raw/*.json`. https://github.com/alpha123/uma-tools
- Format Uma Draft: https://uma.guide/guides/uma-draft-explained
- Statystyki draftu (Season 3 Grandmasters, 267 meczów, starsze, CSV): https://drafter.uma.guide/stats/umas
- Statystyki RANKED (S3, 643 meczów, per koń × tor): publiczne API https://drafter-api.uma.guide/api/stats/umas?season=<id>&mode=ranked&include=styles → `data/raw/drafter_ranked_s3.json` (`python tools/fetch_drafter.py`). Strona drafter.uma.guide renderuje się JS-em, więc zwykły fetch HTML nic nie zwraca – patrz Network w DevTools.
- Dziedziczone unikaty: https://uma.guide/guides/skill-unique
- Guide'y Champions Meeting (uma.guide): cm9-guide … cm23-guide, np. https://uma.guide/guides/cm23-guide, https://uma.guide/guides/cm19-guide, https://uma.guide/guides/cm18-guide, https://uma.guide/guides/cm15-guide, https://uma.guide/guides/cm13-guide
- Harmonogram CM (przyszłe tory CM24–CM50): https://uma.guide/cm-schedule/
- Inne: game8.co (tier listy – w dużej mierze obrazki, nie wciągnięte), GameTora racetracks (https://gametora.com/umamusume/racetracks) – dobra wizualizacja torów.

## Jak aktualizować
1. Nowe dane gry: podmień `data/raw/umas.json`, `skill_data.json`, `skillnames.json`, `course_data.json` z nowszego uma-tools (folder umalator-global) i uruchom `python3 tools/build_kb.py`.
2. Nowe statystyki draftu: `python tools/fetch_drafter.py` (ranked, aktywny sezon; `--season`, `--mode`) i `python tools/build_kb.py`. Stare CSV (`draft_stats_s3*.csv`) są używane tylko dla koni bez danych ranked.
3. Własna wiedza (np. „X jest OP na Kyoto 2200”): dopisz wpis do `data/expert_adjustments.json` (pola `uma`, `when`, `bonus`, `reason`, `source`).
4. Nowy Excel: podmień plik w `data/raw/` (ta sama nazwa) i przebuduj.

## Znane braki
- Daiichi Ruby (jest w drafcie S3) nie ma jej w danych uma-tools z 3.12.2026 → `rank.py` jej nie oceni; jej statystyki są w `data/draft_stats_s3.csv`.
- Statystyki ranked obejmują 120 koni; 4 (m.in. Daiichi Ruby, ids 108501/108301/107102/106902) nie ma w danych gry uma-tools z 3.12.2026, więc rank.py ich nie ocenia.
- Statystyki ranked mają błąd selekcji (konie mało pickowane grają głównie dobrze wytrenowani gracze, a pick/ban zależy od tego, co gracze uważają za mocne) – dlatego waga `META_W`=0.25 i wygładzanie.
- Tier listy game8 są obrazkami – nie zostały wciągnięte.
