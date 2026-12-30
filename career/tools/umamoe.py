#!/usr/bin/env python3
"""Most do uma.moe/simulator/skills (Build optimizer): dane z kariery -> strona, wyniki z kilku map -> jeden zakup.

  python tools/umamoe.py przygotuj [KARIERA] --tory "Kyoto 2400 outer, Tokyo 1600 [soft rainy]" --grunt firm --pogoda sunny --sezon spring --pora midday
  python tools/umamoe.py polacz    [--waga "Kyoto 2400=2"] [--sp 2900]       (po zebraniu wyników ze strony)

Strona sama liczy tylko JEDNĄ mapę naraz. `przygotuj` buduje stan strony (runner, skille do kupienia z hintami, SP, mapy z warunkami)
w reports/umamoe/. Claude wkleja go w przeglądarce i dla każdej mapy odpala "Plan skills" (komenda /umamoe).
`polacz` bierze oceny skilli z każdej mapy i dobiera jeden zestaw, który mieści się w SP i daje największą sumę ocen na wszystkich mapach.
Warunki w nawiasie kwadratowym przy torze nadpisują ogólne (np. "[soft rainy night]").
"""
import argparse, collections, json, random, re, sys, uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import load, rating as R, race as Q
from load import ROOT, db
from pvp import main_style

for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8")

OUT = ROOT / "reports" / "umamoe"
GRADE = "?GFEDCBAS"
STYLE_JS = {1: "Nige", 2: "Senko", 3: "Sashi", 4: "Oikomi"}
COND = {  # nazwa grupy -> {alias: numer w grze}; numery = kolejność przycisków na stronie
    "ground": {"firm": 1, "good": 2, "soft": 3, "heavy": 4},
    "weather": {"sunny": 1, "cloudy": 2, "rainy": 3, "snowy": 4},
    "season": {"spring": 1, "summer": 2, "autumn": 3, "winter": 4},
    "startTime": {"morning": 1, "midday": 2, "evening": 3, "night": 4},
}
ALIAS = {"fall": "autumn", "day": "midday", "noon": "midday", "rain": "rainy", "snow": "snowy", "sun": "sunny", "cloud": "cloudy", "yielding": "soft"}
DEFAULT = {"ground": "firm", "weather": "sunny", "season": "spring", "startTime": "midday"}


def cond_word(w):
    w = ALIAS.get(w.lower(), w.lower())
    for k, m in COND.items():
        if w in m:
            return k, w
    raise SystemExit(f"Nie znam warunku „{w}”. Dozwolone: " + ", ".join(w for m in COND.values() for w in m))


def split_tracks(s):
    """"A [x y], B" -> [(nazwa, {nadpisania})]; przecinek/średnik/nowa linia rozdzielają tory (poza nawiasami)."""
    out, depth, cur = [], 0, ""
    for ch in s + ",":
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch in ",;\n" and depth == 0:
            if cur.strip():
                out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    res = []
    for t in out:
        m = re.search(r"\[([^\]]*)\]", t)
        over = dict(cond_word(w) for w in m[1].replace(",", " ").split()) if m else {}
        res.append((re.sub(r"\[[^\]]*\]", "", t).strip(), over))
    return res


def shop_offers(car, S):
    """Skille do kupienia (jak w career.py skille): [{skillId, hint}] + słownik grup do łączenia wyników."""
    D = db()["skills"]
    tips = collections.defaultdict(dict)
    for t in S.ci["skill_tips_array"]:
        tips[t["group_id"]][t["rarity"]] = t["level"]
    offers, chains = [], []
    for g, opts in S.groups.items():
        rs, chain = tips.get(g, {}), []
        for cost, i in opts[1:]:
            r = D[i]["rarity"]
            lv = rs.get(r, 0 if r == 1 and 2 in rs else 0)
            offers.append({"skillId": int(i), "hint": int(lv)})
            chain.append({"id": int(i), "name": D[i]["name"], "cum": int(cost)})
        chains.append({"group": g, "chain": chain})
    return offers, chains


def cmd_przygotuj(a):
    car = load.Career(load.find_career(a.kariera))
    S = R.Shop(car)
    ci = S.ci
    f, _, _ = car.final()
    apt = car.apt()
    style = main_style(apt, a.styl)
    sp = a.sp if a.sp is not None else S.budget
    fast = bool(a.fast) or 7 in ci["chara_effect_id_array"]
    offers, chains = shop_offers(car, S)
    if not offers:
        sys.exit("Brak skilli do kupienia w tej karierze (puste hinty).")
    runner = {
        "id": str(uuid.uuid4()), "name": car.name,
        "trainee": {
            "speed": str(f["speed"]), "stamina": str(f["stamina"]), "power": str(f["power"]), "guts": str(f["guts"]), "wisdom": str(f["wit"]),
            "runningStyle": STYLE_JS[style], "motivation": "5",
            "distanceAptitudes": [GRADE[apt[k]] for k in ("201", "202", "203", "204")],
            "styleAptitudes": [GRADE[apt[k]] for k in ("101", "102", "103", "104")],
            "groundAptitudes": [GRADE[apt["turf"]], GRADE[apt["dirt"]]],
        },
        "skills": [{"skillId": s["skill_id"], "level": s["level"]} for s in ci["skill_array"]],
        "cardId": car.card,
    }
    build = {"offers": offers, "budget": str(sp), "fastLearner": fast, "mode": "cm", "ttGoal": "points", "tracks": {},
             "seed": str(random.randint(1, 2**31 - 2)), "debuffs": {"count": "0", "percent": "1"}}
    base = {"ground": a.grunt, "weather": a.pogoda, "season": a.sezon, "startTime": a.pora}
    for k, v in base.items():
        base[k] = cond_word(v)[1]
    courses = []
    for name, over in split_tracks(a.tory):
        t, other = Q.find_track(name)
        if other:
            print(f"UWAGA: „{name}” pasuje też do: {', '.join(x['name'] for x in other[:3])}. Biorę {t['name']}.", file=sys.stderr)
        c = {**base, **over}
        courses.append({"name": t["name"], "cond": c,
                        "course": {"courseId": str(t["id"]), **{k: str(COND[k][c[k]]) for k in COND}}})
    OUT.mkdir(parents=True, exist_ok=True)
    job = {"career": car.name, "career_path": str(car.path), "sp": sp, "style": STYLE_JS[style], "fast": fast, "courses": courses,
           "chains": chains, "storage": {"uma.simulator-runner.v1": runner, "uma.build-search.v1": build}}
    (OUT / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    for old in (OUT / "wyniki").glob("*.json") if (OUT / "wyniki").exists() else []:
        old.unlink()
    (OUT / "wyniki").mkdir(exist_ok=True)
    # JS do wklejenia: runner + lista skilli + pierwsza mapa
    q = lambda o: json.dumps(json.dumps(o, ensure_ascii=False, separators=(",", ":")), ensure_ascii=False)
    keys = ["uma.simulator-runner.v1", "uma.build-search.v1", "uma.simulator.course"]
    # kopia zapasowa dotychczasowego stanu strony (raz), żeby nie zgubić własnego buildu użytkownika
    bak = ("for (const k of " + json.dumps(keys) + ") { const v = localStorage.getItem(k); "
           "if (v !== null && localStorage.getItem('claude.backup.' + k) === null) localStorage.setItem('claude.backup.' + k, v); }\n")
    js = (bak + "localStorage.setItem('uma.simulator-runner.v1'," + q(runner) + ");\n"
          "localStorage.setItem('uma.build-search.v1'," + q(build) + ");\n"
          "localStorage.setItem('uma.simulator.course'," + q(courses[0]["course"]) + ");\n"
          "'ok'")
    (OUT / "setup.js").write_text(js, encoding="utf-8")
    (OUT / "restore.js").write_text(
        "for (const k of " + json.dumps(keys) + ") { const b = localStorage.getItem('claude.backup.' + k); "
        "if (b !== null) { localStorage.setItem(k, b); localStorage.removeItem('claude.backup.' + k); } } 'przywrócono'", encoding="utf-8")
    for n, c in enumerate(courses, 1):
        (OUT / f"mapa{n}.js").write_text("localStorage.setItem('uma.simulator.course'," + q(c["course"]) + "); 'ok'", encoding="utf-8")
    print(f"{car.name}: SP {sp}{' (Fast Learner)' if fast else ''}, styl {STYLE_JS[style]}, skilli do kupienia {len(offers)} w {len(chains)} grupach.")
    print(f"Stat: SPD {f['speed']} STA {f['stamina']} POW {f['power']} GUT {f['guts']} WIT {f['wit']}; własnych skilli {len(runner['skills'])}.")
    for n, c in enumerate(courses, 1):
        print(f"  mapa{n}: {c['name']}  ({', '.join(c['cond'][k] for k in COND)})")
    print(f"\nPliki: {OUT}\\setup.js (runner + skille + mapa 1; robi kopię zapasową stanu strony), mapa<N>.js (zmiana mapy), restore.js (przywrócenie), job.json")
    print("Dalej: w Claude Code komenda /umamoe (wkleja dane na stronie, odpala Plan skills na każdej mapie i woła `polacz`).")


# ---------------------------------------------------------------- łączenie wyników

def norm(s):
    return re.sub(r"\s+", " ", s.replace("\u25ce", "◎").replace("\u25cb", "○")).strip().lower()


def read_map(path):
    """Plik z tablicą tekstów z umamoe_extract.js -> {meta, rows: {nazwa: (sp, ocena, w_zestawie_strony)}}."""
    rows, meta = {}, {}
    for line in json.loads(Path(path).read_text(encoding="utf-8")):
        f = line.split("|")
        if f[0] == "META":
            meta = {"win": f[1], "gain": f[2], "n": f[3], "spent": f[4], "budget": f[5], "course": f[6] if len(f) > 6 else ""}
            continue
        name, sp, sc, pick = "|".join(f[:-3]), f[-3], f[-2], f[-1]
        rows[norm(name)] = (float(sp), float(sc) if sc not in ("", "nan") else 0.0, pick == "1")
    return meta, rows


def cmd_polacz(a):
    job = json.loads((OUT / "job.json").read_text(encoding="utf-8"))
    files = sorted((OUT / "wyniki").glob("mapa*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem)))
    if not files:
        sys.exit("Brak wyników: reports/umamoe/wyniki/mapa<N>.json (zapisuje je /umamoe po każdym Plan skills).")
    weights = {}
    for w in (a.waga or "").split(","):
        if "=" in w:
            k, v = w.rsplit("=", 1)
            weights[norm(k)] = float(v)
    maps = []
    for p in files:
        n = int(re.sub(r"\D", "", p.stem))
        meta, rows = read_map(p)
        c = job["courses"][n - 1]
        if meta.get("course") and meta["course"] != c["course"]["courseId"]:
            sys.exit(f"{p.name}: strona liczyła tor {meta['course']}, a miała {c['course']['courseId']} ({c['name']}). Powtórz tę mapę.")
        maps.append({"name": c["name"], "w": next((v for k, v in weights.items() if k in norm(c["name"])), 1.0), "rows": rows, "meta": meta})
    car = load.Career(load.find_career(job["career_path"]))
    D = db()["skills"]
    S0 = R.Shop(car)
    if a.sp is not None:
        S0.budget = a.sp
    ids = collections.defaultdict(list)
    for opts in S0.groups.values():
        for _, i in opts[1:]:
            ids[norm(D[i]["name"])].append(i)
    for e in S0.evo:
        ids[norm(D[e["skill"]]["name"])].append(e["skill"])
    known = {i for v in ids.values() for i in v}
    unknown = sorted({k for m in maps for k in m["rows"] if k not in ids})

    def score(m, i):
        r = m["rows"].get(norm(D[i]["name"]))
        return r[1] if r else 0.0

    base_of = {e["skill"]: e["base"] for e in S0.evo}
    chain_of = {}
    for opts in S0.groups.values():
        cid = [i for _, i in opts[1:]]
        for k, i in enumerate(cid):
            chain_of[i] = cid[:k + 1]

    def raw(i):
        return sum(m["w"] * score(m, i) for m in maps)

    # Shop.solve traktuje wartość skilla jako wartość CAŁEGO łańcucha (biały -> złoty), więc sumujemy oceny z niższych poziomów;
    # ewolucja zastępuje bazę, więc jej wartość = (wartość bazy) + jej własna ocena ze strony
    def value(i):
        if i in base_of:
            return value(base_of[i]) + raw(i)
        return sum(raw(j) for j in chain_of[i]) if i in chain_of else 0.0

    def mscore(m, i):
        return sum(score(m, j) for j in chain_of.get(i, [i]))

    S = R.Shop(car, value=value)
    if a.sp is not None:
        S.budget = a.sp
    best = S.solve()
    names = [m["name"] for m in maps]
    short = [re.sub(r" Turf| Dirt|\(|\)", "", n) for n in names]
    evo = {e["base"]: e for e in best["evo"]}
    print(f"{car.name}: zestaw wspólny dla {len(maps)} map, koszt {best['cost']} / {S.budget} SP, suma ocen {best['value']:.2f}\n")
    print(f"{'skill':32}{'SP':>5}{'razem':>7}  " + "  ".join(f"{s[:13]:>13}" for s in short) + "  uwagi")
    rows = []
    for i in best["buy"]:
        g = next(o for o in S.groups.values() if any(k == i for _, k in o))
        low = [k for c, k in g if k and k != i and c and c < S.cost_of(i)]
        sc = [m["w"] * mscore(m, i) for m in maps]
        if i in evo:
            sc = [x + m["w"] * score(m, evo[i]["skill"]) for x, m in zip(sc, maps)]
        note = []
        if low:
            note.append("razem z: " + ", ".join(S.name(k) for k in low))
        if i in evo:
            note.append(f"ewolucja → {S.name(evo[i]['skill'])}")
        rows.append((sum(sc), S.name(i), S.cost_of(i), sc, "; ".join(note)))
    for t, name, cost, sc, note in sorted(rows, key=lambda r: -r[0]):
        print(f"{name:32}{cost:5}{t:7.2f}  " + "  ".join(f"{x / m['w']:13.2f}" for x, m in zip(sc, maps)) + f"  {note}")
    for e in best["evo"]:
        print(f"Ewolucja {S.name(e['skill'])}: " + "; ".join(e["conds"]))
    print(f"\n{'Mapa':34}{'wspólny':>9}{'najlepszy dla mapy':>20}{'strata':>8}   wygr. strony")
    for mi, m in enumerate(maps):
        mine = sum(r[3][mi] for r in rows) / m["w"]
        own = sum(r[1] for r in m["rows"].values() if r[2])
        print(f"{m['name']:34}{mine:9.2f}{own:20.2f}{mine - own:8.2f}   {m['meta'].get('win') or '-'}")
    if unknown:
        print("\nSkille ze strony, których nie ma na liście z kariery (pominięte): " + ", ".join(unknown[:8]))
    print("\nOceny to wewnętrzne wyniki optymalizatora strony, liczone osobno dla każdej mapy. Sumuję je jako przybliżenie (skille nie sumują się idealnie).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("przygotuj")
    p.add_argument("kariera", nargs="?")
    p.add_argument("--tory", required=True, help='np. "Kyoto 2400 outer, Tokyo 1600 [soft rainy]"')
    p.add_argument("--grunt", default=DEFAULT["ground"], help="firm / good / soft / heavy")
    p.add_argument("--pogoda", default=DEFAULT["weather"], help="sunny / cloudy / rainy / snowy")
    p.add_argument("--sezon", default=DEFAULT["season"], help="spring / summer / autumn / winter")
    p.add_argument("--pora", default=DEFAULT["startTime"], help="morning / midday / evening / night")
    p.add_argument("--sp", type=int, help="budżet SP (domyślnie z kariery)")
    p.add_argument("--styl", help="front / pace / late / end (domyślnie najlepszy z aptitude)")
    p.add_argument("--fast", action="store_true", help="wymuś Fast Learner (−10% SP)")
    p.set_defaults(f=cmd_przygotuj)
    p = sub.add_parser("polacz")
    p.add_argument("--sp", type=int)
    p.add_argument("--waga", help='ważność map, np. "Kyoto 2400=2, Tokyo 1600=1"')
    p.set_defaults(f=cmd_polacz)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
