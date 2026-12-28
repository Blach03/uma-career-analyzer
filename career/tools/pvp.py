"""Ocena konia pod PvP: symulacja na torach, wartość skilli w długościach (L), najlepszy zakup za SP, rozkład statystyk."""
import atexit
from concurrent.futures import ProcessPoolExecutor
import race as Q, rating as R
from load import db, STATS, PL

DT = {1: "Sprint", 2: "Mile", 3: "Medium", 4: "Long"}


_pool = None


def pool(n):
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(n)
        atexit.register(_pool.shutdown)
    return _pool


def _job(a):
    """Jeden kawałek pracy: L wariantów względem punktu odniesienia (zawsze wariant 0)."""
    C, h, base, var, N, dst = a
    t, fu, _ = Q.simulate(C, h, base, var, N, dstat=dst)
    return [float(Q.lengths(t[0], t[k], C)) for k in range(1, len(var))], float(fu[0])


def _scan(a):
    C, ref, h, sk, N = a
    t0, _, _ = Q.simulate(C, ref, [], [[]], N)
    t, fu, em = Q.simulate(C, h, sk, [[]], N)
    return float(Q.lengths(t0[0], t[0], C)), float(fu[0]), float(em[0])


def main_style(apt, given=None):
    names = {v.lower(): k for k, v in Q.STYLE.items()}
    if given:
        k = next((v for n, v in names.items() if n.startswith(given.lower())), None)
        if not k:
            raise SystemExit("Styl: front / pace / late / end")
        return k
    return max((1, 2, 3, 4), key=lambda s: (apt[f"10{s}"], -s))


class Pvp:
    def __init__(self, car, cfg, style=None, ground=None):
        self.car, self.cfg = car, cfg["pvp"]
        self.stats, self.skills, self.score = car.final()
        self.apt = car.apt()
        self.style = main_style(self.apt, style)
        self.ground = ground
        self.N = self.cfg["samples"]

    def horse(self, C, stats=None, apt=None):
        return Q.horse(stats or self.stats, self.style, apt or self.apt, C, 2, self.ground, self.cfg["runners"], self.cfg["overcap_half"])

    def ref(self, C):
        r = dict(self.cfg["reference"])
        r["stamina"] = r["stamina"][str(C.dt)]
        return self.horse(C, r, {k: 7 for k in self.apt})

    def scan(self, n=40):
        """Wszystkie tory, na których koń ma co najmniej B w dystansie i nawierzchni: przewaga nad koniem odniesienia."""
        cs = []
        for T in Q.tracks():
            if str(T["id"]) in Q.courses():
                C = Q.Course(T)
                if self.apt[f"20{C.dt}"] >= 6 and self.apt["turf" if C.surface == 1 else "dirt"] >= 6:
                    cs.append(C)
        res = pool(self.cfg["workers"]).map(_scan, [(C, self.ref(C), self.horse(C), self.skills, n) for C in cs], chunksize=4)
        return sorted(((r[0], C, r[1], r[2]) for C, r in zip(cs, res)), key=lambda x: -x[0])

    def many(self, C, h, base, var, dst=None):
        """L każdego wariantu względem `base` – podzielone na procesy."""
        n = max(1, -(-len(var) // self.cfg["workers"]))
        jobs = [(C, h, base, [[]] + var[i:i + n], self.N, [{}] + dst[i:i + n] if dst else None) for i in range(0, len(var), n)]
        return [x for r in pool(self.cfg["workers"]).map(_job, jobs) for x in r[0]]

    def shop(self, C):
        """Wartość (L) każdego dostępnego skilla i najlepszy zestaw za budżet SP z końca kariery.

        Runda 1: skill dokładany do samego unikatu. Runda 2: skill przy reszcie najlepszego zestawu z rundy 1
        (dzięki temu np. druga regeneracja nie jest liczona jak pierwsza)."""
        D, S0, h = db()["skills"], R.Shop(self.car), self.horse(C)
        fixed = [i for i in S0.own if D[i]["rarity"] > 2]
        ids = sorted({i for o in S0.groups.values() for _, i in o if i} | {i for i in S0.own if i not in fixed}
                     | {e["skill"] for e in S0.evo} | {e["base"] for e in S0.evo})
        ebase = {e["skill"]: e["base"] for e in S0.evo}
        grp = lambda i: D[ebase.get(i, i)]["group"]
        val = {i: max(0.0, v) for i, v in zip(ids, self.many(C, h, fixed, [[i] for i in ids]))}
        cands = []
        for rnd in (1, 2, 3):
            S = R.Shop(self.car, value=lambda i, v=val: v.get(i, 0.0))
            best = S.solve()
            have = S.after(best["buy"])
            evo = S.evolved(have)
            sw = {e["base"]: e["skill"] for e in evo}
            kit = fixed + [sw.get(i, i) for i in have]
            cands.append((S, best, evo, kit, val))
            if rnd < 3:
                rest = {g: [k for k in kit if grp(k) != g] for g in {grp(i) for i in ids}}
                ks = list(rest)
                a = self.many(C, h, fixed, [[x for x in rest[g] if x not in fixed] for g in ks] + [[x for x in rest[grp(i)] if x not in fixed] + [i] for i in ids])
                bas = dict(zip(ks, a))
                val = {i: max(0.0, v - bas[grp(i)]) for i, v in zip(ids, a[len(ks):])}
        t, fu, _ = Q.simulate(C, h, [], [self.skills, fixed] + [c[3] for c in cands], self.N)
        L = [float(Q.lengths(t[0], t[k], C)) for k in range(len(t))]
        k = max(range(len(cands)), key=lambda i: L[2 + i])
        S, best, evo, kit, val = cands[k][0], cands[k][1], cands[k][2], cands[k][3], cands[-1][4]
        return {"val": val, "S": S, "best": best, "gain": L[2 + k], "full": (float(fu[0]), float(fu[2 + k])), "set": kit, "evo": evo,
                "skills_total": -L[1]}

    def stats_sens(self, C, d=50):
        """Ile L daje +50 każdej statystyki (na ekranie) i jaki rozkład tej samej puli punktów byłby najlepszy."""
        diff = lambda h, y: {k: v - h["S"][k] for k, v in self.horse(C, y)["S"].items()}
        h = self.horse(C)
        var = [diff(h, dict(self.stats, **{s: self.stats[s] + d})) for s in STATS]
        sens = dict(zip(STATS, self.many(C, h, self.skills, [[] for _ in var], var)))
        full = _job((C, h, self.skills, [[]], self.N, None))[1]
        cur, caps, tot, step = dict(self.stats), self.caps(), 0.0, 100
        for _ in range(12):
            h, moves = self.horse(C, cur), []
            for a in STATS:
                for b in STATS:
                    if a != b and R.raw_of(cur[a]) - step >= 200:
                        y = dict(cur, **{a: R.shown_of(R.raw_of(cur[a]) - step), b: R.shown_of(R.raw_of(cur[b]) + step)})
                        if y[b] <= caps[b]:
                            moves.append(y)
            g = self.many(C, h, self.skills, [[] for _ in moves], [diff(h, y) for y in moves])
            k = max(range(len(g)), key=lambda i: g[i])
            if g[k] < .03:
                if step == 50:
                    break
                step = 50
                continue
            tot += g[k]
            cur = moves[k]
        return sens, {s: round(v) for s, v in cur.items()}, tot, full

    def caps(self):
        c = self.car.snaps[-1][2]["single_mode_load_common"]["chara_info"]
        return {"speed": c.get("max_speed", 1500), "stamina": c.get("max_stamina", 1400), "power": c.get("max_power", 1500),
                "guts": c.get("max_guts", 1300), "wit": c.get("max_wiz", 1300)}

    def weights(self, C):
        """Wagi tur pod PvP: L za 1 SUROWY punkt (przyrosty ponad 1200 są o połowę mniejsze) i L za 1 SP."""
        sens, opt, gain, full = self.stats_sens(C)
        w = {s: max(0.0, v) / 50 * (.5 if self.stats[s] >= 1200 else 1) for s, v in sens.items()}
        sh = self.shop(C)
        more = sh["S"].solve(budget=sh["S"].budget + 200)
        less = sh["S"].solve(budget=max(0, sh["S"].budget - 200))
        return w, max(0.0, (more["value"] - less["value"]) / 400), sens, sh, opt, gain, full
