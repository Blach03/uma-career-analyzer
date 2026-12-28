#!/usr/bin/env python3
"""Buduje data/db.json z bazy gry (master.mdb) i kopiuje geometrię torów z draftu (../draft).

  python tools/build_db.py [--mdb ŚCIEŻKA]

Uruchom po aktualizacji gry (nowe skille, konie, karty). Baza gry jest tylko czytana (z kopii tymczasowej).
"""
import argparse, json, os, shutil, sqlite3, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
MDB = Path(os.environ.get("USERPROFILE", "~")).expanduser() / "AppData/LocalLow/Cygames/Umamusume/master/master.mdb"
# geometria torów z sąsiedniego folderu draftu (w repo: ../draft; stara nazwa Uma_Draft_Advisor też działa)
DRAFT = next((p for p in (ROOT.parent / "draft" / "data", ROOT.parent / "Uma_Draft_Advisor" / "data") if p.exists()), ROOT.parent / "draft" / "data")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mdb", default=str(MDB))
    a = ap.parse_args()
    if not Path(a.mdb).exists():
        sys.exit(f"Nie znaleziono bazy gry: {a.mdb}\nPodaj ścieżkę: --mdb ...")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "m.mdb"
        shutil.copy(a.mdb, tmp)
        con = sqlite3.connect(tmp)
        con.row_factory = sqlite3.Row
        db = extract(con)
        con.close()
    (ROOT / "data" / "db.json").write_text(json.dumps(db, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("db.json:", {k: len(v) for k, v in db.items() if hasattr(v, "__len__")})
    for src, dst in ((DRAFT / "raw" / "course_data.json", "courses.json"), (DRAFT / "tracks.json", "tracks.json")):
        if src.exists():
            shutil.copy(src, ROOT / "data" / dst)
            print("skopiowano", dst)
        else:
            print("UWAGA: brak", src, "- zostaje poprzednia wersja", dst)


def extract(con):
    q = lambda s, *a: con.execute(s, a).fetchall()
    text = {}
    for r in q('select category c,"index" i,text t from text_data where category in (4,6,28,47,75,170,290)'):
        text.setdefault(r["c"], {})[r["i"]] = r["t"].replace("\\n", " ").replace("\n", " ")
    T = lambda c, i, d="?": text.get(c, {}).get(i, d)
    cost = {r["id"]: r["need_skill_point"] for r in q("select id,need_skill_point from single_mode_skill_need_point")}
    skills = {}
    for r in q("select * from skill_data"):
        alts = []
        for n in (1, 2):
            if not r[f"condition_{n}"]:
                continue
            eff = [[r[f"ability_type_{n}_{k}"], r[f"float_ability_value_{n}_{k}"], r[f"target_type_{n}_{k}"]]
                   for k in (1, 2, 3) if r[f"ability_type_{n}_{k}"]]
            if eff:
                alts.append({"pre": r[f"precondition_{n}"], "cond": r[f"condition_{n}"],
                             "dur": r[f"float_ability_time_{n}"], "eff": eff})
        skills[r["id"]] = {"name": T(47, r["id"]), "rarity": r["rarity"], "group": r["group_id"], "rate": r["group_rate"],
                           "grade": r["grade_value"], "tags": str(r["tag_id"]).split("/"), "cost": cost.get(r["id"]),
                           "wit": r["activate_lot"], "alts": alts}
    sets = {}
    for r in q("select available_skill_set_id s,skill_id k,need_rank n from available_skill_set"):
        sets.setdefault(r["s"], []).append([r["k"], r["n"]])
    cards = {r["id"]: {"name": T(4, r["id"]) , "own": sets.get(r["available_skill_set_id"], [])}
             for r in q("select id,available_skill_set_id from card_data")}
    cond = {}
    for r in q("select * from skill_upgrade_condition"):
        cond.setdefault(r["description_id"], []).append({"id": r["id"], "num": r["num"], "text": T(290, r["id"])})
    for r in q("select * from skill_upgrade_description"):
        cards.get(r["card_id"], {}).setdefault("evo", []).append(
            {"rank": r["rank"], "skill": r["skill_id"], "conds": cond.get(r["id"], [])})
    eff = {}
    lv = ["init"] + [f"limit_lv{k}" for k in range(5, 51, 5)]
    for r in q("select * from support_card_effect_table"):
        eff.setdefault(r["id"], {})[r["type"]] = [r[c] for c in lv]      # wartości na poziomach 1,5,10..50; -1 = interpolacja
    uniq = {}
    for r in q("select * from support_card_unique_effect"):
        uniq[r["id"]] = {"lv": r["lv"], "eff": [[r[f"type_{k}"], r[f"value_{k}"]] + [r[f"value_{k}_{j}"] for j in (1, 2, 3, 4)]
                                               for k in (0, 1) if r[f"type_{k}"]]}
    supports = {r["id"]: {"name": T(75, r["id"]), "cmd": r["command_id"], "type": r["support_card_type"], "rarity": r["rarity"],
                          "chara": r["chara_id"], "outings": r["outing_max"], "passion": r["effect_id"],
                          "eff": eff.get(r["effect_table_id"], {}), "uniq": uniq.get(r["unique_effect_id"])}
                for r in q("select * from support_card_data")}
    sex = {r["id"]: r["sex"] for r in q("select id,sex from chara_data")}
    card_exp = {}
    for r in q("select rarity,level,total_exp from support_card_level order by rarity,level"):
        card_exp.setdefault(r["rarity"], []).append(r["total_exp"])
    for r in q("select * from card_data"):
        cards[r["id"]]["sex"] = sex.get(r["chara_id"], 0)            # 2 = klacz (wyścigi filly)
        cards[r["id"]]["growth"] = [r["talent_speed"], r["talent_stamina"], r["talent_pow"], r["talent_guts"], r["talent_wiz"]]
    for r in q("select * from card_rarity_data"):                    # startowe statystyki i aptitude (dla komendy `talia`)
        c = cards.get(r["card_id"])
        if c is not None:
            c.setdefault("base", {})[r["rarity"]] = [r[k] for k in ("speed", "stamina", "pow", "guts", "wiz")]
            c["apt"] = {k: r["proper_" + k] for k in ("distance_short", "distance_mile", "distance_middle", "distance_long", "running_style_nige",
                        "running_style_senko", "running_style_sashi", "running_style_oikomi", "ground_turf", "ground_dirt")}
    setr = {}
    for r in q("select id,race_set_id from single_mode_route_race order by race_set_id,turn,id"):
        setr.setdefault(r["race_set_id"], []).append(r["id"])
    route = {}
    for r in q("select chara_id c,scenario_id s,race_set_id i,condition_set_id k from single_mode_route order by priority"):
        if not r["k"] and r["i"] in setr:
            route.setdefault(r["c"], {}).setdefault(r["s"], setr[r["i"]])
    for r in q("select support_card_id c,hint_value_1 k from single_mode_hint_gain where hint_gain_type=0 order by id"):
        if r["c"] in supports and r["k"] in skills:                  # hinty z treningów
            supports[r["c"]].setdefault("hints", []).append(r["k"])
    for r in q("select id,start_date from support_card_data"):
        supports[r["id"]]["start"] = r["start_date"]
    fan = {}
    for r in q('select fan_set_id s,fan_count c from single_mode_fan_count order by fan_set_id,"order"'):
        fan.setdefault(r["s"], []).append(r["c"])
    programs = {r["id"]: {"name": T(28, r["ri"]), "grade": r["grade"], "course": r["course_set"],
                          "m": r["month"], "h": r["half"], "perm": r["race_permission"], "filly": r["filly_only_flag"], "fans": r["need_fan_count"],
                          "gain": fan.get(r["fs"], []), "n": r["entry_num"], "base": r["bp"]}
                for r in q("""select p.id id,p.race_instance_id ri,p.month month,p.half half,p.race_permission race_permission,
                              p.filly_only_flag filly_only_flag,p.need_fan_count need_fan_count,r.grade grade,r.course_set course_set,
                              r.entry_num entry_num,p.fan_set_id fs,p.base_program_id bp
                              from single_mode_program p join race_instance i on i.id=p.race_instance_id
                              join race r on r.id=i.race_id""")}
    fail = {f"{r['command_id']}:{r['command_level']}": r["failure_rate"]
            for r in q("select command_id,command_level,failure_rate from single_mode_training")}
    routes = {r["id"]: [r["turn"], r["race_type"], r["condition_id"], r["determine_race"], r["condition_type"], r["condition_value_1"]]
              for r in q("select id,turn,race_type,condition_type,condition_id,condition_value_1,determine_race from single_mode_route_race")}     # condition_type 3 = zdobądź value_1 fanów; 1 = miejsce co najwyżej value_1
    ranks = [[r["id"], r["min_value"]] for r in q("select id,min_value from single_mode_rank order by id")]
    return {"skills": skills, "cards": cards, "supports": supports, "programs": programs, "fail": fail, "ranks": ranks, "card_exp": card_exp, "routes": routes, "chara_routes": route}


if __name__ == "__main__":
    main()
