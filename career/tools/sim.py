"""Symulator kariery w Grand Masters: tysiące losowych przyszłości naraz (numpy), wspólne losy dla porównywanych opcji.

Czas idzie wspólnie dla wszystkich przebiegów, więc tura jest liczbą, a stan to tablice [M]. M = opcje x K przyszłości.
Kolory: 0 czerwona, 1 niebieska, 2 żółta. Typy: 0-4 staty, 5 SP.
Nic tu nie zna prawdziwej przyszłości: z góry wiadomo tylko to, co wie gracz (kalendarz celów, obóz letni, koniec roku).
"""
import functools, json, math
import numpy as np
from load import ROOT, db, STATS
from cards import BASE, TE, EDISC, BLUE, YEV, YCH
from rating import SC
import events as EV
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
GOALS_STAT, GOAL_SP = 3, {900: 30, 100: 45, 200: 35, 300: 35}
DEAD_COST = 20000.0                                      # dla strategii: koszt zakończenia kariery przez brak fanów
INF_E, INF_P = 20, .85                                   # infirmary: energia i szansa wyleczenia
# level ulta (tylko tryb oceny): eventy Valentine's Day, Fan Fest, Holiday Season; Fan Fest wymaga też bondu z Akikawą
ULT_FANS = {51: 60000, 55: 70000, 72: 120000}            # progi z poradników; konie dirtowe mają niższe
ULT_FANS_DIRT = {51: 40000, 55: 60000, 72: 80000}
AKI_T, AKI_BOND = 55, 60
AKI_TRAIN, AKI_RACE, AKI_WBC = 7, 4, 5                   # bond: wspólny trening, obowiązkowy wyścig, Growth Race / WBC / SWBC (z 8 zapisanych karier)
AKI_P = .80                                              # szansa, że stoi na którymś treningu (z tych samych karier); w lecie jej nie ma
AKI_Q = .30                                              # dla strategii: szansa na trafienie wspólnego treningu w jednej turze
ULT_RACE = 0.5                                           # dla strategii: waga fanów z wyścigu opcjonalnego w drodze do progów levelu ulta
# eventy konia (średnio, z 12 karier): od tury -> szansa na +10 do statystyki, +10 energii, mood w górę, mood w dół, SP na turę
CHARA = {2: (.21, .05, .015, 0, .2), 13: (.38, .04, .055, 0, 1.4), 25: (.20, .03, .02, .035, .8), 41: (.13, .02, .005, .04, .35), 49: (.18, .035, .005, .025, .25), 65: (.20, .025, .02, .03, .25), 75: (0, 0, 0, 0, 0)}
CARD_P, CARD_A, CARD_N = .30, .30, 15.0                  # szansa eventu karty na turę = CARD_P * (zostało / CARD_N) ^ CARD_A
RAF_E = 18.0                                             # raffle po turze 49 daje średnio tyle energii: wybór w T49 już to uwzględnia
CLOCKS = 3                                               # ile razy można powtórzyć nieudany wyścig z celu

# parametry strategii używanej w losowanych przyszłościach (dobrane przez tools/tune.py, zapis w data/policy.json)
P0 = {"ve": 4.2, "vk": .55, "bond": 3.0, "gbond": 3.0, "hint": 24.0, "fpen": 90.0,
      "G": 190.0, "aR": 150.0, "aB": 170.0, "aY": 170.0, "kR": 2.2, "kB": 1.6, "kY": 1.2, "ye": 60.0,
      "s1": .55, "s5": .5, "sm": .06, "tok": 26.0, "typ": .9, "pas": 150.0, "unl": 60.0,
      "hold": 25.0, "holdR": 60.0, "out": 45.0, "mood": 45.0, "race": 0.0, "fan": 120.0,
      "evE": 1.4,                                             # wybory w eventach: ile razy energia jest tam więcej warta niż w `ve`
      "secW": 10.0, "secH": 9.0, "secK": 300.0}               # secret event: ile tur wcześniej zbierać / trzymać czerwoną, wartość zachowania Godolphin


def load_policy():
    p = ROOT / "data" / "policy.json"
    d = dict(P0)
    if p.exists():
        d.update(json.loads(p.read_text(encoding="utf-8"))["params"])
    return d


class Env:
    """Wszystko, co stałe w danej karierze: talia, kalendarz, szanse, wagi."""

    def __init__(self, deck, mandatory, caps, odds, sp_rate=1.72, hint=24.0, policy=None, off=(), known=False):
        self.d, self.mand, self.caps, self.o = deck, mandatory, np.array(caps, float), odds
        self.races, self.proj, self.mr, self.fg, self.gmax, self.wf, self.risk = {}, {}, {}, [], {}, {}, {}     # wypełnia raceodds.attach
        self.sec = None                                      # secret event tego konia (data/secret_events.json), też z attach
        self.sp_rate, self.hint = sp_rate, hint
        self.p = policy or load_policy()
        self.off = set(off)                                  # wyłączone składniki bogiń (do rozbicia wartości)
        self.w = np.full(5, 4.6)
        self.rb = 1 + deck.race_bonus / 100
        self.g = deck.goddess                                # pozycja karty Progenitors albo None
        self.ce = EV.Deck(deck, known)                       # eventy kart; known=False: przeciętne (porównanie talii nie faworyzuje kart, które już grałeś)
        self.insp = EV.inspiration(None)                     # inspiracje T31 i T55; ev.make_env podstawia sparki rodziców
        self.ny = NY                                         # wybory z eventów noworocznych: {25: opcje, 40: opcje, 49: opcje}
        self.norm = np.array([i for i in range(deck.n) if deck.kind[i] == 1])
        self.free = {t: t not in mandatory for t in range(1, 80)}
        self.last = 78
        self.goal = None                                     # tryb PvP: cele {"sta", "pow", "wit", "sp"} i "k" = mnożnik ceny SP; None = sama ocena
        self.w0 = self.traj = None                           # tryb PvP: wagi z samej oceny i przewidywany przebieg statystyk i SP [80,6]
        self.spr = sp_rate                                   # typowa cena 1 SP dla strategii (w trybie PvP z karą za brak do celu)
        self.ult = None                                      # tryb oceny: {"v": punkty za level ulta, "base": punkty za obecny level, "fans": progi}
        self.plan = None                                     # eksperyment: (tura, program) = przed tą turą bez wyścigów, w niej ten wyścig
        self.ghost = None                                    # eksperyment: (od, do, dodatkowy % treningu, poziom pasywów R, B, Y)
        self.force = None                                    # eksperyment: kolejne boginie z góry, np. (0, 1, 2)

    def gh(self, t):
        g = self.ghost
        return g[2:] if g and g[0] <= t <= g[1] else (0.0, 0, 0, 0)

    def free_ahead(self, t, n):
        return sum(self.free.get(x, False) for x in range(t + 1, t + 1 + n) if x <= 77)


# [statystyki 5, SP, energia, mood, hint, max energia, bond, reszta]; T25: jedna statystyka zależy od konia
_o = lambda st=(0, 0, 0, 0, 0), sp=0, en=0: np.array(list(st) + [sp, en, 0, 0, 0, 0, 0], float)
NY = {25: np.array([_o((5,) * 5), _o(en=20), _o(sp=20)]), 40: np.array([_o((0, 0, 10, 0, 0)), _o((0, 0, 0, 10, 0))]), 49: np.array([_o(en=30), _o((8,) * 5), _o(sp=35)])}


def init(env, M):
    d = env.d
    z = lambda *s: np.zeros((M,) + s)
    s = {"S": z(5) + 100, "sp": z() + 120, "hv": z(), "E": z() + 100, "mE": z() + 100, "mood": np.full(M, 3), "bond": z(d.n) + 20,
         "pts": z(5), "n": np.zeros(M, int), "col": np.full((M, 8), -1), "typ": np.zeros((M, 8), int), "c1c": np.full((M, 4), -1),
         "c1t": np.zeros((M, 4), int), "F": z(6), "wis": np.full(M, -1), "glv": np.zeros((M, 3), int), "act": np.full(M, -1),
         "pas": np.zeros(M, int), "unl": np.zeros(M, bool), "met": np.zeros(M, bool), "outs": np.zeros((M, 3), bool), "fin": np.zeros(M, int),
         "charm": np.zeros(M, bool), "fans": z() + 1, "dead": np.zeros(M, bool), "dv": z(), "ceu": np.zeros((M, env.ce.n), bool), "cap": np.tile(env.caps, (M, 1)), "fc": z(d.n), "races": np.zeros(M, int),
         "hc": z(d.n), "pos": np.full((M, d.n), 5), "hintc": np.zeros((M, d.n), bool), "oc": np.zeros((M, NA), int), "ot": np.zeros((M, NA), int), "ok": np.ones((M, NA), int),
         "ak": z(), "apos": np.full(M, 5),
         "pp": np.zeros(M, int)}                             # -1 Practice Poor, 1 Practice Perfect ○, 2 ◎
    for k in STAT_KEYS:
        s[k] = z()
    s["known"] = False
    return s


STAT_KEYS = ("k_rest", "k_race", "k_fail", "k_fr", "k_god", "k_pas", "k_tr", "k_hint", "k_dead", "k_win", "k_sec", "k_cure", "k_secr", "k_ult", "k_n25_0", "k_n25_1", "k_n25_2", "k_n49_0", "k_n49_1", "k_n49_2")


def take(s, idx):
    return {k: v if k == "known" else v[idx].copy() for k, v in s.items()}


def add_stats(env, s, g):
    """g [M,5] surowe punkty; powyżej 1200 połowa, z limitem."""
    x = s["S"]
    raw = np.where(x > 1200, 1200 + (x - 1200) * 2, x) + g
    s["S"] = np.minimum(s["cap"], np.maximum(1, np.where(raw > 1200, 1200 + (raw - 1200) / 2, raw)))


def add_all(env, s, v, m=None):
    g = np.broadcast_to(np.asarray(v, float).reshape(-1, 1) if np.ndim(v) else np.full((1, 1), v), (len(s["E"]), 5))
    add_stats(env, s, g if m is None else g * m[:, None])


def add_random(env, s, u, amount, k=1):
    """+amount do k losowych statystyk; u [M,5] losowe."""
    r = u.argsort(1).argsort(1)
    add_stats(env, s, (r < np.asarray(k).reshape(-1, 1)) * np.asarray(amount, float).reshape(-1, 1))


HINT_LV, BLUE_LV = .96, .89                                   # część poziomów hintu, która się nie marnuje (skill już na maksimum)


def blue_hints(d, h, F):
    """Hinty przy użytej niebieskiej, h [M, karta, placówka]: każda karta daje skill i statystyki, każda podbita statystyka
    dostaje jeszcze raz swój bonus z planszy, a karta 20 SP (wzór zgadza się co do punktu z zapisami).
    Zwraca statystyki i SP [M, placówka, 6] oraz poziomy hintów [M, placówka]."""
    st = h.transpose(0, 2, 1) @ d.hst_blue
    st = st + (st > 0) * F[:, None, :6]
    st[:, :, 5] += 20 * (h * (d.hst[:, :5].sum(1) > 0)[None, :, None]).sum(1)
    return st, (h * np.minimum(5, 1 + d.hintlv)[None, :, None]).sum(1) * BLUE_LV


def energy(s, v):
    s["E"] = np.clip(s["E"] + v, 0, s["mE"])


# tryb PvP: ile „punktów” kosztuje 1 brakujący punkt statystyki na koniec
STA_NEAR, STA_FAR, STA_TOL = 12.0, 30.0, 50               # do 50 poniżej celu łagodnie, dalej ostro
POW_LOW, POW_MID, POW_TOP = 8.0, .5, 1201                 # poniżej celu Power; między celem a 1201 mały dodatek
# Wit i SP: kara za kolejny brakujący punkt rośnie liniowo z odległością od celu (A + B * brak, najwyżej do braku MAX), powyżej celu 0
WIT_A, WIT_B, WIT_MAX = 3.0, .06, 400
SP_A, SP_B, SP_MAX = .5, .015, 400
PROJ_SD = 60.0                                            # niepewność prognozy końcowej statystyki
SP_TURN, SP_END = 2.7, 50                                 # wyrównanie prognozy: gracz zbiera o ok. 290 SP więcej niż ta strategia; przy tych samych wyborach gra tych 2,7 nie daje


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
    if env.ult:
        v = v + env.ult["base"] + env.ult["v"] * s["k_ult"]
    return np.where(s["dead"], s["dv"], v + s["sp"] * env.sp_rate + s["hv"] * env.hint)


def kill(env, s, m):
    """Niespełniony cel kończy karierę: ocena zostaje taka, jaka jest teraz."""
    m = m & ~s["dead"]
    if m.any():
        s["dv"] = np.where(m, score(env, s), s["dv"])
        s["dead"] = s["dead"] | m
        s["k_dead"] += m


def aki_free(env, t):
    """Bond z Akikawą, który przyjdzie sam po turze t, a przed Fan Fest (obowiązkowe wyścigi, Growth Race, WBC)."""
    return AKI_RACE * sum(t < x < AKI_T for x in env.mand) + AKI_WBC * sum(t <= x < AKI_T for x in YEAR_END)


@functools.lru_cache(None)
def _aki_p(n):
    """[k] = szansa, że dokładnie k-1 z n późniejszych tur da wspólny trening, czyli że to kliknięcie rozstrzygnie."""
    return np.array([0.0] + [math.comb(n, k) * AKI_Q ** k * (1 - AKI_Q) ** (n - k) for k in range(12)])


def aki_value(env, s, t):
    """Wartość [M] jednego wspólnego treningu z Akikawą w turze t – tylko do sterowania strategią."""
    if not env.ult or t >= AKI_T:
        return np.zeros(len(s["E"]))
    k = np.ceil(np.maximum(0, AKI_BOND - s["ak"] - aki_free(env, t)) / AKI_TRAIN).astype(int)
    n = sum(env.free.get(x, False) and x not in SUMMER for x in range(t + 1, AKI_T))
    return max(0.0, env.ult["v"] + .8 * env.p["mood"] - 25 * env.spr + 20) * _aki_p(n)[np.minimum(k, 11)]


def ult_short(env, s, t):
    """Ilu fanów [M] zabraknie do kolejnych progów levelu ulta po samych obowiązkowych wyścigach: lista po progach."""
    out = []
    for u, need in env.ult["fans"].items():
        if u > t:
            out.append(np.maximum(0, need - s["fans"] - sum(r.fan[0] for q, r in env.mr.items() if t < q < u) - sum(f for q, f in env.wf.items() if t <= q < u)))
    return out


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
    s["sp"] += SP_TURN
    if not sm and t < 75:
        card_event(env, s, t, R, gh)
    if not sm and t > 1:                                         # eventy konia
        q = CHARA[max(k for k in CHARA if k <= max(2, t))]
        U = R["ev"]
        g = np.zeros((M, 5))
        g[np.arange(M), (U[:, 7] * 5).astype(int)] = 10 * (U[:, 6] < q[0])
        add_stats(env, s, g)
        energy(s, 10 * (U[:, 10] < q[1]))
        s["mood"] = np.clip(s["mood"] + (U[:, 8] < q[2]) - (U[:, 11] < q[3]), 1, 5)
        s["sp"] += q[4]
    if env.g is not None:
        b = s["bond"][:, env.g]
        m = s["met"] & ~s["unl"] & (R["ev"][:, 9] < np.where(b >= 60, o["unlock_60"], np.where(b >= 40, o["unlock_40"], o["unlock_0"]))) & (t not in env.mand) & (not sm)
        if m.any():
            add_all(env, s, 5 * d.eveff[env.g], m)
            s["sp"] += m * 11
            s["bond"][:, env.g] = np.minimum(100, b + 5 * m)
            s["unl"] |= m
            start_passion(s, m, R["plen"], o)
    if t == 25:
        i = pick(env, s, t, env.ny[25], s["unl"] * (15 * d.evrec[env.g] if env.g is not None else 0))
        for k in range(3):
            s[f"k_n25_{k}"] = (i == k) * 1.0
        if env.g is not None:
            energy(s, s["unl"] * 15 * d.evrec[env.g])
            s["sp"] += s["unl"] * int(25 * d.eveff[env.g] + 1e-9)
            s["hv"] += s["unl"] * 4
    if t == 49:
        i = pick(env, s, t, env.ny[49], RAF_E)
        for k in range(3):
            s[f"k_n49_{k}"] = (i == k) * 1.0
    if t == 40:
        pick(env, s, t, env.ny[40])
    if t in (41, 65):
        add_random(env, s, R["any"], 5, np.full(M, 3))
    if t in env.insp:                                             # inspiracja: niebieskie sparki rodziców i trochę z wyścigowych
        v, c = env.insp[t]
        s["cap"] = s["cap"] + c
        add_stats(env, s, np.broadcast_to(v, (M, 5)))
    if env.ult and t in env.ult["fans"]:                          # level ulta
        ok = s["fans"] >= env.ult["fans"][t]
        if t == AKI_T:
            ok = ok & (s["ak"] >= AKI_BOND)
            s["sp"] += ~ok * 25
            energy(s, ~ok * -5)
            s["mood"] = np.minimum(5, s["mood"] + ok)
        s["k_ult"] += ok
    if env.sec and t == env.sec["status"]["tura"]:                # pewny zły status (Practice Poor) i spadek nastroju
        s["pp"][:] = -1
        s["mood"] = np.maximum(1, s["mood"] + env.sec["status"]["mood"])
    if t in env.mand:
        s["pos"][:] = 5
    else:
        s["pos"] = (R["pos"][:, :, None] > d.place[None]).sum(2)
        if env.g is not None:                                     # karta bogini: w Pure Passion rzadziej nieobecna
            here = 1 - np.where(s["pas"] > 0, env.o["absent_pp"], env.o["absent"])
            s["pos"][:, env.g] = np.minimum(5, np.where(R["pos"][:, env.g] < here, R["pos"][:, env.g] / here * 5, 5).astype(int))
    if env.g is not None and t < 3:
        s["pos"][:, env.g] = 5
    if env.ult:
        s["apos"] = np.where(R["aki"] < AKI_P, (R["aki"] / AKI_P * 5).astype(int), 5) if t not in env.mand and not sm and t > 1 else np.full(M, 5)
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


def pick(env, s, t, G, soon=0.0):
    """Wybór w evencie: G [opcja, 12] albo [M, opcja, 12]. Strategia bierze najwyższą wartość przy obecnym stanie; soon = energia, która zaraz i tak przyjdzie."""
    i = pick_best(env, s, t, G, soon)
    give(env, s, G[i] if G.ndim == 2 else G[np.arange(len(i)), i])
    return i


def pick_best(env, s, t, G, soon=0.0):
    G = G[None] if G.ndim == 2 else G
    E = np.minimum(s["mE"], s["E"] + soon)
    ws = np.where(s["S"] >= s["cap"], 0, env.w[None])
    v = np.einsum("mok,mk->mo", np.broadcast_to(G[:, :, :5], (len(E),) + G.shape[1:2] + (5,)), ws) + G[:, :, 5] * env.spr + G[:, :, 8] * env.hint + G[:, :, 11]
    v = v + env.p["evE"] * (VE(env, s, E[:, None] + G[:, :, 6], t) - VE(env, s, E, t)[:, None]) + G[:, :, 10] * env.p["bond"] * max(0, (60 - t) / 60)
    v = v + np.where(G[:, :, 7] > 0, (s["mood"] < 5)[:, None], G[:, :, 7] < 0) * G[:, :, 7] * env.p["mood"] * min(1, (77 - t) / 6)
    return v.argmax(1)


def give(env, s, g, u=None, k=1.0):
    """Dodaje nagrody g [M, 12]; mood może być ułamkiem (szansą) – wtedy rozstrzyga u [M]."""
    k = np.broadcast_to(np.asarray(k, float), len(g))
    add_stats(env, s, g[:, :5] * k[:, None])
    s["sp"] = s["sp"] + g[:, 5] * k
    s["mE"] = s["mE"] + g[:, 9]
    energy(s, g[:, 6] * np.where(g[:, 6] > 0, k, 1))
    md = np.sign(g[:, 7]) * ((np.abs(g[:, 7]) > u) if u is not None else (np.abs(g[:, 7]) >= .5))
    s["mood"] = np.clip(s["mood"] + md.astype(int), 1, 5)
    s["hv"] = s["hv"] + g[:, 8] + g[:, 11] / env.hint


def card_event(env, s, t, R, gh):
    """Najwyżej jeden event karty na turę: łańcuch karty po kolei albo rzadszy event losowy; strategia wybiera najlepszą opcję."""
    c, U, M = env.ce, R["ev"], len(s["E"])
    if not c.n:
        return
    ready = np.where(c.prev >= 0, s["ceu"][:, c.prev], True)
    left = np.where(s["ceu"], 0, c.w)
    y = np.maximum(s["glv"][:, 2], gh[3])
    off = "Yevent" in env.off
    p = CARD_P * (left.sum(1) / CARD_N) ** CARD_A * (1 + (0 if off else YCH[y]) / 100)
    m = np.nonzero(U[:, 0] < p)[0]
    if not len(m):
        return
    w = np.cumsum((left * ready)[m], 1)
    e = np.minimum(c.n - 1, (w <= (U[m, 1] * w[:, -1])[:, None]).sum(1))
    sub = {k: s[k][m] for k in ("S", "E", "mE", "mood", "cap", "sp", "hv")}
    G = c.G[e]
    i = pick_best(env, sub, t, G)
    g = G[np.arange(len(m)), i]
    give(env, sub, g, U[m, 5], 1 + (0 if off else YEV[y[m]]) / 100)
    for k, v in sub.items():
        s[k][m] = v
    s["ceu"][m, e] = True
    q = c.card[e]
    s["bond"][m, q] = np.minimum(100, s["bond"][m, q] + g[:, 10] + 2 * s["charm"][m])


def outcome(env, s, t, o, R, card=None):
    """Dopisuje do stanu jeden konkretny wynik wyboru w evencie (events.outcome). card = karta, z której jest event."""
    d, M = env.d, len(s["E"])
    give(env, s, np.tile(np.array(o["st"] + [o["sp"], o["en"], o["mood"], o["hint"], o["maxe"], 0, sum(EV.STATUS.get(x, 0) for x in o["status"])], float), (M, 1)))
    if o["rnd"][0]:
        add_random(env, s, R["any"], np.full(M, o["rnd"][1]), np.full(M, o["rnd"][0]))
    for k, v in o["bond"].items():
        if int(k) == EV.AKIKAWA:
            s["ak"] = np.minimum(100, s["ak"] + v)
        for i in range(d.n):
            if int(k) in (d.S[i]["chara"], d.ids[i]):
                s["bond"][:, i] = np.minimum(100, s["bond"][:, i] + v)
    for x in o["status"]:
        if x == 8:
            s["charm"][:] = True
        elif x in (6, 10, 11):
            s["pp"][:] = {6: -1, 10: 1, 11: 2}[x]
        elif x == 102:
            start_passion(s, np.ones(M, bool), R["plen"], env.o)
    if o["end"] and card in d.ids:
        s["ceu"][:, (env.ce.card == d.ids.index(card)) & (env.ce.w == 1)] = True
    if o["tok"] and o["god"] is not None:
        add_token(env, s, np.ones(M, bool), np.full(M, o["god"]), (R["cr"][:, 2, 2] * 6).astype(int), R["cr"][:, 2], R["tie"])


def raffle(env, s, u):
    """Raffle po turze 49 (bez wyboru)."""
    k = np.minimum(3, (u[:, None] > EV.raffle()[None]).sum(1))
    st, en, md = np.array([x[2] for x in EV.RAFFLE], float)[k].T
    add_stats(env, s, np.repeat(st[:, None], 5, 1))
    energy(s, en)
    s["mood"] = np.clip(s["mood"] + md.astype(int), 1, 5)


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
    ws = np.where(s["S"] >= s["cap"], 0, ww)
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
    hv = (nh > 0) * 2.0 * p["hint"]
    if blue.any():
        st, lvs = blue_hints(d, h[:, :, None] * onf, s["F"])
        hv = np.where(blue[:, None], lvs * env.hint + (st[:, :, :5] * ws[:, None]).sum(2) + st[:, :, 5] * sr[:, None], hv)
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
    if env.ult and t < AKI_T:
        v = v + aki_value(env, s, t)[:, None] * (s["apos"][:, None] == np.arange(5))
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
            V = []
            gap = ult_short(env, s, t) if env.ult and ULT_RACE else []
            for r in env.races[t]:
                c = r.at(s["S"], mood)
                st, sp, en, fa_ = r.expect(c)
                x = (st * env.rb * 4.6 + sp * env.rb * sr) * np.where(red, 1.35, 1) + VE(env, s, E + en, t) - base[:, 0]
                if short.any():
                    q, part, n = RO.fan_gain(env, s["fans"], D, L, t, r, c)
                    x = x + DEAD_COST * q + p["fan"] * part / np.sqrt(n)
                for D_ in gap:                                       # wyścig pokrywa część braku, więc dostaje taką część wartości levelu
                    x = x + ULT_RACE * env.ult["v"] * np.where(D_ > 0, np.minimum(1, fa_ / np.maximum(1, D_)), 0)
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
    """Wykonuje akcje a [M] z boginią act [M]. gsel = wymuszony wybór wyjścia (0-2 bogini, 3 finałowe), evcol = kolor z eventu, który na pewno wypada."""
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
    if env.ult:
        s["ak"] = np.minimum(100, s["ak"] + AKI_TRAIN * (good & (s["apos"] == fa)) + AKI_RACE * (t in env.mand and t < 78) + AKI_WBC * (t in YEAR_END))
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
    isl = R["hint2"][:, 0] < (.8 if t < 25 else .7)               # skill albo same statystyki; 175 hintów z zapisów
    st, lvs = blue_hints(d, h[:, :, None].astype(float), s["F"])
    s["hv"] += np.where(blue, lvs[:, 0], (nh > 0) * isl * np.minimum(5, lv) * HINT_LV)
    s["hc"] += h * np.where(blue, True, isl)[:, None]             # hinty na skille z każdej karty (dla komendy `talia`)
    hs = np.where(blue[:, None], st[:, 0], (h @ d.hst) * ~isl[:, None])
    add_stats(env, s, hs[:, :5])
    s["sp"] += hs[:, 5]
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
            if env.mand[t] == 900:                                       # debiut: 3 losowe statystyki zamiast wszystkich
                add_random(env, s, R["any"], np.floor(np.floor(st * env.rb) * red35), 3)
            else:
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
        ev = gx & s["met"] & ((R["gev"] < pe) | (evcol is not None))      # evcol = porównanie kolorów, gdy event już wypadł
        s["met"] |= gx
        if ev.any():
            s["bond"][:, G] = np.minimum(100, s["bond"][:, G] + ev * (5 + ch[:, 0]))
            s["sp"] += ev * 2
            bc = P["vg"].argmax(1) if evcol is None else np.full(M, evcol)
            if evcol is None:                                   # slot 1/5: najlepsza bogini; dalej: kolor, który ma wygrać remis
                mid = (s["n"] > 0) & (s["n"] != 4)
                last = np.where(s["n"] > 4, 4, 0)
                k1, k5 = s["col"][:, 0], np.where(s["n"] > 4, s["col"][:, 4], s["col"][:, 0])
                vv = P["vg"]
                pick = np.where(vv[ix, np.maximum(0, k1)] >= vv[ix, np.maximum(0, k5)], k1, k5)
                bc = np.where(mid, np.maximum(0, pick), bc)
            x4 = np.zeros((M, 5))                               # czerwona: SP +4, niebieska: Speed +4, żółta: Stamina +4
            x4[:, 0], x4[:, 1] = ev * (bc == 1) * 4, ev * (bc == 2) * 4
            add_stats(env, s, x4)
            s["sp"] += ev * (bc == 0) * 4
            add_token(env, s, ev, bc, (R["cr"][:, 2, 2] * 6).astype(int), R["cr"][:, 2], R["tie"])
            inp = s["pas"] > 0
            s["pas"] = np.where(ev & inp & (R["pext"] < o["passion_extend"]) & (s["pas"] < 6), s["pas"] + 1, s["pas"])
            if "pas" not in env.off:
                start_passion(s, ev & ~inp & s["unl"], R["plen"], o)
    # koniec roku i finał
    for last, need, name in env.fg:                         # cel kariery: sprawdzany przed Growth Race / WBC / SWBC
        if last == t and name.startswith("cel"):
            kill(env, s, s["fans"] < need)
    if t in YEAR_END:
        y = YEAR_END[t]
        base = {1: 10, 2: 15, 3: 20}[y]
        cut = lambda q: np.floor(np.floor(q * env.rb) * red35)      # każda część nagrody jest zaokrąglana osobno
        add_all(env, s, np.floor(np.floor(base * env.rb) * red35))
        s["sp"] += cut({1: 50, 2: 60, 3: 70}[y]) + (s["glv"][:, 0] >= y) * cut({1: 20, 2: 30, 3: 45}[y])
        add_random(env, s, R["any"], np.where(s["glv"][:, 2] >= y, np.floor(np.floor(10 * env.rb) * red35), 0), np.full(M, y))
        s["hv"] += (s["glv"][:, 1] >= y) * y + (y == 3)
        s["pts"] += 20
        s["fans"] = s["fans"] + env.wf.get(t, 0)
    if t == 77:
        top = s["glv"].max(1)
        add_all(env, s, 10, top >= 4)
        s["sp"] += (top >= 4) * 40
        s["hv"] += (top >= 4) * 3 + (top >= 5)
    if t == 78:
        add_all(env, s, np.floor(np.floor(20 * env.rb) * red35))
        s["sp"] += np.floor(np.floor(80 * env.rb) * red35)
        add_all(env, s, 20)
        s["sp"] += 60 + SP_END
        s["hv"] += (s["glv"] >= 3).all(1)
        if env.g is not None:
            done = s["fin"] >= 2
            add_all(env, s, np.where(done, 12, np.where(s["unl"], 8, 0)))
    if t == 49:
        raffle(env, s, R["ev"][:, 12])
    for last, need, name in env.fg:
        if last == t and not name.startswith("cel"):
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
    x = {"ev": r.random((K, 13)), "pos": r.random((K, n)), "hint": r.random((K, n)), "hint2": r.random((K, n)), "typ5": r.random((K, 5)),
         "typ3": r.random((K, 3)), "dbl": r.random((K, 4)), "cr": r.random((K, 3, 3)), "tie": r.random(K), "fail": r.random(K),
         "rest": r.random(K), "gev": r.random(K), "plen": r.random(K), "pext": r.random(K), "any": r.random((K, 5)),
         "col5": np.take_along_axis(np.repeat(PERM5, K, 0), r.random((K, 6)).argsort(1), 1)[:, :5], "col3": r.random((K, 3)).argsort(1),
         "race": r.random((K, 1 + CLOCKS))}
    if env.ult:
        x["aki"] = np.random.default_rng([seed, t, 102]).random(K)      # osobne losy, żeby reszta przyszłości została taka sama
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
