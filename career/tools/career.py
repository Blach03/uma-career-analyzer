#!/usr/bin/env python3
"""Analiza karier z umadump. Użycie:

  python tools/career.py lista
  python tools/career.py score   [KARIERA]            pełny raport pod ocenę (tury, tokeny, skille)
  python tools/career.py ev      [KARIERA]            tylko decyzje: wartość oczekiwana każdej opcji w każdej turze
  python tools/career.py tura    [KARIERA] -t 41      ranking wszystkich opcji jednej tury (dokładniej)
  python tools/career.py doradz                       co zrobić TERAZ (ostatni zapis kariery w toku; albo --stan plik.json)
  python tools/career.py skan    [--co 2]             podgląd na żywo: po każdej nowej turze sam pokazuje ranking (R = skanuj ponownie, Ctrl+C kończy)
  python tools/career.py skan --pvp 900               to samo pod PvP: cele na koniec: Stamina 900, Power 1000, Wit 1000, SP 3300 (też doradz, tura; zmiana: --power, --wit, --sp)
  python tools/career.py bogini  [KARIERA]            która bogini pierwsza, wartość pasywów, 3 różne czy 3 takie same
  python tools/career.py skille  --styl late --dystans mile     najlepszy zakup skilli pod ocenę (filtr opcjonalny)
  python tools/career.py talia   "Agnes Tachyon"     najlepsza talia z Twoich kart + 1 pożyczona MLB, pod ocenę
  python tools/career.py talia   "Agnes Tachyon" --pvp 900 --styl pace --dystans medium     to samo pod PvP (też --tor "Tokyo 2400")
  python tools/career.py tokeny  [KARIERA]            tokeny po fakcie (zna przyszłe oferty, więc to górna granica)
  python tools/career.py pvp     [KARIERA] [--tor "Kyoto 3200"] [--styl front]
  python tools/career.py ranking --tor "Kyoto 3200"   porównanie wszystkich zapisanych koni na torze
  python tools/career.py selftest [KARIERA]

KARIERA = folder, plik .jsonl.gz albo fragment nazwy; bez niej brana jest najnowsza.
"""
import argparse, collections, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import load, rating as R, tokens as K, ev as EV, report_ev as V, raceodds as RO, events as EC
from load import STATS, PL, ROOT, db, frag

for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding="utf-8")
ACT = {"rest": "Odpoczynek", "outing": "Wyjście", "race": "Wyścig", "infirmary": "Infirmary"}


def cfg():
    return json.loads((ROOT / "data" / "config.json").read_text(encoding="utf-8"))


def oname(o):
    return "-" if o is None else PL[o.name] if o.kind == "train" else ACT[o.kind]


def ftxt(frs):
    return " ".join(f"{K.ICON[frag(i)[0]]}{PL[frag(i)[1]]}" for i in frs) or "–"


def nm(i):
    return db()["skills"][i]["name"]


class Report:
    def __init__(self):
        self.l = []

    def __call__(self, *a):
        self.l.append(" ".join(str(x) for x in a))

    def table(self, head, rows):
        self("| " + " | ".join(head) + " |")
        self("|" + "---|" * len(head))
        for r in rows:
            self("| " + " | ".join(str(x) for x in r) + " |")
        self("")

    def save(self, car, kind):
        p = ROOT / "reports" / f"{car.path.name.replace('.jsonl.gz', '')}_{kind}.md"
        p.parent.mkdir(exist_ok=True)
        p.write_text("\n".join(self.l) + "\n", encoding="utf-8")
        return p


def build(car):
    c, S = cfg(), R.Shop(car)
    f, _, real = car.final()
    b = S.solve()
    sp = max(.5, (S.solve(budget=S.budget + 150)["value"] - S.solve(budget=max(0, S.budget - 150))["value"]) / 300)
    w = R.score_weights(f)
    return K.Model(car, w, sp, c, f), S, b


def rows_of(m, T):
    """Pełna wycena opcji tury: [(opcja, staty+SP, energia, bond, token, suma, %porażki)] malejąco."""
    tv, out = m.token_values(T), []
    act = T.chosen.gain if T.kind == "train" and T.chosen else (T.delta or {})
    for o in T.options:
        if not o.enabled and o is not T.chosen:
            continue
        v, e, bv, f = m.option_value(o, T)
        if o is T.chosen and o.kind != "train":
            v, e, bv, f = m.actual_value(T)
        v += m.curve(T, act if o is T.chosen else (o.gain or {}), act, 1 - f / 100)
        en = m.e_gain(T, e)
        tk = tv.get(id(o), 0.0)
        out.append((o, v, en, bv, tk, v + en + bv + tk, f))
    return sorted(out, key=lambda x: -x[5])


# ---------------------------------------------------------------- SCORE
def cmd_score(car, a):
    m, S, best = build(car)
    f, sk, real = car.final()
    r = Report()
    st = {s: R.stat_score(f[s]) for s in STATS}
    uq = R.unique_bonus(car.before_final_buy())
    have = S.after(S.bought())
    now_sk = S.total(have)
    calc = sum(st.values()) + uq + now_sk
    score = real or calc
    lo, hi = R.rank_info(score)
    r(f"# {car.name} – analiza pod ocenę\n")
    r(f"Kariera: `{car.path.name}`  ")
    r(f"**Ocena: {score}**" + (f" (z wyliczenia {calc})" if real and calc != real else "") + (f"; następny próg rangi: {hi} (brakuje {hi - score})" if hi else "") + "\n")
    r.table(["", *[PL[s] for s in STATS], "Skille", "Unikat"], [["wartość", *[f[s] for s in STATS], "", ""],
            ["ocena", *[st[s] for s in STATS], now_sk, uq], ["+1 pkt daje", *[f"{m.w[s]:.1f}" for s in STATS], f"{m.sp:.2f}/SP", ""]])
    r("Wiersz „+1 pkt daje” to waga użyta do oceny tur: ile oceny daje jeden punkt z treningu przy końcowych statystykach.\n")
    # skille
    r("## 1. Zakup skilli na końcu\n")
    cost = sum(S.cost_of(i) or 0 for i in S.bought())
    gold = {i for i in have if db()["skills"][i]["rarity"] == 2 and i not in S.own}
    alt = S.solve(keep=gold) if gold else None
    r(f"SP: {S.budget}, wydane {cost}. Skille warte teraz {now_sk}.\n")
    d1 = best["value"] - now_sk
    r(f"- **Najlepszy zestaw pod samą ocenę: +{d1}** (koszt {best['cost']}).")
    for lab, z in (("pod samą ocenę", best), ("z zachowaniem złotych", alt)):
        if not z:
            continue
        hv = S.after(z["buy"])
        if lab != "pod samą ocenę":
            r(f"- **Z zachowaniem kupionych złotych: +{z['value'] - now_sk}** (koszt {z['cost']}).")
        r(f"  - dokupić: {', '.join(sorted(nm(i) for i in hv - have)) or '–'}")
        r(f"  - zrezygnować: {', '.join(sorted(nm(i) for i in have - hv)) or '–'}")
        if z["evo"]:
            r(f"  - ewolucje: {', '.join(nm(e['skill']) for e in z['evo'])}")
    for e in S.evo:
        if e not in S.evolved(have):
            why = "warunek niespełniony w trakcie kariery: " + "; ".join(e["dead"]) if e["dead"] else \
                "nie kupiony " + nm(e["base"]) if e["base"] not in have else \
                "brakuje skilli: " + "; ".join(x for x in e["conds"] if "skill" in x)
            r(f"- Ewolucja **{nm(e['skill'])}** nieodblokowana ({why}).")
    r("")
    if car.gm:
        r("## 2. Decyzje tura po turze (wartość oczekiwana)\n")
        turns = V.career_section(r, car, EV.cached(car.path, a.proby or 600), 15)
    else:
        turns = turn_section(r, car, m)
    events_section(r, car, m)
    r("## Uwagi do liczb\n")
    r("- Część 2 to średnia z losowych przyszłości. „±” to błąd losowania; do tego dochodzi niepewność modelu, więc różnice poniżej ok. 40–60 pkt traktuj jako remis.")
    r("- Wzory na treningi, porażki, tokeny i nagrody wyścigów są sprawdzone na danych gry; szanse eventów pochodzą z wiki, symulatorów społeczności i Twoich karier (`knowledge/model_ev.md`).")
    r("- Wyścigi opcjonalne: model zna progi fanów i szanse na miejsce, ale nie zna epitetów ani skilli z wyścigów, więc je zaniża. Strat z eventów (część 3) nie dodawaj do części 2.")
    p = r.save(car, "score")
    print(f"{car.name}: ocena {score}" + (f", do progu {hi} brakuje {hi - score}" if hi else ""))
    print(f"Skille: +{d1} przy zakupie pod ocenę" + (f", +{alt['value'] - now_sk} z zachowaniem złotych" if alt else ""))
    print("Największe błędy tur:", "; ".join(f"T{t} {x} → {y} (-{d:.0f})" for d, t, x, y in turns[:6]) or "brak")
    print("Raport:", p)


def turn_section(r, car, m):
    c = m.cfg
    r("## 2. Tury\n")
    r(f"Suma = staty i SP + energia (1 energia ≈ {m.e0:.1f} oceny) + bond i hint + oczekiwana wartość tokenu. Tylko z wiedzy dostępnej w danej turze.\n")
    bad, rows, tokchg = [], [], []
    for t, T in m.T.items():
        if not T.kind or T.used and T.kind == "race":
            continue
        if T.forced and T.races:
            continue
        z = rows_of(m, T)
        ch = next((x for x in z if x[0] is T.chosen), None)
        if not ch or len(z) < 2:
            continue
        b = z[0]
        nt = max(z, key=lambda x: x[5] - x[4])
        loss = b[5] - ch[5]
        if nt[0] is not b[0]:
            tokchg.append((t, nt, b, ch))
        if loss > c["even_threshold"]:
            bad.append((loss, t, oname(ch[0]), oname(b[0]), ch, b))
        rows.append([f"T{t}", oname(ch[0]) + (f" {ch[6]:.0f}%" if ch[6] else ""), f"{ch[1] + ch[2] + ch[3]:.0f}", ftxt(ch[0].frags or []) if car.gm and not T.used else (f"użyta {K.ICON[T.used]}" if T.used else ""),
                     f"{ch[4]:+.0f}" if ch[4] else "", oname(b[0]) if b[0] is not ch[0] else "✔", f"{-loss:.0f}" if loss > 0.5 else ""])
    bad.sort(key=lambda x: -x[0])
    r(f"### Tury ze stratą powyżej {c['even_threshold']}\n")
    if bad:
        r.table(["Tura", "Wybrane", "Lepsze", "Strata", "Wybrane: staty/energia/bond/token", "Lepsze: staty/energia/bond/token", "Tokeny (wybrany → lepszy)"],
                [[f"T{t}", x, y, f"{l:.0f}", "/".join(f"{v:.0f}" for v in ch[1:5]), "/".join(f"{v:.0f}" for v in b[1:5]),
                  f"{ftxt(ch[0].frags or [])} → {ftxt(b[0].frags or [])}"] for l, t, x, y, ch, b in bad])
    else:
        r("Brak.\n")
    m.tokchg = tokchg
    r("<details><summary>Wszystkie tury z wyborem</summary>\n")
    r.table(["Tura", "Wybrane", "Bez tokenu", "Token", "Wart. tokenu", "Najlepsze", "Strata"], rows)
    r("</details>\n")
    return [x[:4] for x in bad]


def events_section(r, car, m):
    out, n = [], 0
    for e in car.events:
        T = m.T.get(e["turn"])
        if not e.get("choice_observations") or T is None or "Change of Pace with the Goddesses" in e["title"]:
            continue
        for o in e["choice_observations"]:
            opt = collections.defaultdict(list)
            for x in o["choice_reward_array"]:
                g = collections.Counter()
                v, desc = 0.0, []
                for k in x["gain_param_array"]:
                    d, a, b = k["display_id"], k["effect_value_0"], k["effect_value_1"]
                    if d in (1, 2) and a in load.TT or d in (1, 2) and a == 20:
                        q = b if d == 1 else -b
                        key = "mood" if a == 20 else load.TT[a]
                        g[key] += q
                        v += m.e_gain(T, q) if key == "energy" else (q * m.cfg["outing_mood_sp"] * m.sp if T.mood < 5 or q < 0 else 0) if key == "mood" else m.gain({key: q}, T)
                    elif d == 4 and T.n < m.cfg["bond_until_turn"]:
                        v += min(b, 20) * m.cfg["bond_sp_per_point"] * m.sp * (1 - T.n / m.cfg["bond_until_turn"]) * (0 if a > 9000 else 1)
                    elif d == 6:
                        v += b * m.cfg["hint_level_sp"] * m.sp
                        desc.append("hint")
                    elif d == 9:
                        desc.append("status?")
                txt = ", ".join([f"{PL.get(s, {'energy': 'energia', 'mood': 'mood'}.get(s))} {q:+d}" for s, q in g.items()] + desc)
                opt[x["select_index"]].append((v, g, txt))
            if len(opt) < 2:
                continue
            got = load.gains_in("\n".join(x["text"] for x in e["effects"]))
            txtall = " ".join(x["text"] for x in e["effects"])
            import re
            mm = re.search(r"Energy (?:recovered|went up) by (\d+)", txtall)
            got_all = dict(got, energy=int(mm[1]) if mm else 0)
            fit = lambda g: sum(abs(got_all.get(s, 0) - max(0, g.get(s, 0)) if s == "energy" else got_all.get(s, 0) - g.get(s, 0)) for s in (*STATS, "sp", "energy"))
            sel = min(opt, key=lambda i: min(fit(g) for _, g, _ in opt[i]))
            if min(fit(g) for _, g, _ in opt[sel]) > 25:
                continue
            n += 1
            val = {i: sum(x[0] for x in l) / len(l) for i, l in opt.items()}
            b = max(val, key=val.get)
            if val[b] - val[sel] > 40:
                out.append((val[b] - val[sel], e["turn"], e["title"], opt[sel][0][2], opt[b][0][2]))
    r("## 3. Wybory w eventach\n")
    r(f"Sprawdzone wybory: {n}. Gdy wynik jest losowy, brana jest średnia z możliwych (gra nie podaje szans). Statusy (np. Charming) nie są wyceniane.\n")
    if out:
        r.table(["Tura", "Event", "Wybrane", "Lepsze", "Strata"], [[f"T{t}", ti, x or "–", y or "–", f"{d:.0f}"] for d, t, ti, x, y in sorted(out, reverse=True)])


# ---------------------------------------------------------------- TOKENY
def token_section(r, car, m):
    r("## 4. Tokeny i boginie\n")
    r("Reguła wyboru: liczy się tylko kolor **1. i 5.** fragmentu. Takie same = pewna bogini; różne = ta z dwóch, której fragmentów jest więcej; remis = losowo.\n")
    r("### Cykle\n")
    r("„Najlepsza ścieżka” zna już wszystkie oferty z cyklu, więc to górna granica, a nie wynik, którego można było oczekiwać.\n")
    rows, det, tsum = [], [], collections.Counter()
    for cy in m.cycles():
        u = cy[-1]
        A = max(m.plan(cy, True), key=lambda x: x[0])
        P = m.plan(cy)
        by = {}
        for x in P:
            for g, p in x[4].items():
                if p >= .99 and (g not in by or x[0] > by[g][0]):
                    by[g] = x
        X = max(P, key=lambda x: x[0])
        b = tuple(u.board["frags"])
        real = collections.Counter()
        for T in cy:
            if T.kind == "train" and T.chosen:
                fl = K.flat(tuple(T.board["frags"]))
                for k, s in enumerate(K.TYPES):
                    if T.chosen.base.get(s):
                        real[s] += fl[k] * m.sw(s, T.stats)
        tsum.update(real)
        vals = {g: m.gv(g, u.n) for g in "RBY"}
        rows.append([f"T{cy[0].n}–{u.n}", ftxt(b), K.ICON[u.used], " ".join(f"{K.ICON[g]}{v:.0f}" for g, v in vals.items()),
                     f"{sum(real.values()):.0f}", " ".join(f"{K.ICON[g]}{by[g][0] - A[0]:+.0f}" if g in by else f"{K.ICON[g]}×" for g in "RBY")])
        ch = [f"T{t}: {oname(m.T[t].chosen)} → {oname(o)} ({ftxt(fr)})" if lab == "alt" else f"T{t}: w evencie wybrać {ftxt(fr[-1:])}"
              for t, o, fr, lab in X[3] if lab != "="]
        g = max(X[4], key=X[4].get) if X[4] else None
        if ch and X[0] - A[0] > m.cfg["even_threshold"]:
            same = "ta sama bogini" if g == u.used else f"inna bogini: {K.ICON[g]} {K.NAME[g]}" if g else "plansza niepełna"
            det.append(f"- **T{cy[0].n}–{u.n}** (+{X[0] - A[0]:.0f}, {same}): " + "; ".join(ch))
    r.table(["Cykl", "Plansza (sloty 1–8)", "Użyta", "Wartość bogini w tej turze", "Zebrany bonus typów", "Najlepsza ścieżka na boginię vs Twoja"], rows)
    r("× = nie dało się pewnie zdobyć tej bogini z ofert, które się trafiły.\n")
    if det:
        r("### Co zmienić w cyklach\n")
        for x in det:
            r(x)
        r("")
    r("### Bogini niezgodna z najlepszą\n")
    k = 0
    for cy in m.cycles():
        u = cy[-1]
        v = {g: m.gv(g, u.n) for g in "RBY"}
        g = max(v, key=v.get)
        if v[g] - v[u.used] > m.cfg["even_threshold"]:
            k += 1
            parts = ", ".join(f"{a} {b:.0f}" for a, b in m.GV[u.n][g].items() if b >= 20)
            r(f"- T{u.n}: użyta {K.ICON[u.used]} ({v[u.used]:.0f}), lepsza {K.ICON[g]} ({v[g]:.0f}: {parts}).")
    if not k:
        r("- Brak.")
    r("")
    r("### Czy token powinien zmienić wybór tury\n")
    good = [x for x in m.tokchg if x[3][0] is x[2][0]]
    miss = [x for x in m.tokchg if x[3][5] < x[2][5] - m.cfg["even_threshold"]]
    r(f"W {len(m.tokchg)} turach token zmieniał najlepszą opcję; w {len(good)} z nich wybrana została ta lepsza z tokenem.\n")
    if miss:
        r("Tury, w których warto było wziąć słabszy trening dla lepszego tokenu:\n")
        r.table(["Tura", "Wybrane", "Najlepsze bez tokenów", "Najlepsze z tokenami", "Zysk"],
                [[f"T{t}", f"{oname(c[0])} {ftxt(c[0].frags or [])}", f"{oname(n[0])} {ftxt(n[0].frags or [])}", f"{oname(b[0])} {ftxt(b[0].frags or [])}", f"{b[5] - c[5]:.0f}"]
                 for t, n, b, c in miss])
    r("### Typ tokenu\n")
    r("Ile oceny daje +1 danego typu na jedną turę cyklu (częstość treningów dających tę statystykę × waga):\n")
    per = [(3, 24), (25, 48), (49, 72), (73, 78)]
    rows = []
    for a, b in per:
        ts = [t for t in m.T if a <= t <= b]
        if ts:
            v = {s: sum(m.type_value(s, t) for t in ts) / len(ts) for s in K.TYPES}
            top = max(v, key=v.get)
            rows.append([f"T{a}–{b}", *[f"**{v[s]:.1f}**" if s == top else f"{v[s]:.1f}" for s in K.TYPES]])
    r.table(["Okres", *[PL[s] for s in K.TYPES]], rows)
    r("Faktycznie zebrane w całej karierze: " + ", ".join(f"{PL[s]} {v:.0f}" for s, v in tsum.most_common()) + f" (razem {sum(tsum.values()):.0f}).\n")
    # górna granica: te same kolory i kolejność, ale zawsze najlepszy typ
    up = 0.0
    for cy in m.cycles():
        best = 0.0
        for s in range(6):
            tot = 0.0
            for T in cy:
                if T.kind == "train" and T.chosen and T.chosen.base.get(K.TYPES[s]):
                    fl = K.flat(tuple("RBY".index(K.color(i)) * 8 + 1 + s for i in T.board["frags"]))
                    tot += fl[s] * m.sw(K.TYPES[s], T.stats)
            best = max(best, tot)
        up += best
    r(f"Górna granica, gdyby w każdym cyklu wszystkie tokeny miały jeden najlepszy typ (te same kolory): {up:.0f}. "
      f"Czyli typ jest wart najwyżej ok. {max(0, up - sum(tsum.values())):.0f} oceny na całą karierę.\n")
    gap = [max(m.gv(g, cy[-1].n) for g in "RBY") - sorted(m.gv(g, cy[-1].n) for g in "RBY")[1] for cy in m.cycles()]
    r(f"Dla porównania: różnica między najlepszą a drugą boginią to średnio {sum(gap) / len(gap):.0f} na cykl ({sum(gap):.0f} łącznie).\n")
    m.type_up, m.type_real = up, sum(tsum.values())


def cmd_tokeny(car, a):
    if not car.gm:
        sys.exit("Tokeny są tylko w scenariuszu Grand Masters.")
    m, *_ = build(car)
    turn_section(Report(), car, m)
    r = Report()
    r(f"# {car.name} – tokeny\n")
    token_section(r, car, m)
    p = r.save(car, "tokeny")
    print("\n".join(r.l))
    print("Raport:", p)


DIST = {"sprint": 1, "short": 1, "mile": 2, "medium": 3, "long": 4}
LUCK = {"season": "pora roku", "weather": "pogoda", "ground_condition": "stan toru", "time": "pora dnia", "track_id": "konkretny tor", "rotation": "kierunek toru",
        "is_basis_distance": "długość toru", "popularity": "faworyt", "post_number": "numer startowy", "grade": "ranga wyścigu"}


def cmd_skille(car, a):
    """Zakup skilli na najwyższą ocenę; z --styl / --dystans / --tor tylko takie, które mogą się aktywować."""
    import race as Q
    from pvp import main_style
    S, D = R.Shop(car), db()["skills"]
    free = S.solve()
    f, _, _ = car.final()
    base = sum(R.stat_score(f[s]) for s in STATS) + R.unique_bonus(car.before_final_buy())
    flt = bool(a.styl or a.dystans or a.tor)
    part, best, label = {}, free, "bez ograniczeń"
    if flt:
        style = main_style(car.apt(), a.styl)
        if a.tor:
            t, _ = Q.find_track(a.tor)
            C = [Q.Course(t)]
        else:
            dt = DIST.get((a.dystans or "").lower()) or max((1, 2, 3, 4), key=lambda k: car.apt()[f"20{k}"])
            surf = 2 if a.nawierzchnia == "dirt" else 1
            C = [c for c in (Q.Course(t) for t in Q.tracks()) if c.dt == dt and c.surface == surf]
        label = f"{Q.STYLE[style]}, " + (C[0].name if a.tor else f"{next(k for k, v in DIST.items() if v == C[0].dt)} {'dirt' if C[0].surface == 2 else 'turf'} ({len(C)} torów)")
        ids = {i for o in S.groups.values() for _, i in o if i} | {e["skill"] for e in S.evo}
        part = {i: Q.usable(i, style, C, cfg()["pvp"]["runners"], a.pogoda) for i in ids}
        S.evo = [e for e in S.evo if part[e["skill"]] > 0]
        best = S.solve(ban={i for i, p in part.items() if p == 0})
    L = lambda b: base + S.total(S.after(b["buy"])) if b is best else base + b["value"]
    tot = L(best)
    print(f"{car.name}: SP {S.budget}, ocena teraz {base + S.total(S.own_base())}")
    print(f"Najlepszy zakup ({label}): ocena {tot}, koszt {best['cost']} SP, zostaje {S.budget - best['cost']}")
    lo, hi = R.rank_info(tot)
    print((f"Do następnego progu rangi ({hi}) brakuje {hi - tot}." if hi else "") + (f" Ograniczenie kosztuje {base + free['value'] - tot} oceny względem zakupu bez filtra." if flt else ""))
    evo = {e["base"]: e for e in best["evo"]}
    print(f"\n   {'skill':34}{'koszt':>6}{'ocena':>7}{'ocena/SP':>10}  uwagi")
    for i in sorted(best["buy"], key=lambda i: (-D[i]["rarity"], -S.val(i) / S.cost_of(i))):
        g = next(o for o in S.groups.values() if any(k == i for _, k in o))
        old = g[0][1]
        v = S.val(i) - (S.val(old) if old else 0) + (S.val(evo[i]["skill"]) - S.val(i) if i in evo else 0)
        n = []
        low = [k for c, k in g if k and k != i and c and c < S.cost_of(i)]
        if low:
            n.append("razem z: " + ", ".join(S.name(k) for k in low))
        if i in evo:
            n.append(f"ewolucja → {S.name(evo[i]['skill'])}")
        if flt:
            luck = sorted({t for al in D[i]["alts"] for k, t in LUCK.items() if re.search(rf"\b{k}\b", al["cond"] + "&" + (al["pre"] or ""))})
            if luck or part[i] < 1:
                n.append("nie zawsze: " + (", ".join(luck) or "zależy od układu toru") + (f" ({part[i] * 100:.0f}% torów)" if part[i] < 1 else ""))
        print(f"   {S.name(i):34}{S.cost_of(i):6}{v:7}{v / S.cost_of(i):10.2f}  {'; '.join(n)}")
    for e in best["evo"]:
        print(f"Ewolucja {S.name(e['skill'])}: " + "; ".join(e["conds"]))
    if flt:
        out = [i for i in free["buy"] if part.get(i) == 0]
        if out:
            print("Pominięte, bo nie zadziałają: " + ", ".join(S.name(i) for i in out))


def cmd_ev(car, a):
    if not car.gm:
        sys.exit("Model wartości oczekiwanej działa w Grand Masters.")
    r = Report()
    r(f"# {car.name} – wartość oczekiwana decyzji\n")
    bad = V.career_section(r, car, EV.cached(car.path, a.proby or 600))
    for l, n, x, y in bad[:12]:
        print(f"T{n}: {x} → {y}  (-{l:.0f})")
    print("Raport:", r.save(car, "ev"))


def cmd_bogini(car, a):
    r = Report()
    V.cmd_bogini(car, a, r)
    p = r.save(car, "bogini")
    print("\n".join(r.l))
    print("Raport:", p)


def cmd_doradz(car, a):
    if not car.gm:
        sys.exit("Model wartości oczekiwanej działa w Grand Masters.")
    V.cmd_doradz(car, a)


def cmd_tura(car, a):
    if car.gm:
        return V.cmd_tura(car, a)
    m, *_ = build(car)
    T = m.T.get(a.tura)
    if not T:
        sys.exit(f"Brak tury z decyzją: {a.tura}")
    print(f"T{T.n}  energia {T.energy}/{T.maxe}  mood {T.mood}/5  " + "  ".join(f"{PL[s]} {v}" for s, v in T.stats.items()))
    print(f"{'':3}{'opcja':12}{'staty+SP':>9}{'energia':>9}{'bond':>6}{'SUMA':>7}  porażka  przyrosty")
    for o, v, en, bv, tk, tot, f in rows_of(m, T):
        g = ", ".join(f"{PL[s]}+{x}" for s, x in (o.gain or {}).items() if s in PL and x)
        print(f"{'>> ' if o is T.chosen else '   '}{oname(o):12}{v:9.0f}{en:9.0f}{bv:6.0f}{tot:7.0f}  {f:5.0f}%   {g}")


# ---------------------------------------------------------------- PVP
def cmd_pvp(car, a):
    import pvp as P, race as Q
    p = P.Pvp(car, cfg(), a.styl, a.pogoda)
    r = Report()
    r(f"# {car.name} – analiza pod PvP\n")
    r(f"Styl: **{Q.STYLE[p.style]}**, statystyki " + " / ".join(f"{PL[s]} {p.stats[s]}" for s in STATS) + "\n")
    r("L = długości konia (2,5 m). Symulacja jednego konia: pozycja w stawce, blokowanie i walka o miejsce są tylko przybliżone szansą, więc porównuj warianty tego samego konia, a nie traktuj L jako przewidywanego wyniku. Wyniki na dircie są mniej pewne (knowledge/pvp.md).\n")
    if a.tor:
        T, more = Q.find_track(a.tor)
        if more:
            print("Pasuje kilka torów, biorę", T["name"], "| inne:", ", ".join(x["name"] for x in more[:5]))
        C = Q.Course(T)
    else:
        scan = p.scan()
        if not scan:
            sys.exit("Koń nie ma aptitude B lub lepszej na żadnym torze – podaj --tor.")
        r("## Najlepsze tory\n")
        r("Przewaga nad koniem odniesienia tego samego stylu bez skilli (statystyki w `data/config.json`, A we wszystkim).\n")
        by = collections.defaultdict(list)
        for x in scan:
            by[(x[1].dt, x[1].surface)].append(x)
        top = max(by, key=lambda k: sum(x[0] / x[1].D for x in by[k]) / len(by[k]))
        C = Q.Course(Q.find_track(cfg()["pvp"]["default_tracks"][f"{top[0]}{'t' if top[1] == 1 else 'd'}"])[0])
        r.table(["Dystans", "Średnia przewaga", "Najlepsze tory", "Pełny last spurt"],
                [[f"{P.DT[d]} {'turf' if s == 1 else 'dirt'} (apt {'?GFEDCBAS'[p.apt[f'20{d}']]})", f"{sum(x[0] for x in l) / len(l):+.1f} L ({sum(x[0] / x[1].D for x in l) / len(l) * 1000:+.1f} na 1000 m)",
                  ", ".join(f"{x[1].name} {x[0]:+.1f}" for x in l[:3]), f"{100 * sum(x[2] for x in l) / len(l):.0f}%"]
                 for (d, s), l in sorted(by.items(), key=lambda z: -sum(x[0] / x[1].D for x in z[1]) / len(z[1]))])
    r(f"## Szczegóły: {C.name}\n")
    w, wsp, sens, sh, opt, gain, full = p.weights(C)
    r(f"Pełny last spurt: {full * 100:.0f}% przebiegów. Wszystkie obecne skille razem (bez unikatu): ok. {sh['skills_total']:.1f} L.\n")
    r("### Statystyki\n")
    r.table(["", *[PL[s] for s in STATS]], [["obecnie", *[p.stats[s] for s in STATS]], ["+50 daje (L)", *[f"{sens[s]:+.2f}" for s in STATS]],
                                             ["lepszy rozkład tej samej puli", *[opt[s] for s in STATS]]])
    r(f"Przesunięcie punktów do lepszego rozkładu: ok. **{gain:+.1f} L**. Speed, power i wit ponad 1200 liczą się w wyścigu w połowie.\n")
    r("### Skille\n")
    S, val = sh["S"], sh["val"]
    have = S.after(S.bought())
    hv = S.after(sh["best"]["buy"])
    r(f"Wartości L liczone przy reszcie najlepszego zestawu (np. druga regeneracja daje mniej niż pierwsza). Pełny spurt: kupiony {sh['full'][0] * 100:.0f}%, najlepszy {sh['full'][1] * 100:.0f}%.\n")
    r(f"Najlepszy zestaw za {S.budget} SP na tym torze: **{sh['gain']:+.1f} L** względem kupionego.\n")
    r(f"- dokupić: {', '.join(f'{nm(i)} ({val.get(i, 0):.1f} L)' for i in sorted(hv - have, key=lambda i: -val.get(i, 0))) or '–'}")
    r(f"- zrezygnować: {', '.join(f'{nm(i)} ({val.get(i, 0):.1f} L)' for i in sorted(have - hv, key=lambda i: -val.get(i, 0))) or '–'}")
    if sh["evo"]:
        r(f"- ewolucje: {', '.join(nm(e['skill']) for e in sh['evo'])}")
    r("")
    rows = []
    for o in S.groups.values():
        for c, i in o:
            if i and c:
                rows.append((val.get(i, 0) / c * 100, val.get(i, 0), c, i))
    rows.sort(reverse=True)
    D = db()["skills"]
    mark = lambda i, kit: "✔" if i in kit else "wyższy" if any(D[k]["group"] == D[i]["group"] and D[k]["rate"] > D[i]["rate"] for k in kit) else ""
    r.table(["Skill", "L", "Koszt", "L na 100 SP", "Kupiony", "W najlepszym"],
            [[nm(i), f"{v:.2f}", c, f"{q:.2f}", mark(i, have), mark(i, hv)] for q, v, c, i in rows[:30]])
    r("„wyższy” = w zestawie jest lepsza wersja tego skilla (◎ albo złoty), więc ten jest już zawarty. Koszt ◎/złotego obejmuje wersję niższą.\n")
    zero = [nm(i) for i in have if val.get(i, 0) < .05]
    if zero:
        r("Kupione, a na tym torze praktycznie bez efektu: " + ", ".join(zero) + ".\n")
    # tury pod PvP
    m = K.Model(car, w, max(wsp, 1e-6), cfg())
    r("### Tury oceniane wagami PvP\n")
    r("Ta sama analiza co w `score`, ale punkty statystyk i SP przeliczone na L na tym torze.\n")
    bad = []
    for t, T in m.T.items():
        if not T.kind or (T.forced and T.races):
            continue
        z = rows_of(m, T)
        ch = next((x for x in z if x[0] is T.chosen), None)
        if ch and z[0][5] > ch[5]:
            bad.append((z[0][5] - ch[5], t, oname(ch[0]), oname(z[0][0])))
    bad.sort(reverse=True)
    r.table(["Tura", "Wybrane", "Lepsze pod PvP", "Strata (L)"], [[f"T{t}", x, y, f"{d:.2f}"] for d, t, x, y in bad[:10]])
    f = r.save(car, "pvp" + ("_" + a.tor.replace(" ", "-") if a.tor else ""))
    print("\n".join(r.l))
    print("Raport:", f)


def cmd_ranking(a):
    import pvp as P, race as Q
    if not a.tor:
        sys.exit("Podaj --tor, np. --tor \"Kyoto 3200\"")
    T, _ = Q.find_track(a.tor)
    C, out = Q.Course(T), []
    for x in load.list_careers():
        car = load.Career(x)
        for st in ([a.styl] if a.styl else [None]):
            p = P.Pvp(car, cfg(), st, a.pogoda)
            t0, _, _ = Q.simulate(C, p.ref(C), [], [[]], p.N)
            t, fu, _ = Q.simulate(C, p.horse(C), p.skills, [[]], p.N)
            out.append((float(t.mean()), car, p, float(Q.lengths(t0[0], t[0], C)), float(fu[0])))
    out.sort(key=lambda z: z[0])
    print(f"Ranking na {C.name} (czas z symulacji, tylko do porównań; różnica do najlepszego):")
    for k, (t, car, p, ref, fu) in enumerate(out, 1):
        print(f"{k:2}. {car.name:45} {Q.STYLE[p.style]:6} {t:7.2f}s  {-(t - out[0][0]) * C.base * 1.17 / 2.5:+6.1f} L  pełny spurt {fu * 100:3.0f}%  ocena {p.score}  {car.path.name[:19]}")


# ---------------------------------------------------------------- SELFTEST
def cmd_selftest(car, a):
    ok = True

    def chk(name, good, info=""):
        nonlocal ok
        ok &= bool(good)
        print("OK  " if good else "BŁĄD", name, info)

    tr = [T for T in car.turns.values() if T.kind == "train" and T.chosen]
    bad = [T.n for T in tr if any(T.gained[s] != T.chosen.gain.get(s, 0) for s in K.TYPES)]
    chk("podgląd treningu = log", not bad, f"{len(tr) - len(bad)}/{len(tr)} {bad or ''}")
    f, _, real = car.final()
    S = R.Shop(car)
    have = S.after(S.bought())
    calc = sum(R.stat_score(f[s]) for s in STATS) + R.unique_bonus(car.before_final_buy()) + S.total(have)
    chk("ocena z wyliczenia = z gry", real is None or calc == real, f"{calc} / {real}")
    left = load._ci(car.snaps[-1][2])["skill_point"]
    cost = sum(S.cost_of(i) or 0 for i in S.bought())
    chk("koszt skilli = wydane SP", cost == S.budget - left, f"{cost} / {S.budget - left}")
    n = g = 0
    for T in car.turns.values():
        if T.dec is None:
            continue
        for o in T.options:
            if o.kind == "train" and o.enabled:
                n += 1
                g += load.fail_rate(o.cmd, o.level, T.energy) == o.fail
    chk("wzór na % porażki (karty mogą go obniżać)", g / max(1, n) > .9, f"{g}/{n}")
    if car.gm:
        for x in EV.check(car):
            chk(*x)
        import live
        chk(*live.check(car))
        import decks
        cal, bond, par = decks.check(car)
        chk("talia: kalendarz celów i bond na starcie jak w grze", cal and bond, f"sparki rodziców dały razem {par.sum():.0f} statystyk")
        m, *_ = build(car)
        cy = m.cycles()
        z = sum(K.goddess_probs(tuple(c[-1].board["frags"])).get(c[-1].used, 0) > 0 for c in cy)
        chk("reguła 1./5. slotu", z == len(cy), f"{z}/{len(cy)}")
        z = sum(max(m.plan(c, True), key=lambda x: x[0])[1] == tuple(c[-1].board["frags"]) for c in cy)
        chk("odtworzenie plansz tokenów", z == len(cy), f"{z}/{len(cy)}")
        dev = max(abs(max(m.plan(c, True), key=lambda x: x[0])[2] - c[-1].pre_energy) for c in cy)
        chk("odtworzenie energii w cyklach", dev < 1, f"największa różnica {dev:.0f}")
        z = n = 0
        for T in car.turns.values():
            if T.dec is None or not T.board["frags"]:
                continue
            for i, (sid, size) in T.board["crystals"].items():
                src = [T.board["frags"][k] for k in {9: (0, 1), 10: (2, 3), 11: (4, 5), 12: (6, 7)}.get(i, ())]
                if src:
                    n += 1
                    z += K.color(sid) == K.color(src[0]) and size == (2 if K.color(src[0]) == K.color(src[1]) else 3)
        chk("reguły kryształów", z == n, f"{z}/{n}")
    print("WSZYSTKO OK" if ok else "SĄ BŁĘDY")
    sys.exit(0 if ok else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["lista", "score", "ev", "tura", "doradz", "skan", "bogini", "tokeny", "skille", "talia", "pvp", "ranking", "selftest"])
    ap.add_argument("kariera", nargs="?")
    ap.add_argument("-t", "--tura", type=int)
    ap.add_argument("--tor")
    ap.add_argument("--styl", help="front / pace / late / end")
    ap.add_argument("--dystans", choices=list(DIST), help="skille: tylko takie, które mogą zadziałać na tym dystansie")
    ap.add_argument("--nawierzchnia", choices=["turf", "dirt"], default="turf")
    ap.add_argument("--pogoda", type=int, choices=[1, 2, 3, 4], help="stan toru: 1 firm, 2 good, 3 soft, 4 heavy")
    ap.add_argument("--proby", type=int, help="liczba losowych przyszłości na opcję (więcej = dokładniej i wolniej)")
    ap.add_argument("--wyscigi", action="store_true", help="tura/doradz: dodatkowo szanse we wszystkich wyścigach i porównanie, kiedy biec")
    ap.add_argument("--event", action="store_true", help="skan/doradz: najlepszy wybór w evencie, na który czeka gra; tura -t N: eventy z wyborem z tej tury")
    ap.add_argument("--pvp", type=int, nargs="?", const=0, metavar="STAMINA", help="skan/doradz/tura: tryb PvP z celem Staminy na koniec kariery, np. --pvp 900 (bez tego: sama ocena)")
    ap.add_argument("--power", type=int, default=1000, help="tryb PvP: cel Power (domyślnie 1000)")
    ap.add_argument("--wit", type=int, default=1000, help="tryb PvP: cel Wit (domyślnie 1000; 0 = bez celu)")
    ap.add_argument("--sp", type=int, default=3300, help="tryb PvP: cel SP zdobytych w całej karierze, razem z już wydanymi (domyślnie 3300; 0 = bez celu)")
    ap.add_argument("--waga-sp", type=float, default=2.0, help="tryb PvP: ile razy ważniejsze jest każde SP niż w samej ocenie (domyślnie 2)")
    ap.add_argument("--sr", action="store_true", help="talia --pvp: bierz pod uwagę też karty SR (domyślnie tylko SSR; bez --pvp zawsze obie)")
    ap.add_argument("--co", type=float, default=2, help="skan: co ile sekund sprawdzać, czy jest nowa tura")
    ap.add_argument("--stan", help="doradz: plik JSON ze stanem tury")
    ap.add_argument("--szablon", help="doradz: zapisz bieżący stan do pliku JSON, żeby go ręcznie zmienić")
    a = ap.parse_args()
    if a.pvp is not None and (a.cmd not in ("skan", "doradz", "tura", "talia") or not 100 <= a.pvp <= 2000 or a.waga_sp <= 0):
        ap.error("--pvp STAMINA (100-2000) działa z komendami skan, doradz, tura i talia, np. skan --pvp 900; --waga-sp musi być większe od 0")
    if a.pvp is not None and (0 < a.sp < 500 or a.sp < 0 or a.wit < 0):
        ap.error("--sp to teraz cel SP na całą karierę (np. --sp 3300); ważność SP ustawia --waga-sp")
    if a.cmd == "lista":
        for p in load.list_careers():
            c = load.Career(p)
            f, _, s = c.final()
            print(f"{p.name}\n   {c.name}, ocena {s}, " + " ".join(f"{PL[k]} {f[k]}" for k in STATS) + f", tur {len(c.turns)}")
        return
    if a.cmd == "ranking":
        return cmd_ranking(a)
    if a.cmd == "skan":
        import live
        return live.scan(a)
    if a.cmd == "talia":
        import decks
        return decks.cmd_talia(a, DIST)
    if a.cmd == "tura" and not a.tura:
        ap.error("podaj -t NUMER")
    car = load.Career(load.find_career(a.kariera))
    RO.update([car])                                        # rywale z nowych wyścigów
    EC.update([car])                                        # nagrody z nowych eventów
    globals()["cmd_" + a.cmd](car, a)


if __name__ == "__main__":
    main()
