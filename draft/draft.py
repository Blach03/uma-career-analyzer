#!/usr/bin/env python3
"""Uma Draft – deterministyczny ranking koni i skilli do dziedziczenia (bez Claude'a, bez internetu).

Użycie (z dowolnej konsoli, Python 3.8+, bez dodatkowych pakietów):
  python draft.py "Nakayama 2000, Tokyo 2400, Hanshin 1600 outer, Kyoto 3200, Hakodate 1800, Chukyo 1200, Kyoto 2200"
  python draft.py "Tokyo 2400" "Kyoto 2200 outer" ...   (albo każdy tor w osobnym cudzysłowie)
  python draft.py "..." --exclude "Oguri Cap (Christmas), Mr. C.B."     # bany / zajęte konie
  python draft.py "..." --only "Seiun Sky, Admire Vega"                 # tylko Twoja pula
  python draft.py "..." --top 20 --inherit 5 --json                     # wynik maszynowy
  python draft.py "..." --moje                                          # tylko konie, które masz (lista z umadump)
  python draft.py                                                       # bez argumentów: zapyta o tory

Wyjście:
  1. ranking TOP N koni (domyślnie 20) – od najlepszego do najgorszego wg oczekiwanych punktów
     (4/2/1 za top 3 z 10 koni na każdym torze; konie z najlepszym stylem i rozdziałem pink sparków);
  2. dla każdego stylu (Front/Pace/Late/End) TOP K skilli do dziedziczenia (domyślnie 5), posortowane od najlepszego.

Cały wynik jest funkcją danych z data/*.json i stałych w tools/rank.py – to samo wejście zawsze daje to samo wyjście.
Korekty z guide'ów i od użytkownika trzymaj w data/expert_adjustments.json (wpisy są doliczane do score).
"""
import argparse, json, re, sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):          # Windows: polskie znaki i nazwy skilli (☆, ♡)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import rank as R   # noqa: E402

STYLES = R.STYLES


def split_list(items):
    return [x.strip() for it in (items or []) for x in re.split(r"[,;\n]", it) if x.strip()]


def check_track_query(q):
    """Tor musi mieć rozpoznany hipodrom ORAZ 4-cyfrowy dystans – inaczej rank.resolve_track po cichu bierze pierwszy tor z bazy."""
    low = q.lower()
    if not any(k in low for k in R.COURSE_ALIASES) or not re.search(r"\d{4}", low):
        sys.exit(f"Nie rozpoznano toru: '{q}'. Podaj hipodrom i dystans, np. \"Tokyo 2400\", \"Kyoto 1600 outer\", \"Chukyo 1800 dirt\".\n"
                 "Tory oddzielaj przecinkami w jednym cudzysłowie albo każdy w osobnym cudzysłowie.")
    if len(re.findall(r"\d{4}", low)) > 1:
        sys.exit(f"'{q}' wygląda na kilka torów naraz. Oddziel je przecinkami albo ujmij każdy w osobny cudzysłów.")


def style_weights(res, style, tracks, n=10):
    """Wagi torów dla skilli danego stylu = średnie oczekiwane punkty n najlepszych koni grających tym stylem."""
    horses = [r for r in res if r["style"] == style][:n]
    if not horses:
        return [1.0] * len(tracks)
    return [sum(r["per"][i][1]["pts"] for r in horses) / len(horses) + 0.05 for i in range(len(tracks))]


def inherit_ranking(style, tracks, weights, k, owned=None):
    """Wszystkie dziedziczone unikaty z opisem w bazie, posortowane po wartości dla stylu (średnia ważona po torach).
    owned = zbiór id kart, które masz: wtedy tylko unikaty od tych kart."""
    rows = []
    for inh in R.INH:
        if owned is not None and inh["from_outfit"] not in owned:
            continue
        n = inh.get("notes") or {}
        if not n or n.get("tier") == "X" or n.get("role", "").startswith("NIE"):
            continue
        per = [R.inherit_value(inh, style, t) for t in tracks]
        tot = sum(p * w for p, w in zip(per, weights)) / sum(weights)
        if tot > 0:
            rows.append({"skill": inh["name"], "value": tot, "role": n.get("role", ""), "tier": n.get("tier", ""),
                         "from": inh["from_uma"], "per_track": per})
    rows.sort(key=lambda r: (-r["value"], r["skill"]))
    return rows[:k]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tracks", nargs="*", help='tory, np. "Tokyo 2400, Kyoto 1600 outer, Chukyo 1800 dirt"')
    ap.add_argument("--top", type=int, default=20, help="ile koni w rankingu (domyślnie 20)")
    ap.add_argument("--inherit", type=int, default=5, help="ile skilli dziedziczenia na styl (domyślnie 5)")
    ap.add_argument("--exclude", nargs="*", help="konie zbanowane / zajęte")
    ap.add_argument("--only", nargs="*", help="rankinguj tylko te konie")
    ap.add_argument("--sparks", type=int, default=R.SPARKS, help="ile rang aptitude podbijesz pink sparkami (domyślnie %d)" % R.SPARKS)
    ap.add_argument("--noise", type=float, default=R.NOISE, help="losowość wyścigu w jednostkach score (domyślnie %.0f)" % R.NOISE)
    ap.add_argument("--field-shift", type=int, default=R.FIELD_SHIFT, help="przesunięcie pola rywali w dół puli (domyślnie %d)" % R.FIELD_SHIFT)
    ap.add_argument("--dist-exp", type=float, default=R.DIST_EXP, help="stromość kary za aptitude dystansu (domyślnie %.1f)" % R.DIST_EXP)
    ap.add_argument("--evo-w", type=float, default=R.EVO_W, help="waga evolution skilli (domyślnie %.2f; 0 = wyłącz)" % R.EVO_W)
    ap.add_argument("--meta-w", type=float, default=R.META_W, help="waga statystyk ranked w score (domyślnie %.2f; 0 = ignoruj)" % R.META_W)
    ap.add_argument("--track-w", type=float, default=R.TRACK_W, help="waga składnika torowego statystyk ranked (domyślnie %.2f)" % R.TRACK_W)
    ap.add_argument("--moje", action="store_true", help="tylko Twoje konie (data/owned_umas.json; import: python tools/import_owned.py); dziedziczenie tylko od unikatów kart, które masz")
    ap.add_argument("--json", action="store_true", help="wynik jako JSON")
    a = ap.parse_args()

    tracks_q = split_list(a.tracks)
    if not tracks_q:
        tracks_q = split_list([input("Podaj tory (oddzielone przecinkiem): ")])
    if not tracks_q:
        sys.exit("Brak torów.")

    R.FIELD_SHIFT, R.SPARKS, R.NOISE, R.EVO_W, R.META_W, R.TRACK_W = a.field_shift, a.sparks, a.noise, a.evo_w, a.meta_w, a.track_w
    R.set_dist_exp(a.dist_exp)
    for q in tracks_q:
        check_track_query(q)
    tracks = [R.resolve_track(q) for q in tracks_q]
    R.prepare_field(tracks)
    excl = {R.resolve_uma(x)["id"] for x in split_list(a.exclude)}
    only = {R.resolve_uma(x)["id"] for x in split_list(a.only)} if a.only else None
    owned = R.load_owned() if a.moje else None
    if owned is not None:
        R.OWNED = owned
        only = owned if only is None else only & owned

    res = []
    for u in R.UMAS:
        if u["id"] in excl or (only and u["id"] not in only):
            continue
        r = R.evaluate(u, tracks)
        if r:
            res.append(r)
    res.sort(key=lambda r: (-r["pts"], -r["avg"], r["uma"]["name"]))   # remisy rozstrzygane deterministycznie
    top = res[:a.top]
    inh = {s: inherit_ranking(s, tracks, style_weights(res, s, tracks), a.inherit, owned) for s in STYLES}
    missed = {}   # --moje: skille z topu bez ograniczeń, których nie masz (karta nie jest Twoja)
    if owned is not None:
        for s in STYLES:
            full = inherit_ranking(s, tracks, style_weights(res, s, tracks), a.inherit)
            have = {x["skill"] for x in inh[s]}
            missed[s] = [x for x in full if x["skill"] not in have]

    if a.json:
        print(json.dumps({
            "tracks": [t["name"] for t in tracks],
            "ranking": [{"rank": i, "uma": r["uma"]["name"], "style": r["style"], "exp_points": round(r["pts"], 2),
                         "avg_score": round(r["avg"], 1),
                         "per_track": {t["name"]: {"score": round(p[0], 1), "exp_points": p[1]["pts"]} for t, p in zip(tracks, r["per"])},
                         "unique": r["uma"]["unique"]["name"] if r["uma"]["unique"] else None}
                        for i, r in enumerate(top, 1)],
            "inherit": {s: [{"skill": x["skill"], "value": round(x["value"], 3), "role": x["role"], "tier": x["tier"], "from": x["from"]}
                            for x in v] for s, v in inh.items()},
        }, ensure_ascii=False, indent=1))
        return

    print("TORY")
    for i, t in enumerate(tracks, 1):
        print(f"  T{i}  {t['name']:<30} {t['distance_type']:<7} prosta {t['final_straight_len_m']} m")
    if owned is not None:
        print(f"\n[--moje] pula ograniczona do {len(owned)} Twoich koni; dziedziczenie tylko od unikatów kart, które masz")
    print(f"\nRANKING TOP {len(top)} KONI (pkt = oczekiwane punkty z {len(tracks)} torów, max {7 * len(tracks)}; komórka toru = score (pkt))\n")
    w = max(len(r["uma"]["name"]) for r in top)
    print(f"{'#':>2}  {'Koń':<{w}}  {'Styl':<5} {'Pkt':>5}  " + "  ".join(f"{'T%d' % i:>11}" for i in range(1, len(tracks) + 1)))
    for i, r in enumerate(top, 1):
        cells = "  ".join(f"{p[0]:>5.0f} ({p[1]['pts']:>3.1f})" for p in r["per"])
        print(f"{i:>2}  {r['uma']['name']:<{w}}  {r['style']:<5} {r['pts']:>5.1f}  {cells}")

    print(f"\nDZIEDZICZENIE – TOP {a.inherit} SKILLI NA STYL (wartość = średnia po torach ważona tym, gdzie konie tego stylu punktują)")
    for s in STYLES:
        print(f"\n[{s}]")
        if not inh[s]:
            print("  (brak opisanych unikatów pasujących do stylu)")
        for i, x in enumerate(inh[s], 1):
            print(f"  {i}. {x['skill']:<38} {x['value']:.2f}   {x['role']:<24} tier {x['tier']:<2} (od: {x['from']})")
        if missed.get(s):
            print("  (pominięte, bo nie masz tej karty: " + ", ".join(f"{x['skill']} {x['value']:.2f} od {x['from']}" for x in missed[s]) + ")")
    cm_rows = [(i, t, e) for i, t in enumerate(tracks, 1) for e in R.CM_BY_TRACK.get(t["name"], [])]
    if cm_rows:
        print("\nGUIDE'Y CM DLA TORÓW Z ZESTAWU (stat targety; korekty stylu i inheritu są już wliczone w ranking)")
        for i, t, e in cm_rows:
            st = ", ".join(f"{k} {v}" for k, v in e.get("stat_targets", {}).items() if v) or "brak liczb w guide"
            print(f"  T{i} {t['name']} ({'/'.join(e['cm'])}): {st}")
        need = {}
        for _, t, e in cm_rows:
            for k, v in e.get("stat_targets", {}).items():
                if isinstance(v, (int, float)):
                    need[k] = max(need.get(k, 0), v)
        if need:
            print("  najwyższe wymagania w zestawie: " + ", ".join(f"{k} {v}" for k, v in need.items()))
    print("\nUwaga: jeden koń nie może dziedziczyć od własnej postaci (np. Tokai Teio od Tokai Teio) – wtedy weź następny skill z listy.")


if __name__ == "__main__":
    main()
