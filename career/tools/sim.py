"""Symulator kariery w Grand Masters: tysiące losowych przyszłości naraz (numpy), wspólne losy dla porównywanych opcji.

Czas idzie wspólnie dla wszystkich przebiegów, więc tura jest liczbą, a stan to tablice [M]. M = opcje x K przyszłości.
Kolory: 0 czerwona, 1 niebieska, 2 żółta. Typy: 0-4 staty, 5 SP.
Nic tu nie zna prawdziwej przyszłości: z góry wiadomo tylko to, co wie gracz (kalendarz celów, obóz letni, koniec roku).
"""
import json
import numpy as np
from load import ROOT, db, STATS
from cards import BASE, TE, EDISC, BLUE, YEV, YCH
from rating import SC
import raceodds as RO

SCF = np.array(SC, float)
SUMMER = {37, 38, 39, 40, 61, 62, 63, 64}
YEAR_END = {24: 1, 48: 2, 72: 3}
TRAIN, REST, OUT, GOUT, RACE, INF = range(5), 5, 6, 7, 8, 9      # indeksy akcji; GOUT = wyjście z boginią, INF = infirmary
NA = 10
PP_FAIL = np.array([0, -.02, -.04, .02])                  # zmiana szansy porażki: brak, Practice Perfect ○, ◎, Practice Poor (indeks -1)
MAIN = [(0, 2), (1, 3), (2, 1), (3, 0, 2), (4, 0)]       # staty dawane przez placówkę
TYPE_CDF = []
for m_ in MAIN:
    p_ = np.array([0.0] * 6)
    ins = set(m_) | {5}
    for k_ in range(6):
        p_[k_] = (.85 / 4 if k_ in ins else .15 / 2) if len(m_) == 3 else (.8 / 3 if k_ in ins else .2 / 3)
    TYPE_CDF.append(np.cumsum(p_ / p_.sum()))
TYPE_CDF = np.array(TYPE_CDF)
GOALS_STAT, GOAL_SP = 3, {100: 45, 200: 35, 300: 35}
DEAD_COST = 20000.0                                      # dla strategii: koszt zakończenia kariery przez brak fanów
INF_E, INF_P = 20, .85                                   # infirmary: energia i szansa wyleczenia
CLOCKS = 3                                               # ile razy można powtórzyć nieudany wyścig z celu

# parametry strategii używanej w losowanych przyszłościach (dobrane przez tools/tune.py, zapis w data/policy.json)
P0 = {"ve": 4.2, "vk": .55, "bond": 3.0, "gbond": 3.0, "hint": 24.0, "fpen": 90.0,
      "G": 190.0, "aR": 150.0, "aB": 170.0, "aY": 170.0, "kR": 2.2, "kB": 1.6, "kY": 1.2, "ye": 60.0,
      "s1": .55, "s5": .5, "sm": .06, "tok": 26.0, "typ": .9, "pas": 150.0, "unl": 60.0,
      "hold": 25.0, "holdR": 60.0, "out": 45.0, "mood": 45.0, "race": 0.0, "fan": 120.0,
      "secW": 10.0, "secH": 9.0, "secK": 300.0}               # secret event: ile tur wcześniej zbierać / trzymać czerwoną, wartość zachowania Godolphin


def load_policy():
    p = ROOT / "data" / "policy.json"
    d = dict(P0)
    if p.exists():
        d.update(json.loads(p.read_text(encoding="utf-8"))["params"])
    return d


class Env:
    """Wszystko, co stałe w danej karierze: talia, kalendarz, szanse, wagi."""

    def __init__(self, deck, mandatory, caps, odds, sp_rate=1.72, hint=24.0, policy=None, off=()):
        self.d, self.mand, self.caps, self.o = deck, mandatory, np.array(caps, float), odds
        self.races, self.proj, self.mr, self.fg, self.gmax = {}, {}, {}, [], {}     # wypełnia raceodds.attach
        self.sec = None                                      # secret event tego konia (data/secret_events.json), też z attach
        self.sp_rate, self.hint = sp_rate, hint
        self.p = policy or load_policy()
        self.off = set(off)                                  # wyłączone składniki bogiń (do rozbicia wartości)
        self.w = np.full(5, 4.6)
        self.rb = 1 + deck.race_bonus / 100
        self.g = deck.goddess                                # pozycja karty Progenitors albo None
        self.nchain = sum((3 if s["rarity"] == 3 else 2) for i, s in enumerate(deck.S) if deck.kind[i] == 1) + 5
        self.norm = np.array([i for i in range(deck.n) if deck.kind[i] == 1])
        self.free = {t: t not in mandatory for t in range(1, 80)}
        self.last = 78
        self.goal = None                                     # tryb PvP: cele {"sta", "pow", "wit", "sp"} i "k" = mnożnik ceny SP; None = sama ocena
        self.w0 = self.traj = None                           # tryb PvP: wagi z samej oceny i przewidywany przebieg statystyk i SP [80,6]
        self.spr = sp_rate                                   # typowa cena 1 SP dla strategii (w trybie PvP z karą za brak do celu)
        self.plan = None                                     # eksperyment: (tura, program) = przed tą turą bez wyścigów, w niej ten wyścig
        self.ghost = None                                    # eksperyment: (od, do, dodatkowy % treningu, poziom pasywów R, B, Y)
        self.force = None                                    # eksperyment: kolejne boginie z góry, np. (0, 1, 2)

    def gh(self, t):
        g = self.ghost
        return g[2:] if g and g[0] <= t <= g[1] else (0.0, 0, 0, 0)

    def free_ahead(self, t, n):
        return sum(self.free.get(x, False) for x in range(t + 1, t + 1 + n) if x <= 77)


def init(env, M):
    d = env.d
    z = lambda *s: np.zeros((M,) + s)
    s = {"S": z(5) + 100, "sp": z() + 120, "hv": z(), "E": z() + 100, "mE": z() + 100, "mood": np.full(M, 3), "bond": z(d.n) + 20,
         "pts": z(5), "n": np.zeros(M, int), "col": np.full((M, 8), -1), "typ": np.zeros((M, 8), int), "c1c": np.full((M, 4), -1),
         "c1t": np.zeros((M, 4), int), "F": z(6), "wis": np.full(M, -1), "glv": np.zeros((M, 3), int), "act": np.full(M, -1),
         "pas": np.zeros(M, int), "unl": np.zeros(M, bool), "met": np.zeros(M, bool), "outs": np.zeros((M, 3), bool), "fin": np.zeros(M, int),
         "charm": np.zeros(M, bool), "fans": z() + 1, "dead": np.zeros(M, bool), "dv": z(), "chain": np.full(M, env.nchain), "fc": z(d.n), "races": np.zeros(M, int),
         "hc": z(d.n), "pos": np.full((M, d.n), 5), "hintc": np.zeros((M, d.n), bool), "oc": np.zeros((M, NA), int), "ot": np.zeros((M, NA), int), "ok": np.ones((M, NA), int),
         "pp": np.zeros(M, int)}                             # -1 Practice Poor, 1 Practice Perfect ○, 2 ◎
    for k in STAT_KEYS:
        s[k] = z()
    s["known"] = False
    return s


STAT_KEYS = ("k_rest", "k_race", "k_fail", "k_fr", "k_god", "k_pas", "k_tr", "k_hint", "k_dead", "k_win", "k_sec", "k_cure", "k_secr")


def take(s, idx):
    return {k: v if k == "known" else v[idx].copy() for k, v in s.items()}


def add_stats(env, s, g):
    """g [M,5] surowe punkty; powyżej 1200 połowa, z limitem."""
    x = s["S"]
    raw = np.where(x > 1200, 1200 + (x - 1200) * 2, x) + g
    s["S"] = np.minimum(env.caps, np.maximum(1, np.where(raw > 1200, 1200 + (raw - 1200) / 2, raw)))


def add_all(env, s, v, m=None):
    g = np.broadcast_to(np.asarray(v, float).reshape(-1, 1) if np.ndim(v) else np.full((1, 1), v), (len(s["E"]), 5))
    add_stats(env, s, g if m is None else g * m[:, None])


def add_random(env, s, u, amount, k=1):
    """+amount do k losowych statystyk; u [M,5] losowe."""
    r = u.argsort(1).argsort(1)
    add_stats(env, s, (r < np.asarray(k).reshape(-1, 1)) * np.asarray(amount, float).reshape(-1, 1))


def energy(s, v):
    s["E"] = np.clip(s["E"] + v, 0, s["mE"])


# tryb PvP: ile „punktów” kosztuje 1 brakujący punkt statystyki na koniec
STA_NEAR, STA_FAR, STA_TOL = 12.0, 30.0, 50               # do 50 poniżej celu łagodnie, dalej ostro
POW_LOW, POW_MID, POW_TOP = 8.0, .5, 1201                 # poniżej celu Power; między celem a 1201 mały dodatek
# Wit i SP: kara za kolejny brakujący punkt rośnie liniowo z odległością od celu (A + B * brak, najwyżej do braku MAX), powyżej celu 0
WIT_A, WIT_B, WIT_MAX = 3.0, .06, 400
SP_A, SP_B, SP_MAX = .5, .015, 400
PROJ_SD = 60.0                                            # niepewność prognozy końcowej statystyki
SP_TURN, SP_END = 2.7, 50                                 # drobne SP, których symulator nie rozpisuje (eventy kart, Fan Letter, po finale); z 6 zapisanych karier


def ramp(d, a, b, top):
    """Kara za brak d: im dalej od celu, tym droższy każdy kolejny punkt."""
    d = np.maximum(0, d)
    x = np.minimum(d, top)
    return a * x + b * x * x / 2 + (a + b * top) * (d - x)


def goal_parts(g, S, sp):
    """Kary trybu PvP osobno (wartości <= 0; Power ma też mały dodatek powyżej celu)."""
    st, pw = S[:, 1], S[:, 2]
    d = np.maximum(0, g["sta"] - st)
    return {"sta": -STA_NEAR * np.minimum(d, STA_TOL) - STA_FAR * np.maximum(0, d - STA_TOL),
            "pow": -POW_LOW * np.maximum(0, g["pow"] - pw) + POW_MID * (np.clip(pw, g["pow"], max(POW_TOP, g["pow"])) - g["pow"]),
            "wit": -ramp(g["wit"] - S[:, 4], WIT_A, WIT_B, WIT_MAX), "sp": -ramp(g["sp"] - sp, SP_A, SP_B, SP_MAX)}


def goal_value(g, S, sp):
    """Dodatek trybu PvP do oceny: kary za brak Staminy, Power, Wit i SP względem celów."""
    return sum(goal_parts(g, S, sp).values())


def goal_met(g, S, sp):
    """Czy cele są spełnione z tolerancją STA_TOL: {cel: [M]} i „all”."""
    x = {k: v >= g[k] - STA_TOL for k, v in (("sta", S[:, 1]), ("pow", S[:, 2]), ("wit", S[:, 4]), ("sp", sp))}
    x["all"] = x["sta"] & x["pow"] & x["wit"] & x["sp"]
    return x


def goal_weights(env, s, t):
    """Dodatkowa waga 1 punktu statystyk i SP [M,6] przy prognozie końca: obecny stan + typowy dalszy przyrost."""
    g, S = env.goal, s["S"]
    F = np.column_stack([S, s["sp"]]) + (env.traj[-1] - env.traj[min(t, len(env.traj) - 1)])[None]
    h = PROJ_SD * .55
    below = lambda x, y: 1 / (1 + np.exp(np.clip((x - y) / h, -40, 40)))
    def slope(x, y, a, b, top):                          # średnie nachylenie `ramp` przy niepewnej prognozie
        d = h * np.logaddexp(0, (y - x) / h)
        return a * below(x, y) + b * np.minimum(d, top)
    x = np.zeros_like(F)
    far = below(F[:, 1], g["sta"] - STA_TOL)
    x[:, 1] = STA_FAR * far + STA_NEAR * (below(F[:, 1], g["sta"]) - far)
    lo = below(F[:, 2], g["pow"])
    x[:, 2] = POW_LOW * lo + POW_MID * (below(F[:, 2], max(POW_TOP, g["pow"])) - lo)
    x[:, 4] = slope(F[:, 4], g["wit"], WIT_A, WIT_B, WIT_MAX)
    x[:, :5] *= np.where(S > 1200, .5, 1)
    x[:, 5] = slope(F[:, 5], g["sp"], SP_A, SP_B, SP_MAX)
    return x


def pure_score(env, s):
    """Sama ocena, bez celów PvP i z normalną ceną SP."""
    k = env.goal["k"] if env.goal else 1
    return np.interp(s["S"], np.arange(len(SCF)), SCF).sum(1) + (s["sp"] * env.sp_rate + s["hv"] * env.hint) / k


def score(env, s):
    v = np.interp(s["S"], np.arange(len(SCF)), SCF).sum(1)
    if env.goal:
        v = v + goal_value(env.goal, s["S"], s["sp"])
    return np.where(s["dead"], s["dv"], v + s["sp"] * env.sp_rate + s["hv"] * env.hint)


def kill(env, s, m):
    """Niespełniony cel kończy karierę: ocena zostaje taka, jaka jest teraz."""
    m = m & ~s["dead"]
    if m.any():
        s["dv"] = np.where(m, score(env, s), s["dv"])
        s["dead"] = s["dead"] | m
        s["k_dead"] += m


def secret_value(env, t):
    """(ile daje czerwona bogini na wyścigu z secret eventem, ile daje wyleczenie statusu przed nim) – tylko do sterowania strategią."""
    x = env.sec
    if not x or t > x["turn"]:
        return 0.0, 40.0 * max(0, 78 - t) / 24
    a, b, w = x["wyleczone"], x["niewyleczone"], env.w.sum()
    return (.35 * env.rb * x["p"] * (a["st"] * w + a["sp"] * env.spr),
            env.rb * x["p"] * ((a["st"] - b["st"]) * w + (a["sp"] - b["sp"]) * env.spr) + 60)


# ---------------------------------------------------------------- tokeny
def add_token(env, s, m, col, typ, ur, tie):
    """Dokłada jeden fragment tam, gdzie m. ur [M,3] losy typów kryształów, tie [M] rozstrzyga remis bogini."""
    m = m & (s["n"] < 8) & (s["wis"] < 0) & (s["act"] < 0)
    i = np.nonzero(m)[0]
    if not len(i):
        return
    n = s["n"][i]
    c, t = col[i], typ[i]
    s["col"][i, n], s["typ"][i, n] = c, t
    s["F"][i, t] += 1
    s["pts"][i[t < 5], t[t < 5]] += 3
    s["n"][i] = n + 1
    j = i[(n + 1) % 2 == 0]
    if len(j):
        n = s["n"][j]
        a, b = s["col"][j, n - 2], s["col"][j, n - 1]
        ct = np.where(ur[j, 0] < .8, s["typ"][j, n - 2], s["typ"][j, n - 1])
        s["F"][j, ct] += np.where(a == b, 2, 3)
        q = n // 2 - 1
        s["c1c"][j, q], s["c1t"][j, q] = a, ct
        h = j[n % 4 == 0]
        if len(h):
            q = s["n"][h] // 2 - 1
            a, b = s["c1c"][h, q - 1], s["c1c"][h, q]
            ct = np.where(ur[h, 1] < .8, s["c1t"][h, q - 1], s["c1t"][h, q])
            s["F"][h, ct] += np.where(a == b, 2, 3)
        f = j[s["n"][j] == 8]
        if len(f):
            s["wis"][f] = decide(s["col"][f], tie[f])
            if env.force:
                q = s["k_god"][f].astype(int)
                s["wis"][f] = np.where(q < len(env.force), np.array(list(env.force) + [0])[np.minimum(q, len(env.force))], s["wis"][f])


def decide(col, tie):
    a, b = col[:, 0], col[:, 4]
    na, nb = (col == a[:, None]).sum(1), (col == b[:, None]).sum(1)
    return np.where(na > nb, a, np.where(nb > na, b, np.where(tie < .5, a, b)))


def goddess_values(env, s, t):
    """Przybliżona wartość wchłonięcia każdej bogini [M,3] – tylko do sterowania strategią."""
    p, lv = env.p, s["glv"]
    nx = np.minimum(5, lv + 1)
    rem = max(0, sum(env.free.get(x, False) for x in range(t + 1, 78)))
    dT = (TE[nx] - TE[lv]) / 100 * p["G"] * rem
    k = np.stack([(EDISC[nx[:, 0]] - EDISC[lv[:, 0]]) / 100 * 14 * rem * p["kR"], (BLUE[nx[:, 1]] - BLUE[lv[:, 1]]) / 100 * rem * 10 * p["kB"],
                  (YCH[nx[:, 2]] - YCH[lv[:, 2]]) / 100 * rem * 10 * p["kY"]], 1)
    a = np.array([p["aR"], p["aB"], p["aY"]])
    v = dT + k + a
    for y, q in YEAR_END.items():
        if y >= t:
            v = v + np.where(lv + 1 == q, p["ye"], 0)
    if t >= 72:                                                  # ostatni cykl: liczy się finał (+35% dla czerwonej, poziom 4 na T77)
        v[:, 0] += 90
    if env.sec and 0 < env.sec["turn"] - t <= p["secW"]:          # ta plansza zdąży na wyścig z secret eventem
        v[:, 0] += secret_value(env, t)[0]
    return v


def token_util(env, s, t, vg, col, typ, cnt):
    """Przybliżona wartość tokenów opcji [M,O]."""
    p = env.p
    n = s["n"][:, None]
    c = np.take_along_axis(vg, col, 1) - vg.mean(1, keepdims=True)
    left = np.minimum(8 - n, cnt)
    slot = np.where((n == 0) | (n + left > 4) & (n <= 4), np.where(n == 0, p["s1"], p["s5"]), p["sm"])
    # liczebność ma znaczenie tylko, gdy sloty 1 i 5 są różne
    ty = np.where(typ < 5, np.append(env.w, 0)[typ] * .55, env.spr * .9) * p["typ"] * np.maximum(1, (8 - n) * .75)
    v = c * slot + left * (p["tok"] + ty)
    ok = (s["n"] < 8) & (s["wis"] < 0) & (s["act"] < 0)
    if t < 3 or t >= 78:
        return np.zeros(col.shape)
    return np.where(ok[:, None], v, 0) * min(1, (78 - t) / 8)


# ---------------------------------------------------------------- początek tury: eventy i nowe oferty
def begin(env, s, t, R):
    d, o, M = env.d, env.o, len(s["E"])
    sm = t in SUMMER
    gh = env.gh(t)
    if env.goal:
        s["sp"] += SP_TURN
    # eventy kart
    if not sm and t < 74:
        y = np.maximum(s["glv"][:, 2], gh[3])
        off = "Yevent" in env.off
        ch = 0 if off else YCH[y]
        m = (R["ev"][:, 0] < o["chain_rate"] * (1 + ch / 100)) & (s["chain"] > 0)
        s["chain"] = s["chain"] - m
        k = 1 + (0 if off else YEV[y]) / 100
        c = env.norm[(R["ev"][:, 1] * len(env.norm)).astype(int)]
        g = np.zeros((M, 5))
        tp = np.where(R["ev"][:, 2] < .5, np.maximum(0, d.type[c]), (R["ev"][:, 3] * 5).astype(int))
        g[np.arange(M), tp] = 11.5 * k * m
        add_stats(env, s, g)
        energy(s, m * (R["ev"][:, 4] < .42) * 10 * k)
        s["mood"] = np.minimum(5, s["mood"] + (m & (R["ev"][:, 5] < .25)))
        s["hv"] += m * .35
        s["bond"][np.arange(M), c] = np.minimum(100, s["bond"][np.arange(M), c] + 6 * m)
        # eventy konia
        m = R["ev"][:, 6] < o["chara_rate"]
        g = np.zeros((M, 5))
        g[np.arange(M), (R["ev"][:, 7] * 5).astype(int)] = 10 * m
        add_stats(env, s, g)
        s["mood"] = np.maximum(1, s["mood"] - (R["ev"][:, 8] < o["mood_down"]))
    if env.g is not None:
        b = s["bond"][:, env.g]
        m = s["met"] & ~s["unl"] & (R["ev"][:, 9] < np.where(b >= 60, o["unlock_high"], o["unlock_low"])) & (t not in env.mand) & (not sm)
        if m.any():
            add_all(env, s, 5 * d.eveff[env.g], m)
            s["sp"] += m * 11
            s["bond"][:, env.g] = np.minimum(100, b + 5 * m)
            s["unl"] |= m
            start_passion(s, m, R["plen"], o)
    if t == 25:
        low = s["E"] <= s["mE"] - 20
        energy(s, low * 20)
        s["sp"] += ~low * 20
        if env.g is not None:
            energy(s, s["unl"] * 15 * d.evrec[env.g])
            s["sp"] += s["unl"] * 33
            s["hv"] += s["unl"] * 4
    if t == 49:
        low = s["E"] <= 45
        energy(s, low * 30)
        add_all(env, s, 8, ~low)
        energy(s, 20)
        s["mood"] = np.minimum(5, s["mood"] + 1)
        add_all(env, s, 5)
    if t in (41, 65):
        add_random(env, s, R["any"], 5, np.full(M, 3))
    if env.sec and t == env.sec["status"]["tura"]:                # pewny zły status (Practice Poor) i spadek nastroju
        s["pp"][:] = -1
        s["mood"] = np.maximum(1, s["mood"] + env.sec["status"]["mood"])
    if t in (31, 55):
        add_all(env, s, 16)
    if t in env.mand:
        s["pos"][:] = 5
    else:
        s["pos"] = (R["pos"][:, :, None] > d.place[None]).sum(2)
    if env.g is not None and t < 3:
        s["pos"][:, env.g] = 5
    bl = 0 if "Bhint" in env.off else BLUE[np.maximum(s["glv"][:, 1], gh[2])]
    s["hintc"] = (R["hint"] < d.hintp[None] * (1 + np.asarray(bl) / 100)[..., None]) & (s["pos"] < 5)
    # tokeny: 5 treningów = kolory 2+2+1, odpoczynek / wyjście / wyścig = każdy inny kolor
    s["oc"][:, :5] = R["col5"]
    s["oc"][:, 5:7], s["oc"][:, 7], s["oc"][:, 8] = R["col3"][:, :2], R["col3"][:, 1], R["col3"][:, 2]
    s["ot"][:, :5] = (R["typ5"][:, :, None] > TYPE_CDF[None]).sum(2)
    ty = (R["typ3"] * 6).astype(int)
    s["ot"][:, 5:7], s["ot"][:, 7], s["ot"][:, 8] = ty[:, :2], ty[:, 1], ty[:, 2]
    dbl = 1 + (R["dbl"][:, :3] < o["double_idle"])
    s["ok"][:, 5:7], s["ok"][:, 7], s["ok"][:, 8] = dbl[:, :2], dbl[:, 1], dbl[:, 2]
    s["ok"][:, 4] = np.where(R["dbl"][:, 3] < o["double_wit"], 2, 1)
    s["ok"][:, INF] = 0                                          # nie wiadomo, czy infirmary daje fragment; przyjęte: nie
    s["known"] = False


def start_passion(s, m, u, o):
    d = 3 + (u[:, None] > o["_plen"][None]).sum(1)
    s["pas"] = np.where(m & (s["pas"] <= 0), d, s["pas"])
    s["k_pas"] += m


# ---------------------------------------------------------------- wartości opcji dla strategii
def VE(env, s, e, t):
    p = env.p
    e = np.clip(e, 0, s["mE"] if np.ndim(e) == 1 else s["mE"][:, None])
    k = min(1.0, max(0.0, (77 - t) / 3))
    return p["ve"] * k * (np.minimum(e, 60) + p["vk"] * np.maximum(0, e - 60))


def evaluate(env, s, t, act):
    """Wartości dla strategii [M,9] przy bogini `act` (-1 = żadna) użytej w tej turze. Zwraca (util, pakiet do wykonania)."""
    d, p, M = env.d, env.p, len(s["E"])
    sm = t in SUMMER
    red, blue, yel = act == 0, act == 1, act == 2
    glv = s["glv"].copy()
    ii = np.nonzero(act >= 0)[0]
    glv[ii, act[ii]] = np.minimum(5, glv[ii, act[ii]] + 1)
    gh = env.gh(t)
    E = np.where(red, np.minimum(s["mE"], s["E"] + (0 if "Renergy50" in env.off else 50)), s["E"])
    mood = np.where(red, 5, s["mood"])
    lvl = np.minimum(5, 1 + (s["pts"] // 30)).astype(int)
    pas = s["pas"] > 0
    g, e, fr, on, rb, L, _ = d.gains(s["pos"], s["bond"], pas, E, s["mE"], mood, lvl, red, yel, s["F"], glv, fcount=s["fc"], summer=sm, xte=gh[0], xred=gh[1])
    f = np.clip(d.fail(E, L, on) + PP_FAIL[s["pp"]][:, None], 0, 1)
    red_sec, cure = secret_value(env, t)
    vg = goddess_values(env, s, t)
    if env.traj is None:
        ww, sr = env.w[None], np.full(M, env.sp_rate)
    else:                                                        # tryb PvP: każda przyszłość ma własne braki do celów
        x = goal_weights(env, s, t)
        ww, sr = env.w0[None] + x[:, :5], env.sp_rate + x[:, 5]
    ws = np.where(s["S"] >= env.caps, 0, ww)
    val = (g[:, :, :5] * ws[:, None]).sum(2) + g[:, :, 5] * sr[:, None]
    onf = on.astype(float)
    # bond i hinty
    ch = np.where(s["charm"], 2, 0)[:, None]
    b = s["bond"]
    nrm = np.array([k == 1 for k in d.kind])
    inc = np.where(nrm[None], np.clip(80 - b, 0, 7 + ch), 0)
    left = max(0, (72 - t) / 72)
    bv = (onf * inc[:, :, None]).sum(1) * p["bond"] * left
    h = (s["hintc"] | (blue[:, None] & nrm[None])) & (s["pos"] < 5)
    nh = (onf * h[:, :, None]).sum(1)
    hv = np.where(blue[:, None], nh * 1.3 + (nh > 0) * 2, (nh > 0) * 2.0) * p["hint"]
    hv = hv + np.where(blue[:, None], nh * (20 * sr[:, None] + 8 * 4.6), 0)
    v = val + bv + hv
    col, typ, cnt = s["oc"], s["ot"], s["ok"].copy()
    if not s["known"]:
        cnt[:, :4] = np.where(fr[:, :4], 2, 1)
        cnt[:, 4] = np.where(fr[:, 4], s["ok"][:, 4], 1)
    tk = token_util(env, s, t, vg, col, typ, cnt) * (act < 0)[:, None]
    if t < 3:
        cnt[:] = 0
    v = v + tk[:, :5]
    if env.g is not None and t >= 3:
        gx = onf[:, env.g]
        pe = event_p(env, glv, act, s["pas"], gh[2])
        fa = env.free_ahead(t, 2) / 2
        pv = np.where(s["unl"] & ~pas, p["pas"] * fa, 0) + 30
        fst = np.where(s["met"], 0, p["unl"])
        gb = np.clip(60 - s["bond"][:, env.g], 0, 4 + ch[:, 0]) * p["gbond"] * (~s["unl"]) * left
        v = v + gx * (np.where(s["met"], pe * pv, 0) + fst + gb)[:, None]
    U = np.full((M, NA), -1e9)
    rk = np.zeros(M, int)
    base = VE(env, s, E, t)[:, None]
    U[:, :5] = (1 - f) * v - f * (p["fpen"] * np.where(f >= .3, 2.2, 1)) + (1 - f) * VE(env, s, E[:, None] + e, t) + f * base - base
    U[:, 4] = v[:, 4] * (1 - f[:, 4]) - f[:, 4] * p["fpen"] * .5 + VE(env, s, E + e[:, 4], t) - base[:, 0]
    if t in env.mand:
        U[:] = -1e9
        U[:, RACE] = 0
    else:
        md = np.where(mood < 5, p["mood"] * min(1, (77 - t) / 6), 0)
        md2 = np.where(mood < 4, 1.6, 1) * md
        if sm:
            U[:, REST] = VE(env, s, E + 40, t) - base[:, 0] + md + tk[:, REST]
        else:
            r = env.o["rest"]
            U[:, REST] = sum(q * VE(env, s, E + x, t) for q, x in ((r["70"], 70), (r["50"], 50), (r["30"] + r["30bad"], 30))) - base[:, 0] + tk[:, REST]
            U[:, OUT] = VE(env, s, E + 8, t) - base[:, 0] + md2 + tk[:, OUT]
            if env.g is not None:
                left_o = ~s["outs"].all(1) | (s["fin"] < 2)
                av = s["unl"] & left_o & (s["pas"] <= 9)
                x = np.where(~s["outs"][:, 1:].all(1), 32, 45)
                U[:, GOUT] = np.where(av, VE(env, s, E + x, t) - base[:, 0] + md + 24 * 4.6 + 2 * p["hint"] - p["out"] * max(0, (60 - t) / 60) + tk[:, GOUT], -1e9)
                gl = ~s["outs"][:, 1]                                # Godolphin leczy wszystkie złe statusy
                U[:, GOUT] += np.where(gl & (s["pp"] < 0), cure, 0)
                if env.sec and t < env.sec["status"]["tura"]:        # zachowaj ją, aż przyjdzie Practice Poor
                    U[:, GOUT] -= np.where(gl & s["outs"][:, 0] & s["outs"][:, 2], p["secK"], 0)
            U[:, INF] = np.where(s["pp"] < 0, VE(env, s, E + INF_E, t) - base[:, 0] + INF_P * cure, -1e9)
        if env.races.get(t):
            D, L = RO.deficit(env, s["fans"], t)
            short = D > 0
            q, n = RO.later(env, s["fans"], D, L, t) if short.any() else (0, 0)
            V = []
            for r in env.races[t]:
                c = r.at(s["S"], mood)
                st, sp, en, _ = r.expect(c)
                x = (st * env.rb * 4.6 + sp * env.rb * sr) * np.where(red, 1.35, 1) + VE(env, s, E + en, t) - base[:, 0]
                if short.any():
                    x = x + np.where(short, r.reach(c, D) * (DEAD_COST * q + p["fan"] / np.sqrt(np.maximum(1, n))), 0)
                if env.plan and t <= env.plan[0]:
                    x = np.full(M, 1e8 if (t, r.pid) == env.plan else -1e9)
                V.append(np.where(s["fans"] >= r.need, x, -1e9))
            V = np.stack(V, 1)
            rk = V.argmax(1)
            U[:, RACE] = V.max(1) + p["race"] + tk[:, RACE] - 40 * (s["races"] >= 2)
    return U, dict(rk=rk, g=g, e=e, fr=fr, on=on, f=f, E=E, mood=mood, glv=glv, cnt=cnt, vg=vg, h=h, nh=nh)


def event_p(env, glv, act, pas, gb=0):
    """Szansa eventu bogini po wspólnym treningu: baza x (1 + niebieska%); pewny przy Pure Passion albo świeżo użytej niebieskiej."""
    bl = 0 if "Bevent" in env.off else BLUE[np.maximum(glv[:, 1], gb)]
    p = env.o["goddess_event"] * (1 + np.asarray(bl) / 100)
    return np.where((pas > 0) | (act == 1), 1.0, np.minimum(1, p))


def choose(env, s, t):
    """Decyzja strategii: czy użyć bogini i co kliknąć."""
    M = len(s["E"])
    none = np.full(M, -1)
    U0, P0_ = evaluate(env, s, t, none)
    a0 = U0.argmax(1)
    pend = s["wis"] >= 0
    if not pend.any():
        return a0, none, P0_, U0
    i = np.nonzero(pend)[0]
    sub = take(s, i)
    U1, P1 = evaluate(env, sub, t, sub["wis"])
    a1 = U1.argmax(1)
    p = env.p
    w = sub["wis"]
    ye = [y for y in YEAR_END if y >= t] + [78]
    if t == 78:
        use = np.ones(len(i), bool)
    else:
        gain = U1.max(1) - U0[i].max(1)
        eg = VE(env, sub, np.minimum(sub["mE"], sub["E"] + 50), t) - VE(env, sub, sub["E"], t)
        gain = gain + np.where(w == 0, eg, 0)
        if t in env.mand:
            gain = np.where(w == 0, eg + (120 if t in YEAR_END else 20) + (secret_value(env, t)[0] if env.sec and t == env.sec["turn"] else 0), 0)
        d = ye[0] - t
        need = np.where(w == 0, {0: -999, 1: p["holdR"] * 2, 2: p["holdR"] * 1.4}.get(d, p["holdR"]), p["hold"])
        if env.sec and 0 < env.sec["turn"] - t <= p["secH"]:          # czerwona czeka na wyścig z secret eventem
            need = np.where(w == 0, need + secret_value(env, t)[0], need)
        if t in YEAR_END:                                        # pierwszy poziom na koniec roku daje dodatek
            need = np.where(sub["glv"][np.arange(len(i)), w] + 1 == YEAR_END[t], need - 80, need)
        if t >= 75:
            need = np.where(w == 0, 9e9, -9e9)                   # czerwona czeka na finał (+35%), reszta od razu
            if t == 77:
                need = np.where((sub["glv"][np.arange(len(i)), w] == 3) & (sub["glv"].max(1) == 3), -9e9, need)
        use = gain > need
    act, a = none.copy(), a0.copy()
    j = i[use]
    act[j] = w[use]
    a[j] = a1[use]
    for k in P0_:
        P0_[k][j] = P1[k][use]
    U0[j] = U1[use]
    return a, act, P0_, U0


# ---------------------------------------------------------------- wykonanie tury
def step(env, s, t, a, act, P, R, gsel=None, evcol=None):
    """Wykonuje akcje a [M] z boginią act [M]. gsel = wymuszony wybór wyjścia (0-2 bogini, 3 finałowe), evcol = kolor z eventu."""
    d, o, M = env.d, env.o, len(s["E"])
    ix = np.arange(M)
    u = act >= 0
    s["act"] = act.copy()
    s["glv"], s["E"], s["mood"] = P["glv"], P["E"].astype(float), P["mood"]
    s["wis"] = np.where(u, -1, s["wis"])
    s["k_god"] += u
    red35 = np.where((act == 0) & ("Rrace" not in env.off), 1.35, 1)
    tr = a < 5
    fa = np.minimum(a, 4)
    f = P["f"][ix, fa]
    fail = tr & (R["fail"] < f)
    good = tr & ~fail
    # trening
    g = P["g"][ix, fa] * good[:, None]
    add_stats(env, s, g[:, :5])
    s["sp"] += g[:, 5]
    energy(s, np.where(good | (fail & (a == 4)), P["e"][ix, fa], 0))
    bad = fail & (a != 4)
    big = bad & (f >= .3)
    ls = np.zeros((M, 5))
    ls[ix, fa] = np.where(big, -10, np.where(bad, -5, 0))
    add_stats(env, s, ls)
    add_random(env, s, R["any"], -10 * big, np.full(M, 2))
    energy(s, big * 10)
    s["mood"] = np.maximum(1, s["mood"] - bad - big)
    s["k_fail"] += fail
    s["k_tr"] += tr
    s["k_fr"] += good & P["fr"][ix, fa]
    s["pts"][ix, fa] += 5 * good
    on = P["on"][ix, :, fa] & good[:, None]
    ch = np.where(s["charm"], 2, 0)[:, None]
    nrm = np.array([k == 1 for k in d.kind])[None]
    s["bond"] = np.minimum(100, s["bond"] + on * (np.where(nrm, 7, 4) + ch))
    s["fc"] += on & P["fr"][ix, fa][:, None]
    # hinty: normalnie jedna karta, przy niebieskiej wszystkie
    h = P["h"] & on
    nh = h.sum(1)
    blue = act == 1
    first = (h * (1 + R["hint2"])).argmax(1)
    one = np.zeros_like(h)
    one[ix, first] = nh > 0
    h = np.where(blue[:, None], h, one)
    s["bond"] = np.minimum(100, s["bond"] + h * (5 + ch))
    lv = 1 + d.hintlv[first]
    isl = R["hint2"][:, 0] < (.8 if t < 50 else .6)
    s["hv"] += (nh > 0) * isl * np.minimum(5, lv) * .8 + np.where(blue, np.maximum(0, nh - 1) * .35 * 2.5, 0)
    s["hc"] += h * np.where(blue, True, isl)[:, None]             # hinty na skille z każdej karty (dla komendy `talia`)
    hs = np.zeros((M, 5))
    for i in env.norm:
        if d.type[i] >= 0:
            x = h[:, i] * np.where(blue, 9, np.where(isl, 0, 6))
            hs[:, d.type[i]] += x
    add_stats(env, s, hs)
    s["sp"] += np.where(blue, nh * 20 + (nh > 0) * s["F"][:, 5], (nh > 0) * ~isl * 5)
    s["k_hint"] += nh > 0
    # odpoczynek i wyjścia
    sm = t in SUMMER
    r = a == REST
    if sm:
        energy(s, r * 40)
        s["mood"] = np.minimum(5, s["mood"] + r)
    else:
        q = o["rest"]
        x = R["rest"]
        amt = np.where(x < q["70"], 70, np.where(x < q["70"] + q["50"], 50, 30))
        energy(s, r * amt)
        s["mood"] = np.maximum(1, s["mood"] - (r & (x > 1 - q["30bad"])))
        ou = a == OUT
        energy(s, ou * np.where(x < .35, 0, np.where(x < .85, 10, np.where(x < .95, 20, 30))))
        s["mood"] = np.minimum(5, s["mood"] + ou * np.where(x < .35, 2, 1))
        if env.g is not None:
            goddess_outing(env, s, t, a == GOUT, gsel, R)
        i = a == INF
        energy(s, i * INF_E)
        s["pp"] = np.where(i & (s["pp"] < 0) & (x < INF_P), 0, s["pp"])
    s["k_rest"] += r | (a == OUT)
    # wyścigi: miejsce losowane z rozkładu dla statystyk sprzed nagrody
    rc = a == RACE
    if t in env.mand:
        k1 = np.zeros(M, int)
        if t in env.mr:
            r = env.mr[t]
            c = r.at(s["S"], s["mood"])
            k = (R["race"][:, :, None] > c[:, None]).sum(2)                    # [M, próby], 0 = zwycięstwo
            lim = env.gmax.get(t, 99)
            first_ok = (k < lim).argmax(1)
            k1 = np.where((k[:, :1 + CLOCKS] < lim).any(1), k[ix, first_ok], k[:, 0])
            if r.grade == 900:                                                 # debiut: przegrany można powtórzyć albo pobiec w Maiden
                k1 = np.zeros(M, int)
            s["fans"] = s["fans"] + r.fan[np.minimum(k1, r.n - 1)]
            kill(env, s, k1 >= lim)
        elif t < 78:
            s["fans"] = s["fans"] + 1100 * (t == 12)
        if t != 78:
            st, sp = np.full(M, GOALS_STAT), np.full(M, GOAL_SP.get(env.mand[t], 45))
            if env.sec and t == env.sec["turn"]:
                x, ok, cu = env.sec, k1 < env.sec["miejsce"], s["pp"] >= 0
                st = np.where(ok, np.where(cu, x["wyleczone"]["st"], x["niewyleczone"]["st"]), st)
                sp = np.where(ok, np.where(cu, x["wyleczone"]["sp"], x["niewyleczone"]["sp"]), sp)
                s["mood"] = np.minimum(5, s["mood"] + ok * x["mood"])
                s["pp"] = np.where(ok, np.where(cu, 2, 0), s["pp"])
                s["k_sec"] += ok
                s["k_cure"] += ok & cu
                s["k_secr"] += ok & (act == 0)
            add_all(env, s, np.floor(np.floor(st * env.rb) * red35))
            s["sp"] += np.floor(np.floor(sp * env.rb) * red35)
        s["races"] += 1
    else:
        if rc.any():
            L = env.races[t]
            who = P["rk"] if gsel is None else np.array([next((i for i, r in enumerate(L) if r.pid == g), 0) for g in gsel])
            S0, st, sp, en = s["S"].copy(), np.zeros(M), np.zeros(M), np.zeros(M)
            for i, r in enumerate(L):
                j = np.nonzero(rc & (who == i))[0]
                if len(j):
                    k = np.minimum(r.n - 1, (R["race"][j, :1] > r.at(S0[j], s["mood"][j])).sum(1))
                    st[j], sp[j], en[j] = r.st[k], r.sp[k], r.en[k]
                    s["fans"][j] += r.fan[k]
                    s["k_win"][j] += k == 0
            add_random(env, s, R["any"], np.floor(np.floor(st * env.rb) * red35), np.ones(M))
            s["sp"] += np.floor(np.floor(sp * env.rb) * red35)
            energy(s, en)
            s["mood"] = np.maximum(1, s["mood"] - (rc & (s["races"] >= 2) & (R["rest"] < .5)))
        s["races"] = np.where(rc, s["races"] + 1, 0)
        s["k_race"] += rc
    # tokeny
    if 3 <= t < 78:
        if t in env.mand:
            c, ty, n = R["col3"][:, 2], (R["typ3"][:, 2] * 6).astype(int), np.full(M, 2)
        else:
            c, ty, n = s["oc"][ix, a], s["ot"][ix, a], P["cnt"][ix, a]
        ok = ~fail & (n > 0)
        add_token(env, s, ok, c, ty, R["cr"][:, 0], R["tie"])
        add_token(env, s, ok & (n > 1), c, ty, R["cr"][:, 1], R["tie"])
    # karta Progenitors na treningu
    if env.g is not None and t >= 3:
        G = env.g
        gx = on[:, G]
        fst = gx & ~s["met"]
        if fst.any():
            add_all(env, s, 3, fst)
            energy(s, fst * 8 * d.evrec[G])
            s["bond"][:, G] = np.minimum(100, s["bond"][:, G] + fst * 10)
        pe = event_p(env, s["glv"], act, s["pas"], env.gh(t)[2])
        ev = gx & s["met"] & (R["gev"] < pe)
        s["met"] |= gx
        if ev.any():
            s["bond"][:, G] = np.minimum(100, s["bond"][:, G] + ev * (5 + ch[:, 0]))
            s["sp"] += ev * 2
            add_random(env, s, R["any"][:, ::-1], ev * 3, np.ones(M))
            bc = P["vg"].argmax(1) if evcol is None else np.full(M, evcol)
            if evcol is None:                                   # slot 1/5: najlepsza bogini; dalej: kolor, który ma wygrać remis
                mid = (s["n"] > 0) & (s["n"] != 4)
                last = np.where(s["n"] > 4, 4, 0)
                k1, k5 = s["col"][:, 0], np.where(s["n"] > 4, s["col"][:, 4], s["col"][:, 0])
                vv = P["vg"]
                pick = np.where(vv[ix, np.maximum(0, k1)] >= vv[ix, np.maximum(0, k5)], k1, k5)
                bc = np.where(mid, np.maximum(0, pick), bc)
            add_token(env, s, ev, bc, (R["cr"][:, 2, 2] * 6).astype(int), R["cr"][:, 2], R["tie"])
            inp = s["pas"] > 0
            s["pas"] = np.where(ev & inp & (R["pext"] < o["passion_extend"]) & (s["pas"] < 6), s["pas"] + 1, s["pas"])
            if "pas" not in env.off:
                start_passion(s, ev & ~inp & s["unl"], R["plen"], o)
    # koniec roku i finał
    if t in YEAR_END:
        y = YEAR_END[t]
        base = {1: 10, 2: 15, 3: 20}[y]
        sp0 = {1: 50, 2: 60, 3: 70}[y] + (s["glv"][:, 0] >= y) * {1: 20, 2: 30, 3: 45}[y]
        add_all(env, s, np.floor(np.floor(base * env.rb) * red35))
        s["sp"] += np.floor(np.floor(sp0 * env.rb) * red35)
        add_random(env, s, R["any"], np.where(s["glv"][:, 2] >= y, np.floor(np.floor(10 * env.rb) * red35), 0), np.full(M, y))
        s["hv"] += (s["glv"][:, 1] >= y) * y + (1 if y > 1 else 0)
        s["pts"] += 20
    if t == 77:
        top = s["glv"].max(1)
        add_all(env, s, 10, top >= 4)
        s["sp"] += (top >= 4) * 40
        s["hv"] += (top >= 4) * 3 + (top >= 5)
    if t == 78:
        add_all(env, s, np.floor(np.floor(20 * env.rb) * red35))
        s["sp"] += np.floor(np.floor(80 * env.rb) * red35)
        add_all(env, s, 20)
        s["sp"] += 60 + (SP_END if env.goal else 0)
        s["hv"] += (s["glv"] >= 3).all(1)
        if env.g is not None:
            done = s["fin"] >= 2
            add_all(env, s, np.where(done, 12, np.where(s["unl"], 8, 0)))
    for last, need, _ in env.fg:
        if last == t:
            kill(env, s, s["fans"] < need)
    # sprzątanie
    clr = s["act"] >= 0
    if clr.any():
        s["n"][clr], s["F"][clr], s["col"][clr] = 0, 0, -1
    s["act"][:] = -1
    s["pas"] = np.maximum(0, s["pas"] - 1)


def goddess_outing(env, s, t, m, gsel, R):
    """Wyjścia z boginią: Darley / Godolphin / Byerley po razie, potem dwa finałowe (drugie włącza Pure Passion)."""
    if not m.any():
        return
    d, G = env.d, env.g
    rec, ef = d.evrec[G], d.eveff[G]
    left = ~s["outs"]
    if gsel is None:
        need = s["mE"] - s["E"]
        pr = np.stack([np.where(need > 40, 2, 0) + .5, np.full(len(need), 1.0), np.full(len(need), 1.2)], 1)
        pr[:, 1] = np.where(s["pp"] < 0, 9, .1 if env.sec and t < env.sec["status"]["tura"] else 1)
        k = np.where(left.any(1), np.where(left, pr, -1).argmax(1), 3)
    else:
        k = np.full(len(m), gsel)
    for c, (en, st, sp) in enumerate(((35, (0, 0, 0, 0, 0), 20), (25, (10, 0, 0, 0, 10), 0), (25, (0, 7, 7, 7, 0), 0))):
        x = m & (k == c)
        if x.any():
            if c == 2:
                s["mE"] = s["mE"] + 4 * x
            energy(s, x * int(en * rec))
            add_stats(env, s, x[:, None] * np.floor(np.array(st) * ef))
            s["sp"] += x * int(sp * ef)
            s["hv"] += x * 2
            s["outs"][:, c] |= x
            if c == 1:
                s["pp"] = np.where(x & (s["pp"] < 0), 0, s["pp"])
    x = m & (k == 3) & (s["fin"] == 0)
    y = m & (k == 3) & (s["fin"] == 1)
    if x.any():
        energy(s, x * int(35 * rec))
        add_stats(env, s, x[:, None] * np.floor(np.array([20, 0, 0, 0, 20]) * ef))
    if y.any():
        energy(s, y * int(40 * rec))
        add_all(env, s, int(8 * ef), y)
        s["sp"] += y * int(30 * ef)
        s["hv"] += y * 3
        start_passion(s, y, R["plen"], env.o)
    s["fin"] = s["fin"] + x + y
    s["mood"] = np.minimum(5, s["mood"] + m)
    s["bond"][:, G] = np.minimum(100, s["bond"][:, G] + 5 * m)


# ---------------------------------------------------------------- losy i przebieg
PERM5 = np.array([[0, 0, 1, 1, 2, 2]])


def draws(env, seed, t, K, idx):
    """Losy tury t dla K przyszłości; idx rozdaje te same losy wszystkim opcjom."""
    r = np.random.default_rng([seed, t])
    n = env.d.n
    x = {"ev": r.random((K, 10)), "pos": r.random((K, n)), "hint": r.random((K, n)), "hint2": r.random((K, n)), "typ5": r.random((K, 5)),
         "typ3": r.random((K, 3)), "dbl": r.random((K, 4)), "cr": r.random((K, 3, 3)), "tie": r.random(K), "fail": r.random(K),
         "rest": r.random(K), "gev": r.random(K), "plen": r.random(K), "pext": r.random(K), "any": r.random((K, 5)),
         "col5": np.take_along_axis(np.repeat(PERM5, K, 0), r.random((K, 6)).argsort(1), 1)[:, :5], "col3": r.random((K, 3)).argsort(1),
         "race": r.random((K, 1 + CLOCKS))}
    return {k: v[idx] for k, v in x.items()}


def rollout(env, s, t0, seed, K, idx, first=None, end=78, trace=None):
    """Od początku decyzji w turze t0 do końca. first = (a, act, gsel, evcol) wymusza pierwszą decyzję (tablice [M] / listy po opcji)."""
    for t in range(t0, end + 1):
        R = draws(env, seed, t, K, idx)
        if t > t0 or first is None and not s.get("known"):
            begin(env, s, t, R)
        if t == t0 and first is not None:
            first(env, s, t, R)
        else:
            a, act, P, _ = choose(env, s, t)
            step(env, s, t, a, act, P, R)
        if trace is not None:
            trace(t, s)
        s["known"] = False
    return score(env, s)
