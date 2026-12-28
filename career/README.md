# Career Analyzer

Analiza całych karier Umamusume (Global) zapisanych przez umadump: co było do wyboru w każdej turze, co dało najwięcej oceny, czy tokeny i boginie w Grand Masters były dobrze dobrane, oraz osobno ocena konia pod PvP.

Potrzebny Python 3 z numpy. Bez argumentu narzędzie bierze **najnowszą** karierę z `Pobrane/career_data` (folder albo `.jsonl.gz`). Inny folder ustawisz w `data/config.json`, linia `career_dir` ([instrukcja](../README.md#gdzie-są-dane-z-umadump)).

| Komenda | Co robi |
|---|---|
| `python tools/career.py score` | pełny raport pod ocenę: skille, tury, eventy, tokeny |
| `python tools/career.py ev` | same decyzje: wartość oczekiwana każdej opcji w każdej turze |
| `python tools/career.py tura -t 41` | dokładny ranking opcji jednej tury i powód różnicy |
| `python tools/career.py doradz` | ranking opcji **teraz**, z ostatniego zapisu kariery w toku |
| `python tools/career.py skan` | **podgląd na żywo**: co 2 s sprawdza grę i po każdej nowej turze sam pokazuje ranking (`--co 1` = częściej; R, spacja albo Enter = skanuj ponownie; Ctrl+C kończy) |
| `python tools/career.py skan --pvp 900` | **tryb PvP**: 900 = cel Staminy na koniec kariery; do tego Power 1000, Wit 1000 i SP 3200 (zmiana: `--power 1100 --wit 900 --sp 3400`). SP liczone razem z już wydanymi. Im dalej od celu, tym większa kara; powyżej celu żadnej. Bez `--pvp` liczy się sama ocena. Działa też z `doradz`, `tura` i `talia` |
| `python tools/career.py doradz --szablon stan.json`, potem `--stan stan.json` | to samo dla ręcznie wpisanego stanu |
| `python tools/career.py bogini` | która bogini pierwsza, ile dają pasywy, 3 różne czy 3 takie same |
| `python tools/career.py skille --styl late --dystans mile` | co kupić za SP, żeby ocena była najwyższa; filtr zostawia tylko skille, które mogą zadziałać (można też `--tor "Tokyo 1600"`) |
| `python tools/career.py tokeny` | tokeny po fakcie (górna granica, zna przyszłe oferty) |
| `python tools/career.py talia "Agnes Tachyon"` | **dobór talii**: 5 Twoich kart + 1 pożyczona MLB, najwyższa ocena; ok. 1,5 min (PvP 2–2,5 min, tylko karty SSR; `--sr` dodaje SR) |
| `python tools/career.py talia "Agnes Tachyon" --pvp 900 --styl pace --dystans medium` | to samo pod PvP: cel Staminy + skille (złote i hinty) warte najwięcej na tym dystansie; zamiast `--dystans` może być `--tor "Tokyo 2400"` |
| `python tools/career.py pvp --tor "Kyoto 3200"` | statystyki, skille i tury pod konkretny tor; bez `--tor` szuka najlepszego dystansu |
| `python tools/career.py ranking --tor "Tokyo 2400"` | porównanie wszystkich zapisanych koni na torze |
| `python tools/career.py lista` | lista zapisanych karier |
| `python tools/career.py selftest` | sprawdza, czy dane i wzory zgadzają się z grą |

W Claude Code działają skróty `/kariera`, `/doradz`, `/tokeny`, `/pvp`. Raporty zapisują się w `reports/`.

Po zmianie talii warto uruchomić `python tools/tune.py` (ok. 5 minut). Po aktualizacji gry uruchom `python tools/build_db.py` i `python tools/raceodds.py --tory`, a potem `selftest`.

## Jak czytać wyniki

- **Decyzje** są oceniane średnim wynikiem końcowym z setek losowych przyszłości. Model nie wie, co wydarzyło się później. Szczegóły: `knowledge/model_ev.md`.
- „±” to błąd losowania. Różnice poniżej ok. 40–60 punktów to remis.
- `score` liczy decyzje przy pierwszym uruchomieniu (ok. minuty), potem czyta zapisany wynik.
- Wartości szacunkowe można zmienić w `data/config.json`.
- **PvP** to symulacja jednego konia bez rywali: dobra do porównania skilli i statystyk, nie do przewidywania wyniku wyścigu.
