#!/usr/bin/env python3
"""Heurystyczny ranking koni (Umamusume Global) pod zestaw torów w Uma Draft.

Przykłady:
  python3 tools/rank.py umas "Nakayama 2000" "Tokyo 2400" "Hanshin 1600" "Kyoto 3200" "Hakodate 1800" "Chukyo 1200" "Tokyo 1600 dirt"
  python3 tools/rank.py umas ... --top 15 --exclude "Oguri Cap (Christmas)" --json
  python3 tools/rank.py maps "Nakayama 2000" "Kyoto 2200" ... --roster "Seiun Sky" "Admire Vega" ... --enemy "Mr. C.B." ...
  python3 tools/rank.py track "Kyoto 2200"          # rozbiór jednego toru (geometria, accele, top konie)
  python3 tools/rank.py uma "Mihono Bourbon (Valentine)"   # karta konia

To jest PREDYKCJA HEURYSTYCZNA, a nie symulacja. Claude Code ma ją interpretować i poprawiać na
podstawie plików z knowledge/ (patrz CLAUDE.md).
"""
import argparse, csv, json, math, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
UMAS = json.load(open(D / "umas.json", encoding="utf-8"))
TRACKS = [t for t in json.load(open(D / "tracks.json", encoding="utf-8")) if t.get("id")]
INH = json.load(open(D / "inherit_uniques.json", encoding="utf-8"))
# Waga statystyk draftu S3 (mało próbek, niepewne) – świadomie niska; priorytet: unikat/skille/dopasowanie do toru.
META_W = 0.25   # było 0.08: ranking bez statystyk S3 miał ρ≈0.04 ze statystykami S3 (typowy zestaw torów), z META_W=0.3 ρ≈0.44; S3 to najlepsza empiryczna informacja, jaką mamy
# Waga evolution skilli (2 na strój, rarity 6; wartość per tor×styl liczy build_kb.py → u["evolutions"][i]["fit"]).
# Unikat ma wagę 0.30; evolution są słabsze (skill kupowany za SP, nie "darmowy"), ale warunki zależą od toru.
EVO_W = 0.22
# Guide'y Champions Meeting w formie strukturalnej (data/cm_guides.json): korekty stylu per tor, preferencje/zakazy dziedziczenia, stat targety.
CM = json.load(open(D / "cm_guides.json", encoding="utf-8")) if (D / "cm_guides.json").exists() else []
CM_BY_TRACK = {}
for _e in CM:
    for _tn in _e["tracks"]:
        CM_BY_TRACK.setdefault(_tn, []).append(_e)
ADJ = json.load(open(D / "expert_adjustments.json", encoding="utf-8")) if (D / "expert_adjustments.json").exists() else []

OWNED_FILE = D / "owned_umas.json"
OWNED = None   # zbiór id posiadanych kart, gdy aktywna opcja --moje (wtedy dziedziczenie tylko od unikatów kart, które masz)


def load_owned():
    """Id koni z data/owned_umas.json (import: python tools/import_owned.py)."""
    if not OWNED_FILE.exists():
        sys.exit("Brak data/owned_umas.json. Zaimportuj swoje konie z umadump:  python tools/import_owned.py")
    return {u["id"] for u in json.load(open(OWNED_FILE, encoding="utf-8"))["umas"]}


STYLES = ["Front", "Pace", "Late", "End"]
# Mnożniki z mechaniki gry: dystans -> prędkość, nawierzchnia -> moc/accel, styl -> wit.
# "Konkurencyjność" = mnożnik podniesiony do potęgi (10% prędkości mniej = zwykle brak podium).
DIST_MULT = {"S": 1.05, "A": 1.0, "B": 0.9, "C": 0.8, "D": 0.6, "E": 0.4, "F": 0.2, "G": 0.1}
SURF_MULT = {"S": 1.05, "A": 1.0, "B": 0.9, "C": 0.8, "D": 0.7, "E": 0.5, "F": 0.3, "G": 0.1}
STYLE_MULT = {"S": 1.1, "A": 1.0, "B": 0.85, "C": 0.75, "D": 0.6, "E": 0.4, "F": 0.2, "G": 0.1}
DIST_EXP = 2.0   # było 3; backtest meczu 17.12 (6 wyścigów) pokazał, że B/C w dystansie karało zbyt mocno (Fuji Kiseki Sprint B wygrywała z A)
APT = {g: DIST_MULT[g] ** DIST_EXP for g in DIST_MULT}
APT_SURF = {g: SURF_MULT[g] ** 2 for g in SURF_MULT}
APT_STYLE = {g: STYLE_MULT[g] ** 1.5 for g in STYLE_MULT}
ORDER = "GFEDCBAS"
FOCUS_PTS = 0.3   # tor liczy się jako "fokus" konia, gdy daje mu ≥ tyle oczekiwanych punktów (było 0.5 przy NOISE 18; skala punktów spadła ~×0.55)
SPARKS = 2   # ile podniesień rangi aptitude zakładamy z pink sparków w live treningu (zmień --sparks)
TIER_W = {"S": 1.0, "A": 0.85, "B": 0.6, "C": 0.3, "X": 0.0}
COURSE_ALIASES = {"oi": "Ooi", "ooi": "Ooi", "nakayama": "Nakayama", "tokyo": "Tokyo", "kyoto": "Kyoto",
                  "hanshin": "Hanshin", "chukyo": "Chukyo", "niigata": "Niigata", "fukushima": "Fukushima",
                  "kokura": "Kokura", "sapporo": "Sapporo", "hakodate": "Hakodate", "kawasaki": "Kawasaki",
                  "funabashi": "Funabashi", "morioka": "Morioka", "longchamp": "Longchamp"}

# ------------------------------------------------------------------ rozpoznawanie torów

def resolve_track(q):
    s = q.lower()
    loc = next((v for k, v in COURSE_ALIASES.items() if k in s), None)
    m = re.search(r"(\d{4})", s)
    dist = int(m.group(1)) if m else None
    surf = "Dirt" if re.search(r"dirt|piach|ziemi|\bd\b", s) else ("Turf" if re.search(r"turf|trawa|\bt\b", s) else None)
    io = "Inner" if re.search(r"inner|wewn", s) else ("Outer" if re.search(r"outer|zewn", s) else None)
    c = [t for t in TRACKS if (loc is None or t["racecourse"] == loc) and (dist is None or t["distance"] == dist)]
    if surf:
        c = [t for t in c if t["surface"] == surf]
    elif any(t["surface"] == "Turf" for t in c):
        c = [t for t in c if t["surface"] == "Turf"]
    if io:
        c = [t for t in c if (t["inner_outer"] or "").startswith(io)] or c
    if not c:
        sys.exit(f"Nie rozpoznano toru: '{q}'. Użyj np. 'Tokyo 2400', 'Kyoto 1600 outer', 'Chukyo 1800 dirt'.")
    if len(c) > 1:
        print(f"[uwaga] '{q}' pasuje do {len(c)} torów: {', '.join(t['name'] for t in c)} – biorę pierwszy. Doprecyzuj inner/outer.", file=sys.stderr)
    return c[0]


def resolve_uma(q):
    s = re.sub(r"[^a-z0-9]", "", q.lower())
    for u in UMAS:
        names = [u["name"], f"{u['base_name']} {u['epithet']}"] + u.get("nicknames", [])
        if any(re.sub(r"[^a-z0-9]", "", n.lower()) == s for n in names):
            return u
    c = [u for u in UMAS if s in re.sub(r"[^a-z0-9]", "", u["name"].lower())]
    if c:
        return sorted(c, key=lambda u: len(u["name"]))[0]
    sys.exit(f"Nie znam konia: '{q}'")

# ------------------------------------------------------------------ elementy oceny

def unique_strength(alt):
    v = 0.0
    for e in alt["effects"]:
        if e["type"] == "Accel": v = max(v, min(1.0, e["value"] / 0.4))
        elif e["type"] in ("TargetSpeed", "CurrentSpeed") and e["value"] > 0: v = max(v, min(1.0, (e["value"] - 0.05) / 0.4))
        elif e["type"] == "Recovery" and e["value"] > 0: v = max(v, 0.55)
    hybrid = any(e["type"] == "Accel" for e in alt["effects"]) and any(e["type"] in ("TargetSpeed", "CurrentSpeed") for e in alt["effects"])
    return min(1.0, v + (0.1 if hybrid else 0))


def unique_fit(u, style, t):
    uq = u.get("unique")
    if not uq:
        return 0.0
    best = 0.0
    for alt in uq["alternatives"]:
        tim = alt.get("track_timing", {}).get(t["name"], 0.0)
        sf = alt["style_fit"].get(style, 0)
        st = unique_strength(alt)
        if any(e["type"] == "Recovery" for e in alt["effects"]):
            st *= {"Sprint": 0.4, "Mile": 0.6, "Medium": 1.0, "Long": 1.3}[t["distance_type"]]
        best = max(best, tim * sf * st)
    return best


def evo_fit(u, style, t):
    """Wartość evolution skilli konia na torze dla stylu: najlepszy + 0.5 × drugi (0..~1.3)."""
    v = sorted((e["fit"].get(t["name"], {}).get(style, 0.0) for e in u.get("evolutions", [])), reverse=True)
    return (v[0] + 0.5 * v[1]) if len(v) > 1 else (v[0] if v else 0.0)


def style_bias(style, t):
    L = t["final_straight_len_m"]
    if L < 300:   b = {"Front": .10, "Pace": .05, "Late": -.05, "End": -.10}
    elif L < 360: b = {"Front": .05, "Pace": .03, "Late": 0, "End": -.05}
    elif L < 450: b = {"Front": 0, "Pace": 0, "Late": .02, "End": .02}
    else:         b = {"Front": -.07, "Pace": 0, "Late": .05, "End": .08}
    return b[style]


def cm_style_adj(style, t):
    """Korekta stylu na torze z guide'ów CM (małe wartości – geometria prostej i dostęp do acceli są liczone osobno)."""
    return sum(e.get("style_adj", {}).get(style, 0.0) for e in CM_BY_TRACK.get(t["name"], []))


def cm_inherit_mult(name, style, t):
    """Mnożnik wartości dziedziczonego skilla na torze wg guide'ów CM (np. 0.5 = guide odradza, 1.2 = polecany)."""
    m = 1.0
    for e in CM_BY_TRACK.get(t["name"], []):
        for a in e.get("inherit_adj", []):
            if a["skill"] == name and (not a.get("styles") or style in a["styles"]):
                m *= a["mult"]
    return m


def inherit_value(inh, style, t):
    n = inh.get("notes") or {}
    w = TIER_W.get(n.get("tier"), 0.25 if n else 0.0)
    if w == 0:
        return 0.0
    role = n.get("role", "")
    alts = [a for a in inh["alternatives"] if not role.startswith("accel") or any(e["type"] == "Accel" for e in a["effects"])] or inh["alternatives"]
    tim, sf = max(((a.get("track_timing", {}).get(t["name"], 0.0), a["style_fit"].get(style, 0)) for a in alts), key=lambda x: x[0] * x[1])
    rw = 1.0 if role.startswith("accel") else (0.7 if "speed" in role else 0.5)
    if role == "recovery" or role.startswith("recovery"):
        rw *= {"Sprint": 0.3, "Mile": 0.5, "Medium": 1.0, "Long": 1.2}[t["distance_type"]]
    return w * tim * sf * rw * cm_inherit_mult(inh["name"], style, t)


def accel_access(style, t):
    """Najlepszy dostępny dziedziczony accel dla stylu na torze (0..1)."""
    best = 0.0
    for inh in INH:
        n = inh.get("notes") or {}
        if not n.get("role", "").startswith("accel"):
            continue
        for a in inh["alternatives"]:
            if any(e["type"] == "Accel" for e in a["effects"]):
                best = max(best, a.get("track_timing", {}).get(t["name"], 0) * a["style_fit"].get(style, 0) * TIER_W.get(n.get("tier"), 0.3))
    return best


RK_META = json.load(open(D / "ranked_meta.json", encoding="utf-8")) if (D / "ranked_meta.json").exists() else {}
# Statystyki RANKED (drafter.uma.guide, data/raw/drafter_ranked_s3.json). Siła ogólna konia (pkt/mecz) + odchylenie na KONKRETNYM torze:
# hierarchiczne wygładzanie (empirical Bayes) ogółem → typ dystansu×nawierzchnia → tor; im mniej wyścigów, tym bliżej średniej konia.
# Odchylenie liczone względem własnej średniej konia, żeby nie liczyć siły ogólnej dwa razy.
RK_K = (40, 30, 20)   # "pseudo-wyścigi" wygładzania: ogółem→baza, typ→ogółem, tor→typ
TRACK_W = 0.3         # waga składnika torowego (ogólny składnik ma wagę 1; całość × META_W). 0.5 za mocno windowało konie z małą próbą (Narita Brian 8.9→17.9 pkt)


def ranked_rates(u, t):
    """(first_rate, podium_rate) konia na torze t (wygładzone) oraz jego średnie ogólne; None gdy brak danych."""
    r = u.get("ranked_s3")
    if not r or not r.get("races") or not RK_META:
        return None
    f0, p0 = RK_META["base_first"], RK_META["base_podium"]
    k0, k1, k2 = RK_K
    f = (r["race_first"] + k0 * f0) / (r["races"] + k0); p = (r["race_podium"] + k0 * p0) / (r["races"] + k0)
    base = (f, p)
    ty = r["types"].get(f"{t['distance_type']}|{t['surface']}")
    if ty:
        f = (ty[1] + k1 * f) / (ty[0] + k1); p = (ty[2] + k1 * p) / (ty[0] + k1)
    tr = r["tracks"].get(t["name"])
    if tr:
        f = (tr[1] + k2 * f) / (tr[0] + k2); p = (tr[2] + k2 * p) / (tr[0] + k2)
    return (f, p), base


def rate_value(f, p):
    """Oczekiwane punkty za wyścig z 1. miejsc i podiów: 4·P(1.) + ~1.5·P(2.–3.); baza ≈ 0.70."""
    return 4 * f + 1.5 * (p - f)


def meta_prior(u, t=None):
    r = u.get("ranked_s3")
    if r and RK_META:
        gp = float(r["gp"])
        m = gp / (gp + 60) * max(-0.6, min(1.0, (r["pts"] / max(1.0, gp) - RK_META["base_ppg"]) / 2.5)) if gp else 0.0
        if t is not None:
            rr = ranked_rates(u, t)
            if rr:
                (f, p), (fb, pb) = rr
                m += TRACK_W * max(-1.0, min(1.0, (rate_value(f, p) - rate_value(fb, pb)) / 0.40))
        return m
    st = u.get("draft_stats_s3")   # starsze statystyki (CSV, 267 meczów) – tylko gdy brak danych ranked
    m = 0.0
    if st and st.get("gp"):
        gp = float(st["gp"]); ppg = float(st["pts_per_gp"] or 0)
        m = gp / (gp + 60) * max(-0.6, min(1.0, (ppg - 4.2) / 2.5))
    if t is not None and t["distance_type"] == "Sprint":
        sp = u.get("draft_stats_s3_sprint")
        if sp and float(sp["races"]) >= 10:
            m += float(sp["races"]) / (float(sp["races"]) + 15) * max(-0.6, min(1.0, (float(sp["podium_pct"]) - 30) / 30))
    return m


TAGS = {"Sprint": ["sprint"], "Mile": ["mile"], "Medium": ["med"], "Long": ["long"], "Dirt": ["dirt"],
        "Front": ["fr", "front"], "Pace": ["pc"], "Late": ["ls"], "End": ["ec"]}


def kit_bonus(u, style, t):
    ex = (u.get("excel_notes") or {}).get("Notable Skills and Notes") or ""
    tags = re.findall(r"\(([^)]+)\)", ex.lower())
    b = 0.0
    for tg in tags:
        parts = re.split(r"[/ ,]+", tg)
        if any(p in TAGS[t["distance_type"]] for p in parts): b += 0.03
        if t["surface"] == "Dirt" and "dirt" in parts: b += 0.03
        if any(p in TAGS[style] for p in parts): b += 0.02
    return min(b, 0.1)


def set_dist_exp(e):
    global DIST_EXP
    DIST_EXP = e
    APT.update({g: DIST_MULT[g] ** e for g in DIST_MULT})


def raise_apt(apt, picks):
    a = dict(apt)
    for k in picks:
        if a[k] != "S":
            a[k] = ORDER[ORDER.index(a[k]) + 1]
    return a


def expert_bonus(u, t):
    b = 0.0
    for a in ADJ:
        if a["uma"] != u["name"]:
            continue
        w = a.get("when", {})
        if "track" in w and t["name"] not in w["track"]: continue
        if "distance_type" in w and t["distance_type"] not in w["distance_type"]: continue
        if "surface" in w and t["surface"] not in w["surface"]: continue
        if "distance_min" in w and t["distance"] < w["distance_min"]: continue
        if "distance_max" in w and t["distance"] > w["distance_max"]: continue
        b += a["bonus"]
    return b


_BONUS = {}


def bonus_parts(u, style, t):
    """Część score niezależna od aptitude (cache – używana tysiące razy przy przeszukiwaniu sparków)."""
    k = (u["id"], style, t["name"], EVO_W)
    if k not in _BONUS:
        uf = unique_fit(u, style, t); acc = accel_access(style, t); ev = evo_fit(u, style, t)
        _BONUS[k] = (0.30 * uf + EVO_W * ev + style_bias(style, t) + 0.12 * (acc - 0.5) + META_W * meta_prior(u, t) + kit_bonus(u, style, t) + expert_bonus(u, t) + cm_style_adj(style, t),
                     {"apt": 0, "unique": round(uf, 2), "evo": round(ev, 2), "style_bias": style_bias(style, t), "expert": round(expert_bonus(u, t), 2), "cm_style": round(cm_style_adj(style, t), 2),
                      "accel_access": round(acc, 2), "meta": round(meta_prior(u, t), 2)})
    return _BONUS[k]


def apt_factor(a, style, t):
    return APT[a[t["distance_type"]]] * APT_SURF[a[t["surface"]]] * APT_STYLE[a[style]]


def score(u, style, t, apt=None):
    a = apt or u["aptitudes"]
    f = apt_factor(a, style, t)
    b, parts = bonus_parts(u, style, t)
    return 100 * f * (1 + b), {**parts, "apt": round(f, 2)}


# ------------------------------------------------------------------ model punktacji (top 3 z 10: 4/2/1 pkt)
# Liczy się miejsce w wyścigu, nie średnia: wygrana >> 3×trzecie miejsce. Score na torze zamieniamy na OCZEKIWANE PUNKTY
# względem typowego pola rywali (kwantyle puli koni na tym torze) i szumu wyścigu (NOISE, w jednostkach score).
NOISE = 60.0   # odchylenie wyniku jednego konia w wyścigu. Kalibracja na rankedzie S3 (643 meczów) z DOKŁADNĄ funkcją exp_points: realne p90 pary koń×tor ≈1.1 pkt/wyścig (max 1.7), najlepsze konie ≈1.1; NOISE=60 daje p90 1.26, max 1.69. Historia: 12→18 (mecz 17.12), 30 (przed naprawą exp_points; wtedy suma punktów 10 koni wynosiła 1.8 zamiast 7)
PLACE_PTS = (4.0, 2.0, 1.0)
FIELD_RANKS = [2, 3, 5, 7, 9, 12, 14, 18, 20]   # pozycje w rankingu puli na torze, które zajmują "typowi" rywale i koledzy (9 koni)
ENEMY_RANKS = [2, 5, 9, 14, 20]                  # 5 koni rywala (do oceny składu)
_POOL = {}


_QZ = [-3 + 0.5 * k for k in range(13)]
_QW = [math.exp(-z * z / 2) for z in _QZ]
_QS = sum(_QW)
_TAB, _USE = {}, {}


def _pts_exact(sc, opp, sigma):
    """Oczekiwane punkty (4/2/1) konia o wyniku `sc` przeciw `opp`, gdy każdy koń biegnie ze score + N(0, sigma).
    Całkowanie po wyniku TEGO konia (wspólnym dla wszystkich porównań), dzięki czemu suma punktów 10 koni = 7.
    Wcześniej porównania z rywalami traktowano jako niezależne, co zaniżało punkty w ciasnym polu (suma 10 koni ≈ 1.8 zamiast 7)."""
    tot = 0.0
    for z, w in zip(_QZ, _QW):
        x = sc + sigma * z
        d0, d1, d2 = 1.0, 0.0, 0.0
        for o in opp:
            p = 0.5 * (1 - math.erf((x - o) / (sigma * 1.4142135623730951)))   # P(rywal o wyprzedzi wynik x)
            d0, d1, d2 = d0 * (1 - p), d1 * (1 - p) + d0 * p, d2 * (1 - p) + d1 * p
        tot += w * (PLACE_PTS[0] * d0 + PLACE_PTS[1] * d1 + PLACE_PTS[2] * d2)
    return tot / _QS


def exp_points(sc, opp, noise=None):
    """Oczekiwane punkty konia o score `sc` przeciw koniom o score `opp` (NOISE = odchylenie wyniku jednego konia w wyścigu).
    Dla często powtarzanego pola rywali buduje tabelę (krok 1.0 score) i interpoluje."""
    sigma = NOISE if noise is None else noise
    key = (tuple(round(o, 1) for o in opp), sigma)
    tab = _TAB.get(key)
    if tab is None:
        n = _USE[key] = _USE.get(key, 0) + 1
        if n < 80 or len(opp) < 3:
            return _pts_exact(sc, opp, sigma)
        lo = int(min(opp) - 4 * sigma) - 1; hi = int(max(opp) + 4 * sigma) + 1
        tab = _TAB[key] = (lo, [_pts_exact(lo + i, opp, sigma) for i in range(hi - lo + 1)])
    lo, vals = tab
    f = min(max(sc - lo, 0.0), len(vals) - 1.000001)
    i = int(f)
    return vals[i] + (vals[i + 1] - vals[i]) * (f - i)


def spark_options(u, style, tracks, sparks):
    import itertools
    keys = sorted(set([t["distance_type"] for t in tracks] + [t["surface"] for t in tracks] + [style]))
    seen = set(); out = []
    for combo in itertools.combinations_with_replacement(keys, sparks):
        a = raise_apt(u["aptitudes"], combo)
        sig = tuple(sorted(a.items()))
        if sig not in seen:
            seen.add(sig); out.append(a)
    return out


FIELD = {}


def prepare_field(tracks):
    """Buduje obraz puli rywali na każdym torze zestawu (rywale też muszą rozdzielić sparki na wszystkie tory).
    Przebieg 1: każdy koń z rozdziałem sparków maksymalizującym ŚREDNI score (generalista).
    Przebieg 2: każdy koń z rozdziałem optymalnym pod punkty względem pola z przebiegu 1 (specjaliści tam, gdzie się opłaca)."""
    pools = {t["name"]: [] for t in tracks}
    for u in UMAS:
        best = None
        for st in STYLES:
            if APT_STYLE[u["aptitudes"][st]] < 0.7: continue
            for a in spark_options(u, st, tracks, SPARKS):
                per = [score(u, st, t, a)[0] for t in tracks]
                if best is None or sum(per) > best[0]: best = (sum(per), per)
        if best:
            for t, v in zip(tracks, best[1]): pools[t["name"]].append(v)
    FIELD.clear()
    FIELD.update({k: sorted(v, reverse=True) for k, v in pools.items()})
    pools = {t["name"]: [] for t in tracks}
    for u in UMAS:
        r = evaluate(u, tracks)
        if r:
            for t, p in zip(tracks, r["per"]): pools[t["name"]].append(p[0])
    FIELD.update({k: sorted(v, reverse=True) for k, v in pools.items()})


FIELD_SHIFT = 15   # przesunięcie pola w dół rankingu puli. Backtest meczu 17.12: przy 0 model dawał 10 koniom ~4 z 42 rozdanych pkt (pole zbyt mocne);
                   # ~+18 przywraca bilans punktów. Realni rywale nie optymalizują torów, ale my gramy z lepszymi graczami – stąd umiarkowane +10.


def field_at(t, ranks):
    p = FIELD[t["name"]]
    return [p[min(r + FIELD_SHIFT, len(p) - 1)] for r in ranks]


def evaluate(u, tracks):
    """Wybiera styl i rozdział pink sparków maksymalizujące OCZEKIWANE PUNKTY z całego zestawu torów (nie średni score)."""
    best = None
    fields = [field_at(t, FIELD_RANKS) for t in tracks]
    for s in STYLES:
        if APT_STYLE[u["aptitudes"][s]] < 0.7:
            continue
        for apt in spark_options(u, s, tracks, SPARKS):
            per = [score(u, s, t, apt) for t in tracks]
            pts = [exp_points(p[0], f) for p, f in zip(per, fields)]
            tot = sum(pts)
            avg = sum(p[0] for p in per) / len(tracks)
            if best is None or (tot, avg) > (best[0], best[1]):
                best = (tot, avg, s, per, pts, apt)
    if best is None:
        return None
    for p, pt in zip(best[3], best[4]):
        p[1]["pts"] = round(pt, 2)
    return {"uma": u, "style": best[2], "avg": best[1], "pts": best[0], "per": best[3], "apt": best[5]}


def best_inherits(u, style, tracks, k_acc=3, k_spd=2, weights=None):
    rows = []
    for inh in INH:
        if inh["from_uma"].split(" (")[0] == u["base_name"]:
            continue  # nie można dziedziczyć od tej samej postaci
        if OWNED is not None and inh["from_outfit"] not in OWNED:
            continue  # --moje: unikat tylko od kart, które masz
        n = inh.get("notes") or {}
        if not n:
            continue
        per = [inherit_value(inh, style, t) for t in tracks]
        w = weights or [1.0] * len(tracks)
        tot = sum(x * y for x, y in zip(per, w))
        if tot <= 0:
            continue
        rows.append((tot / sum(w), inh, per))
    acc = sorted([r for r in rows if r[1]["notes"]["role"].startswith("accel")], key=lambda r: -r[0])[:k_acc]
    spd = sorted([r for r in rows if not r[1]["notes"]["role"].startswith("accel")], key=lambda r: -r[0])[:k_spd]
    return acc, spd


def team_points(scores, t):
    """Punkty drużyny (≤5 najlepszych koni z `scores`) na torze przeciw typowemu składowi rywala; konie drużyny też ze sobą konkurują."""
    enemy = field_at(t, ENEMY_RANKS)
    sc = sorted(scores, reverse=True)[:5]
    return sum(exp_points(x, enemy + sc[:i] + sc[i + 1:]) for i, x in enumerate(sc))


def team_build(results, tracks, size=5):
    team = []
    pool = results[:]
    CROWD = {"Front": [1.0, 0.9, 0.75, 0.6], "Pace": [1.0, 1.0, 0.9, 0.8], "Late": [1.0, 1.0, 0.9, 0.8], "End": [1.0, 1.0, 0.9, 0.8]}
    def team_val(tm):
        # kara za tłok w jednym stylu (np. 3 fronty walczą o 1. miejsce i Angling)
        seen = {}; mult = []
        for r in sorted(tm, key=lambda r: -r["pts"]):
            k = seen.get(r["style"], 0); seen[r["style"]] = k + 1
            mult.append((r, CROWD[r["style"]][min(k, 3)]))
        return sum(team_points([r["per"][i][0] * m for r, m in mult], t) for i, t in enumerate(tracks))
    while len(team) < size and pool:
        nxt = max(pool, key=lambda r: team_val(team + [r]))
        team.append(nxt); pool.remove(nxt)
    return team, team_val(team)

# ------------------------------------------------------------------ komendy

def fmt_track(t):
    return f"{t['name']} [{t['distance_type']}, {t['direction']}, prosta {t['final_straight_len_m']} m, late-race start na: {t['feature_at_late_race_start']}]"


def cmd_umas(args):
    global SPARKS, EVO_W, NOISE, FIELD_SHIFT, META_W, TRACK_W, OWNED
    META_W, TRACK_W = args.meta_w, args.track_w
    if args.moje:
        OWNED = load_owned()
    FIELD_SHIFT = args.field_shift
    set_dist_exp(args.dist_exp)
    SPARKS = args.sparks
    EVO_W = args.evo_w
    NOISE = args.noise
    tracks = [resolve_track(q) for q in args.tracks]
    prepare_field(tracks)
    excl = {resolve_uma(x)["id"] for x in (args.exclude or [])}
    only = {resolve_uma(x)["id"] for x in (args.only or [])} if args.only else None
    if OWNED is not None:
        only = OWNED if only is None else only & OWNED
    res = []
    for u in UMAS:
        if u["id"] in excl or (only and u["id"] not in only):
            continue
        r = evaluate(u, tracks)
        if r: res.append(r)
    res.sort(key=lambda r: -r["pts"])
    top = res[:args.top]
    if args.json:
        out = {"tracks": [t["name"] for t in tracks], "ranking": []}
        for r in top:
            acc, spd = best_inherits(r["uma"], r["style"], tracks, weights=[p[1]["pts"] + 0.05 for p in r["per"]])
            out["ranking"].append({"uma": r["uma"]["name"], "style": r["style"], "avg_score": round(r["avg"], 1), "exp_points": round(r["pts"], 2),
                                   "per_track": {t["name"]: {"score": round(p[0], 1), **p[1]} for t, p in zip(tracks, r["per"])},
                                   "unique": r["uma"]["unique"]["name"] if r["uma"]["unique"] else None,
                                   "inherit_accel": [a[1]["name"] for a in acc], "inherit_speed": [a[1]["name"] for a in spd]})
        print(json.dumps(out, ensure_ascii=False, indent=1)); return
    print("## Tory\n")
    for i, t in enumerate(tracks, 1):
        print(f"{i}. {fmt_track(t)}")
    print(f"\n## Top {len(top)} koni wg OCZEKIWANYCH PUNKTÓW (4/2/1 za top 3 z 10; {len(tracks)} torów). Komórka toru = score (pkt); 100 ≈ solidny koń z A we wszystkim\n")
    hdr = "| # | Koń | Styl | Pkt | Śr. | " + " | ".join(f"T{i}" for i in range(1, len(tracks) + 1)) + " | Evo | Unikat |"
    print(hdr); print("|" + "---|" * (hdr.count("|") - 1))
    for i, r in enumerate(top, 1):
        u = r["uma"]
        print(f"| {i} | {u['name']} | {r['style']} | {r['pts']:.1f} | {r['avg']:.0f} | " + " | ".join(f"{p[0]:.0f} ({p[1]['pts']:.1f})" for p in r["per"]) +
              f" | {sum(p[1]['evo'] for p in r['per']) / len(r['per']):.2f} | {u['unique']['name'] if u['unique'] else '-'} |")
    print("\n## Proponowane dziedziczenie (unikaty z legacy) – per koń\n")
    for r in top:
        acc, spd = best_inherits(r["uma"], r["style"], tracks, weights=[p[1]["pts"] + 0.05 for p in r["per"]])
        a = ", ".join(f"{x[1]['name']} ({x[0]:.2f})" for x in acc) or "-"
        s = ", ".join(f"{x[1]['name']} ({x[0]:.2f})" for x in spd) or "-"
        apt = r["uma"]["aptitudes"]
        focus = [t for t, p in zip(tracks, r["per"]) if p[1]["pts"] >= FOCUS_PTS]
        dropped = [f"T{i+1}" for i, p in enumerate(r["per"]) if p[1]["pts"] < FOCUS_PTS]
        need = [k for k in ("Sprint", "Mile", "Medium", "Long", "Turf", "Dirt", r["style"]) if any(k in (t["distance_type"], t["surface"]) for t in focus) or k == r["style"]]
        ups = [f"{k} {apt[k]}→{r['apt'][k]}" for k in need if r["apt"][k] != apt[k]]
        left = [f"{k} {r['apt'][k]}" for k in need if r["apt"][k] not in "SA"]
        print(f"- **{r['uma']['name']}** ({r['style']}) – accel: {a}; speed: {s}" + (f"; pink sparki: {', '.join(ups)}" if ups else "") + (f"; nadal słabo: {', '.join(left)}" if left else "") +
              (f"; fokus: {', '.join('T%d' % (i+1) for i, p in enumerate(r['per']) if p[1]['pts'] >= FOCUS_PTS)} (odpuszczone: {', '.join(dropped)})" if dropped else "; fokus: wszystkie tory"))
    print("\n## Najlepsi per tor (top 5)\n")
    for i, t in enumerate(tracks):
        best = sorted(res, key=lambda r: -r["per"][i][0])[:5]
        print(f"- T{i+1} {t['name']}: " + ", ".join(f"{r['uma']['name']} {r['per'][i][0]:.0f}" for r in best))
    team, tv = team_build(res[:max(args.top, 20)], tracks, size=6)
    print(f"\n## Szkic składu (6 = 5 + ławka; maksymalizuje oczekiwane punkty drużyny przeciw typowemu składowi rywala, ≈{tv:.1f} pkt z {7 * len(tracks)} możliwych)\n")
    print(", ".join(f"{r['uma']['name']} ({r['style']})" for r in team))
    print("\n_Heurystyka: aptitude × (unikat na tym torze + bias stylu od długości prostej + evolution skille + dostęp do acceli + statystyki draftu S3 + złote skille). Traktuj jako punkt wyjścia._")


def cmd_maps(args):
    global NOISE, FIELD_SHIFT
    NOISE = args.noise
    FIELD_SHIFT = args.field_shift
    set_dist_exp(args.dist_exp)
    tracks = [resolve_track(q) for q in args.tracks]
    prepare_field(tracks)
    mine = [resolve_uma(x) for x in (args.roster or [])]
    if args.moje and not mine:
        own = load_owned(); mine = [u for u in UMAS if u["id"] in own]
    enemy = [resolve_uma(x) for x in (args.enemy or [])]
    ev = {}
    def scores(team, t):
        # konie z sparkami rozdzielonymi pod cały zestaw torów (tak samo jak pole rywali)
        out = []
        for u in team:
            if u["id"] not in ev: ev[u["id"]] = evaluate(u, tracks)
            r = ev[u["id"]]
            out.append(r["per"][tracks.index(t)][0] if r else 0.0)
        return out
    def pts(a, b, t):
        """Oczekiwane punkty drużyny a przeciw b (b puste = typowy skład rywala)."""
        if not a:
            return None
        sa = sorted(scores(a, t), reverse=True)[:5]
        opp_b = sorted(scores(b, t), reverse=True)[:5] if b else field_at(t, ENEMY_RANKS)
        return sum(exp_points(x, opp_b + sa[:i] + sa[i + 1:]) for i, x in enumerate(sa))
    rows = []
    for t in tracks:
        m = pts(mine, enemy, t); e = pts(enemy, mine, t) if enemy else None
        rows.append((t, m, e))
    ref = lambda r: r[2] if r[2] is not None else 3.5
    rows.sort(key=(lambda r: -(r[1] - ref(r))) if mine else (lambda r: r[0]["name"]))
    print("| Tor | Typ | Prosta | Late-race start | Nasze pkt | Ich pkt | Delta |")
    print("|---|---|---|---|---|---|---|")
    for t, m, e in rows:
        print(f"| {t['name']} | {t['distance_type']} | {t['final_straight_len_m']} | {t['feature_at_late_race_start']} | "
              f"{'-' if m is None else f'{m:.1f}'} | {'-' if e is None else f'{e:.1f}'} | {'-' if m is None else f'{m-ref((t, m, e)):+.1f}'} |")
    if mine:
        print("\nOczekiwane punkty z wyścigu (max 7: 4+2+1); remis = 3.5. Pickuj tory z najwyższą deltą, vetuj najniższą. Bez --enemy porównanie jest do typowego składu rywala.")


def cmd_backtest(args):
    """Dla każdego meczu: konie ze stylami z meczu, sparki rozdzielone tak, by max. średni score na torach meczu;
    porównanie przewidzianego podium z faktycznym. Losowy typ = ~5.4 trafień z 18 (10 koni, 3 miejsca × 6 wyścigów)."""
    set_dist_exp(args.dist_exp)
    matches = json.load(open(D / "matches.json", encoding="utf-8"))
    for m in matches:
        tracks = [resolve_track(q) for q in m["tracks"]]
        roster = {n: resolve_uma(n) for n in m["styles"]}
        print(f"\n## {m['name']} – {len(m['races'])} wyścigów, wynik {m['score']}")
        for sp in args.sparks:
            _BONUS.clear()
            apts = {}
            for n, u in roster.items():
                st = m["styles"][n]
                apts[n] = max(spark_options(u, st, tracks, sp), key=lambda a: sum(score(u, st, t, a)[0] for t in tracks))
            hits = exact = 0; lines = []
            for race in m["races"]:
                t = resolve_track(race["track"])
                pred = sorted(roster, key=lambda n: -score(roster[n], m["styles"][n], t, apts[n])[0])[:3]
                hits += len(set(pred) & set(race["podium"])); exact += sum(p == a for p, a in zip(pred, race["podium"]))
                lines.append(f"  - {race['track']}: przewidziane {', '.join(pred)} | faktycznie {', '.join(race['podium'])}")
            print(f"\n### sparks={sp}: trafione miejsca na podium {hits}/{3 * len(m['races'])}, dokładne pozycje {exact}/{3 * len(m['races'])}")
            if sp == args.sparks[len(args.sparks) // 2]:
                print("\n".join(lines))


def cmd_track(args):
    t = resolve_track(args.track)
    prepare_field([t])
    print(f"# {fmt_track(t)}\n")
    keys = ["late_race_start_m", "last_spurt_start_m", "final_corner_start_m", "final_corner_delay_m", "final_straight_start_m",
            "final_straight_len_m", "n_corners", "backstretch_in_late_race", "uphill_in_late_race", "downhill_mid_race", "threshold_stats"]
    for k in keys:
        print(f"- {k}: {t.get(k)}")
    for e in CM_BY_TRACK.get(t["name"], []):
        st = {k: v for k, v in e.get("stat_targets", {}).items() if v}
        print(f"- Guide CM ({', '.join(e['cm'])}): {e.get('notes', '')}")
        if st: print("  stat targety: " + ", ".join(f"{k} {v}" for k, v in st.items()))
        if e.get("style_adj"): print("  korekta stylu w modelu: " + ", ".join(f"{k} {v:+.2f}" for k, v in e["style_adj"].items()))
        for a in e.get("inherit_adj", []):
            print(f"  inherit: {a['skill']} ×{a['mult']}" + (f" ({'/'.join(a['styles'])})" if a.get("styles") else "") + f" – {a['reason']}")
    if t.get("excel"):
        ex = t["excel"]
        rec = next((v for k, v in ex.items() if k.startswith("Recc Accels")), None)
        print(f"- Excel: threshold={ex.get('Threshold Stat')}, spurt={ex.get('Spurt Details')}, potential skills={ex.get('Potential Skills')}, "
              f"rec. accels={rec}, pot umas={ex.get('Pot Umas')}")
    print("\n## Dziedziczone unikaty – timing na tym torze\n")
    rows = []
    for inh in INH:
        n = inh.get("notes") or {}
        if not n or n.get("tier") == "X":
            continue
        tt = inh["track_timing"].get(t["name"], {})
        rows.append((tt.get("timing", 0), inh["name"], n.get("role"), ",".join(n.get("styles", [])), tt.get("when"), tt.get("delay_vs_late_race_m")))
    for r in sorted(rows, key=lambda r: -r[0]):
        print(f"- {r[1]} [{r[2]}; {r[3]}] timing={r[0]:.2f} ({r[4]}, {r[5]} m od startu late-race)")
    print("\n## Top 10 koni na tym torze\n")
    res = sorted((x for x in (evaluate(u, [t]) for u in UMAS) if x), key=lambda r: -r["pts"])[:10]
    for r in res:
        print(f"- {r['uma']['name']} ({r['style']}) score {r['avg']:.0f}, pkt {r['pts']:.1f}  {r['per'][0][1]}")


def cmd_uma(args):
    u = resolve_uma(args.uma)
    print(f"# {u['name']} – {u['epithet']} (id {u['id']})\n")
    print("Aptitudes: " + ", ".join(f"{k} {v}" for k, v in u["aptitudes"].items()))
    if OWNED_FILE.exists():
        own = {x["id"]: x for x in json.load(open(OWNED_FILE, encoding="utf-8"))["umas"]}
        o = own.get(u["id"])
        print("Masz: " + (f"TAK ({o['rarity']}★, talent {o['talent_level']})" if o and o.get("rarity") else "TAK (dopisany ręcznie)") if o else "Masz: NIE")
    if u["unique"]:
        print(f"\nUnikat: **{u['unique']['name']}**")
        for a in u["unique"]["alternatives"]:
            effs = ", ".join("%s %s" % (e["type"], e["value"]) for e in a["effects"])
            pre = ("; pre: " + a["precondition"]) if a["precondition"] else ""
            print(f"  - {effs}, {a['base_duration_s']} s (×dystans/1000); warunek: {a['condition']}{pre}")
    evs = u.get("evolutions") or []
    if evs:
        print("\nEvolution skille (wartość 0..1 per styl na torze; pełne dane: data/umas.json → evolutions[].fit):")
        for e in evs:
            a = e["alternatives"][0]
            effs = ", ".join("%s %s" % (x["type"], x["value"]) for x in a["effects"])
            print(f"  - **{e['name']}**: {effs}, {a['base_duration_s']} s; warunek: {a['condition']}")
            vals = [(sum(v.values()) / len(v), tn) for tn, v in e["fit"].items()]
            print(f"    pasuje do {len(vals)}/{len(TRACKS)} torów; najlepsze: " + ", ".join(f"{tn} {max(e['fit'][tn].values()):.2f}" for _, tn in sorted(vals, reverse=True)[:5]))
    print("\nPotential/gold skille: " + ", ".join(s["name"] + (" ★" if s["gold"] else "") for s in u["potential_skills"]))
    if u.get("excel_notes"):
        print("\nZ Excela: " + json.dumps(u["excel_notes"], ensure_ascii=False))
    r = u.get("ranked_s3")
    if r and RK_META:
        print(f"\nRanked ({RK_META.get('season')}, {RK_META['matches']} meczów): {r['gp']} gier, win% drużyny {round(100 * r['w'] / max(1, r['gp']))}%, pkt/mecz {r['pts'] / max(1, r['gp']):.2f} "
              f"(śr. {RK_META['base_ppg']:.2f}), 1. miejsca {100 * r['race_first'] / max(1, r['races']):.0f}% wyścigów (śr. {100 * RK_META['base_first']:.0f}%), "
              f"podia {100 * r['race_podium'] / max(1, r['races']):.0f}% (śr. {100 * RK_META['base_podium']:.0f}%), pick {r['pick']}, ban {r['ban']}, pre-ban {r['preban']}")
        if r["styles"]:
            print("  style: " + ", ".join(f"{k} {v[0]} gier, {v[1] / max(1, v[0]):.1f} pkt/mecz" for k, v in sorted(r["styles"].items(), key=lambda kv: -kv[1][0])))
        rows = sorted(((v[0], tn, v) for tn, v in r["tracks"].items()), reverse=True)[:8]
        print("  najczęstsze tory (wyścigi / 1. / podium): " + "; ".join(f"{tn} {v[0]}/{v[1]}/{v[2]}" for _, tn, v in rows))
    elif u.get("draft_stats_s3"):
        s = u["draft_stats_s3"]
        print(f"\nDraft S3: {s['gp']} gier, pts/GP {s['pts_per_gp']}, win% {round(100*int(s['w'])/max(1,int(s['gp'])))}%, presence {s['presence_pct']}%, style {s['styles']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("umas"); p.add_argument("tracks", nargs="+"); p.add_argument("--top", type=int, default=15)
    p.add_argument("--sparks", type=int, default=2, help="ile rang aptitude podbijesz sparkami (domyślnie 2)")
    p.add_argument("--noise", type=float, default=NOISE, help="losowość wyścigu w jednostkach score (domyślnie %.0f; większa = mniej wypukły ranking)" % NOISE)
    p.add_argument("--field-shift", type=int, default=FIELD_SHIFT, help="o ile miejsc w dół rankingu puli przesunąć pole rywali (0 = rywale to top puli)")
    p.add_argument("--dist-exp", type=float, default=DIST_EXP, help="stromość kary za aptitude dystansu (domyślnie %.1f; 3 = stary model, 1 = liniowo)" % DIST_EXP)
    p.add_argument("--evo-w", type=float, default=EVO_W, help="waga evolution skilli w score (domyślnie %.2f; 0 = wyłącz)" % EVO_W)
    p.add_argument("--meta-w", type=float, default=META_W, help="waga statystyk ranked w score (domyślnie %.2f; 0 = ignoruj statystyki)" % META_W)
    p.add_argument("--track-w", type=float, default=TRACK_W, help="waga składnika torowego statystyk ranked (domyślnie %.2f; 0 = tylko siła ogólna)" % TRACK_W)
    p.add_argument("--exclude", nargs="*"); p.add_argument("--only", nargs="*"); p.add_argument("--json", action="store_true")
    p.add_argument("--moje", action="store_true", help="tylko konie z data/owned_umas.json (import: tools/import_owned.py); dziedziczenie tylko od kart, które masz")
    p.set_defaults(f=cmd_umas)
    p = sub.add_parser("maps"); p.add_argument("tracks", nargs="+"); p.add_argument("--roster", nargs="*"); p.add_argument("--enemy", nargs="*")
    p.add_argument("--moje", action="store_true", help="roster = wszystkie Twoje konie z data/owned_umas.json (gdy nie podasz --roster)")
    p.add_argument("--noise", type=float, default=NOISE); p.add_argument("--field-shift", type=int, default=FIELD_SHIFT); p.add_argument("--dist-exp", type=float, default=DIST_EXP)
    p.set_defaults(f=cmd_maps)
    p = sub.add_parser("backtest", help="porównaj predykcję z wynikami meczów z data/matches.json")
    p.add_argument("--sparks", nargs="*", type=int, default=[0, 2, 4]); p.add_argument("--dist-exp", type=float, default=DIST_EXP)
    p.set_defaults(f=cmd_backtest)
    p = sub.add_parser("track"); p.add_argument("track"); p.set_defaults(f=cmd_track)
    p = sub.add_parser("uma"); p.add_argument("uma"); p.set_defaults(f=cmd_uma)
    a = ap.parse_args()
    for k in ("tracks", "roster", "enemy", "exclude", "only"):
        v = getattr(a, k, None)
        if v:  # pozwól na "Tokyo 2400, Nakayama 2000" w jednym argumencie
            setattr(a, k, [x.strip() for item in v for x in re.split(r"[,;\n]", item) if x.strip()])
    a.f(a)


if __name__ == "__main__":
    main()
