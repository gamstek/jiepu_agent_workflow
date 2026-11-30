"""Single-worker persistent queue with explicit interruption and cancellation."""
import json
import re
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from macfin.retrieval.transport import write_json
from .contracts import Options
from .pipeline import analyze_batch
from .tools import Cancelled


def now():
    return datetime.now(timezone.utc).isoformat()


class Jobs:
    def __init__(self,settings,runner=analyze_batch):
        self.settings = settings
        settings.initialize()
        self.path = settings.data_dir/'jobs.sqlite'
        self.lock = threading.RLock()
        self.cancellations = {}
        self.executor = ThreadPoolExecutor(max_workers=1,thread_name_prefix='spectral')
        self.runner = runner
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, state TEXT NOT NULL, created TEXT, updated TEXT, detail TEXT NOT NULL)')
            db.execute("UPDATE jobs SET state='interrupted', updated=? WHERE state IN ('queued','running','cancelling')",(now(),))

    def connect(self):
        return sqlite3.connect(self.path,timeout=30)

    def get(self,jid):
        if not re.fullmatch(r'[0-9a-f]{32}',jid):
            raise KeyError(jid)
        with self.connect() as db:
            row = db.execute('SELECT state,created,updated,detail FROM jobs WHERE id=?',(jid,)).fetchone()
        if not row:
            raise KeyError(jid)
        detail = json.loads(row[3])
        if 'spectrum_ids' not in detail:
            samples = (detail.get('summary') or {}).get('samples', [])
            if len(samples) < detail.get('sample_count', 1):
                try:
                    request = json.loads((self.settings.data_dir/jid/'request.json').read_text(encoding='utf-8'))
                    samples = request.get('measurements', [])
                except (OSError, ValueError):
                    pass
            detail['spectrum_ids'] = [sample['spectrum_id'] for sample in samples if sample.get('spectrum_id')]
        return dict(job_id=jid,state=row[0],created_at=row[1],updated_at=row[2],**detail)

    def update(self,jid,*,state=None,**changes):
        with self.lock:
            record = self.get(jid)
            detail = {k:v for k,v in record.items() if k not in ('job_id','state','created_at','updated_at')}
            detail.update(changes)
            with self.connect() as db:
                db.execute('UPDATE jobs SET state=?,updated=?,detail=? WHERE id=?',
                           (state or record['state'],now(),json.dumps(detail,ensure_ascii=False),jid))

    def list(self):
        with self.connect() as db:
            rows = db.execute('SELECT id FROM jobs ORDER BY created DESC LIMIT 100').fetchall()
        return [self.get(row[0]) for row in rows]

    def submit(self,measurements,options):
        with self.lock:
            with self.connect() as db:
                pending = db.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running','cancelling')").fetchone()[0]
                if pending >= self.settings.max_pending:
                    raise ValueError('任务队列已满，请等待已有任务完成')
                jid,stamp = uuid.uuid4().hex,now()
                detail = dict(stage='等待执行',sample_count=len(measurements),
                              spectrum_ids=[sample['spectrum_id'] for sample in measurements],
                              mode=options.mode,events=[],summary=None,error=None)
                db.execute('INSERT INTO jobs VALUES (?,?,?,?,?)',(jid,'queued',stamp,stamp,json.dumps(detail,ensure_ascii=False)))
            folder = self.settings.data_dir/jid
            folder.mkdir()
            write_json(folder/'request.json',dict(measurements=measurements,options=options.model_dump()))
            self.cancellations[jid] = threading.Event()
            self.executor.submit(self.work,jid,measurements,options)
        return self.get(jid)

    def work(self,jid,measurements,options):
        cancelled = self.cancellations[jid]
        def progress(stage,sid):
            if cancelled.is_set():
                raise Cancelled('Task cancelled')
            record = self.get(jid)
            events = (record.get('events',[]) + [dict(at=now(),stage=stage,spectrum_id=sid)])[-100:]
            self.update(jid,stage=stage,current_spectrum_id=sid,events=events)
        try:
            if cancelled.is_set():
                raise Cancelled('Task cancelled before execution')
            self.update(jid,state='running',stage='开始处理')
            summary = self.runner(measurements,options,self.settings,self.settings.data_dir/jid,progress,cancelled.is_set)
            if cancelled.is_set():
                raise Cancelled('Task cancelled')
            self.update(jid,state=summary['status'],stage='处理完成',summary=summary)
        except Cancelled:
            self.update(jid,state='cancelled',stage='已取消')
        except Exception as exc:
            self.update(jid,state='error',stage='处理失败',error=f'{type(exc).__name__}: {exc}')

    def cancel(self,jid):
        record = self.get(jid)
        if record['state'] in ('queued','running','cancelling'):
            self.cancellations[jid].set()
            self.update(jid,state='cancelling',stage='等待当前操作停止')
        return self.get(jid)

    def artifact(self,jid,path):
        self.get(jid)
        root = (self.settings.data_dir/jid).resolve()
        target = (root/path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise FileNotFoundError(path)
        return target

    def close(self):
        for event in self.cancellations.values():
            event.set()
        self.executor.shutdown(wait=True,cancel_futures=True)
