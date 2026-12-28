# Mechaniki potrzebne do oceny koni pod tor

## Fazy wyścigu (D = dystans)
| Faza | Zakres | Co ważne |
|---|---|---|
| Early (0) | 0 – D/6 | walka o pozycję, Front skille early |
| Mid (1) | D/6 – 2D/3 | pozycjonowanie, recovery, mid-race velocity (Kiss for Courage, Operation Cacao itp.) |
| **Late (2)** | 2D/3 – 5D/6 | **start spurtu = strefa akceleracji („accel zone”)** – accel skille muszą odpalić tu, najlepiej w pierwszych ~40 m |
| Last spurt (3) | 5D/6 – meta | velocity, duel na prostej (Guts) |

W Excelu: „Spurt Start” = 2D/3, „Spurt Details” = co jest na torze w tym miejscu (Corner / Final Corner / Straight / Final Straight, + Downhill/Uphill).
W `data/tracks.json`: `late_race_start_m`, `feature_at_late_race_start`, `final_corner_delay_m` (o ile metrów final corner zaczyna się PO starcie late-race; ujemne = final corner zaczyna się jeszcze w mid-race), `final_straight_len_m`.

## Jak odczytać timing accela
- Accel odpalony w mid-race (przed 2D/3) jest praktycznie zmarnowany.
- 0–40 m po starcie late-race: idealnie (timing 1.0). 40–90 m: ok (0.6). >150 m: „delayed” – Excel oznacza takie accele na niebiesko.
- Late-race corner accele (Angling, Let's Pump, Moving Past) są świetne, gdy late-race zaczyna się NA łuku (tory „Corner 3”: Nakayama 2000/2500, Hanshin 2200, Kyoto 2200, Tokyo 2400).
- Red Shift odpala na początku final corner niezależnie od fazy – dobry tylko gdy final corner zaczyna się ≈ na starcie late-race (Tokyo 2400: +25 m). Na Hanshin/Kyoto 2200 (+83 m) i Nakayama 2000 (+117 m) jest „delayed”, a na torach, gdzie final corner zaczyna się w mid-race – zmarnowany.
- Accele „start final straight” (Victoria por plancha, Louder! Tracen Cheer!, Give Mummy a Hug) są dobre tylko gdy final straight zaczyna się ≈ 2D/3 (Chukyo 1200, sprinty/mile z długą prostą).
- Victory Cheer! (Kitasan) = prosta przeciwległa (backstretch) w late-race – tory Long, gdzie late-race zaczyna się na prostej (Kyoto 3000/3200, Hanshin 3200, Nakayama 2500, 2600-ki).

## Dziedziczone unikaty (green sparks)
- Tylko z legacy 3★. Unikaty rodziców są od startu kariery, dziadków – przez inheritance event (losowo).
- Efekt osłabiony: −0.2 (recovery −0.04), czas trwania −40%, koszt bazowo 200 SP (≥10% zniżki).
- Unikaty wieloefektowe (speed+accel) tracą na każdym efekcie → zwykle słabe jako inherit (wyjątek: brak innych acceli, np. sprint dla Frontów).
- Nie można dziedziczyć od tej samej postaci (koń nie może być własnym rodzicem).
- Czas trwania wszystkich skilli skaluje się × (dystans/1000) → na 3200 m skille trwają 3.2× bazowego czasu (dlatego np. Long Straightaways bywa lepsze niż Ramp Up na długich torach).

## Pozycje (warunki order/order_rate) – w drafcie biega 10 koni
| Styl | typowo pozycja | order_rate |
|---|---|---|
| Front | 1-2 | 0-20% |
| Pace | 3-5 | 20-50% |
| Late | 6-8 | 50-80% |
| End | 8-10 | 70-100% |
Uwaga: kolumna „Position” w Excelu liczona jest dla CM (9 koni) – w drafcie (10 koni) zakresy przesuwają się o ~1 miejsce.

## Aptitude (mnożniki z mechaniki gry)
| Ranga | Dystans → prędkość | Nawierzchnia → moc/accel | Styl → wit |
|---|---|---|---|
| S | 1.05 | 1.05 | 1.10 |
| A | 1.00 | 1.00 | 1.00 |
| B | 0.90 | 0.90 | 0.85 |
| C | 0.80 | 0.80 | 0.75 |
| D | 0.60 | 0.70 | 0.60 |
| E | 0.40 | 0.50 | 0.40 |
`rank.py` zakłada domyślnie 2 podniesienia rangi z pink sparków (`--sparks N`), przydzielane tam, gdzie dają najwięcej. Kolumna „Base Pink Spark Odds” w Excelu = bazowa szansa na pink spark.

## Długość ostatniej prostej a styl
- < 300 m (Hakodate 262, Sapporo 266, Fukushima 292, Kokura 293): mocno Front/Pace.
- 300–360 m (Nakayama 310, Kyoto inner 328, Hanshin inner 356, Niigata inner 358): lekko Front/Pace.
- 360–450 m (Kyoto outer 403, Chukyo 412, Ooi 386): neutralnie.
- > 450 m (Hanshin outer 473, Tokyo 525/501, Niigata outer 658): Late/End + duel (Guts) na prostej; Fronty słabsze.

## Stat targety z guide'ów CM (orientacyjnie)
| Tor (CM) | Speed | Stamina | Power | Guts | Wit |
|---|---|---|---|---|---|
| Nakayama 1200 (CM16) | 1300 | 400 | 1100+ | 600+ | 1200+ |
| Chukyo 1200 (CM21) | 1600 | wg kariery | 1200 | 600+ | 1200 |
| Tokyo 1600 dirt (CM22) | 1600 | 650+ | 1200 | 600+ | 1000 |
| Hanshin 1600 (CM18) | 1550+ | 600 | 1100+ | 600 | 1100+ |
| Nakayama 2000 (CM23) | 1500 | 700 | 1200 | 600+ | 1200 |
| Hanshin 2200 (CM15) | – | 800 | 1000+ | 600+ | 1100+ |
| Kyoto 2200 (CM19) | 1500+ | 850 | 1000+ | 600 | 1000+ (+1 złoty recovery) |
| Tokyo 2400 (CM13) | – | ~800 + złoty recovery | – | wysoko (długi duel) | – |
| Nakayama 2500 (CM20) | 1500+ | ~900 | 1000+ | 600–900 | 1000+ (+1 złoty recovery) |
| Hanshin 3200 (CM11) | – | ~1100 + złoty i biały recovery | bardzo ważne | 600+ | ważne |
| Oi 2000 dirt (CM17) | 1500+ | 800 + złoty recovery lub 1000 | 1000 | 600 | 1000 |
W drafcie trenujesz na żywo pod 7 torów naraz – stamina musi starczyć na najdłuższy tor, na którym koń realnie ma walczyć o podium.

## Threshold stat (kolumna Excela / `threshold_stats` w tracks.json)
Każdy tor ma 1-2 statystyki „progowe” – wg cheat sheetu warto mieć je wysoko na danym torze (gra daje bonus za ich poziom). Traktuj jako tie-breaker przy wyborze rozkładu statystyk.
