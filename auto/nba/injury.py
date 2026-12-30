"""Who plays: every injury note about a player, put in order of time, and what such notes were worth this season.
The chances were counted on 13,768 notes (RotoWire and FantasyPros) and 478 games of October to December 2026, for the 245 players with 8 points a game and more."""
import datetime as dt, re
from zoneinfo import ZoneInfo
ET = ZoneInfo('America/New_York')
DAY = r'(?:mon|tues|wednes|thurs|fri|satur|sun)day'
DAYS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
KIND = [(n, re.compile(r, re.I)) for n, r in (   # the first that fits, in the headline, else in the text
    ('season', r"\b(?:out for (?:the )?(?:season|year)|season-ending|(?:rest|remainder) of the season|done for (?:the )?(?:season|year))\b"),
    ('a', r"\b(?:after (?:a )?brief (?:exit|absence)|return(?:s|ed) to (?:the )?(?:\w+day's )?(?:game|contest|action|floor|win|loss)|checks back in)\b"),   # was hurt and came back in the same game
    ('exit', r"\b(?:won't return|will not return|doesn't return|does not return|not returning|questionable to return|doubtful to return|exits?|leaves|heads? to (?:the )?locker room|left (?:the|\w+day's) game)\b"),
    ('weeks', r"\b(?:re-?evaluated in|out (?:at least )?(?:\w+ ){0,2}weeks?|indefinitely|miss (?:at least )?(?:\w+ ){0,3}weeks?|multiple weeks|undergoes|surgery|week-to-week)\b"),
    ('gl', r"\b(?:g league|two-way)\b"),
    ('q', r"\b(?:game-time (?:call|decision)|questionable|iffy|uncertain|in question|up in the air|gtd|could (?:miss|return|play|sit))\b"),
    ('d', r"\b(?:doubtful|unlikely (?:for|to)|not expected to play|not likely)\b"),
    ('p', r"\b(?:probable|expected to (?:play|return|suit up)|likely to (?:play|return|suit up)|likely (?:available|back)|on track (?:to|for)|should play|trending toward|set to (?:play|return)|expects to|plans to play|hopeful)\b"),
    ('o', r"\b(?:won't (?:play|suit up|be available|go|start)|will not (?:play|return|suit up|be available)|ruled out|remain(?:s|ing)? (?:out|sidelined)|still (?:out|sidelined)|sitting (?:out)?|sits|will (?:miss|sit)|out (?:again |for |sick |vs|against )?(?:again )?" + DAY + r"|listed out|out (?:again|for|against|vs)|not playing|resting|will rest|rests|sidelined|held out|downgraded to out|listed as out|expected to miss|set to miss|to miss|unavailable|inactive|another absence|absence coming|scratched|absent " + DAY + r")\b"),
    ('a', r"\b(?:will play|cleared|good to go|green light|available|not (?:listed )?on (?:the )?(?:team's )?injury report|off (?:of )?(?:the )?injury report|absent from injury report|omitted from injury report|removed from injury report|will (?:return|start|suit up|be available)|starting|starts|in starting|(?:officially|deemed) available|return(?:s|ing)? (?:to action|to lineup|" + DAY + r")|back in (?:the )?(?:lineup|action)|active|playing " + DAY + r"|plays|not starting|coming off (?:the )?bench|to (?:the )?bench|bench role|gets? the (?:start|nod))\b"),
    ('hurt', r"\b(?:late addition to injury report|dealing with|nursing|sprain|sore|mri|diagnosed)"))]
NUM = {'a': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'a few': 3, 'several': 4, 'multiple': 3, 'couple': 2, 'a couple': 2, '1-2': 1.5, '2-3': 2.5, '3-4': 3.5, '4-6': 5, '2-4': 3, '6-8': 7,
       'one to two': 1.5, 'two to three': 2.5, 'three to four': 3.5, 'four to six': 5, 'six to eight': 7}
WEEKS = re.compile(r"\b(1-2|2-3|3-4|4-6|2-4|6-8|one to two|two to three|three to four|four to six|six to eight|one|two|three|four|five|six|seven|eight|\d|a|a few|several|multiple|(?:a )?couple)[- ](?:more |additional |of )?weeks?\b", re.I)


def read(head, text, t):
    """One note: (kind, the day it speaks about or '', weeks he is out or 0)."""
    k = next((n for part in (head, text) for n, r in KIND if r.search(part or '')), '')
    s = f'{head} | {text}'.lower()
    dd = re.search(DAY, s)
    on = dt.datetime.fromtimestamp(t - 4 * 3600, ET).date()
    d = (on + dt.timedelta(days=(DAYS.index(dd[0]) - on.weekday()) % 7)).isoformat() if dd else ''
    w = WEEKS.search(s) if k in ('weeks', 'o', '') and re.search(r're-?evaluat|miss|out|sidelined|return', s) else None
    n = 0
    if w:
        n = NUM.get(w[1].lower()) or (int(w[1]) if w[1].isdigit() else 0)
        k = 'weeks' if k != 'o' or not d else k
    return k, d, n


# chance for the next game by what the newest note says, and how it moves in the last hours: ((hours before the tip, chance), ...)
NEXT = {'a': ((.6, .99), (1.5, .98), (4, .96), (99, .94)), 'p': ((1.5, .95), (99, .93)), 'q': ((.5, .53), (1.5, .64), (99, .59)), 'd': ((4, .03), (99, .08)), 'o': ((99, .01),), 'exit': ((99, .55),), 'hurt': ((99, .8),),
        '': ((.6, .99), (4, .985), (99, .97))}
# the games after that one: 2nd, 3rd... from now
LATER = {'a': (.88, .87, .87, .86, .86), 'p': (.83, .83, .83, .83, .83), 'q': (.76, .79, .81, .82, .83), 'd': (.48, .6, .67, .71, .74), 'exit': (.68, .73, .77, .8, .82), 'hurt': (.75, .77, .79, .8, .81), '': (.93, .92, .91, .9, .89)}
GONE = {1: (.53, .62, .65, .66, .67, .68), 2: (.24, .3, .38, .43, .5, .56), 5: (.1, .19, .27, .34, .42, .49)}   # sat out the last 1, 2 to 4, 5 and more games and nobody writes about him
OUT2 = {0: (.5, .61, .66, .68, .7), 1: (.35, .48, .57, .64, .68), 2: (.25, .44, .58, .65, .7)}   # out for the next one, after missing 0, 1, 2 and more
BACK = ((-10, .02), (-2, .08), (3, .18), (8, .43), (15, .55), (999, .78))   # days since the date he should be looked at again


def outlook(rows, now, tips, last=0, sat=0, off=None):
    """Chance for each of his team's next games. rows: [source, kind, day it speaks about, unix time, weeks]; tips: unix times; last = his team's last tip; sat = games in a row he missed (0 = he played in the last one);
    off = [status, since when] in the NBA's own report for the next game: o, d, q, p, a, or 'clear' = his team has handed in its list and he isn't on it."""
    if not tips:
        return [], ''
    d1, h = dt.datetime.fromtimestamp(tips[0], ET).date().isoformat(), (tips[0] - now) / 3600
    R = sorted((r for r in rows if r[1] and r[3] <= now), key=lambda r: r[3])
    back = 0
    for r in R:   # weeks away: stands until somebody says he is in
        if r[1] == 'season':
            back = 9e12
        elif r[1] == 'weeks' and r[4]:
            back = r[3] + r[4] * 7 * 86400
        elif r[1] == 'weeks':
            back = max(back, r[3] + 21 * 86400)
        elif r[1] in 'apq' and r[1]:
            back = 0
    # who left a game hurt: the day in that note is the day he left, the question is the next game
    N = [r for r in R if r[1] in NEXT and (r[2] == d1 or (not r[2] or r[1] == 'exit' and not any(q[1] == 'a' and r[3] < q[3] < r[3] + 36000 for q in R)) and r[3] > last + (0 if r[1] in ('exit', 'hurt') else 7200))]
    k = N[-1][1] if N else ''
    if k == 'hurt' and sat:
        k = 'o'
    if off:   # 1,382 past reports: out never played (0 of 939), questionable .6, cleared .98 and more. A note beats 'questionable' (22 of 22), nothing beats 'out'
        f, at = off
        fresh = k in ('a', 'o') and N[-1][3] > at - 1200
        if f == 'o':
            k = 'o'
        elif f in 'dqp':
            k = k if fresh else f
        elif f == 'a' or k or not sat:
            k = 'o' if k == 'o' and fresh and now - N[-1][3] < 2700 else 'exit' if k == 'exit' and f == 'clear' and h > 14 else 'a' if f == 'a' or k or back else ''
        else:   # not on the list, nobody writes about him, and still he sat: half of those play
            return [.5] + [.68] * (len(tips) - 1), 'bench'
        if k in ('a', '') and f in ('a', 'clear'):
            return [.99 if h < 1.5 else .98 if h < 5 else .97] + list((LATER['a' if k else ''] * 2)[:len(tips) - 1]), k
    if back and k not in ('a', 'p', 'q', 'd'):
        o = []
        for t in tips:
            x = (t - back) / 86400
            o.append(0. if back > 9e11 else next(p for d, p in BACK if x < d))
        return [min(o[0], .01 if k == 'o' or h < 30 else .05)] + o[1:], 'weeks'
    if not k and sat:
        z = next((r[1] for r in reversed(R) if r[1] != 'season'), '')
        if z in ('', 'a', 'p'):   # nothing wrong with him as far as anybody wrote: his coach didn't use him. 36 of 38 with a green light and 50 of 65 others played the next one they had a projection for
            return [.9 if z else .78] + [.85 if z else .8] * (len(tips) - 1), 'bench'
        g = GONE[1 if sat == 1 else 2 if sat < 5 else 5]
        return [g[min(i, 5)] for i in range(len(tips))], 'sat'
    p = next(p for x, p in NEXT[k] if h <= x or x == 99)
    L = OUT2[min(sat, 2)] if k == 'o' else LATER[k]
    return [p] + [L[min(i, 4)] for i in range(len(tips) - 1)], k


# ---------- the NBA's official injury report, a new PDF every 15 minutes ----------
TEAMS = {'atlanta hawks': 'ATL', 'brooklyn nets': 'BKN', 'boston celtics': 'BOS', 'charlotte hornets': 'CHA', 'chicago bulls': 'CHI', 'cleveland cavaliers': 'CLE', 'dallas mavericks': 'DAL', 'denver nuggets': 'DEN', 'detroit pistons': 'DET', 'golden state warriors': 'GSW',
         'houston rockets': 'HOU', 'indiana pacers': 'IND', 'la clippers': 'LAC', 'los angeles clippers': 'LAC', 'los angeles lakers': 'LAL', 'memphis grizzlies': 'MEM', 'miami heat': 'MIA', 'milwaukee bucks': 'MIL', 'minnesota timberwolves': 'MIN', 'new orleans pelicans': 'NOP',
         'new york knicks': 'NYK', 'oklahoma city thunder': 'OKC', 'orlando magic': 'ORL', 'philadelphia 76ers': 'PHI', 'phoenix suns': 'PHX', 'portland trail blazers': 'POR', 'sacramento kings': 'SAC', 'san antonio spurs': 'SAS', 'toronto raptors': 'TOR', 'utah jazz': 'UTA', 'washington wizards': 'WAS'}
STATUS = {'Out': 'o', 'Doubtful': 'd', 'Questionable': 'q', 'Probable': 'p', 'Available': 'a'}


def report_url(t):
    """The report that came out at or before this moment."""
    x = dt.datetime.fromtimestamp(t // 900 * 900, ET)
    return f'https://ak-static.cms.nba.com/referee/injury/Injury-Report_{x:%Y-%m-%d_%I_%M%p}.pdf'


def report(pdf, names, nk):
    """(rows, teams): rows = [player's key name, kind, day, reason]; teams = {(day, team)} that have handed in their list. names = every known key name; pdf = the file's bytes."""
    import io, pypdf
    w = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages).split()
    R, T, day, tm, cut = [], set(), '', '', 0
    i = 0
    while i < len(w):
        x = w[i]
        if re.fullmatch(r'\d\d/\d\d/20\d\d', x) and not (i > 1 and w[i - 1] == 'Report:'):
            day = f'{x[6:]}-{x[:2]}-{x[3:5]}'; cut = i + 1
        else:
            for n in (3, 2):
                k = ' '.join(w[i:i + n]).lower()
                if k in TEAMS:
                    tm = TEAMS[k]; i += n - 1; cut = i + 1
                    if w[i + 1:i + 4] != ['NOT', 'YET', 'SUBMITTED']:
                        T.add((day, tm))
                    break
            else:
                if x in STATUS and i:
                    c = next((j for j in range(i - 1, max(cut - 1, i - 6), -1) if w[j].endswith(',')), None)
                    if c is not None and c < i - 0:
                        first = ' '.join(w[c + 1:i])
                        for a in range(c, max(cut - 1, c - 4), -1):   # the family name can have several words
                            n = nk(first + ' ' + ' '.join(w[a:c + 1]).rstrip(','))
                            if n not in names:   # Yang, Hansen is Yang Hansen elsewhere
                                n = nk(' '.join(w[a:c + 1]).rstrip(',') + ' ' + first)
                            if n in names:
                                why = []
                                for y in w[i + 1:i + 14]:
                                    if y.endswith(',') or y in STATUS or re.match(r'\d\d/|[A-Z]{3}@', y):
                                        break
                                    why.append(y)
                                y = re.sub(r'\s*(?:' + '|'.join(TEAMS) + r')\b.*$', '', ' '.join(why), flags=re.I).replace('- ', '-') if why else ''
                                R.append([n, STATUS[x], day, re.sub(r'^(?:Injury/Illness)? ?-', '', y).strip().lower()]); cut = i + 1
                                break
        i += 1
    return R, T


# ---------- reporters on Bluesky (public, no key): the ones who wrote about who plays in December 2026 ----------
WRITERS = {'adamaaronson': 'PHI', 'ginamizell': 'PHI', 'kyleneubeck': 'PHI', 'derekbodner': 'PHI', 'austinkrell': 'PHI', 'jbeede': 'ORL', 'codytaylornba': 'ORL', 'btrowland': 'ATL', 'juliapoe': 'CHI', 'flybyknite': 'LAC', 'lawmurraythenu': 'LAC', 'thucnhi': 'LAL',
           'scottagness': 'IND', 'tonyreast': 'IND', 'anthonyvslater': 'GSW', 'daltonjohnson': 'GSW', 'paulgarcia': 'SAS', 'tomorsborn': 'SAS', 'jmcdonaldsa': 'SAS', 'bystephenm': 'SAS', 'blakemurphy': 'TOR', 'jlewenberg': 'TOR', 'vivekmjacob': 'TOR', 'smithraptorsbeat': 'TOR',
           'byvarunshankar': 'HOU', 'highkin': 'POR', 'joshrobbins': 'WAS', 'jimowczarski': 'MIL', 'omarisankofa': 'DET', 'dannycunningham': 'CLE', 'rotoworld-hoops': '', 'ethosfantasynba': '', 'bbmalerts': '', 'shamsbot': '', 'basketballtalk': '', 'keithsmithnba': ''}
SAYS = [(k, re.compile(r, re.I)) for k, r in (   # shorter than KIND: a post is about many things, so only plain words count
    ('exit', r"\b(?:will not return|won't return|questionable to return|doubtful to return|(?:is )?out for the (?:game|night|rest of)|left the game|to the locker room)\b"),
    ('q', r"\b(?:questionable|game-time (?:decision|call)|gtd)\b"), ('d', r"\bdoubtful\b"), ('p', r"\bprobable\b"),
    ('o', r"\b(?:ruled out|is out|are out|remains? out|still out|(?:both|all) out|OUT|will not play|won't play|will miss|not playing|sidelined|will sit|downgraded to out|not available|unavailable)\b"),
    ('a', r"\b(?:available|will play|cleared|is IN|are IN|will return|good to go|is back|are back)\b"))]
DOUBT = re.compile(r"\?|\bif\b|\b(?:was|were|had been|missed|without|last (?:night|week|season)|when|since|hopes?|hoping|trade|deal|season|could|might|may|potentially|full|asked|shootaround|practice|3-on-3|not on|in place of|\w+['\u2019]s place|start(?:s|ing)? \w+|with .{0,60}\bout\b)\b", re.I)
NOT = re.compile(r"n['\u2019]t\b|\bnot\b|\bno\b|\bnor\b|\bnever\b", re.I)


def post(text, t, who, full, last):
    """What a post says about players: [(player id, kind, day)]. full = {key name: id}, last = {family name: id} for the reporter's own team."""
    O = []
    on = dt.datetime.fromtimestamp(t - 4 * 3600, ET).date()
    for s in re.split(r'(?<=[a-z\d)\]][.!])\s+|\n+|\s[-\u2022|]\s|;', re.sub(r'https?://\S+|[#@]', '', text)):
        u = re.sub(r"\b(Jr|Sr|vs|St)\.", r'\1', s)
        M = []   # everything of interest, in order: players and words
        for m in re.finditer(r"[A-Z][\w'\u2019\u00c0-\u024f-]+(?:\.[A-Z]\.?)?(?: (?:[A-Z][\w'\u2019\u00c0-\u024f-]+))?", u):
            a = m[0].replace('\u2019', "'"); f = re.sub(r"'s?$", '', a)
            k = who(f); i = full.get(k)
            e = m.end()
            if i is None:
                for part in f.split():
                    i = last.get(who(part))
                    if i:
                        break
            if i:
                M.append((m.start(), 'P', i))
        if not M:
            continue
        for k, r in SAYS:
            for m in r.finditer(u):
                if k == 'o' and m[0].lower() == 'out' and m[0] != 'OUT':
                    continue
                if not any(b == 'K' and abs(a - m.start()) < 14 for a, b, _ in M):
                    M.append((m.start(), 'K', k))
        ks = {x for _, b, x in M if b == 'K'}
        if not ks or DOUBT.search(re.sub(r'\([^)]*\)', '', u)) or 'a' in ks and NOT.search(u):
            continue
        d = None
        for q in (u, text):   # the day: in the sentence, else anywhere in the post, else today
            dd = sorted({z.lower() for z in re.findall(DAY + r'|\btomorrow\b|\b(?:tonight|today)\b', q, re.I)})
            if len(dd) == 1:
                z = dd[0]; d = on if z in ('tonight', 'today') else on + dt.timedelta(days=1 if z == 'tomorrow' else (DAYS.index(z) - on.weekday()) % 7)
            if dd:
                break
        else:
            d = on
        if not d:   # two days in one sentence: who knows which
            continue
        M.sort()
        if len(ks) == 1:
            G = [(i, next(iter(ks))) for _, b, i in M if b == 'P']
        else:
            G, hold, first = [], [], M[0][1]   # names first: a word closes the names before it; word first: it opens those after it
            cur = None
            for _, b, x in M:
                if first == 'P':
                    if b == 'P':
                        hold.append(x)
                    else:
                        G += [(i, x) for i in hold]; hold = []
                elif b == 'K':
                    cur = x
                else:
                    G.append((x, cur))
        O += [(i, k, d.isoformat() if k != 'exit' else '') for i, k in G]
    seen = {}
    for i, k, d in O:
        seen.setdefault(i, []).append((k, d))
    return [(i, *v[0]) for i, v in seen.items() if len({k for k, _ in v}) == 1]   # two different words about the same man: better none
