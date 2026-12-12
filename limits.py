import hashlib,os,sys,json,subprocess as sp,shutil,threading
from pathlib import Path
root=Path(__file__).resolve().parent
work=Path(os.environ['USERPROFILE'])/'AppData/Local/LLMSessionEmpty'
QUERY_FLAGS=sp.CREATE_NO_WINDOW | sp.BELOW_NORMAL_PRIORITY_CLASS

dual=(root/'dual-codex.enabled').is_file()

def codex_env(name):
    if not dual:return None
    config=json.loads((root/'dual-codex.enabled').read_text() or '{}')
    second=(name=='Codex2') != bool(config.get('reverse'))
    folder=Path(os.environ['LOCALAPPDATA'])/'LLM-Session'/('Codex2' if second else 'Codex1')
    if not folder.is_dir():raise PermissionError('profile')
    return dict(os.environ,CODEX_HOME=str(folder))

def run(args,timeout=45,*,lookup=False,env=None):
    work.mkdir(exist_ok=True)
    return sp.run(args,env=env,cwd=work,capture_output=True,text=True,encoding='utf8',errors='replace',creationflags=QUERY_FLAGS if lookup else sp.CREATE_NO_WINDOW,timeout=timeout)
def codex():
    config=root/'codex.path'
    if config.is_file():
        exe=Path(config.read_text(encoding='utf-8-sig').strip())
        if exe.is_file():return str(exe)
    exe=shutil.which('codex.exe')
    if exe:return exe
    location=run(['powershell.exe','-NoProfile','-Command','(Get-AppxPackage OpenAI.Codex).InstallLocation'],lookup=True).stdout.strip()
    if not location:raise FileNotFoundError()
    return str(Path(location)/'app/resources/codex.exe')
def query(name='Codex',*,identify=False):
    work.mkdir(exist_ok=True)
    with sp.Popen([codex(),'app-server','--stdio'],env=codex_env(name),cwd=work,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,text=True,encoding='utf8',creationflags=QUERY_FLAGS) as p:
        timer=threading.Timer(35,p.kill)
        timer.start()
        try:
            def request(method,id=None,params=None):
                d=dict(method=method)
                if id:d['id']=id
                if id:d['params']=params or {}
                print(json.dumps(d),file=p.stdin,flush=True)
                if id:
                    for line in p.stdout:
                        j=json.loads(line)
                        if j.get('id')==id:
                            if 'error' in j:raise RuntimeError(j['error']['message'][:140])
                            return j['result']
                    raise RuntimeError('no response')
            request('initialize',1,{'capabilities':{'experimentalApi':True} if dual else {},'clientInfo':{'name':'session_watch','version':'1.0'}})
            request('initialized')
            if (request('account/read',2).get('account') or {}).get('type')!='chatgpt':raise PermissionError('login')
            if dual:
                entries=request('accountSession/list',4,{'refreshWorkspaceMetadata':False})['sessions']
                uid=next((x.get('userId') for x in entries if x['isActive']),None)
                if not uid:raise PermissionError('missing account')
                owner=hashlib.sha256(uid.encode()).hexdigest()
                if identify:return owner
                expected=json.loads((root/'dual-codex.enabled').read_text())
                if expected['Codex']==expected['Codex2'] or expected[name]!=owner:
                    raise PermissionError('account mismatch')
            d=request('account/rateLimits/read',3)
            return d.get('rateLimitsByLimitId') or {'codex':d['rateLimits']}
        finally:
            timer.cancel()
            p.terminate()
if __name__=='__main__':
    for k,v in query().items():
        print(k,v.get('planType'),v.get('primary'),v.get('secondary'))
