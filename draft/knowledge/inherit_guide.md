# Dziedziczenie – co brać pod zestaw torów

Pełne, policzone per tor dane: `data/inherit_uniques.json` (pole `track_timing` i `alternatives[].track_timing`, `style_fit`), opisy i tiery: `data/inherit_notes.json`.

## Zasada wyboru
1. Policz, na ilu z 7 torów inherit ma timing ≥ 0.6 dla stylu konia (`rank.py` robi to automatycznie: liczba w nawiasie = średnia wartość na tor).
2. Rodzice (2 legacy) = 2 pewne unikaty. Bierz **jeden accel pasujący do większości torów + drugi accel lub velocity, który łata pozostałe tory**. Dziadkowie = losowo, traktuj jako bonus.
3. Nie dziedzicz od tej samej postaci, nie dziedzicz Festive Miracle, nie dziedzicz wieloefektowych unikatów, chyba że brak innych acceli.

## Accele (unikaty)
| Inherit | Od kogo | Styl | Kiedy dobry |
|---|---|---|---|
| Angling and Scheming | Seiun Sky | Front (1. miejsce) | late-race na łuku (Corner 3 tory, Tokyo 2400, sprinty gdzie late-race w połowie final corner) |
| Let's Pump Some Iron! | Mejiro Ryan | Late/End (~7. miejsce z 10) | jak wyżej |
| Moving Past, and Beyond | Mejiro Dober | Late/Pace (50-70%) | late-race na łuku, który NIE jest final corner (Hanshin/Kyoto 2200, Nakayama 2000/2500, Tokyo 2400) |
| Red Shift/LP1211-M | Maruzensky | Front/Pace/Late (top 5, ≤50%) | final corner ≈ start late-race (Tokyo 2400, Hanshin 2400, Tokyo 2300) |
| Shooting for Victory! | Taiki Shuttle | Pace (≥3., ≤40%) | 2. połowa final corner w late-race (Nakayama 1200, Tokyo 1600 dirt) |
| Budding Blossom | Nishino Flower | Pace | j.w. + start final straight (Chukyo 1200, Tokyo 1600) |
| Louder! Tracen Cheer! | King Halo (Cheerleader) | End/Late (poza top 70% od połowy) | final straight ≈ start late-race (Chukyo 1200, Tokyo 1600) |
| Victory Cheer! | Kitasan Black | Front (top 2) | backstretch w late-race (Long) |
| Victoria por plancha ☆ / Give Mummy a Hug ♡ | El Condor Pasa / Super Creek (Halloween) | Front/Pace | sprint, gdy brak innych acceli (osłabione do 0.05/0.1) |

## Velocity (unikaty)
| Inherit | Od kogo | Styl | Uwagi |
|---|---|---|---|
| The Duty of Dignity Calls | Mejiro McQueen | wszystkie (≤30% dystansu do lidera) | słaby, gdy final corner = strefa accela |
| Behold Thine Emperor's Divine Might | Symboli Rudolf | Late/End | długie proste |
| Shadow Break | Narita Brian | Pace/Late/End | pomaga też warunkom Leap Forward |
| ∴win Q.E.D. | Biwa Hayahide | Front/Pace (top 4) | Long (CM20) |
| Barcarole of Blessings | T.M. Opera O (New Year) | Front/Pace (≤40%) | 400 m do mety, stabilny |
| Triumphant Pulse | Oguri Cap | Pace/Late (2.-5.) | 200 m do mety, stabilny |
| Wherever This Wonder Leads | Mejiro Dober (Camping) | Pace/Late/End | downhill po 60% w mid-race (Hanshin 2200, Kyoto 2200, Hanshin 1600) – gwarantowany carryover |
| Nemesis | Narita Taishin | Late/End | final corner przy wyprzedzaniu |

## Białe / złote skille do dziedziczenia lub hintów (z guide'ów CM)
- Front: Taking the Lead (Kitasan Black ma wrodzone; Mejiro Palmer / Mihono Bourbon przekazują), Escape Artist, Final Push / Unrestrained, Leader's Pride / Top Runner.
- Pace: Head-On / Neck and Neck (Agnes Tachyon, K.S. Miracle), Prepared to Pass, Speed Star.
- Late/End: Take the Chance / From the Brink (Marvelous Sunday, Eishin Flash), Slick Surge / On Your Left!, Leap Forward / Lightning Surge (najpewniejszy backline accel; Shadow Break lub Nemesis pomagają spełnić warunek), Straightaway Spurt / Encroaching Shadow (End, tory z prostą w late-race), Uma Stan, Daring Strike.
- Uniwersalne: Nimble Navigator / No Stopping Me! (Yukino Bijin), Professor of Curvature, Corner Acceleration, Triple 7s (Xmas Oguri / Summer Maru).
- Recovery: na Medium/Long co najmniej 1 złoty recovery (Swinging Maestro, Breath of Fresh Air, Race Planner, Sleeping Lion…) – patrz `data/skills_blue.csv`.
- Zielone (pasywne): Left-/Right-Handed, sezon, hipodrom (np. Tokyo/Nakayama Racecourse) – `data/skills_green.csv`. Przy 7 torach licz, ile z nich spełnia warunek.
