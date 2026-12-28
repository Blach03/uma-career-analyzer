# Uma Draft – format i co z niego wynika dla pickowania

Źródło: uma.guide „Uma Draft and UmaLeague Explained” + statystyki drafter.uma.guide (Sezon 3, Grandmasters, 267 meczów, stan na 16.12.2026).

## Zasady (skrót)
- 2 drużyny × 5 graczy, każdy trenuje 1 konia na żywo (limit czasu – reset kosztuje czas).
- Tory: losowany jest **tiebreaker** (biegany jako ostatni). Każda drużyna pickuje 4 tory i vetuje 1 tor przeciwnika → 3 + 3 + tiebreaker = do 7 wyścigów.
- Konie: bany naprzemiennie → picki snake (T1: 1, potem po 2) → każda drużyna vetuje 1 konia rywala → 2 dodatkowe picki. Każda drużyna ma 6 koni na 5 graczy (1 na ławce).
- **Wszystkie 10 koni biega w KAŻDYM wyścigu.** Punkty: 1. miejsce 4 pkt, 2. – 2 pkt, 3. – 1 pkt. Pierwsza drużyna z 25 pkt wygrywa.
- Sezon 3 (Grandmasters): błogosławieństwa bogiń (dodatkowa opcja toru o dystansie tiebreakera / wszystko Sunny+Firm / tajny ban tiebreakera). W rankingu S3 zbanowany skill **Runaway** (konie z nim można pickować).

## Konsekwencje dla wyboru koni
1. **Jeden koń = 7 różnych torów, ale liczy się miejsce, nie średnia.** Punktują tylko top 3 z 10 (4/2/1), więc wygrana na 1-2 torach > 3× 3. miejsce; koń z A/B tylko na jednym dystansie (np. sprint specjalista) może być wart więcej niż „średniak” na wszystkich. Sparki warto kierować w główny dystans (S), a tory poniżej C-aptitude odpuścić. `rank.py` modeluje to jako oczekiwane punkty (patrz CLAUDE.md). Aptitude dystansu/nawierzchni jest najważniejsze (B→A da się naprawić pink sparkami, C→A trudno, D i niżej praktycznie nie).
2. Liczy się **top 3 drużyny w każdym wyścigu**, więc skład może się specjalizować: 2-3 konie „ciągną” Medium/Long, 1-2 sprint/mile, 1 na dirt – byle na każdym torze były ≥2 realne szanse na podium.
3. **Tłok stylu**: dwóch Frontów walczy o 1. miejsce (Angling and Scheming odpala tylko na 1. pozycji); 3+ Frontów w drużynie to marnowanie picków. Backlinerzy (Late/End) zależą od dostępnych acceli na danym torze.
4. Ponieważ tracki są znane przed draftem koni, pickuj konie, których **unikat trafia w geometrię większości z 7 torów** (patrz `rank.py track ...`).
5. Ławka (6. koń) = ubezpieczenie na veto przeciwnika – zostaw wartościowego „flexa”.

## Konsekwencje dla wyboru torów
- Wybieraj tory, na których Twój skład (lub konie, które planujesz wziąć) ma przewagę; vetuj tor, który najbardziej pasuje do oczywistych picków rywala.
- Dirt i sprint są ryzykowne: jeden z Twoich dirtów prawdopodobnie zostanie zvetowany, a tiebreaker rzadko jest dirtem (komentarz z recapu UmaLeague S2). Sprinty są rzadkie (w danych S3 kilkanaście–kilkadziesiąt startów na konia).
- Tory z krótką prostą (Nakayama, Hakodate, Fukushima, Kokura, Sapporo ~260-310 m) faworyzują Front/Pace; długa prosta (Tokyo 525 m, Hanshin/Kyoto outer, Niigata outer 658 m) – Late/End.

## Meta S3 (drafter.uma.guide, Season 3, 267 meczów)
Najczęściej obecne (pick+ban): Mihono Bourbon (Valentine) 97%, Ines Fujin (Valentine) 94%, Mr. C.B. 88%, Oguri Cap (Christmas) 81%, Kitasan Black (New Year) 78%, Symboli Rudolf 72%, Seiun Sky 68%, Tokai Teio 66%, Admire Vega 63%, Silence Suzuka 51%.
Najwięcej punktów na grę (min. ~20 gier): Narita Taishin 7.16, Ines Fujin (Val) 6.70, Mihono Bourbon 6.64, Kitasan (NY) 6.43, Air Groove (Wedding) 6.33, Fine Motion (Wedding) 5.94, Mihono Bourbon (Val) 5.88, Admire Vega 5.63.
Najczęściej pickowane hipodromy: Nakayama 24.5%, Kyoto 17.5%, Hanshin 13.7%, Hakodate 10.7%, Tokyo 10.4%; dirt (Ooi, Kawasaki, Funabashi, Morioka) < 1%.
Pełne dane: `data/draft_stats_s3.csv`, `data/draft_stats_s3_sprint.csv`, `data/draft_track_stats_s3.csv`.


## Wnioski z rozegranych meczów (`data/matches.json`)
### 17.12.2026 – 17:25 (Hakodate 1000, Hanshin 2400 outer, Fukushima 1200, Chukyo 2200, Chukyo 1600, Tokyo 2500; 6 wyścigów)
- Przegrana drużyna straciła mecz na T5 i T6 (0-7 i 0-7): zwycięska miała po 3 konie w top 3 na Chukyo 1600 i Tokyo 2500, przegrana nie miała tam nikogo. **Każdy tor potrzebuje ≥2 realnych kandydatów na podium**, a 3 konie na jednym torze = 7 pkt.
- Fuji Kiseki (Sprint B, Mile A) wygrała 3 wyścigi, w tym sprint i mile, przed koniami z Sprint A. Air Groove (Wedding) (Sprint C) weszła na podium 3 razy. Aptitude B/C kosztuje mniej, niż zakładał stary model (wykładnik dystansu 3 → 2); unikaty i styl robią dużo.
- Wygrywali też specjaliści z niskim bazowym aptitude, którzy najpewniej skupili sparki: Sakura Chiyono O (Sprint E) wygrała Hakodate 1000, Mejiro Ardan (Long D) wygrała Tokyo 2500. Strategia „skup sparki na jednym dystansie” działa.
- Nishino Flower (typ. sprint specjalista) zdobyła tylko 2 pkt: jej unikat wymaga `blocked_side_continuetime>=2 s` w mid-race i odpala się rzadko → w danych mnożnik wiarygodności 0.65 dla takich warunków.
- Rywale nie optymalizowali torów: nikt nie wziął Narita Brian, Symboli Rudolf, Special Week (Commander), Taiki Shuttle (red), Sakury Bakushin O. Banowano za to Seeking the Pearl i Taiki Shuttle (Camping) (najlepsze sprinty wg `rank.py`) oraz Maruzensky (Summer) i Mihono Bourbon (Valentine). Pole rywali jest więc słabsze niż „top puli” → `--field-shift`.
