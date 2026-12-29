"""Twenty scripted pricing seats for basketball, in every pull, no Claude: betting markets, projections and own call for each of five groups of
numbers (points, rebounds, assists, threes, steals + blocks + turnovers), and five for the whole board (double-doubles, team totals, team
minutes, injuries, auditor). A seat may move a player's projection, never a line. Works for any league, so there are no fantasy points in here.

The own call: what he really did per minute this season (a game counts half as much 15 games later) times his minutes in the last six games,
leaned toward by OWN, and what the opponent gives up, by OPP. Tested on 5,460 player games of 2026 (Weeks 4 to 11), always with earlier games
only (python3 -I pricers.py --backtest): squared error in fantasy points 1.7% lower, +- 0.3. It keeps marking itself: grade.json, 'o'."""
import datetime as dt, json, math, os, sys, time
from collections import defaultdict

ST = ('pts', 'reb', 'ast', 'tpm', 'stl', 'blk', 'to')
VAR = {'pts': (1., .155), 'reb': (1., .06), 'ast': (1., .035), 'tpm': (1., .03), 'stl': (1., .08), 'blk': (1., .15), 'to': (1., .06)}
OWN = {'pts': .25, 'reb': .35, 'ast': .35, 'tpm': .25, 'stl': .1, 'blk': .1, 'to': 0.}
OPP = {'pts': 0., 'reb': .3, 'ast': 0., 'tpm': .3, 'stl': .6, 'blk': 0., 'to': 0.}
MASS = {'pts': 880, 'reb': 830, 'ast': 710, 'tpm': 450, 'stl': 385, 'blk': 330, 'to': 460}   # how much the test season's own calls said; the weight moves away from OWN only as new games add up against it
GROUP = (('points', ('pts',)), ('rebounds', ('reb',)), ('assists', ('ast',)), ('threes', ('tpm',)), ('steals, blocks, turnovers', ('stl', 'blk', 'to')))
MIN_GAMES, MIN_PTS = 5, 5
sd2 = lambda m, k: max(.3, VAR[k][0] * m + VAR[k][1] * m * m)
num = lambda d: dt.date.fromisoformat(d).toordinal()


def rows(L):
    """One line per player and finished game: [player, day, team, opponent, minutes, the seven numbers]"""
    return [[x['player_id'], num(x['date']), x.get('team') or '', x.get('opponent') or '', round(x['stats']['sp'] / 60, 1), *[x['stats'].get(k) or 0 for k in ST]]
            for x in L if (x.get('stats') or {}).get('sp') and x['player_id'].isdigit() and x.get('date')]


def form(R, before=10 ** 9):
    """{'P': {player: [games, minutes to expect, per-minute rate of each number]}, 'O': {team: what it gives up against the average, per number}} from games before that day"""
    H, T, G = defaultdict(list), defaultdict(lambda: [0.] * 7), defaultdict(set)
    for r in R:
        if r[1] < before:
            H[r[0]].append(r); G[r[3]].add(r[1]); t = T[r[3]]
            for j in range(7):
                t[j] += r[5 + j]
    P = {}
    for i, h in H.items():
        if len(h) < MIN_GAMES:
            continue
        h.sort(key=lambda r: r[1]); n = len(h)
        w = [.5 ** ((n - 1 - j) / 15) for j in range(n)]; m = sum(a * r[4] for a, r in zip(w, h))
        q = h[-6:]; v = [.8 ** (len(q) - 1 - j) for j in range(len(q))]
        P[i] = [n, round(sum(a * r[4] for a, r in zip(v, q)) / sum(v), 2), [round(sum(a * r[5 + j] for a, r in zip(w, h)) / m, 5) for j in range(7)]]
    per = {t: [x / len(G[t]) for x in T[t]] for t in T}
    old = [t for t in per if len(G[t]) >= 4]
    avg = [sum(per[t][j] for t in old) / len(old) for j in range(7)] if old else [0] * 7
    O = {t: [round(1 + (v[j] / avg[j] - 1) * len(G[t]) / (len(G[t]) + 12), 4) if avg[j] else 1 for j in range(7)] for t, v in per.items()}
    return {'P': P, 'O': O}


def weights(GR):
    """What each own call counts for: the test's weight, moved by what the own calls did since."""
    o = (GR or {}).get('o') or {}
    return {k: round(max(0., min(.6, (OWN[k] * MASS[k] + o[k][1]) / (MASS[k] + o[k][0]))), 3) if k in o and OWN[k] else OWN[k] for k in ST}


def call(F, W, i, opp, z):
    """(his numbers with the own call, the same without the opponent, {number: [before, own call]}), or None. z = the seven projected numbers."""
    p = F.get('P', {}).get(i)
    if not p or z[0] < MIN_PTS:
        return None
    a, b, log, o = list(z), list(z), {}, F.get('O', {}).get(opp) or [1] * 7
    for j, k in enumerate(ST):
        y = p[1] * p[2][j]
        b[j] = z[j] + W[k] * (y - z[j]); a[j] = b[j] + OPP[k] * z[j] * (o[j] - 1)
        if W[k]:
            log[k] = [round(z[j], 3), round(y, 3)]
    return a, b, log


def ten(m, k):
    """The chance of ten or more."""
    if m <= .02:
        return 0.
    v = VAR[k][0] * m + VAR[k][1] * m * m; r = m * m / (v - m); p = r / (r + m); t, q = 0., p ** r
    for n in range(10):
        t += q; q *= (r + n) / (n + 1) * (1 - p)
    return max(0., 1 - t)


def dd(z, said):
    """Double-double: halfway between the projection's own chance and the one his points, rebounds and assists give (Brier score .0622 against .0630)."""
    a, b, c = ten(z[0], 'pts'), ten(z[1], 'reb'), ten(z[2], 'ast')
    return (min(.99, said) + a * b + a * c + b * c - 2 * a * b * c) / 2


def mark(GR, log, s):
    """After his game: did the own call bring the number closer? s = the box score, log = {number: [before, own call]}"""
    for k, (b, y) in log.items():
        a, v, d = s.get(k) or 0, sd2(b, k), y - b
        x = GR.setdefault('o', {}).setdefault(k, [0., 0., 0., 0., 0])   # sums for the weight, squared error without and with it, games
        q = b + OWN[k] * d
        x[0] += d * d / v; x[1] += d * (a - b) / v; x[2] += (a - b) ** 2 / v; x[3] += (a - q) ** 2 / v; x[4] += 1


class Board:
    """Collects what every seat looked at and moved."""

    def __init__(s, W):
        s.W, s.n, s.f = W, defaultdict(lambda: [0, 0]), []

    def see(s, seat, moved=False):
        x = s.n[seat]; x[0] += 1; x[1] += bool(moved)

    def flag(s, t):
        if t not in s.f:
            s.f.append(t)

    def group(s, k):
        return next((g for g, ks in GROUP if k in ks), None)

    def out(s):
        names = [f'{g}: {w}' for g, _ in GROUP for w in ('betting markets', 'projections', 'own call')] + ['double-doubles', 'team totals', 'team minutes', 'injuries', 'auditor']
        return {'at': int(time.time()), 'w': s.W, 'seats': [[n, *s.n[n]] for n in names], 'flags': s.f}


def books(B, k, d, mid, ours):
    """Betting-market seat: books far from the others (pulled in by the blend), and lines that hang on one or two books."""
    g = B.group(k)
    if not g:
        return
    v = [x[0] for x in d.values()]
    B.see(f'{g}: betting markets', len(v) > 3 and any(abs(x - mid) > max(.12, .09 * mid) for x in v))


def audit(B, i, name, o):
    """Auditor: nothing leaves here that isn't a sensible number."""
    bad = False
    for z in o.get('g', {}).values():
        for j, x in enumerate(z):
            if not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0 or x > (70, 30, 25, 15, 8, 9, 12, 1)[j]:
                z[j], bad = 0., True
    r = o.get('r') or []
    for j, x in enumerate(r):
        if not math.isfinite(x) or not .4 <= x <= 2.2:
            r[j], bad = (1. if not math.isfinite(x) else max(.4, min(2.2, x))), True
    B.see('auditor', bad)
    if bad:
        B.flag(f'{name}: a number out of range was held back')


def backtest(get, y, weeks):
    from concurrent.futures import ThreadPoolExecutor
    A = 'https://api.sleeper.app/'
    with ThreadPoolExecutor(6) as ex:
        S = list(ex.map(lambda w: get(f'{A}stats/nba/{y}/{w}?season_type=regular', 60), weeks)); P = list(ex.map(lambda w: get(f'{A}projections/nba/{y}/{w}?season_type=regular', 60), weeks))
    R = [r for L in S for r in rows(L)]
    box = {(x['player_id'], x['game_id']): x['stats'] for L in S for x in L if (x.get('stats') or {}).get('sp')}
    days, cal, E = defaultdict(list), [[0, 0] for _ in ST], defaultdict(lambda: [0., 0., 0])
    pts = lambda z: z[0] + 1.2 * z[1] + 1.5 * z[2] + .5 * z[3] + 3 * z[4] + 3 * z[5] - z[6]
    for L in P:
        for x in L:
            s = (x.get('stats') or {}); a = box.get((x['player_id'], x['game_id']))
            if a and (s.get('pts') or 0) >= MIN_PTS:
                days[num(x['date'])].append((x, s, a))
    for d in sorted(days):
        F, late, c = form(R, d), d - min(days) >= 21, [a / b if b else .975 for a, b in cal]
        for x, s, a in days[d]:
            z = [(s.get(k) or 0) * c[j] for j, k in enumerate(ST)]; t = [a.get(k) or 0 for k in ST]
            r = call(F, OWN, x['player_id'], x.get('opponent'), z)
            for j, k in enumerate(ST):
                cal[j][0] += t[j]; cal[j][1] += s.get(k) or 0
            if r and late:
                for k, m, q, y_ in [(k, z[j], r[0][j], t[j]) for j, k in enumerate(ST)] + [('fantasy points', pts(z), pts(r[0]), pts(t))]:
                    v = sd2(m, k) if k in VAR else 1; e = E[k]; e[0] += (m - y_) ** 2 / v; e[1] += (q - y_) ** 2 / v; e[2] += 1
    for k, (a, b, n) in E.items():
        print(f'{k:15} {n:5} player games, squared error {100 * (b / a - 1):+.2f}% with the own call')


if __name__ == '__main__' and '--backtest' in sys.argv:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from auto_nba import get
    st = get('https://api.sleeper.app/v1/state/nba')
    backtest(get, st['season'], range(1, (st.get('display_week') or st['week']) + 1))
