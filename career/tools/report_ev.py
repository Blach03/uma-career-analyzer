"""Raporty oparte na wartości oczekiwanej: cała kariera, pojedyncza tura, porada na żywo, pierwsza bogini."""
import json, os, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
import ev, load, sim
import events as EV
import raceodds as RO
from load import PL, STATS, ROOT, db

IC = "🔴🔵🟡"
GN = ["czerwona (Darley)", "niebieska (Godolphin)", "żółta (Byerley)"]
TN = [PL[s] for s in STATS] + ["SP"]
AN = [PL[s] for s in STATS] + ["Odpoczynek", "Wyjście", "Wyjście z boginią", "Wyścig", "Infirmary"]


def oname(o, pend=-1):
    a, use, k = o
    n = "Wyjście: " + ev.OUTN[k] if a == sim.GOUT else f"Wyścig: {db()['programs'][k]['name']}" if a == sim.RACE and k else AN[a]
    return n + (f" + użyj {IC[pend]}" if use else f" (trzymaj {IC[pend]})" if pend >= 0 else "")


def best(x):
    return max(x["res"], key=lambda r: r["ev"])


def one_race(res, keep=None):
    """Ranking od najlepszej opcji, z jednym (najlepszym) wyścigiem; keep = wybór gracza, który zostaje zawsze."""
    out, seen = [], set()
    for q in sorted(res, key=lambda q: -q["ev"]):
        a, use, _ = q["opt"]
        if a == sim.RACE and use in seen and q is not keep:
            continue
        if a == sim.RACE:
            seen.add(use)
        out.append(q)
    return out


def why(b, c):
    """Skąd różnica między opcją b (lepszą) a c: najpierw to, co widać od razu, potem skutki w dalszych turach."""
    out = []
    dn = b["now"] - c["now"]
    out.append(f"od razu {dn:+.0f}, w dalszych turach {b['ev'] - c['ev'] - dn:+.0f}")
    if abs(b["E"] - c["E"]) >= 8:
        out.append(f"energia po turze {b['E']:.0f} zamiast {c['E']:.0f}")
    if abs(b["k_dead"] - c["k_dead"]) >= .01:
        out.append(f"ryzyko niespełnienia celu {b['k_dead'] * 100:.0f}% zamiast {c['k_dead'] * 100:.0f}%")
    if "f_sta" in b:
        for k, w, m in (("f_sta", "Stamina na koniec", 8), ("f_pow", "Power na koniec", 8), ("f_wit", "Wit na koniec", 8), ("f_sp", "SP na koniec", 12)):
            if abs(b[k] - c[k]) >= m:
                out.append(f"{w} {b[k]:.0f} zamiast {c[k]:.0f}")
    if b.get("k_sec") is not None:
        for k, w in (("k_sec", "szansa na secret event"), ("k_cure", "secret event w pełnej wersji (status wyleczony)"), ("k_secr", "czerwona bogini na secret evencie")):
            if abs(b[k] - c[k]) >= .05:
                out.append(f"{w} {b[k] * 100:.0f}% zamiast {c[k] * 100:.0f}%")
    if abs(b.get("k_ult", 0) - c.get("k_ult", 0)) >= .03:
        out.append(f"level-upy ulta do końca {b['k_ult']:.2f} zamiast {c['k_ult']:.2f}")
    if abs(b["k_race"] - c["k_race"]) >= .15:
        out.append(f"{b['k_race'] - c['k_race']:+.1f} wyścigów opcjonalnych w całej reszcie kariery")
    if abs(b["fail"] - c["fail"]) >= .02:
        out.append(f"porażka {b['fail'] * 100:.0f}% zamiast {c['fail'] * 100:.0f}%")
    if abs(b["pas"] - c["pas"]) >= .1:
        out.append(f"szansa na Pure Passion w następnej turze {b['pas'] * 100:.0f}% zamiast {c['pas'] * 100:.0f}%")
    if abs(b["k_fr"] - c["k_fr"]) >= .15:
        out.append(f"{b['k_fr'] - c['k_fr']:+.1f} friendship treningów do końca")
    if abs(b["k_rest"] - c["k_rest"]) >= .15:
        out.append(f"{b['k_rest'] - c['k_rest']:+.1f} odpoczynków do końca")
    if abs(b["k_god"] - c["k_god"]) >= .08:
        out.append(f"{b['k_god'] - c['k_god']:+.2f} użyć bogini do końca")
    return "; ".join(out)


def verdict(loss, se):
    return "remis" if loss < max(40, 2 * se) else "gorsze" if loss < 120 else "błąd"


def career_section(r, car, data, limit=None):
    """Sekcja raportu: bilans, najdroższe decyzje, wszystkie tury, boginie, kolory z eventów."""
    rows, bad = [], []
    for n, x in data.items():
        if x["chosen"] is None or len(x["res"]) < 2:
            continue
        b, c = best(x), x["res"][x["chosen"]]
        v = verdict(x["loss"], x["loss_se"])
        if v != "remis":
            bad.append((x["loss"], n, x, b, c))
        z = one_race(x["res"], c)[:4]
        rows.append([f"T{n}", oname(c["opt"], x["pend"]), "✔" if b is c else f"{-x['loss']:.0f} ±{x['loss_se']:.0f}" + (" (remis)" if v == "remis" else ""),
                     " · ".join(f"{oname(q['opt'], x['pend'])} {q['ev'] - b['ev']:.0f}" if q is not b else f"**{oname(q['opt'], x['pend'])}**" for q in z)])
    bad.sort(key=lambda z: -z[0])
    r("Każda opcja: wykonana teraz, a potem reszta kariery rozegrana setki razy na losowych przyszłościach. Liczba to średnia ocena na końcu względem najlepszej opcji. "
      "Model nie widzi, co naprawdę wydarzyło się później; zna tylko kalendarz celów, obóz letni i koniec roku.\n")
    f = min(data)
    if len(data) > 5:
        ok = sum(1 for x in data.values() if x["chosen"] is not None and verdict(x["loss"], x["loss_se"]) == "remis")
        r(f"- Tury zagrane najlepiej albo na remis: **{ok} z {len(rows)}**.")
        opt = sum(l for l, n, x, b, c in bad if c["opt"][0] == sim.RACE)
        tr = sum(l for l, *_ in bad) - opt
        r(f"- Średnio stracone na decyzjach (bez remisów): ok. **{tr:.0f}** oceny na treningach, wyjściach i boginiach oraz ok. **{opt:.0f}** na wyścigach opcjonalnych. "
          "To górne szacunki: najlepsza opcja jest wybierana z tych samych losów, a model nie zna epitetów i skilli z wyścigów.")
        r(f"- Przewidywany wynik w modelu: T{f} {best(data[f])['ev']:.0f}, ostatnia decyzja {best(data[max(data)])['ev']:.0f}. Skala modelu wycenia też hinty i średnią cenę SP, więc nie jest to dokładnie ocena z gry.\n")
    r("### Najdroższe decyzje\n")
    if not bad:
        r("Brak.\n")
    for l, n, x, b, c in bad[:limit]:
        r(f"- **T{n}: {oname(c['opt'], x['pend'])} → {oname(b['opt'], x['pend'])}: −{l:.0f}** (±{x['loss_se']:.0f}). Lepsza opcja: {why(b, c)}.")
    r("")
    r("<details><summary>Ranking opcji w każdej turze</summary>\n")
    r.table(["Tura", "Wybrane", "Względem najlepszej", "Ranking (najlepsza → dalej, różnica oceny)"], rows)
    r("</details>\n")
    if car.gm:
        goddess_section(r, car, data)
    return [(l, n, oname(c["opt"], x["pend"]), oname(b["opt"], x["pend"])) for l, n, x, b, c in bad]


def goddess_section(r, car, data):
    rows = []
    for n, x in data.items():
        if x["pend"] < 0:
            continue
        u = [q for q in x["res"] if q["opt"][1]]
        h = [q for q in x["res"] if not q["opt"][1]]
        if not u or not h:
            continue
        a, b = max(u, key=lambda q: q["ev"]), max(h, key=lambda q: q["ev"])
        d = a["ev"] - b["ev"]
        c = x["res"][x["chosen"]] if x["chosen"] is not None else None
        did = "?" if c is None else "użyta" if c["opt"][1] else "trzymana"
        alt = ""
        if x.get("alt"):
            m = max(v for v, _ in x["alt"])
            alt = " ".join(f"{IC[i]}{v - m:.0f}" for i, (v, _) in enumerate(x["alt"]))
        rows.append([f"T{n}", IC[x["pend"]], did, f"{'użyć' if d > 0 else 'trzymać'} ({abs(d):.0f})" if abs(d) >= 40 else "remis", oname(a["opt"], x["pend"]), oname(b["opt"], x["pend"]), alt])
    r("### Użyć boginię czy trzymać?\n")
    r("Trzymanie zachowuje płaskie bonusy z pełnej planszy, ale wstrzymuje nowe tokeny. Ostatnia kolumna: ile straciłbyś, mając w tej turze boginię innego koloru.\n")
    r.table(["Tura", "Gotowa", "Co zrobiłeś", "Lepiej", "Najlepsze użycie", "Najlepsze trzymanie", "Kolor vs najlepszy"], rows)
    col = [(n, x) for n, x in data.items() if x["col"]]
    if col:
        r("### Kolor tokenu z eventu karty Progenitors and Guides\n")
        r("Jeśli po treningu wypadnie event z wyborem koloru: różnica oceny względem najlepszego koloru.\n")
        r.table(["Tura", "Plansza", "🔴", "🔵", "🟡"],
                [[f"T{n}", "".join(IC["RBY".index(load.frag(i)[0])] for i in car.turns[n].board["frags"]) or "pusta", *[f"{v - max(x['col'][1]):.0f}" if v < max(x["col"][1]) - .5 else "**najlepszy**" for v in x["col"][1]]] for n, x in col])


# ---------------------------------------------------------------- jedna tura / porada
def _tok(a):
    path, n, name, goal = a
    car = load.Career(path)
    T = car.turns[n]
    env = ev.make_env(car, T.pre, goal=goal)
    s, _ = ev.state_of(car, T, env)
    ev.set_weights(env, s, n)
    V = ev.token_variants()
    return name, ev.variants(env, s, n, {name: V[name]}, 1500)[name]


def goddess_cell(env, s, n, opt, pend):
    """Event karty bogini przy tej opcji: tylko na placówce, na której karta stoi (albo wyjście, które włącza Pure Passion)."""
    a, use, k = opt
    if a == sim.GOUT and k == 3 and s["fin"][0] == 1:
        return "włącza PP"
    if env.g is None or n < 3 or a > 4 or a != s["pos"][0, env.g]:
        return "–"
    if not s["met"][0]:
        return "1. spotkanie"
    q = float(sim.event_p(env, s["glv"], np.array([pend if use else -1]), s["pas"])[0])
    room = pend < 0 and s["n"][0] + s["ok"][0, a] < 8               # pełna plansza albo używana bogini = bez dodatkowego tokena
    return f"{q * 100:.0f}%" + (" +token" if room else "")


def goal_line(env, b, sp_now=None):
    """Tryb PvP: prognoza końca kariery przy najlepszej opcji względem celów."""
    g, tol, out = env.goal, sim.STA_TOL, []
    for k, w in (("sta", "Stamina"), ("pow", "Power"), ("wit", "Wit"), ("sp", "SP")):
        if g[k]:
            v = b["f_" + k]
            out.append(f"   {w:8}{v:6.0f} / cel {g[k]:<5} {'✔' if v >= g[k] else f'✔ (do celu {g[k] - v:.0f})' if v >= g[k] - tol else f'BRAKUJE ok. {g[k] - v:.0f}':22} szansa na co najmniej {g[k] - tol}: {b['ok_' + k] * 100:.0f}%")
    return ("\n* = średnia prognoza na koniec kariery (SP razem z już wydanymi); ocena = różnica w samej ocenie\nCELE PVP"
            + (f" (SP zdobyte do tej pory: {sp_now:.0f}, razem z wydanymi)" if sp_now is not None else "") + "\n" + "\n".join(out))


def print_passion(env, s, n, res, pend):
    """Jedna linia pod tabelą zamiast szansy powtórzonej przy każdej opcji."""
    if env.g is None or n < 3 or not s["met"][0]:
        return
    f = int(s["pos"][0, env.g])
    where = f"karta bogini stoi na {AN[f]}" if f < 5 else "karty bogini nie ma teraz na żadnym treningu"
    if s["pas"][0]:
        on = [q["pas"] for q in res if q["opt"][0] == f]
        off = [q["pas"] for q in res if q["opt"][0] != f]
        t = [f"{max(off) * 100:.0f}%"] if off else []
        if on and (not off or max(on) - max(off) >= .01):
            t.append(f"{max(on) * 100:.0f}% po treningu z kartą bogini")
        print(f"\nPure Passion trwa, {where}. Szansa, że potrwa też w następnej turze: " + ", ".join(t))
    elif f < 5:
        print(f"\nPure Passion nie trwa, {where}" + ("; jej event włączy Pure Passion" if s["unl"][0] else "; wyjścia jeszcze zablokowane, więc event nie włączy Pure Passion"))


def print_turn(x, env, s, av, mark=True, reason=True):
    p = x["pend"]
    z = one_race(x["res"], x["res"][x["chosen"]] if mark and x["chosen"] is not None else None)
    w = max(len(oname(q["opt"], p)) for q in z) + 1                 # szerokość dopasowana do nazw, żeby wiersze się nie łamały
    dead = any(q["k_dead"] >= 5e-4 for q in x["res"])               # kolumna tylko wtedy, gdy jest jakiekolwiek ryzyko
    G = env.goal
    mid = lambda q: f"{q['f_sta']:7.0f}{q['f_pow']:7.0f}{q['f_wit']:6.0f}{q['f_sp']:6.0f}{q['f_score'] - b['f_score']:7.0f}" if G else ""
    print(f"\n{'':3}{'opcja':{w}}{'różnica':>8}{'±':>4}" + (f"{'Sta*':>7}{'Pow*':>7}{'Wit*':>6}{'SP*':>6}{'ocena':>7}" if G else "") + f"{'energia':>8}{'porażka':>8}{'event bogini':>13}" + (f"{'brak celu':>10}" if dead else "") + "  token")
    b = z[0]
    for q in z:
        i = q["opt"][0]
        tok = "" if s["wis"][0] >= 0 or x["n"] < 3 or not s["ok"][0, i] else IC[s["oc"][0, i]] + TN[s["ot"][0, i]] + (" x2" if s["ok"][0, i] > 1 else "")
        c = mark and x["chosen"] is not None and x["res"][x["chosen"]]["opt"] == q["opt"]
        d = q["ev"] - b["ev"]
        print(f"{'>> ' if c else '   '}{oname(q['opt'], p):{w}}{d:8.0f}{q['se']:4.0f}{mid(q)}{q['E']:8.0f}{q['fail'] * 100:7.0f}%{goddess_cell(env, s, x['n'], q['opt'], p):>13}" + (f"{q['k_dead'] * 100:9.1f}%" if dead else "") + f"  {tok}")
    if G:
        print(goal_line(env, b, s["sp"][0]))
    print_passion(env, s, x["n"], x["res"], p)
    if x["chosen"] is not None and x["res"][x["chosen"]]["opt"] != b["opt"]:
        print("\nDlaczego lepsza:", why(b, x["res"][x["chosen"]]))
    elif reason and len(z) > 1:
        print(f"\nPrzewaga nad drugą opcją ({oname(z[1]['opt'], p)}):", why(b, z[1]))
    if x["col"]:
        f, v, se = x["col"]
        o = sorted(range(3), key=lambda c: -v[c])
        print(f"Jeśli wypadnie event bogini (trening {AN[f]}): " + "   ".join(green(f" {IC[c]} NAJLEPSZA ") if c == o[0] else f"{IC[c]} {v[c] - v[o[0]]:.0f}" + (" remis" if v[o[0]] - v[c] < max(15, 2 * se[c]) else "") for c in range(3)))      # kolejność jak w grze
    if x.get("alt"):
        m = max(v for v, _ in x["alt"])
        print("Gdyby gotowa była inna bogini: " + ", ".join(f"{IC[i]} {v - m:.0f}" for i, (v, _) in enumerate(x["alt"])))


def header(s, env, n):
    g = " ".join(IC[c] + TN[t] for c, t in zip(s["col"][0, :s["n"][0]], s["typ"][0])) or "pusta"
    print(f"T{n}  energia {s['E'][0]:.0f}/{s['mE'][0]:.0f}  mood {s['mood'][0]}/5  " + "  ".join(f"{PL[k]} {v:.0f}" for k, v in zip(STATS, s["S"][0])))
    print(f"Plansza: {g}   poziomy bogiń: " + " ".join(f"{IC[i]}{v}" for i, v in enumerate(s["glv"][0])) + ("   Pure Passion trwa" if s["pas"][0] else ""))
    nx = [t for t in sorted(env.mand) if t > n][:1]
    if nx:
        print(f"Następny obowiązkowy wyścig: T{nx[0]} (za {nx[0] - n})")
    for w in (fans_line(s, env, n), ult_line(s, env, n) if env.ult and not env.goal and n < max(env.ult["fans"]) else ""):
        if w:
            print(w)
    if env.sec and n <= env.sec["turn"]:
        print(secret_line(s, env, n))


def ult_line(s, env, n):
    """Level ulta: tylko to, czego brakuje (fani na najbliższy próg, wspólne treningi z Akikawą na Fan Fest)."""
    f, out = s["fans"][0], []
    for t, need in env.ult["fans"].items():
        way = sum(r.fan[0] for q, r in env.mr.items() if n <= q < t) + sum(v for q, v in env.wf.items() if n <= q < t)
        if t > n and f + way < need:
            out.append(f"T{t} brakuje {need - f - way:.0f} fanów")
            break
    if n < sim.AKI_T:
        a, way = s["ak"][0], sim.aki_free(env, n) + (sim.AKI_RACE if n in env.mand else 0)
        k, p = int(np.ceil(max(0, sim.AKI_BOND - a - way) / sim.AKI_TRAIN)), int(s["apos"][0])
        if k:
            out.append(f"wspólne treningi z Akikawą do T{sim.AKI_T}: {k}" + (f" (teraz: {AN[p]})" if p < 5 else ""))
    return f"Level ulta (+{env.ult['v']}): " + "; ".join(out) if out else ""


def secret_line(s, env, n):
    """Secret event tego konia: nagroda przy obecnym race bonusie i co jeszcze trzeba zrobić."""
    x, z = env.sec, env.sec["status"]
    f = lambda q, m: " / ".join(str(int(np.floor(np.floor(q[k] * env.rb + 1e-9) * m + 1e-9))) for k in ("st", "sp"))
    out = [f"Secret event: T{x['turn']} {x['wyscig']} (wygrana, za {x['turn'] - n} tur). Race bonus {env.d.race_bonus:.0f}%: do każdej statystyki / SP = {f(x['wyleczone'], 1)}, z {IC[0]} {f(x['wyleczone'], 1.35)}; "
           f"bez wyleczenia {f(x['niewyleczone'], 1)}, z {IC[0]} {f(x['niewyleczone'], 1.35)}"]
    god = env.g is not None and not s["outs"][0, 1]
    if s["pp"][0] < 0:
        out.append(f"{z['nazwa']}: MASZ, wylecz przed T{x['turn']} – " + ("wyjście z Godolphin (na pewno) albo " if god and s["unl"][0] else "") + f"infirmary (ok. {x['infirmary'] * 100:.0f}%)")
    elif n < z["tura"]:
        out.append(f"{z['nazwa']}: przyjdzie w T{z['tura']}. Wyjście z Godolphin " + ("zachowaj na wtedy" if god else "już zużyte, zostaje infirmary"))
    elif n == z["tura"]:
        out.append(f"{z['nazwa']}: przychodzi w tej turze (event) albo już wyleczone")
    else:
        out.append(f"{z['nazwa']}: wyleczone")
    return "\n".join(out)


def fans_line(s, env, n):
    """Tylko to, co wymaga działania: najbliższy próg fanów, na który nie wystarczą obowiązkowe wyścigi."""
    f, out = s["fans"][0], []
    for last, need, name in env.fg:
        if last < n or f >= need:
            continue
        way = sum(r.fan[0] for t, r in env.mr.items() if n <= t <= last) + RO.wbc_way(env, n, last, name)
        if f + way >= need:
            continue                                        # wystarczą wyścigi, które i tak są obowiązkowe
        opt = [t for t in range(n, last + 1) if env.races.get(t) and any(f + sum(m.fan[0] for q, m in env.mr.items() if n <= q < t) >= r.need for r in env.races[t])]
        out.append(f"BRAKUJE {need - f - way:.0f} fanów na „{name}”: potrzebny dodatkowy wyścig, tur z wyścigiem: {len(opt)}, ostatnia T{opt[-1] if opt else '–'}" + ("  << TO OSTATNIA SZANSA" if opt == [n] else ""))
        break
    out += [f"UWAGA: cel kariery do T{t} to liczba wyścigów ({v}, ranga co najmniej {g}). Model go NIE pilnuje: policz te wyścigi samodzielnie." for t, v, g in getattr(env, "other", []) if t >= n]
    return "\n".join(out)


def print_races(s, env, n, res, K):
    """Wyścigi dostępne teraz i porównanie: wyścig teraz czy w późniejszej turze."""
    R = [r for r in env.races.get(n, []) if s["fans"][0] >= r.need]
    ap = " GFEDCBAS"
    if R:
        print("\nWyścigi w tej turze (szanse z symulacji Twoich statystyk i aptitude z rywalami z zapisanych karier):")
        for r in R:
            c = r.at(s["S"], s["mood"])[0]
            print(f"   {r.name:32}{ {100: 'G1', 200: 'G2', 300: 'G3', 400: 'OP', 700: 'Pre-OP'}[r.grade]:7}{r.D} m  aptitude dystansu {ap[r.da]}  1. miejsce {c[0] * 100:3.0f}%  do 5. {c[min(4, r.n - 1)] * 100:3.0f}%  fani 1./3./5.: {r.fan[0]:.0f}/{r.fan[2]:.0f}/{r.fan[4]:.0f}")
    nr = [q for q in res if q["opt"][0] != sim.RACE]
    if not nr:
        return
    P = ev.race_plan(env, s, n, max(nr, key=lambda q: q["ev"])["opt"], K)
    if P:
        print("\nKiedy zrobić wyścig po fanów? (sztywny plan: do tej tury trening, potem ten wyścig)")
        print(f"   {'tura':6}{'wyścig':34}{'różnica':>8}{'±':>4}{'1. miejsce':>12}{'zamyka próg':>13}{'brak celu':>11}")
        for q in P[:12]:
            print(f"   T{q['u']:<5}{q['race'].name:34}{-q['loss']:8.0f}{q['se']:4.0f}{q['p1'] * 100:11.0f}%{q['ok'] * 100:12.0f}%{q['dead'] * 100:10.1f}%")


def green(t):
    """Zielone tło w terminalu; w pliku albo potoku zwykły tekst."""
    if not (sys.__stdout__ and sys.__stdout__.isatty()):
        return t
    os.system("")                                           # włącza kolory w starszych oknach Windows
    return f"\x1b[30;102m{t}\x1b[0m"


def print_event(x):
    """Tabela wyborów w evencie: kolejność jak na ekranie gry, najlepszy wybór wyróżniony."""
    b = min(x["res"], key=lambda r: r["loss"])
    print(f"EVENT T{x['n']}: {x['title']}   (energia {x['en']:.0f}, mood {x['mood']}/5)\n")
    for r in sorted(x["res"], key=lambda r: r["nr"]):
        o, best_ = r["out"], r is b
        note = "NAJLEPSZY" if best_ else f"{0 - round(r['loss'])} ±{r['se']:.0f}" + (" remis" if r["loss"] < max(15, 2 * r["se"]) else "")
        t = f"{'>>>' if best_ else '   '} {r['nr']}. {note:14} " + (o[0]["text"] if len(o) == 1 else f"{len(o)} możliwe wyniki:")
        print((green(t + " ") if best_ else t) + ("   <- Twój wybór" if r["nr"] == x["picked"] else ""))
        for q in o if len(o) > 1 else []:
            print(f"{'':22}ok. {q['p'] * 100:.0f}% ({q['v']:+.0f}): {q['text']}")
        if r["need"] is not None and 0 < r["need"] < 1:
            print(f"{'':22}szansa to szacunek; ten wybór jest najlepszy, gdy lepszy wynik wypada częściej niż w {r['need'] * 100:.0f}%")
    print("\nWybierz " + green(f" {b['nr']}. od góry ") + " (kolejność jak w grze)")


def cmd_events(car, a):
    """Eventy z wyborem w podanej turze: co było najlepsze i co wybrał gracz."""
    X = ev.event_snaps(car, a.tura)
    if not X:
        return print(f"\nT{a.tura}: żadnego eventu z wyborem.")
    with Pool(ev.nproc(10)) as p:
        for d, u in X:
            x = ev.event_ev(car, d, u, ev.goal_of(a), a.proby or 2000, pmap=p.map)
            print()
            print_event(x) if x else print("Event z wyborem, ale bez zapisanych nagród.")


def cmd_tura(car, a):
    n = a.tura
    if a.event:
        return cmd_events(car, a)
    if n not in car.turns or car.turns[n].dec is None:
        sys.exit(f"Brak tury z decyzją: {n}")
    T = car.turns[n]
    env = ev.make_env(car, T.pre, goal=ev.goal_of(a))
    s, av = ev.state_of(car, T, env)
    with Pool(ev.nproc(11)) as p:
        tk = p.map_async(_tok, [(car.path, n, k, ev.goal_of(a)) for k in ev.token_variants()], chunksize=1) if s["wis"][0] < 0 and s["n"][0] < 8 and 3 <= n < 78 else None
        x = ev.turn_ev(car, n, a.proby or 1600, goal=ev.goal_of(a))
        tk = dict(tk.get()) if tk else None
    header(s, env, n)
    print_turn(x, env, s, av)
    if a.wyscigi and n not in env.mand:
        print_races(s, env, n, x["res"], 1000)
    if tk:
        z = tk["brak"]
        f = lambda k: f"{(tk[k] - z).mean():+.0f}"
        print("\nIle wart jest 1 dodatkowy fragment na tej planszy (±%.0f):" % ((tk["c0"] - z).std() / len(z) ** .5))
        print("  kolor: " + "  ".join(IC[c] + f(f"c{c}") for c in range(3)) + "    typ: " + "  ".join(f"{TN[y]} {f(f't{y}')}" for y in range(6)))


def cmd_doradz(car, a):
    """Porada na żywo: ostatni zapis kariery w toku albo ręcznie podany stan (--stan)."""
    if a.szablon:
        T = [t for t in car.turns.values() if t.dec is not None][-1] if not a.tura else car.turns[a.tura]
        env = ev.make_env(car, T.pre)
        s, av = ev.state_of(car, T, env)
        Path(a.szablon).write_text(json.dumps(to_json(car, T, env, s, av), ensure_ascii=False, indent=1), encoding="utf-8")
        return print("Zapisano stan do edycji:", a.szablon)
    if a.stan:
        n, env, s, av = from_json(json.loads(Path(a.stan).read_text(encoding="utf-8")), car, ev.goal_of(a))
    else:
        u = EV.waiting(car) if a.event and not a.tura else None
        if u:                                               # gra czeka na wybór w evencie
            with Pool(ev.nproc(10)) as p:
                x = ev.event_ev(car, car.snaps[-1][2], u, ev.goal_of(a), a.proby or 2000, pmap=p.map)
            return print_event(x) if x else print("Gra czeka na wybór w evencie, ale nie zapisała jeszcze nagród. Spróbuj za chwilę.")
        T = car.turns[a.tura] if a.tura else [t for t in car.turns.values() if t.dec is not None][-1]
        return advise(car, T, a, pre=bool(T.kind))
    _advise(n, env, s, av, a)


def advise(car, T, a, pre=False, par=None):
    """Porada dla tury T. Gdy bogini jest już użyta w tej turze, zostają tylko opcje „+ użyj”, liczone ze stanu sprzed użycia."""
    used = not pre and T.used is not None and T.pre is not T.dec
    d = T.pre if pre or used else T.dec
    env = ev.make_env(car, d, goal=ev.goal_of(a))
    s, av = ev.state_of(car, T, env, pre=pre or used)
    opts = [o for o in ev.options(env, s, av, T.n) if o[1]] if used else None
    _advise(T.n, env, s, av, a, opts or None, par)


def _advise(n, env, s, av, a, opts=None, par=None):
    ev.set_weights(env, s, n)
    res = ev.run(env, s, av, n, a.proby or 2000, opts=opts, par=par)
    x = {"n": n, "res": res, "chosen": None, "pend": int(s["wis"][0]), "col": None}
    header(s, env, n)
    x["col"] = ev.event_colors(env, s, av, n, par=par)
    print_turn(x, env, s, av, False, reason=par is None)
    if a.wyscigi and n not in env.mand:
        print_races(s, env, n, res, 1000)


def to_json(car, T, env, s, av):
    ci = load._ci(T.pre)
    J = {"_opis": "Stan jednej tury. Placówki: Speed, Stamina, Power, Guts, Wit. Tokeny: R/B/Y + typ. Karty = pozycje 1-6 w talii.",
         "tura": T.n, "kon": ci["card_id"], "talia": [[c, load_level(c, ci)] for c in env.d.ids], "speed_skille": env.d.speed_skills,
         "staty": dict(zip(TN, [int(v) for v in s["S"][0]])), "SP": int(s["sp"][0]), "energia": int(s["E"][0]), "maks_energia": int(s["mE"][0]), "mood": int(s["mood"][0]),
         "bond": [int(v) for v in s["bond"][0]], "poziomy_placowek": [int(min(5, 1 + v // 30)) for v in s["pts"][0]],
         "plansza": [f"{'RBY'[c]}:{TN[t]}" for c, t in zip(s["col"][0, :s["n"][0]], s["typ"][0])],
         "plaskie_bonusy": dict(zip(TN, [int(v) for v in s["F"][0]])), "gotowa_bogini": "RBY"[s["wis"][0]] if s["wis"][0] >= 0 else None,
         "poziomy_bogin": dict(zip("RBY", [int(v) for v in s["glv"][0]])), "pure_passion_od_ilu_tur": (s.get("_age", 0) if s["pas"][0] else None), "wyjscia_odblokowane": bool(s["unl"][0]),
         "wyjscia_zrobione": dict(zip("RBY", [bool(v) for v in s["outs"][0]])), "wyjscia_finalowe": int(s["fin"][0]), "charming": bool(s["charm"][0]), "practice": {-1: "Poor", 0: None, 1: "Perfect ○", 2: "Perfect ◎"}[int(s["pp"][0])], "infirmary_dostepne": sim.INF in av,
         "akikawa_bond": int(s["ak"][0]), "akikawa_trening": TN[int(s["apos"][0])] if s["apos"][0] < 5 else None,
         "wyscigi_pod_rzad": int(s["races"][0]), "fani": int(s["fans"][0]), "zostalo_eventow_kart": int((~s["ceu"][0]).sum()),
         "treningi": {TN[i]: {"karty": [k + 1 for k in range(env.d.n) if s["pos"][0, k] == i], "hint": [k + 1 for k in range(env.d.n) if s["pos"][0, k] == i and s["hintc"][0, k]],
                              "token": tk(s, i)} for i in range(5)},
         "odpoczynek": tk(s, sim.REST), "wyjscie": tk(s, sim.OUT) if sim.OUT in av else None, "wyscig": tk(s, sim.RACE) if sim.RACE in av else None}
    return J


def tk(s, i):
    return f"{'RBY'[s['oc'][0, i]]}:{TN[s['ot'][0, i]]}" + (":2" if s["ok"][0, i] > 1 else "") if s["ok"][0, i] else "-"


def load_level(c, ci):
    from cards import card_level
    return next(card_level(c, x["exp"]) for x in ci["support_card_array"] if x["support_card_id"] == c)


def from_json(J, car, goal=None):
    """Stan z pliku. Kalendarz celów i aptitude pochodzą z kariery `car` (musi to być ten sam koń)."""
    from cards import Deck
    if J["kon"] != car.card:
        print("UWAGA: kalendarz wyścigów pochodzi od innego konia:", car.name)
    env = ev.make_env(car, goal=goal)
    env = sim.Env(Deck([tuple(c) for c in J["talia"]], db()["cards"][J["kon"]]["growth"], J["speed_skille"]), env.mand, env.caps, env.o, env.sp_rate, env.hint, known=True)
    env.goal = goal
    ev.set_ult(env, load._ci(car.snaps[-1][2]))
    ev.set_events(env, car)
    s, n = sim.init(env, 1), J["tura"]
    s["ak"][0], s["apos"][0] = J.get("akikawa_bond", 0), TN.index(J["akikawa_trening"]) if J.get("akikawa_trening") else 5
    RO.attach(env, load._ci(car.snaps[-1][2]), n, [J["staty"][k] for k in TN[:5]])
    s["fans"][0] = J["fani"]
    ti = {k: i for i, k in enumerate(TN)}
    s["S"][0], s["sp"][0] = [J["staty"][k] for k in TN[:5]], J["SP"]
    s["E"][0], s["mE"][0], s["mood"][0], s["bond"][0] = J["energia"], J["maks_energia"], J["mood"], J["bond"]
    s["pts"][0] = [(v - 1) * 30 + 15 for v in J["poziomy_placowek"]]
    for k, x in enumerate(J["plansza"]):
        c, y = x.split(":")
        s["col"][0, k], s["typ"][0, k] = "RBY".index(c), ti[y]
    s["n"][0] = len(J["plansza"])
    for q in range(s["n"][0] // 2):                          # kryształy: kolor z lewej, typ przyjęty z lewej (suma bonusów i tak jest podana)
        s["c1c"][0, q], s["c1t"][0, q] = s["col"][0, 2 * q], s["typ"][0, 2 * q]
    s["F"][0] = [J["plaskie_bonusy"][k] for k in TN]
    s["glv"][0] = [J["poziomy_bogin"][k] for k in "RBY"]
    if J["gotowa_bogini"]:
        s["wis"][0] = "RBY".index(J["gotowa_bogini"])
    s["unl"][0], s["outs"][0], s["fin"][0] = J["wyjscia_odblokowane"], [J["wyjscia_zrobione"][k] for k in "RBY"], J["wyjscia_finalowe"]
    s["met"][0] = env.g is not None and J["bond"][env.g] > 20
    s["charm"][0], s["races"][0] = J["charming"], J["wyscigi_pod_rzad"]
    k = max(0, env.ce.n - J["zostalo_eventow_kart"])         # plik podaje tylko liczbę: najpierw odhaczane są pierwsze eventy z łańcuchów
    depth = [0 if p >= 0 or w < 1 else -1 for p, w in zip(env.ce.prev, env.ce.w)]
    s["ceu"][0, np.argsort(depth, kind="stable")[:k]] = True
    if J["pure_passion_od_ilu_tur"] is not None:
        s["pas"][0], s["_age"] = 1, J["pure_passion_od_ilu_tur"]
    av = {}
    def put(i, x):
        if x is None:
            return
        av[i] = 1
        s["ok"][0, i] = 0
        if x != "-":
            c, y, *m = x.split(":")
            s["oc"][0, i], s["ot"][0, i], s["ok"][0, i] = "RBY".index(c), ti[y], 2 if m else 1
    for k, x in J["treningi"].items():
        i = ti[k]
        put(i, x["token"])
        for c in x["karty"]:
            s["pos"][0, c - 1] = i
        for c in x["hint"]:
            s["hintc"][0, c - 1] = True
    s["pp"][0] = {"Poor": -1, "Perfect ○": 1, "Perfect ◎": 2}.get(J.get("practice"), 0)
    s["ok"][0, sim.INF] = 0
    if J.get("infirmary_dostepne") or s["pp"][0] < 0:
        av[sim.INF] = 1
    put(sim.REST, J["odpoczynek"]), put(sim.OUT, J["wyjscie"]), put(sim.RACE, J["wyscig"])
    for z in (s["oc"], s["ot"], s["ok"]):
        z[0, sim.GOUT] = z[0, sim.OUT]
    s["known"] = True
    return n, env, s, av


# ---------------------------------------------------------------- pierwsza bogini i pasywy
def _exp(a):
    path, t, kind, arg, K, seed = a
    car = load.Career(path)
    T = car.turns[t]
    env = ev.make_env(car, T.pre)
    s, _ = ev.state_of(car, T, env)
    ev.set_weights(env, s, t)
    def f(e, m):
        if kind == "force":
            e.force = arg
        elif kind == "ghost":
            e.ghost = arg
    return (kind, arg), seed, ev.variants(env, s, t, {"x": f}, K, seed)["x"]


def cmd_bogini(car, a, r):
    """Która bogini najpierw, ile warte są pasywy na turę, 3 różne czy 3 takie same."""
    if not car.gm:
        sys.exit("Tylko Grand Masters.")
    t = a.tura or 3
    lv = car.turns[t].levels
    seqs = [(x, y, z) for x in range(3) for y in range(3) for z in range(3)]
    W = [(11, 20), (30, 39), (50, 59)]
    W = [w for w in W if w[0] > t]
    gs = [(*w, *g) for w in W for g in ((5.0, 0, 0, 0), (0.0, 1, 0, 0), (0.0, 0, 1, 0), (0.0, 0, 0, 1))] if not any(lv.values()) else []
    jobs = [(car.path, t, k, x, 1000, 11 + 50 * b) for k, x in [("force", None)] + [("force", q) for q in seqs] + [("ghost", g) for g in gs] for b in range(3)]
    with Pool(ev.nproc()) as p:
        z = p.map(_exp, jobs, chunksize=1)
    R = {}
    for k, sd, v in sorted(z, key=lambda q: q[1]):
        R.setdefault(k, []).append(v)
    R = {k: np.concatenate(v) for k, v in R.items()}
    base = R[("force", None)]
    r(f"# {car.name} – kolejność bogiń i wartość pasywów (od T{t})\n")
    r(f"Liczone dla tej talii i tego konia, {len(base)} losowych karier na wariant. Zakładam, że dany kolor uda się zdobyć; koszt „ciągnięcia” koloru (gorszy trening) trzeba odjąć.\n")
    r("## Pierwsza bogini\n")
    F = {c: np.mean([R[("force", q)] for q in seqs if q[0] == c], 0) for c in range(3)}
    B = {c: max((R[("force", q)].mean(), q) for q in seqs if q[0] == c) for c in range(3)}
    m = max(F, key=lambda c: F[c].mean())
    r.table(["Pierwsza", "Średnio (różnica)", "±", "Najlepszy dalszy ciąg"], [[f"{IC[c]} {GN[c]}", f"{(F[c] - F[m]).mean():.0f}", f"{(F[c] - F[m]).std() / len(base) ** .5:.0f}", "".join(IC[i] for i in B[c][1])] for c in range(3)])
    r("## Pierwsze trzy boginie\n")
    top = max(seqs, key=lambda q: R[("force", q)].mean())
    D = lambda q: (R[("force", q)] - R[("force", top)])
    o = sorted(seqs, key=lambda q: -R[("force", q)].mean())
    r.table(["Kolejność", "Różnica do najlepszej", "±"], [["".join(IC[i] for i in q), f"{D(q).mean():.0f}", f"{D(q).std() / len(base) ** .5:.0f}"] for q in o])
    k3 = [q for q in seqs if len(set(q)) == 3]
    k1 = [q for q in seqs if len(set(q)) == 1]
    k2 = [q for q in seqs if len(set(q)) == 2]
    av = lambda L: np.mean([R[("force", q)] for q in L], 0)
    r(f"Trzy różne są średnio warte **{(av(k3) - av(k2)).mean():+.0f}** względem dwóch takich samych i **{(av(k3) - av(k1)).mean():+.0f}** względem trzech takich samych.\n")
    if gs:
        r("## Ile daje sama pasywa poziomu 1, mając ją przez 10 tur\n")
        r("Dodatkowy efekt włączony tylko w tym oknie, na tle zwykłej gry. +5% treningu daje każda bogini; druga część zależy od koloru. (Inny poziom tej samej bogini zmniejsza zysk energii / hintów.)\n")
        nm = ["+5% treningu (każda)", "🔴 −10% kosztu energii", "🔵 +20% hintów i eventów po treningu", "🟡 +20% eventów kart, +10% ich siły"]
        rows = []
        for i in range(4):
            row = [nm[i]]
            for j in range(len(W)):
                d = R[("ghost", gs[j * 4 + i])] - base
                row.append(f"{d.mean():+.0f} ±{d.std() / len(d) ** .5:.0f} ({d.mean() / 10:+.1f}/turę)")
            rows.append(row)
        r.table(["Pasywa", *[f"T{x}–{y}" for x, y in W]], rows)
    return R
