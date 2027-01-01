"""Wartość oczekiwana każdej możliwej decyzji w turze (Monte Carlo na wspólnych losach).

Dla każdej opcji: wykonaj ją teraz, a potem rozegraj resztę kariery K razy rozsądną strategią na losowych przyszłościach.
Wynik = średnia ocena końcowa. Wszystkie opcje dostają te same losy, więc różnice są dużo dokładniejsze niż same średnie.
"""
import collections, functools, hashlib, json, os, re
import numpy as np
import load, sim
import events as EV
import raceodds as RO
from load import ROOT, STATS, db, frag, _ci
from cards import deck_of, FAC
from rating import score_weights, unique_level

COL = {"R": 0, "B": 1, "Y": 2}
TI = {k: i for i, k in enumerate(STATS + ("sp",))}
OUTN = ["Darley", "Godolphin", "Byerley", "finałowe"]


# ---------------------------------------------------------------- szanse: wcześniejsze dane + zapisane kariery
def observe(car):
    """Zlicza w karierze zdarzenia o nieznanej szansie: {nazwa: [sukcesy, porażki]}."""
    c = collections.defaultdict(lambda: [0, 0])
    plen = collections.Counter()
    g = next((p for p, i in car.deck.items() if db()["supports"].get(i, {}).get("chara") == 9040), None)
    for t, T in car.turns.items():
        if T.dec is None or t < 3:
            continue
        n = len(T.board["frags"])
        for o in T.options:
            if n < 7 and not T.used and o.frags and not T.forced:
                if o.kind in ("rest", "outing", "race"):
                    c["double_idle"][len(o.frags) < 2] += 1
                elif o.name == "wit" and any(car.deck.get(p) and db()["supports"][car.deck[p]]["cmd"] == 106 and T.bond.get(p, 0) >= 80 for p in o.partners):
                    c["double_wit"][len(o.frags) < 2] += 1
        if g is None:
            continue
        st = gstate(T.dec, g)
        nx = car.turns.get(t + 1)
        if not T.forced:
            c["absent_pp" if st["passion"] else "absent"][any(g in (o.partners or []) for o in T.options if o.kind == "train")] += 1
        if T.kind == "train" and T.chosen and g in T.chosen.partners and st["met"] and not st["passion"] and T.used != "B":
            hit = any("Change of Pace with the Goddesses" in e["title"] for e in T.ev)
            c["goddess_event"][not hit] += 1
            c["_god_w"][0] += 1 + sim.BLUE[T.levels["B"]] / 100         # niebieska podnosi szansę, więc taka próba liczy się mocniej
        if nx is not None and nx.dec is not None and t + 1 not in sim.SUMMER and not nx.forced:
            s2 = gstate(nx.dec, g)
            if s2["met"] and not st["unlocked"]:
                b = nx.bond.get(g, 0)
                c["unlock_60" if b >= 60 else "unlock_40" if b >= 40 else "unlock_0"][not s2["unlocked"]] += 1
    if g is not None:
        run = None
        for t, T in car.turns.items():
            tx = "\n".join(x["text"] for e in T.ev for x in e["effects"])
            if "Pure Passion" in tx and "lost" in tx and run:
                plen[min(6, max(3, t - run))] += 1
                run = None
            if "Acquired Pure Passion" in tx:
                run = t
    return c, plen


def gstate(d, g):
    ci = _ci(d)
    e = next((x for x in ci["evaluation_info_array"] if x["training_partner_id"] == g), {})
    o = {x["chara_id"]: x["story_step"] for x in e.get("group_outing_info_array", [])}
    init = 20
    return {"passion": 102 in ci["chara_effect_id_array"], "unlocked": bool(e.get("is_outing")), "outs": [o.get(k, 0) > 0 for k in (9040, 9041, 9042)],
            "fin": e.get("story_step", 0), "bond": e.get("evaluation", 0), "met": e.get("evaluation", 0) > init}


@functools.lru_cache(64)
def _observed(p, stamp):
    """Zliczenia z jednej kariery; `stamp` = czas zmiany pliku, żeby kariera w toku liczyła się od nowa."""
    return observe(load.Career(p))


def _stamp(p):
    return max((q.stat().st_mtime_ns for q in (p, p / "turns", p / "events.json") if q.exists()), default=0)


@functools.lru_cache(None)
def odds():
    o = json.loads((ROOT / "data" / "odds.json").read_text(encoding="utf-8"))
    tot, pl = collections.defaultdict(lambda: [0, 0]), collections.Counter()
    for p in load.list_careers():
        try:
            c, l = _observed(p, _stamp(p))
        except Exception:
            continue
        for k, (a, b) in c.items():
            tot[k][0] += a
            tot[k][1] += b
        pl += l
    out = {}
    for k, v in o.items():
        if isinstance(v, dict) and "a" in v:
            x = tot[k]
            n = tot["_god_w"][0] if k == "goddess_event" else sum(x)    # baza bez bonusu niebieskiej (dolicza go sim.event_p)
            out[k] = (v["a"] + x[0]) / (v["a"] + v["b"] + n)
        else:
            out[k] = v
    w = np.array([o["passion_len"][str(k)] + pl[k] for k in (3, 4, 5, 6)], float)
    out["_plen"] = np.cumsum(w / w.sum())
    out["_plen_w"], out["_obs"] = w / w.sum(), {k: tuple(v) for k, v in tot.items()}
    return out


# ---------------------------------------------------------------- kariera -> środowisko i stan
def calendar(ci):
    """Cele kariery znane z góry: {tura: grade}."""
    out = {}
    for i in ci["route_race_id_array"]:
        r = db()["routes"].get(str(i))
        if not r or not r[0]:
            continue
        t, ty, cond = r[:3]
        if t == 78:
            out[78] = 100
        elif ty == 0 and cond:
            out[t] = db()["programs"].get(cond, {}).get("grade", 100)
    out.setdefault(12, 900)
    out[78] = 100
    return out


def goal_of(a):
    """Cele trybu PvP z argumentów komendy albo None (zwykły tryb: sama ocena)."""
    return {"sta": a.pvp, "pow": a.power, "wit": a.wit, "sp": a.sp, "k": a.waga_sp} if getattr(a, "pvp", None) else None


def goal_text(g):
    """Opis trybu do nagłówków."""
    return f"[PVP: Stamina {g['sta']}, Power {g['pow']}, Wit {g['wit']}, SP {g['sp']}]" if g else "[tryb: ocena]"


AKI = 102                                                    # Director Akikawa jako „partner” treningu


def set_ult(env, ci):
    """Ile punktów daje level ulta i jakie są progi fanów. W trybie PvP level jest wart 0, ale Fan Fest i tak daje mood."""
    lv, v = unique_level(ci)
    env.wf = {t: int(f * (1 + env.d.fan_bonus / 100)) for t, f in RO.WBC_FANS.items()}
    dirt = ci["proper_ground_dirt"] > ci["proper_ground_turf"]
    env.ult = {"v": 0 if env.goal else v, "base": 0 if env.goal else lv * v, "fans": sim.ULT_FANS_DIRT if dirt else sim.ULT_FANS} if lv else None


def set_events(env, car):
    """Sparki rodziców tej kariery i wybory noworoczne tego konia (jeśli są w katalogu)."""
    env.insp = EV.inspiration(EV.sparks(car))
    env.ny = dict(sim.NY)
    for t, k in ((25, 101), (40, 104), (49, 102)):
        x = EV.catalog()["kon"].get(f"50{car.card // 100}{k}")
        if x and all(len(os) == 1 for os in x["opcje"]):
            env.ny[t] = np.array([EV._mean(os, [1.0]) * (np.arange(12) != 10) for os in x["opcje"]])


def make_env(car, d=None, policy=None, off=(), goal=None):
    ci = _ci(d or car.snaps[-1][2])
    cfg = json.loads((ROOT / "data" / "config.json").read_text(encoding="utf-8"))
    sp = cfg.get("sp_rate", 1.72) * (goal["k"] if goal else 1)
    caps = [ci["max_" + k] for k in ("speed", "stamina", "power", "guts", "wiz")]
    e = sim.Env(deck_of(car, d), calendar(ci), caps, odds(), sp, cfg["hint_level_sp"] * sp, policy, off, known=True)
    e.goal = goal
    set_ult(e, ci)
    set_events(e, car)
    d = d or car.snaps[-1][2]
    st = load._stats(ci)
    av = {x["program_id"] for x in d["single_mode_load_common"].get("race_condition_array") or []}
    last = car.snaps[-1][2]["single_mode_load_common"].get("race_history") or []
    RO.attach(e, ci, ci["turn"], [st[k] for k in STATS], av, {x["turn"]: x["program_id"] for x in last})      # wyścig wybrany przez gracza zawsze jest w rankingu
    return e


def history(car, t, now=None):
    """To, czego nie ma w pojedynczym zapisie: punkty placówek, wiek Pure Passion, wyścigi pod rząd."""
    pts, start, races, hv, spent = np.zeros(5), None, 0, 0, 0
    for n, T in sorted(car.turns.items()):
        if n >= t:
            break
        if T.dec is None:
            continue
        if T.kind == "train" and T.chosen:
            pts[TI[T.chosen.name]] += 5
        for f in T.got:
            k = TI[frag(f)[1]]
            if k < 5:
                pts[k] += 3
        if n in sim.YEAR_END:
            pts += 20
        races = races + 1 if T.kind == "race" else 0
    for e in car.events:
        n = e.get("command_turn") or e.get("event_turn") or e["turn"]
        if n > t or n == t and e.get("command_turn"):
            break
        tx = "\n".join(x["text"] for x in e["effects"])
        hv += sum(int(x) for x in re.findall(r"Gained (\d+) hint level", tx)) if e["title"] != "Spark of Inspiration" else 0
        if "Acquired Pure Passion" in tx:
            start = n
        elif "Pure Passion" in tx and "lost" in tx:
            start = None
    prev = None
    for n, _, d in car.snaps:                               # SP wydane na skille w trakcie kariery
        if n > t:
            break
        ci = _ci(d)
        if prev is not None:                                # SP maleje tylko przez zakup, także gdy skill jest ulepszany i lista się nie wydłuża
            spent += max(0, prev - ci["skill_point"])
        prev = ci["skill_point"]
        if d is now:                                        # późniejsze zakupy z tej samej tury (np. po karierze) są jeszcze w SP
            break
    return pts, start, races, hv, spent


def state_of(car, T, env, pre=True):
    """Stan [1] z zapisu tury, z prawdziwymi ofertami. pre=True: przed użyciem bogini, jeśli była użyta w tej turze."""
    d = T.pre if pre and T.pre is not None else T.dec
    ci, dk = _ci(d), env.d
    s = sim.init(env, 1)
    st = load._stats(ci)
    s["S"][0] = [st[k] for k in STATS]
    s["sp"][0] = st["sp"]
    s["E"][0], s["mE"][0], s["mood"][0] = ci["vital"], ci["max_vital"], ci["motivation"]
    bd = {e["training_partner_id"]: e["evaluation"] for e in ci["evaluation_info_array"]}
    s["bond"][0] = [bd.get(i + 1, 0) for i in range(dk.n)]
    s["ak"][0] = bd.get(AKI, 0)
    pts, start, races, s["hv"][0], spent = history(car, T.n, d)
    s["sp"][0] += spent
    opts = T.pre_options if d is T.pre else T.options
    if T.n not in sim.SUMMER:
        for o in opts:                                     # poziom z gry jest pewny; punkty tylko w jego granicach
            if o.kind == "train":
                f = TI[o.name]
                lo = (o.level - 1) * 30
                pts[f] = np.clip(pts[f], lo, lo + 29 if o.level < 5 else 1e9)
    s["pts"][0] = pts
    s["races"][0] = races
    s["ceu"][0] = env.ce.used(car, env.d, T.n)
    s["fans"][0] = ci["fans"]
    s["charm"][0] = 8 in ci["chara_effect_id_array"]
    s["pp"][0] = next((v for i, v in ((6, -1), (11, 2), (10, 1)) if i in ci["chara_effect_id_array"]), 0)
    B, lv = car._board(d), car._levels(d)
    act = car._active(d)
    s["glv"][0] = [lv[k] for k in "RBY"]
    for k, i in enumerate(B["frags"][:8]):
        s["col"][0, k], s["typ"][0, k] = COL[frag(i)[0]], TI[frag(i)[1]]
        s["F"][0, TI[frag(i)[1]]] += 1
    s["n"][0] = len(B["frags"])
    for k, (i, sz) in B["crystals"].items():
        s["F"][0, TI[frag(i)[1]]] += sz
        if k <= 12:
            s["c1c"][0, k - 9], s["c1t"][0, k - 9] = COL[frag(i)[0]], TI[frag(i)[1]]
    if B["wisdom"] and not act:
        s["wis"][0] = COL[B["wisdom"]]
    elif s["n"][0] == 8 and not act:
        s["wis"][0] = sim.decide(s["col"], np.array([.3]))[0]
    if env.g is not None:
        g = gstate(d, env.g + 1)
        s["unl"][0], s["met"][0] = g["unlocked"], g["met"]
        s["outs"][0], s["fin"][0] = g["outs"], g["fin"]
        s["pas"][0] = 1 if g["passion"] else 0
        s["_age"] = max(0, T.n - start) if g["passion"] and start is not None else 0
    # oferty
    avail = {}
    for o in opts:
        i = TI[o.name] if o.kind == "train" else {"rest": sim.REST, "outing": sim.OUT, "race": sim.RACE}[o.kind]
        if o.enabled:
            avail[i] = o
        if o.kind == "train":
            if AKI in o.partners:
                s["apos"][0] = i
            for p in o.partners:
                if p <= dk.n:
                    s["pos"][0, p - 1] = i
            for p in o.hints or []:
                if p <= dk.n:
                    s["hintc"][0, p - 1] = True
        if o.frags:
            s["oc"][0, i], s["ot"][0, i] = COL[frag(o.frags[0])[0]], TI[frag(o.frags[0])[1]]
            s["ok"][0, i] = len(o.frags)
        else:
            s["ok"][0, i] = 0
    for a in (s["oc"], s["ot"], s["ok"]):
        a[0, sim.GOUT] = a[0, sim.OUT]
    s["ok"][0, sim.INF] = 0
    x = load.infirmary(d)
    if x is not None:
        avail[sim.INF] = True
        if x:
            s["oc"][0, sim.INF], s["ot"][0, sim.INF], s["ok"][0, sim.INF] = COL[frag(x[0])[0]], TI[frag(x[0])[1]], len(x)
    s["known"] = True
    return s, avail


def expand(s, idx):
    age = s.pop("_age", 0)
    m = sim.take(s, np.zeros(len(idx), int))
    m["_age"] = age
    return m


def passion_left(env, m, age, seed, idx, K):
    """Ile tur Pure Passion zostało, skoro trwa już `age` tur."""
    w = env.o["_plen_w"] * (np.array([3, 4, 5, 6]) > age)
    if w.sum() == 0:
        w = np.array([0, 0, 0, 1.0])
    u = np.random.default_rng([seed, 999]).random(K)[idx]
    d = 3 + (u[:, None] > np.cumsum(w / w.sum())[None]).sum(1)
    m["pas"] = np.where(m["pas"] > 0, np.maximum(1, np.minimum(6, d) - age), 0)


def options(env, s, avail, t):
    """Wszystkie decyzje do sprawdzenia: (akcja, użyć bogini?, wyjście, etykieta)."""
    out = []
    pend = s["wis"][0] >= 0
    for i in sorted(avail):
        for use in ((True, False) if pend else (False,)):
            if i == sim.OUT and env.g is not None and s["unl"][0] and not (s["outs"][0].all() and s["fin"][0] >= 2):
                for k in range(3):
                    if not s["outs"][0, k]:
                        out.append((sim.GOUT, use, k))
                if s["outs"][0].all():
                    out.append((sim.GOUT, use, 3))
            if i == sim.RACE and t not in env.mand:
                out += [(i, use, r.pid) for r in env.races.get(t, []) if s["fans"][0] >= r.need]
                continue
            out.append((i, use, None))
    if t in env.mand:
        out = [o for o in out if o[0] == sim.RACE] or [(sim.RACE, u, None) for u in ((True, False) if pend else (False,))]
    return out


CHUNK = 200                     # przyszłości na paczkę (małe paczki mieszczą się w pamięci podręcznej procesora)


def _block(env, s1, t, seed, K, opts, evcol):
    """Jedna paczka: te same K losów dla każdej opcji. Zwraca {nazwa: [opcja, K]}."""
    O = len(opts)
    idx = np.tile(np.arange(K), O)
    m = sim.take({k: v for k, v in s1.items() if k != "_age"}, np.zeros(O * K, int))
    passion_left(env, m, s1.get("_age", 0), seed, idx, K)
    a = np.repeat([o[0] for o in opts], K)
    use = np.repeat([o[1] for o in opts], K)
    gs = np.repeat([-1 if o[2] is None else o[2] for o in opts], K)
    q = {}

    def first(env, s, t, R):
        act = np.where(use, s["wis"], -1)
        _, P = sim.evaluate(env, s, t, act)
        x0, sp0, hv0 = s["S"].copy(), s["sp"].copy(), s["hv"].copy()
        i, f = np.arange(len(a)), np.minimum(a, 4)
        q["fail"], q["friend"] = np.where(a < 5, P["f"][i, f], 0), (a < 5) & P["fr"][i, f]
        sim.step(env, s, t, a, act, P, R, gsel=gs if (gs >= 0).any() else None, evcol=evcol)
        q["now"] = ((s["S"] - x0) * np.where(x0 >= 1200, 2, 1) * env.w).sum(1) + (s["sp"] - sp0) * env.spr + (s["hv"] - hv0) * env.hint
        q["E"], q["pas"] = s["E"].copy(), s["pas"] > 0
        for c in range(3):
            q[f"wis{c}"] = s["wis"] == c

    q["v"] = sim.rollout(env, m, t, seed, K, idx, first)
    for k in sim.STAT_KEYS:
        q[k] = m[k]
    if env.goal:
        q["f_sta"], q["f_pow"], q["f_wit"], q["f_sp"], q["f_score"] = m["S"][:, 1], m["S"][:, 2], m["S"][:, 4], m["sp"], sim.pure_score(env, m)
        q.update({"ok_" + k: v for k, v in sim.goal_met(env.goal, m["S"], m["sp"]).items()})
    return {k: np.asarray(v, float).reshape(O, K) for k, v in q.items()}


def run(env, s1, avail, t, K=600, seed=1, opts=None, evcol=None, must=None, par=None):
    """Ocena opcji: 200 przyszłości dla każdej, potem do K dla tych, które mogą wygrać (i dla `must` = wybór gracza).
    par = funkcja licząca paczki na wielu procesach (live.Par); wynik jest dokładnie ten sam, tylko szybciej."""
    opts = opts or options(env, s1, avail, t)
    data = [collections.defaultdict(list) for _ in opts]
    live = list(range(len(opts)))
    R, ready = max(1, K // CHUNK), {}
    for r in range(R):
        if r not in ready:                                  # kilka rund naprzód, gdy zostało mało opcji
            rs = range(r, min(R, r + (par.ahead(len(live)) if par else 1)))
            ready = par(env, s1, t, seed, rs, opts, live, evcol) if par else {r: (live, _block(env, s1, t, seed * 1000 + r, CHUNK, [opts[i] for i in live], evcol))}
        ids, q = ready[r]
        for i in live:
            for k, v in q.items():
                data[i][k].append(v[ids.index(i)])
        V = [np.concatenate(d["v"]) for d in data]
        b = max(live, key=lambda i: V[i].mean())
        keep = []
        for i in live:
            d = V[b] - V[i]
            if i == b or opts[i] == must or d.mean() < 40 + 2.5 * d.std() / len(d) ** .5:
                keep.append(i)
        live = keep
        if len(live) == 1:
            break
    out = []
    for i, o in enumerate(opts):
        n = len(V[i])
        d = V[b][:n] - V[i]
        x = {k: float(np.concatenate(v).mean()) for k, v in data[i].items() if k != "v"}
        x.update(opt=o, loss=float(d.mean()), se=float(d.std() / n ** .5), n=n, v=V[i])
        out.append(x)
    top = V[b].mean()
    for x in out:
        x["ev"] = top - x["loss"]
    return out


def set_weights(env, s1, t, K=120, seed=7, rounds=None):
    """Wagi statystyk = nachylenie krzywej oceny w przewidywanym (nie faktycznym) wyniku końcowym. rounds=1 wystarcza, gdy env ma już wagi z podobnej talii."""
    for _ in range(rounds or (4 if env.goal else 2)):
        idx = np.arange(K)
        m = sim.take({k: v for k, v in s1.items() if k != "_age"}, np.zeros(K, int))
        passion_left(env, m, s1.get("_age", 0), seed, idx, K)
        P = lambda env, s, t, R: sim.step(env, s, t, *sim.choose(env, s, t)[:3], R)
        X = np.repeat(np.append(m["S"].mean(0), m["sp"].mean())[None], 80, 0)
        def trace(u, s):
            X[u + 1:] = np.append(s["S"].mean(0), s["sp"].mean())      # X[u] = średnie statystyki i SP na początku tury u
        sim.rollout(env, m, t, seed, K, idx, P, trace=trace if env.goal else None)
        f = dict(zip(STATS, m["S"].mean(0)))
        w = score_weights(f)
        env.w = np.array([w[k] for k in STATS])
        if env.goal:                                        # tryb PvP: wagi zależą od prognozy względem celów
            env.w0, env.traj = env.w, X
            x = sim.goal_weights(env, m, 79).mean(0)
            env.w, env.spr = env.w0 + x[:5], env.sp_rate + x[5]
    return f


def event_colors(env, s, av, n, K=1200, par=None):
    """Który kolor wziąć, jeśli po treningu z kartą bogini wypadnie jej event: (placówka, [średnia dla koloru], ± względem najlepszego) albo None."""
    f = int(s["pos"][0, env.g]) if env.g is not None else 5
    if f > 4 or f not in av or s["wis"][0] >= 0 or not s["met"][0] or s["n"][0] + s["ok"][0, f] > 7:
        return None
    V = [run(env, s, av, n, K, 1, [(f, False, None)], evcol=c, par=par)[0]["v"] for c in range(3)]
    b = max(range(3), key=lambda c: V[c].mean())
    return f, [float(v.mean()) for v in V], [float((V[b] - v).std() / len(v) ** .5) for v in V]


# ---------------------------------------------------------------- wybory w eventach
def event_state(car, d, env):
    """(tura, od której gra się dalej; stan) z zapisu, w którym gra czeka na wybór w evencie. Event na końcu tury: dalej jest już następna tura."""
    ci = _ci(d)
    end = ci["playing_state"] != 1
    T = load.Turn()
    T.n, T.pre, T.dec = ci["turn"] + end, d, d
    T.options = T.pre_options = car._options(d)
    s, _ = state_of(car, T, env)
    if end:
        s["known"] = False
        if car._active(d):                                  # bogini użyta w tej turze: plansza znika
            s["n"][:], s["F"][:], s["col"][:] = 0, 0, -1
    return T.n, s, end


def event_block(x):
    """Jedna paczka losów: wynik końcowy dla każdego możliwego wyniku eventu, [wyniki, K]."""
    env, s1, t, seed, K, outs, card, end, raf = x
    O, idx = len(outs), np.arange(K)
    m = sim.take({k: v for k, v in s1.items() if k != "_age"}, np.zeros(O * K, int))
    ix = np.tile(idx, O)
    passion_left(env, m, s1.get("_age", 0), seed, ix, K)
    R = sim.draws(env, seed, 900 + t, K, idx)
    parts = [sim.take(m, np.arange(i * K, (i + 1) * K)) for i in range(O)]
    for s, o in zip(parts, outs):
        p0 = s["pas"] > 0
        sim.outcome(env, s, t, o, R, card)
        if raf:
            sim.raffle(env, s, R["ev"][:, 12])
        if end:
            s["pas"] = np.where(p0, s["pas"], np.maximum(0, s["pas"] - 1))      # nowa Pure Passion liczy też turę, która się właśnie kończy
    m = {k: v if k == "known" else np.concatenate([s[k] for s in parts]) for k, v in m.items()}
    return sim.rollout(env, m, t, seed, K, ix).reshape(O, K)


def event_ev(car, d, u, goal=None, K=2000, seed=5, pmap=map):
    """Ranking wyborów w evencie u (z `unchecked_event_array` zapisu d). Zwraca None, gdy nagród jeszcze nie znamy."""
    t0 = _ci(d)["turn"]
    e, opts = EV.rewards(car, u["story_id"], t0)
    if not opts:
        return None
    env = make_env(car, d, goal=goal)
    t, s, end = event_state(car, d, env)
    if t > 78:
        return None
    set_weights(env, s, t)
    ps = EV.probs(opts)
    if end and car._active(d):                              # bogini użyta w tej turze: plansza znika razem z tokenem z eventu
        opts = [[dict(o, tok=0) for o in os] for os in opts]
    outs = [o for os in opts for o in os]
    raf = end and t0 == 49 and not any(x["title"].startswith("Raffle Time") for x in car.events)
    card = u["event_contents_info"]["support_card_id"]
    V = np.concatenate(list(pmap(event_block, [(env, s, t, seed * 1000 + r, 200, outs, card, end, raf) for r in range(max(1, K // 200))])), 1)
    W, i = [], 0
    for p in ps:
        W.append(np.tensordot(p, V[i:i + len(p)], 1))
        i += len(p)
    b = max(range(len(W)), key=lambda k: W[k].mean())
    n, res, i = V.shape[1], [], 0
    for k, (os, p) in enumerate(zip(opts, ps)):
        dv, m = W[b] - W[k], V[i:i + len(p)].mean(1)
        i += len(p)
        need = None
        if len(p) == 2:                                     # od jakiej szansy lepszego wyniku ten wybór wygrywa z najlepszym innym
            x, (lo, hi) = max(W[q].mean() for q in range(len(W)) if q != k), sorted(m)
            need = (x - lo) / (hi - lo) if hi - lo > 1 else None
        res.append({"nr": k + 1, "loss": float(dv.mean()), "se": float(dv.std() / n ** .5), "out": [{"p": float(q), "v": float(v - W[b].mean()), "text": EV.text(o)} for q, v, o in zip(p, m, os)], "need": need})
    pk = EV.picked(opts, e) if e else None
    return {"n": t0, "sid": u["story_id"], "title": EV._key(e["title"]) if e else EV.catalog()["kon"].get(str(u["story_id"]), {}).get("tytul", "event"),
            "res": res, "picked": pk[0] + 1 if pk else None, "en": float(s["E"][0]), "mood": int(s["mood"][0])}


def event_snaps(car, n):
    """Zapisy tury n, w których gra czekała na wybór: [(zapis, event)] po jednym na event."""
    out, seen = [], set()
    for t, _, d in car.snaps:
        u = EV.pending(d) if t == n else None
        if u and (u["story_id"], _ci(d)["playing_state"]) not in seen:
            seen.add((u["story_id"], _ci(d)["playing_state"]))
            out.append((d, u))
    sids = {u["story_id"] for _, u in out}
    for e in car.events:                                    # wybory, których gra nie oznaczyła w zapisie tury
        for o in e.get("choice_observations") or []:
            if EV.many(o) and e.get("effects") and o["event"]["story_id"] not in sids:
                d, _ = EV.snap_before(car, e, o)
                if d and _ci(d)["turn"] == n:
                    out.append((d, o["event"]))
    return out


# ---------------------------------------------------------------- ocena tur kariery (równolegle)
_W = {}


def nproc(most=14):
    """Ile procesów naraz: zostawia 2 rdzenie wolne; limit można obniżyć zmienną EV_WORKERS."""
    n = int(os.environ.get("EV_WORKERS") or (os.cpu_count() or 2) - 2)
    return max(1, min(most, n))


def _setup(path, policy):
    _W["car"], _W["policy"] = load.Career(path), policy


def turn_ev(car, n, K=600, seed=1, off=(), policy=None, evc=True, goal=None):
    """Pełny ranking opcji tury n. Wagi statystyk pochodzą z przewidywanego końca, liczonego od stanu tej tury."""
    T = car.turns[n]
    env = make_env(car, T.pre, policy, off, goal)
    s, av = state_of(car, T, env)
    fin = set_weights(env, s, n)
    ch = chosen_option(car, T, s, env)
    res = run(env, s, av, n, K, seed, must=ch)
    out = {"n": n, "res": [{k: v for k, v in r.items() if k != "v"} for r in res], "chosen": None, "fin": fin, "pend": int(s["wis"][0]), "col": None}
    if ch is not None:
        k = next((i for i, r in enumerate(res) if r["opt"] == ch), None)
        if k is not None:
            out.update(chosen=k, loss=res[k]["loss"], loss_se=res[k]["se"])
    # kolor z eventu bogini: tylko gdy karta stoi na najlepszej / wybranej opcji i jest miejsce na planszy
    if evc and env.g is not None and s["wis"][0] < 0 and s["met"][0]:
        f = int(s["pos"][0, env.g])
        top = max(res, key=lambda r: r["ev"])["opt"][0]
        if f in (top, ch and ch[0]):
            out["col"] = event_colors(env, s, av, n)
    # czy inna bogini byłaby tu lepsza: ta sama tura, podstawiony inny kolor mądrości
    if s["wis"][0] >= 0 and n not in env.mand:
        x = []
        for c in range(3):
            s["wis"][0] = c
            r = run(env, s, av, n, CHUNK * 2, seed)
            x.append(max(r, key=lambda q: q["ev"]))
        s["wis"][0] = out["pend"]
        out["alt"] = [(q["ev"], q["opt"]) for q in x]
    return out


def chosen_option(car, T, s, env):
    if not T.kind:
        return None
    use = T.used is not None and T.pre is not T.dec or (T.used is not None and s["wis"][0] >= 0)
    if T.kind == "train":
        return (TI[T.chosen.name], use, None) if T.chosen else None
    if T.kind == "rest":
        return (sim.REST, use, None)
    if T.kind == "infirmary":
        return (sim.INF, use, None)
    if T.kind == "race":
        h = car.snaps[-1][2]["single_mode_load_common"].get("race_history") or []
        return (sim.RACE, use, None if T.n in env.mand else next((x["program_id"] for x in h if x["turn"] == T.n), None))
    tx = " ".join(e["title"] for e in T.ev)
    for k, w in enumerate(("Darley Arabian", "Godolphin Barb", "Byerley Turk")):
        if "recreation with " + w in tx:
            return (sim.GOUT, use, 3 if s["outs"][0].all() else k)
    return (sim.OUT, use, None)


def _job(a):
    n, K, seed = a
    return turn_ev(_W["car"], n, K, seed, policy=_W["policy"])


def career_ev(path, K=600, seed=1, turns=None, policy=None, workers=None):
    """Wszystkie tury z wyborem; tury najcięższe (wczesne) idą pierwsze, żeby równo obciążyć rdzenie."""
    from multiprocessing import Pool
    car = load.Career(path)
    todo = turns or [n for n, T in car.turns.items() if T.dec is not None and T.kind]
    env = make_env(car)
    todo = [n for n in todo if n not in env.mand or (car.turns[n].pre is not None and car._board(car.turns[n].pre)["wisdom"])]
    with Pool(workers or nproc(), _setup, (path, policy)) as p:
        r = list(p.imap_unordered(_job, [(n, K, seed) for n in sorted(todo)], chunksize=1))
    return {x["n"]: x for x in sorted(r, key=lambda x: x["n"])}


def _plain(x):
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x.item() if isinstance(x, np.generic) else x


def cached(path, K=600, seed=1):
    """career_ev z pamięcią na dysku: liczy od nowa tylko po zmianie kariery, kodu, szans albo strategii."""
    h = hashlib.sha1(f"{K}:{seed}:{path}".encode())
    for f in ("tools/ev.py", "tools/sim.py", "tools/cards.py", "tools/load.py", "tools/raceodds.py", "tools/events.py", "data/event_catalog.json", "data/race_model.json", "data/rivals.json", "data/policy.json", "data/odds.json", "data/config.json", "data/secret_events.json"):
        q = ROOT / f
        h.update(q.read_bytes() if q.exists() else b"")
    for p in load.list_careers():                           # szanse są dokładane ze wszystkich karier
        h.update(p.name.encode())
    name = path.name.replace(".jsonl.gz", "")
    f = ROOT / "reports" / "cache" / f"{name}_{h.hexdigest()[:10]}.json"
    if not f.exists():
        r = career_ev(path, K, seed)
        f.parent.mkdir(parents=True, exist_ok=True)
        for old in f.parent.glob(f"{name}_*.json"):
            old.unlink()
        f.write_text(json.dumps(_plain(r)), encoding="utf-8")
    d = json.loads(f.read_text(encoding="utf-8"))
    for x in d.values():
        for r in x["res"]:
            r["opt"] = tuple(r["opt"])
    return {int(k): v for k, v in d.items()}


# ---------------------------------------------------------------- kiedy zrobić wyścig po fanów
def race_plan(env, s1, t, first, K=1000, seed=21):
    """Plany „wyścig w turze u, wcześniej trening” na tych samych losach. first = najlepsza opcja bez wyścigu w tej turze.
    Zwraca [{u, race, ev, se, dead, ok}] od najlepszego; ok = szansa, że ten jeden wyścig zamknie najbliższy próg."""
    D, L = RO.deficit(env, s1["fans"], t)
    if D[0] <= 0:
        return []
    J = [(u, r, c) for u in range(t, int(L[0]) + 1) for r, c in zip(env.races.get(u, []), env.proj.get(u, [])) if s1["fans"][0] >= r.need]
    if not J:
        return []
    out = []
    for u, r, c in J:
        env.plan = (u, r.pid)
        x = [_block(env, s1, t, seed * 1000 + b, 500, [(sim.RACE, first[1], r.pid) if u == t else first], None) for b in range(max(1, K // 500))]
        env.plan = None
        c = r.at(s1["S"], s1["mood"]) if u == t else c
        out.append({"u": u, "race": r, "p1": float(c[0, 0]), "ok": float(r.reach(c, D)[0]), "v": np.concatenate([b["v"][0] for b in x]), "dead": float(np.mean([b["k_dead"].mean() for b in x]))})
    b = max(out, key=lambda q: q["v"].mean())
    for q in out:
        d = b["v"] - q["v"]
        q["loss"], q["se"] = float(d.mean()), float(d.std() / len(d) ** .5)
    return sorted(out, key=lambda q: q["loss"])


# ---------------------------------------------------------------- eksperymenty
def variants(env, s1, t, V, K=2000, seed=11):
    """Ten sam stan i te same losy, różne warianty: V = {nazwa: funkcja(env, stan)}. Zwraca {nazwa: [K] wyników}."""
    out = {k: [] for k in V}
    P = lambda env, s, t, R: sim.step(env, s, t, *sim.choose(env, s, t)[:3], R)
    for r in range(max(1, K // 500)):
        for k, f in V.items():
            idx = np.arange(500)
            m = sim.take({a: b for a, b in s1.items() if a != "_age"}, np.zeros(500, int))
            passion_left(env, m, s1.get("_age", 0), seed + r, idx, 500)
            g0, f0 = env.ghost, env.force
            f(env, m)
            out[k].append(sim.rollout(env, m, t, seed + r, 500, idx, P))
            env.ghost, env.force = g0, f0
    return {k: np.concatenate(v) for k, v in out.items()}


def token_variants():
    """Warianty: +1 fragment danego koloru (typ losowy) albo typu (kolor losowy) na planszy."""
    V = {"brak": lambda e, m: None}
    def put(col=None, typ=None):
        def f(e, m):
            M = len(m["E"])
            r = np.random.default_rng(3)
            c = np.full(M, col) if col is not None else r.integers(0, 3, M)
            y = np.full(M, typ) if typ is not None else r.integers(0, 6, M)
            sim.add_token(e, m, np.ones(M, bool), c, y, r.random((M, 3)), r.random(M))
        return f
    for c in range(3):
        V[f"c{c}"] = put(col=c)
    for y in range(6):
        V[f"t{y}"] = put(typ=y)
    return V


# ---------------------------------------------------------------- kontrole (selftest)
def secret_check(car):
    """Prawdziwa nagroda z secret eventu (gdy kariera już ma go za sobą) kontra wyliczona."""
    x = RO.secrets().get(str(car.card // 100))
    T = car.turns.get(x["turn"]) if x else None
    e = next((e for e in car.events if e["title"].startswith(x["event"])), None) if x else None
    if T is None or T.dec is None or e is None:
        return []
    g = load.gains_in("\n".join(q["text"] for q in e["effects"]))
    y = x["niewyleczone" if 6 in _ci(T.dec)["chara_effect_id_array"] else "wyleczone"]
    f = lambda v: int(np.floor(np.floor(v * (1 + deck_of(car, T.dec).race_bonus / 100) + 1e-9) * (1.35 if T.used == "R" else 1) + 1e-9))
    st = max([g[k] for k in STATS] + [0])                   # powyżej 1200 gra pokazuje połowę, więc liczy się największy przyrost
    return [("nagroda z secret eventu", st == f(y["st"]) and g["sp"] == f(y["sp"]), f"gra {st} / {g['sp']} SP, model {f(y['st'])} / {f(y['sp'])} SP")]


def check(car):
    """Porównuje model z grą. Zwraca [(nazwa, czy ok, opis)]."""
    env = make_env(car)
    n = g = e = 0
    colors = turns = perm = 0
    for t, T in car.turns.items():
        if T.dec is None or T.forced:
            continue
        s, av = state_of(car, T, make_env(car, T.dec), pre=False)
        act = {"R": 0, "B": 1, "Y": 2}.get(T.used, -1)
        D = deck_of(car, T.dec)
        lvl = np.ones((1, 5), int)
        for o in T.options:
            if o.kind == "train":
                lvl[0, TI[o.name]] = o.level
        G, En, *_ = D.gains(s["pos"], s["bond"], s["pas"] > 0, s["E"], s["mE"], s["mood"], lvl, np.array([act == 0]), np.array([act == 2]), s["F"], s["glv"])
        for o in T.options:
            if o.kind != "train":
                continue
            f, n = TI[o.name], n + 1
            real = np.array([o.gain.get(k, 0) for k in TI], float)
            mine = G[0, f].copy()
            hi = s["S"][0] >= 1200
            half = (mine[:5] > 0) & (hi | (s["S"][0] + mine[:5] > 1200))
            g += bool(np.all(np.where(np.append(half, False), np.abs(real - mine) <= mine / 2 + 2, real == mine)))
            e += En[0, f] == o.energy
        if t >= 3 and not T.used and len(T.board["frags"]) < 8:
            fr = {o.name if o.kind == "train" else o.kind: frag(o.frags[0])[0] for o in T.options if o.frags}
            c = collections.Counter(fr[k] for k in STATS if k in fr)
            o3 = [fr[k] for k in ("rest", "outing", "race") if k in fr]
            if sum(c.values()) == 5:
                turns += 1
                colors += sorted(c.values()) == [1, 2, 2]
                perm += len(set(o3)) == len(o3)
    out = [("wzór na przyrosty z treningu", g / max(1, n) > .97, f"{g}/{n}"), ("wzór na koszt energii", e / max(1, n) > .97, f"{e}/{n}"),
           ("kolory ofert: treningi 2+2+1, reszta po jednym", colors == turns and perm == turns, f"{colors}/{turns}, {perm}/{turns}")]
    if env.g is None:
        return out
    r = RO.check(car)
    if r:
        p = float(np.mean([x[2] for x in r]))
        real = float(np.mean([x[1] == 1 for x in r]))
        out.append(("szansa na 1. miejsce zgodna z prawdziwymi wyścigami", abs(p - real) < max(.3, 1.5 / len(r) ** .5), f"model {p * 100:.0f}%, naprawdę {real * 100:.0f}% z {len(r)}"))
    # progi fanów: prawdziwa kariera, która doszła dalej, musiała je spełnić
    fan = {t: _ci(T.dec)["fans"] for t, T in car.turns.items() if T.dec is not None}
    bad = [name for last, need, name in env.fg if last + 1 in fan and fan[last + 1] < need]
    out.append(("progi fanów z bazy gry zgodne z karierą", not bad, f"{len(env.fg)} progów {bad or ''}"))
    out += secret_check(car)
    # SP ze stanu = SP w grze + wydane wcześniej; po ostatniej decyzji nie może przekroczyć wszystkiego, co zdobyto
    if car.veteran:
        last = max(t for t, T in car.turns.items() if T.dec is not None and T.kind)
        a = float(state_of(car, car.turns[last], env)[0]["sp"][0])
        b = _ci(car.turns[last].pre or car.turns[last].dec)["skill_point"]
        w = history(car, last, car.turns[last].pre or car.turns[last].dec)[4]
        tot = max(_ci(d)["skill_point"] for n, _, d in car.snaps if n >= last) + w
        out.append(("SP liczone raz (z zakupami w trakcie)", a == b + w and a <= tot, f"{a:.0f} = {b} + {w}, na koniec {tot}"))
    # symulacja całej kariery od pierwszej tury obejmuje prawdziwy wynik?
    t0 = min(t for t, T in car.turns.items() if T.dec is not None)
    env = make_env(car, car.turns[t0].pre)
    s, _ = state_of(car, car.turns[t0], env)
    set_weights(env, s, t0)
    v = []
    def f(env, s, t, R):
        sim.step(env, s, t, *sim.choose(env, s, t)[:3], R)
    m = sim.take({k: x for k, x in s.items() if k != "_age"}, np.zeros(1000, int))
    sim.rollout(env, m, t0, 5, 1000, np.arange(1000), f)
    if car.veteran:
        real = car.final()[0]
        z = {k: (real[k] - m["S"][:, i].mean()) / m["S"][:, i].std() for k, i in list(TI.items())[:5]}
        out.append(("prawdziwe staty w zakresie symulacji (odchylenia)", all(abs(x) < 3 for x in z.values()), ", ".join(f"{load.PL[k]} {x:+.1f}" for k, x in z.items())))
    return out
