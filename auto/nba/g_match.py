"""Grader 'match': the weekly matchup lines (moneyline, spread, total). sharp.js opens the live app for about 200 public Lock-In leagues before the week's first tip and every morning after that, and fetches the official results when the week is over.
This module starts it when it is due (due()), marks what the app said against what happened, and moves four numbers slowly:
  match.lv   factor on the points a team still has to score (the total, and both sides of the spread)
  match.sl   how much of a team's distance to the league's average counts before the week (the spread, the moneyline); fades to 1 by 60 hours after the first tip
  match.sd   factor on how far a matchup can land from its projection, before the week       (above 1 = favorites less sure)
  match.sd1  the same from 60 hours after the first tip on; in between the two are mixed
Start: weeks 7 to 10 of 2026, 460 leagues, 10,905 matchups, played again with the app's own code (SEED). A week counts as one piece of evidence, because all leagues share the same players; the start counts as START weeks, older weeks fade.
A number is only used while it predicted weeks it had not seen better than 1 did (champion against challenger). Its memory is g_match.json; the raw looks are sharp_<week>.json."""
import json, math, os, subprocess, time

KEYS = {'match.lv': (1., .95, 1.12), 'match.sl': (1., .8, 1.1), 'match.sd': (1., .85, 1.3), 'match.sd1': (1., .8, 1.25)}
EVERY = 600
FADE = .92                                  # what a week leaves of older evidence (half after 8 weeks)
START = {'lv': 2., 'sl': 4., 'sd': 4., 'sd1': 4.}     # how many weeks the backtest counts for
MOVE = {'lv': .015, 'sl': .03, 'sd': .05, 'sd1': .05}  # the most a number moves in a week
FULL = 300                                  # matchups that make a full week of evidence
GRID = [round(.7 + .05 * i, 2) for i in range(17)]   # factors tried on the spread of the results
SEED = {'lv': .044,   # with the play chances of g_injury.py and the lock numbers of g_locks.py real scores were 4 to 5% above ours in weeks 7-8 and 9-10 alike
        'sl': .94,   # sl: .89 with the injuries of the week unknown, 1.0 with them known; between the two
        'sd': [0.02384, 0.01571, 0.00975, 0.0055, 0.00268, 0.00098, 0.00015, 0.0, 0.0004, 0.00122, 0.00237, 0.00376, 0.00536, 0.00713, 0.00902, 0.01101, 0.01308],
        'sd1': [0.02261, 0.01461, 0.00885, 0.00484, 0.00221, 0.00066, 1e-05, 0.0, 0.00057, 0.00165, 0.00314, 0.00496, 0.00705, 0.00935, 0.01182, 0.01442, 0.01712],
        'sc': {'lv': [4.108, 3.619], 'sl': [3.754, 3.662], 'sd': [0., 0.], 'sd1': [0., 0.]}}   # running scores [with 1, with the learned number], lower is better; sl has beaten 1 in both halves of the backtest
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
cdf = lambda z: .5 * math.erfc(-z / math.sqrt(2))
nll = lambda d, s, w: -math.log(min(.9995, max(.0005, cdf((d if w else -d) / max(.5, s)))))
clip = lambda v, a, b: max(a, min(b, v))


def rows(o):
    """Every look of a finished week, with the corrections of that moment taken out: (kind, share of a look, how far into the week 0..1, points still to come of both, settled points of both, variance, results, the league's average)."""
    for l in o['L'].values():
        tn = (o.get('tn') or {}).get('pre') or {}; lv, sl = float(tn.get('match.lv') or 1), float(tn.get('match.sl') or 1)
        P = [x / lv for g in l.values() if g.get('pre') for x in g['pre'][:2] if x > 60]; av = sum(P) / len(P) if P else 0
        for g in l.values():
            r = g.get('r')
            if not r:
                continue
            L = ([('pre', 1., g['pre'])] if g.get('pre') else []) + [(d, 1 / len(g['mid']), x) for d, x in (g.get('mid') or {}).items()]
            for k, sh, x in L:
                u = 0. if k == 'pre' else clip(o['D'].get(k, 0) / 60, 0, 1); t = (o.get('tn') or {}).get(k) or {}
                lv, sd, sd1 = (float(t.get('match.' + n) or 1) for n in ('lv', 'sd', 'sd1'))
                p = (x[6] or 0, x[7] or 0); v = (x[2] + x[3]) / (sd * (1 - u) + sd1 * u) ** 2
                if min(x[0], x[1]) < 40:   # empty teams
                    continue
                m = [(a - b) / lv for a, b in zip(x[:2], p)]
                if k == 'pre':
                    m = [av + (a - av) / sl for a in m]
                yield 'pre' if k == 'pre' else 'mid', sh, u, m, p, v, r, av


def mark(M, o):
    """One finished week -> evidence. First the numbers in M are scored on it, then they learn from it."""
    T = {'pre': [0., 0., 0.], 'mid': [0., 0., 0.]}; C = {'sd': [0.] * 17, 'sd1': [0.] * 17}; N = {'sd': 0., 'sd1': 0.}; S = {k: [0., 0.] for k in START}; now = M['v']; Q = [0., 0., 0.]
    for kind, sh, u, m, p, v, r, av in rows(o):
        rest = r[0] + r[1] - p[0] - p[1]; q = m[0] + m[1]; s = math.sqrt(max(v, .25)); w = r[0] > r[1]; t = T[kind]
        t[0] += sh * rest; t[1] += sh * q; t[2] += sh
        for i, lv in enumerate((1., now['lv'])):   # totals: missed by how much, in standard deviations
            S['lv'][i] += sh * min(9., (rest - lv * q) ** 2 / max(v, 9.))
        if v <= 9 or r[0] == r[1]:
            continue
        if kind == 'pre':   # spreads: the slope of what happened on what was said
            d, e = m[0] - m[1], clip(r[0] - r[1], m[0] - m[1] - 4 * s, m[0] - m[1] + 4 * s); Q[0] += d * e / v; Q[1] += d * d / v; Q[2] += 1
            for i, f in enumerate((1., now['sl'])):
                S['sl'][i] += min(16., (e - f * d) ** 2 / v)
        elif u < .5:
            continue
        k = 'sd' if kind == 'pre' else 'sd1'; d = p[0] - p[1] + (m[0] - m[1]) * now['lv'] * (now['sl'] if kind == 'pre' else 1); N[k] += sh
        for i, f in enumerate(GRID):
            C[k][i] += sh * nll(d, s * (f if k == 'sd' else now['sd'] * (1 - u) + f * u), w)
        for i, f in enumerate((1., now[k])):
            S[k][i] += sh * nll(d, s * (f if k == 'sd' else (now['sd'] if i else 1.) * (1 - u) + f * u), w)
    n = T['pre'][2] + T['mid'][2]
    if n < 60:
        return None
    # level: before the week and during it, half and half where both are there
    lr = [(math.log(t[0] / t[1]), t[2]) for t in T.values() if t[2] > 40 and t[1] > 0]
    out = {'n': [round(T['pre'][2]), round(T['mid'][2])]}
    for k in START:   # older weeks fade
        M['e'][k][1] *= FADE; M['sc'][k] = [x * FADE for x in M['sc'][k]]
        M['e'][k][0] = [x * FADE for x in M['e'][k][0]] if k in ('sd', 'sd1') else M['e'][k][0] * FADE
    if lr:
        wt = min(1., sum(b for _, b in lr) / FULL); y = clip(sum(a * b for a, b in lr) / sum(b for _, b in lr), -.12, .12); M['e']['lv'][0] += wt * y; M['e']['lv'][1] += wt; out['lv'] = round(math.exp(y), 4)
        M['sc']['lv'] = [a + wt * b / max(1e-9, sum(t[2] for t in T.values())) for a, b in zip(M['sc']['lv'], S['lv'])]
    if Q[2] > 60 and Q[1] > 0:
        wt = min(1., Q[2] / FULL); y = clip(Q[0] / Q[1], .6, 1.3); M['e']['sl'][0] += wt * y; M['e']['sl'][1] += wt; out['sl'] = round(y, 3); M['sc']['sl'] = [a + wt * x / Q[2] for a, x in zip(M['sc']['sl'], S['sl'])]
    for k in ('sd', 'sd1'):
        if N[k] > 60:
            wt = min(1., N[k] / FULL); c = [x / N[k] for x in C[k]]; b = min(c); M['e'][k][0] = [x + wt * (y - b) for x, y in zip(M['e'][k][0], c)]; M['e'][k][1] += wt
            M['sc'][k] = [a + wt * x / N[k] for a, x in zip(M['sc'][k], S[k])]; out[k] = GRID[c.index(b)]
    learn(M)
    return out


def best(c):
    """The lowest point of a curve over GRID, between the steps."""
    i = clip(c.index(min(c)), 1, len(c) - 2); a, b, d = c[i - 1], c[i], c[i + 1]; q = a - 2 * b + d
    return GRID[i] + (.05 * .5 * (a - d) / q if q > 1e-12 else 0)


def learn(M, first=False):
    for k in START:
        lo, hi = KEYS['match.' + k][1:]
        y, n = M['e'][k]
        if k == 'lv':
            v = math.exp((START[k] * SEED[k] + y) / (START[k] + n))
        elif k == 'sl':
            v = (START[k] * SEED[k] + y) / (START[k] + n)
        else:
            v = best([START[k] * a + b for a, b in zip(SEED[k], y)])
        M['v'][k] = round(clip(v if first else clip(v, M['v'][k] - MOVE[k], M['v'][k] + MOVE[k]), lo, hi), 4)


def fresh():
    M = {'v': {k: 1. for k in START}, 'e': {'lv': [0., 0.], 'sl': [0., 0.], 'sd': [[0.] * 17, 0.], 'sd1': [[0.] * 17, 0.]}, 'sc': {k: list(v) for k, v in SEED['sc'].items()}, 'done': [], 'log': []}
    learn(M, True)
    return M


def used(M):
    """A number that did not beat 1 on weeks it had not seen stays out."""
    return {'match.' + k: (M['v'][k] if M['sc'][k][1] < M['sc'][k][0] else 1.) for k in START}


def due(W, S, now):
    """What sharp.js should do now: 'pre' in the last hour before the week's first tip, 'mid' once every morning, 'post' when a week is over, else ''."""
    def rd(n):
        try:
            return json.load(open(W + n))
        except Exception:
            return {}
    wk = S.get('wk') or 0; G = [g for g in S.get('G', {}).values()]; me = rd(f'sharp_{wk}.json'); at = me.get('at', 0) if me.get('wk') == wk else 0
    wkg = [g for g in G if (g.get('w') or wk) == wk and g['t'] > now - 8 * 86400]
    # the schedule in sleeper.json holds this week and the next one: the week begins with the first game after a day and a half without the one before
    T = sorted(g['t'] for g in wkg); D = me.get('D') or {}
    for w in (wk - 1, wk - 2):
        o = rd(f'sharp_{w}.json')
        if o.get('L') and not o.get('done') and now - o.get('at', 0) > 5400:
            return 'post'
    nxt = [t for t in T if t > now]
    if nxt and 240 < nxt[0] - now < 3300 and first(T, nxt[0]) and now - at > 1500:
        return 'pre'
    lt = time.gmtime(now - 5 * 3600); live = any(-600 < now - g['t'] < 3 * 3600 and g['s'] != 2 for g in G)
    if 4 <= lt.tm_hour < 12 and not live and time.strftime('%Y-%m-%d', lt) not in D and T and not (nxt and first(T, nxt[0])):
        return 'mid'
    return ''


def first(T, t):
    """Is t the first tip of a Sleeper week? Those begin on Mondays."""
    x = time.gmtime(t - 5 * 3600); m = t - 5 * 3600 - (x.tm_wday * 86400 + x.tm_hour * 3600 + x.tm_min * 60 + x.tm_sec) + 5 * 3600
    return not any(m <= y < t for y in T)


def start(c, what):
    """The phone that looks: a process of its own, nobody waits for it."""
    js, lk = HERE + 'sharp.js', c.W + 'sharp.run'
    if os.environ.get('NBA_SHARP') == '0' or not os.path.exists(js) or os.path.exists(lk) and c.now - os.path.getmtime(lk) < 480:
        return ''
    open(lk, 'w').write(what)
    subprocess.Popen(['timeout', '420', 'node', js, c.W, HERE + 'leagues.json', what], stdout=open(c.W + 'sharp.txt', 'w'), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
    return what


def run(c):
    M = c.load('g_match.json', None)
    if not isinstance(M, dict) or 'e' not in M:
        M = fresh()
    said, wk = '', (c.S or {}).get('wk') or 0
    for w in (wk - 2, wk - 1, wk):
        key = f"{(c.S or {}).get('y')}-{w}"; o = c.load(f'sharp_{w}.json', None) if w > 0 and key not in M['done'] else None
        if isinstance(o, dict) and o.get('done') and o.get('L'):
            try:
                e = mark(M, o)
            except Exception as x:
                e = {'error': str(x)[:60]}
            M['done'] = (M['done'] + [key])[-12:]; M['log'] = (M['log'] + [[key, e, dict(M['v'])]])[-30:]; said = f' week {w} marked {e}'
    try:
        what = due(c.W, c.S or {}, c.now); what = what and start(c, what)
    except Exception as x:
        what = 'not started: ' + str(x)[:50]
    c.save('g_match.json', M); u = used(M)
    return u, 'match: ' + ', '.join(f"{k} {v:.3f}" for k, v in u.items()) + said + (f' [{what}]' if what else '')
