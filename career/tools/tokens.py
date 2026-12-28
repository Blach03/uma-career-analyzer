"""Grand Masters: wartość fragmentów (tokenów), kryształów i mądrości bogiń.

Zasady (GameTora + sprawdzone na danych kariery, patrz knowledge/scenariusz_grandmasters.md):
 * kolor kryształu = kolor LEWEGO elementu, typ: ~80% lewy, ~20% prawy
 * fragment +1, kryształ +2 (ten sam kolor) albo +3 (różne kolory) – tylko gdy trening daje daną statystykę
 * bogini: tylko kolor 1. albo 5. fragmentu; przy różnych wygrywa liczniejszy z tych dwóch, remis = 50/50
 * przy 7 fragmentach podwójny daje 1, przy 8 nic nie wpada
"""
import collections, functools, random
from load import STATS, frag, fail_rate, db

TYPES = STATS + ("sp",)
PCT = [0, 5, 8, 11, 13, 15]          # bonus treningu za poziom bogini
EDISC = [0, 10, 15, 18, 20, 23]      # czerwona: zniżka energii %
YEAR_END = {24: 1, 48: 2, 72: 3}     # tura -> wymagany poziom na wyścig końca roku
YE_SP, YE_HINT, YE_STAT = {1: 20, 2: 30, 3: 45}, {1: 1, 2: 2, 3: 3}, {1: 10, 2: 20, 3: 30}
NAME = {"R": "czerwona (Darley)", "B": "niebieska (Godolphin)", "Y": "żółta (Byerley)"}
ICON = {"R": "🔴", "B": "🔵", "Y": "🟡"}


def color(i):
    return "RBY"[(i - 1) // 8]


@functools.lru_cache(maxsize=400000)
def flat(board):
    """Oczekiwany płaski bonus do treningu: {typ: +x} dla planszy (krotka id fragmentów)."""
    f = [0.0] * 6
    lvl = [((i - 1) // 8, {(i - 1) % 8: 1.0}) for i in board]
    for _, d in lvl:
        for t, p in d.items():
            f[t] += p
    for _ in range(2):
        nxt = []
        for a, b in zip(lvl[::2], lvl[1::2]):
            size = 2 if a[0] == b[0] else 3
            d = collections.defaultdict(float)
            for t, p in a[1].items():
                d[t] += .8 * p
            for t, p in b[1].items():
                d[t] += .2 * p
            for t, p in d.items():
                f[t] += size * p
            nxt.append((a[0], dict(d)))
        lvl = nxt
    return tuple(f)


def goddess_probs(board):
    if len(board) < 8:
        return {}
    a, b = color(board[0]), color(board[4])
    if a == b:
        return {a: 1.0}
    n = collections.Counter(color(i) for i in board)
    return {a: 1.0} if n[a] > n[b] else {b: 1.0} if n[b] > n[a] else {a: .5, b: .5}


def add(board, frs):
    room = 8 - len(board)
    if room <= 0:
        return board
    if room == 1:
        frs = frs[:1]
    return board + tuple(frs[:room])


class Model:
    """Wspólny przelicznik „ile to jest warte” (w ocenie albo w L dla PvP) dla całej kariery."""

    def __init__(self, car, weights, sp, cfg, final=None):
        self.final = final      # końcowe staty -> dokładna krzywa oceny przy podmianach (None = wagi liniowe, PvP)
        self.car, self.w, self.sp, self.cfg = car, weights, sp, cfg
        self.T = {t: x for t, x in car.turns.items() if x.dec is not None}
        self.last = max(self.T)
        self.ptype = {p: db()["supports"].get(i, {}) for p, i in car.deck.items()}
        self.group = next((p for p, s in self.ptype.items() if s.get("type") in (2, 3)), None)
        best = []
        for t, x in self.T.items():
            tr = [self.gain(o.gain, x) for o in x.options if o.kind == "train" and o.enabled]
            if tr and t >= 12:
                best.append(max(tr))
        self.avg_best = sorted(best)[len(best) // 2] if best else 1
        self.e0 = self.avg_best / cfg["energy_per_cycle"]
        self._freq()
        self._calib()
        if car.gm:
            self.GV = {t: {g: self.goddess(g, t) for g in "RBY"} for t in self.T}
            mx = [max(sum(v.values()) for v in d.values()) for t, d in self.GV.items()]
            self.tempo = sum(mx) / len(mx) / 7.0      # wartość skrócenia cyklu o jedną turę

    # -- podstawowe przeliczniki ----------------------------------------
    def sw(self, s, cur):
        return self.sp if s == "sp" else self.w[s] * (2 if cur[s] >= 1200 else 1)

    def gain(self, g, T):
        return sum(self.sw(s, T.stats) * v for s, v in g.items() if s in TYPES)

    def energy(self, t):
        """Wartość 1 energii: spada do zera przy końcu kariery."""
        return self.e0 * max(0.0, min(1.0, (self.last - 1 - t) / 5))

    def curve(self, T, gain, minus, scale=1.0):
        """Poprawka: dokładna ocena podmiany `minus` na `gain` minus przybliżenie liniowe."""
        if not self.final:
            return 0.0
        from rating import raw_of, shown_of, stat_score
        d = 0.0
        for s in STATS:
            k = 2 if T.stats[s] >= 1200 else 1
            a, b = gain.get(s, 0) * k * scale, minus.get(s, 0) * k
            base = raw_of(self.final[s]) - b
            d += stat_score(shown_of(base + a)) - stat_score(shown_of(base)) - self.w[s] * a
        return d

    def path_curve(self, path):
        """To samo dla całej ścieżki cyklu: suma zmian statystyk względem faktycznych wyborów."""
        if not self.final:
            return 0.0
        from rating import raw_of, shown_of, stat_score
        dl = collections.Counter()
        for t, o, _, lab in path:
            T = self.T[t]
            if lab != "alt":
                continue
            old = T.chosen.gain if T.kind == "train" else (T.delta or {})
            for s in STATS:
                dl[s] += ((o.gain or {}).get(s, 0) - old.get(s, 0)) * (2 if T.stats[s] >= 1200 else 1)
        return sum(stat_score(shown_of(raw_of(self.final[s]) + v)) - stat_score(self.final[s]) - self.w[s] * v for s, v in dl.items())

    def e_gain(self, T, e, start=None):
        s = T.energy if start is None else start
        return (max(0, min(T.maxe, s + e)) - s) * self.energy(T.n)

    def _freq(self):
        """Jak często wybrany trening dawał daną statystykę (udział tur) – liczone w oknach po ~26 tur."""
        self.freq = {}
        for t in self.T:
            win = [x for n, x in self.T.items() if abs(n - t) <= 13]
            c = collections.Counter()
            for x in win:
                if x.kind == "train" and x.chosen:
                    c.update({s: 1 for s in TYPES if x.chosen.base.get(s)})
            self.freq[t] = {s: c[s] / len(win) for s in TYPES}

    def type_value(self, s, t):
        """Średnia wartość +1 (płaskiego bonusu) danego typu na jedną turę."""
        return self.freq[t][s] * self.sw(s, self.T[t].stats)

    # -- kalibracja mnożników z danych kariery ---------------------------
    def _new_rainbow(self, o, T):
        n = 0
        for p in o.partners:
            if p in self.ptype:
                own = db()["supports"].get(self.car.deck[p], {})
                ok = own.get("cmd") in (o.cmd, {601: 101, 602: 105, 603: 102, 604: 103, 605: 106}.get(o.cmd)) and T.bond.get(p, 0) >= 80
                n += not ok
        return n

    def _calib(self):
        ry, rr, bl = [], [], []
        for T in self.T.values():
            if not T.used or T.pre is T.dec:
                continue
            for a, b in zip(T.pre_options, T.options):
                if a.kind != "train" or not a.enabled or not b.enabled:
                    continue
                x, y = sum(a.base[s] for s in STATS), sum(b.base[s] for s in STATS)
                if x < 8:
                    continue
                if T.used == "R":
                    rr.append(y / x)
                if T.used == "Y":
                    n = self._new_rainbow(a, T)
                    if n:
                        ry.append((y / x) ** (1 / n))
            if T.used == "B" and T.kind == "train" and T.delta:
                n = sum(p in self.ptype for p in T.chosen.partners)
                if n:
                    ex = {s: T.delta[s] - T.chosen.gain.get(s, 0) for s in TYPES}
                    bl.append((sum(ex[s] for s in STATS) / n, ex["sp"] / n))
        avg = lambda l, d: sum(l) / len(l) if l else d
        self.mr = avg(rr, self.cfg["red_training_mult"])
        self.my = avg(ry, self.cfg["yellow_mult_per_card"])
        d = self.cfg["blue_per_card"]
        self.mb = (max(0, avg([x[0] for x in bl], d["stat"])), max(0, avg([x[1] for x in bl], d["sp"])))
        self.n_cal = (len(rr), len(ry), len(bl))

    # -- wartość pojedynczej opcji ---------------------------------------
    def option_value(self, o, T, energy=None, board=None, mult=1.0, de=0):
        """(staty+SP, energia, bond, % porażki). board != None -> przelicz bonus tokenów na inną planszę."""
        e = (T.energy if energy is None else energy)
        cfg = self.cfg
        if o.kind == "train":
            g = collections.Counter(o.gain)
            if mult != 1.0:
                for s in STATS:
                    g[s] += o.base[s] * (mult - 1)
            if board is not None:
                act, new = flat(tuple(T.board["frags"])), flat(tuple(board))
                for k, s in enumerate(TYPES):
                    if o.base.get(s):
                        g[s] += new[k] - act[k]
            f = o.fail
            if e != T.energy or de:
                f = fail_rate(o.cmd, o.level, e + de, o.fail - fail_rate(o.cmd, o.level, T.energy) if o.fail else 0)
            v = self.gain(g, T) * (1 - f / 100) - f / 100 * cfg["fail_penalty_sp"] * self.sp * 4
            bond = 0
            if T.n < cfg["bond_until_turn"]:
                for p in o.partners:
                    if p in self.ptype:
                        bond += max(0, min(80, T.bond.get(p, 0) + 7) - T.bond.get(p, 0))
            bv = bond * cfg["bond_sp_per_point"] * self.sp * (1 - T.n / cfg["bond_until_turn"])
            hv = (0.6 * cfg["hint_level_sp"] * self.sp) if o.hints else 0
            return v + hv, o.energy, bv, f
        if o.kind == "rest":
            return 0.0, (40 if o.note == "lato" else cfg["rest_energy"]), 0.0, 0
        if o.kind == "outing":
            return (cfg["outing_mood_sp"] * self.sp if T.mood < 5 else 0.0), cfg["outing_energy"], 0.0, 0
        if o.kind == "race":
            b = self.best_race(T)
            if not b:
                return 0.0, 0, 0.0, 0
            r = cfg["race_reward"][b[0]]
            avgw = sum(self.w.values()) / 5
            return r["stat"] * 1.3 * avgw + r["sp"] * 1.33 * self.sp, -cfg["race_energy"], 0.0, 0
        return 0.0, 0, 0.0, 0

    def best_race(self, T):
        apt, out = self.car.apt(), []
        c = _courses()
        for x in T.dec["single_mode_load_common"]["race_condition_array"]:
            p = db()["programs"].get(x["program_id"])
            if not p or p["grade"] not in (100, 200, 300) or x["program_id"] >= 2000:
                continue
            k = c.get(str(p["course"]))
            if not k:
                continue
            if apt[f"20{k['distanceType']}"] >= 6 and apt["turf" if k["surface"] == 1 else "dirt"] >= 6:
                out.append((p["grade"], p["name"]))
        return (f"G{min(out)[0] // 100}", min(out)[1]) if out else None

    def actual_value(self, T):
        """Wartość tego, co gracz zrobił (trening wg podglądu, reszta wg faktycznych zmian)."""
        if T.kind == "train" and T.chosen:
            return self.option_value(T.chosen, T)
        if T.kind == "rest":       # decyzję oceniamy po wartości oczekiwanej, nie po szczęściu
            return self.option_value(T.chosen, T)
        d = T.delta or collections.Counter()
        return self.gain(d, T), d["energy"], 0.0, 0

    # -- wartość bogini ---------------------------------------------------
    def goddess(self, g, t, parts=False):
        """Co dałoby wchłonięcie bogini g w turze t: {składnik: wartość}."""
        T, out = self.T[t], collections.OrderedDict()
        # poziomy liczone PRZYROSTOWO: późniejsze wchłonięcia zostają takie, jakie były naprawdę
        mine = 1 if T.used == g else 0
        lv0 = lambda x: max(0, x.levels[g] - mine)
        up = lambda x: min(5, lv0(x) + 1)
        fut = [x for n, x in self.T.items() if n > t and x.kind == "train" and x.chosen]
        out["poziom: % treningu"] = sum(self.sw(s, x.stats) * x.chosen.base[s] * (PCT[up(x)] - PCT[lv0(x)]) / 100 for x in fut for s in STATS)
        eb = T.pre_energy
        opts = [o for o in T.pre_options if o.kind == "train" and o.enabled]

        def best(m, e_add=0, per_card=None):
            r = []
            for o in opts:
                mm = m(o) if callable(m) else m
                v, de, bv, f = self.option_value(o, T, energy=min(T.maxe, eb + e_add), mult=mm)
                if per_card:
                    n = sum(p in self.ptype for p in o.partners)
                    v += n * (per_card[0] * sum(self.w.values()) / 5 + (per_card[1] + self.cfg["hint_level_sp"]) * self.sp)
                r.append(v + de * self.energy(t) + bv)
            return max(r) if r else 0.0

        race = self._race_gain(T)
        ye = YEAR_END.get(t)
        if g == "R":
            out["energia +50"] = (min(T.maxe, eb + 50) - eb) * self.energy(t)
            out["trening tej tury"] = max(0, best(self.mr, 50) - best(1.0))
            if race:
                out["+35% wyścigi tej tury"] = race * .35
            out["poziom: tańsza energia"] = sum(-x.chosen.energy * self.energy(x.n) * (EDISC[up(x)] - EDISC[lv0(x)]) / 100
                                                for x in fut if x.chosen.energy < 0)
        elif g == "Y":
            out["trening tej tury"] = max(0, best(lambda o: self.my ** self._new_rainbow(o, T)) - best(1.0))
        else:
            out["trening tej tury"] = max(0, best(1.0, per_card=self.mb) - best(1.0))
        for y, k in YEAR_END.items():
            if y >= t and y in self.T and lv0(self.T[y]) < k <= up(self.T[y]):
                out["próg poziomu na koniec roku"] = (YE_SP[k] * self.sp if g == "R" else YE_HINT[k] * self.cfg["hint_level_sp"] * self.sp
                                                      if g == "B" else YE_STAT[k] * sum(self.w.values()) / 5) * 1.2
        if t <= 77:                    # finałowy event T77: liczy się najwyższa bogini
            E = self.T[min(77, self.last)]
            hint = self.cfg["hint_level_sp"] * self.sp
            rew = lambda l: hint if l < 4 else 10 * sum(self.w.values()) + 40 * self.sp + 3 * hint + (hint if l >= 5 else 0)
            oth = max(v for k, v in E.levels.items() if k != g)
            d = rew(max(oth, up(E))) - rew(max(oth, lv0(E)))
            if d > 0:
                out["finałowy event (poziom 4/5)"] = d
        return out

    def _race_gain(self, T):
        """Staty/SP z wyścigów tej tury (razem z wyścigiem końca roku), bez bonusu czerwonej."""
        from load import gains_in
        g = collections.Counter()
        for e in self.car.events:
            tt = e.get("event_turn", e["turn"])
            if tt == T.n and e["title"].startswith(("After the", "Victory!")):
                x = gains_in("\n".join(z["text"] for z in e["effects"]))
                g.update({s: v for s, v in x.items() if v > 0})
        if T.n == self.last and T.dec is not T.last:
            g.update({s: v for s, v in (T.delta or {}).items() if s in STATS and v > 0})
        v = self.gain(g, T)
        return v / 1.35 if T.used == "R" else v

    def gv(self, g, t):
        return sum(self.GV[t][g].values())

    # -- wartość oczekiwana planszy (bez znajomości przyszłych ofert) ----
    def board_ev(self, board, t, rng):
        """EV planszy PO turze t: bonusy do treningów do końca cyklu + bogini - koszt czasu."""
        ts = [x for x in range(t + 1, self.last + 1) if x in self.T]
        if not ts:
            return 0.0
        cfg, best = self.cfg, None
        tv = {x: [self.type_value(s, x) for s in TYPES] for x in ts[:14]}
        fixed = goddess_probs(board)
        for want in ("RBY" if not fixed else "R"):
            tot = 0.0
            N = cfg["mc_samples"] if len(board) < 8 else 1
            for k in range(N):
                r = random.Random(f"{rng}:{want}:{k}")
                b, v = board, 0.0
                for j, x in enumerate(ts[:14]):
                    f = flat(b)
                    v += sum(a * c for a, c in zip(f, tv[x]))
                    if len(b) >= 8:
                        hold = [x] + [y for y in ts[j + 1:j + 3]]
                        pr = goddess_probs(b)
                        v += sum(p * max(self.gv(g, y) - self.tempo * i for i, y in enumerate(hold)) for g, p in pr.items())
                        v -= self.tempo * j
                        break
                    forced = self.T[x].forced and self.T[x].races
                    c = want if (not forced and r.random() < cfg["steer_prob"]) else r.choice("RBY")
                    fr = "RBY".index(c) * 8 + 1 + r.randrange(6)
                    b = add(b, (fr,) * (2 if forced or r.random() < cfg["double_prob"] else 1))
                tot += v
            tot /= N
            best = tot if best is None else max(best, tot)
        return best

    def token_values(self, T):
        """Wartość tokenów każdej opcji względem „nic nie wpada w tej turze”. Zwraca {opcja: (wartość, kolor-z-eventu)}."""
        if not self.car.gm or T.used or len(T.board["frags"]) >= 8 or T.n < 3:
            return {}
        b = tuple(T.board["frags"])
        zero = self.board_ev(b, T.n, T.n)
        return {id(o): self.board_ev(add(b, tuple(o.frags)), T.n, T.n) - zero for o in T.options if o.enabled and o.frags}

    # -- najlepsza ścieżka tokenów w cyklu (z perspektywy czasu) ---------
    def cycles(self):
        cur, out = [], []
        for t in sorted(self.T):
            T = self.T[t]
            if t >= 3:
                cur.append(T)
            if T.used:
                out.append(cur)
                cur = []
        return out

    def plan(self, cyc, forced_actual=False):
        """Przeszukuje wszystkie wybory w cyklu (te same oferty co w grze) i zwraca najlepszą ścieżkę."""
        end = cyc[-1]
        steps = [T for T in cyc[:-1]]
        beam = [(0.0, (), steps[0].energy if steps else 0, ())]
        for i, T in enumerate(steps):
            nxt = steps[i + 1] if i + 1 < len(steps) else end
            drift = (nxt.pre_energy if nxt is end else nxt.energy) - max(0, min(T.maxe, T.energy + self._spent(T)))
            new = {}
            for val, b, e, path in beam:
                for o, frs, lab in self._moves(T, forced_actual, len(b)):
                    if lab == "=":       # faktyczny wybór
                        if o.kind == "train":
                            v, de, bv, f = self.option_value(o, T, energy=e, board=b)
                        else:
                            v, de, bv, f = self.actual_value(T)
                            de = self._spent(T)
                    else:
                        v, de, bv, f = self.option_value(o, T, energy=e, board=b)
                    if lab == "alt" and (f > 35 or (o.kind != "train" and e + de < 0)):
                        continue
                    e2 = max(0, min(T.maxe, e + de))
                    e3 = max(0, min(max(T.maxe, nxt.maxe), e2 + drift))      # wyjście z Byerley podnosi maksimum
                    b2 = add(b, frs)
                    key = (b2, round(e3 / 6))
                    nv = val + v + bv
                    if key not in new or nv + e3 * self.energy(T.n) > new[key][0] + new[key][2] * self.energy(T.n):
                        new[key] = (nv, b2, e3, path + ((T.n, o, frs, lab),))
            # wiązka: osobno dla każdego układu kolorów slotów 1 i 5
            grp = collections.defaultdict(list)
            for x in new.values():
                b2 = x[1]
                grp[(color(b2[0]) if b2 else "-", color(b2[4]) if len(b2) > 4 else "-", len(b2))].append(x)
            beam = []
            k = max(12, self.cfg["beam"] // max(1, len(grp)))
            for xs in grp.values():
                xs.sort(key=lambda x: -(x[0] + x[2] * self.energy(T.n)))
                beam += xs[:k]
        res = []
        for val, b, e, path in beam:
            f = flat(b)
            if end.kind == "train" and end.chosen:
                a = flat(tuple(end.board["frags"]))
                val += sum((f[k] - a[k]) * self.sw(s, end.stats) for k, s in enumerate(TYPES) if end.chosen.base.get(s))
            pr = goddess_probs(b)
            en = self.energy(end.n)
            fix = {"R": (min(50, end.maxe - e) - min(50, end.maxe - end.pre_energy)) * en}   # +50 czerwonej przepada przy pełnej energii
            if pr:
                hold = [end.n] if forced_actual else self._holds(end.n)
                gval = sum(p * (fix.get(g, 0) + max(self.gv(g, y) - self.tempo * (y - end.n) for y in hold)) for g, p in pr.items())
            else:
                gval = max(self.gv(g, end.n) for g in "RBY") - self.tempo * (1 + (8 - len(b)) / 1.5) - .15 * max(self.gv(g, end.n) for g in "RBY")
            ev = (e - end.pre_energy) * max(self.energy(end.n), 0)
            res.append((val + gval + ev + self.path_curve(path), b, e, path, pr, gval))
        return res

    def _spent(self, T):
        """Zmiana energii od samej akcji (bez eventów w tej samej turze)."""
        return T.chosen.energy if T.kind == "train" and T.chosen else (T.delta or {}).get("energy", 0)

    def _holds(self, t):
        """Pełną planszę można przetrzymać – sensownie najwyżej 2 tury, do wyścigu końca roku."""
        return [y for y in range(t, t + 3) if y in self.T and (y == t or any(t < e <= t + 2 and y <= e for e in YEAR_END))]

    def _moves(self, T, actual_only, n):
        act = tuple(T.got)
        ch = T.chosen
        if ch is not None:
            yield ch, act, "="
            # event Progenitors: darmowy wybór koloru dodatkowego fragmentu
            if T.pick_event and not actual_only and len(act) > len(ch.frags) and n + len(ch.frags) < 8:
                k = len(ch.frags)
                x = act[k]
                for c in range(3):
                    y = c * 8 + (x - 1) % 8 + 1
                    if y != x:
                        yield ch, act[:k] + (y,) + act[k + 1:], "event"
        if actual_only or T.forced or (T.kind == "race" and self.cfg.get("keep_races", True)):
            return
        for o in T.options:
            if o.enabled and o is not ch:
                yield o, tuple(o.frags), "alt"


_c = None


def _courses():
    global _c
    if _c is None:
        import json
        from load import ROOT
        _c = json.loads((ROOT / "data" / "courses.json").read_text(encoding="utf-8"))
    return _c
