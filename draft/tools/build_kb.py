#!/usr/bin/env python3
"""Buduje bazę wiedzy (data/*.json) z:
  - data/raw/*.json  (dane Global z repo alpha123/uma-tools / Umalator: postacie, skille, geometria torów)
  - data/raw/SLS_Friends_Draft_Cheat_Sheet_v1.1.xlsx  (Twój cheat sheet)
  - data/draft_stats_s3*.csv (statystyki z drafter.uma.guide, sezon 3, starsze)
  - data/raw/drafter_ranked_s3.json (statystyki RANKED per koń × tor z drafter.uma.guide; odświeżanie: python tools/fetch_drafter.py)
Uruchom ponownie po podmianie plików w data/raw:  python3 tools/build_kb.py
"""
import csv, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"

try:
    import openpyxl
except ImportError:
    sys.exit("Brak openpyxl: pip install openpyxl")

umas_raw = json.load(open(RAW / "umas.json", encoding="utf-8"))
names = json.load(open(RAW / "skillnames.json", encoding="utf-8"))
skills = json.load(open(RAW / "skill_data.json", encoding="utf-8"))
courses = json.load(open(RAW / "course_data.json", encoding="utf-8"))
tracknames = json.load(open(RAW / "tracknames.json", encoding="utf-8"))
tracknames["10201"] = ["", "Longchamp"]  # brak w pliku nazw

GRADE = {1: "G", 2: "F", 3: "E", 4: "D", 5: "C", 6: "B", 7: "A", 8: "S"}
EFF = {27: "TargetSpeed", 31: "Accel", 21: "CurrentSpeed", 22: "CurrentSpeed", 9: "Recovery",
       28: "LaneSpeed", 37: "RandomGolds", 1: "Speed+", 2: "Stamina+", 3: "Power+", 4: "Guts+", 5: "Wit+"}
STAT = {1: "Speed", 2: "Stamina", 3: "Power", 4: "Guts", 5: "Wit"}
STYLE_FROM_ID = {1: "Front", 2: "Pace", 3: "Late", 4: "End"}

# Nazwy alternatywnych strojów tak, jak używa ich drafter.uma.guide / Twój Excel
ALIAS = {
    "100102": "Special Week (Summer)", "100103": "Special Week (Commander)", "100302": "Tokai Teio (Anime)",
    "100402": "Maruzensky (Summer)", "100502": "Fuji Kiseki (Ballroom)", "100602": "Oguri Cap (Christmas)",
    "100702": "Gold Ship (Summer)", "100802": "Vodka (Christmas)", "100902": "Daiwa Scarlet (Christmas)",
    "101002": "Taiki Shuttle (Camping)", "101102": "Grass Wonder (Fantasy)", "101302": "Mejiro McQueen (Anime)",
    "101303": "Mejiro McQueen (Summer)", "101402": "El Condor Pasa (Fantasy)", "101502": "T.M. Opera O (New Year)",
    "101602": "Narita Brian (Blaze)", "101702": "Symboli Rudolf (Festival)", "101802": "Air Groove (Wedding)",
    "101902": "Agnes Digital (Halloween)", "102002": "Seiun Sky (Ballroom)", "102102": "Tamamo Cross (Festival)",
    "102202": "Fine Motion (Wedding)", "102302": "Biwa Hayahide (Christmas)", "102402": "Mayano Top Gun (Wedding)",
    "102602": "Mihono Bourbon (Valentine)", "102702": "Mejiro Ryan (Valentine)", "103002": "Rice Shower (Halloween)",
    "103102": "Ines Fujin (Valentine)", "103402": "Inari One (Festival)", "103502": "Winning Ticket (Steampunk)",
    "103702": "Eishin Flash (Valentine)", "103802": "Curren Chan (Wedding)", "104002": "Gold City (Festival)",
    "104502": "Super Creek (Halloween)", "104602": "Smart Falcon (Grand Live)", "105002": "Narita Taishin (Steampunk)",
    "105202": "Haru Urara (New Year)", "105602": "Matikanefukukitaru (Full Armor)", "105802": "Meisho Doto (Halloween)",
    "105902": "Mejiro Dober (Camping)", "106002": "Nice Nature (Cheerleader)", "106102": "King Halo (Cheerleader)",
    "106702": "Satono Diamond (New Year)", "106802": "Kitasan Black (New Year)",
}
# skróty używane w społeczności / w Excelu
NICK = {
    "100602": ["XOguri", "X. Oguri", "Xmas Oguri", "Christmas Oguri"], "100402": ["SMaru", "Summer Maru"],
    "100401": ["Red Maru", "Maru"], "101402": ["Fantasy Pasa", "Fantasy El"], "102602": ["VBourbon", "Valentine Bourbon"],
    "102002": ["Ballroom Seiun"], "105202": ["NY Urara"], "106802": ["NY Kitasan", "Kitasan NY"],
    "103102": ["VInes", "Valentine Ines"], "105002": ["Steampunk Taishin"], "101002": ["Camping Taiki"],
    "105902": ["Camping Dober"], "102102": ["Festival Tamamo"],
}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower().replace("fesitval", "festival").replace("tm opera", "t.m. opera"))


def unique_id(oid):
    i = int(oid[1:-2]); v = int(oid[-2:])
    return str(100000 + 10000 * (v - 1) + i * 10 + 1)


# ---------------------------------------------------------------- warunki skilli
def parse_terms(cond):
    terms = dict()
    for t in cond.split("&"):
        m = re.match(r"([a-z_0-9]+)(==|!=|>=|<=|>|<)(-?\d+)", t)
        if m:
            terms.setdefault(m.group(1), []).append((m.group(2), int(m.group(3))))
    return terms


def parse_alt(alt):
    """Zwraca (warunek, precondition, cechy pierwszej gałęzi). Gałęzie OR są rozdzielone '@'."""
    cond = alt["condition"].split("@")[0]
    return cond, alt.get("precondition", ""), parse_terms(cond)


def branches(alt):
    return [parse_terms(b) for b in alt["condition"].split("@")]


BLOCKED_RELIABILITY = 0.65


def best_timing(alt, feat):
    best = (0.0, None, None)
    for terms in branches(alt):
        kind, pos = activation_pos(terms, alt["condition"], feat)
        q = timing_quality(kind, alt["effects"], pos, feat)
        if q > best[0] or best[1] is None:
            best = (q, kind, pos) if q >= best[0] else best
    # warunki wymagające bycia zablokowanym/otoczonym odpalają się rzadko (mecz 17.12: Budding Blossom Nishino Flower nie zadziałał)
    if re.search(r"blocked_(side|front)_continuetime|is_surrounded", alt["condition"] + " " + alt.get("precondition", "")):
        best = (best[0] * BLOCKED_RELIABILITY,) + tuple(best[1:])
    return best


def order_window(terms, n=10):
    """Przybliżony zakres pozycji (w % stawki 10 koni) wymagany przez warunek."""
    lo, hi = 0.0, 100.0
    for op, v in terms.get("order", []):
        r = v / n * 100
        if op in ("<=",): hi = min(hi, r)
        if op == "<": hi = min(hi, r - 10)
        if op == ">=": lo = max(lo, r - 10)
        if op == ">": lo = max(lo, r)
        if op == "==": lo, hi = max(lo, r - 10), min(hi, r)
    for op, v in terms.get("order_rate", []):
        if op in ("<=", "<"): hi = min(hi, v)
        if op in (">=", ">"): lo = max(lo, v)
    for k in terms:
        m = re.match(r"order_rate_(in|out)(\d+)_continue", k)
        if m:
            if m.group(1) == "in": hi = min(hi, int(m.group(2)))
            else: lo = max(lo, int(m.group(2)))
    return lo, hi


STYLE_RANGE = {"Front": (0, 20), "Pace": (20, 50), "Late": (50, 80), "End": (70, 100)}


def style_fit(lo, hi):
    out = {}
    for st, (a, b) in STYLE_RANGE.items():
        ov = max(0.0, min(hi, b) - max(lo, a))
        out[st] = round(min(1.0, ov / max(1.0, (b - a) * 0.5)), 2)
    return out


def describe_skill(sid):
    sd = skills.get(sid)
    if not sd:
        return None
    alts = []
    for a in sd["alternatives"]:
        cond, pre, terms = parse_alt(a)
        effs = [{"type": EFF.get(e["type"], str(e["type"])), "value": e["modifier"] / 10000} for e in a["effects"]]
        lo, hi = order_window({**parse_terms(pre), **terms})
        sf = style_fit(lo, hi)
        if any(k in terms for k in ("change_order_up_end_after", "change_order_up_finalcorner_after", "is_overtake", "overtake_target_time", "overtake_target_no_order_up_time")) or \
           ("change_order_onetime" in terms and terms["change_order_onetime"][0] == ("<", 0)):
            sf["Front"] = round(sf["Front"] * 0.4, 2); sf["Pace"] = round(sf["Pace"] * 0.9, 2)  # trzeba kogoś wyprzedzać
        alts.append({
            "effects": effs, "base_duration_s": a["baseDuration"] / 10000,
            "condition": a["condition"], "precondition": pre,
            "order_window_pct": [lo, hi], "style_fit": sf,
        })
    return {"id": sid, "name": names.get(sid, ["?"])[0], "rarity": sd["rarity"], "alternatives": alts}


# ---------------------------------------------------------------- geometria toru
def course_features(cid, c):
    D = c["distance"]
    p2 = D * 2 / 3
    corners = sorted(c["corners"], key=lambda x: x["start"])
    straights = sorted(c["straights"], key=lambda x: x["start"])
    fc = corners[-1] if corners else None
    fs = straights[-1]
    # cecha w momencie startu late-race (pozycja 2/3 dystansu)
    at_p2 = "straight"
    for k in corners:
        if k["start"] <= p2 < k["start"] + k["length"]:
            at_p2 = "final corner" if k is fc else "corner"
    if fs["start"] <= p2:
        at_p2 = "final straight"
    first_corner_after_p2 = None
    for k in corners:
        if k["start"] + k["length"] > p2:
            first_corner_after_p2 = max(p2, k["start"]); break
    first_straight_after_p2 = None
    for s in straights:
        if s["end"] > p2:
            first_straight_after_p2 = max(p2, s["start"]); break
    backstretch_in_p2 = any(s["frontType"] == 2 and s["end"] > p2 + 50 and s["start"] < D * 5 / 6 for s in straights)
    slopes = c.get("slopes", [])
    def slope_in(a, b, sign):
        return [s for s in slopes if (s["slope"] > 0) == (sign > 0) and s["start"] < b and s["start"] + s["length"] > a]
    return {
        "distance": D,
        "late_race_start_m": round(p2),
        "last_spurt_start_m": round(D * 5 / 6),
        "feature_at_late_race_start": at_p2,
        "final_corner_start_m": fc["start"] if fc else None,
        "final_corner_end_m": fc["start"] + fc["length"] if fc else None,
        "final_corner_delay_m": round(fc["start"] - p2) if fc else None,
        "final_straight_start_m": fs["start"],
        "final_straight_len_m": fs["end"] - fs["start"],
        "first_corner_in_late_race_m": round(first_corner_after_p2) if first_corner_after_p2 is not None else None,
        "first_straight_in_late_race_m": round(first_straight_after_p2) if first_straight_after_p2 is not None else None,
        "backstretch_in_late_race": backstretch_in_p2,
        "n_corners": len(corners),
        "uphill_in_late_race": bool(slope_in(p2, D, +1)),
        "downhill_mid_race": bool(slope_in(D / 6, p2, -1)),
        "downhill_after_60pct_mid": bool(slope_in(D * 0.6, p2, -1)),
        "threshold_stats": [STAT.get(x, x) for x in c.get("courseSetStatus", [])],
    }


def activation_pos(terms, cond, feat):
    """Gdzie (w metrach) skill najpewniej się odpali na danym torze. None = nie odpali / losowo."""
    D = feat["distance"]; p2 = feat["late_race_start_m"]
    fcs, fce = feat["final_corner_start_m"], feat["final_corner_end_m"]
    fss = feat["final_straight_start_m"]
    has = lambda k: k in terms
    val = lambda k: terms[k][0][1] if k in terms else None
    if any(k.endswith("_random") or "random" in k for k in terms):
        return ("random", None)
    if any(k.startswith("activate_count") for k in terms) and not has("remain_distance"):
        return ("skill-count trigger", None)
    if has("compete_fight_count"):
        return ("duel on final straight", fss)
    if has("change_order_up_end_after") and not has("is_finalcorner"):
        return ("after overtakes (late)", None)
    if has("remain_distance"):
        lows = [v for op, v in terms["remain_distance"] if op in ("<=", "<")]
        if lows:
            return ("fixed", D - min(lows))
    if has("is_last_straight_onetime"):
        return ("final straight", fss)
    if val("straight_front_type") == 2 and val("phase") == 2:
        return ("backstretch", p2 if feat["backstretch_in_late_race"] else None)
    if has("is_finalcorner_laterhalf"):
        return ("final corner 2nd half", (fcs + fce) / 2 if fcs is not None else None)
    if has("corner") and terms["corner"][0][0] == "==" and terms["corner"][0][1] > 0:
        return ("corner #%d" % terms["corner"][0][1], None)
    if has("is_finalcorner") and val("is_finalcorner") == 0:
        p = feat["first_corner_in_late_race_m"]
        if p is not None and feat["final_corner_start_m"] is not None and p < feat["final_corner_start_m"]:
            return ("late non-final corner", p)
        return ("late non-final corner", None)
    if has("is_finalcorner"):
        if val("is_finalcorner") == 1 and has("corner") and terms["corner"][0] == ("==", 0):
            return ("final straight", fss)
        if fcs is None:
            return ("final corner", None)
        if has("phase") and terms["phase"][0][1] >= 2:
            return ("final corner", max(fcs, p2))
        return ("final corner", fcs)
    if has("phase") and terms["phase"][0][0] in (">=", "==") and terms["phase"][0][1] == 2:
        if has("corner") and terms["corner"][0][0] == "!=":
            return ("late corner", feat["first_corner_in_late_race_m"])
        if has("corner") and terms["corner"][0] == ("==", 0):
            return ("late straight", feat["first_straight_in_late_race_m"])
        return ("late race start", p2)
    if has("phase") and terms["phase"][0] == ("==", 1):
        return ("mid race", D * 0.5)
    if has("distance_rate"):
        lo = max(v for op, v in terms["distance_rate"] if op in (">=", ">")) if any(op in (">=", ">") for op, v in terms["distance_rate"]) else 0
        return ("distance %d%%" % lo, D * lo / 100)
    return ("other", None)


def timing_quality(kind, effects, pos, feat):
    """0..1 – jak dobrze efekt trafia w moment, w którym ma sens."""
    if pos is None:
        return {"random": 0.35, "skill-count trigger": 0.6, "after overtakes (late)": 0.6}.get(kind, 0.0)
    D = feat["distance"]; p2 = feat["late_race_start_m"]
    is_acc = any(e["type"] == "Accel" for e in effects)
    is_spd = any(e["type"] in ("TargetSpeed", "CurrentSpeed") for e in effects)
    is_rec = any(e["type"] == "Recovery" for e in effects)
    if is_acc:
        d = pos - p2
        if d < -60:  # przyspieszenie w mid-race prawie nic nie daje
            return 0.15
        if d <= 40: return 1.0
        if d <= 90: return 0.6
        if d <= 150: return 0.45
        if d <= 250: return 0.35
        if d <= 400: return 0.25
        return 0.15
    if is_spd:
        if pos >= p2:
            return 0.9 if pos < D - 120 else 0.6
        if pos >= D * 0.5:
            return 0.8   # carryover / pozycjonowanie
        return 0.6
    if is_rec:
        return 0.7 if pos < D * 0.75 else 0.3
    return 0.4



# ---------------------------------------------------------------- evolution skille
# Każdy strój ma 2 evolution skille (id = <outfit>111 / <outfit>211, rarity 6). Ich warunki zależą od toru
# (dystans, nawierzchnia, track_id, kierunek), stylu i losowej fazy/zakrętu – więc liczymy wartość per tor × styl.
EVO_STYLE = {1: "Front", 2: "Pace", 3: "Late", 4: "End"}
EVO_DIST = {1: "Sprint", 2: "Mile", 3: "Medium", 4: "Long"}
EVO_SOFT = {"season", "post_number", "ground_condition", "popularity", "random_lot", "base_power", "is_badstart",
            "temptation_opponent_count_behind", "near_count", "is_surrounded", "blocked_side_continuetime",
            "blocked_front_continuetime", "infront_near_lane_time", "behind_near_lane_time", "is_behind_in",
            "hp_per", "distance_diff_top", "distance_diff_rate", "bashin_diff_behind"}
REC_DIST = {"Sprint": 0.4, "Mile": 0.6, "Medium": 1.0, "Long": 1.3}


def _cmp(op, a, b):
    return {"==": a == b, "!=": a != b, ">=": a >= b, "<=": a <= b, ">": a > b, "<": a < b}[op]


def evo_applicable(terms, style, c, dist_type, surf):
    """Twarde ograniczenia warunku: styl, dystans, nawierzchnia, tor, kierunek. Zwraca mnożnik 0..1."""
    for op, v in terms.get("running_style", []):
        if not _cmp(op, {"Front": 1, "Pace": 2, "Late": 3, "End": 4}[style], v): return 0.0
    for op, v in terms.get("distance_type", []):
        if not _cmp(op, {"Sprint": 1, "Mile": 2, "Medium": 3, "Long": 4}[dist_type], v): return 0.0
    for op, v in terms.get("ground_type", []):
        if not _cmp(op, 1 if surf == "Turf" else 2, v): return 0.0
    for op, v in terms.get("track_id", []):
        if not _cmp(op, c["raceTrackId"], v): return 0.0
    for op, v in terms.get("rotation", []):
        if not _cmp(op, c["turn"], v): return 0.0
    m = 1.0
    if any(k in EVO_SOFT for k in terms): m *= 0.6   # zależy od przebiegu wyścigu / losowania – niepewne
    if "season" in terms: m *= 0.8
    return m


def evo_intervals(terms, c, feat):
    """Przedziały [m] toru, w których warunek może się odpalić (dla warunków losowych/fazowych)."""
    D = feat["distance"]; p2 = feat["late_race_start_m"]
    ph = [(0, D / 6), (D / 6, p2), (p2, D * 5 / 6), (D * 5 / 6, D)]
    lo, hi = 0, D
    g = lambda k: terms[k][0][1]
    if "phase_random" in terms and 0 <= g("phase_random") <= 3: lo, hi = ph[g("phase_random")]
    elif "phase_firsthalf_random" in terms and 0 <= g("phase_firsthalf_random") <= 3:
        a, b = ph[g("phase_firsthalf_random")]; lo, hi = a, (a + b) / 2
    elif "phase_laterhalf_random" in terms and 0 <= g("phase_laterhalf_random") <= 3:
        a, b = ph[g("phase_laterhalf_random")]; lo, hi = (a + b) / 2, b
    elif "phase" in terms:
        for op, v in terms["phase"]:
            if op == "==": lo, hi = ph[v]
            elif op in (">=", ">"): lo = max(lo, ph[min(3, v if op == ">=" else v + 1)][0])
    if "is_lastspurt" in terms and g("is_lastspurt") == 1: lo = max(lo, D * 5 / 6)
    for op, v in terms.get("distance_rate", []):
        if op in (">=", ">"): lo = max(lo, D * v / 100)
        if op in ("<=", "<"): hi = min(hi, D * v / 100)
    corners = sorted(c["corners"], key=lambda x: x["start"])
    straights = sorted(c["straights"], key=lambda x: x["start"])
    shape = None
    if terms.get("is_finalcorner_random") or terms.get("is_finalcorner") == [("==", 1)]:
        shape = [(corners[-1]["start"], corners[-1]["start"] + corners[-1]["length"])] if corners else []
        if terms.get("corner") == [("==", 0)]: shape = [(feat["final_straight_start_m"], D)]
    elif any(k in terms for k in ("all_corner_random", "corner_random")) or terms.get("corner") == [("!=", 0)]:
        shape = [(k["start"], k["start"] + k["length"]) for k in corners]
    elif "straight_random" in terms or terms.get("corner") == [("==", 0)]:
        shape = [(s["start"], s["end"]) for s in straights]
    elif "down_slope_random" in terms:
        shape = [(s["start"], s["start"] + s["length"]) for s in c.get("slopes", []) if s["slope"] < 0]
    elif "up_slope_random" in terms:
        shape = [(s["start"], s["start"] + s["length"]) for s in c.get("slopes", []) if s["slope"] > 0]
    if shape is None:
        return [(lo, hi)]
    out = [(max(a, lo), min(b, hi)) for a, b in shape if min(b, hi) > max(a, lo)]
    return out


def evo_class_quality(terms, cond, eff, feat, c):
    """Jakość timingu (0..1) dla jednego efektu na torze, dla jednej gałęzi warunku."""
    randomish = any("random" in k for k in terms) or ("phase" in terms and "is_finalcorner" not in terms and "corner" not in terms
                                                       and not any(k in terms for k in ("remain_distance", "is_last_straight_onetime", "straight_front_type")))
    if randomish or "is_lastspurt" in terms or "distance_rate" in terms:
        ivs = evo_intervals(terms, c, feat)
        if not ivs: return 0.0
        pts = [a + (b - a) * (i + .5) / 4 for a, b in ivs for i in range(4)]
        q = sum(timing_quality("x", [eff], p, feat) for p in pts) / len(pts)
        return q * (0.85 if any(k in terms for k in ("all_corner_random", "corner_random")) else 1.0)
    kind, pos = activation_pos(terms, cond, feat)
    if pos is None and kind in ("other", "random"):
        if "always" in terms: return 0.3
        return 0.4
    return timing_quality(kind, [eff], pos, feat)


def evo_strengths(effects):
    """Siła każdej klasy efektu 0..1 (wartości w m/s, m/s^2, ułamek staminy)."""
    out = {}
    for e in effects:
        v = e["value"]
        if e["type"] == "Accel": out["Accel"] = max(out.get("Accel", 0), min(1.0, v / 0.4))
        elif e["type"] in ("TargetSpeed", "CurrentSpeed") and v > 0: out["Speed"] = max(out.get("Speed", 0), min(1.0, max(0.0, v - 0.05) / 0.4))
        elif e["type"] == "Recovery" and v > 0: out["Recovery"] = max(out.get("Recovery", 0), min(0.5, v / 0.15))
        elif e["type"] == "LaneSpeed": out["Lane"] = 0.12
    return out


def evolution_values(alts, c, feat, dist_type, surf):
    """alts: dopuszczalne alternatywy skilla. Zwraca {styl: wartość 0..~1.3} na danym torze."""
    res = {s: 0.0 for s in STYLE_FROM_ID.values()}
    for a in alts:
        effs = [{"type": EFF.get(e["type"], str(e["type"])), "value": e["modifier"] / 10000} for e in a["effects"]]
        st = evo_strengths(effs)
        if not st: continue
        pre = parse_terms(a.get("precondition", ""))
        for br in a["condition"].split("@"):
            terms = parse_terms(br)
            lo, hi = order_window({**pre, **terms})
            sf = style_fit(lo, hi)
            if any(k in terms for k in ("change_order_up_end_after", "change_order_up_finalcorner_after", "is_overtake", "overtake_target_time")) or \
               ("change_order_onetime" in terms and terms["change_order_onetime"][0] == ("<", 0)):
                sf["Front"] *= 0.4; sf["Pace"] *= 0.9
            for style in res:
                ap = evo_applicable({**pre, **terms}, style, c, dist_type, surf)
                if ap == 0 or sf[style] == 0: continue
                vals = []
                for e in effs:
                    cls = {"Accel": "Accel", "TargetSpeed": "Speed", "CurrentSpeed": "Speed", "Recovery": "Recovery", "LaneSpeed": "Lane"}.get(e["type"])
                    if cls not in st: continue
                    s_ = st[cls]
                    if cls == "Recovery": s_ *= REC_DIST[dist_type]
                    q = 0.6 if cls == "Lane" else evo_class_quality(terms, br, e, feat, c)
                    vals.append(s_ * q)
                if not vals: continue
                vals.sort(reverse=True)
                v = (vals[0] + 0.3 * sum(vals[1:])) * sf[style] * ap
                res[style] = max(res[style], v)
    return res


# ---------------------------------------------------------------- Excel
wb = openpyxl.load_workbook(RAW / "SLS_Friends_Draft_Cheat_Sheet_v1.1.xlsx", data_only=True)


def sheet_rows(ws):
    hdr = [str(c.value).strip() if c.value is not None else None for c in ws[1]]
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r and r[0] not in (None, ""):
            yield {h: v for h, v in zip(hdr, r) if h}


excel_tracks = list(sheet_rows(wb["Tracks"]))
excel_umas = {norm(r["Uma"]): r for r in sheet_rows(wb["Umas"])}

for sh, fn in [("Skills (Greens)", "skills_green.csv"), ("Skills (Blue)", "skills_blue.csv"), ("Skills (Yellow)", "skills_yellow.csv")]:
    ws = wb[sh]
    with open(OUT / fn, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        for r in ws.iter_rows(values_only=True):
            if any(c not in (None, "") for c in r):
                w.writerow(["" if c is None else str(c).replace("\n", "; ") for c in r])

# ---------------------------------------------------------------- tory
COURSE_LABEL = {1: "", 2: "Inner", 3: "Outer", 4: "Outer→Inner"}
TURN = {1: "Right", 2: "Left", 4: "Straight"}
tracks = {}
for cid, c in courses.items():
    loc = tracknames.get(str(c["raceTrackId"]), ["", str(c["raceTrackId"])])[1]
    surf = "Turf" if c["surface"] == 1 else "Dirt"
    dist_type = {1: "Sprint", 2: "Mile", 3: "Medium", 4: "Long"}[c["distanceType"]]
    label = COURSE_LABEL.get(c["course"], "")
    key = f"{loc} {c['distance']} {surf}" + (f" ({label})" if label else "")
    feat = course_features(cid, c)
    tracks[key] = {"id": cid, "name": key, "racecourse": loc, "distance": c["distance"], "surface": surf,
                   "distance_type": dist_type, "direction": TURN.get(c["turn"], "?"), "inner_outer": label or None,
                   **feat, "excel": None}

# dopasowanie wierszy Excela
for r in excel_tracks:
    loc = str(r["Location"]).strip()
    dist_raw = str(r["Distance"]).strip()
    m = re.match(r"(\d+)(?:\.0)?\s*(?:\((\w+)\))?", dist_raw)
    dist, io = int(m.group(1)), (m.group(2) or "").capitalize()
    surf = str(r["Surface"]).strip()
    cands = [t for t in tracks.values() if t["racecourse"] == loc and t["distance"] == dist and t["surface"] == surf]
    if io:
        cands = [t for t in cands if (t["inner_outer"] or "") == io] or cands
    rec = {k: (v.strip() if isinstance(v, str) else v) for k, v in r.items()}
    if cands:
        cands[0]["excel"] = rec
    else:
        key = f"{loc} {dist} {surf}" + (f" ({io})" if io else "")
        tracks[key] = {"id": None, "name": key, "racecourse": loc, "distance": dist, "surface": surf,
                       "distance_type": rec.get("Type"), "direction": rec.get("Handed"), "inner_outer": io or None,
                       "excel": rec, "note": "Brak w danych Global (Umalator) – tor spoza puli draftu Global"}

# ---------------------------------------------------------------- dziedziczone unikaty
INHERIT_NOTES = json.load(open(ROOT / "data" / "inherit_notes.json", encoding="utf-8"))
inherits = []
for oid_char, ch in umas_raw.items():
    for oid in ch["outfits"]:
        uid = unique_id(oid)
        iid = str(int(uid) + 800000)
        d = describe_skill(iid)
        if not d:
            continue
        d["from_outfit"] = oid
        d["from_uma"] = ALIAS.get(oid, ch["name"][1])
        d["notes"] = INHERIT_NOTES.get(d["name"], {})
        fits = {}
        for t in tracks.values():
            if t.get("id") is None:
                continue
            per_alt = [best_timing(a, t) for a in d["alternatives"]]
            for a, pa in zip(d["alternatives"], per_alt):
                a.setdefault("track_timing", {})[t["name"]] = round(pa[0], 2)
            q, kind, pos = max(per_alt, key=lambda x: x[0])
            fits[t["name"]] = {"when": kind, "pos_m": None if pos is None else round(pos),
                               "delay_vs_late_race_m": None if pos is None else round(pos - t["late_race_start_m"]),
                               "timing": round(q, 2)}
        d["track_timing"] = fits
        inherits.append(d)

# ---------------------------------------------------------------- statystyki draftu
def load_csv(fn):
    p = OUT / fn
    return {r["uma"]: r for r in csv.DictReader(open(p, encoding="utf-8"))} if p.exists() else {}

stats = load_csv("draft_stats_s3.csv")
stats_sprint = load_csv("draft_stats_s3_sprint.csv")

# ---------------------------------------------------------------- statystyki RANKED z drafter.uma.guide (tools/fetch_drafter.py)
# Per koń: ogólne (mecze, punkty, podia) + per tor (wyścigi, 1. miejsca, podia) + per dystans×nawierzchnia + per styl.
# W API pola per tor: games = wyścigi, wins = 1. miejsca, losses = miejsca na podium (nazwa myląca; suma = podiumPlacements).
RANKED_FILE = RAW / "drafter_ranked_s3.json"
ranked_by_id, ranked_meta = {}, {}
if RANKED_FILE.exists():
    RK = json.load(open(RANKED_FILE, encoding="utf-8"))
    SMAP = {"front": "Front", "pace": "Pace", "late": "Late", "end": "End"}
    for e in RK["entries"]:
        ranked_by_id[e["umaId"]] = {
            "gp": e["games"], "w": e["wins"], "pts": e["pointsScored"], "scoring": e["scoringMatches"], "podium": e["podiumPlacements"],
            "first": e["firstPlaceFinishes"], "second": e["secondPlaceFinishes"], "third": e["thirdPlaceFinishes"], "mvp": e["mvpMatches"],
            "pick": e["pickedCount"], "ban": e["bannedCount"], "preban": e["preBannedCount"], "presence": e["presenceCount"],
            "races": 0, "race_first": 0, "race_podium": 0, "types": {}, "tracks": {}, "styles": {}}
    for e in RK.get("umaStyleEntries", []):
        st, r = SMAP.get(e.get("runningStyle")), ranked_by_id.get(e["umaId"])
        if st and r:
            r["styles"][st] = [e["games"], e["pointsScored"], e["podiumPlacements"], e["firstPlaceFinishes"]]
    # mapowanie (hipodrom, dystans, nawierzchnia, wariant) -> nazwa toru z tracks.json
    def _io(v): return {"Outer to Inner": "Outer→Inner"}.get(v, v)
    tk_idx = {}
    for t in tracks.values():
        if t.get("id") is None: continue
        tk_idx.setdefault((t["racecourse"].lower(), t["distance"], t["surface"]), []).append(t)
    unmatched = 0
    for e in RK["umaTrackDistanceEntries"]:
        r = ranked_by_id.get(e["umaId"])
        if not r: continue
        cands = tk_idx.get((e["trackKey"], e["distance"], e["surface"]), [])
        tt = [t for t in cands if (t.get("inner_outer") or None) == _io(e.get("variant"))] or (cands if len(cands) == 1 else [])
        if not tt:
            unmatched += e["games"]; continue
        t = tt[0]
        g, w1, pod = e["games"], e["wins"], e["losses"]
        r["races"] += g; r["race_first"] += w1; r["race_podium"] += pod
        r["tracks"][t["name"]] = [g, w1, pod]
        k = f"{t['distance_type']}|{t['surface']}"
        a = r["types"].setdefault(k, [0, 0, 0]); a[0] += g; a[1] += w1; a[2] += pod
    tot_races = sum(r["races"] for r in ranked_by_id.values())
    ranked_meta = {
        "season": RK.get("_meta", {}).get("season"), "mode": RK.get("mode"), "matches": RK["summary"]["totalMatchesIncluded"],
        "base_ppg": round(sum(r["pts"] for r in ranked_by_id.values()) / max(1, sum(r["gp"] for r in ranked_by_id.values())), 3),
        "base_first": round(sum(r["race_first"] for r in ranked_by_id.values()) / max(1, tot_races), 4),
        "base_podium": round(sum(r["race_podium"] for r in ranked_by_id.values()) / max(1, tot_races), 4),
        "tracks": {}}
    # popularność torów (pick/ban/wildcard) – przydatne do /mapy
    for te in RK.get("trackEntries", []):
        for b in te.get("distanceBreakdown", []):
            cands = tk_idx.get((te["trackKey"], b["distance"], b["surface"]), [])
            tt = [t for t in cands if (t.get("inner_outer") or None) == _io(b.get("variant"))] or (cands if len(cands) == 1 else [])
            if tt:
                ranked_meta["tracks"][tt[0]["name"]] = {"races": b["raceCount"], "picks": b["pickedCount"], "bans": b["bannedCount"], "wildcards": b["wildcardCount"]}
    json.dump(ranked_meta, open(OUT / "ranked_meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"Ranked S3: {ranked_meta['matches']} meczów, {len(ranked_by_id)} koni, wyścigów nieprzypisanych do toru: {unmatched} / {sum(e['games'] for e in RK['umaTrackDistanceEntries'])}")

# ---------------------------------------------------------------- konie
umas = []
for cid, ch in umas_raw.items():
    base = ch["name"][1]
    for oid, o in ch["outfits"].items():
        alias = ALIAS.get(oid, base if oid.endswith("01") else f"{base} {o['epithet']}")
        a = o["aptitudes"]
        apt = {"Sprint": GRADE[a[0]], "Mile": GRADE[a[1]], "Medium": GRADE[a[2]], "Long": GRADE[a[3]],
               "Front": GRADE[a[4]], "Pace": GRADE[a[5]], "Late": GRADE[a[6]], "End": GRADE[a[7]],
               "Turf": GRADE[a[8]], "Dirt": GRADE[a[9]]}
        uq = describe_skill(unique_id(oid))
        uq_timing = {}
        if uq:
            for t in tracks.values():
                if t.get("id") is None:
                    continue
                per_alt = [best_timing(a, t) for a in uq["alternatives"]]
                for a, pa in zip(uq["alternatives"], per_alt):
                    a.setdefault("track_timing", {})[t["name"]] = round(pa[0], 2)
                best, best_kind, best_pos = max(per_alt, key=lambda x: x[0])
                uq_timing[t["name"]] = {"when": best_kind, "pos_m": None if best_pos is None else round(best_pos), "timing": round(best, 2)}
        evos = []
        for suf in ("111", "211"):
            ed = describe_skill(oid + suf)
            if not ed: continue
            raw_alts = skills[oid + suf]["alternatives"]
            fit = {}
            for t in tracks.values():
                if t.get("id") is None: continue
                vals = evolution_values(raw_alts, courses[t["id"]], t, t["distance_type"], t["surface"])
                vals = {k: round(v, 3) for k, v in vals.items() if v > 0.005}
                if vals: fit[t["name"]] = vals
            ed["fit"] = fit
            for a in ed["alternatives"]: a.pop("style_fit", None)
            evos.append(ed)
        awak = []
        for sid in o.get("awakenings", []):
            sd = skills.get(sid)
            awak.append({"id": sid, "name": names.get(sid, ["?"])[0], "gold": bool(sd and sd["rarity"] == 2)})
        ex = excel_umas.get(norm(alias)) or excel_umas.get(norm(alias.replace("T.M.", "Tm")))
        st = stats.get(alias)
        umas.append({
            "id": oid, "name": alias, "base_name": base, "epithet": o["epithet"], "nicknames": NICK.get(oid, []),
            "default_style": STYLE_FROM_ID.get(o.get("strategy")), "star": o.get("rarity"),
            "aptitudes": apt,
            "unique": uq, "unique_track_timing": uq_timing,
            "evolutions": evos,
            "potential_skills": awak,
            "excel_notes": None if not ex else {k: (str(v).replace("\n", "; ") if v is not None else None)
                                                  for k, v in ex.items() if k in ("Unique Effect", "Conditions Basic", "Position", "When", "Growths", "Notable Skills and Notes", "Base Pink Spark Odds", "Released")},
            "draft_stats_s3": st,
            "draft_stats_s3_sprint": stats_sprint.get(alias),
            "ranked_s3": ranked_by_id.get(oid),
        })

umas.sort(key=lambda u: u["id"])
json.dump(umas, open(OUT / "umas.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(sorted(tracks.values(), key=lambda t: (t["racecourse"], t["surface"], t["distance"])),
          open(OUT / "tracks.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(inherits, open(OUT / "inherit_uniques.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"umas: {len(umas)}  tracks: {len(tracks)}  inheritable uniques: {len(inherits)}")
print("Excel uma notes matched:", sum(1 for u in umas if u["excel_notes"]), "/", len(excel_umas))
print("Draft stats matched:", sum(1 for u in umas if u["draft_stats_s3"]), "/", len(stats))
if ranked_by_id:
    print("Ranked stats matched:", sum(1 for u in umas if u["ranked_s3"]), "/", len(ranked_by_id),
          "(brak w bazie gry:", [k for k in ranked_by_id if k not in {u['id'] for u in umas}], ")")
print("Excel tracks matched:", sum(1 for t in tracks.values() if t.get("excel") and t.get("id")), "/", len(excel_tracks))
