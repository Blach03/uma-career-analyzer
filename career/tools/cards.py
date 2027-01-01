"""Talia i dokładny (wektorowy) wzór na przyrosty z treningu w Grand Masters.

Wzór: floor( (baza + bonusy kart) * growth * PROD(friendship) * (1 + mood*(1+mood effect)) * (1 + training eff.) * (1 + 5% * osoby) )
a potem dodatek scenariusza: F + floor((baza + F) * %bogiń), gdzie F = płaski bonus z tokenów.
`selftest` porównuje to z każdym podglądem treningu, jaki pokazała gra.
"""
import numpy as np
from load import db, STATS

LV = [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]
FAC = STATS                                     # kolejność placówek: Speed, Stamina, Power, Guts, Wit
CMD_FAC = {101: 0, 105: 1, 102: 2, 103: 3, 106: 4}
# [placówka][poziom 1..6] = Speed, Stamina, Power, Guts, Wit, SP, energia; poziom 6 = czerwona bogini
BASE = np.array([
    [[10, 0, 3, 0, 0, 5, -19], [11, 0, 3, 0, 0, 5, -20], [12, 0, 3, 0, 0, 5, -21], [13, 0, 4, 0, 0, 5, -23], [14, 0, 5, 0, 0, 5, -25], [15, 0, 6, 0, 0, 5, -25]],
    [[0, 8, 0, 6, 0, 5, -20], [0, 9, 0, 6, 0, 5, -21], [0, 10, 0, 6, 0, 5, -22], [0, 11, 0, 7, 0, 5, -24], [0, 12, 0, 8, 0, 5, -26], [0, 13, 0, 9, 0, 5, -26]],
    [[0, 4, 9, 0, 0, 5, -20], [0, 4, 10, 0, 0, 5, -21], [0, 4, 11, 0, 0, 5, -22], [0, 5, 12, 0, 0, 5, -24], [0, 6, 13, 0, 0, 5, -26], [0, 7, 14, 0, 0, 5, -26]],
    [[2, 0, 3, 9, 0, 5, -20], [2, 0, 3, 10, 0, 5, -21], [2, 0, 3, 11, 0, 5, -22], [3, 0, 3, 12, 0, 5, -24], [3, 0, 4, 13, 0, 5, -26], [4, 0, 5, 14, 0, 5, -26]],
    [[2, 0, 0, 0, 8, 5, 5], [2, 0, 0, 0, 9, 5, 5], [2, 0, 0, 0, 10, 5, 5], [3, 0, 0, 0, 11, 5, 5], [4, 0, 0, 0, 12, 5, 5], [5, 0, 0, 0, 13, 5, 5]]], float)
FAIL_X0 = np.array([[52, 52.4, 52.8, 53.2, 53.6, 53.6], [50.7, 51.1, 51.5, 51.9, 52.3, 52.3], [51.6, 52, 52.4, 52.8, 53.2, 53.2],
                    [53.2, 53.6, 54, 54.4, 54.8, 54.8], [32, 32.1, 32.2, 32.3, 32.4, 32.4]])
TE = np.array([0, 5, 8, 11, 13, 15], float)      # % treningu za poziom bogini
EDISC = np.array([0, 10, 15, 18, 20, 23], float)
BLUE = np.array([0, 20, 25, 30, 33, 35], float)  # hinty i eventy po treningu, %
YEV = np.array([0, 10, 15, 20, 23, 25], float)   # siła eventów kart, %
# staty z hintu według typu karty: [Speed, Stamina, Power, Guts, Wit, SP]; identyczne we wszystkich zapisach
HINT_ST = np.array([[6, 0, 2, 0, 0, 0], [0, 6, 0, 2, 0, 0], [0, 2, 6, 0, 0, 0], [1, 0, 1, 6, 0, 0], [0, 0, 0, 0, 6, 5]], float)
HINT_X2 = {30019}                                 # [Urara's Day Off!] Haru Urara: przy niebieskiej podwójnie (13 na 13 razy)
YCH = np.array([0, 20, 40, 60, 80, 90], float)   # częstość eventów kart, %
STATBON = {3: 0, 4: 1, 5: 2, 6: 3, 7: 4, 30: 5}


def card_level(sid, exp):
    t = db()["card_exp"][str(db()["supports"][sid]["rarity"])]
    return max(i + 1 for i, e in enumerate(t) if e <= exp)


def eff_at(row, lv):
    pts = [(l, v) for l, v in zip(LV, row) if v >= 0]
    if not pts or lv < pts[0][0]:
        return 0
    for (a, x), (b, y) in zip(pts, pts[1:]):
        if a <= lv < b:
            return int(x + (y - x) * (lv - a) / (b - a))
    return pts[-1][1]


class Deck:
    def __init__(self, cards, growth, speed_skills=0):
        """cards = [(id, poziom)] w kolejności pozycji 1..6."""
        self.ids = [c for c, _ in cards]
        self.n = len(cards)
        self.S = [db()["supports"][c] for c in self.ids]
        self.growth = np.array(list(growth) + [0], float)
        self.type = np.array([CMD_FAC.get(s["cmd"], -1) for s in self.S])      # -1 = friend / group
        self.kind = [s["type"] for s in self.S]                                # 1 zwykła, 2 friend, 3 group
        self.group = next((i for i, s in enumerate(self.S) if s["type"] == 3), None)
        self.goddess = next((i for i, s in enumerate(self.S) if s["chara"] == 9040), None)
        self.speed_skills = speed_skills
        g = lambda i, t: self.e[i].get(t, 0)
        self.e, self.u, self.sp_u = [], [], []
        for (c, lv), s in zip(cards, self.S):
            self.e.append({int(t): eff_at(r, lv) for t, r in s["eff"].items()})
            u, sp = {}, []
            if s["uniq"] and lv >= s["uniq"]["lv"]:
                for t, *v in s["uniq"]["eff"]:
                    if t < 100:
                        u[t] = u.get(t, 0) + v[0]
                    else:
                        sp.append([t] + v)
            self.u.append(u)
            self.sp_u.append(sp)
        N = range(self.n)
        two = lambda t: np.array([g(i, t) + self.u[i].get(t, 0) for i in N], float)
        self.fr1 = np.array([(100 + g(i, 1)) * (100 + self.u[i].get(1, 0)) / 1e4 for i in N])
        self.mood, self.te, self.ecost, self.witrec = two(2), two(8), two(28), two(31)
        self.failp = np.array([(100 - g(i, 27)) * (100 - self.u[i].get(27, 0)) / 1e4 for i in N])
        self.bon = np.zeros((self.n, 6))
        for t, k in STATBON.items():
            self.bon[:, k] = two(t)
        self.bon[:, :5] += two(41)[:, None]
        self.race_bonus = float(two(15).sum())
        self.fan_bonus = float(two(16).sum())
        self.hintlv = two(17)
        self.hst = np.array([HINT_ST[self.type[i]] if self.kind[i] == 1 and 0 <= self.type[i] < 5 else np.zeros(6) for i in N])
        self.hst_blue = self.hst * np.array([2 if c in HINT_X2 else 1 for c, _ in cards])[:, None]
        self.hintp = np.array([(.025 + .05 * (100 + g(i, 18)) * (100 + self.u[i].get(18, 0)) / 1e4) if self.kind[i] == 1 else 0 for i in N])
        self.spec = np.array([100 * (100 + g(i, 19)) * (100 + self.u[i].get(19, 0)) / 1e4 if self.kind[i] == 1 else 100 for i in N])
        self.evrec = np.array([(100 + g(i, 25)) * (100 + self.u[i].get(25, 0)) / 1e4 for i in N])
        self.eveff = np.array([(100 + g(i, 26)) * (100 + self.u[i].get(26, 0)) / 1e4 for i in N])
        # szansa stanięcia: [karta][placówka 0-4, 5 = nieobecna]
        p = np.full((self.n, 6), 100.0)
        for i in N:
            if self.type[i] >= 0:
                p[i, self.type[i]] = self.spec[i]
                p[i, 5] = 50
        self.place = np.cumsum(p / p.sum(1, keepdims=True), 1)

    def gains(self, pos, bond, passion, energy, maxe, mood, lvl, red, yellow, F, glv, fcount=None, speed_skills=None, summer=False, xte=0.0, xred=0):
        """Wszystkie wejścia mają pierwszy wymiar M. pos[M,6] placówka (5 = brak); lvl[M,5] 1..5; F[M,6]; glv[M,3] = R,B,Y.
        Dyrektor i dziennikarka stojący na treningu nie dają +5% (sprawdzone na danych).
        Zwraca: przyrosty [M,5,6], energia [M,5], czy friendship [M,5], obecność [M,karta,5], czysta baza [M,5,6]."""
        M = len(energy)
        on = pos[:, :, None] == np.arange(5)[None, None, :]              # M,n,5
        own = self.type[None, :, None] == np.arange(5)[None, None, :]
        isg = np.array([k == 3 for k in self.kind])
        isn = np.array([k == 1 for k in self.kind])
        rb = own & (bond[:, :, None] >= 80) & isn[None, :, None] | (isg[None, :, None] & passion[:, None, None])
        rb = (rb | (yellow[:, None, None] & (isn | isg)[None, :, None])) & on
        fr = rb.any(1)                                                   # M,5
        shown = np.full((M, 5), 5) if summer else lvl
        L = np.where(red[:, None], 6, shown) - 1
        base = BASE[np.arange(5)[None, :], L]                            # M,5,7
        onf = on.astype(float)
        cnt = onf.sum(1)
        # efekty zależne od stanu
        te = np.broadcast_to(self.te[None, :, None], on.shape).astype(float).copy()
        md = np.broadcast_to(self.mood[None, :, None], on.shape).astype(float).copy()
        fb = np.ones(on.shape)
        ec = np.broadcast_to(self.ecost[None, :, None], on.shape).astype(float).copy()
        wr = np.broadcast_to(self.witrec[None, :], (M, self.n)).astype(float).copy()
        bon = np.broadcast_to(self.bon[None], (M, self.n, 6)).astype(float).copy()
        tot_bond = bond.sum(1)
        ntypes = len({(k, t) for k, t in zip(self.kind, self.type)})
        sk = self.speed_skills if speed_skills is None else speed_skills
        for i, us in enumerate(self.sp_u):
            for t, v0, v1, v2, v3, v4 in us:
                val, tgt = None, None
                if t == 101:
                    ok = bond[:, i] >= v0
                    for a, b in ((v1, v2), (v3, v4)):
                        if a:
                            self._apply(i, a, np.where(ok, b, 0)[:, None], te, md, fb, ec, wr, bon)
                    continue
                if t == 102:
                    val, tgt = np.where((bond[:, i] >= v0)[:, None] & (np.arange(5) != self.type[i])[None], v1, 0), 8
                elif t == 103:
                    val, tgt = np.full((M, 1), v1 if ntypes >= v0 else 0), 8
                elif t == 104:
                    val, tgt = np.full((M, 1), v1 * .6), 8                # fani: średnio 60% maksimum
                elif t == 106:
                    val, tgt = (np.minimum(v0, fcount[:, i]) if fcount is not None else np.zeros(M))[:, None] * v2, v1
                elif t == 107:
                    val, tgt = np.maximum(0, 15 - ((np.maximum(30, energy) - 30) * .15).astype(int))[:, None], v0
                elif t == 108:
                    val, tgt = np.minimum(v4, ((maxe - v1) * v2 / 100 + v3).astype(int))[:, None], v0
                elif t == 109:
                    val, tgt = (tot_bond // v1)[:, None], v0
                elif t == 110:
                    val, tgt = cnt * v1, v0
                elif t == 111:
                    val, tgt = np.minimum(5, shown) * v1, v0
                elif t == 113:
                    val, tgt = np.where(fr, v1, 0), v0
                elif t == 114:
                    val, tgt = (v2 - np.maximum(0, (100 - energy) // v1))[:, None], v0
                elif t == 116 and v0 == 1:
                    val, tgt = np.broadcast_to(np.minimum(sk, v3) * v2, (M,))[:, None], v1
                if tgt:
                    self._apply(i, tgt, val, te, md, fb, ec, wr, bon)
        fbon = np.where(rb, self.fr1[None, :, None] * fb, 1.0).prod(1)     # M,5
        mb = np.array([0, -.2, -.1, 0, .1, .2])[mood]                      # mood 1..5
        mf = 1 + mb[:, None] * (1 + (md * onf).sum(1) / 100)
        tf = 1 + (te * onf).sum(1) / 100
        nf = 1 + .05 * cnt
        b = base[:, :, :6]
        addb = np.einsum("mnf,mnk->mfk", onf, bon)
        raw = np.where(b > 0, (b + addb) * (1 + self.growth / 100)[None, None], 0) * (fbon * mf * tf * nf)[:, :, None]
        g0 = np.minimum(100, np.floor(raw + 2e-4))
        T = TE[glv].sum(1) + xte
        FF = F[:, None, :]
        g = np.where(b > 0, g0 + FF + np.floor((g0 + FF) * T[:, None, None] / 100 + 1e-9), 0)
        # energia
        e = base[:, :, 6].copy()
        wrec = (rb[:, :, 4] * wr).sum(1)
        cost = -e[:, :4]
        c2 = np.floor(cost * (100 - np.minimum(100, (ec * onf).sum(1)[:, :4])) / 100 + 1e-9)
        c2 = np.floor(c2 * (100 - EDISC[np.maximum(glv[:, 0], xred)][:, None]) / 100 + 1e-9)
        e[:, :4] = -c2
        e[:, 4] += wrec
        return g, e, fr, on, rb, L, g0

    @staticmethod
    def _apply(i, t, v, te, md, fb, ec, wr, bon):
        if t == 8:
            te[:, i] += v
        elif t == 2:
            md[:, i] += v
        elif t == 1:
            fb[:, i] *= 1 + v / 100
        elif t == 28:
            ec[:, i] += v
        elif t == 31:
            wr[:, i] += v[:, 0]
        elif t in STATBON:
            bon[:, i, STATBON[t]] += v[:, 0]
        elif t == 41:
            bon[:, i, :5] += v

    def fail(self, energy, L, on):
        """% porażki [M,5] (ułamek)."""
        x0 = FAIL_X0[np.arange(5)[None], L]
        e = energy[:, None]
        f = np.where(e >= x0, 0, np.ceil(np.round((100 - e) * (x0 - e) / 40, 6)))
        prot = np.where(on, self.failp[None, :, None], 1).prod(1)
        return np.clip(np.where(prot < 1, np.ceil(f * prot), f), 0, 99) / 100


def deck_of(car, d=None):
    """Talia z zapisu kariery; liczba skilli podnoszących prędkość z danego stanu (dla efektu typu 116)."""
    from load import _ci
    ci = _ci(d or car.snaps[-1][2])
    cs = sorted(ci["support_card_array"], key=lambda c: c["position"])
    return Deck([(c["support_card_id"], card_level(c["support_card_id"], c["exp"])) for c in cs], db()["cards"][ci["card_id"]]["growth"], speed_skill_count(ci))


def speed_skill_count(ci):
    D = db()["skills"]
    return sum(any(e[0] in (22, 27) for a in D[s["skill_id"]]["alts"] for e in a["eff"]) for s in ci["skill_array"] if s["skill_id"] in D)
