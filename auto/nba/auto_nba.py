"""Every public NBA number in one small file, nba.json, for the app at fantasylines.github.io.

python3 -I auto_nba.py books    every sportsbook's player props and game lines, today and tomorrow (bp.js, two to four minutes)
python3 -I auto_nba.py lines    the live game lines only (ten seconds)
python3 -I auto_nba.py quick    everything else and the new nba.json: scores, exchanges, injuries, projections; marks finished games
python3 -I auto_nba.py full     books, then quick

nba.json: {at, wk, src, P: {player id: {r: [ratio to Sleeper's projection per stat], g: {game id: [mean per stat]}, l: {game id: {stat: [line, chance over, sources]}},
           i: [chance next game, chance later, words, back date, source], lv: {game id: [rest of the game per stat]}}}, G: {game id: {...}}}
Only numbers a visitor could read on the sources' own pages. Written for basketball leagues of any scoring: no fantasy points in here.
"""
import concurrent.futures as cf, datetime as dt, gzip, html, importlib, json, math, os, re, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo
W = os.environ.get('NBA_W', '/tmp/nba_pull/')
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
sys.path.insert(0, HERE)
try:
    import pricers as PZ   # the twenty pricing seats; without them the blend goes on alone
except Exception as e:
    PZ = None; print('pricers:', type(e).__name__, str(e)[:100])
import injury as IJ   # what an injury note is worth, and how to read them
import g_injury as GI   # what each mark (reason, games missed, second night ...) adds, learned every night
try:
    import g_props as GP   # the numbers of the props side that grade themselves
except Exception as e:
    GP = None; print('g_props:', type(e).__name__, str(e)[:100])
TN = {}   # tune.json: every number the graders (g_*.py) have in use
tn = lambda k, d: TN.get(k, d)
ET = ZoneInfo('America/New_York')
SL, KA = 'https://api.sleeper.app/', 'https://api.elections.kalshi.com/trade-api/v2/'
STATS = ('pts', 'reb', 'ast', 'tpm', 'stl', 'blk', 'to', 'dd')
MK = {'points': 'pts', 'rebounds': 'reb', 'assists': 'ast', 'threes': 'tpm', 'steals': 'stl', 'blocks': 'blk', 'points-assists-rebounds': 'pra', 'double-double': 'dd'}
KS = {'KXNBAPTS': 'pts', 'KXNBAREB': 'reb', 'KXNBAAST': 'ast', 'KXNBA3PT': 'tpm', 'KXNBASTL': 'stl', 'KXNBABLK': 'blk'}
KX = ('KXNBATEAMTOTAL', 'KXNBASPREAD', 'KXNBATOTAL', 'KXNBAPRA', 'KXNBA2D')
# spread of one game around its mean: a*m + b*m*m, fitted on 1,900 closing lines from December 2026
PHI = {'pts': (1., .155), 'reb': (1., .06), 'ast': (1., .035), 'tpm': (1., .03), 'stl': (1., .08), 'blk': (1., .15), 'pra': (1., .10),
       'pts*': (3.47, 0.), 'reb*': (1.42, 0.), 'ast*': (1.17, 0.), 'tpm*': (1.07, .057), 'stl*': (1.28, 0.), 'blk*': (1.07, 0.)}   # with a star: what is left of a running game
PICKEM = {'PrizePicks': .25, 'OG': .4, 'Underdog': .6, 'Betr': .6, 'Fliff': .7, 'Sleeper': .8}   # sites that don't move their price as often as their line
WM = .87   # weight of the books when at least four of them have a line (1,833 closing lines from December 2026, seed.json); the rest is shared by the projections


def get(url, limit=20, js=True, ua='Mozilla/5.0'):
    q = urllib.request.Request(url, headers={'User-Agent': ua, 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(q, timeout=limit) as r:
        b = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            b = gzip.decompress(b)
    t = b.decode('utf-8', 'replace')
    return json.loads(t) if js else t


def nk(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('-', ' ')
    return ' '.join(w for w in re.sub(r'[^a-z ]', '', s).split() if w not in ('jr', 'sr', 'ii', 'iii', 'iv'))


def first_():
    """What the backtests of 12/30/2026 found, until the graders have written their own tune.json."""
    return json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/tune_start.json'))


def load(n, d=None):
    try:
        return json.load(open(W + n))
    except Exception:
        return {} if d is None else d


def save(n, o):
    json.dump(o, open(W + n + '.tmp', 'w'), separators=(',', ':'))
    os.replace(W + n + '.tmp', W + n)


# ---------- numbers ----------
def var(m, k):
    """How far one game lands from its mean, squared: a*m + b*m*m, plus a fixed part c for whoever has at least H of it (learned every night, g_props.py)."""
    a, b = PHI[k]
    c = tn(f'phi_{k}_c', 0.)
    a, b = tn(f'phi_{k}_a', a), tn(f'phi_{k}_b', b)
    return a * m + b * m * m + (c * min(1., m / GP.H[k]) if c and GP else 0.)


bw = lambda b: tn('bk_' + b, PICKEM.get(b, 1.))   # weight of a book


def over(m, line, k, rest=None):
    """P(more than `line`) with mean m; rest = share of the game still to come (live)."""
    v = var(m, k)
    if k in ('pts', 'pra') and m > 7:
        return .5 * math.erfc((math.floor(line) + .5 - m) / math.sqrt(2 * v))
    if v > m * 1.001:
        r = m * m / (v - m); p = r / (r + m); q = p ** r; f = lambda n: (r + n) / (n + 1) * (1 - p)
    else:
        q = math.exp(-m); f = lambda n: m / (n + 1)
    t = n = 0
    while n <= line:
        t += q; q *= f(n); n += 1
    return max(1e-9, 1 - t)


def mean(line, p, k):
    lo, hi = .01, line * 3 + 6
    for _ in range(34):
        m = (lo + hi) / 2
        if over(m, line, k) < p:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


im = lambda o: 100 / (o + 100) if o > 0 else -o / (100 - o)


def ladder(rows, k, have=0):
    """One mean from '10+', '15+', '20+' prices: rows [(needed more than, chance, width)]; have = what he already has."""
    R = [(l - have, min(.985, max(.015, p)), w) for l, p, w in rows if l - have >= 0 and w <= .16]
    R = [(l, p, w) for l, p, w in R if .04 < p < .96] or []
    if not R:
        return None
    s = t = 0
    for l, p, w in R:
        z = (p * (1 - p)) / (w + .02)   # tight prices near a coin flip say the most
        s += z * mean(l, p, k); t += z
    return s / t, max(1, len(R))


# ---------- the readers ----------
def sleeper():
    st = get(SL + 'v1/state/nba')
    w = st.get('display_week') or st.get('week') or 0
    y = st['season']
    if st.get('season_type') != 'regular' or not w:
        return None
    J = {'wk': w, 'y': y, 'G': {}, 'pr': {}, 'P': {}, 'at': int(time.time())}
    urls = [f'{SL}{a}/nba/{"regular/" if a == "scores" else ""}{y}/{x}' + ('' if a == 'scores' else f'?season_type=regular&t={int(time.time() // 240)}') for x in (w, w + 1) for a in ('scores', 'projections')]
    with cf.ThreadPoolExecutor(4) as ex:
        R = list(ex.map(lambda u: (get(u) if 'scores' in u else get(u)), urls))
    games(J, R[0] + R[2])
    for x in R[1] + R[3]:
        s, p = x.get('stats') or {}, x['player']
        i = x['player_id']
        J['P'][i] = [nk(f"{p.get('first_name') or ''} {p.get('last_name') or ''}"), p.get('team') or x.get('team') or '', p.get('injury_status') or '', p.get('injury_body_part') or '', p.get('position') or '', f"{p.get('first_name') or ''} {p.get('last_name') or ''}"]
        if s.get('pts', 0) > 0 or s.get('reb', 0) > 0:
            J['pr'].setdefault(i, {})[x['game_id']] = [round(s.get(k, 0), 3) for k in STATS]
    return J


def games(J, L):
    for x in L:
        m = x.get('metadata') or {}
        if not m.get('home_team') or re.search('postponed|cancel', x['status'], re.I):
            continue
        q, c = m.get('quarter_num') or 0, str(m.get('clock') or '12:00').split(':')
        s = 2 if x['status'] == 'complete' else 0 if x['status'] == 'pre_game' or not q and x['status'] != 'in_game' else 1
        try:
            c = float(c[0]) + (float(c[1]) / 60 if len(c) > 1 else 0)
        except ValueError:
            c = 6
        left = [1, max(.005, c / 48) if q > 4 else max(.02, ((4 - max(q, 1)) * 12 + c) / 48), 0][s]
        J['G'][x['game_id']] = {'t': x['start_time'] / 1000, 'd': x['date'], 's': s, 'l': round(left, 3), 'a': m['away_team']['team'], 'h': m['home_team']['team'], 'sc': [m['away_team'].get('points') or 0, m['home_team'].get('points') or 0]}


def cbs(wk, y):
    """Per-game numbers from CBS Sports' own weekly projections: {key name: [team or '', per stat]}; the site counts its weeks one ahead of Sleeper's."""
    def one(a):
        pos, w, pg = a
        try:
            t = get(f'https://www.cbssports.com/fantasy/basketball/stats/{pos}/{y}/{w}/projections/' + (f'?page={pg}' if pg > 1 else ''), 40, False)
        except Exception:
            return a, []
        tb = t[t.find('<table'):t.rfind('</table>')]
        hd = [re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', x)).strip().split(' ')[0].lower() for x in re.findall(r'<th[^>]*>(.*?)</th>', tb, re.S)]
        out = []
        for r in re.findall(r'<tr[^>]*>(.*?)</tr>', tb, re.S):
            c = [re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', x))).strip() for x in re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)]
            n = re.search(r'CellPlayerName--long.*?<a[^>]*>(.*?)</a>', r, re.S)
            tm = re.search(r'CellPlayerName-team[^>]*>\s*([A-Z]+)', r)
            if n and len(c) >= len(hd):
                d = dict(zip(hd, c))
                try:
                    f = lambda k: float((d.get(k) or '0').replace('—', '0').replace(',', ''))
                    g = f('gp')
                    if g > 0:
                        out.append((nk(html.unescape(n[1])), tm[1] if tm else '', [round(f(k) / g, 3) for k in ('pts', 'reb', 'ast', '3pm', 'stl', 'blk', 'to')] + [None], g))
                except ValueError:
                    pass
        return a, out
    O = {}
    with cf.ThreadPoolExecutor(6) as ex:
        for (pos, w, pg), rows in ex.map(one, [(p, w, g) for w in (wk + 1, wk + 2, 'restofseason') for p in 'GFC' for g in (1,)]):
            for n, tm, v, g in rows:
                O.setdefault(str(w), {}).setdefault(n, [tm, v])
    return O


LUW = {'pts': .1, 'reb': .4, 'ast': .1, 'stl': .25, 'blk': .15}   # what Lineups.com's projection counts next to Sleeper's and CBS's: 60 players against the books' numbers of 12/30; grade() moves it with every game


def lineups_com():
    """Lineups.com's projection for each player of today's games, from its public page: {'L': {key name: [team, opponent, per stat]}}. A failed look keeps the last one and waits as long as a good one."""
    old, now = load('lu.json'), int(time.time())
    try:
        t = get('https://www.lineups.com/nba/nba-fantasy-basketball-projections/', 25, False, 'lines-reader/1.0')
        m = re.search(r'<script type="application/json" data-sdw-ssr-state class="sc-sports-projections"[^>]*>(.*?)</script>', t, re.S)
        L, ab = {}, {'NO': 'NOP', 'NY': 'NYK', 'GS': 'GSW', 'SA': 'SAS', 'PHO': 'PHX', 'WSH': 'WAS', 'UTAH': 'UTA'}
        for p in json.loads(m[1])['data']['players']:
            q = p['raw']
            try:
                L[nk(p['name'])] = [ab.get(p['team'], p['team']), ab.get(p['opponent'], p['opponent']), {k: round(float(q[n]), 2) for k, n in (('pts', 'points'), ('reb', 'rebounds'), ('ast', 'assists'), ('stl', 'steals'), ('blk', 'blocks'))}]
            except (KeyError, TypeError, ValueError):
                pass
        if len(L) < 15:
            raise ValueError(f'{len(L)} players')
        return {'at': now, 'L': L}
    except Exception as e:
        return {'at': old.get('at', 0), 'L': old.get('L', {}), 'err': f'{type(e).__name__} {str(e)[:60]}'}


BOOKMAX = '170000'


def bp(date, markets, ms=BOOKMAX):
    r = subprocess.run(['timeout', str(int(ms) // 1000 + 40), 'node', HERE + 'bp.js', date, *markets], capture_output=True, text=True, env={**os.environ, 'MAXMS': ms})
    if r.returncode:
        raise RuntimeError('bp.js: ' + r.stderr[-120:])
    return json.loads(r.stdout)


SK = {'points': 'pts', 'rebounds': 'reb', 'assists': 'ast', 'threes_made': 'tpm', 'steals': 'stl', 'blocks': 'blk', 'pts_reb_ast': 'pra', 'double_double': 'dd'}


def sleeper_lines():
    """Sleeper's own lines, read again with every look: {'L': {player|game: {stat: [mean, line, chance]}}, 'H': the last quarter of an hour [[time, {player|game|stat: mean}]]}"""
    L, now = {}, int(time.time())
    for x in get(f'{SL}lines/available?sports[]=nba&t={now // 20}', 12):
        k = SK.get(x.get('wager_type'))
        if not k or x.get('line_type') != 'normal' or x.get('season_type') != 'regular':
            continue
        o = {y['outcome']: y for y in x.get('options') or []}
        try:
            ln, a, b = float(o['over']['outcome_value']), 1 / float(o['over']['payout_multiplier']), 1 / float(o['under']['payout_multiplier'])
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
        q = a / (a + b)
        L.setdefault(f"{x['subject_id']}|{x['game_id']}", {})[k] = [round(q if k == 'dd' else mean(ln, q, k), 3), ln, round(q, 4)]
    H = [h for h in load('sl.json').get('H', []) if h[0] > now - 1500]
    if L and (not H or now - H[-1][0] > 110):
        H.append([now, {f'{i}|{k}': v[0] for i, d in L.items() for k, v in d.items()}])
    return {'at': now, 'L': L, 'H': H} if L else None


def kalshi(series):
    def one(s):
        out, cur = [], ''
        for _ in range(4):
            u = f'{KA}markets?series_ticker={s}&status=open&limit=1000' + (f'&cursor={cur}' if cur else '')
            try:
                j = get(u)
            except urllib.error.HTTPError as e:   # too many at once: wait and ask once more
                if e.code != 429:
                    raise
                time.sleep(2.5); j = get(u)
            out += j['markets']; cur = j.get('cursor'); time.sleep(.12)
            if not cur:
                break
        return s, out
    O = {}
    with cf.ThreadPoolExecutor(3) as ex:
        for s, L in ex.map(one, series):
            for m in L:
                b, a = float(m.get('yes_bid_dollars') or 0), float(m.get('yes_ask_dollars') or 0)
                if a <= 0 or a > 1 or b <= 0 or m.get('floor_strike') is None and s != 'KXNBAGAME':
                    continue
                O.setdefault(s, []).append([m['ticker'], m['event_ticker'].split('-')[1], (m.get('no_sub_title') or '').rsplit(':', 1)[0], m.get('floor_strike'), (a + b) / 2, a - b])
    return O


MON = {m: i + 1 for i, m in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split())}
DAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def day(m, d, now):
    x = dt.date(now.year, MON[m[:3]], int(d))
    return (x if (x - now.date()).days > -150 else x.replace(year=x.year + 1)).isoformat()


# what a note says about his next game, first match wins
WORDS = [(p, re.compile(r, re.I)) for p, r in (
    (0., r"\b(?:out for (?:the )?(?:season|year)|season-ending|will miss the (?:rest|remainder) of the season)\b"),
    (.02, r"\b(?:won't (?:play|suit up|return)|will not (?:play|return|suit up)|ruled out|remains? out|(?:sitting|sits) out|will (?:miss|sit)|out (?:for )?(?:again )?(?:mon|tues|wednes|thurs|fri|satur|sun)day|not playing|resting|will rest|sidelined (?:again )?(?:mon|tues|wednes|thurs|fri|satur|sun)day|held out|listed as out|expected to miss|set to miss|to miss)\b"),
    (.15, r"\b(?:doubtful|unlikely to play|unlikely (?:for|to))\b"),
    (.55, r"\b(?:game-time (?:call|decision)|questionable|iffy|uncertain|could (?:miss|return|play)|up in the air)\b"),
    (.93, r"\b(?:probable|expected to play|likely to play|on track to|should play|trending toward|set to (?:play|return)|expects to)\b"),
    (.98, r"\b(?:will play|cleared|good to go|available (?:to play|(?:for )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)|not on (?:the )?injury report|off (?:the )?injury report|will (?:return|start|suit up)|is starting|(?:officially|deemed) available|returns? (?:to action|mon|tues|wednes|thurs|fri|satur|sun))"))]


def notes(S, now):
    """RotoWire's and FantasyPros' notes about every player, by way of Sleeper's app, with the minute they came out: {player id: [[source, kind, day it speaks about, unix time, weeks, body part]]}.
    Whoever plays within 40 hours is looked up every time (one second for 300 players), everybody else every ten minutes."""
    H, t0 = load('notes.json'), now.timestamp()
    if H.get('v') != 2:
        H = {'v': 2, 'all': 0, 'P': {}}
    soon = {t for x in S['G'].values() if x['s'] == 0 and x['t'] < t0 + 40 * 3600 for t in (x['a'], x['h'])}
    full = t0 - H['all'] > 600
    ids = [i for i, p in S['P'].items() if i in S['pr'] or p[2] or i in H['P']]
    if not full:
        ids = [i for i in ids if S['P'].get(i, ['', ''])[1] in soon]
    n = 40 if not H['P'] else 12 if full else 4

    def one(b):
        q = 'query n { ' + ' '.join(f'p{i}: get_player_news(sport: "nba", player_id: "{i}", limit: {n}){{ metadata published source }}' for i in b) + ' }'
        return (get(SL + 'graphql?' + urllib.parse.urlencode({'query': q}), 15).get('data') or {}).items()
    got = 0
    with cf.ThreadPoolExecutor(4) as ex:
        for D in ex.map(one, [ids[a:a + 20] for a in range(0, len(ids), 20)]):
            for k, L in D:
                got += 1
                R = {(r[0], r[3]): r for r in H['P'].get(k[1:], [])}
                for x in L or []:
                    m, t, src = x.get('metadata') or {}, int(x['published'] / 1000), {'rotowire': 'RotoWire', 'fantasy_pros': 'FantasyPros'}.get(x['source'], str(x['source']).title())
                    head, text = m.get('title') or '', m.get('description') or ''
                    if t < t0 - 120 * 86400 or (src, t) in R:
                        continue
                    kind, d, w = IJ.read(head.split(' - ', 1)[-1] if src == 'RotoWire' else head, text, t)
                    part = re.search(r'\(([a-z][a-z /-]{2,24})\)', text) or re.search(r'\(([a-z][a-z /-]{2,24})\)', head)
                    if kind and kind != 'gl' and (t > t0 - 9 * 86400 or kind in ('weeks', 'season', 'a')):
                        R[(src, t)] = [src, kind, d, t, w, part[1] if part else '']
                H['P'][k[1:]] = sorted(R.values(), key=lambda r: r[3])[-14:]
    if got < len(ids) * .8:
        raise RuntimeError(f'only {got} of {len(ids)} players')
    H['P'] = {i: L for i, L in H['P'].items() if L}
    if full:
        H['all'] = t0
    save('notes.json', H)
    return H['P']


def official(S, now):
    """The NBA's own injury report: {'at', 'T': {'day|team': since}, 'R': {'name|day': [status, since, reason]}}. A new PDF comes out every 15 minutes."""
    H, t = load('off.json'), now.timestamp()
    if H.get('at') == int(t // 900) * 900:
        return H
    try:
        import pypdf  # noqa
    except ImportError:   # GitHub's machine doesn't have it
        d = '/tmp/pydf'
        if d not in sys.path:
            sys.path.insert(0, d)
        if not os.path.exists(d + '/pypdf'):
            subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '--target', d, 'pypdf==7.4.2'], timeout=60, capture_output=True)
            importlib.invalidate_caches()
    names = {p[0] for p in S['P'].values()}
    for a in range(3):
        q = t - 900 * a
        if H.get('at', 0) >= int(q // 900) * 900:
            return H
        try:
            b = urllib.request.urlopen(urllib.request.Request(IJ.report_url(q), headers={'User-Agent': 'Mozilla/5.0'}), timeout=12).read()
            break
        except urllib.error.HTTPError as e:   # 403: not out yet
            if e.code not in (403, 404) or a == 2:
                raise
    R, T = IJ.report(b, names, nk)
    if not T:
        raise RuntimeError('empty report')
    at = int(q // 900) * 900; old = H.get('R', {}); N = {}
    for n, s, d, why in R:
        o = old.get(f'{n}|{d}')
        N[f'{n}|{d}'] = [s, o[1] if o and o[0] == s else at, why]
    H = {'at': at, 'T': {f'{d}|{t}': H.get('T', {}).get(f'{d}|{t}', at) for d, t in T}, 'R': N}
    save('off.json', H)
    return H


def writers(S, now):
    """Reporters and news accounts on Bluesky, read once a minute: {player id: [[source, kind, day, unix time, 0, '']]}, kept for two days."""
    H, t0 = load('bsky.json'), now.timestamp()
    if t0 - H.get('at', 0) < 55:
        return H['P']
    full, last = {}, {}
    for i, p in S['P'].items():
        full.setdefault(p[0], i)
    for tm in set(IJ.WRITERS.values()) - {''}:
        L = [(p[0].split(), i) for i, p in S['P'].items() if p[1] == tm and p[0]]
        c = {}
        for w, i in L:
            c.setdefault(w[-1], []).append(i)
            if len(w) > 1 and len(w[0]) > 4:
                c.setdefault(w[0], []).append(i)
        last[tm] = {k: v[0] for k, v in c.items() if len(v) == 1 and len(k) > 2}

    def one(h):
        r = get(f'https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor={h}.bsky.social&limit={30 if not H else 8}&filter=posts_no_replies', 12)
        o = []
        for x in r.get('feed', []):
            if not x.get('reason'):
                t = dt.datetime.fromisoformat(re.sub(r'\.\d+', '', x['post']['indexedAt']).replace('Z', '+00:00')).timestamp()
                if t > t0 - 2 * 86400:
                    o += [(i, [h, k, d, int(t), 0, '']) for i, k, d in IJ.post(x['post']['record'].get('text') or '', t, nk, full, last.get(IJ.WRITERS[h], {}))]
        return o
    P, bad = H.get('P', {}), 0
    with cf.ThreadPoolExecutor(8) as ex:
        for f in [ex.submit(one, h) for h in IJ.WRITERS]:
            try:
                for i, r in f.result():
                    L = P.setdefault(i, [])
                    if not any(y[0] == r[0] and y[3] == r[3] for y in L):
                        L.append(r)
            except Exception:
                bad += 1
    if bad > len(IJ.WRITERS) / 2:
        raise RuntimeError(f'{bad} accounts failed')
    P = {i: v for i, L in P.items() for v in [sorted((r for r in L if r[3] > t0 - 2 * 86400), key=lambda r: r[3])] if v}
    save('bsky.json', {'at': t0, 'P': P})
    return P


def injuries(now, S):
    """P: {key name: [[source, chance for the next game or None, back on (date) or '', words, unix time]]}, N: {player id: the notes in order of time}"""
    O, ok = {}, []
    add = lambda n, *r: O.setdefault(nk(n), []).append(list(r))

    def page():
        t = get('https://www.cbssports.com/nba/injuries/', 20, False)
        for n, _, d, part, say in re.findall(r'CellPlayerName--long.*?<a[^>]*>(.*?)</a>.*?TableBase-bodyTd[^>]*>\s*(.*?)\s*</td>.*?CellGameDate">\s*(.*?)\s*</span>.*?<td[^>]*>\s*(.*?)\s*</td>.*?<td[^>]*>\s*(.*?)\s*</td>', t, re.S):
            b = re.search(r'until at least ([A-Z][a-z]{2})[a-z]* (\d+)', say); u = re.search(r'([A-Z][a-z]{2}) (\d+)', d)
            at = dt.datetime.fromisoformat(day(u[1], u[2], now)).replace(hour=12, tzinfo=ET).timestamp() if u else 0
            p = 0. if 'season' in say.lower() else .02 if b or re.search(r'\bout\b', say, re.I) else .15 if 'oubtful' in say else .9 if 'robable' in say else .55
            at = min(at, now.timestamp() - 3600)
            add(html.unescape(n), 'CBS Sports', p, '2099-01-01' if 'season' in say.lower() else day(b[1], b[2], now) if b else '', part.lower(), at)
        ok.append('CBS Sports')

    def espn():
        for t in get('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries', 15)['injuries']:
            for x in t['injuries']:
                s, d = x.get('status', ''), x.get('details') or {}
                at = dt.datetime.fromisoformat(x['date'].replace('Z', '+00:00')).timestamp()
                say = x.get('shortComment') or ''
                p = .02 if s == 'Out' or 'uspen' in s else .15 if s == 'Doubtful' else .55
                h = next((q for q, r in WORDS if r.search(say)), None)
                add(x['athlete']['displayName'], 'ESPN', p if s != 'Day-To-Day' or h is None else h, d.get('returnDate') or '', (d.get('type') or '').lower(), at)
                k, on, wk = IJ.read(say, '', at)
                if k and k != 'gl':
                    say_.append((nk(x['athlete']['displayName']), ['ESPN', k, on, int(at), wk, (d.get('type') or '').lower()]))
        ok.append('ESPN')

    def wire():
        for pg in (1, 2, 3):
            j = get(f'https://www.cbssports.com/fantasy/basketball/players/news/all/both/content/xhr/?page={pg}', 15)
            t = re.sub(r'\s+', ' ', re.sub('<[^>]+>', '|', (j.get('loadMore') or {}).get('html') or ''))
            for ago, u, who, head, body in re.findall(r"\|\s*(\d+)([MHD]) ago\s*\|[|\s]*[^|:]{3,30}'s? ([^|:]+): ([^|]+)\|(.{0,900}?)(?=\|\s*\d+[MHD] ago|$)", t):
                at = now.timestamp() - int(ago) * {'M': 60, 'H': 3600, 'D': 86400}[u]
                p = next((q for q, r in WORDS if r.search(head)), None)
                if p is not None and at > now.timestamp() - 40 * 3600:
                    dd = next((k for k, y in enumerate(DAYS) if y.lower() in head.lower()), None)   # the day the note is about
                    on = dt.datetime.fromtimestamp(at - 4 * 3600, ET).date()
                    if dd is not None:
                        on += dt.timedelta(days=(dd - on.weekday()) % 7)
                    if re.search(r'\breturn\b', head, re.I) and p < .9 and dd is None or re.search(r"won't return", head, re.I):
                        p, on = .5, None   # left a game hurt: nobody knows yet about the next one
                    add(html.unescape(who), 'RotoWire', p, '', html.unescape(head)[:60], at, on.isoformat() if on and dd is not None else '')
        ok.append('RotoWire')

    def sleepers():
        N.update({i: list(L) for i, L in notes(S, now).items()})
        ok.extend(('RotoWire', 'FantasyPros'))

    def nba():
        OF.update(official(S, now)); ok.append('NBA report')

    def sky():
        BS.update(writers(S, now)); ok.append('Bluesky')

    def nbc():
        """NBC Sports' player news (Rotoworld), read every five minutes: a second desk of writers next to RotoWire's."""
        H = load('nbc.json')
        if now.timestamp() - H.get('at', 0) > 290:
            L = {tuple(r[:2]): r for r in H.get('L', []) if r[2] > now.timestamp() - 4 * 86400}
            page_ = ''
            for k in range(1, 2 if L else 5):   # the newest ten; after a break the forty before them too, ten seconds apart as their robots.txt asks
                time.sleep(10 if k > 1 else 0); page_ += get('https://www.nbcsports.com/fantasy/basketball/player-news' + (f'?p={k}' if k > 1 else ''), 25, False)
            for b in page_.split('<div class="PlayerNewsPost"')[1:]:
                g = lambda c: (lambda m: re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', ' ', m[1]))).strip() if m else '')(re.search(rf'class="PlayerNewsPost-{c}"[^>]*>(.*?)(?=</div>|</h3>|</span>)', b, re.S))
                d = re.search(r'PlayerNewsPost-date"[^>]*data-date="([^"]+)"', b); n, h = f"{g('firstName')} {g('lastName')}", g('headline')
                if d and h and g('lastName'):
                    at = dt.datetime.fromisoformat(d[1].replace('Z', '+00:00')).timestamp(); L[n, h] = [n, h, int(at), g('type')]
            H = {'at': now.timestamp(), 'L': sorted(L.values(), key=lambda r: r[2])[-150:]}; save('nbc.json', H)
        for n, h, at, more in H['L']:
            k, on, wk = IJ.read(h, '', at)   # only the headline: the text under it tells about other games and other players
            if not k and more == 'Injury' and re.search(r'\b(?:exited|left)\b', h):   # "exited Tuesday's win with a right arm injury"
                k = 'exit'
            if k and k != 'gl' and at > now.timestamp() - 4 * 86400:
                say_.append((nk(n), ['NBC Sports', k, on, at, wk, '']))
        ok.append('NBC Sports')

    def fives():
        """The starting fives 20 to 30 minutes before the tip (Daily NBA Lineups, 90 of 90 right in December): who starts, plays. Only for players somebody had doubts about."""
        H = load('fives.json')
        if now.timestamp() - H.get('at', 0) > 55:
            L = []
            for f in get('https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor=dailynbalineups.bsky.social&limit=30&filter=posts_no_replies', 15)['feed']:
                r = f['post']['record']; at = dt.datetime.fromisoformat(r['createdAt'].replace('Z', '+00:00')).timestamp(); alt = ' '.join(x.get('alt') or '' for x in (r.get('embed') or {}).get('images') or [])
                m = re.search(r'starting 5 against .*?PG: (.+?)\.? SG: (.+?)\.? SF: (.+?)\.? PF: (.+?)\.? C: (.+?)\.?$', alt.strip())
                if m and 'reason' not in f and at > now.timestamp() - 5 * 3600:
                    L += [[nk(x), int(at)] for x in m.groups()]
            H = {'at': now.timestamp(), 'L': L}; save('fives.json', H)
        FV.extend(H['L']); ok.append('Daily NBA Lineups')
    N, OF, BS, say_, FV = {}, {}, {}, [], []
    with cf.ThreadPoolExecutor(7) as ex:
        for f in [ex.submit(g) for g in (page, espn, sleepers, nba, sky, nbc, fives)]:
            try:
                f.result()
            except Exception as e:
                print('injuries', type(e).__name__, str(e)[:80])
    if not N:   # Sleeper's notes don't answer: RotoWire's headlines from CBS, and the last notes we have
        N = load('notes.json').get('P', {})
        try:
            wire()
        except Exception as e:
            print('injuries', type(e).__name__, str(e)[:80])
    ID = {}
    for i, p in S['P'].items():
        ID.setdefault(p[0], []).append(i)
    for n, r in say_:
        for i in ID.get(n, []) if len(ID.get(n, [])) == 1 else []:
            N.setdefault(i, []).append(r)
    for n, at in FV:
        for i in ID.get(n, []) if len(ID.get(n, [])) == 1 else []:
            if any(r[3] > at - 4 * 86400 for r in N.get(i, [])):
                N[i].append(['Daily NBA Lineups', 'a', '', at, 0, ''])
    if not OF:   # the last one we have, as long as it isn't old
        OF = load('off.json')
    for i, L in (BS or {}).items():
        p = S['P'].get(i)
        for r in L if p else []:   # a reporter is first by up to a quarter of an hour. Once the league's list of 45 minutes later doesn't say so, he was wrong or read wrong
            t = OF.get('T', {}).get(f'{r[2]}|{p[1]}')
            if r[1] == 'exit' or not t or now.timestamp() - r[3] < 2700:
                N.setdefault(i, []).append(['Bluesky', *r[1:]])
    return {'ok': sorted(ok), 'at': now.timestamp(), 'P': O, 'N': N, 'O': OF if now.timestamp() - OF.get('at', 0) < 3 * 3600 else {}}


NICK = dict(zip('hawks nets celtics hornets bulls cavaliers cavs mavericks mavs nuggets pistons warriors rockets pacers clippers lakers grizzlies heat bucks timberwolves pelicans knicks thunder magic 76ers sixers suns blazers kings spurs raptors jazz wizards'.split(),
                'ATL BKN BOS CHA CHI CLE CLE DAL DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHI PHX POR SAC SAS TOR UTA WAS'.split()))
CITY = {'atlanta': 'ATL', 'brooklyn': 'BKN', 'boston': 'BOS', 'charlotte': 'CHA', 'chicago': 'CHI', 'cleveland': 'CLE', 'dallas': 'DAL', 'denver': 'DEN', 'detroit': 'DET', 'golden state': 'GSW', 'houston': 'HOU', 'indiana': 'IND', 'la clippers': 'LAC', 'la lakers': 'LAL',
        'memphis': 'MEM', 'miami': 'MIA', 'milwaukee': 'MIL', 'minnesota': 'MIN', 'new orleans': 'NOP', 'new york': 'NYK', 'oklahoma city': 'OKC', 'orlando': 'ORL', 'philadelphia': 'PHI', 'phoenix': 'PHX', 'portland': 'POR', 'sacramento': 'SAC', 'san antonio': 'SAS', 'toronto': 'TOR', 'utah': 'UTA', 'washington': 'WAS'}


def og(dates):
    out = []
    for d in dates:
        r = subprocess.run(['timeout', '150', 'node', HERE + 'og.js', d], capture_output=True, text=True, env=os.environ)
        if r.returncode:
            raise RuntimeError('og.js: ' + r.stderr[-120:])
        out += json.loads(r.stdout)
    return {'at': int(time.time()), 'R': out} if out else None


def splits():
    """ScoresAndOdds: how the bets and how the money fall on each game. {'AWAY@HOME': [points for the home side, points for the total]}, never more than .6: big money on the side with fewer bets."""
    t = get('https://www.scoresandodds.com/nba/consensus-picks', 30, False)
    t = re.sub(r'<(script|style|svg)\b.*?</\1>', '', t, flags=re.S)
    t = re.sub(r'(\| ?)+', '|', re.sub(r'\s+', ' ', html.unescape(re.sub('<[^>]+>', '|', t))))
    O = {}
    for a, h, b1, b2, m1, m2 in re.findall(r'\|([A-Z]{2,3}) \([+-][\d.]+\) \|% of Bets\|([A-Z]{2,3}) \([+-][\d.]+\) \|(\d+)%\|(\d+)%\|(\d+)%\|(\d+)%\|% of Money', t):
        O[f'{a}@{h}'] = [max(-.6, min(.6, (int(m2) - int(b2)) * .03)), 0]
        i = t.find(f'|{a} (', t.find(f'|{h} (')); j = t.find('(o', t.find(f'|{a} ('))
        m = re.match(r'\(o[\d.]+\) \|% of Bets\|Under \|\(u[\d.]+\) \|(\d+)%\|(\d+)%\|(\d+)%\|(\d+)%', t[j:j + 160])
        if m:
            O[f'{a}@{h}'][1] = max(-.6, min(.6, (int(m[3]) - int(m[1])) * .03))
    return O


def vsin(now):
    """VSiN's free NBA articles of the last day: a writer's own player pick moves that number 1.5%, the systems that point the same way move a side or a total by up to .6."""
    p = get('https://vsin.com/nba/', 20, False)
    links = sorted(set(re.findall(r'href="(?:https://vsin\.com)?(/nba/[a-z0-9-]*(?:best-bets|player-props|predictions|trends)[a-z0-9-]*/)', p)))
    O, n = {'P': [], 'G': {}, 'read': 0}, 0
    for l in links[:14]:
        try:
            t = get('https://vsin.com' + l, 15, False)
        except Exception:
            continue
        w = re.search(r'article:published_time" content="([^"]+)"', t); b = re.search(r'<article\b.*?</article>', t, re.S)
        if not w or not b or re.search(r'"isAccessibleForFree"\s*:\s*"?false', t, re.I) or dt.datetime.fromisoformat(w[1].replace('Z', '+00:00')).astimezone(ET).date() != now.date():
            continue
        O['read'] += 1
        x = html.unescape(re.sub(r'<[^>]+>', '', re.sub(r'</?(?:p|h\d|li|div|br|ul)\b[^>]*>', '\n', re.sub(r'<(script|style|figure)\b.*?</\1>', '', b[0], flags=re.S))))
        for who, way, ln, st in re.findall(r"^\s*([A-Z][\w'’.-]+(?: [A-Z][\w'’.-]+){1,3}) (Over|Under) (\d+(?:\.5)?) (Points|Rebounds|Assists|Threes|3-Pointers|Three-Pointers|Steals|Blocks)\b(?! \+)", x, re.M):
            O['P'].append([nk(who), {'points': 'pts', 'rebounds': 'reb', 'assists': 'ast', 'steals': 'stl', 'blocks': 'blk'}.get(st.lower(), 'tpm'), 1 if way == 'Over' else -1])
        for kind, side in re.findall(r'(?:Match|Matches) \((PLAY|FADE|PLAY OVER|PLAY UNDER)\): ([^\n(]{3,30}?) \(', x):
            if kind in ('PLAY', 'FADE'):
                c = CITY.get(side.strip().lower()) or NICK.get(side.strip().lower().split(' ')[-1])
                if c:
                    O['G'].setdefault(c, [0, 0])[0] += 1 if kind == 'PLAY' else -1
            else:
                for c in [y for y in re.findall(r'[A-Z]{3}', side) if y in CITY.values()]:
                    O['G'].setdefault(c, [0, 0])[1] += 1 if kind == 'PLAY OVER' else -1
    return {'at': int(time.time()), **O}


# ---------- putting it together ----------
REF = {'pts': 1, 'reb': 1.2, 'ast': 1.5, 'tpm': .5, 'stl': 3, 'blk': 3, 'to': -1}
CAL0 = .975   # Sleeper's projections run a little high; how much is measured again every day on the last three weeks


def calibrate(S):
    """{'k': per stat, 't': per size of player}: what really happened over what Sleeper projected, pulled toward CAL0."""
    k, t = {}, {}
    for w in range(max(1, S['wk'] - 3), S['wk'] + 1):
        L = {(x['player_id'], x['game_id']): x.get('stats') or {} for x in get(f"{SL}stats/nba/{S['y']}/{w}?season_type=regular", 40)}
        for x in get(f"{SL}projections/nba/{S['y']}/{w}?season_type=regular", 40):
            p, a = x.get('stats') or {}, L.get((x['player_id'], x['game_id'])) or {}
            v = lambda s: sum(c * (s.get(q) or 0) for q, c in REF.items())
            if not a.get('sp') or v(p) < 10:
                continue
            for q in REF:
                z = k.setdefault(q, [0, 0]); z[0] += a.get(q) or 0; z[1] += p.get(q) or 0
            z = t.setdefault('a' if v(p) < 20 else 'b' if v(p) < 30 else 'c', [0, 0]); z[0] += v(a); z[1] += v(p)
    A = sum(z[0] for z in t.values()); F = sum(z[1] for z in t.values())
    if F < 9000:
        return {}
    o = (A + CAL0 * 7500) / (F + 7500)
    return {'o': round(o, 4), 'k': {q: round((z[0] / z[1] / (A / F) * z[1] + z[1] * .5) / (z[1] * 1.5), 4) for q, z in k.items() if z[1] > 300}, 't': {q: round(((z[0] / z[1]) / (A / F) * z[1] + 7500) / (z[1] + 7500), 4) for q, z in t.items()}}


def index(S):
    I = {}
    for i, p in S['P'].items():
        I.setdefault(p[0], []).append(i)
    return lambda n, tms=None: next(iter([i for i in I.get(nk(n), []) if not tms or S['P'][i][1] in tms] or (I.get(nk(n), []) if len(I.get(nk(n), [])) == 1 else [])), None)


def market(S, B, K, who):
    """{(player, game): {stat: {source: (mean, line, chance)}}} from the books' pages and Kalshi's ladders."""
    M, names, seen = {}, {}, {}
    by = {(g['d'], g['h']): i for i, g in S['G'].items()}
    for date, D in B.items():
        ev = {e[0]: e for e in D['events']}
        for m, rows in D['mk'].items():
            k = MK.get(m.split('/')[-1])
            if not k:
                continue
            for n, tm, e, bk, at in rows:
                e = ev.get(e)
                g = e and (by.get((date, e[1])) or by.get((date, e[2])))
                i = g and who(n, (e[1], e[2]))
                if not i or S['G'][g]['s'] or time.time() - at > tn('age', 3) * 3600:
                    continue
                for b, (ln, o, u, l2, _) in bk.items():
                    nm = D['books'].get(b, b)
                    if nm == 'BettingPros Consensus' or l2 != ln or nm == 'Kalshi' and k in KS.values() and K:
                        continue
                    if not u:   # a price on one side only: double-doubles and blocks
                        if k not in ('dd', 'blk') or ln != .5:
                            continue
                        p = im(o) / 1.08
                    else:
                        a, c = im(o), im(u)
                        if not .97 < a + c < 1.25:
                            continue
                        p = a / (a + c)
                    M.setdefault((i, g), {}).setdefault(k, {})[nm] = (p if k == 'dd' else mean(ln, p, k), ln, p)
    # Sleeper's own line is minutes newer than the books' pages: it replaces the old one, and the books follow half of what it did since they were read
    q = load('sl.json')
    if time.time() - q.get('at', 0) < 600:
        when = {}
        for D in B.values():
            for m, rows in D['mk'].items():
                for r in rows:
                    when[nk(r[0]), MK.get(m.split('/')[-1])] = r[4]
        for key, d in q['L'].items():
            i, g = key.split('|')
            if g not in S['G'] or S['G'][g]['s'] or i not in S['P']:
                continue
            for k, v in d.items():
                x = M.setdefault((i, g), {}).setdefault(k, {})
                at = when.get((S['P'][i][0], k), 0)
                old = next((h[1].get(f'{key}|{k}') for h in reversed(q['H']) if h[0] <= at + 60), None)
                if old and k != 'dd' and abs(v[0] / old - 1) > .01:
                    f = 1 + tn('follow', .5) * (max(.7, min(1.4, v[0] / old)) - 1)
                    for b in x:
                        if b not in ('Kalshi', 'Sleeper'):
                            x[b] = (x[b][0] * f, x[b][1], x[b][2])
                x['Sleeper'] = tuple(v)
    o = load('og.json')
    if time.time() - o.get('at', 0) < 3 * 3600:   # OG: only prices with a close yes and no
        for d, home, n, k, ln, y, no in o['R']:
            g = by.get((d, NICK.get(home)))
            i = g and who(n, (S['G'][g]['a'], S['G'][g]['h']))
            if i and S['G'][g]['s'] == 0 and 96 <= y + no <= 114:
                p = y / (y + no)
                if .2 < p < .8:
                    M.setdefault((i, g), {}).setdefault(k, {})['OG'] = (p if k == 'dd' else mean(ln, p, k), ln, p)
    ka = {(g['d'], g['a'] + g['h']): i for i, g in S['G'].items()}
    kd = lambda s: (f"20{s[:2]}-{MON[s[2:5].title()]:02d}-{s[5:7]}", s[7:])
    L = {}
    for s, k in KS.items():
        for _, e, n, line, p, w in K.get(s, []):
            g = ka.get(kd(e))
            i = g and who(n, (S['G'][g]['a'], S['G'][g]['h']))
            if i:
                L.setdefault((i, g), {}).setdefault(k, []).append((line, p, w))
    for (i, g), d in L.items():
        if S['G'][g]['s'] == 0:
            for k, rows in d.items():
                z = ladder(rows, k)
                if z:
                    x = min(rows, key=lambda r: abs(r[1] - .5))
                    M.setdefault((i, g), {}).setdefault(k, {})['Kalshi'] = (z[0], x[0], x[1])
    pr = {}
    for s in ('KXNBAPRA', 'KXNBA2D'):   # points + rebounds + assists, and double-doubles
        for _, e, n, line, p, w in K.get(s, []):
            g = ka.get(kd(e)); i = g and S['G'][g]['s'] == 0 and who(n, (S['G'][g]['a'], S['G'][g]['h']))
            if i and s == 'KXNBA2D' and w <= .061:
                M.setdefault((i, g), {}).setdefault('dd', {})['Kalshi'] = (p, .5, p)
            elif i and s == 'KXNBAPRA':
                pr.setdefault((i, g), []).append((line, p, w))
    for (i, g), rows in pr.items():
        z = ladder(rows, 'pra')
        if z:
            x = min(rows, key=lambda r: abs(r[1] - .5)); M.setdefault((i, g), {}).setdefault('pra', {})['Kalshi'] = (z[0], x[0], x[1])
    return M, L


def agree(d, k):
    """The books' number: a weighted middle, with the odd one out pulled in."""
    v = [(m, bw(b)) for b, (m, _, _) in d.items()]
    c = sum(m * w for m, w in v) / sum(w for _, w in v)
    if len(v) > 3:
        lim = max(.12, .09 * c)
        v = [(max(c - lim, min(c + lim, m)), w) for m, w in v]
        c = sum(m * w for m, w in v) / sum(w for _, w in v)
    return c, sum(w for _, w in v)


KEEP = .5    # how much of the books' disagreement with the projections holds for his next games (measured on 735 pairs of games: .47 to .49)


def season(S, fin):
    """Every finished game of the season for the own-call seats (rows.json): a week is read again only while it can still change."""
    R = load('rows.json')
    if R.get('y') != S['y']:
        R = {'y': S['y'], 'W': {}}
    if R.get('n') != [S['wk'], fin]:
        need = [w for w in range(1, S['wk'] + 1) if str(w) not in R['W'] or w >= S['wk'] - 1]
        with cf.ThreadPoolExecutor(4) as ex:
            for w, L in zip(need, ex.map(lambda w: get(f"{SL}stats/nba/{S['y']}/{w}?season_type=regular", 40), need)):
                R['W'][str(w)] = PZ.rows(L)
        R['n'] = [S['wk'], fin]; save('rows.json', R)
        save('form.json', PZ.form([r for L in R['W'].values() for r in L]))
    return load('form.json')


def blend(S, B, K, C, I, GR=None, F=None, own=None):
    who = index(S)
    M, L = market(S, B, K, who)
    now = time.time()
    CA, VP = load('cal.json'), load('vsin.json')
    VP = VP.get('P', []) if VP.get('at', 0) > now - 20 * 3600 else []
    wg = (GR or {}).get('w') or {}
    bias = {k: e[5] / (e[4] + 600) for k, e in ((GR or {}).get('k') or {}).items() if e[4] > 200 and k in PHI}   # what the lines were off by, on average, pulled hard toward nothing
    cb = {}
    for w, D in C.items():
        for n, (tm, v) in D.items():
            i = who(n, (tm,) if tm else None)
            if i:
                cb.setdefault(i, {})[w] = v
    lu, lx, U = load('lu.json'), {}, {}
    for n, (tm, op, v) in (lu.get('L', {}) if lu.get('at', 0) > now - 8 * 3600 else {}).items():
        i = who(n, (tm,)); g = i and min((g for g, x in S['G'].items() if x['s'] == 0 and {x['a'], x['h']} == {tm, op} and x['t'] - now < 30 * 3600), key=lambda g: S['G'][g]['t'], default=None)
        if g:
            U[i, g] = v
    UF = {}
    for k in LUW:   # its level against Sleeper's, so that only who gets more and who gets less counts
        q = sorted((S['pr'][i][g][STATS.index(k)] / v[k] for (i, g), v in U.items() if g in S['pr'].get(i, {}) and v[k] > (3 if k in ('pts', 'reb', 'ast') else .5)))
        UF[k] = max(.8, min(1.2, q[len(q) // 2])) if len(q) > 14 else 0
    P, used, log = {}, {}, {}
    Z = PZ and PZ.Board(PZ.weights(GR))
    plain, own = {}, {} if own is None else own
    # his own base: Sleeper's projection for that game, leaned toward CBS's for the week
    base = {}
    for i, pr in S['pr'].items():
        c = cb.get(i, {})
        for g, s in pr.items():
            if g not in S['G']:
                continue
            v = c.get(str(S['wk'] + 1)) or c.get('restofseason')
            ref = sum(c * s[STATS.index(q)] for q, c in REF.items())
            f = CA.get('o', CAL0) * (CA.get('t') or {}).get('a' if ref < 20 else 'b' if ref < 30 else 'c', 1)
            z = []
            for j, k in enumerate(STATS):
                a = s[j] * f * (CA.get('k') or {}).get(k, 1)
                if v and v[j] is not None and s[0] >= 4:
                    y = max(.6 * a, min(1.5 * a + .3, v[j]))
                    if Z and Z.group(k):
                        Z.see(f'{Z.group(k)}: projections', y != v[j])
                    a = a * (1 - wg.get('cbs', .2)) + y * wg.get('cbs', .2)
                if (i, g) in U and UF.get(k) and s[0] >= 4:
                    y = max(.6 * a, min(1.5 * a + .3, U[i, g][k] * UF[k] * f)); lx.setdefault((i, g), {})[k] = [round(y, 3), round(a, 3)]
                    a += (y - a) * (wg.get('lu') or LUW).get(k, 0)
                z.append(a)
            plain.setdefault(i, {})[g] = z
            if Z and F:   # the own-call seats and the double-double seat
                x = PZ.call(F, Z.W, i, S['G'][g]['h' if S['P'][i][1] == S['G'][g]['a'] else 'a'], z[:7])
                if x:
                    if S['G'][g]['s'] == 0:
                        own[f'{i}|{g}'] = x[2]
                        for n, ks in PZ.GROUP:
                            Z.see(f'{n}: own call', any(abs(x[0][j] - z[j]) >= .1 for j, k in enumerate(STATS) if k in ks))
                    plain[i][g] = x[1] + [PZ.dd(x[1], z[7])]; z = x[0] + [PZ.dd(x[0], z[7])]
                    Z.see('double-doubles', abs(z[7] - s[7]) >= .02)
            base.setdefault(i, {})[g] = z
    # team totals: what the game lines say a team scores, next to what its projections add up to
    tt = totals(S, B, K)
    summ = {}
    for i, d in base.items():
        t = S['P'][i][1]
        for g, z in d.items():
            if t in (S['G'][g]['a'], S['G'][g]['h']) and g in tt:
                summ[(g, t)] = summ.get((g, t), 0) + z[0] * chance(S, I, i, S['G'][g], M.get((i, g)))[0]
    R = [tt[g][S['G'][g]['h'] == t] / v for (g, t), v in summ.items() if v > 60]
    mid = sorted(R)[len(R) // 2] if R else 1
    lift = {(g, t): max(.9, min(1.1, (tt[g][S['G'][g]['h'] == t] / v / mid) ** .5)) for (g, t), v in summ.items() if v > 60}
    if Z:
        for (g, t), v in sorted(summ.items()):
            Z.see('team totals', abs(lift.get((g, t), 1) - 1) >= .01)
            m = sum(F['P'][i][1] * chance(S, I, i, S['G'][g])[0] for i, d in base.items() if g in d and S['P'][i][1] == t and i in F['P']) if F and S['G'][g]['s'] == 0 else 0
            Z.see('team minutes')
            if m and (m < 170 or m > 300):
                Z.flag(f'{t}: the minutes of everyone expected to play come to {m:.0f} of 240')
    for i, d in base.items():
        o = {'g': {}, 'l': {}}
        ra = {}
        order = sorted(d, key=lambda g: S['G'][g]['t'])
        for g in order:
            mk, z, s = M.get((i, g)), list(d[g]), S['pr'][i][g]
            up = lift.get((g, S['P'][i][1]), 1)
            for j, e in ((0, 1), (2, .8), (3, .8)):
                z[j] *= up ** e
            if S['G'][g]['s'] == 0 and mk:
                raw = {k: agree(x, k) for k, x in mk.items()}
                if Z:
                    for k, x in mk.items():
                        PZ.books(Z, k, x, raw[k][0], z)
                m = {k: (max(.02, v + bias.get(k, 0) * math.sqrt(var(v, k))) if k in bias else GP.tilt(v, tn('dd_slope', 1.)) if k == 'dd' and GP and tn('dd_slope', 1.) != 1 else v, w) for k, (v, w) in raw.items()}
                for j, k in enumerate(STATS):
                    if k in m:
                        w = (tn('wm', WM) if tn('wm', WM) != WM else wg.get('m', WM)) * (min(1, m[k][1] / 3.5) ** tn('few', .6)) * (1 if k != 'dd' else .8)
                        q = w * m[k][0] + (1 - w) * z[j]
                        if tn('lvl_' + k, 0):
                            q = max(.02, q + tn('lvl_' + k, 0) * math.sqrt(var(q, k)))
                        log.setdefault(f'{i}|{g}', {})[k] = [round(q, 3), round(raw[k][0], 3), round(s[j], 3), round((cb.get(i, {}).get(str(S['wk'] + 1)) or [0] * 8)[j] or 0, 3), {b: round(x[0], 2) for b, x in mk[k].items()}, round(z[j], 3)] + lx.get((i, g), {}).get(k, [])
                        if z[j] > .15 and k != 'dd':
                            ra.setdefault(j, q / z[j])
                        z[j] = q
                        ln = max(set(x[1] for x in mk[k].values()), key=lambda y: (sum(bw(b) for b, x in mk[k].items() if x[1] == y), -y))
                        if k != 'dd':
                            o['l'].setdefault(g, {})[k] = [ln, round(over(m[k][0], ln, k), 3), len(mk[k])]
                        for b in mk[k]:
                            used[b] = used.get(b, 0) + 1
                for n, k, way in VP:
                    if n == S['P'][i][0] and g == order[0 if S['G'][order[0]]['s'] == 0 else min(len(order) - 1, sum(S['G'][q]['s'] > 0 for q in order))]:
                        z[STATS.index(k)] *= 1 + .015 * way
                if 'pra' in m and any(k in m for k in ('pts', 'reb', 'ast')):
                    t, x = m['pra'][0], sum(z[:3])
                    if x > 3:
                        f = max(.9, min(1.1, 1 + .3 * (t / x - 1)))
                        z[:3] = [y * f for y in z[:3]]
                if GP and tn('dd_own', 0):   # what his own points, rebounds and assists say about a double-double, next to the books' price
                    z[7] = (1 - tn('dd_own', 0)) * z[7] + tn('dd_own', 0) * GP.dd3(z, {**GP.TODAY, **TN})
                o['g'][g] = [round(y, 2) if y >= 1 else round(y, 3) for y in z]
            elif S['G'][g]['s'] == 0 and (up != 1 or S['G'][g]['t'] - now < 3600):
                o['g'][g] = [round(y, 2) if y >= 1 else round(y, 3) for y in z]
        # games nobody has a line for yet: the projection, moved by half of what the books say about him now
        nx = next((g for g in order if S['G'][g]['s'] == 0 and g not in o['g']), order[-1])
        s = S['pr'][i][nx]
        o['r'] = [round(plain[i][nx][j] / s[j] * (1 + tn('keep', KEEP) * (max(.6, min(1.6, ra.get(j, 1))) - 1)), 3) if s[j] > .05 else 1 for j in range(len(STATS))]
        up = [g for g in order if S['G'][g]['s'] == 0]
        if up:
            c = [chance(S, I, i, S['G'][g], M.get((i, up[0]))) for g in up[:6]]
            gs = S.setdefault('_gs', {}).setdefault(S['P'][i][1], [g for _, g in sorted((x['t'], g) for g, x in S['G'].items() if x['s'] == 0 and S['P'][i][1] in (x['a'], x['h']))][:6])
            o['c'] = [round(100 * chance(S, I, i, S['G'][g], M.get((i, up[0])))[0]) for g in gs]   # in 100, for his team's next games in order (gs)
            if S['_ch'][i][2] or c[0][0] < .9 and (c[0][1] or c[0][2]):   # nobody says anything about him: healthy, the app's own .95
                o['i'] = [{g: x[0] for g, x in zip(up, c)}, c[0][1], c[0][2], S['_ch'][i][2]]
            if Z:
                Z.see('injuries', 'i' in o)
        if Z:
            PZ.audit(Z, i, S['P'][i][5], o)
        P[i] = {k: v for k, v in o.items() if v}
    G = {g: {'tt': [round(x, 1) for x in tt[g][:2]], 'n': tt[g][2]} for g in tt}
    live(S, L, P, G, tt)
    if Z:
        save('seats.json', Z.out())
    return P, G, used, log


def totals(S, B, K):
    """{game: [away points, home points, books]} from every book's spread and total and Kalshi's ladders (live too)."""
    O, by, SP, VS = {}, {(g['d'], g['h']): i for i, g in S['G'].items()}, load('splits.json'), load('vsin.json')
    for date, D in B.items():
        ev = {e[0]: e for e in D['events']}
        for m in ('spread', 'total'):
            for n, tm, e, bk, at in D['mk'].get(m, []):
                e = ev.get(e); g = e and by.get((date, e[1]))
                if not g or time.time() - at > (300 if S['G'][g]['s'] else 7200):
                    continue
                for b, (ln, o, u, l2, _) in bk.items():
                    if b == '0' or not u:
                        continue
                    a, c = im(o), im(u); p = a / (a + c) if a + c else .5
                    x = ln + (p - .5) * (28 if m == 'spread' else 44) * (1 if m == 'total' else -1)
                    if m == 'spread':
                        first = tm.split('/')[0]
                        x = -x if first == e[1] else x   # points the home team is ahead by
                    O.setdefault(g, {}).setdefault(m, []).append(x)
    ka = {(g['d'], g['a'] + g['h']): (i, g) for i, g in S['G'].items()}
    T = {}
    for t, e, n, line, p, w in K.get('KXNBATEAMTOTAL', []):
        d = (f"20{e[:2]}-{MON[e[2:5].title()]:02d}-{e[5:7]}", e[7:])
        if d in ka and w <= .1 and .08 < p < .92:
            T.setdefault((ka[d][0], t.split('-')[-1][:3]), []).append((line, p, w))
    U = {}   # who wins by how much and how many points both score, on Kalshi: always minutes fresher than the books' pages
    for s in ('KXNBASPREAD', 'KXNBATOTAL'):
        for t, e, n, line, p, w in K.get(s, []):
            d = (f"20{e[:2]}-{MON[e[2:5].title()]:02d}-{e[5:7]}", e[7:])
            if d in ka and w <= .06 and .1 < p < .9:
                i, g = ka[d]; l = math.sqrt(max(.05, g['l'] if g['s'] else 1))
                if s == 'KXNBATOTAL':
                    U.setdefault(i, {}).setdefault('t', []).append((line + 18 * l * _z(p), p * (1 - p) / (w + .01)))
                else:
                    x = line + 13 * l * _z(p); U.setdefault(i, {}).setdefault('s', []).append((x if t.split('-')[-1][:3] == g['h'] else -x, p * (1 - p) / (w + .01)))
    R = {}
    med = lambda v: sorted(v)[len(v) // 2] if len(v) % 2 else sum(sorted(v)[len(v) // 2 - 1:len(v) // 2 + 1]) / 2
    for i, g in S['G'].items():
        o, k = O.get(i, {}), []
        if o.get('total') and o.get('spread'):
            t, s = med(o['total']), med(o['spread'])
            k.append(((t - s) / 2, (t + s) / 2, min(8, len(o['total']))))
        z = []
        for side in (g['a'], g['h']):
            r = T.get((i, side))
            if r:
                sd = 12 * math.sqrt(max(.05, g['l'] if g['s'] else 1))
                x = [(l + sd * _z(p), p * (1 - p) / (w + .01)) for l, p, w in r]
                z.append(sum(a * b for a, b in x) / sum(b for _, b in x))
        if len(z) == 2:
            k.append((z[0], z[1], 3))
        y = U.get(i, {})
        if len(y.get('t', [])) > 1 and len(y.get('s', [])) > 1:
            t, h = [sum(a * b for a, b in y[q]) / sum(b for _, b in y[q]) for q in 'ts']
            k.append(((t - h) / 2, (t + h) / 2, 2))
        if k:
            n = sum(x[2] for x in k)
            R[i] = [sum(x[0] * x[2] for x in k) / n, sum(x[1] * x[2] for x in k) / n, n]
            if g['s'] == 0:   # where the money goes against the crowd, and VSiN's systems: a few tenths of a point
                sp, to = SP.get(f"{g['a']}@{g['h']}", [0, 0])
                if VS.get('at', 0) > time.time() - 20 * 3600 and g['d'] == dt.datetime.fromtimestamp(VS['at'], ET).date().isoformat():
                    a, h = VS['G'].get(g['a'], [0, 0]), VS['G'].get(g['h'], [0, 0])
                    sp += max(-.6, min(.6, .1 * (h[0] - a[0]))); to += max(-.6, min(.6, .1 * (a[1] + h[1]) / 2))
                R[i][0] += (to - sp) / 2; R[i][1] += (to + sp) / 2
    return R


def _z(p):
    lo, hi = -4, 4
    for _ in range(30):
        m = (lo + hi) / 2
        if .5 * math.erfc(-m / math.sqrt(2)) < p:
            lo = m
        else:
            hi = m
    return lo


def chance(S, I, i, g, mk=None):
    """How likely he plays in that game: (chance, words, source). The newest note about his next game counts, with what such notes were worth this season (injury.py); the lists of CBS, ESPN and
    Sleeper fill in where nobody wrote one, and give the date to be back; books with his line up expect him."""
    nm, tm, tag, part = S['P'][i][:4]
    now, C = time.time(), S.setdefault('_ch', {})
    if i not in C:
        ups = sorted((x['t'], x['d']) for x in S['G'].values() if x['s'] == 0 and tm in (x['a'], x['h']))
        gone = sorted({x['t'] for x in S['G'].values() if x['s'] == 2 and tm in (x['a'], x['h'])} | set(S.get('tips', {}).get(tm, [])))
        pl = S.get('played', {}).get(i, 0)
        sat = min(9, sum(t > pl + 60 for t in gone)) if S.get('played') else 0
        N = I.get('N', {}).get(i, [])
        F = I.get('O') or {}; off = None
        if ups and F.get('at', 0) > now - 3 * 3600:
            off = (F['R'].get(f'{nm}|{ups[0][1]}') or [None])[:2]
            if not off[0]:
                off = ['clear', F['T'][f'{ups[0][1]}|{tm}']] if f'{ups[0][1]}|{tm}' in F['T'] else None
        P, k = IJ.outlook(N, now, [t for t, _ in ups], gone[-1] if gone else 0, sat, off)
        said = next((r for r in reversed(sorted(N, key=lambda r: r[3])) if r[1] == k and r[3] <= now), None) if k else None
        if off and off[0] == k:
            said = ['NBA report', k, ups[0][1], off[1], 0, F['R'][f'{nm}|{ups[0][1]}'][2]]
        d1, lt = ups[0][1] if ups else '', gone[-1] if gone else 0
        L = [r for r in I.get('P', {}).get(nm, []) if r[1] is not None and r[0] != 'FantasyPros' and not (len(r) > 5 and r[5] and r[5] != d1)]
        L = sorted((r for r in L if not (not sat and pl and r[4] < pl + 7200 and not r[2])), key=lambda r: -r[4])   # a doubt from before a game he played is settled
        back = max((r[2] for r in L if r[2] and r[0] != 'RotoWire'), default='')
        why = next((r[3] for r in L if r[0] != 'RotoWire' and r[3]), '') or (said[5] if said and len(said) > 5 else '') or (part.lower() if tag else '')
        src = said[0] if said else L[0][0] if L else 'Sleeper' if tag else ''
        t = tag.lower(); pt = {'out': .02, 'ir': 0., 'sus': .02, 'na': .02, 'doubtful': .08, 'questionable': .59, 'gtd': .59, 'dtd': .6, 'ofs': 0., 'cov': .1}.get(t, .6) if t else None
        if P and k in ('', 'sat', 'bench', 'weeks') and not (off and k in ('', 'bench')):   # no note about the next game: what the lists say
            ps = [r[1] for r in L if r[4] > L[0][4] - 6 * 3600] if L else []
            x = sorted(ps)[len(ps) // 2] if ps else None
            if k == '':
                p = x if x is not None else pt if pt is not None and pt < .1 else .85 if pt is not None else None
                if p is not None and p < P[0]:
                    f = IJ.LATER['q' if p > .3 else 'd'] if p > .05 else IJ.OUT2[0]
                    P = [p] + [f[min(n, 4)] for n in range(len(P) - 1)]
            elif k in ('sat', 'bench'):
                q = min((z for z in (x, pt) if z is not None), default=None)
                if q is not None:
                    if k == 'bench':
                        P, k = [q] + list(IJ.GONE[2][1:])[:len(P) - 1], 'sat'
                    P[0] = q if q < .1 else (q + P[0]) / 2
        if P and S.get('tune'):   # the marks: S['tune'] = the numbers in use, nothing in it = the numbers of 12/29
            P = GI.better(S, I, i, k, P, load, now)
        C[i] = [t for t, _ in ups], P, k, back, why, src
    T, P, k, back, why, src = C[i]
    if g['t'] not in T:
        return .95, why, src
    n = T.index(g['t']); p, d = P[n], g['d']
    if back == '2099-01-01' and not (n == 0 and k in ('a', 'p')):
        return 0., why, src
    ret = False
    if back and not (k in ('a', 'p')):
        if d < back:
            p = min(p, .03 if k != 'q' or n else p)
        elif n and k in ('', 'sat', 'o', 'weeks'):
            p, ret = (p + min(.8, .5 + .1 * (dt.date.fromisoformat(d) - dt.date.fromisoformat(back)).days)) / 2, True
    if n == 0 and k in ('sat', 'bench') and max((len(v) for v in (mk or {}).values()), default=0) >= 3:
        p = max(p, .65)   # 45 men who had sat and whom no report explains: with a line up 64 in 100 played, without one 37. For the questionable (391) and the doubtful (13) a line says nothing, books put it up anyway
    if n and not S.get('tune'):
        p = min(.95, p * 1.03)   # the app counts on .95 from a healthy man's later games where it is .92, so everybody else's go up as much
    return round(max(0, min(.99, p)), 2), why, src


SKIP = re.compile(r'^(q\d|h\d|ot|pts_|pos_|rank|min|plus|gp|gs|reb_ast|blk_stl)')


LG = ['1443474986583994368']   # leagues whose lineups are kept


def load_seed(n):
    try:
        return json.load(open(HERE + n))
    except Exception:
        return {}


def lineups(S):
    """Who started for each team when a game tipped off (lineups.json): in Lock-In only a starter of that moment can be locked in for the game, not somebody put in afterwards.
    s = every change of a lineup with its time, so the odds graph can look back at the lineups of any moment."""
    H, ch, now = load('lineups.json'), 0, time.time()
    for lg in LG:
        z = H.get(lg) or {}
        if z.get('wk') != S['wk']:
            z = {'wk': S['wk'], 'g': {}}
        new = [g for g, x in S['G'].items() if x['s'] == 1 and g not in z['g'] and now - x['t'] < 5400]
        if new:
            M = get(f"{SL}v1/league/{lg}/matchups/{S['wk']}?t={int(now)}")
            for g in new:
                t = (S['G'][g]['a'], S['G'][g]['h'])
                z['g'][g] = {str(m['roster_id']): [i for i in m.get('starters') or [] if i in S['P'] and S['P'][i][1] in t] for m in M or []}
            ch = 1
        # every change of a lineup, seen for the first time now (lock_seed.json: the night the league drafted)
        if now - z.get('sa', 0) > 55 or 's' not in z:
            seed = load_seed('lock_seed.json').get(lg) or {}
            s = z.setdefault('s', seed.get('s', {}) if seed.get('wk') == S['wk'] else {})
            try:
                for m in M if new else get(f"{SL}v1/league/{lg}/matchups/{S['wk']}?t={int(now)}") or []:
                    c, st = s.setdefault(str(m['roster_id']), []), [str(i) for i in m.get('starters') or []]
                    if st and (not c or c[-1][1] != st):
                        c.append([int(now) if c else 0, st]); del c[1:-60]
                z['sa'] = int(now); ch = 1
            except Exception as e:
                print('lineups', type(e).__name__, str(e)[:80])
        # when each lock was made: seen for the first time now (lock_seed.json: the night the league drafted, before this was written down)
        if now - z.get('la', 0) > 55 or 'l' not in z:
            L = z.setdefault('l', (load_seed('lock_seed.json').get(lg) or {}).get('l', {}) if (load_seed('lock_seed.json').get(lg) or {}).get('wk') == S['wk'] else {})
            q = 'query q { w: matchup_legs_raw(league_id: "%s", round: %d){ roster_id starters_games } }' % (lg, S['wk'])
            try:
                for m in (get(SL + 'graphql?' + urllib.parse.urlencode({'query': q}), 9).get('data') or {}).get('w') or []:
                    for i, g in (m.get('starters_games') or {}).items():
                        o = L.setdefault(str(m['roster_id']), {})
                        if g and (o.get(i) or [''])[0] != g:
                            o[i] = [g, int(now)]
                z['la'] = int(now); ch = 1
            except Exception as e:
                print('locks', type(e).__name__, str(e)[:80])
        H[lg] = z
    if ch:
        save('lineups.json', H)


def history(S, on, box):
    """The week's games as they went, a look every five minutes, so the odds graph fills in with nobody watching (hist.json).
    E: [time, {game: [share left, {player: [stat number, value, ...]}]}], only what changed since the look before."""
    H, now = load('hist.json'), int(time.time())
    if H.get('wk') != S['wk']:
        H = {'wk': S['wk'], 'K': [], 'E': []}
    if not box or H['E'] and now - H['E'][-1][0] < 290:
        return
    last = {}
    for r in sorted(load('rows.json').get('W', {}).get(str(S['wk']), []), key=lambda r: r[1]):
        last[r[0]] = (r[4], r[5], r[6])   # his newest finished game: until he does something tonight, the sheet still shows that one
    seen = {}
    for _, G in H['E']:
        for g, (_, P) in G.items():
            for i, v in P.items():
                seen.setdefault((g, i), {}).update(zip(v[::2], v[1::2]))
    side, K, out = {}, {k: j for j, k in enumerate(H['K'])}, {}
    for g, x in on.items():
        side[x['a']] = side[x['h']] = g
        out[g] = [x['l'], {}]
    for i, b in box.items():
        g = i in S['P'] and side.get(S['P'][i][1])
        if not g or not b.get('sp') or last.get(i) == (round(b['sp'] / 60, 1), b.get('pts') or 0, b.get('reb') or 0):
            continue
        d = []
        for k, v in b.items():
            if SKIP.match(k) or not isinstance(v, (int, float)):
                continue
            j = K.setdefault(k, len(K))
            if (seen.get((g, i)) or {}).get(j, 0) != v:
                d += [j, round(v, 1) if v % 1 else int(v)]
        if d:
            out[g][1][i] = d
    H['K'] = list(K); H['E'].append([now, out]); save('hist.json', H)


def live(S, L, P, G, tt):
    """During games: what Kalshi's traders expect a player still to add, stat by stat, and each team's pace against the closing number."""
    on = {g: x for g, x in S['G'].items() if x['s'] == 1}
    if not on:
        return
    try:
        box = get(f"{SL}v1/stats/nba/regular/{S['y']}/{S['wk']}?t={int(time.time())}")
    except Exception:
        box = {}
    try:
        history(S, on, box)
    except Exception as e:
        print('history:', type(e).__name__, str(e)[:80])
    ha = load('close.json', {})
    for g, x in on.items():
        o = G.setdefault(g, {}); o['lv'] = x['l']
        c = ha.get(g)
        if g in tt and c and x['l'] > .06:
            f = []
            for z in (0, 1):
                rest = tt[g][z] - x['sc'][z]
                f.append(round(max(.75, min(1.25, rest / max(1, c[z] * x['l']))) ** tn('lv_f', .6), 3))
            o['f'] = f
    for (i, g), d in L.items():
        if g in on and i in P and i in box:
            r = {}
            for k, rows in d.items():
                z = ladder(rows, k + '*', box[i].get(k) or 0)
                if z:
                    r[k] = round(z[0], 2)
            if r:
                P[i]['lv'] = {g: [on[g]['l'], r]}


# ---------- marking the sources ----------
def seed():
    GR = load('grade.json')
    if not GR:
        try:
            GR = json.load(open(HERE + 'seed.json'))
        except Exception:
            GR = {'n': 0, 'k': {}, 'b': {}, 'ls': [0., 0.]}
    if 'w' not in GR:
        weigh(GR)
    return GR


def weigh(GR):
    y = GR.get('ls') or [0., 0.]
    GR['w'] = {'m': round(max(.6, min(1., (WM * 60 + y[1]) / (60 + y[0]))), 3), 'cbs': .2, 'lu': {k: round(max(0., min(.6, (w * 14 + (GR.get('lu') or {}).get(k, [0, 0])[1]) / (14 + (GR.get('lu') or {}).get(k, [0, 0])[0]))), 3) for k, w in LUW.items()}}


def grade():
    """After a game: how far each source was from what happened. The weights follow, slowly, from the ones the December test gave."""
    A, GR, OC = load('pre.json'), seed(), load('own.json')
    S = load('sleeper.json')
    fin = {g for g, x in S.get('G', {}).items() if x['s'] == 2}
    todo = [k for k in A if k.split('|')[1] in fin]
    own = [k for k in OC if k.split('|')[1] in fin]
    if not todo and not own:
        return 0
    st = {}
    for w in {S['wk'], S['wk'] - 1}:
        for x in get(f"{SL}stats/nba/{S['y']}/{w}?season_type=regular"):
            st[f"{x['player_id']}|{x['game_id']}"] = x.get('stats') or {}
    n = 0
    for key in own:
        s = st.get(key)
        if PZ and s and s.get('sp'):
            PZ.mark(GR, OC[key], s); n += 1
        del OC[key]
    for key in todo:
        s = st.get(key)
        if s and s.get('sp'):
            for k, (q, m, sl, c, bk, *z) in A[key].items():
                a = s.get(k, 0) or 0
                sd2 = max(.3, PHI.get(k, (1, 0))[0] * m + PHI.get(k, (1, 0))[1] * m * m)
                e = GR['k'].setdefault(k, [0] * 6)
                for j, v in enumerate((q, m, sl, c)):
                    e[j] += (a - v) ** 2 / sd2
                e[4] += 1; e[5] += (a - m) / math.sqrt(sd2)
                for b, v in bk.items():
                    x = GR['b'].setdefault(b, [0, 0, 0]); x[0] += (a - v) ** 2 / sd2; x[1] += (a - m) ** 2 / sd2; x[2] += 1
                # best mix of books and Sleeper: least squares, started at 85 / 15 with the weight of 2,000 lines
                y = GR.setdefault('ls', [0., 0.]); d = m - sl
                y[0] += d * d / sd2; y[1] += d * (a - sl) / sd2
                if len(z) > 2 and k in LUW:   # did Lineups.com's number bring ours closer?
                    x = GR.setdefault('lu', {}).setdefault(k, [0., 0., 0]); d = z[1] - z[2]
                    x[0] += d * d / sd2; x[1] += d * (a - z[2]) / sd2; x[2] += 1
                n += 1
        del A[key]
    if n:
        GR['n'] += n
        weigh(GR)
        GR['at'] = int(time.time())
    save('pre.json', A); save('own.json', OC); save('grade.json', GR)
    return n


# ---------- a run ----------
def lines():
    """The books' pages as last read, with the newest game lines on top."""
    B, gl = load('books.json'), load('gl.json')
    for d, o in gl.items():
        b = B.setdefault(d, {'books': {}, 'events': [], 'mk': {}})
        b['books'].update(o['books']); b['events'] = b['events'] or o['events']
        for m, rows in o['mk'].items():
            old = {(r[0], r[2]): r for r in b['mk'].get(m, [])}
            for r in rows:
                if r[4] >= old.get((r[0], r[2]), [0] * 5)[4]:
                    old[(r[0], r[2])] = r
            b['mk'][m] = list(old.values())
    return B


def books(only_lines=False):
    os.makedirs(W, exist_ok=True)
    t0, S = time.time(), load('sleeper.json')
    if not S:
        S = sleeper()
    today = (dt.datetime.now(ET) - dt.timedelta(hours=4)).date()
    name, bad = 'gl.json' if only_lines else 'books.json', 0
    B = load(name)
    for d in (today, today + dt.timedelta(days=1)):
        d = d.isoformat(); G = [x for x in S['G'].values() if x['d'] == d]
        if not any(x['s'] == (1 if only_lines else 0) for x in G):
            continue
        try:
            j = bp(d, ['spread', 'total'], '20000') if only_lines else bp(d, ['player-props/' + m for m in MK] + ['spread', 'total'])
        except Exception as e:
            bad += 1; print(f'{name} {d}: {type(e).__name__} {str(e)[:120]}'); continue
        o = B.setdefault(d, {'books': {}, 'events': [], 'mk': {}})
        o['books'].update(j['books']); o['events'] = j['events'] or o['events']
        for m, rows in j['mk'].items():
            old = {(r[0], r[2]): r for r in o['mk'].get(m, [])}
            old.update({(r[0], r[2]): r + [int(time.time())] for r in rows})
            o['mk'][m] = [r for r in old.values() if t0 - r[4] < 4 * 3600]
        print(f'{d}: {time.time() - t0:.0f} s', ', '.join(f"{m.split('/')[-1]} {n[0]}/{n[1]}" for m, n in j['n'].items()), flush=True)
    save(name, {d: v for d, v in B.items() if d >= today.isoformat()})
    if not only_lines:
        for n, f in (('og.json', lambda: og([d for d in (today.isoformat(), (today + dt.timedelta(days=1)).isoformat()) if any(x['d'] == d and x['s'] == 0 for x in S['G'].values())])), ('splits.json', splits), ('vsin.json', lambda: vsin(dt.datetime.now(ET)))):
            try:
                r = f()
                if r:
                    save(n, r)
                print(n, len(r.get('R', r)) if r else 0, flush=True)
            except Exception as e:
                print(f'{n}: {type(e).__name__} {str(e)[:100]}', flush=True)
    return 1 if bad else 0


GRADERS = ('props', 'injury', 'live', 'locks', 'match')


def graders():
    """Marks everything the app has said against what happened and moves its numbers (g_*.py, one grader per kind of number). Runs next to the reader, every ten minutes."""
    T, now = load('tune.json') or first_(), time.time(); at, last = T.setdefault('due', {}), T.setdefault('last', {})
    T.setdefault('v', {}); T.setdefault('by', {})
    S = load('sleeper.json')
    if not S:
        return
    S['tune'] = T['v']

    class Ctx:
        W, get, load, save, now, S, tune = globals()['W'], staticmethod(get), staticmethod(load), staticmethod(save), time.time(), None, None
    c = Ctx(); c.S, c.tune = S, dict(T['v'])
    for n in GRADERS:
        if now < at.get(n, 0):
            continue
        t = time.time(); c.now = t
        try:
            g = importlib.import_module('g_' + n)
            v, say = g.run(c)
            v = {k: x for k, x in v.items() if x is not None}
            for k, x in v.items():   # never outside what the grader itself allows
                q = g.KEYS.get(k)
                if q and isinstance(x, (int, float)) and isinstance(q[1], (int, float)):
                    v[k] = max(q[1], min(q[2], x))
            T['by'][n] = v; at[n] = now + g.EVERY - 30; last[n] = [int(t), str(say)[:400]]
        except Exception as e:
            at[n] = now + 1500; last[n] = [int(t), f'FAILED {type(e).__name__} {str(e)[:160]}']
        print(f'{time.time() - t:.0f} s', n, last[n][1][:300])
    old = T['v']; T['v'] = {k: x for n in GRADERS for k, x in T['by'].get(n, {}).items()}; T['at'] = int(now)
    ch = {k: x for k, x in T['v'].items() if old.get(k) != x}
    if ch and old:
        T['log'] = (T.get('log') or [])[-60:] + [[int(now), {k: [old.get(k), x] for k, x in ch.items() if isinstance(x, (int, float))}]]
    save('tune.json', T)


def run(full):
    global TN
    TN = (load('tune.json') or first_()).get('v') or {}
    os.makedirs(W, exist_ok=True)
    now, t0, fails = dt.datetime.now(ET), time.time(), []

    def tryit(n, f, keep):
        try:
            r = f()
            if r:
                save(n, r); return r
        except Exception as e:
            fails.append(f'{n}: {type(e).__name__} {str(e)[:70]}')
        return keep
    S0, S = load('sleeper.json'), None
    if not S0 or t0 - S0.get('at', 0) > 240:   # its own time: the file is written with every look at the scores, so the file's age never got there and tags, teams and projections stayed as they were when the run began (12/29)
        S = tryit('sleeper.json', sleeper, S0)
    else:
        S = S0
        try:
            games(S, get(f"{SL}scores/nba/regular/{S['y']}/{S['wk']}?t={int(t0)}")); save('sleeper.json', S)
        except Exception as e:
            fails.append('scores: ' + type(e).__name__)
    if not S:
        print('no season'); return 3
    on = [g for g, x in S['G'].items() if x['s'] == 1]
    try:
        lineups(S)
    except Exception as e:
        fails.append('lineups: ' + type(e).__name__)
    fin = sum(x['s'] == 2 for x in S['G'].values())
    old = load('played.json')
    if old.get('n') != [S['wk'], fin, 2]:
        try:
            o, tips = {}, {}
            for w in {max(1, S['wk'] - 1), S['wk']}:
                for x in get(f"{SL}stats/nba/{S['y']}/{w}?season_type=regular", 40):
                    if (x.get('stats') or {}).get('sp'):
                        t = dt.datetime.fromisoformat(x['date']).replace(hour=21, tzinfo=ET).timestamp()
                        t = (S['G'].get(x['game_id']) or {}).get('t', t); o[x['player_id']] = max(o.get(x['player_id'], 0), t); tips.setdefault(x.get('team') or '', set()).add(t)
            old = {'n': [S['wk'], fin, 2], 'P': o, 'T': {k: sorted(v) for k, v in tips.items() if k}}; save('played.json', old)
        except Exception as e:
            fails.append('played: ' + type(e).__name__)
    S['played'], S['tips'] = old.get('P', {}), old.get('T', {})
    B = lines()
    f = lambda n: t0 - os.path.getmtime(W + n) if os.path.exists(W + n) else 1e9
    I = load('inj.json'); C = load('cbs.json'); K = load('kalshi.json')
    with cf.ThreadPoolExecutor(4) as ex:
        a = ex.submit(tryit, 'inj.json', lambda: injuries(now, S), I) if f('inj.json') > 40 else None
        b = ex.submit(tryit, 'cbs.json', lambda: cbs(S['wk'], S['y']), C) if f('cbs.json') > 3000 else None
        c = ex.submit(tryit, 'kalshi.json', lambda: kalshi([*KS, *KX]), K) if on or f('kalshi.json') > 100 else None
        ex.submit(tryit, 'lu.json', lineups_com, None) if f('lu.json') > 1500 else None
        d = ex.submit(tryit, 'sl.json', sleeper_lines, None) if f('sl.json') > 25 else None
        if f('cal.json') > 80000:
            tryit('cal.json', lambda: calibrate(S), None)
        I = a.result() if a else I; C = b.result() if b else C; K = c.result() if c else K
        if d:
            d.result()
    GR = seed()
    F, own = None, {}
    if PZ:
        try:
            F = season(S, fin)
        except Exception as e:
            F = load('form.json') or None; fails.append(f'season: {type(e).__name__} {str(e)[:70]}')
    S['tune'] = TN
    P, G, used, log = blend(S, B, K, C, I, GR, F, own)
    gc = {k: v for k, v in load('gclose.json').items() if k.split('|')[1] in S['G']}   # what everybody was expected to do when his game started: stays for the rest of the week
    for i, p in P.items():
        for g, z in p.get('g', {}).items():
            gc[f'{i}|{g}'] = z
    for k, z in gc.items():
        i, g = k.split('|')
        if i in P and S['G'][g]['s']:
            P[i].setdefault('g', {})[g] = z
    save('gclose.json', gc)
    ha, pre = load('close.json'), load('pre.json')
    for g, x in S['G'].items():
        if x['s'] == 0 and g in G and 'tt' in G[g]:
            ha[g] = G[g]['tt']
    pre.update(log)
    oc = load('own.json'); oc.update(own)
    save('own.json', {k: v for k, v in oc.items() if k.split('|')[1] in S['G']})
    save('close.json', {g: v for g, v in ha.items() if g in S['G']}); save('pre.json', {k: v for k, v in pre.items() if k.split('|')[1] in S['G']})
    n = 0
    try:
        n = grade()
    except Exception as e:
        fails.append('grade: ' + type(e).__name__)
    src = sorted(used, key=lambda b: -used[b])
    gb = sorted({b for D in B.values() for m in ('spread', 'total') for r in D['mk'].get(m, []) for x in r[3] for b in [D['books'].get(x, x)] if b != 'BettingPros Consensus'} - set(src))
    J = {'at': int(time.time()), 'wk': S['wk'], 'src': {'books': src, 'lines': gb, 'proj': ['Sleeper'] + (['CBS Sports'] if C else []) + (['Lineups.com'] if load('lu.json').get('at', 0) > time.time() - 8 * 3600 else []), 'inj': I.get('ok', []) + ['Sleeper'],
        'more': [n for n, q in (('VSiN', 'vsin.json'), ('ScoresAndOdds', 'splits.json')) if f(q) < 7200 and load(q).get('read', 1)]}, 'stats': STATS, 'P': P, 'G': G, 'gs': S.get('_gs', {}), 'tune': {k: v for k, v in TN.items() if re.match(r'match|lv_|lk|pp_', k)}, 'w': (GR or {}).get('w')}
    z = load('seats.json')
    if PZ and time.time() - z.get('at', 0) < 60:
        print(f"{len(z['seats'])} pricers: " + ', '.join(f'{a} {c}/{b}' for a, b, c in z['seats']) + ''.join(' | ' + t for t in z['flags'][:6]))
    old = load('nba.json')
    save('nba.json', J)
    same = {k: v for k, v in old.items() if k != 'at'} == {k: v for k, v in json.loads(json.dumps(J)).items() if k != 'at'}
    if load('lu.json').get('err') and f('lu.json') < 30:
        print('Lineups.com:', load('lu.json')['err'])
    print(f"on: {len(on)} | {'full' if full else 'quick'} {time.time() - t0:.0f} s | {len(P)} players, {sum('l' in p for p in P.values())} with lines, {len(src)} + {len(gb)} books, {sum('i' in p for p in P.values())} on the injury report, {sum('lv' in p for p in P.values())} live | graded {n}" + (' | FAILED ' + '; '.join(fails) if fails else ''))
    print('same' if same else 'new')
    return 0


if __name__ == '__main__':
    a = (sys.argv[1:] or ['full'])[0]
    if a == 'grades':
        graders(); sys.exit(0)
    if a in ('books', 'lines', 'full'):
        c = books(a == 'lines')
        if a != 'full':
            sys.exit(c)
    sys.exit(run(a == 'full'))
