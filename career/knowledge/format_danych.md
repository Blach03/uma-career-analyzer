# Format danych (umadump)

Folder: `manifest.json`, `events.json`, `log.json`, `veteran.json`, `turns/turn_TTT_RRR.json`. Plik `.jsonl.gz`: te same dane, jedna linia = `type` (manifest / turn / log / events / veteran) + `data`.

- **Zapis z decyzją** = ostatnia rewizja tury z `playing_state == 1` i pustym `unchecked_event_array`. Ostatni zapis tury jest już PO decyzji.
- `home_info.command_info_array`: opcje. `command_type` 1 trening, 3 wyjście (latem: odpoczynek), 4 wyścig, 7 odpoczynek, 8 infirmary.
- Trening `command_id`: 101 Speed, 105 Stamina, 102 Power, 103 Guts, 106 Wit; lato 601–605 = Speed, Stamina, Power, Guts, Wit.
- `target_type`: 1–5 Speed, Stamina, Power, Guts, Wit; 10 energia, 20 mood, 30 SP. Pełny przyrost = `params_inc_dec_info_array` + to samo pole w `venus_data_set.command_info_array`.
- `venus_data_set`: `spirit_info_array` (sloty 1–8 fragmenty, 9–14 kryształy, 15 mądrość), `venus_chara_command_info_array` (jaki token daje opcja, `is_boost` = podwójny), `venus_chara_info_array` (poziomy bogiń).
- Id tokenu: 1–6 czerwone, 9–14 niebieskie, 17–22 żółte; w każdej szóstce Speed, Stamina, Power, Guts, Wit, SP.
- `events.json`: `choice_observations` ma możliwe nagrody każdego wyboru, bez szans.
- Nagroda za wyścig bywa zapisana dopiero w następnej turze – narzędzie bierze ją z eventu po wyścigu.
- % porażki (dopasowane do danych, `selftest` to sprawdza): `ceil((100−E)·(x0−E)/40)`, `x0` = `failure_rate/10` z bazy gry; 0, gdy E ≥ x0.
