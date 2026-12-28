# Ocena (score)

Źródło tabeli: [daftuyda.moe](https://daftuyda.moe/guides/rating-system). `selftest` porównuje wynik z oceną z gry co do punktu.

- Ocena = staty (tabela w `tools/rating.py`) + unikat (poziom × 170 od 3★, × 120 dla 1–2★) + skille.
- Skill = `grade_value` × aptitude do stylu i dystansu (S/A 1,1; B/C 0,9; D–F 0,8; G 0,7). Złoty / ◎ zastępuje wartość niższej wersji.
- Koszt = baza × (1 − zniżka), hint 0–5 = 0/10/20/30/35/40%, Fast Learner +10 p.p. Złoty wymaga też kupna białego.
- Powyżej 1200 trening daje połowę punktów, ale każdy punkt jest wart więcej.
- Podmiana treningu jest liczona na prawdziwej krzywej oceny, a nie stałą wagą.
- Zakup skilli to dokładny plecak z ewolucjami (także warunek „kup co najmniej 2 skille long”).
- Pod ocenę wygrywa zwykle dużo tanich białych skilli z hintami; pod PvP nie.
