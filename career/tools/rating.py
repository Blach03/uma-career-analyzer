"""Ocena (rank score) i optymalny zakup skilli. Tabela statów: patrz knowledge/ocena.md."""
import collections, re
from load import db, STATS

R1 = [5, 8, 10, 13, 16, 18, 21, 24, 26, 28, 29, 30, 31, 33, 34, 35, 39, 41, 42, 43, 52, 55, 66, 68, 68]
R2 = [79, 80, 81, 83, 84, 85, 86, 88, 89, 90, 92, 93, 94, 96, 97, 98, 100, 101, 102, 103, 105, 106, 107, 109, 110, 111, 113, 114, 115,
      117, 118, 119, 121, 122, 123, 124, 126, 127, 128, 130, 131, 132, 134, 135, 136, 138, 139, 140, 141, 143, 144, 145, 147, 148, 149,
      151, 152, 153, 155, 156, 157, 159, 160, 161, 162, 164, 165, 166, 168, 169, 170, 172, 173, 174, 176, 177, 178, 179, 181, 182, 182]
SC = [0]
raw = 0
for c in range(1, 1201):
    raw += R1[c // 50]
    SC.append(int(raw / 10 + .5))
raw = 38413
for c in range(1201, 2001):
    raw += R2[(c - 1200) // 10]
    SC.append(int(raw / 10 + .5))
HINT = [0, .10, .20, .30, .35, .40]


def stat_score(x):
    return SC[max(0, min(2000, int(x)))]


def raw_of(x):
    """Punkty „włożone” w statystykę: powyżej 1200 przyrosty są o połowę mniejsze."""
    return x if x <= 1200 else 1200 + 2 * (x - 1200)


def shown_of(r):
    return r if r <= 1200 else 1200 + (r - 1200) / 2


def score_weights(final):
    """Ile oceny daje +1 surowy punkt każdej statystyki przy końcowych wartościach tej kariery."""
    w = {}
    for s in STATS:
        r = raw_of(final[s])
        w[s] = (stat_score(shown_of(r + 60)) - stat_score(shown_of(max(0, r - 60)))) / 120
    return w


def mult(a):
    return 1.1 if a >= 7 else .9 if a >= 5 else .8 if a >= 2 else .7


def skill_value(i, apt):
    s = db()["skills"][i]
    v = s["grade"]
    for grp in (("101", "102", "103", "104"), ("201", "202", "203", "204")):
        m = [mult(apt[t]) for t in grp if t in s["tags"]]
        if m:
            v *= max(m)
    return int(v + .5)


def unique_level(ci):
    """(level ulta, punkty oceny za jeden level)."""
    lv = next((s["level"] for s in ci["skill_array"] if db()["skills"].get(s["skill_id"], {}).get("rarity", 0) in (3, 4, 5)
               and str(s["skill_id"]).startswith("1")), 0)
    return lv, 170 if ci["rarity"] >= 3 else 120


def unique_bonus(ci):
    lv, v = unique_level(ci)
    return lv * v


COUNT = {"front runner": "101", "pace chaser": "102", "late surger": "103", "end closer": "104",
         "sprint": "201", "short": "201", "mile": "202", "medium": "203", "long": "204"}


class Shop:
    """Wszystko, co można było kupić przed końcowym zakupem: grupy (biały -> ◎ / złoty), koszty z hintami, ewolucje."""

    def __init__(self, car, value=None):
        self.car, D = car, db()["skills"]
        self.ci = ci = car.before_final_buy()
        self.budget = ci["skill_point"]
        self.apt = car.apt()
        self.val = value or (lambda i: skill_value(i, self.apt))
        self.own = {s["skill_id"] for s in ci["skill_array"]}
        fast = 0.1 if 7 in ci["chara_effect_id_array"] else 0  # Fast Learner
        tips = collections.defaultdict(dict)
        for t in ci["skill_tips_array"]:
            tips[t["group_id"]][t["rarity"]] = t["level"]
        card = db()["cards"].get(car.card, {})
        for sid, need in card.get("own", []):
            if need <= ci["talent_level"] and sid in D:
                tips[D[sid]["group"]].setdefault(D[sid]["rarity"], 0)
        by = collections.defaultdict(list)
        for i, s in D.items():
            if s["rarity"] <= 2 and s["rate"] > 0 and s["cost"]:
                by[s["group"]].append(i)
        self.groups = {}
        for g, rs in tips.items():
            ids = sorted(by.get(g, []), key=lambda i: D[i]["rate"])
            have = max([D[i]["rate"] for i in ids if i in self.own], default=0)
            base = [i for i in ids if i in self.own]
            opts, cost = [(0, base[-1] if base else None)], 0
            for i in ids:
                if D[i]["rate"] <= have:
                    continue
                r = D[i]["rarity"]
                lv = rs.get(r, 0 if r == 1 and 2 in rs else None)
                if lv is None:
                    break
                cost += int(D[i]["cost"] * (1 - HINT[min(lv, 5)] - fast) + 1e-6)
                opts.append((cost, i))
            if len(opts) > 1:
                self.groups[g] = opts
        # ewolucje
        self.evo = []
        cur = {x["condition_id"]: (x["current_count"], x["total_count"]) for x in ci["skill_upgrade_info_array"]}
        own_by_rank = {n: s for s, n in card.get("own", [])}
        for e in card.get("evo", []):
            b = own_by_rank.get(e["rank"])
            if b is None:
                continue
            gold = max([i for i in by.get(D[b]["group"], [])], key=lambda i: D[i]["rate"], default=b)
            need, dead = {}, []
            for num in sorted({c["num"] for c in e["conds"]}):
                alt = [c for c in e["conds"] if c["num"] == num]
                if any(cur.get(c["id"], (0, 1))[0] >= cur.get(c["id"], (0, 1))[1] for c in alt):
                    continue
                ok = None
                for c in alt:
                    m = re.search(r"at least (\d+) (.+?) skills?", c["text"])
                    tag = next((t for k, t in COUNT.items() if m and k in m[2].lower()), None)
                    if tag:
                        ok = (tag, int(m[1]), c["text"])
                        break
                if ok:
                    need[ok[0]] = max(need.get(ok[0], 0), ok[1])
                else:
                    dead.append(" / ".join(c["text"] for c in alt))
            self.evo.append({"skill": e["skill"], "base": gold, "need": need, "dead": dead, "conds": [c["text"] for c in e["conds"]]})

    def name(self, i):
        return db()["skills"][i]["name"]

    def cost_of(self, i):
        for o in self.groups.values():
            for c, k in o:
                if k == i:
                    return c
        return None

    def evolved(self, have):
        """Które ewolucje są spełnione przy danym zestawie skilli."""
        D, out = db()["skills"], []
        for e in self.evo:
            if e["dead"] or e["base"] not in have:
                continue
            if all(sum(t in D[i]["tags"] for i in have) >= n for t, n in e["need"].items()):
                out.append(e)
        return out

    def total(self, have):
        v = sum(self.val(i) for i in have)
        for e in self.evolved(have):
            v += self.val(e["skill"]) - self.val(e["base"])
        return v

    def solve(self, keep=(), budget=None, ban=()):
        """Plecak po grupach; osobno dla każdej kombinacji ewolucji (z licznikami wymaganych skilli)."""
        D, B = db()["skills"], budget or self.budget
        loose = [i for i in self.own if D[i]["rarity"] <= 2 and D[i]["group"] not in self.groups]
        cand = [e for e in self.evo if not e["dead"]]
        best = None
        for mask in range(1 << len(cand)):
            act = [e for k, e in enumerate(cand) if mask >> k & 1]
            tags = sorted({t for e in act for t in e["need"]})
            cap = [max(e["need"].get(t, 0) for e in act) for t in tags]
            st0 = tuple(min(c, sum(t in D[i]["tags"] for i in loose)) for t, c in zip(tags, cap))
            dp = {st0: {0: (0, ())}}
            force = set(keep) | {e["base"] for e in act}
            for g, opts in self.groups.items():
                f = [k for k, (c, i) in enumerate(opts) if i in force]
                use = opts[f[0]:] if f else [o for o in opts if o[1] not in ban]
                nd = {}
                for st, row in dp.items():
                    for c, i in use:
                        ns = st if i is None else tuple(min(cp, s + (t in D[i]["tags"])) for s, t, cp in zip(st, tags, cap))
                        v = self.val(i) if i else 0
                        tgt = nd.setdefault(ns, {})
                        for w, (vv, p) in row.items():
                            w2 = w + c
                            if w2 <= B and vv + v > tgt.get(w2, (-1,))[0]:
                                tgt[w2] = (vv + v, p + ((i,) if c else ()))
                # usuwanie zdominowanych stanów (tańszy i lepszy wygrywa)
                dp = {}
                for ns, row in nd.items():
                    top, keep_ = -1, {}
                    for w in sorted(row):
                        if row[w][0] > top:
                            top = row[w][0]
                            keep_[w] = row[w]
                    dp[ns] = keep_
            full = tuple(cap)
            if full in dp and dp[full]:
                w, (v, p) = max(dp[full].items(), key=lambda z: z[1][0])
                v += sum(self.val(e["skill"]) - self.val(e["base"]) for e in act) + sum(self.val(i) for i in loose)
                if best is None or v > best[0]:
                    best = (v, w, p, act)
        return {"value": best[0], "cost": best[1], "buy": list(best[2]), "evo": best[3]}

    def bought(self):
        """Co faktycznie kupiono na końcu (bez ewolucji – te są przeliczane na skill bazowy)."""
        _, fin, _ = self.car.final()
        evo = {e["skill"]: e["base"] for e in self.evo}
        fin = {evo.get(i, i) for i in fin}
        return {i for i in fin if i not in self.own and db()["skills"][i]["rarity"] <= 2}

    def own_base(self):
        return {i for i in self.own if db()["skills"][i]["rarity"] <= 2}

    def after(self, buy):
        D = db()["skills"]
        g = {D[i]["group"] for i in buy}
        return {i for i in self.own if D[i]["rarity"] <= 2 and D[i]["group"] not in g} | set(buy)


def rank_info(score):
    r = db()["ranks"]
    cur = [x for x in r if x[1] <= score][-1]
    nxt = next((x for x in r if x[1] > score), None)
    return cur[1], nxt[1] if nxt else None
