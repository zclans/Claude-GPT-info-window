"""Read-only desktop activity. Keep response previews in memory only."""
import json,re,sqlite3,time,hashlib
from pathlib import Path
from contextlib import contextmanager
from threading import local
from functools import lru_cache
import os
from dataclasses import dataclass,replace
from datetime import datetime

HOME=Path.home()
CODEX=HOME/'.codex'
CLAUDE=HOME/'.claude'
DATA=HOME/'AppData/Local/Claude-Data'
DESKTOP=next(DATA.glob('claude_*/claude-code-sessions'),DATA/'claude-code-sessions')

@dataclass(frozen=True)
class Event:
    key:str
    kind:str
    ts:float
    preview:str=''
    unread:bool=False
    viewed:bool=False

def brief(text):
    text=re.sub(r':codex-annotation\{[^}]*\}', '',str(text or ''))
    text=re.sub(r'~~~.*?~~~|~~~.*$',' ',str(text or ''),flags=re.S)
    text=re.sub(r'\x60{3}.*?\x60{3}|\x60{3}.*$',' ',text,flags=re.S)
    text=re.sub(r'!?\[([^\]]*)\]\([^\n]*?\)|https?://\S+',r'\1',text)
    text=re.sub(r'[*#\x60]|^[- >]+','',text,flags=re.M)
    text=re.sub(r'\s*\n+\s*',' ',text).strip()
    text=re.sub(r'\s+',' ',text)
    parts=re.split(r'(?<=[.!?。])\s+',text)
    if len(parts)>1 and len(parts[0])<12: return ' '.join(parts[:2])[:170]
    return parts[0][:170]

def asks(text):
    return bool(re.search(r'(?:[?？]|(?:알려|선택해|승인해|확인해|답변해|입력해|보내)[ ]?(?:주세요|주십시오)[.!]?)\s*[*_]*$',text.strip()))

def ro(name):
    return sqlite3.connect((CODEX/name).as_uri()+'?mode=ro',uri=True,timeout=.5)

_reader=local()

@contextmanager
def snapshot(name):
    # Keep SQLite's page cache, but never hold a read transaction between polls.
    path=CODEX/name
    info=path.stat()
    identity=(path,info.st_ino,info.st_ctime_ns)
    previous,db=getattr(_reader,name,(None,None))
    if previous!=identity:
        if db is not None:db.close()
        db=ro(name)
        setattr(_reader,name,(identity,db))
    try:
        db.execute('BEGIN')
        yield db
        db.rollback()
    except BaseException:
        delattr(_reader,name)
        db.close()
        raise

@lru_cache(maxsize=192)
def final_preview(db,sid,tid,final):
    item=db.execute("""SELECT item_json FROM thread_items WHERE thread_id=? AND turn_id=?
        AND item_id=? AND item_type='agentMessage'""",(sid,tid,final)).fetchone()
    if not item:raise LookupError()
    j=json.loads(item[0])
    text=j.get('text') or ''
    waiting=bool(j.get('questions')) or asks(text)
    if not text and j.get('questions'):text=j['questions'][0].get('title','')
    return waiting,brief(text)

def codex_children(db,edges):
    # An open relationship can outlive the actual child task.
    parents={child:parent for parent,child in edges}
    blocked_until={}
    for child,parent in parents.items():
        row=db.execute("""SELECT status,completed_at FROM thread_turns WHERE thread_id=?
            ORDER BY rollout_ordinal DESC LIMIT 1""",(child,)).fetchone()
        if not row:continue
        busy=row[0] in ('inProgress','running','queued','waitingOnUserInput','waitingOnApproval')
        end=float('inf') if busy else row[1] or 0
        while parent and blocked_until.get(parent,0)<end:
            blocked_until[parent]=end
            parent=parents.get(parent)
    return blocked_until

def codex():
    states={}; latest=(0,'')
    with snapshot('state_5.sqlite') as db:
        edges=db.execute("""SELECT e.parent_thread_id,e.child_thread_id FROM thread_spawn_edges e
            JOIN threads t ON t.id=e.child_thread_id WHERE t.archived=0 AND e.status='open'""").fetchall()
        config=Path(__file__).with_name('dual-codex.enabled')
        owner_filter=''
        params=()
        if config.is_file():
            owner=json.loads(config.read_text())['Codex']
            db.create_function('owner_hash',1,lambda uid:hashlib.sha256(uid.encode()).hexdigest() if uid else None)
            owner_filter=' AND owner_hash(t.creator_user_id)=? '
            params=(owner,)
        threads=db.execute("""SELECT t.id,r.first_unread_turn,r.last_published_turn FROM threads t
            LEFT JOIN thread_read_receipts r ON r.thread_id=t.id
            WHERE t.archived=0 AND t.source IN ('vscode','cli') AND t.agent_role IS NULL
            """+owner_filter+" ORDER BY updated_at DESC LIMIT 128",params).fetchall()
    with snapshot('thread_history_1.sqlite') as db:
        active=codex_children(db,edges)
        children={child for _,child in edges}
        for sid,unread,published in threads:
            if sid in children:continue
            row=db.execute("""SELECT turn_id,status,started_at,completed_at,final_agent_item_id
                FROM thread_turns WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1""",(sid,)).fetchone()
            if not row:continue
            tid,status,start,end,final=row
            # Receipts can still refer to the previous turn while a new one runs.
            viewed=published==tid and not unread
            if status=='completed' and final:
                try:waiting,preview=final_preview(db,sid,tid,final)
                except LookupError:continue
                if not waiting and active.get(sid,0)>(end or start or 0):continue
                stamp=end or start or 0
                if stamp>latest[0] and preview:latest=(stamp,preview,sid)
                states[sid]=Event(tid,'wait' if waiting else 'done',stamp,preview,bool(unread),viewed)
            elif status in ('inProgress','waitingOnApproval','waitingOnUserInput'):
                # Only explicit question/approval events, not ordinary long-running tools.
                request=db.execute("""SELECT item_id,item_type,item_json,created_at_ms FROM thread_items
                    WHERE thread_id=? AND turn_id=? AND item_type IN
                    ('agentMessage','userMessage','requestUserInput','approvalRequest','userInputRequest',
                     'requestApproval','commandExecution','mcpToolCall','fileChange')
                    ORDER BY rollout_ordinal DESC LIMIT 1""",(sid,tid)).fetchone()
                marker=Path(__file__).with_name('signals')/(hashlib.sha256(tid.encode()).hexdigest()+'.pending')
                j=json.loads(request[2]) if request and request[1]!='userMessage' else {}
                resolved=(status=='inProgress' and request and request[1]!='agentMessage' and
                          j.get('status') in ('completed','approved','denied','rejected','answered',
                                              'declined','cancelled','canceled','failed','interrupted'))
                if marker.is_file():
                    issued=marker.stat().st_mtime
                    settled=resolved and request[1] in ('approvalRequest','requestApproval','requestUserInput','userInputRequest')
                    if not settled and time.time()-issued<86400 and (not request or request[3]/1000<=issued):
                        states[sid]=Event(str(issued),'wait',issued,'승인 요청',viewed=viewed)
                        continue
                if not request:continue
                ident,kind,_,ms=request
                waiting=(status!='inProgress' or j.get('questions') or (kind=='agentMessage' and
                    j.get('delivery')=='async' and asks(j.get('text') or '')) or
                    j.get('status') in ('waitingOnApproval','waitingOnUserInput','pendingApproval','awaitingApproval')
                    or kind in ('requestUserInput','approvalRequest','userInputRequest','requestApproval'))
                if waiting and not resolved:
                    body=(j.get('questions') or [{}])[0].get('title') or j.get('text') or '확인 요청'
                    states[sid]=Event(ident,'wait',ms/1000,brief(body),viewed=viewed)
            if status!='completed' and (start or 0)>latest[0]:
                prev=db.execute("""SELECT t.completed_at,json_extract(i.item_json,'$.text')
                    FROM thread_turns t JOIN thread_items i ON i.thread_id=t.thread_id AND i.turn_id=t.turn_id
                    AND i.item_id=t.final_agent_item_id WHERE t.thread_id=? AND t.status='completed'
                    AND i.item_type='agentMessage' ORDER BY t.rollout_ordinal DESC LIMIT 1""",(sid,)).fetchone()
                if prev and prev[1] and (prev[0] or 0)>latest[0]:latest=(prev[0],brief(prev[1]),sid)
    return states,latest

_tasks={}
def claude_tasks(path):
    """Incremental index of real agent launches and terminal events, not chat text."""
    info=path.stat()
    offset,ident,started,finished=_tasks.get(path,(0,None,{},{}))
    if ident!=info.st_ino or info.st_size<offset:
        offset,started,finished=0,{},{}
    if info.st_size!=offset:
        with path.open('rb') as stream:
            stream.seek(offset)
            for line in stream:
                if not line.endswith(b'\n'):break
                offset+=len(line)
                if b'async_launched' not in line and b'task-notification' not in line:continue
                try:
                    item=json.loads(line)
                    at=datetime.fromisoformat(item['timestamp'].replace('Z','+00:00')).timestamp()
                except (ValueError,KeyError,TypeError,AttributeError):continue
                result=item.get('toolUseResult')
                if isinstance(result,dict) and result.get('status')=='async_launched' and result.get('agentId'):
                    started[result['agentId']]=at
                elif item.get('type')=='queue-operation' and item.get('operation')=='enqueue':
                    content=item.get('content')
                    if not isinstance(content,str) or not content.startswith('<task-notification>'):continue
                    task=re.search(r'<task-id>([\w-]+)</task-id>',content)
                    if task and re.search(r'<status>(completed|failed|stopped|killed|cancelled|canceled)</status>',content):
                        finished.setdefault(task[1],at)
        _tasks[path]=offset,info.st_ino,started,finished
    return started,finished

def claude_children(session,stamp):
    sid=session.get('sessionId','')
    if not re.fullmatch('[a-fA-F0-9-]{36}',sid):return False
    since=(session.get('startedAt') or 0)/1000
    for path in (CLAUDE/'projects').glob('*/'+sid+'.jsonl'):
        starts,ends=claude_tasks(path)
        folder=path.with_suffix('')/'subagents'
        for agent,start in starts.items():
            if start<since or not re.fullmatch(r'[\w-]+',agent):continue
            end=ends.get(agent,0)
            if end>=start:
                # Do not replay a handoff message after the worker finishes.
                if stamp<end:return True
                continue
            meta=folder/('agent-'+agent+'.meta.json')
            if not meta.is_file() or not json.loads(meta.read_bytes()).get('finished'):return True
        for meta in folder.glob('agent-*.meta.json'):
            if meta.stat().st_mtime<since:continue
            agent=meta.name[6:-10]
            if agent in starts:continue
            if not json.loads(meta.read_bytes()).get('finished'):return True
    return False

def assistant_excerpt(j):
    sid=j.get('lastAssistantCliSessionId') or j.get('cliSessionId')
    uid=j.get('lastAssistantUuid')
    if not sid or not uid or not re.fullmatch('[a-fA-F0-9-]{36}',sid):return ''
    for path in (CLAUDE/'projects').glob('*/'+sid+'.jsonl'):
        with path.open('rb') as f:
            f.seek(max(0,path.stat().st_size-512*1024))
            for line in reversed(f.read().splitlines()):
                if uid.encode() not in line:continue
                try:item=json.loads(line)
                except ValueError:continue
                if item.get('uuid')!=uid or item.get('type')!='assistant':continue
                return ' '.join(x.get('text','') for x in item.get('message',{}).get('content',[])
                                if isinstance(x,dict) and x.get('type')=='text')
    return ''

@lru_cache(maxsize=256)
def session_fields(path,mtime,size,created):
    # Retain only notification metadata, not full session documents.
    j=json.loads(Path(path).read_bytes())
    fields=('entrypoint sessionId status statusUpdatedAt startedAt isArchived recordKind '
            'cliSessionId lastTurnEdgeAt lastFocusedAt lastAssistantUuid postTurnSummaryFor '
            'lastAssistantCliSessionId interruptedAwaitingPerson lastActivityAt latestUserFrameAt')
    result={k:j[k] for k in fields.split() if k in j}
    s=j.get('postTurnSummary') or {}
    result['postTurnSummary']={k:s[k] for k in (
        'summarizes_uuid','status_detail','asks_user','needs_action','status_category') if k in s}
    return result

def sessions(folder):
    # Windows provides timestamps and size in the directory enumeration itself.
    if not folder.is_dir():return
    with os.scandir(folder) as entries:
        for entry in entries:
            if not entry.name.lower().endswith('.json') or not entry.is_file():continue
            try:
                stat=entry.stat()
                yield session_fields(entry.path,stat.st_mtime_ns,stat.st_size,stat.st_ctime_ns)
            except FileNotFoundError:continue

def claude(foreground=False):
    states={};latest=(0,'')
    selected=None
    newest_focus=0
    live={}
    for s in sessions(CLAUDE/'sessions'):
        if s.get('entrypoint')=='claude-desktop':live[s.get('sessionId')]=s
    if not DESKTOP.is_dir():raise FileNotFoundError()
    for j in (j for folder in DESKTOP.glob('*/*') for j in sessions(folder)):
        if j.get('isArchived') or j.get('recordKind')!='ccd':continue
        sid=j['sessionId']
        session=live.get(j.get('cliSessionId'),{})
        status=session.get('status','')
        stamp=(j.get('lastTurnEdgeAt') or 0)/1000
        focused=(j.get('lastFocusedAt') or 0)/1000
        # lastFocusedAt records selection, not ongoing visibility. Include busy
        # sessions in the ranking so an older background completion cannot win.
        if focused>newest_focus:
            newest_focus,selected=focused,sid
        elif focused==newest_focus:
            selected=None
        uid=j.get('lastAssistantUuid')
        s=j.get('postTurnSummary') or {}
        current=uid and uid in (s.get('summarizes_uuid'),j.get('postTurnSummaryFor'))
        preview=brief(s.get('status_detail')) if current else ''
        raw=''
        if not preview and uid and stamp>time.time()-86400 and status=='idle':
            raw=assistant_excerpt(j)
            preview=brief(raw)
        if status in ('waiting','blocked','needs_input','waiting_for_input','permission','awaiting_input') or (
                j.get('interruptedAwaitingPerson') and status not in ('busy','running','working','cancelled','canceled')):
            ts=(session.get('statusUpdatedAt') or j.get('lastActivityAt') or 0)/1000
            states[sid]=Event(str(ts),'wait',ts,'입력 또는 승인 요청',viewed=0<ts<=focused)
        elif (status not in ('busy','running','working') and (current or raw) and stamp and
              stamp*1000>=(j.get('latestUserFrameAt') or 0)):
            waiting=(s.get('asks_user') or s.get('needs_action') or s.get('status_category')=='blocked') if current else asks(raw)
            if not waiting and session and claude_children(session,stamp):continue
            states[sid]=Event(uid,'wait' if waiting else 'done',stamp,preview,viewed=stamp<=focused)
        if preview and stamp>latest[0]:latest=(stamp,preview,sid)
    if foreground and selected in states and states[selected].kind=='done':
        states[selected]=replace(states[selected],viewed=True)
    return states,latest

class Monitor:
    def __init__(self):
        self.previous={}
        self.markers={}
        self.latest={}
        self.errors=set()
        self.started=time.time()

    def row(self,name,kind=None):
        states=self.previous.get(name,{})
        pending=[sid for sid,k in self.markers.get(name,{}).items()
                 if sid in states and (not kind or k==kind)]
        if pending:
            sid=max(pending,key=lambda key:states[key].ts)
            e=states[sid]
            return e.ts,e.preview or ('확인 요청' if e.kind=='wait' else '작업 완료'),sid
        return self.latest.get(name,(0,'',None))

    def opened(self,name,sid):
        # Opening a session acknowledges completion, never a pending decision.
        marks=self.markers.get(name,{})
        if marks.get(sid)=='done':marks.pop(sid)

    def update(self,name,states,latest):
        old=self.previous.get(name)
        marks=self.markers.setdefault(name,{})
        for sid in list(marks):
            if sid not in states:marks.pop(sid)
        changed=False
        for sid,e in states.items():
            prior=(old or {}).get(sid)
            # A direct visit updates only the receipt, not the message key.
            if e.kind=='done' and e.viewed:
                marks.pop(sid,None)
                continue
            if prior and prior.key==e.key and prior.kind==e.kind:
                continue
            recent=e.ts>=self.started-1
            if (old is not None and recent) or (old is None and
                (e.unread or (e.kind=='wait' and e.ts>self.started-86400))):
                marks[sid]=e.kind
                changed |= old is not None and recent
            else:marks.pop(sid,None)
        self.previous[name]=states
        if latest[1] and latest[0]>=self.latest.get(name,(0,''))[0]:self.latest[name]=latest
        return changed

def session_url(name,sid):
    if name=='Claude' and re.fullmatch(r'local_[A-Za-z0-9-]{1,64}',sid):
        return 'claude://code/continue?session='+sid
    if name=='Codex' and re.fullmatch(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',sid):
        return 'codex://threads/'+sid
    raise ValueError('Unsupported session')
