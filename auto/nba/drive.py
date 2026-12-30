"""Keeps nba.json fresh around the clock: one GitHub run after another. The books' pages are read again every ten minutes, live game lines every
minute and a half while games are on, everything else every 20 seconds during games and every 45 seconds otherwise. The result goes to the branch 'feed'."""
import datetime as dt, json, os, shutil, subprocess, sys, time
from zoneinfo import ZoneInfo
W, HERE, R, WF = '/tmp/nba_pull/', os.path.dirname(os.path.abspath(__file__)) + '/', os.environ['GITHUB_REPOSITORY'], 'nba.yml'
t0, LEN = time.time(), 50 * 60
APP = ['https://fantasylines.github.io/?league=1443474986583994368']   # the league the gap check opens
say = lambda *a: print(dt.datetime.now(ZoneInfo('America/New_York')).strftime('%-I:%M:%S %p'), *a, flush=True)


def gh(*a):
    r = subprocess.run(['gh', 'api', *a], capture_output=True, text=True, timeout=60)
    if r.returncode:
        say('gh:', (r.stderr or r.stdout).strip()[:200])
    return r.stdout.strip() if not r.returncode else ''


def push():
    """The branch holds the file once under its own name and once under each 15 seconds of the next hour and a half, because the file server keeps a name for five minutes."""
    D, s = '/tmp/nfeed/', int(time.time() // 15)
    shutil.rmtree(D, ignore_errors=True); os.makedirs(D)
    for n in ['nba.json'] + [f'n{k}.json' for k in range(s - 8, s + 360)]:
        os.link(W + 'nba.json', D + n)
    for n in ('grade.json', 'seats.json', 'hist.json', 'gaps.json', 'lineups.json'):
        if os.path.exists(W + n):
            shutil.copy(W + n, D + n)
    r = subprocess.run('cd /tmp/nfeed && git init -q -b feed && git add . && git -c user.name=pull -c user.email=noreply@github.com commit -q -m feed && git push -q -f "https://x-access-token:$GH_TOKEN@github.com/$GITHUB_REPOSITORY" feed', shell=True, capture_output=True, text=True, timeout=120)
    if r.returncode:
        say('push failed', r.stderr.replace(os.environ.get('GH_TOKEN', '-'), '***')[-200:])
    return not r.returncode


def age(n):
    p = W + n
    return time.time() - os.path.getmtime(p) if os.path.exists(p) else 1e9


def newest():
    """The newest version of the readers, without waiting for the next run."""
    subprocess.run(f'cd "$GITHUB_WORKSPACE" && git fetch -q --depth 1 origin main && git checkout -q -f FETCH_HEAD && cp auto/nba/* {HERE}', shell=True, timeout=60, capture_output=True)


os.makedirs(W, exist_ok=True)
if age('grade.json') > 1e8:   # a fresh machine without its memory: the marks live in the feed too
    subprocess.run(f'curl -sf -m 20 "https://raw.githubusercontent.com/{R}/refs/heads/feed/grade.json" -o {W}grade.json || rm -f {W}grade.json', shell=True)
bg, last, sent, on, bad, ok, n = {}, {'books': time.time() - min(600, max(0, age('books.json'))), 'lines': 0}, 0, 0, 0, 0, 0
say(os.environ['GITHUB_EVENT_NAME'], f"books {age('books.json') / 60:.0f} min old")
while time.time() - t0 < LEN or bg.get('books') and bg['books'].poll() is None and time.time() - t0 < LEN + 300:
    a = time.time()
    for k, p in list(bg.items()):
        if p.poll() is not None:
            out = open(f'/tmp/{k}.txt').read().strip()
            if k != 'lines' or p.returncode:
                say(k, f'exit {p.returncode}:', out[-600:].replace('\n', ' | '))
            del bg[k]
            if k == 'books' and a - t0 < LEN - 200:   # after every full read a phone opens the app and looks for odds that don't fit
                bg['gaps'] = subprocess.Popen(['timeout', '170', 'node', HERE + 'gaps.js', W + 'gaps.json', *APP], stdout=open('/tmp/gaps.txt', 'w'), stderr=subprocess.STDOUT)
    for k, gap in (('books', 600), ('lines', 90)):
        if k not in bg and a - last[k] >= gap - 1 and (k == 'books' or on) and a - t0 < LEN - 300:
            last[k] = a
            bg[k] = subprocess.Popen(['timeout', '600', sys.executable, '-I', HERE + 'auto_nba.py', k], stdout=open(f'/tmp/{k}.txt', 'w'), stderr=subprocess.STDOUT)
    try:
        n += 1
        if n % 8 == 0 and 'books' not in bg:
            newest()
        r = subprocess.run([sys.executable, '-I', HERE + 'auto_nba.py', 'quick'], capture_output=True, text=True, timeout=120)
        out = r.stdout.strip().splitlines()
        if r.returncode == 3:
            say('no season right now'); sys.exit(0)
        bad = 0 if not r.returncode else bad + 1
        if r.returncode:
            say('look failed:', r.stderr[-700:])
        else:
            on = int(out[-2].split('on: ')[1].split(' ')[0])
            if out[-1] == 'new' or time.time() - sent > 300:
                if push():
                    sent, ok = time.time(), ok + 1
            if ok == 1 and len(out) > 2:
                say(out[-3][:1500])
            if ok <= 2 or 'FAILED' in out[-2] or 'graded 0' not in out[-2] or int(a - t0) % 300 < 22:
                say(f'{time.time() - a:.0f} s,', ' | '.join(out[-2:])[-420:])
    except Exception as e:
        bad += 1; say('look failed', type(e).__name__, str(e)[:120])
    if bad > 20:
        break
    time.sleep(max(1, (20 if on else 45) - (time.time() - a)))
# GitHub switches a scheduled workflow off after 60 days without activity in the repository. Switching it on again in every run keeps the season going when nobody pushes
gh('-X', 'PUT', f'repos/{R}/actions/workflows/{WF}/enable')
if gh(f'repos/{R}/actions/workflows/{WF}/runs?per_page=10', '-q', '[.workflow_runs[]|select(.status=="pending" or .status=="queued" or .status=="waiting")]|length') in ('', '0'):
    gh('-X', 'POST', f'repos/{R}/actions/workflows/{WF}/dispatches', '-f', 'ref=main'); say('started the next one')
sys.exit(0 if ok else 1)
