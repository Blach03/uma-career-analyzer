# Przykład: surowy wynik rank.py (przed korektą przez Claude)

`python3 tools/rank.py umas "Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Kyoto 3200, Hakodate 1800, Chukyo 1200, Kyoto 2200"`

## Tory

1. Nakayama 2000 Turf (Inner) [Medium, Right, prosta 310 m, late-race start na: corner]
2. Tokyo 2400 Turf [Medium, Left, prosta 525 m, late-race start na: corner]
3. Hanshin 1600 Turf (Outer) [Mile, Right, prosta 473 m, late-race start na: final corner]
4. Kyoto 3200 Turf (Outer) [Long, Right, prosta 403 m, late-race start na: straight]
5. Hakodate 1800 Turf [Mile, Right, prosta 262 m, late-race start na: corner]
6. Chukyo 1200 Turf [Sprint, Left, prosta 412 m, late-race start na: final straight]
7. Kyoto 2200 Turf (Outer) [Medium, Right, prosta 403 m, late-race start na: corner]

## Top 15 koni (średnia z 7 torów; 100 ≈ solidny koń z A we wszystkim)

| # | Koń | Styl | Śr. | T1 | T2 | T3 | T4 | T5 | T6 | T7 | Unikat |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Mihono Bourbon | Front | 137 | 152 | 140 | 140 | 145 | 157 | 75 | 147 | G00 1st. F∞; |
| 2 | Mihono Bourbon (Valentine) | Front | 126 | 142 | 130 | 123 | 141 | 140 | 67 | 137 | Operation Cacao |
| 3 | Kitasan Black (New Year) | Front | 121 | 153 | 135 | 135 | 124 | 152 | 7 | 142 | Bring on the Banquet! |
| 4 | Maruzensky (Summer) | Front | 121 | 139 | 121 | 124 | 65 | 141 | 122 | 134 | A Kiss for Courage |
| 5 | Seiun Sky | Front | 120 | 147 | 135 | 135 | 124 | 152 | 0 | 142 | Angling and Scheming |
| 6 | Fuji Kiseki | Pace | 119 | 135 | 138 | 137 | 8 | 140 | 142 | 134 | Lights of Vaudeville |
| 7 | Inari One | Late | 117 | 137 | 142 | 136 | 133 | 132 | 1 | 139 | Now We're Cruisin'! |
| 8 | Ines Fujin | Front | 117 | 147 | 131 | 128 | 133 | 145 | 0 | 138 | All Charged! It's Go Time! |
| 9 | King Halo | Late | 117 | 126 | 131 | 125 | 62 | 121 | 125 | 128 | Prideful King |
| 10 | Symboli Rudolf | Late | 117 | 137 | 142 | 133 | 130 | 129 | 8 | 139 | Behold Thine Emperor's Divine Might |
| 11 | Narita Brian | Late | 116 | 135 | 140 | 131 | 131 | 130 | 8 | 137 | Shadow Break |
| 12 | Oguri Cap (Christmas) | Late | 115 | 144 | 134 | 116 | 129 | 112 | 24 | 146 | Festive Miracle |
| 13 | Fine Motion (Wedding) | Pace | 114 | 129 | 137 | 141 | 123 | 139 | 1 | 128 | Best Day Ever |
| 14 | Maruzensky | Front | 114 | 127 | 132 | 112 | 57 | 138 | 106 | 127 | Red Shift/LP1211-M |
| 15 | Oguri Cap | Pace | 114 | 129 | 132 | 127 | 123 | 131 | 27 | 127 | Triumphant Pulse |

## Proponowane dziedziczenie (unikaty z legacy) – per koń

- **Mihono Bourbon** (Front) – accel: Angling and Scheming (0.76), Red Shift/LP1211-M (0.36), Victoria por plancha ☆ (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Mile B→A, Long B→A; nadal słabo: Sprint C
- **Mihono Bourbon (Valentine)** (Front) – accel: Angling and Scheming (0.76), Red Shift/LP1211-M (0.36), Victoria por plancha ☆ (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Mile B→A, Long B→A; nadal słabo: Sprint C
- **Kitasan Black (New Year)** (Front) – accel: Angling and Scheming (0.76), Red Shift/LP1211-M (0.36), Victoria por plancha ☆ (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Mile C→A; nadal słabo: Sprint E
- **Maruzensky (Summer)** (Front) – accel: Angling and Scheming (0.76), Victoria por plancha ☆ (0.24), Give Mummy a Hug ♡ (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Sprint B→A, Medium B→A; nadal słabo: Long C
- **Seiun Sky** (Front) – accel: Red Shift/LP1211-M (0.36), Victoria por plancha ☆ (0.24), Give Mummy a Hug ♡ (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Mile C→A; nadal słabo: Sprint G
- **Fuji Kiseki** (Pace) – accel: Budding Blossom (0.39), Red Shift/LP1211-M (0.36), Shooting for Victory! (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Sprint B→A, Medium B→A; nadal słabo: Long E
- **Inari One** (Late) – accel: Moving Past, and Beyond (0.56), Let's Pump Some Iron! (0.25), Louder! Tracen Cheer! (0.22); speed: Behold Thine Emperor's Divine Might (0.53), The Duty of Dignity Calls (0.50); pink sparki: Mile B→A, Late B→A; nadal słabo: Sprint F
- **Ines Fujin** (Front) – accel: Angling and Scheming (0.76), Red Shift/LP1211-M (0.36), Victoria por plancha ☆ (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Long C→A; nadal słabo: Sprint G
- **King Halo** (Late) – accel: Moving Past, and Beyond (0.56), Let's Pump Some Iron! (0.25), Flowery☆Maneuver (0.13); speed: Behold Thine Emperor's Divine Might (0.53), The Duty of Dignity Calls (0.50); pink sparki: Mile B→A, Medium B→A; nadal słabo: Long C
- **Symboli Rudolf** (Late) – accel: Moving Past, and Beyond (0.56), Let's Pump Some Iron! (0.25), Louder! Tracen Cheer! (0.22); speed: The Duty of Dignity Calls (0.50), Shadow Break (0.50); pink sparki: Mile C→A; nadal słabo: Sprint E
- **Narita Brian** (Late) – accel: Moving Past, and Beyond (0.56), Let's Pump Some Iron! (0.25), Louder! Tracen Cheer! (0.22); speed: Behold Thine Emperor's Divine Might (0.53), The Duty of Dignity Calls (0.50); pink sparki: Sprint F→E, Mile B→A; nadal słabo: Sprint E
- **Oguri Cap (Christmas)** (Late) – accel: Moving Past, and Beyond (0.56), Let's Pump Some Iron! (0.25), Louder! Tracen Cheer! (0.22); speed: Behold Thine Emperor's Divine Might (0.53), The Duty of Dignity Calls (0.50); pink sparki: Sprint E→D, Long B→A; nadal słabo: Sprint D
- **Fine Motion (Wedding)** (Pace) – accel: Budding Blossom (0.39), Red Shift/LP1211-M (0.36), Shooting for Victory! (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Long C→A; nadal słabo: Sprint F
- **Maruzensky** (Front) – accel: Angling and Scheming (0.76), Victoria por plancha ☆ (0.24), Give Mummy a Hug ♡ (0.24); speed: Triumphant Pulse (0.54), ∴win Q.E.D. (0.54); pink sparki: Sprint B→A, Medium B→A; nadal słabo: Long C
- **Oguri Cap** (Pace) – accel: Budding Blossom (0.39), Red Shift/LP1211-M (0.36), Shooting for Victory! (0.24); speed: ∴win Q.E.D. (0.54), Barcarole of Blessings (0.53); pink sparki: Sprint E→D, Long B→A; nadal słabo: Sprint D

## Najlepsi per tor (top 5)

- T1 Nakayama 2000 Turf (Inner): Kitasan Black (New Year) 153, Mihono Bourbon 152, Seiun Sky 147, Ines Fujin 147, Oguri Cap (Christmas) 144
- T2 Tokyo 2400 Turf: Admire Vega 145, Narita Taishin 143, Inari One 142, Symboli Rudolf 142, El Condor Pasa (Fantasy) 141
- T3 Hanshin 1600 Turf (Outer): Admire Vega 148, Fine Motion (Wedding) 141, Mihono Bourbon 140, Taiki Shuttle (Camping) 138, Fuji Kiseki 137
- T4 Kyoto 3200 Turf (Outer): Mihono Bourbon 145, Kitasan Black 145, Mihono Bourbon (Valentine) 141, Seiun Sky (Ballroom) 134, Narita Taishin 133
- T5 Hakodate 1800 Turf: Mihono Bourbon 157, Seiun Sky 152, Kitasan Black (New Year) 152, Ines Fujin 145, Silence Suzuka 142
- T6 Chukyo 1200 Turf: Fuji Kiseki 142, Nishino Flower 141, Seeking the Pearl 135, Taiki Shuttle (Camping) 131, Curren Chan (Wedding) 131
- T7 Kyoto 2200 Turf (Outer): Mihono Bourbon 147, Oguri Cap (Christmas) 146, Seiun Sky 142, Kitasan Black (New Year) 142, Narita Taishin 140

## Szkic składu (6 = 5 + ławka, maksymalizuje punkty top-3 na każdym torze)

Mihono Bourbon (Front), Fuji Kiseki (Pace), Inari One (Late), King Halo (Late), Fine Motion (Wedding) (Pace), Maruzensky (Summer) (Front)

_Heurystyka: aptitude × (unikat na tym torze + bias stylu od długości prostej + dostęp do acceli + statystyki draftu S3 + złote skille). Traktuj jako punkt wyjścia._
