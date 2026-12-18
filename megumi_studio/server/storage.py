"""Local SQLite persistence: session tree, snapshots, endings and AI presets.

Nothing here leaves the machine. API keys are excluded from preset writes and only ever
returned in a masked form through the HTTP API.
"""
from contextvars import ContextVar
import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

from megumi_studio.desktop import paths

DATA = paths.user_data_dir()
DB = paths.database_path()
LOCK = threading.RLock()

DEFAULTS = (
    ('ollama', '本地 Ollama', 'http://localhost:11434/v1', 'qwen2.5:7b', ''),
    ('openai', 'OpenAI 兼容', 'https://api.openai.com/v1', 'gpt-4o-mini', ''),
)


def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    return db


@contextmanager
def open_db():
    with LOCK:
        c = connect()
        try:
            yield c
            c.commit()
        finally:
            c.close()


def init():
    with open_db() as db:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS sessions(
                id TEXT PRIMARY KEY, parent TEXT, branch_round INTEGER DEFAULT 0,
                template TEXT, role TEXT, seed INTEGER,
                scenario TEXT, ui TEXT, log TEXT DEFAULT '[]',
                score REAL DEFAULT 0, created REAL);
            CREATE TABLE IF NOT EXISTS timeline_nodes(
                id TEXT PRIMARY KEY, parent TEXT, branch_round INTEGER DEFAULT 0,
                template TEXT, role TEXT, seed INTEGER, created REAL);
            CREATE TABLE IF NOT EXISTS snapshots(
                session TEXT, round INTEGER, state TEXT,
                PRIMARY KEY(session, round));
            CREATE TABLE IF NOT EXISTS unlocked_endings(
                template TEXT, key TEXT, unlocked INTEGER DEFAULT 0,
                PRIMARY KEY(template, key));
            CREATE TABLE IF NOT EXISTS endings(
                template TEXT, key TEXT, unlocked INTEGER DEFAULT 0,
                PRIMARY KEY(template, key));
            CREATE TABLE IF NOT EXISTS ai_presets(
                id TEXT PRIMARY KEY, label TEXT, base_url TEXT,
                model TEXT, api_key TEXT);
        ''')
        # One-time migration of databases created before the tree/gallery tables.
        db.execute('INSERT OR IGNORE INTO timeline_nodes '
                   'SELECT id,parent,branch_round,template,role,seed,created FROM sessions')
        db.execute('INSERT OR IGNORE INTO unlocked_endings '
                   'SELECT template,key,unlocked FROM endings')
        for row in DEFAULTS:
            db.execute('INSERT OR IGNORE INTO ai_presets VALUES (?,?,?,?,?)', row)
    return DB


temporary_saves=ContextVar('temporary_saves',default=None)


def seat_slot(template, *, public, data=None):
    """Private checkpoint per world and declared slot. No client file paths."""
    if public:
        slots=temporary_saves.get()
        if slots is None:
            return None
        if data is not None:
            if template not in slots and len(slots)>=8:
                raise ValueError('save capacity exceeded')
            slots[template]=data
        return slots.get(template)
    with open_db() as db:
        db.execute('CREATE TABLE IF NOT EXISTS seat_saves(template TEXT PRIMARY KEY, data TEXT NOT NULL)')
        if data is not None:
            db.execute('INSERT OR REPLACE INTO seat_saves VALUES (?,?)',(template,data))
        row=db.execute('SELECT data FROM seat_saves WHERE template=?',(template,)).fetchone()
        return row[0] if row else None


def new_id():
    return secrets.token_urlsafe(18)


def save_session(id, *, parent=None, branch_round=0, template='', role='', seed=0,
                 scenario='', ui='', log=None, score=0.):
    with open_db() as db:
        now = time.time()
        db.execute('''INSERT OR REPLACE INTO sessions
            (id,parent,branch_round,template,role,seed,scenario,ui,log,score,created)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
            (id, parent, branch_round, template, role, seed, scenario, ui,
             json.dumps(log or [], ensure_ascii=False), score, now))
        db.execute('''INSERT OR REPLACE INTO timeline_nodes
            (id,parent,branch_round,template,role,seed,created)
            VALUES (?,?,?,?,?,?,?)''',
            (id, parent, branch_round, template, role, seed, now))


def session(id):
    with open_db() as db:
        row = db.execute('SELECT * FROM sessions WHERE id=?', (id,)).fetchone()
    return dict(row) if row else None


def append_log(id, record, score):
    with open_db() as db:
        row = db.execute('SELECT log FROM sessions WHERE id=?', (id,)).fetchone()
        if row is None:
            return
        log = json.loads(row['log'])
        log.append(record)
        db.execute('UPDATE sessions SET log=?, score=? WHERE id=?',
                   (json.dumps(log, ensure_ascii=False), score, id))


def save_snapshot(id, round_no, world_state, score):
    with open_db() as db:
        db.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?,?)',
                   (id, round_no, json.dumps(dict(world=world_state, score=score),
                                            ensure_ascii=False)))


def snapshot(id, round_no):
    with open_db() as db:
        row = db.execute('SELECT state FROM snapshots WHERE session=? AND round=?',
                         (id, round_no)).fetchone()
    return json.loads(row['state']) if row else None


def latest_snapshot(id):
    with open_db() as db:
        row = db.execute('SELECT round,state FROM snapshots WHERE session=? '
                         'ORDER BY round DESC LIMIT 1', (id,)).fetchone()
    return (row['round'], json.loads(row['state'])) if row else (0, None)


def branch(parent, round_no):
    """Create a parallel child session whose log and world state stop at round_no."""
    with open_db() as db:
        row = db.execute('SELECT * FROM sessions WHERE id=?', (parent,)).fetchone()
    if row is None:
        return None
    snap = snapshot(parent, round_no)
    if snap is None:
        return None
    id = new_id()
    log = json.loads(row['log'])[:round_no]
    save_session(id, parent=parent, branch_round=round_no, template=row['template'],
                 role=row['role'], seed=row['seed'], scenario=row['scenario'],
                 ui=row['ui'], log=log, score=snap['score'])
    save_snapshot(id, round_no, snap['world'], snap['score'])
    return dict(id=id, parent=parent, round=round_no, log=log, world=snap['world'],
                score=snap['score'], template=row['template'], role=row['role'],
                seed=row['seed'], scenario=row['scenario'], ui=row['ui'])


def lineage(id):
    """Flat tree path from the root to this node (for the timeline UI)."""
    chain = []
    seen = set()
    with open_db() as db:
        while id and id not in seen:
            seen.add(id)
            row = db.execute('SELECT id,parent,branch_round FROM timeline_nodes WHERE id=?',
                             (id,)).fetchone()
            if not row:
                break
            chain.append(dict(row))
            id = row['parent']
    return list(reversed(chain))


def ensure_endings(template, keys):
    with open_db() as db:
        for key in keys:
            for table in ('endings', 'unlocked_endings'):
                db.execute(f'INSERT OR IGNORE INTO {table}(template,key) VALUES (?,?)',
                           (template, key))


def unlock(template, keys):
    with open_db() as db:
        for key in keys:
            for table in ('endings', 'unlocked_endings'):
                db.execute(f'UPDATE {table} SET unlocked=1 WHERE template=? AND key=?',
                           (template, key))


def ending_progress(template, keys):
    ensure_endings(template, keys)
    with open_db() as db:
        rows = db.execute('SELECT key,unlocked FROM unlocked_endings WHERE template=?',
                          (template,)).fetchall()
    found = {r['key']: bool(r['unlocked']) for r in rows}
    return dict(unlocked=sum(found.get(k, False) for k in keys), total=len(keys),
                keys={k: found.get(k, False) for k in keys})


def mask(key):
    return '••••' + key[-4:] if key else ''


def ai_presets():
    with open_db() as db:
        rows = db.execute('SELECT * FROM ai_presets ORDER BY rowid').fetchall()
    return [dict(id=r['id'], label=r['label'], base_url=r['base_url'], model=r['model'],
                 api_key_masked=mask(r['api_key']), configured=bool(r['api_key']))
            for r in rows]


def ai_preset(id, *, reveal=False):
    with open_db() as db:
        row = db.execute('SELECT * FROM ai_presets WHERE id=?', (id,)).fetchone()
    if not row:
        return None
    out = dict(row)
    out['api_key'] = out['api_key'] if reveal else mask(out['api_key'])
    return out


def put_ai_preset(id, *, label=None, base_url=None, model=None, api_key=None):
    with open_db() as db:
        row = db.execute('SELECT * FROM ai_presets WHERE id=?', (id,)).fetchone()
        if row is None:
            return None
        db.execute('UPDATE ai_presets SET label=?,base_url=?,model=?,api_key=? WHERE id=?',
                   (label if label is not None else row['label'],
                    base_url if base_url is not None else row['base_url'],
                    model if model is not None else row['model'],
                    '', id))
    return ai_preset(id)


init()
