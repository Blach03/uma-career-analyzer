"""Eventy: katalog nagród z zapisanych karier, sparki rodziców z tury 1, eventy kart dla symulatora i ocena wyborów (`--event`).

Nagrody każdego wyboru pochodzą z gry (umadump zapisuje je w `choice_observations`). Gra nie podaje szans, gdy jeden wybór ma kilka wyników:
wtedy są szacunkiem (`P_OUT`) albo po równo, z poprawką na to, co wypadło w Twoich karierach.
"""
import collections, functools, itertools, json, re
import numpy as np
import load
from load import ROOT, STATS, PL, db, _ci

CAT = ROOT / "data" / "event_catalog.json"
GOD, AKIKAWA = 9040, 9002                                    # postacie: karta Progenitors, Director Akikawa
KEYS = ("st", "sp", "en", "mood", "hint", "maxe", "bond")
# średni przyrost statystyki i limitu z jednego niebieskiego sparka przy inspiracji (T31, T55), według gwiazdek; z 43 przyrostów w 12 karierach
SPARK, SPARK_CAP, SPARK0 = {1: 5.0, 2: 11.0, 3: 18.7}, {1: 1.0, 2: 1.8, 3: 3.0}, {1: 5, 2: 12, 3: 21}
SPARK_X = {31: 3.5, 55: 2.0}                                 # do każdej statystyki: sparki wyścigów i scenariuszy (średnio)
RAFFLE = (("1. nagroda", 5.0, (10, 30, 1)), ("2. nagroda", 11.0, (5, 20, 1)), ("3. nagroda", 20.0, (0, 20, 0)), ("chusteczki", 4.0, (0, 0, -1)))   # waga z 138 losowań (Famitsu 2021), do tego własne
STATUS = {4: -110.0, 7: 15.0, 9: 15.0, 5: -60.0, 6: 0.0}     # przybliżona wartość statusów, których symulator nie zna (4 = Slow Metabolism)


# ---------------------------------------------------------------- nagrody -> liczby
def blank():
    return {"st": [0.0] * 5, "sp": 0.0, "en": 0.0, "mood": 0, "hint": 0.0, "maxe": 0.0, "bond": {}, "rnd": [0, 0], "status": [], "god": None, "tok": 0, "race": False, "pts": 0.0, "end": False, "unk": []}


def outcome(gains, last=None):
    """Jeden możliwy wynik wyboru z `gain_param_array`. last = statystyka ostatniego treningu (Extra Training)."""
    o = blank()
    for g in gains:
        k, a, b = g["display_id"], g["effect_value_0"], g["effect_value_1"]
        if k in (1, 2):
            v = b if k == 1 else -b
            if 1 <= a <= 5:
                o["st"][a - 1] += v
            elif a in (10, 11, 20, 30):
                f = {10: "en", 11: "maxe", 20: "mood", 30: "sp"}[a]
                o[f] += v
            else:
                o["unk"].append((k, a, b))
        elif k == 4:
            o["bond"][str(a)] = o["bond"].get(str(a), 0) + b
        elif k == 6:
            o["hint"] += b
        elif k in (9, 37):
            o["status"].append(a)
        elif k == 24:                                       # zawsze także token w tym kolorze, jeśli jest na niego miejsce (sprawdzone na planszach z zapisów)
            o["god"], o["tok"] = {9040: 0, 9041: 1, 9042: 2}[a], 1
        elif k == 13:
            o["st"] = [x + a for x in o["st"]]
        elif k == 14:
            o["rnd"] = [a, b]
        elif k == 19:
            if last is not None and last < 5:
                o["st"][last] += a
            else:
                o["rnd"] = [1, a]
        elif k == 21:                                       # nagroda za wyścig, taka sama przy każdym wyborze
            o["race"] = True
        elif k == 12:
            o["end"] = True
        elif k not in (5, 8, 10, 15, 16):
            o["unk"].append((k, a, b))
    return o


def choices(rewards, last=None):
    """[[wyniki wyboru 1], [wyniki wyboru 2], …] z `choice_reward_array`."""
    d = {}
    for r in rewards:
        d.setdefault(r["select_index"], []).append(outcome(r["gain_param_array"], last))
    return [[o for i, o in enumerate(d[k]) if o not in d[k][:i]] for k in sorted(d)]     # wyniki różniące się tylko czymś, czego model nie liczy, są jednym


def from_text(e):
    """Nagroda eventu bez wyboru, odczytana z dziennika."""
    tx, o = "\n".join(x["text"] for x in e["effects"]), blank()
    g = load.gains_in(tx)
    o["st"], o["sp"] = [float(g[k]) for k in STATS], float(g["sp"])
    o["en"] = float(sum(int(x) for x in re.findall(r"Energy recovered by (\d+)", tx)) - sum(int(x) for x in re.findall(r"Energy went down by (\d+)", tx)))
    o["maxe"] = float(sum(int(x) for x in re.findall(r"Max Energy increased by (\d+)", tx)))
    o["mood"] = 1 if re.search(r"Mood (went up|remains)", tx) else -1 if "Mood went down" in tx else 0
    o["hint"] = float(sum(int(x) for x in re.findall(r"Gained (\d+) hint", tx)))
    o["_full"] = "Energy is full" in tx
    return o


# ---------------------------------------------------------------- katalog eventów (rośnie z każdą karierą)
def _key(t):
    return " ".join(t.split())


@functools.lru_cache(None)
def catalog():
    return json.loads(CAT.read_text(encoding="utf-8")) if CAT.exists() else {"karty": {}, "kon": {}, "raffle": [0, 0, 0, 0], "kariery": []}


def in_deck(car, e):
    return e["kind"] == "SupportCharaEvent" and e["details"].get("support_card_id") in car.deck.values() and _key(e["title"]) != "A Hint for Growth"


def update(cars):
    """Dopisuje do katalogu nagrody z nowych karier. Zwraca True, gdy coś doszło."""
    C, new = catalog(), False
    for car in cars:
        done = car.path.name.replace(".jsonl.gz", "")
        if done in C["kariery"] or not car.veteran:         # kariera w toku trafi do katalogu po zakończeniu
            continue
        C["kariery"].append(done)
        new = True
        n = collections.Counter()
        for e in car.events:
            if e["title"].startswith("Raffle Time") and e["effects"]:
                g = from_text(e)
                C["raffle"][3 if g["mood"] < 0 else 2 if not g["mood"] else 0 if max(g["st"]) >= 10 else 1] += 1
            if e["kind"] not in ("SupportCharaEvent", "MainCharaEvent") or _key(e["title"]) == "A Hint for Growth":
                continue
            obs = e.get("choice_observations") or []
            title = _key(e["title"])
            if e["kind"] == "SupportCharaEvent":
                c = e["details"].get("support_card_id")
                if c not in car.deck.values() or db()["supports"].get(c, {}).get("type") != 1:
                    continue
                sid = obs[0]["event"]["story_id"] if obs else 0
                rnd = 800000000 <= sid < 810000000          # losowy event postaci; reszta to łańcuch karty w stałej kolejności
                x = C["karty"].setdefault(str(c), {}).setdefault(title, {"nr": 0 if rnd else sid % 1000, "opcje": None})
                if sid:
                    x["sid"] = sid
                if not rnd and not sid:
                    x["_kol"] = x.get("_kol", []) + [n[c] + 1]
                n[c] += not rnd
            elif obs:
                x = C["kon"].setdefault(str(obs[0]["event"]["story_id"]), {"tytul": title, "opcje": None})
            else:
                continue
            if obs:
                x["opcje"] = choices(obs[-1]["choice_reward_array"])
            else:                                           # bez wyboru: największe zaobserwowane wartości (przy limicie gra pokazuje mniej)
                o, p = from_text(e), (x["opcje"] or [[blank()]])[0][0]
                p["st"] = [max(a, b, key=abs) for a, b in zip(o["st"], p["st"])]
                for k in ("sp", "en", "mood", "hint", "maxe"):
                    p[k] = max(o[k], p[k], key=abs)
                x["opcje"] = [[p]]
    if new:
        generic.cache_clear(), raffle.cache_clear()
        for evs in C["karty"].values():                     # numer w łańcuchu eventów bez wyboru: najczęstsza kolejność
            for x in evs.values():
                if x.get("_kol") and not x["nr"]:
                    x["nr"] = collections.Counter(x["_kol"]).most_common(1)[0][0]
        CAT.write_text(json.dumps(C, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return new


# ---------------------------------------------------------------- szanse wyników i raffle
def _same(o, e):
    """Jak bardzo wynik różni się od tego, co naprawdę wpisano w dzienniku (0 = zgodny)."""
    r = from_text(e)
    if o["god"] is not None:
        return 0 if o["god"] == (2 if r["st"][1] else 1 if r["st"][0] else 0) else 3
    if o["race"]:
        return 0 if r["_full"] else abs(o["en"] - r["en"])
    d = sum((a > 0) != (b > 0) or (a < 0) != (b < 0) for a, b in zip(o["st"], r["st"])) if not o["rnd"][0] else 0
    d += (o["mood"] > 0) != (r["mood"] > 0) or (o["mood"] < 0) != (r["mood"] < 0)
    d += (o["sp"] > 0) != (r["sp"] > 0)
    d += 0 if r["_full"] and o["en"] > 0 else 2 * (abs(o["en"] - r["en"]) > .25 * abs(o["en"]) + 3) if o["en"] <= 0 or r["en"] <= 0 else .5 * (r["en"] > o["en"] * 1.4)
    d += (o["hint"] > 0) != (r["hint"] > 0)
    tx = "\n".join(x["text"] for x in e["effects"])
    d += .5 * (bool([s for s in o["status"] if s != 102]) != bool(re.search(r"Acquired (?!Pure)|Afflicted", tx)))
    return d


def picked(opts, e):
    """(wybór, wynik) zgodny z dziennikiem albo None, gdy efektów jeszcze nie ma."""
    if not e.get("effects"):
        return None
    return min(((_same(o, e), i, j) for i, os in enumerate(opts) for j, o in enumerate(os)))[1:]


def pending(d):
    """Event z wyborem, na który czeka gra w tym zapisie, albo None."""
    return next((u for u in d["single_mode_load_common"].get("unchecked_event_array") or [] if len(u["event_contents_info"]["choice_array"]) > 1), None)


def many(o):
    return len({x["select_index"] for x in o["choice_reward_array"]}) > 1


def waiting(car):
    """Jak `pending`, ale także z dziennika: ok. 1/5 wyborów gra zapisuje tylko w events.json, bez śladu w zapisie tury. Efekty dochodzą dopiero po kliknięciu."""
    d = car.snaps[-1][2]
    u = pending(d)
    if u or not car.events:
        return u
    e, ci = car.events[-1], d["single_mode_load_common"]["chara_info"]
    o = (e.get("choice_observations") or [None])[-1]
    if not o or e.get("effects") or not many(o):
        return None
    end = ci["playing_state"] == 5
    same = o["turn"] == ci["turn"] and end == (o["playing_state"] == "TurnEnd")
    return o["event"] if ci["playing_state"] in (1, 5) and (same or end and o["turn"] == ci["turn"] + 1) else None


def snap_before(car, e, o):
    """(zapis sprzed wyboru, czy zmiana po nim dokładnie zgadza się z efektami eventu); dla eventów bez śladu w zapisie tury."""
    r, keys, best = from_text(e), ("speed", "stamina", "power", "guts", "wiz", "skill_point", "vital"), None
    want = list(r["st"]) + [r["sp"], r["en"]]
    for i, (t, _, d) in enumerate(car.snaps[:-1]):
        ci = d["single_mode_load_common"]["chara_info"]
        end = ci["playing_state"] == 5
        if ci["playing_state"] not in (1, 5) or not (t == o["turn"] and end == (o["playing_state"] == "TurnEnd") or end and t == o["turn"] - 1):
            continue
        nx = car.snaps[i + 1][2]["single_mode_load_common"]["chara_info"]
        w6 = want[:6] + [max(-ci["vital"], min(want[6], ci["max_vital"] - ci["vital"]))]      # „Energy recovered by 45” i „Mood went up” mogą trafić na limit
        mood = max(1, min(5, ci["motivation"] + max(-1, min(1, r["mood"]))))
        q = sum(abs(nx[k] - ci[k] - w) for k, w in zip(keys, w6)) + 5 * (nx["motivation"] != mood)
        if best is None or q <= best[0]:
            best = q, d
    return (best[1], best[0] == 0) if best else (None, False)


def rewards(car, sid, t):
    """(event z dziennika albo None, wybory) dla eventu o danym story_id w turze t; gdy gra jeszcze nie zapisała nagród, z katalogu. (e, None) = nieznane."""
    last = STATS.index(car.turns[t].chosen.name) if t in car.turns and car.turns[t].kind == "train" and car.turns[t].chosen else None
    L = [(o["turn"] - t, e, o) for e in reversed(car.events) for o in e.get("choice_observations") or [] if o["event"]["story_id"] == sid and o["turn"] - t in (0, 1)]
    if L:                                                   # przy evencie na końcu tury gra czasem podpisuje nagrody już następną turą
        _, e, o = min(L, key=lambda x: x[0])
        return e, choices(o["choice_reward_array"], last)
    x = catalog()["kon"].get(str(sid)) or next((x for evs in catalog()["karty"].values() for x in evs.values() if x.get("sid") == sid), None)
    if x is None and str(sid).startswith("50"):             # wspólne eventy wszystkich koni: nagrody jak u innego konia
        k = str(sid)[-3:]
        x = next((x for s, x in catalog()["kon"].items() if s[-3:] == k), None) if k in ("101", "102", "104", "708", "715") else None
        if x and k == "101":                                # Nowy Rok w 2. roku: +25 do statystyki, która zależy od konia
            x = {"opcje": [[dict(blank(), rnd=[1, 25])]] + x["opcje"][1:]}
    return None, x["opcje"] if x else None


def text(o):
    """Wynik wyboru jednym zdaniem."""
    sg = lambda v: f"{'+' if v >= 0 else '−'}{abs(v):.0f}"
    st, out = o["st"], []
    if len(set(st)) == 1 and st[0]:
        out.append(f"wszystkie staty {sg(st[0])}")
    else:
        out += [f"{PL[k]} {sg(v)}" for k, v in zip(STATS, st) if v]
    if o["rnd"][0]:
        out.append(f"{o['rnd'][0]} losowe staty +{o['rnd'][1]}")
    out += [f"{w} {sg(o[k])}" for k, w in (("sp", "SP"), ("en", "energia"), ("maxe", "maks. energia"), ("mood", "mood"), ("hint", "hint")) if o[k]]
    out += [("Akikawa" if k == str(AKIKAWA) else "bond") + f" +{v}" for k, v in o["bond"].items()]
    out += [STN.get(x, f"status {x}") for x in o["status"]]
    if o["god"] is not None:
        out.append("token " + "🔴🔵🟡"[o["god"]] if o["tok"] else "bez tokena")
    if o["end"]:
        out.append("koniec eventów tej karty")
    out += [f"nieznany efekt {x}" for x in o["unk"]]
    return ", ".join(out) or "bez efektu"


STN = {4: "Slow Metabolism", 5: "Slacker", 6: "Practice Poor", 7: "Hot Topic", 8: "Charming", 9: "Rising Star", 10: "Practice Perfect ○", 11: "Practice Perfect ◎", 102: "Pure Passion"}


def family(opts):
    """Wspólna nazwa powtarzalnych eventów, które u każdego konia mają inny tytuł."""
    a = [[(o["en"], o["sp"], tuple(o["status"])) for o in os] for os in opts]
    if len(opts) == 2 and any(4 in o["status"] for o in opts[1]):
        return "posilek"
    if len(opts) == 2 and len(opts[1]) == 2 and {o["en"] for o in opts[1]} in ({-5.0, -20.0}, {-10.0, -30.0}, {-15.0, -35.0}):
        return "wyscig"
    return None


P_OUT = {"wyscig": lambda o, os: .42 if o["en"] == max(x["en"] for x in os) else .58,      # Famitsu 2021: między 1/3 a 1/2 na mniejszą stratę
         "posilek": lambda o, os: .25 if 4 in o["status"] else .75}                         # źródła podają tylko, że jest szansa na Slow Metabolism


def probs(opts):
    """Szanse wyników każdego wyboru: [[p, …], …] i czy są pewne."""
    f, out = family(opts), []
    for os in opts:
        out.append([P_OUT[f](o, os) for o in os] if f and len(os) > 1 else [1 / len(os)] * len(os))
    return out


@functools.lru_cache(None)
def raffle():
    """Skumulowane szanse nagród raffle: wcześniejsze dane + własne kariery (zliczone w katalogu)."""
    w = np.array([x[1] for x in RAFFLE]) + catalog().get("raffle", [0] * 4)
    return np.cumsum(w / w.sum())


# ---------------------------------------------------------------- sparki rodziców
def sparks(car):
    """Niebieskie sparki obojga rodziców i dziadków: {statystyka: [gwiazdki]} z przyrostów w turze 1 (5 / 12 / 21 za ★ / ★★ / ★★★, razem zawsze 6). None = nieznane."""
    e = next((e for e in car.events if _key(e["title"]) == "Spark of Inspiration" and "legacies live on" in "\n".join(x["text"] for x in e["effects"])), None)
    if e is None:
        return None
    g = load.gains_in("\n".join(x["text"] for x in e["effects"]))
    L = []
    for i, k in enumerate(STATS):
        if g[k]:
            c = [q for n in range(1, 7) for q in itertools.combinations_with_replacement((3, 2, 1), n) if sum(SPARK0[x] for x in q) == g[k]]
            if not c:
                return None
            L.append((i, c))
    ok = [p for p in itertools.product(*[c for _, c in L]) if sum(len(q) for q in p) == 6]
    if not L or not ok:
        return None
    b = max(ok, key=lambda p: sum(x * x for q in p for x in q))
    return {i: list(q) for (i, _), q in zip(L, b)}


def inspiration(sp):
    """{31, 55: (przyrost [5], limit [5])}. Bez danych o rodzicach: przeciętny zestaw rozłożony po równo."""
    v, c = np.zeros(5), np.zeros(5)
    if sp is None:
        v[:], c[:] = 20.0, 3.0
    else:
        for i, q in sp.items():
            v[i], c[i] = sum(SPARK[x] for x in q), sum(SPARK_CAP[x] for x in q)
    return {t: (v + x, c + .6) for t, x in SPARK_X.items()}


# ---------------------------------------------------------------- eventy kart dla symulatora
OPT = 3                                                      # tyle wyborów mieści tablica
RND_W = .06                                                  # waga losowego eventu karty względem łańcucha (w karierze wypada ok. 2 z 10, a łańcuch 14 z 15)


def _mean(os, ps):
    """Średnia z wyników jednego wyboru: [st5, sp, energia, mood, hint, max energia, bond, status]."""
    v = np.zeros(12)
    for o, p in zip(os, ps):
        r = o["rnd"][0] * o["rnd"][1] / 5
        v += p * np.array([x + r for x in o["st"]] + [o["sp"], o["en"], o["mood"], o["hint"], o["maxe"], min(10, sum(o["bond"].values())) or 5.0,
                                                    o["pts"] + sum(STATUS.get(s, 0) for s in o["status"])])
    return v


@functools.lru_cache(None)
def generic():
    """Przeciętny event karty SSR według numeru w łańcuchu (0 = losowy): najlepszy wybór przy zwykłych wagach."""
    by = collections.defaultdict(list)
    for evs in catalog()["karty"].values():
        for x in evs.values():
            M = [_mean(os, ps) for os, ps in zip(x["opcje"], probs(x["opcje"]))]
            by[min(3, x["nr"])].append(max(M, key=lambda v: v[:5].sum() * 4.6 + v[5] * 1.7 + v[6] * 3 + v[7] * 40 + v[8] * 20 + v[11]))
    base = np.array([2.5] * 5 + [6.0, 5.0, .3, .8, 0, 5, 0])
    out = {}
    for n in range(4):
        m = np.mean(by[n], 0) if by[n] else base
        m[:5] = m[:5].mean()                                 # statystyki rozłożone po równo: nieznana karta nie może udawać karty na Speed
        out[n] = m
    return out


class Deck:
    """Eventy kart talii w tablicach: G [E, wybór, 12], card, prev (poprzedni w łańcuchu, -1 = brak), w (waga), nazwy."""

    def __init__(self, deck, known=True):
        C, G, self.card, self.prev, self.w, self.name = catalog()["karty"], [], [], [], [], []
        for i, c in enumerate(deck.ids):
            if deck.kind[i] != 1:
                continue
            evs = C.get(str(c), {}) if known else {}
            L = {}
            for t, x in evs.items():
                if x["nr"]:
                    L.setdefault(x["nr"], (t, x))
            need = 3 if deck.S[i]["rarity"] == 3 else 2
            last = -1
            for n in range(1, need + 1):
                t, x = L.get(n, (None, None))
                self._add(G, i, last, 1.0, t, x, n)
                last = len(G) - 1
            R = [(t, x) for t, x in evs.items() if not x["nr"]][:2]
            for t, x in R + [(None, None)] * (2 - len(R)):
                self._add(G, i, -1, RND_W, t, x, 0)
        self.n = len(G)
        self.G = np.array(G) if G else np.zeros((0, OPT, 12))
        self.card, self.prev, self.w = np.array(self.card, int), np.array(self.prev, int), np.array(self.w)

    def _add(self, G, i, prev, w, title, x, n):
        if x is None:
            M = [generic()[n]]
        else:
            M = [_mean(os, ps) for os, ps in zip(x["opcje"], probs(x["opcje"]))][:OPT]
        G.append(M + [M[0]] * (OPT - len(M)))
        self.card.append(i)
        self.prev.append(prev)
        self.w.append(w)
        self.name.append(title)

    def used(self, car, deck, n):
        """Które eventy kart już były przed turą n (z dziennika). Nieznany tytuł zajmuje następne wolne miejsce tej karty."""
        u = np.zeros(self.n, bool)
        for e in car.events:
            t = e.get("command_turn") or e.get("event_turn") or e["turn"]
            if t > n or not in_deck(car, e):
                continue
            c = e["details"]["support_card_id"]
            K = [k for k in range(self.n) if deck.ids[self.card[k]] == c]
            k = next((k for k in K if self.name[k] == _key(e["title"])), None)
            if k is None:
                k = next((k for k in K if self.name[k] is None and not u[k]), None)
            if k is not None:
                u[k] = True
        return u
