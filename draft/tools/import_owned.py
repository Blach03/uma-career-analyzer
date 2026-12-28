#!/usr/bin/env python3
"""Importuje listę koni, które MASZ, z eksportu umadump (card_data.json) do data/owned_umas.json.

  python tools/import_owned.py                       # szuka card_data.json w Pobranych (Downloads)
  python tools/import_owned.py --src "D:\\inny\\card_data.json"
  python tools/import_owned.py --add "Oguri Cap (Christmas)"      # dopisz konia ręcznie (np. nowy, którego jeszcze nie ma w eksporcie)
  python tools/import_owned.py --remove "Vodka"                   # usuń z listy
  python tools/import_owned.py --lista                            # pokaż zapisaną listę

Po zdobyciu nowych kart: najpierw zapisz je w umadump, potem uruchom ten skrypt ponownie.
Listy używają opcje --moje w draft.py i tools/rank.py (umas, maps): ranking tylko z Twoich koni,
a dziedziczenie tylko od unikatów kart, które masz.
Import nadpisuje listę wczytaną z eksportu, ale zachowuje konie dopisane ręcznie przez --add.
"""
import argparse, json, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "owned_umas.json"
UMAS = {u["id"]: u for u in json.load(open(ROOT / "data" / "umas.json", encoding="utf-8"))}
DEFAULT_SRC = Path.home() / "Downloads" / "card_data.json"


def load_current():
    return json.load(open(OUT, encoding="utf-8")) if OUT.exists() else {"umas": []}


def save(d):
    d["updated"] = date.today().isoformat()
    d["umas"].sort(key=lambda u: u["name"])
    OUT.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def find_uma(q):
    import re
    s = re.sub(r"[^a-z0-9]", "", q.lower())
    for u in UMAS.values():
        if re.sub(r"[^a-z0-9]", "", u["name"].lower()) == s or u["id"] == q:
            return u
    sys.exit(f"Nie znam konia: '{q}' (użyj nazwy jak w grze, np. \"Oguri Cap (Christmas)\", albo id).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", help="ścieżka do card_data.json (domyślnie %s)" % DEFAULT_SRC)
    ap.add_argument("--add", nargs="*", help="dopisz konie ręcznie")
    ap.add_argument("--remove", nargs="*", help="usuń konie z listy")
    ap.add_argument("--lista", action="store_true", help="pokaż zapisaną listę")
    a = ap.parse_args()
    cur = load_current()
    manual = [u for u in cur["umas"] if u.get("manual")]

    if a.lista:
        for u in cur["umas"]:
            print(f"{u['id']}  {u['name']}" + (f"  ({u['rarity']}★, talent {u['talent_level']})" if u.get("rarity") else "") + ("  [ręcznie]" if u.get("manual") else ""))
        print(f"\n{len(cur['umas'])} koni (stan: {cur.get('updated')}, źródło: {cur.get('source')})")
        return
    if a.add or a.remove:
        for q in a.add or []:
            u = find_uma(q)
            if all(x["id"] != u["id"] for x in cur["umas"]):
                cur["umas"].append({"id": u["id"], "name": u["name"], "manual": True})
                print("dopisano:", u["name"])
        for q in a.remove or []:
            u = find_uma(q)
            cur["umas"] = [x for x in cur["umas"] if x["id"] != u["id"]]
            print("usunięto:", u["name"])
        save(cur); print(f"Razem {len(cur['umas'])} koni."); return

    src = Path(a.src) if a.src else DEFAULT_SRC
    if not src.exists():
        sys.exit(f"Nie ma pliku {src}. Wyeksportuj dane umadump (card_data.json) albo podaj --src.")
    cards = json.load(open(src, encoding="utf-8"))
    umas, unknown = [], []
    for c in cards:
        u = UMAS.get(str(c["card_id"]))
        if u:
            umas.append({"id": u["id"], "name": u["name"], "rarity": c.get("rarity"), "talent_level": c.get("talent_level")})
        else:
            unknown.append(c["card_id"])
    ids = {u["id"] for u in umas}
    umas += [m for m in manual if m["id"] not in ids]
    save({"source": str(src), "umas": umas})
    print(f"Zapisano {len(umas)} koni do {OUT} (z eksportu: {len(cards) - len(unknown)} z {len(cards)}, ręcznych: {len([m for m in manual if m['id'] not in ids])}).")
    if unknown:
        print("Nie ma ich w bazie gry (zbyt nowe karty? zaktualizuj dane: tools/build_kb.py po podmianie data/raw):", unknown)


if __name__ == "__main__":
    main()
