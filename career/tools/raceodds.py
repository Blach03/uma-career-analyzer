"""Szanse na miejsce w wyścigach kariery: statystyki + aptitude konia kontra prawdziwi rywale z zapisanych karier.

1. Model czasu: na każdym torze prędkość średnia jako funkcja statystyk, stylu i aptitude, dopasowana do symulatora race.py
   (python tools/raceodds.py --tory, zapis data/race_model.json). W karierze gra dodaje ukryte +400 do każdej statystyki
   wszystkim koniom (sprawdzone na prawdziwych czasach z zapisów).
2. Rywale: statystyki i aptitude koni z wyścigów zapisanych w karierach (data/rivals.json), skalowane do tury i rangi wyścigu.
3. Rozrzut: różnica między modelem a prawdziwymi czasami rywali.
"""
import copy, functools, json, sys
import numpy as np
import load, race
from load import ROOT, db

BONUS = 400                    # ukryta premia w karierze
SKILL = .35                    # s na km: przewaga konia gracza, głównie ze skilli; z 198 wyścigów (wygrane 97%, bez poprawki model dawał 80%), najlepiej pasuje .45, tu ostrożniej
SD = .21                       # s na km: rozrzut prawdziwych czasów wokół modelu
SOFF = np.array([0, -.30, -.08, .06, .07])     # s na km: poprawka na styl (Front, Pace, Late, End) z prawdziwych czasów 308 rywali
KEY = ("speed", "stamina", "power", "guts", "wit")
DT = {1: "distance_short", 2: "distance_mile", 3: "distance_middle", 4: "distance_long"}
STN = {1: "running_style_nige", 2: "running_style_senko", 3: "running_style_sashi", 4: "running_style_oikomi"}
KNOT = (.9, 1.0, 1.1, 1.2, 1.35)


def feats(D, S, da, sa, sy, ya):
    """Cechy [.., F]. S [..,5] = (staty + premia) x mood; da/sa/ya = aptitude dystansu, nawierzchni, stylu; sy = styl 1-4."""
    da, sa, sy, ya = (np.asarray(v, int) for v in (da, sa, sy, ya))      # liczby albo tablice o kształcie S bez ostatniej osi
    look = lambda d, a: np.array([d[1]] + [d[k] for k in range(1, 9)], float)[a]
    sp = np.sqrt(np.maximum(1, S[..., 0]) / 800) * look(race.DIST, da)
    po = np.sqrt(np.maximum(1, S[..., 2]) / 800) * look(race.SURF, sa) * look(race.SURFD, da)
    gu, wi = (np.maximum(1, S[..., 3]) / 800) ** .597, np.maximum(1, S[..., 4]) * look(race.STY, ya) / 800
    hp = .8 * np.array([0, .95, .89, 1.0, .995])[sy] * S[..., 1] / D
    need = .30 + .10 * (sp - 1) - .04 * (gu - 1)
    f = [np.ones_like(sp), sp, sp ** 2, 1 / np.maximum(.2, po), 1 / np.maximum(.2, po) ** 2, gu, wi, np.log(wi)]
    f += [np.broadcast_to((sy == k).astype(float), sp.shape) for k in (2, 3, 4)]
    f += [np.maximum(0, need * k - hp) for k in KNOT] + [np.maximum(0, need * k - hp) * sp for k in (.9, 1.1)]
    out = np.empty(sp.shape + (len(f),))
    for k, x in enumerate(f):
        out[..., k] = x
    return out


def fit(cid):
    """Dopasowuje model czasu jednego toru do symulatora."""
    tr = next((t for t in race.tracks() if str(t["id"]) == str(cid)), {"id": cid, "name": str(cid)})
    try:
        c = race.Course(tr)
    except KeyError:
        return cid, None
    r = np.random.default_rng(int(cid))
    X, Y = [], []
    for sy in (1, 2, 3, 4):
        for da in (7, 6, 5, 4, 2):
            S = r.uniform(420, 1650, (30, 5))
            apt = {f"20{c.dt}": da, "turf": 7, "dirt": 7, f"10{sy}": 7}
            h = race.horse({k: 100 for k in KEY}, sy, apt, c, mood=0, runners=18)
            h["S"] = dict.fromkeys(KEY, 0.0)
            t, _, _ = race.simulate(c, h, [], [[]] * 30, N=10, dt=.15, dstat=[dict(zip(KEY, s)) for s in S])
            X.append(feats(c.D, S, np.full(30, da), np.full(30, 7), np.full(30, sy), np.full(30, 7)))
            Y.append(c.D / t.mean(1))
    X, Y = np.concatenate(X), np.concatenate(Y)
    A = X.T @ X + 1e-4 * np.eye(X.shape[1])
    b = np.linalg.solve(A, X.T @ Y)
    e = (c.D / (X @ b) - c.D / Y) / c.D * 1000
    return cid, {"D": c.D, "dt": c.dt, "surf": c.surface, "b": [round(float(v), 6) for v in b], "err": round(float(e.std()), 3)}


@functools.lru_cache(None)
def model():
    return json.loads((ROOT / "data" / "race_model.json").read_text(encoding="utf-8"))


def time_of(cid, S, da, sa, sy, ya, mood=2):
    m = model()[str(cid)]
    x = feats(m["D"], (np.asarray(S, float) + BONUS) * (1 + .02 * np.asarray(mood, float)[..., None]), da, sa, sy, ya)
    return m["D"] / np.maximum(8, x @ np.array(m["b"])) + SOFF[np.asarray(sy, int)] * m["D"] / 1000


# ---------------------------------------------------------------- rywale
def update(cars):
    """Dopisuje do data/rivals.json stawki z wyścigów zapisanych w karierach (tylko nowe)."""
    f = ROOT / "data" / "rivals.json"
    D = load.read_json(f, {})
    n0 = len(D)
    for car in cars:
        for n, _, d in car.snaps:
            i = d["single_mode_load_common"].get("race_start_info")
            p = db()["programs"].get(i["program_id"]) if i else None
            key = f"{car.path.name[:19]}:{n}"
            if not p or key in D or n > 72 or str(p["course"]) not in model():
                continue
            m = model()[str(p["course"])]
            g = "proper_ground_turf" if m["surf"] == 1 else "proper_ground_dirt"
            D[key] = {"t": n, "g": p["grade"], "h": [[q["speed"], q["stamina"], q["pow"], q["guts"], q["wiz"], q["proper_" + DT[m["dt"]]], q[g], q["running_style"],
                                                      q["proper_" + STN[q["running_style"]]], q["motivation"] - 3] for q in i["race_horse_data"] if not q["viewer_id"]]}
    if len(D) > n0:
        load.save_json(f, D)
    return len(D) - n0


def check(car):
    """Przewidywana szansa na wygraną w wyścigach, które się odbyły: [(tura, miejsce, P(1), P(1-5))]."""
    out = []
    h = {x["turn"]: x["result_rank"] for x in car.snaps[-1][2]["single_mode_load_common"].get("race_history") or []}
    for n, _, d in car.snaps:
        c = d["single_mode_load_common"]
        i = c.get("race_start_info")
        if not i or n in [x[0] for x in out] or n not in h or i["program_id"] not in db()["programs"] or n > 72:
            continue
        q = next(q for q in i["race_horse_data"] if q["viewer_id"])
        r = Race(i["program_id"], n, q, q["running_style"], 1.6)
        p = r.at(np.array([[q[k] for k in ("speed", "stamina", "pow", "guts", "wiz")]], float), np.array([q["motivation"]]))[0]
        out.append((n, h[n], float(p[0]), float(p[min(4, r.n - 1)])))
    return out


@functools.lru_cache(None)
def fields():
    """Zapisane stawki i siła rywali: log(średnia statystyk) = a + b·tura + c·(ranga niższa niż G1)."""
    D = [x for x in load.read_json(ROOT / "data" / "rivals.json", {}).values()]
    y = np.log([np.mean([h[:5] for h in x["h"]]) for x in D])
    X = np.array([[1, x["t"], min(x["t"], 30), x["g"] != 100] for x in D], float)
    b = np.linalg.solve(X.T @ X + np.diag([0, 0, 0, .3]), X.T @ y)
    return D, b


def strength(t, g):
    b = fields()[1]
    return float(np.exp(b @ [1, t, min(t, 30), g != 100]))


# ---------------------------------------------------------------- jeden wyścig
REW = {100: ((10, 45), (6.5, 42), (4, 25)), 200: ((8, 35), (5, 35), (3, 20)), 300: ((8, 35), (5, 35), (3, 20)), 400: ((5, 30), (3, 25), (0, 10)), 700: ((5, 30), (3, 25), (0, 10))}
ECOST = (-15, -20, -25)        # 1. miejsce, 2-5, dalej
WIN_FANS = 1.06                # premia za zwycięstwo zależy od przewagi: w zapisach 1,06-1,12
GRID = 80


class Race:
    """Jeden program wyścigu dla konkretnego konia: rozkład miejsca jako funkcja statystyk."""

    def __init__(self, pid, t, apt, style, fbonus):
        p = db()["programs"][pid]
        m = model()[str(p["course"])]
        self.pid, self.t, self.name, self.grade, self.need, self.cid = pid, t, p["name"], p["grade"], p["fans"], str(p["course"])
        self.D, self.n = m["D"], p["n"]
        self.da, self.sa, self.sy, self.ya = apt["proper_" + DT[m["dt"]]], apt["proper_ground_turf" if m["surf"] == 1 else "proper_ground_dirt"], style, apt["proper_" + STN[style]]
        self.dt, self.surf = m["dt"], m["surf"]
        f = np.array((p["gain"] + [0] * 18)[:self.n], float) * fbonus
        f[0] *= WIN_FANS
        self.fan = np.floor(f)
        r = np.arange(1, self.n + 1)
        k = np.where(r == 1, 0, np.where(r <= 5, 1, 2))
        self.st, self.sp = np.array([x[0] for x in REW.get(self.grade, REW[300])], float)[k], np.array([x[1] for x in REW.get(self.grade, REW[300])], float)[k]
        self.en = np.array(ECOST, float)[k]
        # losowe stawki rywali -> dystrybuanta miejsca dla siatki własnych czasów
        D, _ = fields()
        g = np.random.default_rng([pid, t])
        w = np.array([np.exp(-abs(x["t"] - t) / 8) * (1 if (x["g"] == 100) == (self.grade == 100) else .5) for x in D])
        k = g.choice(len(D), 300, p=w / w.sum())
        s0 = strength(t, self.grade)
        H = np.zeros((300, self.n - 1, 10))
        for j, q in enumerate(k):
            h = np.array(D[q]["h"], float)
            i = g.permutation(len(h))
            h = h[i[:self.n - 1] if len(h) >= self.n - 1 else g.integers(0, len(h), self.n - 1)]
            h[:, :5] *= s0 / strength(D[q]["t"], D[q]["g"])
            H[j] = h
        T = time_of(self.cid, H[..., :5], H[..., 5].astype(int), H[..., 6].astype(int), H[..., 7].astype(int), H[..., 8].astype(int), H[..., 9])
        T = np.sort(T + g.standard_normal(T.shape) * SD * self.D / 1000, 1)
        self.lo, self.hi = T.min() - 1.5 * self.D / 1000, T.max() + 1.0
        x = np.linspace(self.lo, self.hi, GRID)[:, None, None] + (g.standard_normal(300) * SD * self.D / 1000)[None, :, None]
        ahead = (T[None] < x).sum(2)                                      # [siatka, stawka] ilu rywali szybszych
        self.cdf = np.stack([(ahead < r).mean(1) for r in range(1, self.n + 1)], 1)     # P(miejsce <= r)

    def at(self, S, mood):
        """Dystrybuanta miejsca [M, n] przy statystykach S [M,5] i mood 1-5."""
        t = time_of(self.cid, S, self.da, self.sa, self.sy, self.ya, np.asarray(mood) - 3) - SKILL * self.D / 1000
        i = np.clip(np.rint((t - self.lo) / (self.hi - self.lo) * (GRID - 1)), 0, GRID - 1).astype(int)
        return self.cdf[i]

    def expect(self, cdf):
        """Średnie (stat, SP, energia, fani) z dystrybuanty."""
        p = np.diff(cdf, axis=-1, prepend=0)
        return p @ self.st, p @ self.sp, p @ self.en, p @ self.fan

    def reach(self, cdf, D):
        """Szansa, że wyścig da co najmniej D fanów."""
        r = (self.fan[None] >= np.asarray(D, float)[:, None]).sum(1)
        return np.where(r > 0, np.take_along_axis(cdf, np.maximum(0, r - 1)[:, None], 1)[:, 0], 0.0)


# ---------------------------------------------------------------- plan kariery
GN = {100: "G1", 200: "G2", 300: "G3", 400: "OP", 700: "Pre-OP"}


def goals(ci):
    """Cele fanowe: [(ostatnia tura, w której wyścig jeszcze się liczy, potrzebni fani, opis)] i dopuszczalne miejsca {tura: miejsce}."""
    fg, top, prog = [], {}, {}
    for i in ci["route_race_id_array"]:
        r = db()["routes"].get(str(i))
        if not r or not r[0] or r[1] != 0:
            continue
        t, _, cond, _, ct, v = r
        if ct == 3:
            fg.append((t, v, f"cel kariery do T{t}"))
        elif cond in db()["programs"]:
            p = db()["programs"][cond]
            prog[t] = cond
            if p["fans"]:
                fg.append((t - 1, p["fans"], f"wejście do {p['name']} T{t}"))
            if v:
                top[t] = v
    return sorted(fg), top, prog


CLOCKS_ = 3


@functools.lru_cache(None)
def secrets():
    p = ROOT / "data" / "secret_events.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


_races = {}


def race_of(pid, t, apt, style, fbonus):
    """Race z pamięci: rozkład miejsc nie zależy od premii fanów, więc liczony jest raz."""
    k = (pid, t, style, tuple(v for n, v in sorted(apt.items()) if n.startswith("proper_")))
    if k not in _races:
        _races[k] = Race(pid, t, apt, style, 1.0)
    r = copy.copy(_races[k])
    f = np.array((db()["programs"][pid]["gain"] + [0] * 18)[:r.n], float) * fbonus
    f[0] *= WIN_FANS
    r.fan = np.floor(f)
    return r


WBC_FANS = {24: 700, 48: 10400, 72: 20800}                # fani za wygraną Growth Race, WBC i SWBC (przed bonusem; z 8 zapisanych karier)


def attach(env, ci, t0, S0, available=None, must=None):
    """Dokłada do środowiska wyścigi: cele, fanów i po najlepszych wyścigach opcjonalnych na turę."""
    fb = 1 + env.d.fan_bonus / 100
    style = ci.get("race_running_style") or max((1, 2, 3, 4), key=lambda k: ci["proper_" + STN[k]])
    sex = db()["cards"][ci["card_id"]].get("sex")
    env.fg, env.gmax, prog = goals(ci)
    env.other = [(t, v, GN.get(c, "?")) for t, kind, c, _, ct, v in (db()["routes"].get(str(i)) or [0] * 6 for i in ci["route_race_id_array"]) if t and not kind and ct == 2]
    env.mr = {t: race_of(p, t, ci, style, fb) for t, p in prog.items() if t >= t0 and str(db()["programs"][p]["course"]) in model()}
    env.sec = None
    x = secrets().get(str(ci["card_id"] // 100))
    if x and x["turn"] in env.mand and prog.get(x["turn"]) == x["program"]:
        env.sec = dict(x, p=1.0)
    end = np.maximum(np.asarray(S0, float), [1300, 1100, 900, 900, 1150])
    path = lambda t: (np.asarray(S0, float) + (end - S0) * (t - t0) / max(1, 78 - t0))[None]
    if env.sec and env.sec["turn"] in env.mr:                               # szansa wygranej z powtórkami, na przewidywanych statystykach
        q = 1 - env.mr[env.sec["turn"]].at(path(env.sec["turn"]), 4)[0, 0]
        env.sec["p"] = float(1 - q ** (1 + CLOCKS_))
    C = {}
    for pid, p in db()["programs"].items():
        if p["grade"] not in (100, 200, 300, 400, 700) or p["perm"] not in (1, 2, 3, 4) or p["filly"] and sex != 2 or p["name"].startswith("?") or p["base"]:
            continue
        m = model().get(str(p["course"]))
        if not m or ci["proper_" + DT[m["dt"]]] < 5 or ci["proper_ground_turf" if m["surf"] == 1 else "proper_ground_dirt"] < 5:
            continue
        for y in {1: (0,), 2: (1,), 3: (1, 2), 4: (2,)}[p["perm"]]:
            t = y * 24 + (p["m"] - 1) * 2 + p["h"]
            if max(12, t0 - 1) < t < 73 and t not in env.mand and not (t == t0 and available and pid not in available):
                C.setdefault(t, []).append((p["grade"], -(p["gain"] or [0])[0], pid))
    env.races, env.proj, env.risk = {}, {}, {}
    must = must or {}
    for t, L in C.items():
        low = any(f[0] >= t for f in env.fg) and t < 34                   # OP i Pre-OP mają sens tylko dla fanów na początku
        L = sorted(x for x in L if x[0] <= 300 or low)
        # po jednym torze danego typu: ta sama ranga, dystans i nawierzchnia dają niemal to samo
        seen, R = set(), []
        for g, _, pid in L:
            m = model()[str(db()["programs"][pid]["course"])]
            k = (g, m["dt"], m["surf"])
            if k not in seen and len(R) < (8 if t == t0 else 5):
                seen.add(k)
                R.append(race_of(pid, t, ci, style, fb))
        def val(r):
            st, sp, en, _ = r.expect(r.at(path(t), 4))
            return float((st * 4.6 + sp * env.sp_rate + en * 3)[0])
        R.sort(key=lambda r: -val(r))
        R = R[:5 if t == t0 else 2]
        if t in must and must[t] not in [r.pid for r in R] and str(db()["programs"].get(must[t], {}).get("course")) in model():
            R.append(race_of(must[t], t, ci, style, fb))
        env.races[t] = R
        env.proj[t] = [r.at(path(t), 4) for r in R]


def wbc_way(env, t, last, name):
    """Fani z Growth Race / WBC / SWBC, które zdążą przed progiem. Cel kariery gra sprawdza PRZED takim wyścigiem z tej samej tury
    (Copano Rickey, T24: 2884 z 3000 fanów = koniec kariery), a wejście do wyścigu z następnej tury już po nim."""
    return sum(f for q, f in env.wf.items() if t <= q < last + (not name.startswith("cel")))


def deficit(env, fans, t):
    """Pierwszy niespełniony próg [M]: (brakujący fani, ostatnia tura). Fani z obowiązkowych wyścigów po drodze liczeni ostrożnie jak za 3. miejsce."""
    M = len(fans)
    D, L = np.zeros(M), np.full(M, 99)
    for last, need, name in env.fg:
        if last < t:
            continue
        x = need - fans - sum(r.fan[2] for q, r in env.mr.items() if t <= q <= last) - wbc_way(env, t, last, name)
        f = (x > 0) & (L == 99)
        D[f], L[f] = x[f], last
    return D, L


RISK_N, SLACK = 301, .25                                  # SLACK: jaka część tur z wyścigiem wypadnie na coś ważniejszego (sprawdzone .1 / .25 / .4)


def risk(env, last):
    """Szansa, że próg z tury `last` przepadnie, choćby od danej chwili biec w każdej możliwej turze; siatka po liczbie fanów, liczona od końca.
    Zwraca (próg, {tura: szansa PO tej turze}, {tura: ile późniejszych tur ma wyścig}). Dzięki temu widać, że potrzebne są np. dwa wyścigi."""
    if last not in env.risk:
        need, name = max((n, m) for q, n, m in env.fg if q == last)
        X = np.linspace(0, need, RISK_N)
        at = lambda F, x: F[np.minimum(RISK_N - 1, (np.maximum(0, x) * (RISK_N - 1) / need + 1e-9).astype(int))]     # w dół siatki, czyli ostrożnie
        F, cnt, after, left = (X < need) * 1.0, 0, {}, {}
        for u in range(last, min([last, *env.races, *env.mr]) - 1, -1):
            w = env.wf.get(u, 0) if u < last or not name.startswith("cel") else 0
            A = at(F, X + w)
            after[u], left[u] = A, cnt
            if u in env.mr:
                F = at(A, X + env.mr[u].fan[2])
            elif env.races.get(u):
                best = A
                for r, c in zip(env.races[u], env.proj[u]):
                    p = np.diff(c[0], prepend=0)
                    E = sum(q * at(A, X + f) for q, f in zip(p, r.fan)) + max(0, 1 - p.sum()) * A
                    best = np.where(X >= r.need, np.minimum(best, E), best)
                F, cnt = SLACK * A + (1 - SLACK) * best, cnt + 1
            else:
                F = A
        env.risk[last] = need, after, left
    return env.risk[last]


def fan_gain(env, fans, D, L, t, r, cdf):
    """Dla przyszłości z brakiem fanów: (o ile wyścig r w turze t zmniejsza ryzyko utraty progu, jaką część braku średnio pokrywa, ile zostało późniejszych tur z wyścigiem)."""
    dq, part, n = np.zeros(len(fans)), np.zeros(len(fans)), np.ones(len(fans))
    P = np.diff(cdf, axis=1, prepend=0)
    for last in np.unique(L[D > 0]):
        i = np.nonzero((D > 0) & (L == last))[0]
        need, after, left = risk(env, int(last))
        A = after.get(t)
        if A is None:
            continue
        at = lambda x: A[np.minimum(RISK_N - 1, (np.maximum(0, x) * (RISK_N - 1) / need + 1e-9).astype(int))]
        x = fans[i][:, None] + r.fan[None]
        dq[i] = at(fans[i]) - (P[i] * at(x)).sum(1) - (1 - P[i].sum(1)) * at(fans[i])
        part[i] = (P[i] * np.minimum(1, r.fan[None] / D[i][:, None])).sum(1)
        n[i] = max(1, left[t])
    return dq, part, n


def build_model():
    from multiprocessing import Pool
    import ev
    ids = sorted({str(p["course"]) for p in db()["programs"].values() if p["grade"] in (100, 200, 300, 400, 700, 900)})
    with Pool(ev.nproc(12)) as p:
        r = dict(p.map(fit, ids, chunksize=1))
    r = {k: v for k, v in r.items() if v}
    (ROOT / "data" / "race_model.json").write_text(json.dumps(r, separators=(",", ":")), encoding="utf-8")
    e = np.array([v["err"] for v in r.values()])
    print(f"Tory: {len(r)}, błąd dopasowania s/km: średnio {e.mean():.3f}, najgorzej {e.max():.3f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--tory" in sys.argv or not (ROOT / "data" / "race_model.json").exists():
        build_model()
    print("Nowe stawki rywali:", update([load.Career(p) for p in load.list_careers()]))
