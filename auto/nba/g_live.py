"""Grader "live": what the app says about a player DURING his game, marked against what he really ended with, every night by itself.

The rule (same as togo() in nba.js): the minutes still to come = his planned minutes spread over the game the way starters and bench men really play it, moved by the minutes he has had so far,
cut (starters) or raised (bench) when the game is decided, plus a little for whoever is on the floor right now. Points to come = those minutes x his pregame rate. Spread: va x points to come + vb x minutes left.
Live prop prices (Kalshi, nba.json "lv") and the live team totals ("f") are noted every ten minutes during games and marked the same way, so their weights find their own place.

Standard library only. Memory: g_live.json. Sources: ESPN's public summary (one call per finished game), Sleeper's projections (one call per night), the robot's own files.
"""
import datetime as dt, math, re, unicodedata

#        start, lowest, highest     (start = the values fitted on 281 + 93 games of November and December 2026)
KEYS = {'lv_w': (1., 0., 1.),        # 1 = the rule above, 0 = the plain share of the time left (the app before 12/30). Goes to 0 by itself if the plain share was better lately
        'lv_th': (13.4, 8., 20.),    # a lead of this many points decides a game at the very end (plus .77 for every minute left)
        'lv_s0': (.12, 0., .5),    # share of the time starters still play once it is decided
        'lv_b0': (.56, .30, .8),    # the same for bench men
        'lv_tau': (1.85, .4, 4.),    # minutes that being on the floor right now is worth
        'lv_kap': (1., .4, 5.),     # weight of the planned minutes next to the minutes so far, in games
        'lv_on': (1., 0., 1.),       # 1 = believe Sleeper's list of the ten on the floor (it was right for 185 of 186 teams at the end of their game; during games it is checked every night from now on)
        'lv_hot': (.15, 0., .6),     # weight of what he has done so far, 0 = none
        'lv_va': (3.55, 2.3, 5.5),    # spread: squared points per point still to come
        'lv_vb': (.3, .05, .9),     # spread: squared points per minute left
        'lv_k': (.35, 0., 1.),       # how much live prop prices count next to the rule (.27 to .34, give or take .18, on 15 games with Kalshi's minute history; the app had .4 next to the plain share)
        'lv_f': (.6, 0., 1.2)}       # how much of a team's live pace (books' live total against the closing one) a player gets
EVERY = 600
TH = ('lv_th', 'lv_s0', 'lv_b0', 'lv_tau', 'lv_kap')
STEP = (.3, .02, .02, .08, .08)
RO = [[int(v) / 100 for v in s.split()] for s in (
    '158 158 157 151 136 111 85 62 48 44 49 56 75 78 83 88 91 93 97 103 112 117 118 117 153 152 149 142 128 106 83 65 56 53 57 63 82 85 90 95 99 104 111 119 124 125 123 122',
    '0 0 3 13 40 84 131 170 193 197 187 175 138 132 123 115 113 111 107 97 82 73 71 72 10 12 17 28 53 92 133 164 181 186 179 168 130 125 117 108 101 94 83 70 60 59 62 63')]
AT = (6, 12, 18, 24, 30, 36, 40, 42, 44, 46)                      # the minutes at which every game is looked at
SM = {6: 30, 12: 25, 18: 21.5, 24: 15.7, 30: 12.8, 36: 9.5, 40: 5.3, 42: 3.2, 44: 1.3, 46: .4}   # squared error of the minutes there
K_ = ('pts', 'reb', 'ast', 'tpm', 'stl', 'blk', 'to')
WT = dict(zip(K_, (1, 1.2, 1.5, .5, 3, 3, -1)))
ESPN = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
SL = 'https://api.sleeper.app/'
AB = {'GS': 'GSW', 'NO': 'NOP', 'NY': 'NYK', 'SA': 'SAS', 'UTAH': 'UTA', 'WSH': 'WAS', 'PHO': 'PHX', 'BRK': 'BKN', 'CHO': 'CHA'}
FADE, FADES = .9985, .99      # per graded game: the evidence for the numbers (half after 460 games), the running scores (half after 70)


def nk(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('-', ' ')
    return ' '.join(w for w in re.sub(r'[^a-z ]', '', s).split() if w not in ('jr', 'sr', 'ii', 'iii', 'iv'))


Phi = lambda z: .5 * math.erfc(-z / 1.4142135623730951)


# ---------- the rule ----------
def togo(v, M0, st, mp, t, mg, pf=0, on=None, q=0):
    """Minutes still to come. v = {key: value}; t = minutes played of the 48; on = on the floor now (None: not known); q = quarter (more than 4: overtime, then t = 48 - minutes left)."""
    if pf >= 6:
        return 0.
    R, w, T = 48 - t, M0 / 48, v['lv_tau']
    if R <= 0:
        return 0.
    far = lambda p: 0. if on is None else (on - p) * T * (1 - math.exp(-R / T))
    if q > 4:
        p = min(.95, w * 1.12) if st else w * .46
        return max(0., p * R + far(p))
    r, K, A, e = RO[0 if st else 1], v['lv_kap'], v['lv_th'], v['lv_s0' if st else 'lv_b0']
    so = w * sum(r[j] * min(1., t - j) for j in range(48) if j < t)
    k = (K * M0 + mp) / (K * M0 + so) if mp > 0 else math.exp(-so * so / 49)
    f = now = 0.
    j0 = max(0, math.ceil(t - 1e-6) - 1)
    for j in range(j0, 48):
        l = max(0., j + .5 - t)
        P = Phi((abs(mg) * math.exp(-l / 48) - A - .77 * (47.5 - j)) / math.sqrt(4 * l + 25))
        x = min(.985, w * r[j] * k) * (1 - P) + P * e
        if j == j0:
            now = x
        f += x * max(0., min(1., j + 1 - t))
    return max(0., f + far(now))


def rest(v, r):
    """(points to come, their spread squared) for one moment r, by the rule."""
    q = v['lv_w'] * togo(v, r['M0'], r['st'], r['mp'], r['t'], r['mg'], r['pf'], r['on']) / r['M0'] + (1 - v['lv_w']) * (48 - r['t']) / 48
    m = q * r['m'] * (1 + v['lv_hot'] * r['x'] / max(4., r['m'])) / (1 + v['lv_hot'] * r['mp'] / r['M0'])
    return m, max(.6, v['lv_va'] * m + v['lv_vb'] * (48 - r['t']))


def plain(r):
    L = (48 - r['t']) / 48
    return L * r['m'], max(.6, (30 + 3.1 * r['m']) * L)


LS = lambda e, v: .5 * math.log(v) + e * e / (2 * v)


# ---------- a finished game, play by play ----------
def fp(s):
    n = sum(s.get(k, 0) >= 10 for k in ('pts', 'reb', 'ast', 'stl', 'blk'))
    return sum(WT[k] * s.get(k, 0) for k in K_) + (2 if n > 1 else 0) + (3 if n > 2 else 0)


def _clock(p):
    c = str((p.get('clock') or {}).get('displayValue') or '0').split(':')
    s = float(c[0]) * 60 + float(c[1]) if len(c) > 1 else float(c[0])
    q = (p.get('period') or {}).get('number') or 1
    return (q * 720 - s) if q <= 4 else 2880 + (q - 4) * 300 - s


def _unix(s):
    try:
        return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
    except Exception:
        return None


def read(j):
    """ESPN's summary -> {athlete: {n: name, t: team, st: starter, ev: [(second, stat, +n)], on: [(from, to)], f: final box}}, [(second, away, home)], [(unix, second)]"""
    comp = j['header']['competitions'][0]
    side = {c['team']['id']: (c['homeAway'], AB.get(c['team']['abbreviation'], c['team']['abbreviation'])) for c in comp['competitors']}
    P = {}
    for T in j['boxscore']['players']:
        s = T['statistics'][0]
        for a in s['athletes']:
            if not a.get('stats'):
                continue
            b = dict(zip(s['names'], a['stats'])); n = lambda k: int(str(b.get(k) or '0').split('-')[0] or 0)
            P[a['athlete']['id']] = {'n': nk(a['athlete'].get('displayName') or ''), 't': side[T['team']['id']][1], 'h': side[T['team']['id']][0] == 'home', 'st': 1 if a.get('starter') else 0, 'ev': [], 'fl': [],
                                     'f': {'pts': n('PTS'), 'reb': n('REB'), 'ast': n('AST'), 'stl': n('STL'), 'blk': n('BLK'), 'to': n('TO'), 'tpm': n('3PT')}}
    sc, wc, end = [(0, 0, 0)], [], 2880

    def add(i, t, k, n=1):
        if i in P:
            P[i]['ev'].append((t, k, n))

    def who(A, txt, verb, other):   # the one who blocked or stole it, by his name
        m = re.search(r'\(?([^()]+?) ' + verb, txt); w = nk(m[1]) if m else ''
        return next((i for i in A if i in P and P[i]['n'] == w), A[other] if len(A) > other else None)
    for p in j.get('plays') or []:
        t, x, txt = _clock(p), (p.get('type') or {}).get('text') or '', p.get('text') or ''
        A = [q['athlete']['id'] for q in p.get('participants') or [] if q.get('athlete')]
        end = max(end, 2880 + 300 * max(0, ((p.get('period') or {}).get('number') or 1) - 4))
        u = p.get('wallclock') and _unix(p['wallclock'])
        if u:
            wc.append((u, t))
        if p.get('scoringPlay'):
            sc.append((t, p.get('awayScore') or 0, p.get('homeScore') or 0))
        if x == 'Substitution':
            for i, o in zip(A[:2], (1, 0)):
                if i in P:
                    P[i]['fl'].append((t, o))
            continue
        if not A:
            continue
        if x.startswith('Free Throw'):
            if p.get('scoringPlay'):
                add(A[0], t, 'pts')
        elif p.get('shootingPlay'):
            if p.get('scoringPlay'):
                v = p.get('scoreValue') or 2; add(A[0], t, 'pts', v)
                if v == 3:
                    add(A[0], t, 'tpm')
                if len(A) > 1 and 'assists' in txt:
                    add(A[1], t, 'ast')
            elif len(A) > 1 and 'blocks' in txt:
                add(who(A, txt, 'blocks', 0), t, 'blk')
        elif 'Rebound' in x:
            add(A[0], t, 'reb')
        else:
            if 'Turnover' in x or x == 'Traveling' or 'turnover' in txt:
                add(A[0], t, 'to')
                if len(A) > 1 and 'steals' in txt:
                    add(who(A, txt, 'steals', 1), t, 'stl')
            if 'foul' in x.lower() and 'turnover' not in x.lower() and 'technical' not in x.lower():
                add(A[0], t, 'pf')
    for a in P.values():
        cur, on = (0 if a['st'] else None), []
        for t, o in sorted(a.pop('fl'), key=lambda z: z[0]):
            if o and cur is None:
                cur = t
            elif not o and cur is not None:
                on.append((cur, t)); cur = None
        a['on'] = on + ([(cur, end)] if cur is not None else [])
    return P, sc, sorted(wc)


def look(a, sc, s, pre):
    """One player at one second of the game: what he had, and what was still to come. pre = [pts, reb, ast, tpm, stl, blk, to, dd, minutes]"""
    c, pf = {}, 0
    for t, k, n in a['ev']:
        if t <= s:
            if k == 'pf':
                pf += n
            else:
                c[k] = c.get(k, 0) + n
    mp = sum(max(0, min(y, s) - x) for x, y in a['on']) / 60
    g = next((z for z in reversed(sc) if z[0] <= s), (0, 0, 0)); g = (g[2] - g[1]) * (1 if a['h'] else -1)
    m = sum(WT[k] * v for k, v in zip(K_, pre)) + 2 * (pre[7] or 0)
    return {'t': s / 60, 'M0': pre[8], 'm': m, 'st': a['st'], 'mp': mp, 'on': 1 if any(x < s <= y for x, y in a['on']) else 0, 'pf': pf, 'mg': g, 'x': fp(c), 'c': c,
            'rem': max(0., sum(min(y, 2880) - min(x, 2880) for x, y in a['on']) / 60 - mp), 'y': fp(a['f']) - fp(c)}


# ---------- learning ----------
def solve(A, b):
    n = len(b); M = [list(A[i]) + [b[i]] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i])); M[i], M[p] = M[p], M[i]
        if abs(M[i][i]) < 1e-9:
            return [0.] * n
        for r in range(n):
            if r != i:
                f = M[r][i] / M[i][i]
                M[r] = [x - f * y for x, y in zip(M[r], M[i])]
    return [M[i][n] / M[i][i] for i in range(n)]


lim = lambda k, x: max(KEYS[k][1], min(KEYS[k][2], x))
# what the backtest is worth: the information of its 93 games play by play (start.py writes these numbers)
START = {'H': [[9.485, 110.944, -51.981, 4.644, -0.573], [110.944, 2930.987, 0.0, 63.567, -9.164], [-51.981, 0.0, 3016.445, -28.0, -3.769], [4.644, 63.567, -28.0, 149.134, -9.395], [-0.573, -9.164, -3.769, -9.395, 39.886]], 'hot': [500.4, 75.06], 'va': [[311.58, 806.09], [806.09, 3269.43], [1347.94, 3842.45]], 'sc': [197.8, 184.8, 184.8, 93.], 'k': [35., 12.25], 'ks': [0., 0., 0., 0.], 'f': [11., 6.6], 'oc': [18., 20.]}


def fresh():
    return {'v': {k: KEYS[k][0] for k in KEYS}, 'H': [list(r) for r in START['H']], 'hot': list(START['hot']), 'va': [list(r) for r in START['va']], 'sc': list(START['sc']), 'k': list(START['k']), 'ks': list(START['ks']), 'f': list(START['f']), 'oc': list(START['oc']),
            'n': 0, 'pre': {}, 'lk': {}, 'dn': [], 'mi': {}}


def start_values():
    return {k: KEYS[k][0] for k in KEYS}


def mark(Z, rows):
    """One game: first the score of the three (the plain share, the starting values, the learned ones) on moments none of them has seen, then the learning."""
    if len(rows) < 60:
        return None
    B = {**start_values(), 'lv_w': 1.}; C = {**Z['v'], 'lv_w': 1.}
    n = len(rows); s = [0., 0., 0.]; e = [0., 0.]
    for r in rows:
        for i, (m, v) in enumerate((plain(r), rest(B, r), rest(C, r))):
            s[i] += LS(r['y'] - m, v) / n
            if i != 1:
                e[i // 2] += (r['y'] - m) ** 2 / n
    Z['sc'] = [FADES * a + b for a, b in zip([Z['sc'][0], Z['sc'][1], Z['sc'][2], Z['sc'][3]], s + [1.])]
    # the minutes: one step of the filter, all five numbers together
    H = [[FADE * x for x in r] for r in Z['H']]; b = [0.] * 5; c = Z['v']
    f0 = [togo(c, r['M0'], r['st'], r['mp'], r['t'], r['mg'], r['pf'], r['on']) for r in rows]; J = []
    for k, h in zip(TH, STEP):
        d = {**c, k: c[k] + h}
        J.append([(togo(d, r['M0'], r['st'], r['mp'], r['t'], r['mg'], r['pf'], r['on']) - f) / h for r, f in zip(rows, f0)])
    for i, r in enumerate(rows):
        w = 1 / (3 * SM[round(r['t'])]); y = r['rem'] - f0[i]   # 3: the ten moments of a player are worth about three
        for p in range(5):
            b[p] += w * J[p][i] * y
            for q in range(5):
                H[p][q] += w * J[p][i] * J[q][i]
    Z['H'] = [[round(x, 5) for x in r] for r in H]
    for k, d in zip(TH, solve(H, b)):
        c[k] = round(lim(k, c[k] + max(-.05, min(.05, d / (KEYS[k][2] - KEYS[k][1]))) * (KEYS[k][2] - KEYS[k][1])), 4)   # a single game never moves a number by more than a twentieth of its range
    # what he has done so far: slope of the error on it
    hx, hy = Z['hot'][0] * FADE, Z['hot'][1] * FADE; A = [[x * FADE for x in r] for r in Z['va']]
    for r in rows:
        m, v = rest({**c, 'lv_hot': 0.}, r); g = m * (r['x'] / max(4., r['m']) - r['mp'] / r['M0']) / (1 + .15 * r['mp'] / r['M0'])
        hx += g * g / v / 3; hy += g * (r['y'] - m) / v / 3
        m, v = rest(c, r); R = 48 - r['t']
        if R < 4:
            continue
        v = max(1., v); w = 1 / (3 * v * v); q = min((r['y'] - m) ** 2, 16 * v)
        for i, z in enumerate((m, R)):
            A[i][0] += w * z * m; A[i][1] += w * z * R; A[2][i] += w * z * q
    Z['hot'] = [round(hx, 4), round(hy, 4)]; Z['va'] = [[round(x, 6) for x in r] for r in A]
    c['lv_hot'] = round(lim('lv_hot', hy / max(1e-6, hx)), 4)
    a = solve(A[:2], A[2]); c['lv_va'], c['lv_vb'] = round(lim('lv_va', a[0]), 4), round(lim('lv_vb', a[1]), 4)
    Z['n'] += 1
    return s, e


def mark_live(Z, L, P, sc, wc, pre, by):
    """The looks at live prices of one game: L = [[unix, pace away, pace home, {player: [which stats, points to come x 10]}, the ten on the floor]]"""
    if not wc:
        return 0
    c, n = {**Z['v'], 'lv_w': 1.}, 0
    k0, k1 = Z['k']; f0, f1 = Z['f']; ks = [x * FADES for x in Z['ks']]; k0 *= FADE; k1 *= FADE; f0 *= FADE; f1 *= FADE
    now, first = max(0., min(1., Z['v']['lv_k'])), KEYS['lv_k'][0]
    names = {a: i for i, a in by.items()}
    for at, fa, fh, K, *oc in L:
        s = next((t for u, t in reversed(wc) if u <= at - 15), None)
        if s is None or s >= 2880 - 90 or s < 120:
            continue
        if oc and len(oc[0]) == 10:   # is Sleeper's five the real five at that moment?
            five = [names[a] for a, p in P.items() if a in names and any(x < s <= y for x, y in p['on'])]
            Z['oc'] = [round(Z['oc'][0] * .998 + sum(i in oc[0] for i in five), 2), round(Z['oc'][1] * .998 + len(five), 2)]
        T = {0: [0., 0., 0.], 1: [0., 0., 0.]}
        for i, a in by.items():
            if i not in pre:
                continue
            r = look(P[a], sc, s, pre[i]); m, v = rest(c, r); h = m / max(.1, r['m'])
            z = T[1 if P[a]['h'] else 0]; z[0] += r['y']; z[1] += m; z[2] += v
            if i in K:
                ks_ = [k for j, k in enumerate(K_[:6]) if K[i][0] >> j & 1]
                mod = h * sum(WT[k] * pre[i][K_.index(k)] for k in ks_); real = sum(WT[k] * (P[a]['f'][k] - r['c'].get(k, 0)) for k in ks_); x = max(.25 * mod, min(2 * mod, K[i][1] / 10)) - mod; w = 1 / v
                k0 += w * x * x / 2; k1 += w * x * (real - mod) / 2; n += 1   # 2: looks ten minutes apart share half of what is still to come
                for q, y in enumerate((0., first, now)):
                    ks[q] += w * (real - mod - y * x) ** 2
                ks[3] += 1
        for q, f in ((0, fa), (1, fh)):
            if f and f != 1 and T[q][1] > 20:
                x = math.log(f) / max(.1, Z.get('fe') or .6); y = T[q][0] / T[q][1] - 1; w = 1 / (T[q][2] / T[q][1] ** 2 + .01)
                f0 += w * x * x / 3; f1 += w * x * y / 3
    Z['k'], Z['f'], Z['ks'] = [round(k0, 3), round(k1, 3)], [round(f0, 3), round(f1, 3)], [round(x, 3) for x in ks]
    Z['v']['lv_k'] = round(lim('lv_k', k1 / max(1e-6, k0)), 3); Z['v']['lv_f'] = round(lim('lv_f', f1 / max(1e-6, f0)), 3)
    return n


# ---------- called by the robot every ten minutes ----------
def run(c):
    Z = c.load('g_live.json', {})
    if not isinstance(Z, dict) or Z.get('ver') != 1:
        Z = {**fresh(), 'ver': 1}
    for k, x in fresh().items():
        Z.setdefault(k, x)
    G, P, now = c.S.get('G') or {}, c.S.get('P') or {}, c.now
    log = []
    note(Z, c, G, P, now)
    # finished games, one ESPN call each
    todo = [g for g in Z['pre'] if g not in Z['dn'] and (G.get(g, {}).get('s') == 2 or g not in G or now - Z['pre'][g]['t'] > 4 * 3600)]
    boards, done, looks, err = {}, 0, 0, [0., 0., 0]
    for g in sorted(todo, key=lambda g: Z['pre'][g]['t'])[:16]:
        q = Z['pre'][g]
        try:
            d = q['d'].replace('-', '')
            if d not in boards:
                boards[d] = {(AB.get(x, x), AB.get(y, y)): (e['id'], e['status']['type'].get('completed')) for e in c.get(f'{ESPN}scoreboard?dates={d}')['events'] for x, y in [re.split(r' (?:@|VS) ', e['shortName'])[:2]]}
            e = boards[d].get((q['a'], q['h'])) or boards[d].get((q['h'], q['a']))
            if not e or not e[1]:
                raise LookupError('not finished at ESPN')
            A, sc, wc = read(c.get(f'{ESPN}summary?event={e[0]}', 30))
            ids = {(n, t): i for i, (n, t) in q['n'].items()}
            by = {ids[(a['n'], a['t'])]: k for k, a in A.items() if (a['n'], a['t']) in ids}
            rows = [look(A[k], sc, 60 * t, q['p'][i]) for i, k in by.items() if q['p'][i][8] > 4 for t in AT]
            if Z['lk'].get(g):
                looks += mark_live(Z, Z['lk'][g], A, sc, wc, q['p'], by)
            r = mark(Z, [x for x in rows if x['m'] > 2])
            if r:
                done += 1; err[0] += r[1][0]; err[1] += r[1][1]; err[2] += 1
        except Exception as e:
            if now - q['t'] < 60 * 3600:   # not there yet, or a bad download: again in ten minutes, for two days and a half
                log.append(f"{q['a']}@{q['h']} {type(e).__name__} {str(e)[:40]}"); continue
        Z['dn'] = (Z['dn'] + [g])[-60:]; Z['pre'].pop(g, None); Z['lk'].pop(g, None)
    out = values(Z)
    c.save('g_live.json', Z)
    a, b, l, n = Z['sc']
    s = f"live: {done} games marked, {looks} live prices" + (f", error {math.sqrt(err[0] / err[2]):.2f} -> {math.sqrt(err[1] / err[2]):.2f} points" if err[2] else '') + f" | score plain {a / n:.3f}, start {b / n:.3f}, learned {l / n:.3f} | " + ' '.join(f"{k[3:]} {out[k]:g}" for k in KEYS) + (' | ' + '; '.join(log[:3]) if log else '')
    return out, s


def values(Z):
    """The learned numbers only while they beat the starting ones on games neither had seen; the rule only while it beats the plain share."""
    a, b, l, _ = Z['sc']; S0 = start_values()
    v = {k: (Z['v'][k] if l < b else S0[k]) for k in KEYS}
    v['lv_w'] = 1. if min(b, l) < a else 0.
    k = Z['ks']   # live prices: errors without them, with the first weight, with the learned one
    v['lv_k'] = Z['v']['lv_k'] if k[3] < 3000 or k[2] <= min(k[0], k[1]) else (KEYS['lv_k'][0] if k[1] <= k[0] else 0.)
    v['lv_f'] = Z['v']['lv_f']; Z['fe'] = v['lv_f']; v['lv_on'] = 1. if Z['oc'][0] > .72 * Z['oc'][1] else 0.
    return {k: round(float(lim(k, x)), 4) for k, x in v.items()}


def note(Z, c, G, P, now):
    """Before and during games: the pregame numbers of everybody who plays tonight, and the live prices."""
    on = {g: x for g, x in G.items() if x.get('s') == 1}; soon = {g: x for g, x in G.items() if x.get('s') == 0 and x['t'] - now < 1500}
    new = [g for g in list(on) + list(soon) if (g not in Z['pre'] or g in soon) and g not in Z['dn']]
    nba = c.load('nba.json', {}) if (on or new) else {}
    if new:
        cl = c.load('gclose.json', {}); pr = c.S.get('pr') or {}
        if any(g not in Z['mi'] for g in new):
            try:
                L = c.get(f"{SL}projections/nba/{c.S['y']}/{c.S['wk']}?season_type=regular", 40)
                Z['mi'] = {g: {} for g in list(on) + list(soon)}
                for x in L or []:
                    if x.get('game_id') in Z['mi'] and (x.get('stats') or {}).get('sp'):
                        Z['mi'][x['game_id']][x['player_id']] = round(x['stats']['sp'] / 60, 1)
            except Exception:
                pass
        for g in new:
            x = G[g]; p, n = {}, {}
            for i, q in P.items():
                if q[1] not in (x['a'], x['h']):
                    continue
                M0 = (Z['mi'].get(g) or {}).get(i); z = cl.get(f'{i}|{g}') or ((nba.get('P') or {}).get(i, {}).get('g') or {}).get(g) or (pr.get(i) or {}).get(g)
                if M0 and M0 > 3 and z and (z[0] or 0) > 0:
                    p[i] = [round(float(y or 0), 2) for y in z[:8]] + [M0]; n[i] = [nk(q[0]), q[1]]
            if p:
                Z['pre'][g] = {'t': int(x['t']), 'd': x['d'], 'a': x['a'], 'h': x['h'], 'p': p, 'n': n}
    floor = {}
    if any(g in Z['pre'] for g in on):
        try:
            for x in c.get(f"{SL}scores/nba/regular/{c.S['y']}/{c.S['wk']}"):
                m = x.get('metadata') or {}
                if x.get('game_id') in on and m.get('home_team'):
                    floor[x['game_id']] = [str(i) for t in ('away_team', 'home_team') for i in m[t].get('on_court') or []]
        except Exception:
            pass
    for g in on:
        if g not in Z['pre']:
            continue
        at = nba.get('at') or now; L = Z['lk'].setdefault(g, [])
        if now - at > 240 or L and at - L[-1][0] < 420 or len(L) > 17 or on[g].get('l', 1) > .97:
            continue
        K = {}
        for i, p in (nba.get('P') or {}).items():
            z = (p.get('lv') or {}).get(g)
            if z and i in Z['pre'][g]['p']:
                k = [(j, WT[k] * z[1][k]) for j, k in enumerate(K_[:6]) if z[1].get(k) is not None]
                if k:
                    K[i] = [sum(1 << j for j, _ in k), round(10 * sum(y for _, y in k))]
        f = (nba.get('G') or {}).get(g, {}).get('f') or [0, 0]
        if K or f[0] or g in floor:
            L.append([int(at), f[0], f[1], K, floor.get(g, []) if now - at < 60 else []])
    for g in [g for g in Z['lk'] if g not in Z['pre']]:
        Z['lk'].pop(g)
