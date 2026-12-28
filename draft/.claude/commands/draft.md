---
description: Rekomendacja koni + dziedziczenia pod 7 torów Uma Draftu
argument-hint: <tor1>, <tor2>, ... (np. Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Chukyo 1800 dirt)
---
Tory w tym drafcie: $ARGUMENTS

Postępuj zgodnie z sekcją „Procedura: mam 7 map – kogo brać?” w CLAUDE.md:
1. Rozbij listę torów (separator: przecinek lub nowa linia) i uruchom `python3 tools/rank.py umas <tory> --top 25`.
2. Dla każdego toru `python3 tools/rank.py track "<tor>"` + przeczytaj `knowledge/track_guides.md` i `knowledge/inherit_guide.md`.
3. Krytycznie zweryfikuj ranking i odpowiedz po polsku: shortlista 10–15 koni, dziedziczenie per koń, szkic drużyny 5+1, propozycje banów, stat targety, niepewności.
Jeśli podam też bany/zajęte konie („bez: …”) – użyj `--exclude`.
Jeśli mówię o „moich koniach” / „tylko tych, które mam” – użyj `--moje` (lista z `data/owned_umas.json`; po nowych kartach: `python tools/import_owned.py`).
