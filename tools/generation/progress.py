"""Optional progress reporting; never changes generation inputs or outputs."""
import json,os,sys,uuid
from datetime import datetime,timezone
from pathlib import Path

def report(completed=None,total=None,item='',activity='',attempt=None,events=None):
    name=os.environ.get('AI4AY_PROGRESS')
    if not name:
        # Older running servers already expose the child log; they need no restart.
        print('AI4AY_PROGRESS '+json.dumps(dict(key=Path(sys.argv[0]).stem,completed=completed,total=total,item=item,activity=activity,attempt=attempt,events=events,updatedAt=datetime.now(timezone.utc).isoformat()),ensure_ascii=False),flush=True)
        return
    path=Path(name);temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        state=json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        state.update(completed=completed,total=total,item=item,activity=activity,attempt=attempt,events=events,updatedAt=datetime.now(timezone.utc).isoformat())
        temp.write_text(json.dumps(state,ensure_ascii=False),encoding='utf8');os.replace(temp,path)
    except (OSError,ValueError):pass
    finally:
        try:temp.unlink(missing_ok=True)
        except OSError:pass
