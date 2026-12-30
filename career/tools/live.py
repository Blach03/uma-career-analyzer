"""Podgląd na żywo: co kilka sekund sprawdza zapis kariery i po każdej nowej turze pokazuje aktualny ranking opcji."""
import contextlib, ctypes, hashlib, io, json, os, pickle, signal, sys, time
from multiprocessing import Pool
import ev, load, report_ev as V, raceodds as RO, events as EV


class Stale(Exception):
    """Stan gry zmienił się w trakcie liczenia."""


# ---------------------------------------------------------------- liczenie na wielu procesach
_E = {}


def _init():
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    with contextlib.suppress(Exception):                    # niższy priorytet, żeby gra się nie zacinała
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)


def _task(x):
    key, blob, r, seed, t, opts, evcol = x
    if _E.get("key") != key:
        _E.update(key=key, v=pickle.loads(blob))
    env, s = _E["v"]
    return ev._block(env, s, t, seed * 1000 + r, ev.CHUNK, opts, evcol)


class Par:
    """Rozdziela paczki ev.run na procesy. Losy zależą tylko od numeru rundy, więc wynik jest taki sam jak na jednym procesie."""

    def __init__(self, pool, workers, stale):
        self.pool, self.w, self.stale = pool, workers, stale

    def ahead(self, live):
        return max(1, self.w // live)

    def __call__(self, env, s1, t, seed, rounds, opts, live, evcol):
        blob, live = pickle.dumps((env, s1)), list(live)
        key = hashlib.sha1(blob).digest()                    # klucz z treści: proces nigdy nie użyje stanu z innej tury
        g = max(1, min(len(live), self.w // len(rounds)))
        parts = [live[i::g] for i in range(g)]
        J = self.pool.map_async(_task, [(key, blob, r, seed, t, [opts[i] for i in p], evcol) for r in rounds for p in parts], chunksize=1)
        while not J.ready():
            J.wait(.25)
            if self.stale():
                raise Stale
        q, out = iter(J.get()), {}
        for r in rounds:
            B = [next(q) for _ in parts]
            out[r] = ([i for p in parts for i in p], {k: [row for b in B for row in b[k]] for k in B[0]})
        return out


def check(car):
    """Skan (wiele procesów, kolejne tury na tych samych procesach) musi dać dokładnie to samo co liczenie po kolei."""
    N = [n for n, T in car.turns.items() if T.dec is not None and not T.forced][3:12:2]
    bad = []
    with Pool(3, _init) as p:
        for n in N:                                         # co druga tura w trybie PvP
            env = ev.make_env(car, car.turns[n].dec, goal={"sta": 900, "pow": 1000, "wit": 1000, "sp": 3300, "k": 2.0} if n % 4 < 2 else None)
            s, av = ev.state_of(car, car.turns[n], env, pre=False)
            if env.goal:
                ev.set_weights(env, s, n)
            A, B = ev.run(env, s, av, n, 200), ev.run(env, s, av, n, 200, par=Par(p, 3, lambda: False))
            if any(x["ev"] != y["ev"] for x, y in zip(A, B)):
                bad.append(f"T{n}")
    return ("skan liczy tak samo jak doradz", not bad, f"{len(N) - len(bad)}/{len(N)} tur {' '.join(bad)}")


# ---------------------------------------------------------------- co się dzieje w grze
def newest(arg):
    """(katalog kariery, ostatni plik tury, czasy zapisu tury i eventów) – tanie sprawdzenie, bez wczytywania.
    Eventy gra zapisuje chwilę po turze, więc ich czas też musi się liczyć."""
    L = [p for p in load.list_careers() if not arg or arg.lower() in p.name.lower()]
    p = L[-1] if L else None
    if p is None or not p.is_dir():
        return p, None
    f = max((f for f in os.listdir(p / "turns") if f.startswith("turn_") and f.endswith(".json")), default=None)
    m = lambda q: q.stat().st_mtime_ns if q.exists() else 0
    return p, f, m(p / "turns" / f) if f else 0, m(p / "events.json")


def phase(d):
    """„wybór” = gra czeka na decyzję, „koniec” = kariera zakończona, inaczej „trwa” (event, trening, wyścig)."""
    c = d["single_mode_load_common"]
    st = load._ci(d)["playing_state"]
    if st == 11:
        return "koniec"
    return "wybór" if st == 1 and not c.get("unchecked_event_array") and (c.get("home_info") or {}).get("command_info_array") else "trwa"


def signature(car, d, n):
    """Wszystko, od czego zależy ranking (też z listy eventów); zakup skilla go nie zmienia, bo liczy się suma SP: posiadane + wydane."""
    pts, start, races, hv, spent = ev.history(car, n, d)
    ci, c = load._ci(d), d["single_mode_load_common"]
    keys = ("turn", "speed", "stamina", "power", "guts", "wiz", "vital", "max_vital", "motivation", "fans", "chara_effect_id_array", "evaluation_info_array")
    return json.dumps([car.path.name, [float(x) for x in pts], start, sum(EV.in_deck(car, e) for e in car.events), races, hv, ci["skill_point"] + spent, [ci.get(k) for k in keys], c["home_info"]["command_info_array"], d.get("venus_data_set")], sort_keys=True)


# ---------------------------------------------------------------- ekran
TTY = sys.stdout.isatty()


def show(text):
    sys.stdout.write(("\x1b[2J\x1b[3J\x1b[H" if TTY else "\n" + "=" * 60 + "\n") + text.rstrip() + "\n\n")
    sys.stdout.flush()


_last = [None]


def status(text):
    if text == _last[0]:
        return
    _last[0] = text
    sys.stdout.write(f"\r\x1b[2K{text}" if TTY else text + "\n")
    sys.stdout.flush()


# ---------------------------------------------------------------- klawisz „skanuj ponownie”
_force = [False]


def pressed():
    """Czy od ostatniego sprawdzenia wciśnięto R, spację albo Enter (zapamiętuje to do obsłużenia)."""
    with contextlib.suppress(ImportError):
        import msvcrt
        while msvcrt.kbhit():
            k = msvcrt.getwch()
            if k == "\x03":
                raise KeyboardInterrupt
            if k in "rR \r\n":
                _force[0] = True
    return _force[0]


def wait(sec):
    t = time.time() + sec
    while time.time() < t and not pressed():
        time.sleep(.05)


END = "[R = skanuj ponownie, Ctrl+C = koniec]"
FRESH = 8                                                   # tyle sekund po zapisie event z początku tury może jeszcze zmienić stan


def scan(a):
    if TTY:
        os.system("")                                       # włącza kody ANSI w starszych oknach Windows
    w = ev.nproc(10)
    seen, V_ = None, {"done": None, "shown": None, "ok": None}
    status("Uruchamiam…")
    pool = Pool(w, _init)
    try:
        ev.odds(), RO.fields(), pool.map(abs, range(w))      # rozgrzewka, żeby pierwsza tura policzyła się od razu
        while True:
            try:
                force = pressed()
                _force[0] = False
                now = newest(a.kariera)
                if force or now != seen:
                    V_["ok"] = None
                    step(a, now, pool, w, V_, force)
                    seen = now
                elif V_["ok"]:
                    status(V_["ok"]())
            except Stale:
                continue                                    # od razu licz nowy stan
            except (json.JSONDecodeError, PermissionError, FileNotFoundError):
                seen = None                                 # plik jeszcze się zapisuje: następna próba za chwilę
            except Exception as e:
                seen = None
                status(f"Nie udało się policzyć tego zapisu ({type(e).__name__}: {e}), próbuję dalej… {END}")
            wait(max(.5, a.co))
    except KeyboardInterrupt:
        print("\nKoniec skanowania.")
    finally:
        pool.terminate()
        pool.join()


def event(a, now, pool, V_, car, d, u, force):
    """Gra czeka na wybór w evencie (`--event`): ranking wyborów."""
    n = load._ci(d)["turn"]
    e, opts = EV.rewards(car, u["story_id"], n)
    if not opts:
        return status(f"T{n}: event z wyborem, czekam, aż gra zapisze nagrody… {END}")
    sig = ("event", car.path.name, n, u["story_id"], json.dumps(load._ci(d), sort_keys=True), e is None)
    ok = lambda: f"T{n}: gra czeka na wybór w evencie, ranking aktualny. {END}"
    if sig == V_["done"] and not force:
        V_["ok"] = ok
        return
    status("Liczę wybory w evencie…")
    t0 = time.time()

    def pmap(f, jobs):
        J = pool.map_async(f, jobs, chunksize=1)
        while not J.ready():
            J.wait(.25)
            if pressed() or newest(a.kariera)[:3] != now[:3]:   # sam dopisek w dzienniku (tekst eventu) nie przerywa liczenia
                raise Stale
        return J.get()

    ev.odds.cache_clear()
    x = ev.event_ev(car, d, u, ev.goal_of(a), a.proby or 2000, pmap=pmap)
    if x is None:
        return status(f"T{n}: tego eventu nie da się policzyć. {END}")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        V.print_event(x)
    show(f"{car.name}   {ev.goal_text(ev.goal_of(a))}   policzone o {time.strftime('%H:%M:%S')} ({time.time() - t0:.0f} s)\n\n" + buf.getvalue())
    V_["done"], V_["shown"], V_["ok"] = sig, None, ok
    status(ok())


def step(a, now, pool, w, V_, force=False):
    """Obsługuje jedną zmianę na dysku. V_: done = podpis policzonego stanu, shown = tura na ekranie, ok = tekst stanu po policzeniu."""
    path, last = now[:2]
    if path is None or last is None or (path / "veteran.json").exists():
        return status(f"Czekam na rozpoczęcie kariery… {END}")
    car = load.Career(path)
    n, r, d = car.snaps[-1]
    ph, note = phase(d), ""
    u = EV.waiting(car) if a.event else None
    if u and not EV.pending(d):                             # wybór znany tylko z dziennika: nowy zapis tury = już kliknięty (event bez efektu)
        k = path.name, u["story_id"], n
        if V_.get("wait", (k,))[0] != k:
            V_["wait"] = k, last
        elif V_.setdefault("wait", (k, last))[1] != last:
            u = None
    if u:
        return event(a, now, pool, V_, car, d, u, force)
    if ph != "wybór":
        T = [t for t in car.turns.values() if t.dec is not None]
        if ph == "koniec":
            return status(f"Kariera zakończona. Czekam na następną… {END}")
        if not force or not T:
            return status((f"T{V_['shown']} zagrana, ranking powyżej jest już nieaktualny. " if V_["shown"] == n else "") + f"T{n}: trwa event, trening albo wyścig, czekam… {END}")
        n, d = T[-1].n, T[-1].dec
        r = next(q for m, q, x in car.snaps if x is d)
        note = f"\nUWAGA: gra nie zapisała jeszcze nowego stanu do wyboru (trwa event albo ruch już wykonany). To ostatni zapis z wyborem: T{n}."
    sig = signature(car, d, n)
    at = os.path.getmtime(path / "turns" / f"turn_{n:03d}_{r:03d}.json")
    V_["ok"] = lambda: f"T{n}: " + ("świeży zapis, event z początku tury może go jeszcze zmienić." if time.time() - at < FRESH else "ranking aktualny.") + f" {END}"
    if note:
        V_["ok"] = None
    if sig == V_["done"] and not force:
        return
    if RO.update([car]):
        RO.fields.cache_clear()
    EV.update([car])
    ev.odds.cache_clear()
    mode = "   " + ev.goal_text(ev.goal_of(a))
    show(f"{car.name}   T{n}{mode}")
    status("Skanuję ponownie i liczę…" if force else "Liczę…")
    t0, buf = time.time(), io.StringIO()
    V_["done"] = V_["shown"] = None
    par = Par(pool, w, lambda: pressed() or newest(a.kariera) != now)
    with contextlib.redirect_stdout(buf):
        V.advise(car, car.turns[n], a, par=par)
    show(f"{car.name}{mode}   stan gry z {time.strftime('%H:%M:%S', time.localtime(at))}, policzone o {time.strftime('%H:%M:%S')} ({time.time() - t0:.0f} s){note}\n" + buf.getvalue())
    V_["done"], V_["shown"] = sig, n
    status(V_["ok"]() if V_["ok"] else f"T{n}: czekam na nowy zapis gry… {END}")
