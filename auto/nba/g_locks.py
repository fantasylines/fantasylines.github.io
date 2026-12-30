"""What managers do in a Lock-In league: how likely a good game gets locked, how fast, and how good each manager is at it.

poll(c)  looks at about 150 public leagues (10 small requests, once an hour, every 20 minutes right after games) and keeps when each lock was first seen
run(c)   calls poll, and once a week, when a week is finished, grades today's numbers, the starting values and the learned ones on that week BEFORE it learns from it.
         The set with the best running score is the one the app gets. Standard library only.
backs()  a better man taken out for the evening: how often he is back in the lineup when his own next game starts, and how late (back_() in nba.js).
"""
import json, math, os, time, urllib.parse
from datetime import datetime
from zoneinfo import ZoneInfo

SL, ET = 'https://api.sleeper.app/', ZoneInfo('America/New_York')
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
HA = [.02, .15, .32, .52, .7, .8, .88, .955]                                   # how often he looks
HT = [-16, -7.5, -4.5, -3, -1.5, 0, 1.5, 3, 4.5, 6.5, 9, 16]                   # his own bar
HH = [.25, .5, 1, 1.5, 2, 3, 4, 6, 9, 12, 16, 20, 24, 33, 45, 69, 100]         # hours of the speed curve; 1 = what is locked 45 hours after the game
Z17 = [-2.4 + .3 * i for i in range(17)]
_w = [math.exp(-z * z / 2) for z in Z17]
ZW = [w / sum(_w) for w in _w]
REF = {'pts': 1, 'reb': 1.2, 'ast': 1.5, 'stl': 3, 'blk': 3, 'to': -1, 'tpm': .5, 'dd': 2, 'td': 3}
HP0 = [[12.3, 1.7, 1.6, 1.9, 1.8, 1.5, 1.2, 1.1, 1.1, 1.4, 2.9, 170.4], [16.9, 6.5, 6.2, 7.9, 7.9, 8, 8.7, 7.7, 5.8, 3.8, 2.8, .3], [1.1, 1.2, 8.9, 2.1, 1.3, 2.7, 4.9, 7.4, 1.6, .3, 1.6, .3],
       [5.9, 7.6, 8.8, 3.8, 2.9, 19.2, 17.3, 12.8, 5.3, 3.8, 4, 3.3], [.3, 8.7, 1.4, 7.4, 8, 8.8, 15.7, 4.7, 3, 1.5, .4, .3], [.8, .3, 3.7, 14.2, 5.1, 25.8, 15.6, 8, 10.2, 17.3, 4.5, .3],
       [.3, 11, 7.9, 28.8, 30.9, 38.8, 41.6, 21.1, 20.8, 8.6, .7, .3], [.3, .8, 10.1, 11.8, 23, 53.9, 26.7, 45.2, 26.6, 14.1, 3.2, .3]]
_old = [round(1 - math.exp(-h / 10.8), 3) for h in HH]
# name: (the number in the app today, lowest, highest). Lists: every member has its own limits
KEYS = {
    # bar: share of V, share of his own projection, constant, last game but one, three or more left, width; a -> a * (c6 + c7 * (1 - a))
    'lkC': ([1, 0, 1.861, 2.365, -1.299, 3.463, 1, 0], [.2, 0, 0, -1, -3, 2, .9, -.7], [1, .6, 14, 3.5, 1, 4.5, 1.1, .2]),
    'lkS': (_old, [.01, .02, .04, .06, .08, .12, .15, .2, .3, .4, .5, .6, .7, .8, .95, .98, 1], [.2, .3, .4, .5, .55, .65, .7, .8, .85, .9, .93, .95, .97, 1, 1.02, 1.2, 1.3]),
    'lkT': ([1] * 24, [.05] * 24, [4] * 24),                                   # how busy the managers are by the hour of the day (ET), 1 = average
    'lkZ': (0, 0, .1),                                                         # big games are locked sooner: time runs exp(lkZ * (size - 6)) as fast
    'lkP': (HP0, 0, 700),                                                      # how common each pair (HA, HT) is, in 1000
    'lkD': ([.6, 5, 1], [.4, 3, 1], [.8, 7, 3]),                               # what a week is worth a week later, how many weeks, this week's own weight
    'lkAW': (.65, .3, .8),                                                     # nothing known of a manager (a league's first week)
    'lkG': ([.985, .19, .5], [.95, .05, .3], [1.03, .35, 1]),                  # gain()
    'lkF': ([.009, .5], [0, -3], [.02, 3]),                                    # what his bar says about his score, habit().f
    'lkB': (1, .15, 1.4),                                                      # a man taken out for the evening comes back this many times as often as min(.7, how awake the manager is)
    'lkBh': ([.4, .55, .7, .85], [.02, .05, .1, .2], [.95, .97, .98, .99]),    # the share of those who come back that does so in the last 1.5, 3, 6 and 12 hours before his game
}
EVERY = 1200
START = json.load(open(HERE + 'locks_start.json')) if os.path.exists(HERE + 'locks_start.json') else {}   # the best values of 12/30/2026 and how much they weigh
FILE = 'g_locks.json'


def sg(v):
    return 1 / (1 + math.exp(-max(-30, min(30, v))))


def clamp(k, v):
    _, lo, hi = KEYS[k]
    if isinstance(v, list):
        if isinstance(v[0], list):
            return [[max(lo, min(hi, x)) for x in r] for r in v]
        return [max(a, min(b, x)) for x, a, b in zip(v, lo, hi)]
    return max(lo, min(hi, v))


def lgp(s, sc):
    t = 0
    for k, v in sc:
        x = s.get(k)
        if isinstance(x, (int, float)):
            t += v * x
    return t


REFL = list(REF.items())


def on(s):
    return bool(s) and ((s.get('sp') or 0) > 0 or (s.get('min') or 0) > 0 or (s.get('pts') or 0) > 0)


def one(s, sc):
    """What a projection is worth in this league, its scale and how far a game lands from it: one() of nba.js."""
    if not s or not ((s.get('pts') or 0) > 0 or (s.get('reb') or 0) > 0):
        return None
    m, f = lgp(s, sc), lgp(s, REFL)
    if m <= 0 or f < .5:
        return None
    c = max(.2, m / f)
    m *= .955 if f < 40 else min(1, .955 + .045 * (f - 40) / 12)
    return m, c, math.sqrt(30 * c * c + 3.1 * c * m)


def best(R):
    """The rest of his week with perfect choices."""
    V = .95 * R[-1][0]
    for m, _, sd in reversed(R[:-1]):
        V = .95 * sum(w * max(m + sd * z, V, 0) for w, z in zip(ZW, Z17)) + .05 * V
    return V


def plan(R, a):
    """The rest of his week the way his manager chooses: chain() of nba.js, with its own old curve (better for totals than the new one, 12/30)."""
    V = m = .95 * R[-1][0]
    n = len(R)
    for j in range(n - 2, -1, -1):
        mu, c, sd = R[j]
        left, b, o = n - 1 - j, 0, 0
        for w, z in zip(ZW, Z17):
            y = max(0, mu + sd * z)
            l = a * sg(((y - V) / c - 1.861 - (2.365 if left == 1 else -1.299 if left > 2 else 0)) / 3.463)
            b += w * (l * y + (1 - l) * m); o += w * max(y, V)
        m, V = .95 * b + .05 * m, .95 * o + .05 * V
    return m


# ---- the curves
def size(A, C):
    return A[0] - C[0] * A[1] - C[1] * A[2] - C[2] - (C[3] if A[3] == 1 else C[4] if A[3] > 2 else 0)


def look(a, C):
    return max(0, min(.97, a * (C[6] + C[7] * (1 - a))))


def curve(S, u):
    if u <= 0:
        return 0
    x0 = y0 = 0
    for x, y in zip(HH, S):
        if u <= x:
            return y0 + (y - y0) * (u - x0) / (x - x0)
        x0, y0 = x, y
    return S[-1]


_off = {}


def hour(t):
    d = int(t // 86400)
    if d not in _off:
        _off[d] = ZoneInfo.utcoffset(ET, datetime.fromtimestamp(t, ET)).total_seconds() / 3600
    return (t / 3600 + _off[d]) % 24


def busy(e, h, T):
    """Hours of the managers' own time between the end of a game and h hours later."""
    x, u, left = hour(e), 0, h
    if h > 48:                                                                 # whole days are 24
        n = int((h - 24) // 24); u += 24 * n; left -= 24 * n
    while left > 1e-9:
        d = min(left, 1 - x % 1 or 1)
        u += d * T[int(x) % 24]; x += d; left -= d
    return u


def fast(z, kz):
    return math.exp(max(-1, min(1, kz * (z - 6))))


def soon(X, e, h, z):
    """Share of the locks already made h hours after the end e of a game of that size; 1 = what is made in 45 hours."""
    k = fast(z, X['lkZ'])
    return curve(X['lkS'], busy(e, h, X['lkT']) * k) / curve(X['lkS'], 45 * k)


def due(X, e, D, z):
    """What is locked by his next game, next to a game with 45 hours in between. The app of 12/29 doesn't know this."""
    return 1 if X.get('flat') else soon(X, e, D, z)


# ---- habits: how likely each pair (how often he looks, his bar) is after what he did
class Habit:
    def __init__(s, X):
        s.C, s.X, s.col = X['lkC'], X, {}
        s.pri = [math.log(max(.05, v)) for r in X['lkP'] for v in r]

    def cell(s, z, lk, q):
        k = (z, lk, q)
        if k not in s.col:
            S = s.C[5]; g = [sg((z - t) / S) for t in HT]
            s.col[k] = [math.log(max(1e-4, a * x)) if lk else math.log(max(1e-4, 1 - min(.9999, a * x * q))) for a in HA for x in g]
        return s.col[k]

    def grid(s, L):
        """L: his chances [A, locked, hours he had, end of the game]"""
        if not L:
            return None
        cols = []
        for A, k, D, e in L:
            z = size(A, s.C)
            cols.append(s.cell(round(max(-60, min(60, z)), 1), k, 1 if k else round(max(.5, min(1.15, due(s.X, e, D, z))) * 20) / 20))
        return [sum(v) for v in zip(*cols)]

    def post(s, G, now=None, w=1, dec=None):
        """G: his grids, last week first."""
        d, n, _ = s.X['lkD']; d = d if dec is None else dec
        lp = s.pri
        for j, g in enumerate(G[:int(n)]):
            if g:
                k = d ** j; lp = [a + k * b for a, b in zip(lp, g)]
        if now:
            lp = [a + w * b for a, b in zip(lp, now)]
        m = max(lp); p = [math.exp(v - m) for v in lp]; t = sum(p)
        return [v / t for v in p]

    @staticmethod
    def pair(p):
        a = b = 0; i = 0
        for x in HA:
            for t in HT:
                a += p[i] * x; b += p[i] * x * t; i += 1
        return a, b / a


def chance(X, a, t, A, D, e):
    z = size(A, X['lkC'])
    return max(1e-4, min(.995, look(a, X['lkC']) * sg((z - t) / X['lkC'][5]) * due(X, e, D, z)))


# ---- Sleeper
def grab(c, url, tries=2):
    for k in range(tries):
        try:
            r = c.get(url)
            if r is not None:
                return r
        except Exception as e:
            err = e
        if k + 1 < tries:
            time.sleep(getattr(c, 'nap', 1.5))
    return None


def rows(c, J, per=20, extra=''):
    """J: [(league id, week)] -> {(league, week): rows}, several to a request."""
    o = {}
    for a in range(0, len(J), per):
        q = 'query q { ' + ' '.join(f'l{k}: matchup_legs_raw(league_id: "{i}", round: {w}){{roster_id starters starters_games {extra}}}' for k, (i, w) in enumerate(J[a:a + per])) + ' }'
        d = grab(c, SL + 'graphql?' + urllib.parse.urlencode({'query': q}))
        d = d.get('data') if isinstance(d, dict) else None
        for k, j in enumerate(J[a:a + per]):
            v = (d or {}).get(f'l{k}')
            if isinstance(v, list) and v:
                o[j] = v
        time.sleep(getattr(c, 'nap', .3))
    return o


class Week:
    """The games, projections and box scores of one week, and every chance to lock in it for one scoring."""

    def __init__(s, c, y, w, ends=None):
        st, pr, bx = (grab(c, SL + u) for u in (f'scores/nba/regular/{y}/{w}', f'projections/nba/{y}/{w}?season_type=regular', f'stats/nba/{y}/{w}?season_type=regular'))
        s.ok = isinstance(st, list) and isinstance(pr, list) and isinstance(bx, list) and len(st) > 5 and len(pr) > 50
        s.G, s.T, s.P, s.B, tm, s.c = {}, {}, {}, {}, {}, {}
        if not s.ok:
            return
        for x in st:
            m = x.get('metadata') or {}
            if not m.get('home_team') or x.get('status') in ('postponed', 'canceled', 'cancelled'):
                continue
            t = x['start_time'] / 1e3; g = x['game_id']
            s.G[g] = {'t': t, 's': 2 if x['status'] == 'complete' else 0 if x['status'] == 'pre_game' else 1, 'e': (ends or {}).get(g) or t + 8640}
            for k in ('away_team', 'home_team'):
                s.T.setdefault(m[k]['team'], []).append((t, g))
        for v in s.T.values():
            v.sort()
        for x in pr:
            s.P.setdefault(x['player_id'], {})[x['game_id']] = x.get('stats') or {}; tm.setdefault(x['player_id'], (x.get('team'), 0))
        for x in bx:
            if x['game_id'] in s.G and on(x.get('stats')):
                s.B.setdefault(x['player_id'], {})[x['game_id']] = x['stats']; t = s.G[x['game_id']]['t']
                if t > tm.get(x['player_id'], ('', 0))[1]:
                    tm[x['player_id']] = (x.get('team'), t)
        s.tm = tm; s.done = bool(s.G) and all(x['s'] == 2 for x in s.G.values())

    def his(s, p):
        L = s.T.get((s.tm.get(p) or ('',))[0]) or []; h = {g for _, g in L}
        o = sorted((s.G[g]['t'], g) for g in s.B.get(p, {}) if g not in h)
        return o + [x for x in L if x[0] > o[-1][0]] if o else L

    def man(s, p, k, sc):
        """[games, chances by game [A, hours he has, end] or None, points by game, projections]; k = which scoring, for the memory"""
        q = s.c.get((k, p))
        if q is None:
            G = s.his(p); P, B = s.P.get(p, {}), s.B.get(p, {}); pr = [one(P.get(g), sc) for _, g in G]; Y = [lgp(B[g], sc) if g in B else None for _, g in G]; ch = []
            for j in range(len(G) - 1):
                R = [x for x in pr[j + 1:] if x]
                if Y[j] is None or not R or s.G[G[j][1]]['s'] != 2:
                    ch.append(None); continue
                V, C, e = best(R), R[0][1], s.G[G[j][1]]['e']; own = pr[j][0] if pr[j] else V / .95
                ch.append(([round(Y[j] / C, 1), round(V / C, 1), round(own / C, 1), len(R)], max(.5, (G[j + 1][0] - e) / 3600), e))
            q = s.c[k, p] = ([g for _, g in G], ch, Y, [x for x in pr if x])
        return q

    def chances(s, row, k, sc):
        """Every chance this manager had: [A, locked, hours he had, end]. day: 0 = Monday"""
        o, L = [], row.get('starters_games') or {}
        for p in row.get('starters') or []:
            if p == '0':
                continue
            ids, ch, _, _ = s.man(p, k, sc); g = L.get(p); jl = ids.index(g) if g in ids else 99
            for j, q in enumerate(ch):
                if j > jl:
                    break
                if q:
                    o.append([q[0], 1 if j == jl else 0, q[1], q[2]])
        return o


# ---- the look at the leagues
def seed(c):
    s = c.load('locks_seed.json', None)
    if not s and os.path.exists(HERE + 'locks_seed.json'):
        s = json.load(open(HERE + 'locks_seed.json'))
    s = s or {'L': [], 'sc': []}
    return [(i, k, w) for i, k, w in s['L']], [list(x.items()) for x in s['sc']]


def fresh(X=None):
    s = {k: v[0] for k, v in KEYS.items()}
    s.update({k: v for k, v in (X or {}).items() if k in KEYS})
    return s


def sets(M):
    return {'now': {**fresh(), 'flat': 1}, 'start': fresh(START.get('x')), 'cur': fresh(M.get('x') or START.get('x'))}


def ends(c):
    """When each game was over: history of the robot (a look every five minutes), else 2.4 hours after the tip."""
    o = {}
    try:
        for t, g in (c.load('hist.json', {}) or {}).get('E', []):
            for k in g:
                o[k] = t + 150
    except Exception:
        pass
    return o


def spread(X, e, D, z, h1, h2):
    """One lock, seen between h1 and h2 hours after the end, that had D hours: where on the curve and at what hour of the day it was made, how likely that was, and what the curve expected of the day."""
    kz, T, S = fast(z, X['lkZ']), X['lkT'], X['lkS']; x, u, h, s0 = hour(e), 0, 0, 0; seg = []
    D = max(D, h2, .5); lim = min(D, 120)
    while h < lim - 1e-9:
        d = min(1 - x % 1 or 1, lim - h, *(v - h for v in (h1, h2) if v > h + 1e-9)); u2 = u + d * T[int(x) % 24] * kz; s1 = curve(S, u2)
        seg.append((h, int(x) % 24, u, u2, s1 - s0)); h += d; x += d; u, s0 = u2, s1
    tot = sum(q[4] for q in seg) or 1e-9; inn = [q for q in seg if q[0] >= h1 - 1e-9 and q[0] < h2 - 1e-9]; m = sum(q[4] for q in inn)
    return seg, inn, m, tot, u


def poll(c, M=None):
    """Locks of about 150 leagues, when each was first seen. Runs at most once an hour, every 20 minutes in the 2.5 hours after a game. Returns a short line, or None when it was not due."""
    own = M is None
    if own:
        M = c.load(FILE, {}) or {}
    G, wk, now = c.S.get('G') or {}, c.S['wk'], c.now; b = M.setdefault('p', {})
    hot = any(x['s'] == 2 and now - x['t'] < 4.9 * 3600 for x in G.values()) or any(x['s'] == 1 and now - x['t'] > 2.2 * 3600 for x in G.values())
    if now - b.get('at', 0) < (1100 if hot else 3400) or not any(x['s'] == 2 and now - x['t'] < 60 * 3600 for x in G.values()):
        return None
    if b.get('wk') != wk:                                                      # a new week: what the old one showed waits for run()
        if b.get('n'):
            M['q'] = {k: b[k] for k in ('wk', 'n', 'S', 'T', 'E', 'sc', 'z') if k in b}
        b = M['p'] = {'wk': wk, 'at': 0, 'prev': 0, 'seen': {}, 'n': 0, 'S': [0] * len(HH), 'T': [0] * 24, 'E': [0] * 24, 'sc': {}, 'z': {}}
    L, SC = seed(c); W = Week(c, c.S['y'], wk, ends(c)); b['at'] = int(now)
    if not W.ok or not L:
        if own:
            c.save(FILE, M)
        return 'locks: no games file'
    R = rows(c, [(i, wk) for i, _, s0 in L if s0 <= wk], 15); XS = sets(M); C = XS['start']['lkC']; prev0 = b.get('prev', 0); new = 0
    hist = b.setdefault('h', {})
    for n, (i, k, s0) in enumerate(L):
        q = R.get((i, wk))
        if not q:
            if s0 <= wk:
                b.setdefault('lt', {}).setdefault(str(n), prev0)
            continue
        prev = (b.get('lt') or {}).pop(str(n), prev0); was, out = set((b['seen'].get(str(n)) or '').split()), []
        for m in q:
            for p, g in (m.get('starters_games') or {}).items():
                if not g or p not in (m.get('starters') or []):
                    continue
                key = f"{m['roster_id']}.{p}"; out.append(key)
                if key in was or g not in W.G or W.G[g]['s'] != 2:
                    continue
                ids, ch, _, _ = W.man(p, k, SC[k])
                if g not in ids[:-1] or not ch[ids.index(g)]:
                    continue
                A, D, e = ch[ids.index(g)]; h2 = (now - e) / 3600; h1 = max(0, (prev - e) / 3600) if prev else 0
                if h2 <= h1 + .02 or h2 > D + 3 or not prev and h2 > 3:         # nothing to learn from a lock that was there before the first look
                    continue
                h2 = min(h2, D) if D > h1 + .05 else h2; z = size(A, C); new += 1
                for nm, X in XS.items():
                    _, _, mm, tot, _ = spread(X, e, D, z, h1, h2); s = b['sc'].setdefault(nm, [0, 0]); s[0] -= math.log(max(1e-4, mm / tot)); s[1] += 1
                X = XS[M.get('use') or 'start']
                for kz in (0, .02, .04, .06, .08):
                    _, _, mm, tot, _ = spread({**X, 'lkZ': kz}, e, D, z, h1, h2); s = b['z'].setdefault(str(kz), 0); b['z'][str(kz)] = s - math.log(max(1e-4, mm / tot))
                seg, inn, mm, tot, uD = spread(X, e, D, z, h1, h2)
                for h, x, u, u2, d in seg:
                    b['E'][x] += d / tot
                for h, x, u, u2, d in inn:
                    f = d / mm if mm > 1e-9 else 1 / len(inn); b['T'][x] += f; put(b['S'], u, u2, f)
                late = max(0, X['lkS'][-1] - tot)                              # those who would have locked later, had there been no next game
                if late > 0:
                    a0 = uD
                    for a1 in [v for v in HH if v > uD]:
                        d = curve(X['lkS'], a1) - curve(X['lkS'], a0); put(b['S'], a0, a1, d / tot); a0 = a1
                b['n'] += 1; r = hist.setdefault('big' if z > 8 else 'mid' if z > 2 else 'small', [0] * 8)
                r[min(7, int(h2 / .5) if h2 < 2 else 4 if h2 < 4 else 5 if h2 < 12 else 6 if h2 < 24 else 7)] += 1
        b['seen'][str(n)] = ' '.join(sorted(out))
    b['prev'] = int(now)
    try:
        awakes(c, M); say = '; ' + backs(c, M, b, R, L, SC, W)
    except Exception as e:
        say = f'; backs {type(e).__name__} {str(e)[:80]}'
    if 'lu' not in b and hour(now) >= 12 and datetime.fromtimestamp(now, ET).weekday() in (1, 2):   # the lineups of a Tuesday (a Wednesday at the latest), 40 leagues, against the ones that counted on Sunday
        b['lu'] = {str(n): {str(m['roster_id']): ' '.join(m.get('starters') or []) for m in R[i, wk]} for n, (i, _, _) in enumerate(L[:40]) if (i, wk) in R}; b['lat'] = int(now)
    if own:
        c.save(FILE, M)
    return f"looked at {len(R)} leagues, {new} new locks, {b['n']} this week{say}"


def put(S, u, u2, f):
    """f locks somewhere between u and u2 on the curve: into its slots (slot i ends at HH[i])."""
    if u2 <= u:
        u2 = u + 1e-6
    x0 = 0
    for i, x in enumerate(HH):
        a, b = max(u, x0), min(u2, x if i < len(HH) - 1 else 1e9)
        if b > a:
            S[i] += f * (b - a) / (u2 - u)
        x0 = x


# ---- once a week
def solve(A, b):
    n = len(b); M = [list(r) + [v] for r, v in zip(A, b)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        if abs(M[p][i]) < 1e-12:
            return [0] * n
        M[i], M[p] = M[p], M[i]
        for r in range(n):
            if r != i:
                f = M[r][i] / M[i][i]
                for k in range(i, n + 1):
                    M[r][k] -= f * M[i][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def nll(p, k):
    return -math.log(p if k else 1 - p)


def pick(sc, names=('now', 'start', 'cur'), least=0.0):
    """The set with the best running score; the learned one has to be better, not equal, and to have been graded on 2 weeks."""
    s = {n: sc[n][0] / sc[n][1] for n in names if n in sc and sc[n][1] > 0}
    if not s:
        return 'start'
    u = 'start' if s.get('start', 9) <= s.get('now', 9) else 'now'
    if 'cur' in s and sc['cur'][2] >= 2 and s['cur'] < s[u] - least:
        u = 'cur'
    return u


def tally(M, part, nm, s, n, fade=.85):
    q = M.setdefault('sc', {}).setdefault(part, {}).setdefault(nm, [0, 0, 0]); q[0] = q[0] * fade + s; q[1] = q[1] * fade + n; q[2] += 1


def learn(c, M, w):
    """Week w is finished: grade the three sets on it, then learn from it."""
    L, SC = seed(c); y = c.S['y']; T0 = time.time(); XS = sets(M); cur = XS['cur']
    W = {k: Week(c, y, k) for k in range(max(1, w - 5), w + 1)}
    if not W[w].ok or not W[w].done or sum(x.ok for x in W.values()) < min(3, len(W)):
        return None
    R = rows(c, [(i, k) for i, _, s0 in L for k in W if k >= s0 and W[k].ok], 30, 'points')
    q = [r for (i, k), v in R.items() if k == w for r in v if r.get('starters')]
    if len({i for i, k in R if k == w}) < 30 or sum(1 for r in q if r.get('points')) < .8 * len(q):   # Sleeper has not closed the week yet
        return None
    H = {}                                                                     # manager -> {week: chances}
    for (i, k), q in R.items():
        kk = next((n for n, x in enumerate(L) if x[0] == i))
        for r in q:
            if r.get('starters'):
                H.setdefault((kk, r['roster_id']), {})[k] = W[k].chances(r, L[kk][1], SC[L[kk][1]])
    use = {}
    out = {}
    for nm, X in XS.items():                                                   # 1. grade: the chances of week w from what was known before it
        B = Habit(X); s = n = pr = lk = 0; q = use[nm] = {}
        for m, V in H.items():
            G = [B.grid(V.get(w - j)) for j in range(1, 6)]; q[m] = G
            if not V.get(w):
                continue
            a, t = B.pair(B.post(G)) if any(G) else (X['lkAW'], 0) if nm == 'now' else B.pair(B.post([]))
            for A, k, D, e in V[w]:
                p = chance(X, a, t, A, D, e); s += nll(p, k); n += 1; pr += p; lk += k
        if n < 2000:
            return None
        tally(M, 'curve', nm, s, n); out[nm] = (s / n, pr / n, lk / n, n)
    # 2. the lock curve: one careful Newton step, the backtest counts as START['n'] chances, a week's chances for 4 in 10 (they share the same players)
    C = cur['lkC']; B = Habit(cur); I = M.get('I') or [[v * START.get('n', 1e5) for v in r] for r in START.get('I', [[0] * 8 for _ in range(8)])]; U = [0.] * 8; F = [[0.] * 8 for _ in range(8)]; HS = [0.] * 96; nm_ = 0
    dec = {d: [0, 0] for d in (.5, .6, .7)}; om = {o: [0, 0] for o in (1, 1.5, 2, 3)}; first = [0, 0]
    for m, V in H.items():
        G = use['cur'][m]; new = B.grid(V.get(w))
        if new:
            p = B.post([new] + G); nm_ += 1
            for i, v in enumerate(p):
                HS[i] += v
        if not V.get(w):
            continue
        if not any(G):
            if L[m[0]][2] == w:                                                # a league's first week: AW0 with the app's old curve
                for A, k, D, e in V[w]:
                    first[0] += k; first[1] += sg((A[0] - A[1] - 1.861 - (2.365 if A[3] == 1 else -1.299 if A[3] > 2 else 0)) / 3.463)
            continue
        for d in dec:
            a, t = B.pair(B.post(G, dec=d))
            for A, k, D, e in V[w]:
                dec[d][0] += nll(chance(cur, a, t, A, D, e), k); dec[d][1] += 1
        mid = min(x['t'] for x in W[w].G.values()) + 2.9 * 86400; early = [q for q in V[w] if q[3] < mid]; late = [q for q in V[w] if q[3] >= mid]
        if early and late:
            g = B.grid(early)
            for o in om:
                a, t = B.pair(B.post(G, g, o))
                for A, k, D, e in late:
                    om[o][0] += nll(chance(cur, a, t, A, D, e), k); om[o][1] += 1
        a, t = B.pair(B.post(G)); la = look(a, C)
        for A, k, D, e in V[w]:
            z = size(A, C); v = (z - t) / C[5]; g = sg(v); s = due(cur, e, D, z); p = max(1e-4, min(.995, la * g * s)); h = s * la * g * (1 - g) / C[5]
            d = (-A[1] * h, -A[2] * h, -h, -h if A[3] == 1 else 0, -h if A[3] > 2 else 0, -h * v, s * a * g, s * a * (1 - a) * g); r = (k - p) / (p * (1 - p)); iv = 1 / (p * (1 - p))
            for i in range(8):
                if d[i]:
                    U[i] += r * d[i]
                    for j in range(i, 8):
                        F[i][j] += iv * d[i] * d[j]
    for i in range(8):
        for j in range(8):
            I[i][j] = .92 * I[i][j] + .4 * (F[i][j] if j >= i else F[j][i])
    st = solve(I, [.4 * v for v in U]); cur['lkC'] = [round(v, 4) for v in clamp('lkC', [a + max(-.15 * max(.3, abs(a)), min(.15 * max(.3, abs(a)), b)) for a, b in zip(C, st)])]
    M['I'] = [[float(f'{v:.4g}') for v in r] for r in I]
    # 3. how common each kind of manager is: the starting table counts as 5000 managers
    P = [v for r in cur['lkP'] for v in r]; t = sum(P); P = [(5000 * a / t + b) / (5000 + nm_) * 1000 for a, b in zip(P, HS)]; cur['lkP'] = [[round(v, 1) for v in P[i:i + 12]] for i in range(0, 96, 12)]
    # 4. memory: another decay or another weight of this week's own evidence only after it has been better for weeks
    for part, q, i, k0 in (('dec', dec, 0, .6), ('om', om, 2, 2)):
        for o, (s, n) in q.items():
            if n:
                tally(M, part, str(o), s, n, .9)
        z = M['sc'].get(part, {}); v = {float(o): x[0] / x[1] for o, x in z.items() if x[1]}
        if v and min(x[2] for x in z.values()) >= 3:
            b = min(v, key=v.get); D_ = list(cur['lkD']); D_[i] = round(D_[i] + (.25 * (b - D_[i]) if v[b] < v.get(k0, 9) - .0003 else .25 * (k0 - D_[i])), 3); cur['lkD'] = clamp('lkD', D_)
    if first[1] > 40:
        cur['lkAW'] = round(clamp('lkAW', (cur['lkAW'] * 1500 + first[0]) / (1500 + first[1])), 3)
    # 5. what a team scored against its plan: gain() and the bar's part, by the slope between teams of the same week
    tm = team(XS, H, R, W, w, L, SC, use, M)
    # 6. the speed, from the looks of that week
    sp = speed(M, cur, w)
    M['x'] = {k: cur[k] for k in KEYS}; M['wk'] = w; M['use'] = pick(M['sc']['curve']); M['log'] = (M.get('log') or [])[-20:] + [[w, *(round(out[n][0], 5) for n in ('now', 'start', 'cur')), round(out['cur'][1] / out['cur'][2], 3), out['cur'][3]]]
    lineups(M, w, R, W, L, SC, H, use, XS['start'])
    if M.get('bk'):
        M['bk'] = {k: [round(x * .9, 2) for x in v] if isinstance(v, list) else round(v * .9, 2) for k, v in M['bk'].items()}
    return f"week {w}: {out['now'][3]} chances, log loss now {out['now'][0]:.4f} start {out['start'][0]:.4f} learned {out['cur'][0]:.4f}, said/real {out['now'][1] / out['now'][2]:.2f} {out['start'][1] / out['start'][2]:.2f} {out['cur'][1] / out['cur'][2]:.2f}, use {M['use']}{tm}{sp}, {time.time() - T0:.0f} s"


def team(XS, H, R, W, w, L, SC, use, M):
    n0 = {}
    for (i, k), q in R.items():
        if k < w:
            for r in q:
                if r.get('starters'):
                    n0.setdefault((i, r['roster_id']), {})[k] = (sum(1 for p in r['starters'] if p in (r.get('starters_games') or {})), sum(1 for p in r['starters'] if p != '0'))
    D = []; B = Habit(XS['start'])
    for n, (i, k, _) in enumerate(L):
        for r in R.get((i, w)) or []:
            if not r.get('starters') or not r.get('points'):
                continue
            h = [(j, n0.get((i, r['roster_id']), {}).get(w - j)) for j in (1, 2, 3)]; h = [(.7 ** (j - 1), x) for j, x in h if x]
            if not h:
                continue
            a = max(.004, min(.97, (sum(q * x[0] for q, x in h) + .377) / (sum(q * x[1] for q, x in h) + 1.186))); P = 0
            for p in r['starters']:
                if p != '0':
                    pr = W[w].man(p, k, SC[k])[3]
                    if pr:
                        P += plan(pr, a)
            G = use['start'].get((n, r['roster_id'])) or []
            if P > 60 and .4 < r['points'] / P < 2:
                A, t = B.pair(B.post(G)) if any(G) else (a, .5)
                D.append((r['points'], P, a, max(-13, min(4, t)) * 1., min(1, A / .3)))
    if len(D) < 200:
        return ''
    for nm, X in XS.items():
        g, f = X['lkG'], X['lkF']; e = [(Y, P * (g[0] + g[1] * min(g[2], a)) * (1 + f[0] * (t - f[1]) * q)) for Y, P, a, t, q in D]; b = sum(Y for Y, _ in e) / sum(p for _, p in e)   # the week's own level doesn't count: all teams share the same players
        tally(M, 'team', nm, sum((Y / b - p) ** 2 / p for Y, p in e), len(e)); bias = b
    cur = XS['cur']; g, f = cur['lkG'], cur['lkF']; q = M.get('J') or [[4000 * .04, 0], [0, 4000 * 9.]]; r = []; x = [(P, min(g[2], a), (t - f[1]) * k, Y) for Y, P, a, t, k in D]
    base = [P * (g[0] + g[1] * a) * (1 + f[0] * t) for P, a, t, _ in x]; lv = sum(v[3] for v in x) / sum(base); ma = sum(v[1] for v in x) / len(x); mt = sum(v[2] for v in x) / len(x)
    s1 = sum((v[1] - ma) * (v[3] / b / lv - 1) for v, b in zip(x, base)); s2 = sum((v[2] - mt) * (v[3] / b / lv - 1) for v, b in zip(x, base)); s11 = sum((v[1] - ma) ** 2 for v in x); s22 = sum((v[2] - mt) ** 2 for v in x); s12 = sum((v[1] - ma) * (v[2] - mt) for v in x)
    q = [[.93 * q[0][0] + .3 * s11, .93 * q[0][1] + .3 * s12], [.93 * q[1][0] + .3 * s12, .93 * q[1][1] + .3 * s22]]; d = solve(q, [.3 * s1, .3 * s2]); M['J'] = [[round(v, 3) for v in z] for z in q]
    cur['lkG'] = [round(v, 4) for v in clamp('lkG', [g[0] - d[0] * ma, g[1] + d[0], g[2]])]; cur['lkF'] = [round(v, 5) for v in clamp('lkF', [f[0] + d[1], f[1]])]
    M['useT'] = pick(M['sc']['team'], least=.002)
    return f", teams {len(D)} level {bias:.3f} use {M['useT']}"


def awakes(c, M):
    """How often each manager of the leagues looks at his team, from the last five finished weeks: the a that back_() goes by. Once a week."""
    w = c.S['wk']
    if M.get('Aw', {}).get('wk') == w:
        return
    L, SC = seed(c); W = {k: Week(c, c.S['y'], k) for k in range(max(1, w - 5), w)}; X = sets(M)['start']; B = Habit(X); H = {}
    for (i, k), q in rows(c, [(i, k) for i, _, s0 in L for k in W if k >= s0 and W[k].ok], 30).items():
        n = next(n for n, x in enumerate(L) if x[0] == i)
        for r in q:
            if r.get('starters'):
                H.setdefault((n, r['roster_id']), {})[k] = W[k].chances(r, L[n][1], SC[L[n][1]])
    A = {}
    for (n, r), V in H.items():
        G = [B.grid(V.get(w - j)) for j in range(1, 6)]
        if any(G):
            A[f'{n}.{r}'] = round(B.pair(B.post(G))[0], 3)
    M['Aw'] = {'wk': w, 'a': A}


BH = (1.5, 3, 6, 12)


def backs(c, M, b, R, L, SC, W):
    """One look. Somebody who starts no more, has a game left and is worth more than the one in his place: the app expects him back before that game. Open cases wait in b['bo'], what came of them is counted in M['bk']:
    y = how many were back when their game started, e = how many the app expected, h = the hours before the game at which they were first seen back (BH, more)."""
    now, st, op = c.now, b.setdefault('st', {}), b.setdefault('bo', []); K = M.setdefault('bk', {'n': 0, 'e': 0, 'y': 0, 'h': [0] * 5}); A = (M.get('Aw') or {}).get('a') or {}
    P = (c.load('nba.json', {}) or {}).get('P') or {}; ch = lambda p: (((P.get(p) or {}).get('c') or [95])[0] or 0) / 100
    cur = {(n, m['roster_id']): m for n, (i, _, _) in enumerate(L) for m in R.get((i, c.S['wk'])) or [] if m.get('starters')}
    keep, done, seen = [], 0, {(x[0], x[1], x[2]) for x in op}
    for x in op:                                                               # [league, roster, man, taken out at, his next tip, a, back at, how he was replaced]
        m = cur.get((x[0], x[1]))
        if not m:
            if now - x[4] < 4 * 3600:
                keep.append(x)
            continue
        here = x[2] in m['starters']; x[6] = (x[6] or now) if here else 0
        if now < x[4]:
            keep.append(x)
        elif now - x[4] < 4 * 3600:
            done += 1; K['n'] += 1; K['e'] = round(K['e'] + min(.7, x[5]), 3); K['y'] += here
            if here:
                K['h'][next((j for j, v in enumerate(BH) if x[4] - x[6] < v * 3600), 4)] += 1
    def rest(p, k):
        o = [(W.G[g]['t'], one(W.P.get(p, {}).get(g), SC[k]), g) for _, g in W.his(p) if g in W.G and W.G[g]['s'] == 0 and W.G[g]['t'] > now]
        return [x for x in o if x[1]]
    for (n, r), m in cur.items():
        k, new = L[n][1], [str(p) for p in m['starters']]; old = (st.get(str(n)) or {}).get(str(r), '').split(); a = A.get(f'{n}.{r}', .53)
        inn = [p for p in new if p not in old and p != '0']; lk = m.get('starters_games') or {}
        for j, p in enumerate(old if old and a > .12 else []):
            if p == '0' or p in new or not inn or (n, r, p) in seen or lk.get(p):
                continue
            q = new[j] if j < len(new) and new[j] in inn else inn[0]; Q = rest(p, k)
            if any(W.G[g]['s'] == 1 for _, g in W.his(p) if g in W.G) or not Q or Q[0][0] - now > 36 * 3600 or ch(p) < .6 or lk.get(q):
                continue
            t1 = Q[0][0]; v = fu = plan([x[1] for x in Q], a) * ch(p) / .95; Y = rest(q, k); on_ = any(W.G[g]['s'] == 1 for _, g in W.his(q) if g in W.G)
            if on_ or not Y:
                continue                                                       # who is on the floor already, or has nothing left: other rules
            qm = plan([x[1] for x in Y], a) * ch(q) / .95
            if Y[0][0] < t1:
                if t1 < Y[0][0] + 8640 + 1800:
                    continue
                y, _, sd = Y[0][1]; v += ch(q) * sum(w * max(0, y + sd * z - fu) for w, z in zip(ZW, Z17))
            if v - qm > 1:
                keep.append([n, r, p, int(now), int(t1), a, 0, q])
        st.setdefault(str(n), {})[str(r)] = ' '.join(new)
    b['bo'] = keep
    return f'{done} men taken out settled, {len(keep)} open, {K["y"]} of {K["n"]} came back ({K["e"]:.0f} expected)'


def backv(M):
    """The app's guess counts as 25 expected comebacks, its guess of when as 20."""
    K = M.get('bk') or {'n': 0, 'e': 0, 'y': 0, 'h': [0] * 5}; g = KEYS['lkBh'][0]; h = [20 * (v - u) + x for u, v, x in zip([0] + g, g + [1], K['h'])]; t = sum(h); o, s = [], 0
    for v in h[:4]:
        s += v; o.append(round(s / t, 3))
    return {'lkB': round(clamp('lkB', (25 + K['y']) / (25 + K['e'])), 3), 'lkBh': clamp('lkBh', o)}


def speed(M, cur, w):
    q = M.pop('q', None) or ({k: M['p'][k] for k in ('wk', 'n', 'S', 'T', 'E', 'sc', 'z') if k in M['p']} if (M.get('p') or {}).get('wk') == w else None)
    if not q or q.get('wk') != w or q['n'] < 150:
        return ''
    for nm, (s, n) in q['sc'].items():
        tally(M, 'speed', nm, s, n)
    # the old curve counts as 2500 locks, a day's hour as 60
    S = cur['lkS']; inc = [a - b for a, b in zip(S, [0] + S[:-1])]; t = S[-1]; N = sum(q['S']); new = [2500 * a / t + b for a, b in zip(inc, q['S'])]; o, k = [], 0
    for v in new:
        k += v; o.append(k)
    at45 = o[HH.index(45)]; cur['lkS'] = [round(v, 4) for v in clamp('lkS', [v / at45 for v in o])]
    T = [a * (60 + x) / (60 + y) for a, x, y in zip(cur['lkT'], q['T'], q['E'])]; m = sum(T) / 24; cur['lkT'] = [round(v, 3) for v in clamp('lkT', [v / m for v in T])]
    for z, v in q['z'].items():
        tally(M, 'size', z, v, q['n'], .9)
    z = {float(k): v[0] / v[1] for k, v in M['sc']['size'].items()}; b = min(z, key=z.get); cur['lkZ'] = round(clamp('lkZ', cur['lkZ'] + .3 * (b - cur['lkZ'])), 4)
    M['useS'] = pick(M['sc']['speed'])
    return f", {q['n']} locks timed (per lock now {q['sc']['now'][0] / q['n']:.3f} start {q['sc']['start'][0] / q['n']:.3f} learned {q['sc']['cur'][0] / q['n']:.3f}) use {M['useS']}"


def lineups(M, w, R, W, L, SC, H, use, X):
    """Tuesday's starters against the ones that counted: how many are other men, and what those brought more. Written down for the matchup grader: 'lu': [week, [active 0/1/2: teams, starters, changed, points more a team]]"""
    b = M.get('p') or {}; u = b.get('lu') if b.get('wk') == w else M.get('lu0', {}).get('lu') if M.get('lu0', {}).get('wk') == w else None
    if not u:
        return
    B = Habit(X); o = [[0, 0, 0, 0.] for _ in range(3)]
    for n, z in u.items():
        n = int(n); i, k, _ = L[n]
        for r in R.get((i, w)) or []:
            s = (z.get(str(r['roster_id'])) or '').split(); G = use['start'].get((n, r['roster_id'])) or []
            if not s or not r.get('starters'):
                continue
            a = B.pair(B.post(G))[0]; q = o[0 if a < .15 else 1 if a < .7 else 2]; f = [p for p in r['starters'] if p != '0']; out = [p for p in s if p not in f]; inn = [p for p in f if p not in s]
            v = lambda p: (lambda m: (m[2][m[0].index((r.get('starters_games') or {}).get(p))] if (r.get('starters_games') or {}).get(p) in m[0] else m[2][-1] if m[2] else 0) or 0)(W[w].man(p, k, SC[k]))
            q[0] += 1; q[1] += len(s); q[2] += len(inn); q[3] += sum(map(v, inn)) - sum(v(p) for p in out if p != '0')
    M['lu'] = (M.get('lu') or [])[-20:] + [[w, [[a, b_, d, round(e, 1)] for a, b_, d, e in o]]]


def values(M):
    """What the app gets: each part from the set that has predicted best so far."""
    XS = sets(M); o = {}
    for ks, u in ((('lkC', 'lkP', 'lkD', 'lkAW'), M.get('use') or 'start'), (('lkS', 'lkT', 'lkZ'), M.get('useS') or 'start'), (('lkG', 'lkF'), M.get('useT') or 'start')):
        for k in ks:
            o[k] = clamp(k, XS[u][k]) if k != 'lkP' else XS[u][k]
    if not START:
        o = {k: v[0] for k, v in KEYS.items()}
    return {**o, **backv(M)}


def run(c):
    M = c.load(FILE, {}) or {}; say = []
    if not isinstance(M, dict):
        M = {}
    try:
        p = poll(c, M)
        if p:
            say.append(p)
    except Exception as e:
        say.append(f'poll {type(e).__name__} {str(e)[:60]}')
    try:
        w = c.S['wk'] - 1
        if w >= 1 and M.get('wk') != w and c.now - M.get('try', 0) > 3 * 3600:
            M['try'] = int(c.now); r = learn(c, M, w)
            say.append(r or f'week {w} not ready')
    except Exception as e:
        say.append(f'learn {type(e).__name__} {str(e)[:60]}')
    try:
        c.save(FILE, M)
    except Exception:
        pass
    return values(M), 'locks: ' + ('; '.join(say) or 'nothing due')
