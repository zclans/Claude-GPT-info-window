from limits import *
import re,time
from datetime import datetime,timedelta,timezone
import pyte
from winpty import PtyProcess
cli=shutil.which('claude.exe') or next(
    (Path.home()/'AppData/Local/Microsoft/WinGet/Packages').glob('Anthropic.ClaudeCode_*/claude.exe'),
    Path.home()/'.local/bin/claude.exe')
def auth():
    a=json.loads(run([cli,'auth','status'],lookup=True).stdout)
    return (a.get('authMethod'),a.get('subscriptionType'),a.get('loggedIn'))
def lower_pty_priority(pid):
    # ConPTY does not expose creation flags. Target only our own CLI process.
    import ctypes as c
    from ctypes import wintypes as w
    k=c.windll.kernel32
    k.OpenProcess.restype=w.HANDLE
    h=w.HANDLE(k.OpenProcess(0x0200,False,pid))
    if h:
        try:k.SetPriorityClass(h,sp.BELOW_NORMAL_PRIORITY_CLASS)
        finally:k.CloseHandle(h)

def screen_usage(debug=False):
    work.mkdir(exist_ok=True)
    if any(work.iterdir()): raise ValueError('workspace')
    env=dict(os.environ,LANG='en_US.UTF-8',LC_ALL='en_US.UTF-8',DISABLE_TELEMETRY='1',CLAUDE_CODE_DISABLE_TERMINAL_TITLE='1')
    p=PtyProcess.spawn([str(cli),'--strict-mcp-config','--setting-sources','local','--no-chrome','--effort','low','--model','haiku'],cwd=str(work),env=env,dimensions=(50,140))
    lower_pty_priority(p.pid)
    screen=pyte.Screen(140,50)
    stream=pyte.Stream(screen)
    def reader():
        try:
            while p.isalive():
                data=p.read(16384)
                if data:stream.feed(data)
        except Exception:pass
    threading.Thread(target=reader,daemon=True).start()
    start=time.time()
    sent=False
    done=set()
    try:
        while time.time()-start<(11 if debug else 25):
            time.sleep(.25)
            s='\n'.join(i.strip() for i in screen.display if i.strip())
            if not sent and 'Claude Pro' in s and re.search(r'^[>❯]',s,re.M) and time.time()-start>2:
                time.sleep(.6)
                p.write('/usage')
                time.sleep(.45)
                if '/usage' not in '\n'.join(screen.display):raise RuntimeError('command not visible')
                p.write('\r')
                sent=True
            if 'Current session' in s and ('Current week' in s or 'weekly' in s.lower()):
                time.sleep(.7)
                return '\n'.join(i.strip() for i in screen.display if i.strip()).split('Current session')[-1].split("What's contributing")[0]
        raise RuntimeError('usage unavailable')
    finally:
        if sent and p.isalive():
            try:
                p.write('\x1b')
                time.sleep(.3)
                p.write('\x03')
                time.sleep(.3)
                if p.isalive():p.write('\x03')
                time.sleep(.5)
            except Exception:pass
        try:p.close(force=True)
        except OSError:
            if p.isalive():raise
def weekly_reset(week,now=None):
    m=re.search(r'resets?\s+([a-z]{3})[a-z]*\s+(\d{1,2}),?\s+(?:at\s+)?(\d{1,2})(?::(\d\d))?\s*(am|pm)?\s*\((Asia/Seoul|KST|UTC)\)',week,re.I)
    if not m:return None
    zone=timezone.utc if m[6].upper()=='UTC' else timezone(timedelta(hours=9))
    cur=datetime.fromtimestamp(now if now is not None else time.time(),zone)
    months='jan feb mar apr may jun jul aug sep oct nov dec'.split()
    if m[1].lower() not in months:return None
    hour=int(m[3])
    if m[5]:hour=hour%12+(12 if m[5].lower()=='pm' else 0)
    for year in (cur.year,cur.year+1):
        try:end=datetime(year,months.index(m[1].lower())+1,int(m[2]),hour,int(m[4] or 0),tzinfo=zone)
        except ValueError:continue
        if cur<end<=cur+timedelta(days=7,minutes=1):return int(end.timestamp())
    return None
def parse(s):
    section,week=re.split('Current week',s,maxsplit=1,flags=re.I)
    def pct(part):
        match=re.search(r'(\d+)%\s*(used|left|remaining)',part,re.I)
        if not match:raise ValueError('percentage')
        v=int(match[1])
        return v if match[2].lower()=='used' else 100-v
    w=pct(week)
    wr=weekly_reset(week)
    if re.search('not started|no usage|starts when|not used',section,re.I):return 0,None,w,wr
    v=pct(section)
    if not v and 'reset' not in section.lower():return 0,None,w,wr
    m=re.search(r'resets?\s+(?:at\s+)?(\d{1,2})(?::(\d\d))?\s*(am|pm)?\s*\((Asia/Seoul|KST|UTC)\)',section,re.I)
    if not m:raise ValueError('reset')
    h=int(m[1])
    if m[3]:h=h%12+(12 if m[3].lower()=='pm' else 0)
    cur=datetime.now()
    end=cur.replace(hour=h,minute=int(m[2] or 0),second=0,microsecond=0)
    if m[4].upper()=='UTC':end+=timedelta(hours=9)
    end=cur+(end-cur)%timedelta(days=1)
    if end-cur>timedelta(hours=5,minutes=2):raise ValueError('stale')
    return v,int(end.timestamp()),w,wr
def isolated_usage(paused):
    exe=Path(sys.executable).with_name('python.exe')
    for attempt in range(2):
        if paused():return None
        try:
            result=run([exe,Path(__file__).resolve()],40,lookup=True)
            if result.returncode==0:return json.loads(result.stdout)
            reason=result.stdout.strip()
            if not re.fullmatch(r'[a-zA-Z_]+:\w+:\d+:-?\d+',reason):reason='usage'
        except (sp.TimeoutExpired,OSError,ValueError) as e:
            reason=type(e).__name__
        if not attempt:time.sleep(8)
    raise RuntimeError(reason)

if __name__=='__main__':
    try:
        print(json.dumps(parse(screen_usage())))
    except Exception as exc:
        import traceback
        frame=traceback.extract_tb(exc.__traceback__)[-1]
        print(f'{type(exc).__name__}:{frame.name}:{frame.lineno}:{getattr(exc,"winerror",0) or 0}')
        sys.exit(1)
