---
description: Skille do kupienia na kilku mapach naraz, liczone przez optymalizator uma.moe (Build optimizer) w przeglądarce
---
Argumenty: `$ARGUMENTS` = mapy i warunki, np. `Kyoto 2400 outer, Tokyo 1600 | grunt firm, pogoda sunny, sezon spring, pora midday | kariera 1567`. Brakujące warunki zapytaj albo przyjmij domyślne (firm, sunny, spring, midday) i napisz to wprost. Warunki jednej mapy mogą się różnić: `Tokyo 1600 [soft rainy]`.

Procedura (strona `https://uma.moe/simulator/skills` liczy jedną mapę naraz, więc robisz pętlę po mapach):
1. `python tools/umamoe.py przygotuj [KARIERA] --tory "..." --grunt .. --pogoda .. --sezon .. --pora .. [--sp N] [--styl front|pace|late|end]`. Bez numeru bierze najnowszą karierę (to może być kariera w toku: SP i hinty bierze z ostatniego zapisu). Zapisuje `reports/umamoe/` (setup.js, mapa<N>.js, restore.js, job.json). Podaj użytkownikowi, jaką karierę, SP i styl wzięto.
2. Załaduj narzędzia Chrome jednym `ToolSearch` (`select:mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__tabs_create_mcp,mcp__claude-in-chrome__navigate,mcp__claude-in-chrome__javascript_tool,mcp__claude-in-chrome__find,mcp__claude-in-chrome__computer,mcp__claude-in-chrome__tabs_close_mcp`), potem `tabs_context_mcp` i własna karta (`tabs_create_mcp`), `navigate` na adres strony.
3. Wczytaj `reports/umamoe/setup.js` i wklej jego treść do `javascript_tool` (zapisuje runnera, listę skilli z hintami, SP i mapę 1 w `localStorage`; robi kopię poprzedniego stanu pod `claude.backup.*`). Potem `navigate` na ten sam adres (przeładowanie wczytuje dane).
4. Sprawdź na stronie (`get_page_text` albo zrzut): imię konia, statystyki, „SP available”, liczba „skills on offer” (strona dodaje jeszcze 2 skille ewolucji, więc bywa o 2 więcej niż „skilli do kupienia” z kroku 1), tor i warunki. Przy rozbieżności zatrzymaj się i powiedz o niej.
5. Dla każdej mapy N po kolei:
   - N > 1: wklej treść `mapaN.js` do `javascript_tool`, `navigate` na adres strony.
   - `find` „Plan skills button”, kliknij (`computer` left_click z `ref`), `wait` 10 s.
   - Wklej do `javascript_tool` treść `tools/umamoe_extract.js`. Wynik to TABLICA tekstów (pierwszy: `META|…|courseId`). Jeśli tablica ma tylko META albo błąd, poczekaj jeszcze 10 s i powtórz.
   - Zapisz tablicę dosłownie (JSON, bez zmian) narzędziem Write w `reports/umamoe/wyniki/mapaN.json`.
6. `python tools/umamoe.py polacz [--waga "Kyoto 2400=2"] [--sp N]`. Komenda sprawdza zgodność toru i liczy wspólny zestaw (solver z `career.py skille` z ocenami strony zamiast własnych wartości, z ewolucjami i łańcuchami ○ → ◎).
7. Na końcu wklej `restore.js` (przywraca stan strony użytkownika) i zamknij swoją kartę (`tabs_close_mcp`).

Odpowiedź po polsku: tabela zestawu (skill, SP, suma ocen i ocena na każdej mapie), koszt i reszta SP, tabela strat względem najlepszego zestawu dla pojedynczej mapy oraz win rate strony per mapa. Wskaż skille kupowane tylko dla jednej mapy i te, które mają ujemną ocenę na którejś z map. Zaznacz ograniczenia: oceny to wewnętrzne wyniki optymalizatora strony (nie przewidują wyniku wyścigu), per mapa liczone osobno, a ich suma jest przybliżeniem; strona uwzględnia pole rywali z domyślnych ustawień; hinty i ceny pochodzą z zapisu kariery.
Zasady: nie wpisuj do strony niczego poza danymi z `reports/umamoe`. Nie klikaj reklam ani banerów zgód (jeśli baner zasłania przycisk, wybierz odrzucenie niekoniecznych). Nie zmieniaj ustawień strony poza opisanymi.
