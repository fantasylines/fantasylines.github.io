"""Grader of the player numbers: what the books, exchanges and projections said about every player against what he did, and how that should be put together.

run(c) once every EVERY seconds. It reads what the robot keeps anyway (books.json, pre.json, gclose.json, sleeper.json) and, once a game is over, Sleeper's box scores.
  before a game   remembers the lines only one to three books have the day before, and every book's number the first time it sees the game within nine hours of the tip (~40 characters a line)
  at the tip      which books the others moved toward (book weights), how far the middle moved (how old a price may be), how much of Sleeper's own move the others made (follow), what few books are worth (few)
  after the game  share of the books against the projections (wm), spread of one game (phi_*), level (lvl_*), double-doubles (dd_*), the props page's line and spread (pp_*)
Champion against challenger: today's number and the learned one are both scored on every new game BEFORE it is learned from. A learned number is only handed out while its score is better. Old evidence fades.
Everything it knows is in g_props.json (sums, never single players of finished games)."""
import json, math, re, unicodedata

EVERY = 1200
ST = ('pts', 'reb', 'ast', 'tpm', 'stl', 'blk', 'to', 'dd')
MK = {'points': 'pts', 'rebounds': 'reb', 'assists': 'ast', 'threes': 'tpm', 'steals': 'stl', 'blocks': 'blk'}
REF = {'pts': 1, 'reb': 1.2, 'ast': 1.5, 'tpm': .5, 'stl': 3, 'blk': 3, 'to': -1, 'dd': 2}
BOOKS = {**{b: 1. for b in ('Novig', 'Kalshi', 'ProphetX', 'DraftKings', 'FanDuel', 'Caesars', 'BetMGM', 'Hard Rock', 'Fanatics', 'BetRivers', 'PartyCasino', 'theScore Bet', 'Polymarket US', 'Polymarket', 'bet365', 'Pinnacle')},
         'PrizePicks': .25, 'OG': .4, 'Underdog': .6, 'Betr': .6, 'Fliff': .7, 'Sleeper': .8}   # today's PICKEM in auto_nba.py
BL = list(BOOKS)
H = {'pts': 8., 'reb': 3., 'ast': 2., 'tpm': 1., 'stl': .6, 'blk': .5, 'pra': 15.}   # below this mean the fixed part of the spread runs out
PHI0 = {'pts': (1., .155, 0.), 'reb': (1., .06, 0.), 'ast': (1., .035, 0.), 'tpm': (1., .03, 0.), 'stl': (1., .08, 0.), 'blk': (1., .15, 0.), 'pra': (1., .10, 0.)}   # today's PHI: a*m + b*m*m
CUT = {'pts': (8, 22), 'reb': (3, 9), 'ast': (2, 7), 'tpm': (1, 3), 'stl': (.6, 1.4), 'blk': (.5, 1.6)}
MEDS = (.94, .955, .97, .985, 1., 1.015)
KEYS = {'wm': (.87, .6, 1.), 'keep': (.5, .2, .8), 'few': (.6, 0., 1.), 'follow': (.5, 0., 1.), 'age': (3., 2., 9.), 'dd_own': (0., 0., .9), 'dd_slope': (1., .8, 1.8), 'pp_med': (.985, .93, 1.02), 'pp_sd': (1., .85, 1.2)}
KEYS.update({'bk_' + b: (w, .1, 8.) for b, w in BOOKS.items()})
for _k, (_a, _b, _c) in PHI0.items():
    if _k != 'pra':
        KEYS.update({f'phi_{_k}_a': (_a, .2, 3.), f'phi_{_k}_b': (_b, 0., .3), f'phi_{_k}_c': (_c, 0., 30.)})
KEYS.update({'lvl_' + k: (0., -.15, .15) for k in CUT})
TODAY = {k: v[0] for k, v in KEYS.items()}
FAM = {'share': ('wm',), 'keep': ('keep',), 'few': ('few',), 'follow': ('follow',), 'age': ('age',), 'books': tuple('bk_' + b for b in BL), 'dd_own': ('dd_own',), 'dd_slope': ('dd_slope',), 'pp_med': ('pp_med',), 'pp_sd': ('pp_sd',),
       **{'phi_' + k: tuple(f'phi_{k}_{x}' for x in 'abc') for k in CUT}, **{'lvl_' + k: ('lvl_' + k,) for k in CUT}}
HALF = {'games': 9000., 'lines': 5000.}   # lines after which old evidence counts half: about two weeks of box scores, about one of line moves
SEED = None   # filled below from the backtest; None = start from nothing, at today's numbers


# ---------- the robot's own arithmetic, with the numbers as arguments ----------
def phi(T, k):
    return (T[f'phi_{k}_a'], T[f'phi_{k}_b'], T[f'phi_{k}_c']) if k in CUT else PHI0[k]


def var(m, k, P):
    return max(.02, P[0] * m + P[1] * m * m + P[2] * min(1., m / H[k]))


def _nb(m, v, n):
    """Chances of 0..n for a count with that mean and spread."""
    if v > m * 1.001:
        r = m * m / (v - m); p = r / (r + m); q, f = p ** r, lambda j: (r + j) / (j + 1) * (1 - p)
    else:
        q, f = math.exp(-m), lambda j: m / (j + 1)
    o = []
    for j in range(n + 1):
        o.append(q); q *= f(j)
    return o


cdf = lambda x: .5 * math.erfc(-x / math.sqrt(2))


def over(m, line, k, P):
    v = var(m, k, P)
    if k in ('pts', 'pra') and m > 7:
        return 1 - cdf((math.floor(line) + .5 - m) / math.sqrt(v))
    return max(1e-9, 1 - sum(_nb(m, v, int(math.floor(line)))))


def mean(line, p, k, P):
    lo, hi = .01, line * 3 + 6
    for _ in range(26):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if over(m, line, k, P) < p else (lo, m)
    return (lo + hi) / 2


def lik(a, m, k, P):
    """How likely his real number was, as a log."""
    v = var(m, k, P)
    if k == 'pts' and m > 7:
        s = math.sqrt(v); return math.log(max(1e-6, cdf((a + .5 - m) / s) - cdf((a - .5 - m) / s)))
    return math.log(max(1e-6, _nb(m, v, int(a))[-1]))


def mid(d, T):
    """agree(): the weighted middle with the odd one out pulled in, and the weights added up."""
    v = [(m, T.get('bk_' + b, 1.)) for b, m in d.items()]; t = sum(w for _, w in v); c = sum(m * w for m, w in v) / t
    if len(v) > 3:
        lim = max(.12, .09 * c); c = sum(max(c - lim, min(c + lim, m)) * w for m, w in v) / t
    return c, t


def blend(m, t, z, T):
    w = T['wm'] * min(1., t / 3.5) ** T['few']; return w * m + (1 - w) * z


def ten(m, k, P):
    return 0. if m <= .02 else max(0., 1 - sum(_nb(m, max(m * 1.002, var(m, k, P)), 9)))


def dd3(z, T):
    """The chance of a double-double from his final points, rebounds and assists."""
    a, b, c = (ten(z[j], k, phi(T, k)) for j, k in enumerate(('pts', 'reb', 'ast'))); return min(.99, a * b + a * c + b * c - 2 * a * b * c)


def tilt(p, b):
    """A fair chance with the long shots' extra margin taken out: b times as far from even, in log odds."""
    p = min(.995, max(.005, p)); return 1 / (1 + ((1 - p) / p) ** b)


def solve(M, y):
    n = len(y); M = [list(r) + [v] for r, v in zip(M, y)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i])); M[i], M[p] = M[p], M[i]
        if abs(M[i][i]) < 1e-12:
            continue
        for r in range(n):
            if r != i and M[r][i]:
                f = M[r][i] / M[i][i]; M[r] = [a - f * b for a, b in zip(M[r], M[i])]
    return [M[i][n] / M[i][i] if abs(M[i][i]) > 1e-12 else 0. for i in range(n)]


clip = lambda x, a, b: max(a, min(b, x))
nk = lambda s: ' '.join(w for w in re.sub(r'[^a-z ]', '', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('-', ' ')).split() if w not in ('jr', 'sr', 'ii', 'iii', 'iv'))
im = lambda o: 100 / (o + 100) if o > 0 else -o / (100 - o)


# ---------- memory ----------
def blank():
    n = len(BL)
    return {'v': 1, 'n': 0, 'N': {}, 'E': {}, 'O': {}, 'R': {}, 'D': [], 'sc': {f: [0., 0., 0., 0.] for f in FAM}, 'use': [],
            'sh': [0., 0.], 'kp': [0., 0.], 'fl': [0., 0.], 'fw': [[0., 0.] for _ in range(7)], 'dr': [0., 0., 0., 0.], 'bA': [[0.] * n for _ in range(n)], 'by': [0.] * n, 'bn': [0.] * n, 'bt': 0.,
            'ph': {k: [0.] * 5 for k in CUT}, 'lv': {k: [0., 0.] for k in CUT}, 'do': [0., 0.], 'ds': [0., 0.], 'pm': [0.] * len(MEDS), 'pn': 0., 'ps': [0., 0.]}


def fade(G, kind, n):
    f = .5 ** (n / HALF[kind])
    if kind == 'games':
        G['sh'] = [x * f for x in G['sh']]; G['do'] = [x * f for x in G['do']]; G['ds'] = [x * f for x in G['ds']]; G['ps'] = [x * f for x in G['ps']]; G['pm'] = [x * f for x in G['pm']]; G['pn'] *= f
        for q in ('ph', 'lv'):
            G[q] = {k: [x * f for x in v] for k, v in G[q].items()}
    else:
        G['fl'] = [x * f for x in G['fl']]; G['kp'] = [x * f for x in G['kp']]; G['fw'] = [[x * f for x in v] for v in G['fw']]; G['dr'] = [x * f for x in G['dr']]; G['by'] = [x * f for x in G['by']]; G['bn'] = [x * f for x in G['bn']]; G['bt'] *= f; G['bA'] = [[x * f for x in r] for r in G['bA']]
    own = ('few', 'follow', 'age', 'books', 'keep')
    for k, v in G['sc'].items():
        if (k in own) == (kind == 'lines'):
            G['sc'][k] = [x * f for x in v]


SURE = 40
FEW = (0., .1, .2, .3, .4, .5, .6)
_D = {}   # what one player adds to each duel: his numbers of one night hang together, so they count as one when it comes to luck


def duel(G, f, a, b):
    """Today's miss a against the learned one's b."""
    x = G['sc'][f]; x[0] += a; x[1] += b; x[2] += 1; _D[f] = _D.get(f, 0.) + a - b


def settle(G):
    for f, d in _D.items():
        G['sc'][f][3] += d * d
    _D.clear()


def learned(G):
    """The challenger: every number as the evidence so far has it, held back by a prior on today's value."""
    T = dict(TODAY)
    T['wm'] = (.87 * 60 + G['sh'][1]) / (60 + G['sh'][0])
    T['keep'] = (.5 * 6 + G['kp'][1]) / (6 + G['kp'][0])
    T['follow'] = (.5 * .3 + G['fl'][1]) / (.3 + G['fl'][0])
    if G['fw'][0][1] >= 5:   # few books: the exponent whose blend came closest to the later full board, lightly held at today's
        s = [x[0] + .1 * (e - .6) ** 2 for e, x in zip(FEW, G['fw'])]; T['few'] = FEW[s.index(min(s))]
    if G['dr'][1] > 100:     # a price may get so old that its drift is a quarter of what the projection is off
        T['age'] = .25 * (G['dr'][2] + .04 * 50) / (G['dr'][3] + 50) / ((G['dr'][0] + .0009 * 200) / (G['dr'][1] + 200))
    n = len(BL); th = solve([[G['bA'][i][j] + (1. if i == j else 0.) for j in range(n)] for i in range(n)], G['by']); on = [G['bn'][i] / G['bt'] if G['bt'] else 0. for i in range(n)]
    W = sum(o * BOOKS[b] for o, b in zip(on, BL))
    if W > 3:
        rest = 1 - sum(t * o for t, o in zip(th, on))
        for b, t, o in zip(BL, th, on):
            if o > .02:
                T['bk_' + b] = BOOKS[b] * rest + t * W
    for k, (s1, sm, smm, y, ym) in G['ph'].items():   # squared miss = c*min(1, m/h) + a*m, weighted least squares; SURE made-up games on today's curve
        for m in CUT[k]:
            v = var(m, k, PHI0[k]); w = SURE / 2 / (2 * v * v); u = min(1., m / H[k]); s1 += w * u * u; sm += w * u * m; smm += w * m * m; y += w * u * v; ym += w * m * v
        c, a = solve([[s1, sm], [sm, smm]], [y, ym])
        if c < 0:
            c, a = 0., ym / smm
        elif a < .2:
            a = .2; c = max(0., (y - a * sm) / s1)
        T[f'phi_{k}_a'], T[f'phi_{k}_b'], T[f'phi_{k}_c'] = a, 0., c
    for k, (n_, e) in G['lv'].items():
        T['lvl_' + k] = e / (n_ + 600)
    T['dd_own'] = G['do'][1] / (G['do'][0] + 1.)
    T['dd_slope'] = 1 + G['ds'][1] / (G['ds'][0] + 12)
    if G['pn'] > 300:        # the line half of his games end above: lowest absolute miss, with a prior on today's
        s = [x + .5 * 300 * 100 * (f - .985) ** 2 for f, x in zip(MEDS, G['pm'])]; j = clip(s.index(min(s)), 1, len(MEDS) - 2); a, b, c = s[j - 1:j + 2]; T['pp_med'] = MEDS[j] + (.015 * .5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c > 1e-9 else 0)
    T['pp_sd'] = math.sqrt((G['ps'][0] + 300) / (G['ps'][1] + 300))
    return {k: clip(v, KEYS[k][1], KEYS[k][2]) for k, v in T.items()}


# ---------- before the tip ----------
def board(B, S, want, P):
    """{game: [read at, {player: {number: {book: mean}}}]} for the games in `want`, from the robot's books.json."""
    ix, by, O = {}, {(g['d'], t): i for i, g in S['G'].items() for t in (g['h'],)}, {}
    for i, p in S.get('P', {}).items():
        ix.setdefault(p[0], []).append(i)
    for date, D in B.items():
        ev = {e[0]: e for e in D.get('events', [])}
        for m, rows in D.get('mk', {}).items():
            k = MK.get(m.split('/')[-1])
            for r in rows if k else ():
                e = ev.get(r[2]); g = e and (by.get((date, e[1])) or by.get((date, e[2])))
                if not g or g not in want or len(r) < 5 or r[4] > S['G'][g]['t'] - 60:
                    continue
                c = [i for i in ix.get(nk(r[0]), []) if S['P'][i][1] in (e[1], e[2])]
                if len(c) != 1:
                    continue
                d = {}
                for b, x in r[3].items():
                    n = D['books'].get(b, b)
                    if n not in BOOKS or not x[2] or x[3] != x[0]:
                        continue
                    y, z = im(x[1]), im(x[2])
                    if .97 < y + z < 1.25:
                        d[n] = mean(x[0], y / (y + z), k, P[k])
                if d:
                    o = O.setdefault(g, [r[4], {}]); o[0] = min(o[0], r[4]); o[1].setdefault(c[0], {})[k] = d
    return O


def pack(d, k):
    """One character per book: how far from the middle, in fiftieths of the spread."""
    c = sum(d.values()) / len(d); s = math.sqrt(var(c, k, PHI0[k])); return [round(c, 3), ''.join(chr(79 + clip(round((d[b] - c) / s * 50), -44, 44)) if b in d else ' ' for b in BL)]


def unpack(x, k):
    c, t = x; s = math.sqrt(var(c, k, PHI0[k])); return {b: c + (ord(q) - 79) / 50 * s for b, q in zip(BL, t) if q != ' '}


def lead(G, first, last, z0, hours, T, U):
    """At the tip: first = every book's number hours ago, last = every book's closing number, z0 = the projection."""
    for k, x0 in first.items():
        if k not in last or k not in CUT:
            continue
        d0, d1 = unpack(x0, k), {b: v for b, v in last[k][4].items() if b in BOOKS}; d1 = {b: (v[0] if isinstance(v, list) else v) for b, v in d1.items()}
        both = [b for b in d0 if b in d1]
        if len(d1) < 5 or not both:
            continue
        c1 = mid(d1, TODAY)[0]; s = math.sqrt(var(c1, k, phi(U, k))); z = z0(k, last[k]); c0, t0 = mid(d0, TODAY); G['bt'] += 1; q = lambda x: min(.36, (x / s) ** 2)
        G['dr'][0] += q(c1 - c0); G['dr'][1] += hours; G['dr'][2] += q(z - c1); G['dr'][3] += 1
        if hours > 3:
            duel(G, 'age', q(z - c1), q((c0 if hours <= T['age'] else z) - c1))
        if len(both) < 4:
            continue
        a0, a1 = {b: d0[b] for b in both}, {b: d1[b] for b in both}; m0, m1 = mid(a0, TODAY)[0], mid(a1, TODAY)[0]; y = clip((m1 - m0) / s, -.6, .6); duel(G, 'books', q(m0 - m1), q(mid(a0, T)[0] - m1))
        v = [(BL.index(b), clip((a0[b] - m0) / s, -.6, .6)) for b in both]
        for i, p in v:
            G['bn'][i] += 1; G['by'][i] += p * y
            for j, r in v:
                G['bA'][i][j] += p * r
        if 'Sleeper' in both and len(both) > 4:
            o0, o1 = ({b: w for b, w in a.items() if b != 'Sleeper'} for a in (a0, a1)); p, y = clip((a1['Sleeper'] - a0['Sleeper']) / s, -.6, .6), clip((mid(o1, TODAY)[0] - mid(o0, TODAY)[0]) / s, -.6, .6)
            G['fl'][0] += p * p; G['fl'][1] += p * y; duel(G, 'follow', (y - .5 * p) ** 2, (y - T['follow'] * p) ** 2)
    settle(G)


def again(G, i, r, day, z0, T, U):
    """At the tip: how much of what the books knew better than the projection in his last game do they still know better in this one? (KEEP)"""
    o = G['R'].get(i); x = [None] * len(CUT)
    for j, k in enumerate(CUT):
        if k in r and z0(k, r[k]) > .15:
            z = z0(k, r[k]); f = z / math.sqrt(var(r[k][1], k, phi(U, k))); x[j] = round(100 * clip(r[k][0] / z - 1, -.4, .6)); y = clip(r[k][1] / z - 1, -.8, 1.2)
            if o and 0 < day - o[0] < 8.5 and o[1][j] is not None:
                p = o[1][j] / 100; w = f * f; G['kp'][0] += w * p * p; G['kp'][1] += w * p * y; duel(G, 'keep', w * (y - .5 * p) ** 2, w * (y - T['keep'] * p) ** 2)
    settle(G)
    if any(v is not None for v in x):
        G['R'][i] = [round(day, 1), x]


def few(G, first, last, T, U):
    """At the tip: first = {number: [books' middle, their weight, projection]} from the day before, when one to three books had the line; how near was the blend to the full board at the tip?"""
    for k, (m, t, z) in first.items():
        if k in last and k in CUT and len(last[k][4]) >= 5:
            c1 = last[k][1]; s = math.sqrt(var(c1, k, phi(U, k))); q = lambda e: min(.36, ((blend(m, t, z, {'wm': .87, 'few': e}) - c1) / s) ** 2)
            for j, e in enumerate(FEW):
                G['fw'][j][0] += q(e); G['fw'][j][1] += 1
            duel(G, 'few', q(.6), q(T['few']))
    settle(G)


# ---------- after the game ----------
def after(G, rows, said, box, T, U):
    """rows = {player: {number: [final, books' middle, projection, weight of the books]}}, said = {player: his eight final numbers}, box = {player: box score}. T = challenger, U = in use when it was said."""
    n = 0
    for i, r in rows.items():
        s = box.get(i)
        if not s or not s.get('sp'):
            continue
        for k, (q, m, z, t) in r.items():
            if k == 'dd':
                h = _dd(s); p = tilt(m, 1 / U['dd_slope']); l = math.log(clip(p, .005, .995) / (1 - clip(p, .005, .995))); duel(G, 'dd_slope', (h - p) ** 2, (h - tilt(p, T['dd_slope'])) ** 2)
                w = p * (1 - p); G['ds'][0] += w * l * l; G['ds'][1] += l * (h - p); continue
            if k not in CUT:
                continue
            a = s.get(k) or 0; P1, P0 = phi(T, k), PHI0[k]; v = max(.25, var(m, k, P1)); d = math.sqrt(v); n += 1
            if t >= 3.5:
                x, y = clip((m - z) / d, -1.5, 1.5), (a - z) / d; G['sh'][0] += x * x; G['sh'][1] += x * y; duel(G, 'share', (y - .87 * x) ** 2, (y - T['wm'] * x) ** 2)
            duel(G, 'phi_' + k, -lik(a, max(.05, q), k, P0), -lik(a, max(.05, q), k, P1))
            v = max(.25, var(q, k, P1)); w, u, y = 1 / (2 * v * v), min(1., q / H[k]), min((a - q) ** 2, 14 * v); G['ph'][k] = [x + g for x, g in zip(G['ph'][k], (w * u * u, w * u * q, w * q * q, w * u * y, w * q * y))]
            y = clip((a - q) / math.sqrt(v) + U['lvl_' + k], -4, 4); G['lv'][k][0] += 1; G['lv'][k][1] += y; duel(G, 'lvl_' + k, y * y, (y - T['lvl_' + k]) ** 2)
        settle(G)
    for i, z in said.items():
        s = box.get(i)
        if not s or not s.get('sp') or len(z) < 8 or z[0] < 3:
            continue
        h = _dd(s); own = dd3(z, T); lu = U['dd_own']; b = clip((z[7] - lu * dd3(z, U)) / (1 - lu), 0., .99); x = own - b; G['do'][0] += x * x; G['do'][1] += x * (h - b); duel(G, 'dd_own', (h - b) ** 2, (h - b - T['dd_own'] * x) ** 2)
        m = sum(REF[k] * v for k, v in zip(ST, z)); a = sum(c * ((s.get(k) or 0) if k != 'dd' else h) for k, c in REF.items())
        if m > 5:
            v = 30 + 3.1 * m; duel(G, 'pp_med', abs(a - .985 * m), abs(a - T['pp_med'] * m)); G['pm'] = [x + abs(a - f * m) for x, f in zip(G['pm'], MEDS)]; G['pn'] += 1
            r = min(14., (a - m) ** 2 / v); G['ps'][0] += r; G['ps'][1] += 1; f = T['pp_sd'] ** 2; duel(G, 'pp_sd', .5 * r, .5 * (r / f + math.log(f)))
        settle(G)
    return n


_dd = lambda s: 1. if s.get('dd') or sum((s.get(k) or 0) >= 10 for k in ('pts', 'reb', 'ast', 'stl', 'blk')) >= 2 else 0.


# ---------- one call ----------
def values(G):
    """What to use now: learned where it has beaten today's on games it had not seen, today's everywhere else."""
    T, out, on = learned(G), {}, []
    for f, ks in FAM.items():
        a, b, n, d = G['sc'][f]; use = n >= (15 if f == 'few' else 200) and a - b > (.5 if f in G['use'] else 1.5) * math.sqrt(d)   # to come in it has to win by one and a half times what luck does, to stay by half of that much luck
        if use:
            on.append(f)
        for k in ks:
            out[k] = round(T[k] if use else TODAY[k], 4)
    G['use'] = on; return out


def run(c):
    G = c.load('g_props.json', {})
    if not G or G.get('v') != 1:
        G = SEED() if callable(SEED) else blank()
    S, now = c.S or {}, c.now; games = S.get('G', {}); U = {**TODAY, **{k: v for k, v in (c.tune or {}).items() if k in KEYS}}; msg = []; T = learned(G)
    pre, cal = c.load('pre.json', {}), c.load('cal.json', {})
    z0 = lambda k, r: r[5] if len(r) > 5 else (r[2] or 0) * cal.get('o', .975) * (cal.get('k') or {}).get(k, 1)
    # 1. a game nobody here has seen yet, one and a half to nine hours before the tip
    want = {g for g, x in games.items() if x['s'] == 0 and g not in G['N'] and 5400 < x['t'] - now < 32400}
    if want:
        try:
            for g, (at, r) in board(c.load('books.json', {}), S, want, {k: phi(U, k) for k in CUT}).items():
                if 5000 < games[g]['t'] - at < 34000:
                    G['N'][g] = [at, {i: {k: pack(d, k) for k, d in v.items()} for i, v in r.items()}]
        except Exception as e:
            msg.append('books: ' + type(e).__name__)
    # 2. it has begun: the last word before the tip is in pre.json until the robot has marked the game
    by = {}
    for key, r in pre.items():
        i, g = key.split('|'); by.setdefault(g, {})[i] = r
    for g, r in by.items():   # tomorrow's lines, while only one to three books have them
        x = games.get(g)
        if x and x['s'] == 0 and x['t'] - now > 32400:
            e = G['E'].setdefault(g, {})
            for i, v in r.items():
                for k, w in v.items():
                    if k in CUT and k not in e.get(i, {}):
                        t = mid({b: (y[0] if isinstance(y, list) else y) for b, y in w[4].items()}, TODAY)[1]
                        if t < 3.5:
                            e.setdefault(i, {})[k] = [w[1], round(t, 2), round(z0(k, w), 2)]
    moved = 0
    for g, x in games.items():
        if x['s'] and g not in G['O'] and g not in G['D'] and g in by:
            try:
                f, e = G['N'].pop(g, None), G['E'].pop(g, None)
                for i, r in (e or {}).items():
                    if i in by[g]:
                        few(G, r, by[g][i], T, U)
                if f:
                    m = sum(k in by[g][i] for i, r in f[1].items() if i in by[g] for k in r); fade(G, 'lines', m); moved += m
                    for i, r in f[1].items():
                        if i in by[g]:
                            lead(G, r, by[g][i], z0, (x['t'] - f[0]) / 3600, T, U)
                if not f:
                    fade(G, 'lines', sum(len(r) for r in by[g].values()))
                o = {}
                for i, r in by[g].items():
                    again(G, i, r, x['t'] / 86400, z0, T, U)
                    for k, v in r.items():
                        d = {b: (w[0] if isinstance(w, list) else w) for b, w in v[4].items()}; o.setdefault(i, {})[k] = [v[0], v[1], round(z0(k, v), 3), round(mid(d, U)[1], 2)]
                G['O'][g] = [x['t'], S.get('wk', 0), o]
            except Exception as e:
                msg.append('tip: ' + type(e).__name__)
    # 3. it is over: the box scores
    todo = [g for g, o in G['O'].items() if (games.get(g) or {}).get('s') == 2 or g not in games and now - o[0] > 5 * 3600]; n = 0
    if todo:
        said, box = c.load('gclose.json', {}), {}
        for w in {G['O'][g][1] for g in todo}:
            try:
                for x in c.get(f"https://api.sleeper.app/stats/nba/{S['y']}/{w}?season_type=regular", 40):
                    if x.get('game_id') in todo:
                        box.setdefault(x['game_id'], {})[x['player_id']] = x.get('stats') or {}
            except Exception as e:
                msg.append('box scores: ' + type(e).__name__)
        for g in todo:
            t, w, o = G['O'][g]
            if g in box and sum(bool(s.get('sp')) for s in box[g].values()) >= 14:
                try:
                    fade(G, 'games', sum(len(r) for r in o.values())); n += after(G, o, {k.split('|')[0]: z for k, z in said.items() if k.endswith('|' + g)}, box[g], T, U)
                except Exception as e:
                    msg.append('after: ' + type(e).__name__)
                del G['O'][g]; G['D'] = (G['D'] + [g])[-80:]
            elif now - t > 40 * 3600:
                del G['O'][g]
    G['N'] = {g: v for g, v in G['N'].items() if g in games and now - games[g]['t'] < 6 * 3600}   # postponed, or nobody had his number at the tip
    G['R'] = {i: v for i, v in G['R'].items() if now / 86400 - v[0] < 9}
    G['E'] = {g: v for g, v in G['E'].items() if g in games and not games[g]['s']}
    G['n'] += n; out = values(G)
    r6 = lambda x: float(f'{x:.6g}') if isinstance(x, float) else [r6(y) for y in x] if isinstance(x, list) else {k: r6(y) for k, y in x.items()} if isinstance(x, dict) else x
    for q in ('E', 'N'):   # stays small on the biggest nights: the latest games are not watched then
        while G[q] and len(json.dumps(r6(G), separators=(',', ':'))) > 145000:
            G[q].pop(max(G[q], key=lambda g: games.get(g, {}).get('t', 0)))
    c.save('g_props.json', r6(G)); gain = lambda f: f"{f} {100 * (G['sc'][f][1] / G['sc'][f][0] - 1):+.1f}%" if G['sc'][f][0] else f
    return out, f"props: {n} new lines ({G['n']} in all), {moved} line moves, {len(G['N'])} games watched; better than today's and in use: {', '.join(map(gain, G['use'])) or 'none'}" + (' | ' + '; '.join(msg) if msg else '')
