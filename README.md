# Uma Analyzer

Dwa narzędzia do Umamusume: Pretty Derby (serwer Global), oba działają w terminalu, bez internetu, a dla Claude Code mają gotowe skróty.

| Folder | Do czego |
|---|---|
| [`career/`](career) | **Career Analyzer** – analiza karier z umadump: co wybrać w każdej turze, jakie skille kupić, jaką talię wziąć, ocena konia pod PvP. |
| [`draft/`](draft) | **Uma Draft Advisor** – ranking koni i skilli do dziedziczenia pod 7 torów drafta (4/2/1 pkt za top 3 z 10), wybór i veto torów. |

Wymagania: Python 3.8+. Career dodatkowo `numpy`, a przebudowa bazy draftu `openpyxl`.
Career czyta dane z umadump (`Pobrane/career_data`), a `career/tools/build_db.py` korzysta z geometrii torów z folderu `draft/`, więc oba foldery muszą leżeć obok siebie.

Wszystkie komendy poniżej uruchamiaj z folderu odpowiedniego narzędzia:

```
cd career      # Career Analyzer
cd draft       # Uma Draft Advisor
```

Aktualną listę opcji pokażą `python tools/career.py --help` i `python draft.py --help`.

## Gdzie są dane z umadump

Domyślnie oba narzędzia szukają danych w folderze Pobrane (`Downloads`). Jeśli masz je gdzie indziej:

**Career** – zmień jedną linię, `career_dir` na początku pliku [`career/data/config.json`](career/data/config.json):
```json
"career_dir": "D:/umadump/career_data",
```
- Podaj ścieżkę do samego folderu `career_data`, czyli tego, w którym leżą foldery karier albo pliki `.jsonl.gz`.
- Używaj ukośników `/` (albo podwójnych `\\`). Pojedynczy `\` zepsuje plik. Spacje w ścieżce są w porządku.
- Komenda `talia` czyta też `support_card_data.json`, `card_data.json` i `friend_data.json`. Muszą leżeć **obok** folderu `career_data`, czyli w tym przykładzie w `D:/umadump`.
- Sprawdzenie (z folderu `career`): `python tools/career.py lista` powinno pokazać Twoje kariery.

**Draft** – nic nie trzeba zmieniać w plikach, podaj ścieżkę przy imporcie koni (z folderu `draft`):
```
python tools/import_owned.py --src "D:/umadump/card_data.json"
```

---

# Career Analyzer (`career/`)

## Najczęściej używane

Podgląd na żywo podczas kariery, pod ocenę:
```
python tools/career.py skan
```
Podgląd na żywo pod PvP (900 = cel Staminy):
```
python tools/career.py skan --pvp 900
```
To samo z podpowiedziami przy eventach z wyborem:
```
python tools/career.py skan --event
python tools/career.py skan --pvp 900 --event
```
Jakie skille kupić na koniec (najwyższa ocena), z opcjami `--styl front` i `--dystans sprint`:
```
python tools/career.py skille
```
Jaką talię wziąć, pod ocenę i pod PvP:
```
python tools/career.py talia "Agnes Tachyon"
python tools/career.py talia "Agnes Tachyon" --pvp 900 --styl pace --dystans medium
```

## 1. W trakcie kariery
| Komenda | Co robi |
|---|---|
| `python tools/career.py skan` | po każdej nowej turze sam pokazuje ranking opcji; R, spacja albo Enter = przeskanuj ponownie, Ctrl+C = koniec |
| `python tools/career.py doradz` | to samo, ale jednorazowo dla obecnej tury |
| `python tools/career.py doradz --wyscigi` | dodatkowo szanse we wszystkich wyścigach i kiedy najlepiej biec |
| `python tools/career.py skan --event` (albo `doradz --event`) | gdy gra czeka na wybór w evencie: ranking wyborów i co daje każdy z nich; działa też z `--pvp 900` |
| `python tools/career.py tura -t 25 --event` | eventy z zapisanej tury: co było najlepsze i co zostało wybrane |

## 2. Skille
```
python tools/career.py skille                                  # zakup dający najwyższą ocenę
python tools/career.py skille --styl late --dystans mile       # tylko skille, które mogą zadziałać
python tools/career.py skille --styl late --tor "Tokyo 1600"   # to samo dla konkretnego toru
```

## 3. Dobór talii (5 Twoich kart + 1 pożyczona MLB)
```
python tools/career.py talia "Agnes Tachyon"                                        # ok. 1,5 min
python tools/career.py talia "Agnes Tachyon" --pvp 900 --styl pace --dystans medium # ok. 2–2,5 min
python tools/career.py talia "Agnes Tachyon" --pvp 900 --styl pace --tor "Tokyo 2400"
```
Bierze tylko karty SSR; `--sr` dodaje też SR. Jeśli koń ma kilka wersji, program wypisze ich numery – wpisz wtedy numer zamiast nazwy. Po zdobyciu nowych kart zapisz je najpierw w umadump.

## 4. Analiza skończonej kariery
```
python tools/career.py lista        # zapisane kariery (z numerami, np. 1561)
python tools/career.py score        # pełny raport pod ocenę: tury, eventy, tokeny, skille
python tools/career.py ev           # same decyzje: ile była warta każda opcja w każdej turze
python tools/career.py tura -t 41   # dokładny ranking jednej tury
python tools/career.py bogini       # którą boginię wziąć pierwszą i ile dają jej pasywy
python tools/career.py tokeny       # tokeny po fakcie (zna przyszłe oferty, więc to górna granica)
```
Bez numeru brana jest **najnowsza** kariera. Inną wybierzesz numerem z listy: `python tools/career.py score 1561`, `python tools/career.py tura 1561 -t 41`.

## 5. Gotowy koń pod PvP
```
python tools/career.py pvp                                  # ostatni koń, sam szuka najlepszego dystansu
python tools/career.py pvp --tor "Kyoto 3200" --styl front  # konkretny tor i styl
python tools/career.py ranking --tor "Tokyo 2400"           # porównanie wszystkich zapisanych koni na torze
```

## 6. Opcje trybu PvP
Działają z `skan`, `doradz`, `tura`, `talia`, zawsze razem z `--pvp`.

| Opcja | Znaczenie |
|---|---|
| `--pvp 900` | cel Staminy (trzeba podać) |
| `--power 1000` | cel Power (domyślnie 1000) |
| `--wit 1000` | cel Wit (domyślnie 1000, 0 = bez celu) |
| `--sp 3300` | cel SP z całej kariery, razem z wydanymi (domyślnie 3300, 0 = bez celu) |
| `--waga-sp 2` | ile razy ważniejsze jest każde SP niż w ocenie (domyślnie 2) |

Przykład: `python tools/career.py skan --pvp 900 --power 1100 --wit 1000 --sp 3400`

## 7. Pozostałe opcje
| Opcja | Znaczenie |
|---|---|
| `--styl` | front / pace / late / end |
| `--dystans` | sprint / mile / medium / long (skille, talia) |
| `--tor` | np. `"Tokyo 2400"` (w cudzysłowie: tor i dystans) |
| `--nawierzchnia` | turf / dirt (skille i talia; domyślnie turf) |
| `--pogoda` | stan toru: 1 firm, 2 good, 3 soft, 4 heavy |
| `--co 1` | skan: co ile sekund sprawdzać grę (domyślnie 2) |
| `--proby 4000` | więcej symulacji = dokładniej, ale wolniej (doradz, tura, skan, ev, score) |

## 8. Kontrola i aktualizacja
```
python tools/career.py selftest     # czy dane i wzory zgadzają się z grą; warto po nowej karierze
```
Po aktualizacji gry (po kolei):
```
python tools/build_db.py
python tools/raceodds.py --tory
python tools/career.py selftest
```
Po zmianie talii warto uruchomić `python tools/tune.py` (ok. 5 minut).

## Jak czytać wyniki
- Tury: różnice poniżej ok. 40–60 punktów to remis.
- Talie: remis to różnica poniżej ok. 60 punktów oceny, a w PvP poniżej ok. 0,15 długości.
- Decyzje są oceniane średnim wynikiem końcowym z setek losowych przyszłości; „±” to błąd losowania. Szczegóły: `career/knowledge/model_ev.md`.
- PvP to symulacja jednego konia bez rywali: dobra do porównania skilli i statystyk, nie do przewidywania wyniku wyścigu.
- Raporty zapisują się w `career/reports/` (nie są w repo). Wartości szacunkowe zmienisz w `career/data/config.json`.

## W Claude Code (uruchomionym w folderze `career/`)
Skróty: `/doradz` `/kariera` `/tokeny` `/talia` `/pvp` `/umamoe` (skille na kilka map naraz przez uma.moe). Możesz też po prostu zapytać własnymi słowami.

---

# Uma Draft Advisor (`draft/`)

Działa bez Claude'a: ten sam tor i te same opcje dają zawsze ten sam wynik.

## Najczęściej używane

Ranking TOP 20 koni + 5 najlepszych skilli do dziedziczenia na każdy styl:
```
python draft.py "Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Kyoto 3200, Hakodate 1800, Chukyo 1200, Kyoto 2200"
```
Po banach (zbanowane i zajęte konie):
```
python draft.py "Nakayama 2000, Tokyo 2400, Kyoto 2200" --exclude "Oguri Cap (Christmas), Mr. C.B."
```
Tylko konie, które MASZ (lista z umadump; dziedziczenie tylko od kart, które masz):
```
python draft.py "Nakayama 2000, Tokyo 2400, Kyoto 2200" --moje
```
Tylko z ręcznie podanej puli:
```
python draft.py "Nakayama 2000, Tokyo 2400, Kyoto 2200" --only "Seiun Sky, Admire Vega, Tokai Teio"
```
Które tory pickować, a które vetować:
```
python tools/rank.py maps "Nakayama 2000, Kyoto 2200, Tokyo 1600" --roster "Seiun Sky, Admire Vega" --enemy "Mr. C.B."
```

## 1. Ranking koni i dziedziczenie (`draft.py`)
| Komenda | Co robi |
|---|---|
| `python draft.py "<tory po przecinku>"` | TOP 20 koni od najlepszego (oczekiwane punkty 4/2/1 za top 3 z 10, najlepszy styl, rozdział pink sparków, score i punkty na każdym torze), potem dla każdego stylu (Front/Pace/Late/End) 5 skilli do dziedziczenia i stat targety z guide'ów CM. Można podać dowolną liczbę torów, nie tylko 7 |
| `python draft.py` | bez toru: program sam zapyta o listę torów |
| `python draft.py "..." --top 30 --inherit 8` | dłuższy ranking (domyślnie 20 koni) i więcej skilli na styl (domyślnie 5) |
| `python draft.py "..." --json` | ten sam wynik jako JSON |
| `python draft.py "..." --moje` | ranking tylko z Twoich koni (`data/owned_umas.json`); skille do dziedziczenia tylko od unikatów kart, które masz; pod listą wypisane jest, co przepadło. Można łączyć z `--exclude` i `--only` |

Dobre do wiedzenia:
- Jeden koń nie dziedziczy od własnej postaci (Tokai Teio od Tokai Teio) – weź następny skill z listy.
- Tor musi mieć hipodrom i dystans. Przy Kyoto/Hanshin/Niigata podaj `inner` albo `outer` (np. `"Kyoto 1600 outer"`), przy dirt dopisz `dirt`. Bez tego program bierze pierwszy pasujący tor i ostrzega na stderr.

## 2. Opcje strojenia modelu (`draft.py` i `rank.py umas`)
| Opcja | Znaczenie |
|---|---|
| `--exclude "A, B"` | konie zbanowane / zajęte |
| `--only "A, B"` | rankinguj tylko te konie |
| `--sparks 2` | ile rang aptitude podbijesz pink sparkami (domyślnie 2) |
| `--meta-w 0.25` | waga statystyk ranked ze strony drafter (0 = ignoruj) |
| `--track-w 0.3` | waga składnika torowego tych statystyk (0 = tylko siła ogólna konia) |
| `--evo-w 0.22` | waga evolution skilli (0 = wyłącz) |
| `--field-shift 15` | jak słabe jest pole rywali (0 = rywale to top puli) |
| `--noise 60` | losowość wyścigu (większa = bardziej spłaszczone punkty) |
| `--dist-exp 2` | stromość kary za słabą aptitude dystansu |

Przykład: ranking bez statystyk ranked, tylko aptitude, unikaty i skille: `python draft.py "Tokyo 2400, Kyoto 2200 outer" --meta-w 0`

## 3. Narzędzie szczegółowe (`tools/rank.py`)
```
python tools/rank.py umas "Tokyo 2400, Kyoto 2200 outer" --top 25   # pełna tabela + szkic drużyny 5 + 1
python tools/rank.py maps "Tokyo 2400, Kyoto 2200" --roster "Seiun Sky, Admire Vega" --enemy "Mr. C.B."
python tools/rank.py track "Kyoto 2200 outer"                       # rozbiór jednego toru: geometria, guide CM, stat targety
python tools/rank.py uma "Mihono Bourbon (Valentine)"               # karta konia (działają skróty: XOguri, SMaru, VBourbon)
python tools/rank.py backtest                                       # predykcja modelu vs wyniki meczów z data/matches.json
```
- `umas`: pkt, evo, unikat, dziedziczenie accel + speed i pink sparki dla każdego konia, najlepsi na każdym torze, szkic drużyny.
- `maps`: delta Twojego składu vs rywala na każdym torze – pickuj tory z najwyższą deltą, vetuj najniższą; `--enemy` jest opcjonalne. Zamiast `--roster` możesz dać `--moje` (skład = wszystkie Twoje konie).
- `backtest`: po każdym rozegranym meczu dopisz wynik do `data/matches.json` (tory, style, podia, punkty), żeby model dało się kalibrować.

## 4. Dane i aktualizacja
Twoje konie (po zdobyciu nowych kart najpierw zapisz je w umadump):
```
python tools/import_owned.py
```
Wczytuje `Pobrane/card_data.json` do `data/owned_umas.json`. Opcje: `--src "ścieżka\card_data.json"`, `--lista` (pokaż zapisane), `--add "Oguri Cap (Christmas)"` (dopisz ręcznie), `--remove "nazwa"`. Ręcznie dopisane konie przetrwają kolejny import.

Nowe statystyki ranked ze strony drafter.uma.guide (po kilku nowych meczach):
```
python tools/fetch_drafter.py
python tools/build_kb.py
```
Opcje: `--season "Season 2 (Grand Concert)"`, `--mode all`. Po zmianie czegokolwiek w `data/raw` albo w CSV wystarczy `python tools/build_kb.py` (wymaga `pip install openpyxl`).

Własna wiedza („X jest świetna na Y”) i guide'y CM – bez komend, edytujesz pliki:
- `data/expert_adjustments.json` – korekty per koń (bonus 0.03–0.15 + `reason`),
- `data/cm_guides.json` – guide'y CM: style, dziedziczenie, stat targety,
- `data/matches.json` – wyniki rozegranych meczów (pod backtest).

## 5. Jak czytać wyniki
- **Pkt** = oczekiwane punkty z całego zestawu (4/2/1 za top 3 z 10). Najlepszy koń ma ok. 1–1,4 pkt na tor, przeciętny ok. 0,7. Liczą się różnice w rankingu, nie wartość bezwzględna.
- Komórka toru `205 (1.5)` = score konia na torze (100 = solidny koń z A we wszystkim) i jego punkty na tym torze.
- Model nie widzi treningu ani tego, które evo masz. Z meczów wiemy, że dobrze wytrenowany słabszy koń potrafi wygrać – traktuj ranking jako punkt wyjścia.
- Model nie zna guide'ów dla każdego toru. Brak wpisu = ocena tylko z geometrii toru, aptitude i statystyk.

## W Claude Code (uruchomionym w folderze `draft/`)
```
/draft Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Kyoto 3200, Hakodate 1800, Chukyo 1200, Kyoto 2200
/mapy tory: Nakayama 2000, Kyoto 2200, Tokyo 1600 | my: Seiun Sky, Admire Vega | oni: Mr. C.B.
/kon XOguri
```
- `/draft` – ranking, dziedziczenie per koń, szkic drużyny 5 + 1, bany i stat targety, z krytyczną weryfikacją względem guide'ów. Dopisz „tylko moje konie”, a Claude użyje `--moje`.
- `/mapy` – które tory pickować i vetować.
- `/kon` – karta konia.
- Możesz też pytać własnymi słowami, np. „mamy już Vegę i Teio, kogo dobrać pod te mapy?”.

Więcej szczegółów: [`draft/README.md`](draft/README.md), [`career/README.md`](career/README.md).
