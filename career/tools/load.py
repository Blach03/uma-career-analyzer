"""Wczytywanie karier z umadump (folder, .jsonl.gz albo .jsonl) do wygodnej postaci: tura -> opcje -> wybór."""
import collections, glob, gzip, json, math, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_db = None


def db():
    global _db
    if _db is None:
        p = ROOT / "data" / "db.json"
        if not p.exists():
            sys.exit("Brak data/db.json – uruchom najpierw: python tools/build_db.py")
        _db = json.loads(p.read_text(encoding="utf-8"))
        for k in ("skills", "cards", "supports", "programs"):
            _db[k] = {int(i): v for i, v in _db[k].items()}
    return _db


def read_json(f, default):
    """Plik danych, który program sam dopisuje; gdy jest uszkodzony (np. po zaniku zasilania), bierze poprzednią wersję."""
    for p in (f, f.with_name(f.name + ".bak")):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            pass
    return default


def save_json(f, data):
    """Zapis odporny na nagłe wyłączenie: najpierw cały nowy plik trafia na dysk, dopiero potem zastępuje stary."""
    new = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    with open(new, "w", encoding="utf-8") as h:
        h.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
        h.flush()
        os.fsync(h.fileno())
    try:
        old = f.read_bytes()
        json.loads(old)
        f.with_name(f.name + ".bak").write_bytes(old)
    except (FileNotFoundError, ValueError):
        pass                                                # nie ma starej wersji albo jest uszkodzona: kopii nie nadpisuj
    os.replace(new, f)


STATS = ("speed", "stamina", "power", "guts", "wit")
PL = {"speed": "Speed", "stamina": "Stamina", "power": "Power", "guts": "Guts", "wit": "Wit", "sp": "SP"}
TT = {1: "speed", 2: "stamina", 3: "power", 4: "guts", 5: "wit", 30: "sp", 10: "energy"}
CMD = {101: "speed", 105: "stamina", 102: "power", 103: "guts", 106: "wit",
       601: "speed", 602: "stamina", 603: "power", 604: "guts", 605: "wit"}
TITLE = {"Turf": "speed", "Pool": "stamina", "Dirt": "power", "Slope": "guts", "Study": "wit",
         "SeaTraining1": "speed", "SeaTraining2": "stamina", "SeaTraining3": "power", "SeaTraining4": "guts", "SeaTraining5": "wit"}
SPECIAL = {101, 102, 103, 104, 105, 106}
GODDESS = {9040: "R", 9041: "B", 9042: "Y"}


def frag(i):
    """id fragmentu -> (kolor, typ)."""
    return "RBY"[(i - 1) // 8], ("speed", "stamina", "power", "guts", "wit", "sp")[(i - 1) % 8]


class Option:
    __slots__ = ("kind", "name", "gain", "base", "energy", "fail", "partners", "hints", "level", "cmd", "frags", "enabled", "note")

    def __init__(s, **k):
        for a in s.__slots__:
            setattr(s, a, k.get(a))


class Turn:
    pass


def _file(f):
    """Plik zapisu z umadump; None, gdy to same zera (skutek nagłego wyłączenia komputera w trakcie zapisu)."""
    b = Path(f).read_bytes()
    return None if b[:1] == b"\0" else json.loads(b.decode("utf-8"))


def _read(path):
    p = Path(path)
    snaps, events, log, vet, man = [], None, None, None, {}
    if p.is_dir():
        for f in sorted(glob.glob(str(p / "turns" / "turn_*.json"))):
            t, r = os.path.basename(f)[5:-5].split("_")
            d = _file(f)
            if d is not None:
                snaps.append((int(t), int(r), d))
        g = lambda n: _file(p / n) if (p / n).exists() else None
        events, log, vet, man = g("events.json"), g("log.json"), g("veteran.json"), g("manifest.json") or {}
    else:
        op = gzip.open if p.suffix == ".gz" else open
        with op(p, "rt", encoding="utf-8") as fh:
            for line in fh:
                d = json.loads(line)
                k = d.get("type")
                if k == "turn":
                    snaps.append((d["turn"], d["revision"], d["data"]))
                elif k == "events":
                    events = d["data"]
                elif k == "log":
                    log = d["data"]
                elif k == "veteran":
                    vet = d["data"]
                elif k == "manifest":
                    man = d["data"]
        snaps.sort(key=lambda x: x[:2])
    if not snaps:
        sys.exit(f"Brak zapisów tur w: {path}")
    return snaps, (events or {}).get("events", []), log or {}, vet, man


def find_career(arg=None):
    """Bez argumentu: najnowsza kariera z Pobrane/career_data. Można podać też fragment nazwy."""
    if arg and Path(arg).exists():
        return Path(arg)
    c = list_careers()
    if arg:
        c = [x for x in c if arg.lower() in x.name.lower()]
    if not c:
        sys.exit(f"Nie znaleziono kariery ({arg or 'katalog domyślny: ' + str(career_dir())})")
    return c[-1]


def career_dir():
    cfg = json.loads((ROOT / "data" / "config.json").read_text(encoding="utf-8"))
    return Path(os.path.expandvars(os.path.expanduser(cfg["career_dir"])))


def list_careers():
    d = career_dir()
    if not d.exists():
        return []
    dirs = {x.name: x for x in d.iterdir() if x.is_dir() and (x / "turns").exists()}
    for x in d.glob("*.jsonl.gz"):
        dirs.setdefault(x.name[:-9], x)
    return [dirs[k] for k in sorted(dirs)]


def infirmary(d):
    """None = niedostępne w tej turze, inaczej lista fragmentów przy infirmary (zwykle pusta)."""
    k = next((k for k in (d["single_mode_load_common"].get("home_info") or {}).get("command_info_array") or [] if k["command_type"] == 8), None)
    if not k or not k["is_enable"]:
        return None
    return next(([x["spirit_id"]] * (2 if x["is_boost"] else 1) for x in (d.get("venus_data_set") or {}).get("venus_chara_command_info_array") or [] if x["command_type"] == 8), [])


def _ci(s):
    return s["single_mode_load_common"]["chara_info"]


def _stats(ci):
    return {"speed": ci["speed"], "stamina": ci["stamina"], "power": ci["power"], "guts": ci["guts"], "wit": ci["wiz"], "sp": ci["skill_point"]}


def gains_in(text):
    g = collections.Counter()
    for m in re.finditer(r"(Speed|Stamina|Power|Guts|Wit|Skill Pts) went (up|down) by (\d+)", text):
        g[{"Skill Pts": "sp"}.get(m[1], m[1].lower())] += int(m[3]) * (1 if m[2] == "up" else -1)
    return g


class Career:
    def __init__(self, path):
        self.path = Path(path)
        self.snaps, self.events, self.log, self.veteran, self.manifest = _read(path)
        for e in self.events:                               # umadump włączony już w trakcie kariery: wcześniejsze eventy nie mają numeru tury
            if e.get("turn") is None:
                e["turn"] = self.snaps[0][0] - 1            # wiadomo tylko, że były przed pierwszym zapisem
        last = _ci(self.snaps[-1][2])
        self.card, self.scenario = last["card_id"], last["scenario_id"]
        self.name = db()["cards"].get(self.card, {}).get("name", str(self.card))
        self.deck = {c["position"]: c["support_card_id"] for c in last["support_card_array"]}
        self.gm = self.scenario == 5
        self.turns = {}
        by = collections.defaultdict(list)
        for t, r, d in self.snaps:
            by[t].append((r, d))
        for t in sorted(by):
            self.turns[t] = self._turn(t, by[t])
        self._link()

    # -- pojedyncza tura -------------------------------------------------
    def _turn(self, t, revs):
        T = Turn()
        T.n = t
        dec = pre = None
        for r, d in revs:
            c = d["single_mode_load_common"]
            if _ci(d)["playing_state"] == 1 and not c.get("unchecked_event_array") and (c.get("home_info") or {}).get("command_info_array"):
                dec = d
                if not self._active(d):
                    pre = d
        T.first, T.last = revs[0][1], revs[-1][1]
        T.dec, T.pre = dec, (pre or dec)
        T.ev = [e for e in self.events if e.get("command_turn", e.get("event_turn", e["turn"])) == t]
        T.used = next((GODDESS[g] for g in self._active(dec) if g in GODDESS), None) if dec else None
        T.chosen, T.kind = None, None
        if dec is None:
            T.options, T.pre_options, T.forced = [], [], True
            return T
        ci = _ci(dec)
        T.stats, T.energy, T.maxe, T.mood = _stats(ci), ci["vital"], ci["max_vital"], ci["motivation"]
        T.bond = {e["training_partner_id"]: e["evaluation"] for e in ci["evaluation_info_array"]}
        T.options, T.pre_options = self._options(dec), self._options(T.pre)
        T.pre_energy = _ci(T.pre)["vital"]
        T.board, T.levels = self._board(dec), self._levels(dec)
        tr = [e for e in T.ev if e["kind"] == "TrainingEvent"]
        T.races = [e["title"][7:] for e in T.ev if e["kind"] == "RaceEvent" and e["title"].startswith("Run in ")]
        T.forced = not any(o.enabled for o in T.options if o.kind == "train")
        if tr:
            m = re.search(r": (\w+)", tr[0]["title"])
            T.kind, name = "train", TITLE.get(m[1]) if m else None
            T.chosen = next((o for o in T.options if o.kind == "train" and o.name == name), None)
            T.gained = gains_in("\n".join(x["text"] for x in tr[0]["effects"]))
        elif T.races and (T.forced or not any(e["kind"] in ("RestEvent", "OutingEvent") for e in T.ev)):
            T.kind = "race"
        elif any(e["kind"] == "RestEvent" for e in T.ev):
            T.kind = "rest"
        elif any(e["kind"] == "OutingEvent" for e in T.ev):
            # letni odpoczynek też jest "OutingEvent"
            T.kind = "rest" if any("Ocean" in e["title"] or "Summer" in e["title"] for e in T.ev if e["kind"] == "OutingEvent") else "outing"
        elif infirmary(dec) is not None and any("infirmary" in e["title"].lower() for e in T.ev):
            T.kind = "infirmary"
        if T.kind and T.kind != "train":
            T.chosen = next((o for o in T.options if o.kind == T.kind), None) or Option(kind=T.kind, name=T.kind, frags=[], enabled=True)
        return T

    @staticmethod
    def _active(d):
        v = (d or {}).get("venus_data_set") or {}
        return [x["chara_id"] for x in v.get("venus_spirit_active_effect_info_array") or []]

    @staticmethod
    def _levels(d):
        v = d.get("venus_data_set") or {}
        l = {"R": 0, "B": 0, "Y": 0}
        for x in v.get("venus_chara_info_array") or []:
            l[GODDESS[x["chara_id"]]] = x["venus_level"]
        return l

    @staticmethod
    def _board(d):
        """Lista fragmentów 1-8 w kolejności + kryształy (slot -> (id, wielkość bonusu))."""
        v = d.get("venus_data_set") or {}
        sp = {x["spirit_num"]: (x["spirit_id"], x["effect_group_id"]) for x in v.get("spirit_info_array") or []}
        fr = [sp[i][0] for i in range(1, 9) if i in sp]
        cr = {i: (sp[i][0], 2 if sp[i][1] % 10 in (2, 3) else 3) for i in range(9, 15) if i in sp}
        return {"frags": fr, "crystals": cr, "wisdom": GODDESS.get(sp[15][0]) if 15 in sp else None}

    def _options(self, d):
        c, v = d["single_mode_load_common"], d.get("venus_data_set") or {}
        vb = {(x["command_type"], x["command_id"]): x["params_inc_dec_info_array"] for x in v.get("command_info_array") or []}
        fr = {(x["command_type"], x["command_id"]): [x["spirit_id"]] * (2 if x["is_boost"] else 1)
              for x in v.get("venus_chara_command_info_array") or []}
        out, seen = [], set()
        summer = any(k["command_id"] in range(601, 606) for k in c["home_info"]["command_info_array"])
        for k in c["home_info"]["command_info_array"]:
            ty, cid = k["command_type"], k["command_id"]
            if ty == 1:
                base, gain = collections.Counter(), collections.Counter()
                for x in k["params_inc_dec_info_array"]:
                    base[TT.get(x["target_type"], x["target_type"])] += x["value"]
                gain.update(base)
                for x in vb.get((1, cid), []):
                    gain[TT.get(x["target_type"], x["target_type"])] += x["value"]
                en = gain.pop("energy", 0)
                base.pop("energy", 0)
                out.append(Option(kind="train", name=CMD.get(cid, str(cid)), gain=gain, base=base, energy=en, fail=k["failure_rate"],
                                  partners=k["training_partner_array"], hints=k["tips_event_partner_array"], level=k["level"],
                                  cmd=cid, frags=fr.get((1, cid), []), enabled=bool(k["is_enable"])))
            else:
                kind = {7: "rest", 3: "outing", 4: "race", 8: "infirmary"}.get(ty)
                if summer and ty == 7:
                    continue
                if summer and ty == 3:
                    kind = "rest"        # latem odpoczynek i wyjście to jeden przycisk (+40 energii)
                if kind in (None, "infirmary") or kind in seen:
                    continue
                seen.add(kind)
                f = fr.get((ty, cid)) or fr.get((ty, 0)) or []
                out.append(Option(kind=kind, name=kind, gain=collections.Counter(), base=collections.Counter(), energy=0, fail=0,
                                  partners=[], hints=[], level=0, cmd=cid, frags=f, enabled=bool(k["is_enable"]), note="lato" if summer else None))
        return out

    # -- powiązania między turami ---------------------------------------
    def _link(self):
        ts = [t for t in self.turns.values() if t.dec is not None]
        for a, b in zip(ts, ts[1:] + [None]):
            if b is None or not self.gm:
                a.got, a.delta = [], None
                a.delta = self._diff(a.dec, a.last)
                continue
            n = 0 if a.used else len(a.board["frags"])
            a.got = b.board["frags"][n:]
            same = self._diff(a.dec, a.last)
            a.delta = same if a.last is not a.dec else self._diff(a.dec, b.first)
        for t in ts:
            if t.kind == "race" and t is not ts[-1]:            # nagroda bywa zapisana dopiero w następnej turze -> bierz ją z eventu po wyścigu
                i = next((k for k, e in enumerate(t.ev) if e["kind"] == "RaceEvent" and e["title"].startswith("Run in ")), None)
                win = next((e for e in t.ev[i + 1:] if e["effects"] and e["kind"] == "MainCharaEvent"), None) if i is not None else None
                if win:
                    txt = "\n".join(x["text"] for x in win["effects"])
                    t.delta = gains_in(txt)
                    m = re.search(r"Energy went down by (\d+)", txt)
                    t.delta["energy"] = -int(m[1]) if m else 0
            t.pick_event = any("Change of Pace with the Goddesses" in e["title"] for e in t.ev)

    @staticmethod
    def _diff(x, y):
        p, q = _ci(x), _ci(y)
        a, b = _stats(p), _stats(q)
        d = collections.Counter({k: b[k] - a[k] for k in a})
        d["energy"] = q["vital"] - p["vital"]
        d["mood"] = q["motivation"] - p["motivation"]
        return d

    def final(self):
        ci = _ci(self.snaps[-1][2])
        if self.veteran:
            v = self.veteran
            return ({"speed": v["speed"], "stamina": v["stamina"], "power": v["power"], "guts": v["guts"], "wit": v["wiz"]},
                    [s["skill_id"] for s in v["skill_array"]], v.get("rank_score"))
        s = _stats(ci)
        s.pop("sp")
        return s, [s_["skill_id"] for s_ in ci["skill_array"]], None

    def apt(self):
        c = _ci(self.snaps[-1][2])
        g = lambda k: c["proper_" + k]
        return {"101": g("running_style_nige"), "102": g("running_style_senko"), "103": g("running_style_sashi"), "104": g("running_style_oikomi"),
                "201": g("distance_short"), "202": g("distance_mile"), "203": g("distance_middle"), "204": g("distance_long"),
                "turf": g("ground_turf"), "dirt": g("ground_dirt")}

    def before_final_buy(self):
        """Stan tuż przed końcowym zakupem skilli = ostatni zapis z największą liczbą SP."""
        m = max(_ci(d)["skill_point"] for _, _, d in self.snaps[-40:])
        return [_ci(d) for _, _, d in self.snaps if _ci(d)["skill_point"] == m][-1]


def fail_rate(cmd, level, energy, adj=0):
    """% porażki: ceil((100-E)*(x0-E)/40), x0 z bazy gry; adj = korekta z kart (różnica względem podglądu)."""
    x0 = db()["fail"].get(f"{cmd}:{level}", 520) / 10
    if energy >= x0:
        return 0
    return min(99, max(0, math.ceil(round((100 - energy) * (x0 - energy) / 40, 6)) + adj))
