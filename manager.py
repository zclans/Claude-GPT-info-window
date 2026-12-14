from limits import *
from claude_usage import cli,auth,isolated_usage
import time,threading,http.server,datetime as dt
import sqlite3,logging
from contextlib import closing
PORT=18751
USAGE_INTERVAL=5*60
names=['Claude','Codex']+(['Codex2'] if dual else [])
lock=threading.RLock()
path=root/'state.json'
state=json.loads(path.read_text(encoding='utf8')) if path.exists() else {**{n:{'on':True} for n in names},'logs':[]}
if dual:state.setdefault('Codex2',{'on':True})
else:state.pop('Codex2',None)
events={n:threading.Event() for n in names}
def now():return int(time.time())
def local(t):return dt.datetime.fromtimestamp(t,dt.timezone(dt.timedelta(hours=9)))
def allowed(t):return 11<=local(t).hour<23

def usage_pause(t):
    current=local(t)
    if 5<=current.hour<11:
        opening=current.replace(hour=11,minute=0,second=0,microsecond=0)
        return int(opening.timestamp())-t
    return 0

HISTORY_SECONDS=90*86400
history_path=root/'usage_history.sqlite'

def record_usage(samples):
    # Never store prompts, account identifiers or raw API responses here.
    cutoff=now()-HISTORY_SECONDS
    try:
        with closing(sqlite3.connect(history_path,timeout=1)) as db,db:
            db.execute('''CREATE TABLE IF NOT EXISTS usage_history (
                checked_at INTEGER NOT NULL, service TEXT NOT NULL,
                used_percent REAL NOT NULL, weekly_used_percent REAL NOT NULL,
                reset_at INTEGER, weekly_reset_at INTEGER,
                PRIMARY KEY(checked_at,service)) WITHOUT ROWID''')
            db.execute('DELETE FROM usage_history WHERE checked_at<=?',(cutoff,))
            for name,d in samples:
                checked=d.get('checked') or 0
                if checked<=cutoff or d.get('used') is None or d.get('weekly') is None:continue
                db.execute('INSERT OR IGNORE INTO usage_history VALUES (?,?,?,?,?,?)',
                           (checked,name,d['used'],d['weekly'],d.get('reset'),d.get('weeklyReset')))
    except sqlite3.Error:
        # A locked history file must not block future quota checks or sends.
        logging.exception('Usage history write failed')

def maintain_history():
    # Also prune while all accounts are paused or offline. Retrying the latest
    # successful samples is idempotent, including across service restarts.
    with lock:
        samples=[(n,dict(state[n])) for n in names]
    record_usage(samples)

def save():
    with lock:
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state,ensure_ascii=False),encoding='utf8')
        tmp.replace(path)
def report(n,msg,**fields):
    with lock:
        d=state[n]
        if d.get('msg')!=msg:
            state['logs']=[[now(),n,msg]]+[r for r in state['logs'] if r[0]>now()-2592000][:499]
        d.update(msg=msg,**fields)
        save()
        if 'checked' in fields and history_enabled:
            record_usage([(n,fields)])

history_enabled=False
def check(n):
    if n=='Claude':
        method,plan,ok=auth()
        if not ok or method!='claude.ai' or plan!='pro':raise PermissionError()
        return isolated_usage(lambda: usage_pause(now()))
    v=query(n)['codex']
    a,b=v['primary'],v['secondary']
    if a['windowDurationMins']!=300 or b['windowDurationMins']!=10080:raise ValueError()
    return a['usedPercent'],a.get('resetsAt'),b['usedPercent'],b.get('resetsAt')
def send(n):
    if n=='Claude':
        result=run([cli,'-p','Reply only OK','--model','haiku','--effort','low','--tools','','--no-session-persistence','--strict-mcp-config','--setting-sources','local','--no-chrome','--system-prompt','Reply only OK.','--output-format','json'],90)
        return result.returncode==0 and json.loads(result.stdout)['result'].strip()=='OK'
    result=run([codex(),'exec','--ignore-user-config','--ephemeral','--skip-git-repo-check','--sandbox','read-only','-m','gpt-6-luna','-c','model_reasoning_effort="low"','Reply only OK. Do not use tools.'],90,env=codex_env(n))
    return result.returncode==0 and result.stdout.strip()=='OK'
def decide(d,t,used,reset,weekly):
    if weekly>=100:return '주간 한도 소진',USAGE_INTERVAL
    if reset and reset>t:
        return '사용 중 · 초기화 대기',min(USAGE_INTERVAL,reset+180-t)
    if used!=0:return '한도 반영 대기',180
    if d.get('hold',0)>t:return '중복 방지 대기',min(USAGE_INTERVAL,d['hold']-t)
    due=max(reset or 0,d.get('lastReset',0))+180
    if t<due:return '초기화 후 3분 대기',due-t
    if not allowed(t):
        return '자동 전송 시간 외',USAGE_INTERVAL
    return '전송',0
WINDOW_SECONDS=5*3600
VERIFY_SECONDS=10

def quota_timing(n,d,t,used,raw,weekly):
    # An unused Codex window may return "now + 5h" on every read. Never
    # persist that projection as a real deadline. A fixed zero-use reset
    # becomes distinguishable on the next poll even with rounded percentages.
    codex_account=n!='Claude'
    projected=codex_account and used==0 and raw and abs(raw-t-WINDOW_SECONDS)<=5
    reset=None if projected else raw
    previous=d.get('lastReset') or 0
    if reset:
        previous=reset
    elif not previous or (codex_account and previous>t):
        # Includes migration from a previously cached projected reset.
        previous=t
    d['lastReset']=previous
    msg,delay=decide(d,t,used,reset,weekly)
    if projected:
        # Require a fresh pair of advancing samples before a paid request.
        prior=d.get('candidateReset')
        elapsed=t-(d.get('checked') or 0)
        verified=(prior and 6<=elapsed<=30 and abs(raw-prior-elapsed)<=2)
        if not verified and not delay:
            msg,delay='세션 시작 여부 재확인',VERIFY_SECONDS
        elif not prior and delay:
            delay=min(delay,VERIFY_SECONDS)
    elif codex_account and reset and reset>t and weekly<100:
        # Take the first sample just before the three-minute deadline.
        delay=min(delay,reset+180-VERIFY_SECONDS-t)
    return msg,delay,dict(used=used,reset=reset,weekly=weekly,
                          checked=t,candidateReset=raw if projected else None,
                          idle=used==0 and not reset)

def tick(n):
    d=state[n]
    if not d['on']:return 60
    pause=usage_pause(now())
    if pause:
        report(n,'사용량 조회 중지 · 11시 재개')
        return pause
    sample=check(n)
    if sample is None:
        report(n,'사용량 조회 중지 · 11시 재개')
        return usage_pause(now())
    used,r,w,wr=sample
    t=now()
    if not (0<=used<=100 and 0<=w<=100):raise ValueError()
    with lock:
        if not d['on']:return 60
        msg,delay,fields=quota_timing(n,d,t,used,r,w)
        fields['weeklyReset']=wr
        if delay:
            report(n,msg,**fields)
            return delay
        if not allowed(now()):
            report(n,'자동 전송 시간 외',**fields)
            return USAGE_INTERVAL
        if any(work.iterdir()) or any(os.getenv(k) for k in ['ANTHROPIC_API_KEY','ANTHROPIC_AUTH_TOKEN','OPENAI_API_KEY','ANTHROPIC_BASE_URL','CLAUDE_CODE_OAUTH_TOKEN']):
            report(n,'작업 폴더 또는 인증 환경 점검 필요',**fields)
            return USAGE_INTERVAL
        report(n,'전송 시도',hold=t+18000,attempt=t,**fields)
    try:ok=send(n)
    except Exception:ok=False
    report(n,'OK 수신 · 한도 재확인 예정' if ok else '전송 미확인 · 중복 발송 보류',result=ok)
    return 180 if n=='Claude' else 15
QUERY_GAP=30
anchor=now()

def slot(n,t):
    first=anchor+(QUERY_GAP*names.index(n))
    return t+(first-t)%USAGE_INTERVAL

def priority_deadline(d,t,regular):
    # An initial or resumed lookup must not delay a pending reset check.
    if not allowed(t):return regular
    reset=d.get('reset') or d.get('lastReset')
    if not reset or d.get('hold',0)>t or (d.get('weekly') or 0)>=100:return regular
    return min(regular,max(t,reset+180))

def worker(n):
    global anchor
    event=events[n]
    until=priority_deadline(state[n],now(),anchor+(QUERY_GAP*names.index(n)))
    while True:
        t=now()
        if t<until and not event.is_set():
            event.wait(min(5,until-t))
            continue
        event.clear()
        if not state[n]['on']:
            event.wait(60)
            until=now()
            continue
        if t-until>QUERY_GAP:
            # Both timers may have expired while Windows was asleep.
            with lock:
                if t-anchor>QUERY_GAP:anchor=t
                until=priority_deadline(state[n],t,anchor+(QUERY_GAP*names.index(n)))
            if until>t:continue
        try:delay=tick(n)
        except PermissionError:
            report(n,'구독 로그인 확인 필요')
            delay=180
        except Exception as e:
            detail=str(e) if n=='Claude' and type(e)==RuntimeError else type(e).__name__
            report(n,'조회 실패 · 전송 보류 ('+detail+')',failed=now())
            delay=USAGE_INTERVAL
        finished=now()
        # Extra checks (reset, retry, post-send) do not shift the regular slots.
        pause=usage_pause(finished)
        if pause:
            until=finished+pause+QUERY_GAP*names.index(n)
            continue
        until=min(finished+delay,slot(n,finished+1))
        # Don't postpone the first eligible send past the opening of the window.
        if local(finished).hour<11:
            opening=local(finished).replace(hour=11,minute=0,second=0,microsecond=0)
            if int(opening.timestamp())<until:
                until=priority_deadline(state[n],int(opening.timestamp()),until)
class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def valid(self):return self.headers.get('Host')==f'127.0.0.1:{PORT}'
    def reply(self,data,kind='application/json'):
        self.send_response(200)
        self.send_header('Content-Type',kind+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if not self.valid():return self.send_error(403)
        if self.path=='/':return self.reply((root/'index.html').read_bytes(),'text/html')
        if self.path=='/state':
            with lock:self.reply(json.dumps(state).encode())
        else:self.send_error(404)
    def do_POST(self):
        if not self.valid() or self.headers.get('Origin')!=f'http://127.0.0.1:{PORT}' or self.headers.get('X-Local')!='1':return self.send_error(403)
        n=self.path[1:]
        if n not in names:return self.send_error(404)
        with lock:
            state[n]['on']=not state[n]['on']
            report(n,'조회 대기' if state[n]['on'] else '일시정지')
            events[n].set()
        self.reply(b'{}')
if __name__=='__main__':
    work.mkdir(exist_ok=True)
    server=http.server.ThreadingHTTPServer(('127.0.0.1',PORT),Page)
    history_enabled=True
    maintain_history()
    def prune_loop():
        while True:
            time.sleep(USAGE_INTERVAL)
            maintain_history()
    threading.Thread(target=prune_loop,daemon=True).start()
    for n in names:threading.Thread(target=worker,args=(n,),daemon=True).start()
    server.serve_forever()
