"""Codex PermissionRequest observer. Never returns a permission decision."""
import json,sys,time,hashlib
from pathlib import Path

def signal(payload):
    if payload.get('hook_event_name')!='PermissionRequest':return
    turn=payload.get('turn_id')
    if not turn:return
    folder=Path(__file__).with_name('signals')
    folder.mkdir(exist_ok=True)
    stamp=time.time()
    for old in folder.glob('*.pending'):
        if stamp-old.stat().st_mtime>86400:old.unlink(missing_ok=True)
    (folder/(hashlib.sha256(turn.encode()).hexdigest()+'.pending')).touch()

if __name__=='__main__':
    try:signal(json.load(sys.stdin.buffer))
    except Exception:pass
