# Dobór talii (`talia`)

## Jak liczy
1. Karty: `support_card_data.json` z Pobranych (Twoje poziomy; SSR i SR) oraz wszystkie wydane SSR na MLB jako jedna pożyczona. Dwie karty tej samej postaci i karta samego konia są zabronione (0 takich przypadków w 183 zapisanych koniach).
2. Dla każdej talii symuluje całe kariery w Grand Masters od T1 tą samą strategią co `doradz` / `skan`.
3. Do statystyk końcowych dodaje najlepszy zakup skilli za zdobyte SP: skille konia, hinty z treningów tej symulacji, skille z eventów kart, z kosztami i zniżkami.
4. Szuka: każda karta na próbę, potem zamiany po jednej karcie, na koniec 8 najlepszych na 4000 nowych karier.
5. PvP: tylko karty SSR (`--sr` dodaje SR). Szukanie kończy się, gdy runda poprawia wynik o mniej niż 0,05 długości, a potem wszystkie karty do pożyczenia są sprawdzane jeszcze raz na znalezionej talii (talii startowej brakuje Staminy, więc pierwszy odsiew faworyzuje karty Stamina).

- **Ocena:** punkty oceny za statystyki i skille.
- **PvP:** wszystko w długościach na mecie z symulatora wyścigów (`--tor`, a przy `--dystans` średnia z 3 torów). Cele Stamina, Power 1000, Wit 1000 i SP 3300 (`--power`, `--wit`, `--sp`) i kary za braki jak w `skan --pvp`, przeliczone na długości według tego, ile dają statystyki: zysk z +100 do Speed, Power, Guts i Wit w wyścigu podzielony przez ich wagę w ocenie (Tokyo 2400: 100 pkt ≈ 0,09 długości, Hanshin 3200: ≈ 0,2). Bonus konia do treningów (np. Speed +20%) jest w każdym symulowanym treningu. Tabela „Ile kart Wit” porównuje najlepsze znalezione talie z o jedną mniej i więcej kartą Wit. 300 SP jest odłożone na dziedziczone unikaty (`RESERVE`).

## Sprawdzenie
- 39 zapisanych karier Grand Masters z ich prawdziwymi taliami: statystyki modelu różnią się średnio o −55 / −81 / −54 / −9 / +80 (Speed / Stamina / Power / Guts / Wit). Gracz osiąga średnio ok. 800 oceny więcej niż symulator.
- Wartość zakupu skilli: ok. 90% tego, co naprawdę było do kupienia w 4 karierach. Reszta to sparki rodziców i skille z wyścigów, niezależne od talii.
- Suma wartości skilli a pełny bieg z całym zestawem: korelacja 1,0 (32 zestawy, Tokyo 2400).
- Szersze przeszukanie (dwa razy więcej kart i trzy talie naraz) dało tę samą najlepszą talię.

## Szacunki i braki
- Złoty skill z eventu: 85% (13 z 15 w zapisach), biały 30% (7 z 24). Lista skilli z eventów: GameTora (`data/card_events.json`), pobrana 2026-12-27; po nowych kartach trzeba ją odświeżyć.
- Nagrody statystyk z eventów są średnie, takie same dla każdej karty SSR. Karta z wyjątkowo dobrymi eventami jest zaniżona.
- Karty friend i group inne niż Progenitors and Guides (Riko Kashimoto, Light Hello, Team Sirius, Tazuna…) nie są brane pod uwagę: model nie zna ich eventów. Progenitors and Guides jest zawsze w talii.
- Rodzice: przyjęte po 23 do każdej statystyki na start (w zapisach razem 108–126) i jednakowe inspiracje. Przy dużej liczbie sparków Stamina podaj odpowiednio niższe `--pvp`.
- Symulator wyścigu nie widzi rywali, a warunki zależne od innych koni mają stałą szansę (`knowledge/pvp.md`).
- Aptitude wybranego stylu, dystansu i nawierzchni: co najmniej A (zakładane różowe sparki).
- `SPEED_SKILLS = 3`: średnia liczba skilli prędkości w trakcie kariery, od niej zależy Mejiro Ramonu.
