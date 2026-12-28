"""Dobór talii: symuluje całe kariery wybranego konia z różnymi taliami i ocenia je razem ze skillami, które talia daje.

Ocena talii = średnia z symulowanych karier: statystyki końcowe + najlepszy zakup skilli za zdobyte SP
(hinty z treningów, skille z eventów kart, skille konia). Zasady i ograniczenia: knowledge/talia.md.
"""
import functools, json, os, time
import numpy as np
import ev, load, sim
import raceodds as RO
from cards import Deck, card_level
from load import ROOT, STATS, db
from rating import HINT, skill_value

STY = {1: "nige", 2: "senko", 3: "sashi", 4: "oikomi"}
DIS = {1: "short", 2: "mile", 3: "middle", 4: "long"}
MAXLV = {3: (30, 35, 40, 45, 50), 2: (25, 30, 35, 40, 45), 1: (20, 25, 30, 35, 40)}
CAPS = (1500, 1400, 1500, 1300, 1300)
P_GOLD, P_WHITE, P_GOD = .85, .3, .1                      # szansa, że event karty da złoty / biały skill (4 zapisane kariery: złote 13 z 15, białe 7 z 24)
GOD_SURE = {"Uma Stan": 1, "Productive Plan": 1, "Countermeasure": 1, "Deep Breaths": 1, "All I've Got": 1, "Divine Speed": 3, "Triple 7s": 1, "High Speed": 3}
SPEED_SKILLS = 3                                          # skille prędkości posiadane w trakcie kariery (średnio w zapisach; wpływa na Mejiro Ramonu)
RESERVE = 300                                             # PvP: SP odłożone na dziedziczone unikaty rodziców (nie zależą od talii)
BIN = 10                                                  # dokładność kosztów w SP


def downloads(name):
    p = load.career_dir().parent / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


@functools.lru_cache(None)
def event_skills():
    d = json.loads((ROOT / "data" / "card_events.json").read_text(encoding="utf-8"))["cards"]
    return {int(k): v for k, v in d.items()}


def trainee(card, rarity=5, talent=5, style=None, dist=None, ground=None):
    """Dane konia w takim układzie, jaki mają zapisy kariery."""
    c = db()["cards"][card]
    apt = dict(c["apt"])
    style = style or max((1, 2, 3, 4), key=lambda k: (apt["running_style_" + STY[k]], -k))
    apt["running_style_" + STY[style]] = max(7, apt["running_style_" + STY[style]])      # sparki rodziców podnoszą do A
    if dist:
        apt["distance_" + DIS[dist]] = max(7, apt["distance_" + DIS[dist]])
    if ground:
        apt["ground_" + ground] = max(7, apt["ground_" + ground])
    ro = [i for i in db()["chara_routes"][str(card // 100)]["0"]
          if (r := db()["routes"][str(i)])[0] <= 72 and r[1] == 0 and r[3] in (0, 1)] + [990000]
    ci = {"card_id": card, "turn": 1, "rarity": rarity, "talent_level": talent, "race_running_style": style, "route_race_id_array": ro}
    ci.update({"proper_" + k: v for k, v in apt.items()})
    return ci


def initial(deck, cards, base, parents):
    """Statystyki i bond na starcie: koń + efekty kart + sparki rodziców."""
    S, bond = np.asarray(base, float) + parents, np.zeros(deck.n)
    for i in range(deck.n):
        two = lambda t: deck.e[i].get(t, 0) + deck.u[i].get(t, 0)
        S += [two(t) for t in (9, 10, 11, 12, 13)]
        bond[i] = two(14)
        for t, v0, v1, *_ in deck.sp_u[i]:
            if t == 105:                                 # statystyki startowe za typy kart w talii
                for f in deck.type:
                    if f >= 0:
                        S[f] += v0
    return S, bond


class Setup:
    """Jeden koń i tryb: buduje środowisko symulacji dla dowolnej talii."""

    def __init__(self, ci, goal=None, parents=(23,) * 5):
        self.ci, self.goal, self.parents = ci, goal, np.asarray(parents, float)
        cfg = json.loads((ROOT / "data" / "config.json").read_text(encoding="utf-8"))
        self.sp, self.hint = cfg["sp_rate"], cfg["hint_level_sp"]
        self.races = None

    def env(self, cards):
        c = db()["cards"][self.ci["card_id"]]
        d = Deck(cards, c["growth"], SPEED_SKILLS)
        k = self.goal["k"] if self.goal else 1
        e = sim.Env(d, ev.calendar(self.ci), CAPS, ev.odds(), self.sp * k, self.hint * self.sp * k)
        e.goal = self.goal
        S, bond = initial(d, cards, c["base"][str(self.ci["rarity"])], self.parents)
        RO.attach(e, self.ci, 1, S)
        s = sim.init(e, 1)
        s["S"][0], s["bond"][0] = S, bond
        return e, s

    def play(self, cards, K, seed=5, w=None, tune=False):
        """K całych karier. w = (wagi, przebieg) z tej samej albo podobnej talii, żeby nie liczyć ich od zera; tune = popraw je jednym przebiegiem."""
        e, s = self.env(cards)
        if w is None:
            ev.set_weights(e, s, 1, K=80)
        else:
            e.w, e.w0, e.traj, e.spr = w
            if tune:
                ev.set_weights(e, s, 1, K=160, rounds=1)
        m = sim.take(s, np.zeros(K, int))
        sim.rollout(e, m, 1, seed, K, np.arange(K))
        return e, m


# ---------------------------------------------------------------- skille
def apt_of(ci):
    g = lambda k: ci["proper_" + k]
    d = {f"10{k}": g("running_style_" + v) for k, v in STY.items()}
    d.update({f"20{k}": g("distance_" + v) for k, v in DIS.items()})
    return dict(d, turf=g("ground_turf"), dirt=g("ground_dirt"))


@functools.lru_cache(None)
def chains():
    """{grupa: [skille od najtańszego]} – jak w rating.Shop."""
    D, by = db()["skills"], {}
    for i, s in D.items():
        if s["rarity"] <= 2 and s["rate"] > 0 and s["cost"]:
            by.setdefault(s["group"], []).append(i)
    return {g: sorted(v, key=lambda i: D[i]["rate"]) for g, v in by.items()}


def own_skills(ci):
    return [i for i, need in db()["cards"][ci["card_id"]].get("own", []) if need <= ci["talent_level"] and i in db()["skills"]]


def tip_sets(ci, cards, hc, rng, n):
    """n losowych zestawów hintów {(grupa, rzadkość): poziom}: skille konia, hinty z treningów (hc [n, karta]) i eventy kart."""
    D, EV = db()["skills"], event_skills()
    own, out = own_skills(ci), []
    d = [db()["supports"][c] for c, _ in cards]
    lv = [1 + e for e in Deck(cards, [0] * 5).hintlv]
    for j in range(n):
        T = {}
        def add(i, l):
            k = (D[i]["group"], D[i]["rarity"])
            T[k] = min(5, T.get(k, 0) + l)
        for i in own:
            add(i, 0)
        for q, (c, _) in enumerate(cards):
            h = d[q].get("hints", [])
            if h:
                for i in rng.integers(0, len(h), int(hc[j, q])):
                    add(h[i], int(lv[q]))
            for i in EV.get(c, []):
                nm = D[i]["name"]
                if d[q]["chara"] == 9040:
                    p, l = (1, GOD_SURE[nm]) if nm in GOD_SURE else (P_GOD, 1)
                else:
                    p, l = (P_GOLD if D[i]["rarity"] == 2 else P_WHITE), 1
                if rng.random() < p:
                    add(i, l)
        out.append(T)
    return out


def shop(T, budget, val, rate=0.0, detail=False):
    """Najlepszy zakup przy hintach T: plecak po grupach. rate = wartość 1 niewydanego SP. Zwraca wartość (i listę skilli)."""
    D, B = db()["skills"], int(budget // BIN)
    dp, pick = np.zeros(B + 1), []
    for g in sorted({k[0] for k in T}):
        cost, opts = 0, []
        for i in chains().get(g, []):
            r = D[i]["rarity"]
            l = T.get((g, r), 0 if r == 1 and (g, 2) in T else None)
            if l is None:
                break
            cost += int(D[i]["cost"] * (1 - HINT[l]) + 1e-6)
            if val.get(i, 0) > 0:
                opts.append((int(np.ceil(cost / BIN - 1e-9)), val[i], i))
        best, who = dp, np.zeros(B + 1, int)
        for q, (c, v, i) in enumerate(opts):
            if c <= B:
                x = np.full(B + 1, -1.0)
                x[c:] = dp[:B + 1 - c] + v
                m = x > best
                best, who = np.where(m, x, best), np.where(m, q + 1, who)
        dp = best
        if detail:
            pick.append((opts, who))
    tot = dp + rate * BIN * (B - np.arange(B + 1))
    w = int(tot.argmax())
    if not detail:
        return float(tot[w])
    kit, k = [], w
    for opts, who in reversed(pick):
        if who[k]:
            c, _, i = opts[who[k] - 1]
            kit.append(i)
            k -= c
    return float(tot[w]), kit


# ---------------------------------------------------------------- wartość talii
class Value:
    """Zamienia wynik symulacji na jedną liczbę: ocenę (tryb zwykły) albo długości w wyścigu (tryb PvP)."""

    def __init__(self, ci, goal=None):
        self.ci, self.goal, self.apt = ci, goal, apt_of(ci)
        self.val = {i: skill_value(i, self.apt) for i, s in db()["skills"].items() if s["rarity"] <= 2}
        self.rate, self.curve, self.lpp = 0.8, None, 0.0

    def stats(self, S, sp):
        if self.goal is None or self.curve is None:
            return np.interp(S, np.arange(len(sim.SCF)), sim.SCF).sum(1)
        v = sum(np.interp(S[:, k], x, y) for k, (x, y) in self.curve.items())
        return v + sim.goal_value(self.goal, S, sp) * self.lpp      # kary za braki do celów, przeliczone na długości


def _race_job(a):
    """Zysk w długościach każdego wariantu względem pustego, średnia z torów."""
    import race as Q
    tracks, stats, style, apt, var, dst, N, ground, runners = a
    out = []
    for t in tracks:
        C = Q.Course(t)
        h = Q.horse(stats, style, apt, C, 2, ground, runners)
        d = [{}] + [{k: v - h["S"][k] for k, v in Q.horse(y, style, apt, C, 2, ground, runners)["S"].items()} for y in dst] if dst else None
        T, _, _ = Q.simulate(C, h, [], [[]] + var, N, dstat=d)
        out.append([float(Q.lengths(T[0], T[k], C)) for k in range(1, len(var) + 1)])
    return np.mean(out, 0)


GRID = {0: (900, 1050, 1200, 1350, 1500, 1650), 2: (600, 800, 1000, 1200, 1400, 1600), 3: (400, 650, 900, 1150, 1400), 4: (400, 650, 900, 1150, 1400)}


def race_values(V, tracks, S, ids, pool, workers, ground=None, runners=9, N=160):
    """Tryb PvP: ile długości dają skille i statystyki przy typowych statystykach S tego konia."""
    st = {k: float(x) for k, x in zip(STATS, S)}
    st["stamina"] = max(st["stamina"], V.goal["sta"])
    style = V.ci["race_running_style"]
    job = lambda var, dst=None, n=N: (tracks, st, style, V.apt, var, dst, n, ground, runners)
    ch = [ids[i:i + 6] for i in range(0, len(ids), 6)]
    pts = [(k, x) for k, g in GRID.items() for x in g]
    r1 = pool.map_async(_race_job, [job([[i] for i in c]) for c in ch], chunksize=1)
    r2 = pool.map_async(_race_job, [job([[]], [dict(st, **{STATS[k]: x})], 3 * N) for k, x in pts], chunksize=1)
    V.val = {i: max(0.0, float(v)) for c, r in zip(ch, r1.get()) for i, v in zip(c, r)}
    y = {p: float(r[0]) for p, r in zip(pts, r2.get())}
    V.curve = {k: (np.array(g, float), np.maximum.accumulate([y[k, x] for x in g])) for k, g in GRID.items()}
    V.rate = 0.0


# ---------------------------------------------------------------- ocena jednej talii (w procesach)
_W = {}


def _init(ci, goal):
    _W["su"] = Setup(ci, goal)


def _eval(a):
    """(klucz, karty, K, ziarno, wagi, poprawić wagi?, szczegóły?, wyceny) -> (klucz, średnia, błąd, opis)."""
    key, cards, K, seed, w, tune, det, V = a
    su = _W["su"]
    e, m = su.play(cards, K, seed, w, tune)
    n = min(K, (75, 150, 400)[(K > 200) + (K > 600)] if su.goal else 16 if K <= 200 else 40 if K <= 600 else 160)      # zakup skilli jest tani, a mało próbek daje duży szum
    j = np.arange(n)
    rng = np.random.default_rng([seed, 9])
    T = tip_sets(su.ci, cards, m["hc"][j], rng, n)
    left = RESERVE if su.goal else 0
    kits = [shop(t, max(0, m["sp"][i] - left), V.val, V.rate, det) for i, t in zip(j, T)]
    sk = np.array([k[0] if det else k for k in kits])
    st = V.stats(m["S"], m["sp"])
    x = st[:n] + sk
    info = {"S": m["S"].mean(0), "sp": m["sp"].mean(), "st": st.mean(), "sk": sk.mean(), "dead": m["dead"].mean(), "w": (e.w, e.w0, e.traj, e.spr),
            "race": m["k_race"].mean()}
    if su.goal:
        info["ok"] = {k: v.mean() for k, v in sim.goal_met(su.goal, m["S"], m["sp"]).items()}
        info["pen"] = {k: -v.mean() * V.lpp for k, v in sim.goal_parts(su.goal, m["S"], m["sp"]).items()}
    if det:
        c = {}
        for _, k in kits:
            for i in k:
                c[i] = c.get(i, 0) + 1 / n
        info["kit"], info["kits"], info["Sm"] = c, [k for _, k in kits[:4]], m["S"][:4]
    return key, float(st.mean() + sk.mean()), float(np.sqrt(st.var() / K + sk.var() / n)), info


class Search:
    def __init__(self, ci, goal, tracks=None, workers=None, ground=None, say=print, sr=True):
        self.ci, self.goal, self.tracks, self.ground, self.say = ci, goal, tracks, ground, say
        self.workers = workers or max(2, (os.cpu_count() or 4) - 3)
        D = db()["supports"]
        me, now = ci["card_id"] // 100, time.time()
        own = {c["support_card_id"]: (card_level(c["support_card_id"], c["exp"]), c["limit_break_count"]) for c in downloads("support_card_data.json")}
        ok = lambda i: i in D and (D[i]["type"] == 1 or D[i]["chara"] == 9040) and D[i]["chara"] != me
        self.lv = {(i, 0): min(lv, MAXLV[D[i]["rarity"]][lb]) for i, (lv, lb) in own.items() if ok(i) and D[i]["rarity"] >= (2 if sr else 3)}
        self.lb = {i: lb for i, (_, lb) in own.items()}
        self.lv.update({(i, 1): 50 for i in D if ok(i) and D[i]["rarity"] == 3 and D[i]["start"] <= now and own.get(i, (0, 0))[1] < 4})
        self.god = next(((i, b) for i, b in sorted(self.lv) if D[i]["chara"] == 9040), None)
        self.V, self.seen = Value(ci, goal), {}
        from multiprocessing import Pool
        self.Pool = Pool

    def legal(self, deck):
        D = db()["supports"]
        return len({D[i]["chara"] for i, _ in deck}) == len(deck) and sum(b for _, b in deck) <= 1

    def run(self, p, decks, K, seed=5, w=None, tune=False, det=False):
        """w = wagi strategii: None (od zera), wspólne dla wszystkich talii albo {talia: wagi}."""
        js = [(d, [(c[0], self.lv[c]) for c in d], K, seed, w.get(d) if isinstance(w, dict) else w, tune, det, self.V) for d in decks]
        return {k: (v, se, i) for k, v, se, i in p.imap_unordered(_eval, js, chunksize=1)}

    def start(self):
        """Talia początkowa: znane mocne karty, bez konfliktów."""
        d = [self.god]
        for i in (30028, 30134, 30019, 30010, 30107, 30101, 30016, 30034, 30088, 30025, 30074, 30011, 30062):
            c = next((c for c in ((i, 0), (i, 1)) if c in self.lv), None)
            if c and len(d) < 6 and self.legal(d + [c]):
                d.append(c)
        return tuple(sorted(d))

    def go(self, K=(150, 600, 1000, 4000), wide=False):
        t0 = time.time()
        base = self.start()
        with self.Pool(self.workers, _init, (self.ci, self.goal)) as p:
            x = self.run(p, [base], 400)[base][2]
            if self.goal:
                self.prepare(p, x)
            return self.search(p, base, K, wide, t0, x["w"])

    def prepare(self, p, info):
        """PvP: wartość skilli i statystyk w długościach oraz przelicznik kar za braki do celów."""
        import race as Q
        D, C = db()["supports"], [Q.Course(t) for t in self.tracks]
        ids = {i for c in self.lv for i in D[c[0]].get("hints", []) + event_skills().get(c[0], [])} | set(own_skills(self.ci))
        ids = {k for i in ids for k in chains().get(db()["skills"][i]["group"], [])}
        ids = sorted(i for i in ids if Q.usable(i, self.ci["race_running_style"], C, 9, self.ground) > 0)
        self.say(f"Liczę wartość {len(ids)} skilli na torach: {', '.join(c.name for c in C)}")
        race_values(self.V, self.tracks, info["S"], ids, p, self.workers, self.ground)
        # ile długości jest wart 1 „punkt” strategii: zysk z +100 do Speed, Power, Guts i Wit w wyścigu względem tego samego w ocenie
        # (nie z wartości ostatnich SP: przy ok. 3000 SP bywa bliska zera i kary za braki do celów przestałyby się liczyć)
        up, S, w0 = 0.0, np.asarray(info["S"]), info["w"][1]
        for k, (x, y) in self.V.curve.items():
            up += np.interp(S[k] + 50, x, y) - np.interp(S[k] - 50, x, y)
        self.V.lpp = max(up, .02) / (100 * sum(w0[k] for k in self.V.curve))

    def swaps(self, d, cand, slots=None):
        """Talie różniące się od d jedną kartą: {talia: (karta wyjęta, karta włożona)}."""
        out = {}
        for x in slots or d:
            for c in cand:
                t = tuple(sorted([y for y in d if y != x] + [c]))
                if x != self.god and c not in d and self.legal(t):
                    out[t] = (x, c)
        return out

    def search(self, p, base, K, wide, t0, w):
        dg, tie = (2, .15) if self.goal else (0, 60)
        W = lambda r: {d: x[2]["w"] for d, x in r.items()}         # wagi już policzone dla tych talii
        # PvP: w trakcie szukania wagi tylko poprawiane (szybciej, ale szum ok. 0,2 długości); finał i tabele zawsze liczą je od zera
        quick = lambda w: dict(w=w, tune=True) if self.goal else {}
        b = self.run(p, [base], K[1], **quick(w))[base]
        # 1. każda karta na próbę zamiast najmniej ważnej karty talii początkowej
        mine = [c for c in self.lv if not c[1]]
        pr = self.swaps(base, mine[::16])
        r = self.run(p, list(pr), K[0], w=b[2]["w"])
        loss = {x: np.mean([r[d][0] for d in pr if pr[d][0] == x]) for x in {v[0] for v in pr.values()}}
        weak = sorted(loss, key=lambda x: -loss[x])[:2 if wide else 1]
        js = self.swaps(base, self.lv, weak)
        self.say(f"Sprawdzam {len(self.lv)} kart ({len(mine)} Twoich, {len(self.lv) - len(mine)} do pożyczenia)...")
        r = self.run(p, list(js), K[0], w=b[2]["w"])
        best = {}
        for d, (v, _, _) in r.items():
            best[js[d][1]] = max(v, best.get(js[d][1], -1e9))
        top = lambda q, n: sorted((c for c in best if c[1] == q), key=lambda c: -best[c])[:n]
        cand = set(top(0, 40 if wide else 26) + top(1, 20 if wide else 12)) | set(base)
        res, beam, done, raw = {base: b}, [base], set(), dict(r)
        # 2. zamiany po jednej karcie od najlepszych talii
        for it in range(8):
            todo = [d for d in beam if d not in done]
            if not todo:
                break
            new, seen = {}, {}
            for d in todo:
                done.add(d)
                js = {t: v for t, v in self.swaps(d, cand).items() if t not in res and t not in new}
                q = self.run(p, list(js), K[0], w=res[d][2]["w"])
                new.update(q)
                for t, v in js.items():
                    seen[v[1]] = max(seen.get(v[1], -1e9), q[t][0])
            raw.update(new)
            if new:
                res.update(self.run(p, sorted(new, key=lambda d: -new[d][0])[:12], K[1], **quick(res[beam[0]][2]["w"])))
            was, beam = res[beam[0]][0], sorted(res, key=lambda d: -res[d][0])[:3 if wide else 2]
            if self.goal and not wide:                        # drugi kierunek szukania: najlepsza talia z inną pożyczoną kartą
                bor = lambda d: next((c for c in d if c[1]), None)
                beam = beam[:1] + sorted((d for d in res if bor(d) != bor(beam[0])), key=lambda d: -res[d][0])[:1]
            if not wide:                                      # zostają karty, które wypadły najlepiej w tej rundzie
                k = sorted(seen, key=lambda c: -seen[c])
                cand = set([c for c in k if not c[1]][:14] + [c for c in k if c[1]][:8]) | {c for d in beam for c in d}
            self.say(f"  runda {it + 1}: najlepsza {res[beam[0]][0]:.{dg}f} ({time.time() - t0:.0f} s)")
            if self.goal and it and not wide and res[beam[0]][0] - was < tie / 3:       # dalsze rundy dają już tylko remisy
                break
        if self.goal:
            # Karty do pożyczenia jeszcze raz, wszystkie, na dobrej talii: talii startowej brakuje Staminy, więc tamten odsiew faworyzuje karty Stamina.
            # Każda talia ma tu własne wagi (cudzy przewidywany przebieg Staminy krzywdzi inne karty).
            order = lambda: sorted(res, key=lambda d: -res[d][0])
            d0, bor = order()[0], lambda d: [x for x in d if x[1]]
            js = self.swaps(d0, [c for c in self.lv if c[1]], bor(d0))
            q = self.run(p, list(js), K[0], **quick(res[d0][2]["w"]))
            for t, v in js.items():
                best[v[1]] = q[t][0]
            for x in bor(d0):
                best[x] = res[d0][0]
            more = {t: 1 for d in order()[1:5] for t in self.swaps(d, top(1, 10), bor(d)) if t not in res and t not in q}
            q.update(self.run(p, list(more), K[0], **quick(res[d0][2]["w"])))
            res.update(self.run(p, sorted((t for t in q if t not in res), key=lambda d: -q[d][0])[:12], K[1], **quick(res[d0][2]["w"])))
            if order()[0] != d0:                              # nowa najlepsza talia: jeszcze jedna runda zamian Twoich kart
                d0 = order()[0]
                js = [t for t in self.swaps(d0, [c for c in cand if not c[1]], [x for x in d0 if not x[1]]) if t not in res]
                q = self.run(p, js, K[0], **quick(res[d0][2]["w"]))
                raw.update(q)
                res.update(self.run(p, sorted(q, key=lambda d: -q[d][0])[:12], K[1], **quick(res[d0][2]["w"])))
            self.say(f"  dopracowanie: najlepsza {res[order()[0]][0]:.{dg}f} ({time.time() - t0:.0f} s)")
        # 3. finał na nowych losach
        fin = self.run(p, sorted(res, key=lambda d: -res[d][0])[:20], K[2], seed=77, w=None if self.goal else W(res))
        fin = self.run(p, sorted(fin, key=lambda d: -fin[d][0])[:8], K[3], seed=78, w=W(fin), det=True)
        order = sorted(fin, key=lambda d: -fin[d][0])
        self.wits = self.by_wit(p, order[0], fin, raw, cand, K) if self.goal else []
        # 4. zamienniki dla najlepszej talii: do pożyczenia i z własnych kart
        d0 = order[0]
        bor = [x for x in d0 if x[1]]
        js = self.swaps(d0, [c for c in cand if not c[1]], [x for x in d0 if not x[1]])
        js.update(self.swaps(d0, top(1, 16), bor))
        r = self.run(p, list(js), K[0], w=fin[d0][2]["w"], tune=bool(self.goal), seed=79)
        keep = []
        for x in d0:
            keep += sorted((t for t in r if js[t][0] == x), key=lambda t: -r[t][0])[:7 if x[1] else 2]
        r = self.run(p, keep + [d0], K[2], seed=80)
        subs = sorted(((*js[t], r[t][0] - r[d0][0]) for t in keep), key=lambda z: -z[2])
        return order, fin, subs, time.time() - t0

    def by_wit(self, p, best, fin, raw, cand, K):
        """Najlepsza znaleziona talia dla sąsiednich liczb kart Wit: [(liczba, talia, wynik względem najlepszej, opis)]."""
        D = db()["supports"]
        nw = lambda d: sum(D[i]["cmd"] == 106 for i, _ in d)
        n0, pick = nw(best), {}
        want = [k for k in range(max(0, n0 - 1), n0 + 2)] + ([n0 + 2] if n0 == 0 else [])
        cand = set(cand) | {c for c in sorted((c for c in raw_cards(raw) if D[c[0]]["cmd"] == 106), key=lambda c: -raw_cards(raw)[c])[:8]}
        one = [t for t in self.swaps(best, cand) if nw(t) != n0]                # zamiana jednej karty najlepszej talii
        r = self.run(p, [t for t in one if t not in raw], K[0], w=fin[best][2]["w"])
        r.update({d: v for d, v in raw.items() if nw(d) != n0})
        todo = {k: sorted((d for d in r if nw(d) == k), key=lambda d: -r[d][0])[:6] for k in want if k != n0}
        w = fin[best][2]["w"]
        q = self.run(p, [d for v in todo.values() for d in v], K[1], w=w, tune=True)
        top = {k: max(v, key=lambda d: q[d][0]) for k, v in todo.items() if v}
        js = {t: k for k, d in top.items() for t in self.swaps(d, cand) if nw(t) == k and t not in q}      # i dopracowanie tej talii
        z = self.run(p, list(js), K[0], w=fin[best][2]["w"])
        more = [d for k in top for d in sorted((t for t in z if js[t] == k), key=lambda t: -z[t][0])[:5]]
        q.update(self.run(p, more, K[1], w=w, tune=True))
        last = {k: sorted((d for d in q if nw(d) == k), key=lambda d: -q[d][0])[:3] for k in top}
        x = self.run(p, [best] + [d for v in last.values() for d in v], K[2], seed=81)
        out = [(n0, best, 0.0, x[best][2])]
        for k, v in last.items():
            d = max(v, key=lambda d: x[d][0])
            out.append((k, d, x[d][0] - x[best][0], x[d][2]))
        return sorted(out, key=lambda o: o[0])


def raw_cards(raw):
    """{karta: najlepszy wynik talii z tą kartą}."""
    out = {}
    for d, v in raw.items():
        for c in d:
            out[c] = max(out.get(c, -1e9), v[0])
    return out


# ---------------------------------------------------------------- komenda
GN = (("sta", "Stamina"), ("pow", "Power"), ("wit", "Wit"), ("sp", "SP"))
TYP = {101: "Speed", 105: "Stamina", 102: "Power", 103: "Guts", 106: "Wit", 0: "group"}


def find_horse(name):
    own = {c["card_id"]: (c["rarity"], c["talent_level"]) for c in downloads("card_data.json") or []}
    C = db()["cards"]
    if not name:
        raise SystemExit('Podaj konia, np. talia "Agnes Tachyon"')
    w = str(name).lower().split()
    hit = [i for i, c in C.items() if "base" in c and (str(i) == str(name) or all(x in c["name"].lower() for x in w))]
    hit = [i for i in hit if i in own] or hit
    if not hit:
        raise SystemExit(f"Nie znam konia: {name}")
    if len(hit) > 1:
        raise SystemExit("Kilka wersji, podaj numer albo dokładniejszą nazwę:\n" + "\n".join(f"  {i}  {C[i]['name']}" for i in hit))
    if hit[0] not in own:
        print("Uwaga: nie masz tego konia w card_data.json, przyjmuję 3★ i talent 1.")
    return hit[0], own.get(hit[0], (3, 1))


def friends():
    """{karta: ilu obserwowanych graczy wystawia ją na maksymalnym limit break}."""
    n = {}
    for u in (downloads("friend_data.json") or {}).get("user_info_summary_list", []):
        c = u.get("user_support_card") or {}
        if c.get("limit_break_count") == 4 and u.get("friend_state"):
            n[c["support_card_id"]] = n.get(c["support_card_id"], 0) + 1
    return n


def pick_tracks(a, dist):
    import race as Q
    if a.tor:
        return [Q.find_track(a.tor)[0]]
    surf = "Dirt" if a.nawierzchnia == "dirt" else "Turf"
    T = sorted((t for t in Q.tracks() if t["surface"] == surf and str(t["id"]) in Q.courses() and Q.courses()[str(t["id"])]["distanceType"] == dist),
               key=lambda t: (Q.courses()[str(t["id"])]["distance"], t["id"]))
    if not T:
        raise SystemExit("Brak torów dla tego dystansu i nawierzchni.")
    return [T[int(len(T) * q)] for q in (.17, .5, .83)] if len(T) > 3 else T


def cmd_talia(a, dists):
    from pvp import main_style
    import race as Q
    for f in ("support_card_data.json", "card_data.json"):
        if downloads(f) is None:
            raise SystemExit(f"Brak {f} obok folderu career_data – zapisz karty w umadump.")
    card, (rar, tal) = find_horse(a.kariera)
    goal = ev.goal_of(a)
    base = apt_of(trainee(card, rar, tal))
    raw = {f"10{k}": db()["cards"][card]["apt"]["running_style_" + v] for k, v in STY.items()}
    style = main_style(raw, a.styl)
    dist, tracks, ground = None, None, "dirt" if a.nawierzchnia == "dirt" else "turf"
    if goal or a.dystans or a.tor:
        dist = dists.get((a.dystans or "").lower()) or max((1, 2, 3, 4), key=lambda k: base[f"20{k}"])
        tracks = pick_tracks(a, dist)
        C = Q.Course(tracks[0])
        dist, ground = C.dt, "turf" if C.surface == 1 else "dirt"
    ci = trainee(card, rar, tal, style, dist, ground)
    D, K = db()["supports"], db()["skills"]
    gro = ", ".join(f"{n} +{x}%" for n, x in zip(("Speed", "Stamina", "Power", "Guts", "Wit"), db()["cards"][card]["growth"]) if x)
    print(f"{db()['cards'][card]['name']} ({rar}★, talent {tal}), {Q.STYLE[style]}" + (f", {next(k for k, v in dists.items() if v == dist)} {ground}" if dist else "")
          + "   " + ev.goal_text(goal))
    print(f"Bonus konia do treningów (uwzględniony): {gro or 'brak'}")
    if goal and not (a.styl and (a.dystans or a.tor)):
        print("Styl i dystans wzięte z najlepszych aptitude konia; możesz podać --styl i --dystans albo --tor.")
    s = Search(ci, goal, tracks, ground=a.pogoda, sr=a.sr or not goal)
    if s.god is None:
        raise SystemExit("Nie masz karty Progenitors and Guides – ta komenda zakłada ją w talii.")
    order, fin, subs, t = s.go()
    fr, f0 = friends(), fin[order[0]]
    dg, unit, tie = (2, "długości", .15) if goal else (0, "oceny", 60)
    nm = lambda c: D[c[0]]["name"].split("] ", 1)[-1]
    tag = lambda c: f"{TYP[D[c[0]]['cmd']]} {'SSR' if D[c[0]]['rarity'] == 3 else 'SR'} " + ("MLB" if c[1] or s.lb.get(c[0]) == 4 else f"LB{s.lb.get(c[0])}")
    bfr = lambda c: f"znajomi: {fr[c[0]]}" if fr.get(c[0]) else "nie widać u znajomych"
    i = f0[2]
    print(f"\nNAJLEPSZA TALIA ({t:.0f} s)")
    for c in sorted(order[0], key=lambda c: (c[1], c != s.god, D[c[0]]["cmd"])):
        g = [f"{K[k]['name']} ({i['kit'].get(k, 0) * 100:.0f}%)" for k in event_skills().get(c[0], []) if K[k]["rarity"] == 2]
        print(f"  {'POŻYCZ ' if c[1] else '       '}{nm(c):26}{tag(c):18}" + (f"złoty: {', '.join(g)}" if g else "") + (f"   [{bfr(c)}]" if c[1] else ""))
    S = i["S"]
    print(f"\nPrognoza na koniec kariery: " + "  ".join(f"{n} {x:.0f}" for n, x in zip(("Speed", "Stamina", "Power", "Guts", "Wit"), S)) + f"  SP {i['sp']:.0f}")
    if goal:
        print(f"Szansa na cel (z tolerancją {sim.STA_TOL}): " + ", ".join(f"{w} {goal[k]}: {i['ok'][k] * 100:.0f}%" for k, w in GN if goal[k]) + f"; wszystkie naraz: {i['ok']['all'] * 100:.0f}%")
        print(f"Średnio {i['race']:.1f} wyścigu opcjonalnego na karierę (dają SP kosztem treningu)")
    if i["dead"] > .1:
        print(f"Uwaga: w {i['dead'] * 100:.0f}% symulacji koń nie spełnił celu kariery (model bywa zbyt surowy, np. na dirt).")
    print("Skille, które najczęściej warto kupić: " + ", ".join(f"{K[k]['name']} {p * 100:.0f}%" for k, p in sorted(i["kit"].items(), key=lambda x: -x[1])[:14]))
    print(f"\n   {'':3}{'różnica':>8}{'±':>6}{'Speed':>7}{'Sta':>6}{'Pow':>6}{'Guts':>6}{'Wit':>6}{'SP':>6}{'skille':>8}" + (f"{'cele':>6}" if goal else "") + f"  talia (* = pożyczona)")
    for n, d in enumerate(order[:6]):
        v, se, i = fin[d]
        print(f"   {n + 1}. {v - f0[0]:8.{dg}f}{se:6.{dg}f}" + f"{i['S'][0]:7.0f}" + "".join(f"{x:6.0f}" for x in i["S"][1:]) + f"{i['sp']:6.0f}{i['sk'] - f0[2]['sk']:+8.{dg}f}" + (f"{i['ok']['all'] * 100:5.0f}%" if goal else "") + "  "
              + ", ".join(nm(c) + ("*" if c[1] else "") for c in sorted(d, key=lambda c: (c[1], nm(c))) if c != s.god))
    print(f"   Różnice w {'długościach na mecie' if goal else 'punktach oceny'}; poniżej ok. {tie} traktuj jak remis. „skille” = ile z różnicy dają skille.")
    if goal:
        print(f"   „cele” = szansa, że wszystkie cele wyjdą naraz (z tolerancją {sim.STA_TOL}).")
        print(f"\nIle kart Wit (najlepsza znaleziona talia dla każdej liczby):\n   {'karty':>5}{'różnica':>9}{'Wit':>6}{'cel Wit':>9}{'SP':>6}{'cel SP':>8}{'Stamina':>9}{'wszystko':>10}  talia")
        for k, d, v, i in s.wits:
            print(f"   {k:5}{v:9.2f}{i['S'][4]:6.0f}{i['ok']['wit'] * 100:8.0f}%{i['sp']:6.0f}{i['ok']['sp'] * 100:7.0f}%{i['ok']['sta'] * 100:8.0f}%{i['ok']['all'] * 100:9.0f}%  "
                  + ", ".join(nm(c) + ("*" if c[1] else "") for c in sorted(d, key=lambda c: (c[1], nm(c))) if c != s.god))
    print("\nInna karta do pożyczenia (reszta talii bez zmian; plik znajomych pokazuje tylko część listy):")
    for x, c, v in [z for z in subs if z[0][1]]:
        print(f"   {v:+8.{dg}f}  {nm(c)} ({TYP[D[c[0]]['cmd']]})   [{bfr(c)}]")
    print("\nZamienniki Twoich kart:")
    for x, c, v in [z for z in subs if not z[0][1]]:
        print(f"   {v:+8.{dg}f}  {nm(x)} → {nm(c)} ({tag(c)})")
    print("\nZałożenia i czego model nie widzi: knowledge/talia.md")


def check(car):
    """selftest: czy koń i talia budowane bez zapisu zgadzają się ze startem prawdziwej kariery."""
    ci = load._ci(car.snaps[0][2])
    cards = [(c["support_card_id"], card_level(c["support_card_id"], c["exp"])) for c in sorted(ci["support_card_array"], key=lambda c: c["position"])]
    tr = trainee(ci["card_id"], ci["rarity"], ci["talent_level"], ci["race_running_style"])
    S, bond = initial(Deck(cards, [0] * 5), cards, db()["cards"][ci["card_id"]]["base"][str(ci["rarity"])], 0)
    bd = {e["training_partner_id"]: e["evaluation"] for e in ci["evaluation_info_array"]}
    real = np.array([load._stats(ci)[k] for k in STATS])
    return tr["route_race_id_array"] == ci["route_race_id_array"], [bd.get(k + 1) for k in range(len(cards))] == bond.astype(int).tolist(), real - S
