#!/usr/bin/env python3
"""Dobiera parametry strategii używanej w losowanych przyszłościach (cross-entropy). Zapis: data/policy.json.

  python tools/tune.py [KARIERA] [--gen 30] [--pop 64]

Bez podanej KARIERY stroi na 4 ostatnich naraz. Warto uruchomić po zmianie talii. Strategia gra od T1; oceniana jest średnia ocena końcowa z wielu losowych karier.
"""
import argparse, json, sys, time
from multiprocessing import Pool
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import ev, load, sim

ADD = {"race", "hold", "holdR"}          # parametry, które mogą być ujemne: krok dodawany, reszta mnożona
G = {}


def setup(paths):
    G["L"] = []
    for path in paths:
        c = load.Career(path)
        T = c.turns[min(t for t, x in c.turns.items() if x.dec is not None)]
        env = ev.make_env(c, T.pre)                         # stan z początku: inaczej nie ma wyścigów po fanów i koń z fan goal zawsze odpada
        s, _ = ev.state_of(c, T, env)
        ev.set_weights(env, s, T.n, K=300)
        G["L"].append((env, s, T.n))


def play(job):
    p, seed, K = job
    K //= len(G["L"])
    idx, out = np.arange(K), []
    f = lambda env, s, t, R: sim.step(env, s, t, *sim.choose(env, s, t)[:3], R)
    for env, s, t in G["L"]:
        env.p = p
        m = sim.take({k: v for k, v in s.items() if k != "_age"}, np.zeros(K, int))
        out.append(sim.rollout(env, m, t, seed, K, idx, f).mean())
    return float(np.mean(out))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("kariera", nargs="?")
    ap.add_argument("--gen", type=int, default=30)
    ap.add_argument("--pop", type=int, default=64)
    a = ap.parse_args()
    paths = [load.find_career(a.kariera)] if a.kariera else [p for p in load.list_careers() if load.Career(p).veteran][-4:]
    p0 = sim.load_policy()
    keys = list(sim.P0)
    mk = lambda x: {k: (p0[k] + 60 * v if k in ADD else p0[k] * float(np.exp(v))) for k, v in zip(keys, x)}
    rng = np.random.default_rng(5)
    mu, sd = np.zeros(len(keys)), np.full(len(keys), .45)
    t0 = time.time()
    with Pool(ev.nproc(), setup, (paths,)) as pool:
        base = np.mean(pool.map(play, [(p0, 9000 + i, 1000) for i in range(14)]))
        print(f"start: {base:.0f}")
        for g in range(a.gen):
            X = mu + sd * rng.standard_normal((a.pop, len(keys)))
            X[0] = mu
            r = np.array(pool.map(play, [(mk(x), 100 + g, 500) for x in X], chunksize=2))
            e = X[np.argsort(-r)[:a.pop // 5]]
            mu, sd = .3 * mu + .7 * e.mean(0), np.maximum(.04, .3 * sd + .7 * e.std(0))
            if g % 5 == 4:
                print(f"pokolenie {g + 1}: {r.mean():.0f} / najlepszy {r.max():.0f}  ({time.time() - t0:.0f} s)", flush=True)
        fin = np.mean(pool.map(play, [(mk(mu), 9000 + i, 1000) for i in range(14)]))
    print(f"koniec: {fin:.0f} (było {base:.0f})")
    if fin > base:
        (load.ROOT / "data" / "policy.json").write_text(json.dumps({"score": round(fin), "career": ", ".join(p.name for p in paths), "params": {k: round(v, 3) for k, v in mk(mu).items()}}, indent=1), encoding="utf-8")
        print(json.dumps({k: round(v, 2) for k, v in mk(mu).items()}))


if __name__ == "__main__":
    main()
