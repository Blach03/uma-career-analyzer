"""Uproszczony symulator wyścigu jednego konia (numpy, wiele przebiegów naraz).

Wzory: prędkość, przyspieszenie, HP, last spurt, sekcje wit, zjazdy, rushing – wg publicznego opisu mechanik
(dokument KuromiAK/umalator alpha123). Własna implementacja; czego NIE modeluje – patrz knowledge/pvp.md.
"""
import json, math, re, zlib
import numpy as np
from load import ROOT, db

STYLE = {1: "Front", 2: "Pace", 3: "Late", 4: "End"}
SPC = {1: (1.0, .98, .962), 2: (.978, .991, .975), 3: (.938, .998, .994), 4: (.931, 1.0, 1.0)}
APC = {1: (1.0, 1.0, .996), 2: (.985, 1.0, .996), 3: (.975, 1.0, 1.0), 4: (.945, 1.0, .997)}
HPC = {1: .95, 2: .89, 3: 1.0, 4: .995}
# aptitude w danych gry: 8=S 7=A 6=B 5=C 4=D 3=E 2=F 1=G
DIST = {8: 1.05, 7: 1.0, 6: .9, 5: .8, 4: .6, 3: .4, 2: .2, 1: .1}
SURF = {8: 1.05, 7: 1.0, 6: .9, 5: .8, 4: .7, 3: .5, 2: .3, 1: .1}
SURFD = {8: 1, 7: 1, 6: 1, 5: 1, 4: 1, 3: .6, 2: .5, 1: .4}
STY = {8: 1.1, 7: 1.0, 6: .85, 5: .75, 4: .6, 3: .4, 2: .2, 1: .1}
GP = {1: (0, 0, -50, -50, -50), 2: (0, -100, -50, -100, -100)}
GS = (0, 0, 0, 0, -50)
GH = {1: (0, 1, 1, 1.02, 1.02), 2: (0, 1, 1, 1.01, 1.02)}
# typowe zakresy pozycji (order_rate %) wg stylu: przed late-race i od late-race
ORD = {1: ((0, 25), (0, 40)), 2: ((20, 55), (8, 60)), 3: ((45, 85), (15, 80)), 4: ((65, 100), (25, 95))}
# szansa spełnienia warunków zależnych od innych koni / losu, których pojedynczy koń nie symuluje
SIT = {"is_overtake": .75, "change_order_onetime": .6, "bashin_diff_infront": .6, "bashin_diff_behind": .6, "blocked_side_continuetime": .5,
       "infront_near_lane_time": .55, "behind_near_lane_time": .55, "behind_near_lane_time_set1": .5, "distance_diff_top": .5, "distance_diff_rate": .5,
       "near_count": .6, "is_move_lane": .6, "is_behind_in": .5, "overtake_target_time": .55, "overtake_target_no_order_up_time": .4,
       "blocked_front_continuetime": .25, "blocked_front": .3, "is_surrounded": .15, "compete_fight_count": .55, "popularity": .4, "lane_type": .4,
       "season": .25, "weather": .4, "time": .1, "grade": .5, "is_dirtgrade": .3, "post_number": .35, "random_lot": .5, "hp_per": .85,
       "temptation_count": .85, "is_temptation": .95, "is_badstart": .9, "motivation": .9, "activate_count_middle": .7, "activate_count_heal": .5,
       "activate_count_all": .6, "activate_count_start": .5, "activate_count_end_after": .6, "activate_count_later_half": .6,
       "is_activate_any_skill": .8, "is_activate_other_skill_detail": .7, "change_order_up_end_after": .4, "change_order_up_finalcorner_after": .4}
FRONT_LOW = {"is_overtake", "change_order_onetime", "infront_near_lane_time", "overtake_target_time", "blocked_side_continuetime", "bashin_diff_infront"}
_courses = _tracks = None


def courses():
    global _courses
    if _courses is None:
        _courses = json.loads((ROOT / "data" / "courses.json").read_text(encoding="utf-8"))
    return _courses


def tracks():
    global _tracks
    if _tracks is None:
        _tracks = [t for t in json.loads((ROOT / "data" / "tracks.json").read_text(encoding="utf-8")) if t.get("id")]
    return _tracks


def find_track(name):
    """Nazwa jak w drafcie (../draft): "Kyoto 3200", "Hanshin 1600 outer", "Chukyo 1800 dirt"."""
    w = name.lower().replace("(", " ").replace(")", " ").split()
    hit = [t for t in tracks() if all(x in t["name"].lower().replace("(", " ").replace(")", " ").split() for x in w)]
    if not any(x in ("dirt", "turf") for x in w):
        hit = [t for t in hit if t["surface"] == "Turf"] or hit
    if not hit:
        raise SystemExit(f"Nie znam toru: {name}")
    return hit[0], hit[1:]


class Course:
    def __init__(self, track):
        c = courses()[str(track["id"])]
        self.name, self.D, self.surface, self.dt = track["name"], c["distance"], c["surface"], c["distanceType"]
        self.turn, self.track = c["turn"], c["raceTrackId"]
        D = self.D
        self.x = np.arange(D)
        self.corner = np.zeros(D, int)
        cs = sorted(c["corners"], key=lambda k: k["start"])
        n = len(cs)
        for k, z in enumerate(cs):
            self.corner[z["start"]:min(D, z["start"] + z["length"])] = 4 - (n - 1 - k) % 4
        self.fc0 = cs[-1]["start"] if cs else D
        self.fc1 = min(D, cs[-1]["start"] + cs[-1]["length"]) if cs else 0
        self.straights = sorted(c["straights"], key=lambda s: s["start"])
        self.slope = np.zeros(D)
        for s in c["slopes"]:
            self.slope[s["start"]:min(D, s["start"] + s["length"])] = s["slope"] / 10000
        self.base = 20 - (D - 2000) / 1000
        self.stat = c.get("courseSetStatus") or []


CMP = {"==": np.equal, "!=": np.not_equal, ">=": np.greater_equal, "<=": np.less_equal, ">": np.greater, "<": np.less}


def _atom(c, h, name, op, val, late_hint):
    """-> (maska pozycji albo None, szansa, czy losowy punkt)."""
    D, x, f = c.D, c.x, CMP[op]
    ph = np.where(x < D / 6, 0, np.where(x < D * 2 / 3, 1, np.where(x < D * 5 / 6, 2, 3)))
    rng = lambda k: ((0, D / 6), (D / 6, D * 2 / 3), (D * 2 / 3, D * 5 / 6), (D * 5 / 6, D))[k]
    fixed = lambda ok: (None, 1.0 if ok else 0.0, False)
    if name == "phase":
        return f(ph, val), 1, False
    if name in ("phase_random", "phase_firsthalf_random", "phase_laterhalf_random", "phase_firstquarter_random"):
        a, b = rng(val)
        if val == 2 and name == "phase_random":
            b = D * 5 / 6
        if "firsthalf" in name:
            b = (a + b) / 2
        if "laterhalf" in name:
            a = (a + b) / 2
        return (x >= a) & (x < b), 1, True
    if name == "phase_corner_random":
        a, b = rng(val)
        return (x >= a) & (x < b) & (c.corner > 0), 1, True
    if name == "distance_rate":
        return f(x / D * 100, val), 1, False
    if name == "distance_rate_after_random":
        return x / D * 100 >= val, 1, True
    if name in ("remain_distance", "remain_distance_viewer_id"):
        r = D - x
        return (np.abs(r - val) < 1 if op == "==" else f(r, val)), 1, False
    if name == "corner":
        return f(c.corner, val), 1, False
    if name == "corner_random":
        return c.corner == val, 1, True
    if name == "all_corner_random":
        return c.corner > 0, 1, True
    if name == "straight_random":
        return c.corner == 0, 1, True
    if name == "straight_front_type":
        m = np.zeros(D, bool)
        for s in c.straights:
            if s["frontType"] == val:
                m[s["start"]:s["end"]] = True
        return m, 1, False
    if name in ("is_finalcorner", "is_finalcorner_random"):
        m = (x >= c.fc0) if name == "is_finalcorner" else (x >= c.fc0) & (x < c.fc1)
        return (m if val == 1 else ~m), 1, name.endswith("random")
    if name == "is_finalcorner_laterhalf":
        return (x >= (c.fc0 + c.fc1) / 2) & (x < c.fc1), 1, False
    if name in ("is_last_straight_onetime", "is_last_straight", "last_straight_random"):
        return x >= c.fc1, 1, name.endswith("random")
    if name == "slope":
        return (c.slope > 0 if val == 1 else c.slope < 0 if val == 2 else c.slope == 0), 1, False
    if name == "up_slope_random":
        return c.slope > 0, 1, True
    if name == "down_slope_random":
        return c.slope < 0, 1, True
    if name in ("is_lastspurt", "lastspurt"):
        return x >= D * 2 / 3, 1, False
    if name == "accumulatetime":
        return x >= val * c.base * .95, 1, False
    if name == "running_style":
        return fixed(f(h["style"], val))
    if name == "distance_type":
        return fixed(f(c.dt, val))
    if name == "ground_type":
        return fixed(f(c.surface, val))
    if name == "rotation":
        return fixed(f(c.turn, val))
    if name == "track_id":
        return fixed(f(c.track, val))
    if name == "is_basis_distance":
        return fixed((D % 400 == 0) == (val == 1))
    if name == "base_power":
        return fixed(f(h["power"], val))
    if name == "always":
        return fixed(True)
    if name == "ground_condition":
        g = h.get("ground")
        return fixed(f(g, val)) if g else (None, {1: .7, 2: .12, 3: .1, 4: .08}.get(val, .3), False)
    if name in ("order", "order_rate"):
        lo, hi = ORD[h["style"]][1 if late_hint else 0]
        n = h["runners"]
        v = val if name == "order_rate" else (val - .5) / n * 100
        if op == "==":
            p = max(0, min(hi, val / n * 100) - max(lo, (val - 1) / n * 100)) / (hi - lo)
        elif op in ("<=", "<"):
            p = (min(hi, v + (0 if name == "order_rate" else 50 / n)) - lo) / (hi - lo)
        else:
            p = (hi - max(lo, v - (0 if name == "order_rate" else 50 / n))) / (hi - lo)
        return None, float(min(1, max(0, p))), False
    m = re.match(r"order_rate_(in|out)(\d+)_continue", name)
    if m:
        return _atom(c, h, "order_rate", "<=" if m[1] == "in" else ">", int(m[2]), late_hint)[0], \
            _atom(c, h, "order_rate", "<=" if m[1] == "in" else ">", int(m[2]), late_hint)[1] * .8, False
    p = SIT.get(name, .3)
    if h["style"] == 1 and name in FRONT_LOW:
        p *= .5
    return None, p, name in ("is_overtake", "change_order_onetime", "blocked_side_continuetime", "infront_near_lane_time", "compete_fight_count",
                              "bashin_diff_infront", "bashin_diff_behind", "near_count", "overtake_target_time", "is_move_lane",
                              "behind_near_lane_time", "distance_diff_top", "distance_diff_rate", "blocked_front_continuetime", "is_surrounded")


def region(c, h, cond):
    """Warunek -> (maska, szansa, losowy?). Alternatywy '@' są łączone."""
    if not cond:
        return np.ones(c.D, bool), 1.0, False
    M, miss, rnd = np.zeros(c.D, bool), 1.0, False
    for alt in cond.split("@"):
        late = bool(re.search(r"phase>=2|phase==[23]|phase_random==[23]|is_finalcorner|is_lastspurt|remain_distance<|half_random==2|last_straight", alt))
        m, p, r = np.ones(c.D, bool), 1.0, False
        for a in alt.split("&"):
            z = re.match(r"(\w+)(==|!=|>=|<=|>|<)(-?\d+)", a)
            if not z:
                continue
            mm, pp, rr = _atom(c, h, z[1], z[2], int(z[3]), late)
            if mm is not None:
                m = m & mm
            p *= pp
            r |= rr
        if p > 0 and m.any():
            M |= m
            miss *= 1 - p
            rnd |= r
    return M, 1 - miss, rnd


def usable(sid, style, courses_, runners=9, ground=None):
    """Na ilu z podanych torów skill może się w ogóle aktywować przy tym stylu (0-1)."""
    h = {"style": style, "runners": runners, "ground": ground, "power": 1000}
    n = 0
    for c in courses_:
        for a in db()["skills"][sid]["alts"]:
            M, p, _ = region(c, h, a["cond"])
            if a["pre"] and p > 0 and M.any():
                Mp, pp, _ = region(c, h, a["pre"])
                p = p * pp if Mp.any() else 0
                M = M & (c.x >= np.argmax(Mp))
            if p > 0 and M.any():
                n += 1
                break
    return n / max(1, len(courses_))


GREEN = {1: "speed", 2: "stamina", 3: "power", 4: "guts", 5: "wit"}


def prepare(c, h, sid, N):
    """Losuje punkty startu skilla dla N przebiegów -> lista (start[N], czas, [(typ, wartość)])."""
    s = db()["skills"][sid]
    rs = np.random.default_rng(zlib.crc32(f"{sid}:{c.name}:{h['style']}".encode()))
    u_wit, taken, out = rs.random(N), np.zeros(N, bool), []
    chance = 1.0
    if s["wit"] and s["rarity"] in (1, 2, 6):
        chance = max(.2, 1 - 90 / max(1, h["wit_base"]))
    ok_wit = u_wit < chance
    for a in s["alts"]:
        eff = [(t, v / 10000) for t, v, tgt in a["eff"] if tgt == 1 and t in (1, 2, 3, 4, 5, 9, 10, 21, 22, 27, 31)]
        if not eff:
            continue
        M, p, rnd = region(c, h, a["cond"])
        if a["pre"]:
            Mp, pp, _ = region(c, h, a["pre"])
            if not Mp.any():
                continue
            M = M & (c.x >= np.argmax(Mp))
            p *= pp
        idx = np.flatnonzero(M)
        u1, u2 = rs.random(N), rs.random(N)
        if p <= 0 or not len(idx):
            continue
        st = idx[(u2 * len(idx)).astype(int)].astype(float) if rnd else np.full(N, float(idx[0]))
        act = (u1 < p) & ok_wit & ~taken
        taken |= act
        green = all(t <= 5 for t, _ in eff)
        out.append((np.where(act, 0.0 if green else st, np.inf), a["dur"] / 10000 * c.D / 1000, eff))
    return out


def horse(stats, style, apt, c, mood=2, ground=None, runners=9, overcap=True):
    adj = lambda x: (1200 + (x - 1200) / 2 if overcap and x > 1200 else x) * (1 + .02 * mood)
    g = ground or 1
    h = {"style": style, "runners": runners, "ground": ground, "wit_base": adj(stats["wit"]), "power": stats["power"],
         "da": apt[f"20{c.dt}"], "sa": apt["turf" if c.surface == 1 else "dirt"], "ya": apt[f"10{style}"], "g": g}
    m = 1.0
    if c.stat:       # bonus toru za statystyki progowe
        key = {1: "speed", 2: "stamina", 3: "power", 4: "guts", 5: "wit"}
        m += sum(min(4, math.ceil(adj(stats[key[k]]) / 300 - 1e-9) if adj(stats[key[k]]) > 300 else 1) * .05 for k in c.stat if k in key) / len(c.stat)
    h["S"] = {"speed": max(1, adj(stats["speed"]) * m + GS[g]), "stamina": adj(stats["stamina"]),
              "power": max(1, adj(stats["power"]) + GP[c.surface][g]), "guts": adj(stats["guts"]), "wit": adj(stats["wit"]) * STY[h["ya"]]}
    return h


def simulate(c, h, base, variants, N=120, dt=.1, dstat=None):
    """base = skille zawsze obecne; variants = lista list skilli dokładanych.  dstat = lista zmian statystyk (np. {"speed": 50}).
    Zwraca czasy (K, N), odsetek pełnego spurtu i odsetek przebiegów bez HP."""
    K = len(variants)
    W = K * N
    cache = {}
    prep = lambda s: cache.setdefault(s, prepare(c, h, s, N))
    rows = [(e, None) for s in base for e in prep(s)]
    L = max([sum(len(prep(s)) for s in v) for v in variants] + [0])
    starts = [np.tile(e[0], K) for e, _ in rows]
    durs = [np.full(W, e[1]) for e, _ in rows]
    effs = [[(t, np.full(W, v)) for t, v in e[2]] for e, _ in rows]
    for j in range(L):          # kolumny na skille wariantów
        st, du, ef = np.full(W, np.inf), np.zeros(W), {}
        for k, v in enumerate(variants):
            lst = [e for s in v for e in prep(s)]
            if j < len(lst):
                sl = slice(k * N, (k + 1) * N)
                st[sl], du[sl] = lst[j][0], lst[j][1]
                for t, x in lst[j][2]:
                    ef.setdefault(t, np.zeros(W))[sl] = x
        starts.append(st)
        durs.append(du)
        effs.append(list(ef.items()))
    S = {k: np.full(W, float(v)) for k, v in h["S"].items()}
    if dstat:
        for k, d in enumerate(dstat):
            for s, v in d.items():
                S[s][k * N:(k + 1) * N] += v
    rs = np.random.default_rng(12345)
    tile = lambda a: np.tile(a, K)
    delay = tile(rs.random(N) * .1)
    live = []
    for i, st in enumerate(starts):
        t0 = {t for t, _ in effs[i]}
        now = st == 0
        if now.any() and t0 & {1, 2, 3, 4, 5, 10}:
            for t, v in effs[i]:
                if t in GREEN:
                    S[GREEN[t]] = np.maximum(1, S[GREEN[t]] + np.where(now, v, 0))
                elif t == 10:
                    delay = np.where(now, delay * v, delay)
            if not t0 & {9, 21, 22, 27, 31}:
                continue
        live.append(i)
    st = np.array([starts[i] for i in live]) if live else np.zeros((0, W))
    du = np.array([durs[i] for i in live]) if live else np.zeros((0, W))
    get = lambda ty: np.array([sum((v for t, v in effs[i] if t in ty), np.zeros(W)) for i in live]) if live else np.zeros((0, W))
    eT, eC, eA, eH = get((27,)), get((21, 22)), get((31,)), get((9,))
    B, D, sty = c.base, c.D, h["style"]
    sq = np.sqrt(500 * S["speed"]) * DIST[h["da"]] * .002
    bt = [np.full(W, B * SPC[sty][0]), np.full(W, B * SPC[sty][1]), B * SPC[sty][2] + sq]
    vls = (bt[2] + .01 * B) * 1.05 + sq + (450 * S["guts"]) ** .597 * .0001
    vmin = .85 * B + np.sqrt(200 * S["guts"]) * .001
    acc = [[k * np.sqrt(500 * S["power"]) * APC[sty][p] * SURF[h["sa"]] * SURFD[h["da"]] for p in range(3)] for k in (.0006, .0004)]
    sec = np.empty((25, W))
    mx = S["wit"] / 5500 * np.log10(np.maximum(1.01, S["wit"] * .1))
    for k in range(24):
        sec[k] = B * (mx - .65 + tile(rs.random(N)) * .65) / 100
    sec[24] = 0
    rush = tile(rs.random(N)) < (.065 * 10 / np.log10(.1 * S["wit"] + 1)) ** 2 / 100
    rs0, rsd = tile((2 + rs.integers(0, 7, N)) * D / 24), tile(3.0 * rs.integers(1, 5, N))
    hpmax = .8 * HPC[sty] * S["stamina"] + D
    hp, gm = hpmax.copy(), GH[c.surface][h["g"]]
    gut = 1 + 200 / np.sqrt(600 * S["guts"])
    use = lambda v, late: 20 * (v - B + 12) ** 2 / 144 * gm * (gut if late else 1.0)
    pos, v = np.zeros(W), np.full(W, 3.0)
    dash, done = np.ones(W, bool), np.zeros(W, bool)
    tfin = np.zeros(W)
    fired = np.zeros(st.shape, bool)
    tend = np.full(st.shape, -1.0)
    mT = mC = mA = np.zeros(W)
    spurt_at, spurt_v = np.full(W, -1.0), vls.copy()
    decided, full, empty = np.zeros(W, bool), np.zeros(W, bool), np.zeros(W, bool)
    down = np.zeros(W, bool)
    rushT = np.full(W, -1.0)
    slope = np.append(c.slope, np.zeros(400))
    t, nextsec = 0.0, 0.0
    hillr = rs.random((400, N))
    while not done.all() and t < 400:
        t += dt
        run = ~done & (t > delay)
        ip = np.minimum(pos.astype(int), D + 300)
        ph = np.where(pos < D / 6, 0, np.where(pos < D * 2 / 3, 1, 2))
        late = ph == 2
        sl = slope[ip]
        if len(st):
            trig = ~fired & (pos >= st) & run
            hit = trig.any(1)
            if hit.any():
                fired |= trig
                tend = np.where(trig, t + du, tend)
                rec = np.where(trig, eH, 0).sum(0)
                if rec.any():
                    hp = np.minimum(hpmax, hp + hpmax * rec)
                    decided &= ~((rec > 0) & late & (pos < spurt_at))
            on = tend >= t
            mT, mC, mA = (eT * on).sum(0), (eC * on).sum(0), (eA * on).sum(0)
        if t >= nextsec:         # zjazdy sprawdzane co sekundę
            r = tile(hillr[int(nextsec) % 400])
            down = (sl < 0) & np.where(down, r <= .8, r < S["wit"] * .0004)
            nextsec += 1
        down &= sl < 0
        start_rush = rush & (rushT < 0) & (pos >= rs0)
        rushT = np.where(start_rush, t + rsd, rushT)
        rushing = rushT >= t
        # decyzja o last spurcie
        nd = late & ~decided
        if nd.any():
            rem = np.maximum(0, D - 60 - pos)
            need = use(vls, True) * rem / vls
            ok = hp >= need
            bestT, bv, bp = np.full(W, np.inf), vls.copy(), np.full(W, float(D))
            b2 = bt[2]
            c2 = use(b2, True)
            for k in range(1, 60):
                sp = vls - .1 * k
                good = sp >= b2
                if not good.any():
                    break
                c1 = use(sp, True)
                den = b2 * c1 - c2 * sp
                dur = np.clip((b2 * hp - c2 * rem) / np.where(np.abs(den) < 1e-9, 1e-9, den), 0, rem / sp)
                at = D - (dur * sp + 60)
                tt = (at - pos) / b2 + (D - at) / sp
                bet = good & (tt < bestT)
                bestT, bv, bp = np.where(bet, tt, bestT), np.where(bet, sp, bv), np.where(bet, at, bp)
            spurt_v = np.where(nd, np.where(ok, vls, bv), spurt_v)
            spurt_at = np.where(nd, np.where(ok, -1.0, bp), spurt_at)
            full = np.where(nd, ok, full)
            decided |= nd
        has = hp > 0
        empty |= ~has & ~done & (pos < D - 60)
        spurting = late & (pos >= spurt_at)
        tv = np.where(ph == 0, bt[0], np.where(ph == 1, bt[1], bt[2])) + sec[np.minimum(24, (pos / (D / 24)).astype(int)), np.arange(W)]
        tv = np.where(spurting, spurt_v, tv) + mT
        tv = np.where(down, tv + .3 - sl * -.1, tv)
        tv = np.where((sl > 0), np.maximum(tv - sl * 200 / S["power"], vmin), tv)
        tv = np.where(has, tv, vmin)
        up = (sl > 0).astype(int)
        a0 = np.where(up == 1, np.choose(ph, acc[1]), np.choose(ph, acc[0])) + mA + np.where(dash, 24.0, 0)
        dec = np.where(~has, -1.2, np.choose(ph, [-1.2, -.8, -1.0]))
        cap = np.where(dash, np.minimum(tv, .85 * B), tv)
        nv = np.where(v > cap, np.maximum(cap, v + dec * dt), np.minimum(cap, v + a0 * dt))
        nv = np.where(~dash, np.maximum(nv, vmin), nv)
        dash &= nv < .85 * B - 1e-9
        vv = (v + nv) / 2 + mC
        mod = np.where(down, .4, 1.0) * np.where(rushing, 1.6, 1.0)
        hp = np.where(run, hp - np.where(late, use(v, True), use(v, False)) * mod * dt, hp)
        np2 = pos + vv * dt
        fin = run & (np2 >= D)
        tfin = np.where(fin, t - dt + (D - pos) / np.maximum(vv, 1), tfin)
        done |= fin
        pos, v = np.where(run, np2, pos), np.where(run, nv, v)
    r = lambda a: a.reshape(K, N)
    return r(tfin), r(full).mean(1), r(empty).mean(1)


def lengths(tref, t, c):
    """Różnica czasu -> długości (1 L = 2,5 m), dodatnie = szybciej niż punkt odniesienia."""
    return (tref - t).mean(-1) * (c.base * 1.17) / 2.5
