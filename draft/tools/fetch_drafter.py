#!/usr/bin/env python3
"""Pobiera statystyki RANKED z drafter.uma.guide (publiczne API strony) do data/raw/drafter_ranked_s3.json.

  python tools/fetch_drafter.py                 # aktywny sezon, tryb ranked
  python tools/fetch_drafter.py --season "Season 2 (Grand Concert)"
  python tools/fetch_drafter.py --mode all      # ranked + casual

Potem przebuduj bazę:  python tools/build_kb.py
Strona jest renderowana JS-em, ale dane idą z JSON-a pod https://drafter-api.uma.guide/api/... (to samo API, z którego korzysta strona).
Skrypt nie wysyła żadnych danych użytkownika – tylko GET na publiczne endpointy statystyk.
"""
import argparse, json, sys, urllib.request, urllib.parse
from pathlib import Path

API = "https://drafter-api.uma.guide/api"
OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "drafter_ranked_s3.json"


def get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "Origin": "https://drafter.uma.guide",
                                               "User-Agent": "uma-draft-advisor/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", help="nazwa lub id sezonu (domyślnie: aktywny)")
    ap.add_argument("--mode", default="ranked", choices=["ranked", "casual", "all"])
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    seasons = get(API + "/seasons")
    if a.season:
        s = next((x for x in seasons if a.season.lower() in (x["id"].lower(), x["name"].lower())), None)
    else:
        s = next((x for x in seasons if x.get("active")), None)
    if not s:
        sys.exit("Nie znaleziono sezonu. Dostępne: " + ", ".join(x["name"] for x in seasons))
    q = urllib.parse.urlencode({"season": s["id"], "mode": a.mode, "include": "styles"})
    data = get(f"{API}/stats/umas?{q}")
    data["_meta"] = {"season": s["name"], "season_id": s["id"], "mode": a.mode, "source": "drafter.uma.guide"}
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    sm = data.get("summary", {})
    print(f"{s['name']} / {a.mode}: {sm.get('totalMatchesIncluded')} meczów, {len(data['entries'])} koni, "
          f"{len(data['umaTrackDistanceEntries'])} wierszy koń×tor → {a.out}\nTeraz: python tools/build_kb.py")


if __name__ == "__main__":
    main()
