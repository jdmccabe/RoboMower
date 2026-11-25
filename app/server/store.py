"""Local observation storage. Demo observations always have a separate source."""
import json
from contextlib import contextmanager
from pathlib import Path
import sqlite3

LATEST_SCHEDULE_EXCEPTION = (
    "FROM commands WHERE mower_id=? AND json_extract(payload,'$.kind')='ScheduleException' "
    "AND json_extract(payload,'$.status') NOT IN ('not_sent','rejected') ORDER BY rowid DESC LIMIT 1"
)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS observations "
                       "(id INTEGER PRIMARY KEY, source TEXT NOT NULL, "
                       "mower_id TEXT NOT NULL, observed_at TEXT NOT NULL, payload TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS observation_source ON observations(source, mower_id, id)")
            db.execute("CREATE TABLE IF NOT EXISTS commands "
                       "(id TEXT PRIMARY KEY, mower_id TEXT NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
            db.execute('CREATE TABLE IF NOT EXISTS schedule_events (id TEXT PRIMARY KEY,mower_id TEXT NOT NULL,'
                       'start_ms INTEGER NOT NULL,end_ms INTEGER NOT NULL,state TEXT NOT NULL,command_id TEXT,payload TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS schedule_events_due ON schedule_events(state,mower_id,start_ms)')
            db.execute('CREATE TABLE IF NOT EXISTS automation_control (id INTEGER PRIMARY KEY CHECK(id=1),'
                       'paused INTEGER NOT NULL CHECK(paused IN (0,1)),revision INTEGER NOT NULL,changed_at TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS weather_rules (mower_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,'
                       'enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),due_ms INTEGER NOT NULL,payload TEXT NOT NULL,last_check TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS growth_profiles (mower_id TEXT NOT NULL,scope INTEGER NOT NULL,'
                       'revision INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(mower_id,scope))')
            db.execute("CREATE TABLE IF NOT EXISTS details "
                       "(mower_id TEXT NOT NULL, kind TEXT NOT NULL, resource_key TEXT NOT NULL, payload TEXT NOT NULL, "
                       "PRIMARY KEY(mower_id,kind,resource_key))")
            db.execute("CREATE TABLE IF NOT EXISTS maintenance "
                       "(id TEXT PRIMARY KEY, source TEXT NOT NULL, mower_id TEXT NOT NULL, payload TEXT NOT NULL)")
            db.execute('CREATE TABLE IF NOT EXISTS app_preferences (id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS recovery_rule_drafts (source TEXT NOT NULL,mower_id TEXT NOT NULL,'
                       'error_code INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(source,mower_id,error_code))')
            db.execute('CREATE TABLE IF NOT EXISTS activity_cursors (source TEXT NOT NULL,mower_id TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(source,mower_id))')
            db.execute('CREATE TABLE IF NOT EXISTS activity_events (id TEXT PRIMARY KEY,source TEXT NOT NULL,mower_id TEXT NOT NULL,observed_at TEXT NOT NULL,notice INTEGER NOT NULL,read_at TEXT,payload TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS activity_source ON activity_events(source,mower_id)')
            if 'desktop_at' not in {r[1] for r in db.execute('PRAGMA table_info(activity_events)')}:
                db.execute('ALTER TABLE activity_events ADD COLUMN desktop_at TEXT')
            db.execute('CREATE TABLE IF NOT EXISTS ground_notes(id TEXT PRIMARY KEY,source TEXT NOT NULL,mower_id TEXT NOT NULL,payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS archived_messages(mower_id TEXT NOT NULL,fingerprint TEXT NOT NULL,mower_time REAL NOT NULL,first_seen_at TEXT NOT NULL,last_seen_at TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(mower_id,fingerprint))')
            db.execute('CREATE TABLE IF NOT EXISTS message_cache_index(mower_id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS native_telemetry(capture_id TEXT PRIMARY KEY,mower_id TEXT NOT NULL,map_sha256 TEXT,observed_at TEXT NOT NULL,sample_count INTEGER NOT NULL,fingerprint TEXT NOT NULL,payload TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS native_telemetry_mower ON native_telemetry(mower_id,map_sha256,observed_at)')
            db.execute('CREATE TABLE IF NOT EXISTS native_collector_logs (serial_number INTEGER NOT NULL,sha256 TEXT NOT NULL,'
                       'imported_at TEXT NOT NULL,sample_count INTEGER NOT NULL,raw_ms_span INTEGER,payload TEXT NOT NULL,'
                       'PRIMARY KEY(serial_number,sha256))')
            db.execute('CREATE TABLE IF NOT EXISTS firmware_jobs(id TEXT PRIMARY KEY,mower_id TEXT NOT NULL,'
                       'status TEXT NOT NULL,revision INTEGER NOT NULL,created_at TEXT NOT NULL,payload TEXT NOT NULL)')
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS firmware_job_owner ON firmware_jobs((1)) "
                       "WHERE status IN ('reserved','running','uncertain')")
            db.execute('CREATE TABLE IF NOT EXISTS firmware_inspections(id TEXT PRIMARY KEY,job_id TEXT NOT NULL,'
                       'status TEXT NOT NULL,payload TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS firmware_inspections_job ON firmware_inspections(job_id)')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def append(self, snapshot):
        if snapshot['source'] not in ('demo', 'cloud'):
            raise ValueError('Only identified observation sources can be recorded')
        with self.connect() as db:
            db.execute("INSERT INTO observations(source,mower_id,observed_at,payload) VALUES(?,?,?,?)",
                       (snapshot['source'], snapshot['mower']['id'], snapshot['observed_at'],
                        json.dumps(snapshot, separators=(',', ':'))))

    def recent(self, source, mower_id, limit=100):
        with self.connect() as db:
            rows = db.execute("SELECT payload FROM observations WHERE source=? AND mower_id=? "
                              "ORDER BY id DESC LIMIT ?", (source, mower_id, limit)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def count(self, source, mower_id):
        with self.connect() as db:
            return db.execute("SELECT COUNT(*) FROM observations WHERE source=? AND mower_id=?",
                              (source, mower_id)).fetchone()[0]

    def claim_command(self, command):
        """Persist before submission; the same ID can never submit twice."""
        with self.connect() as db:
            return self.claim_command_in(db,command)

    @staticmethod
    def claim_command_in(db,command):
        if not db.in_transaction:db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT payload FROM commands WHERE id=?',(command['id'],)).fetchone()
        if prior:
            existing=json.loads(prior[0])
            if any(existing[k]!=command[k] for k in ('mower_id','kind','params')):
                raise ValueError('This request ID belongs to a different command. Nothing was resubmitted.')
            return False,existing
        Store.require_no_firmware_job_in(db,command['mower_id'],command)
        values = (command['id'],command['mower_id'],command['created_at'],json.dumps(command))
        insert = 'INSERT OR IGNORE INTO commands(id,mower_id,created_at,payload)'
        if command['kind']=='ScheduleException':
            result = db.execute(
                f'{insert} SELECT ?,?,?,? WHERE (SELECT id {LATEST_SCHEDULE_EXCEPTION}) IS ?',
                (*values,command['mower_id'],command['params']['expected_exception_id']))
        else:
            result = db.execute(f'{insert} VALUES(?,?,?,?)',values)
        row = db.execute('SELECT payload FROM commands WHERE id=?',(command['id'],)).fetchone()
        if row is None: raise ValueError('The latest exception changed. Review it before applying another.')
        existing = json.loads(row[0])
        if any(existing[k] != command[k] for k in ('mower_id','kind','params')):
            raise ValueError('This request ID belongs to a different command. Nothing was resubmitted.')
        return result.rowcount == 1, existing

    @staticmethod
    def active_firmware_job_in(db,mower_id=None):
        query="SELECT id,status FROM firmware_jobs WHERE status IN ('reserved','running','uncertain')"
        return db.execute(query+(' AND mower_id=?' if mower_id else '')+' LIMIT 1',
                          (mower_id,) if mower_id else ()).fetchone()

    @staticmethod
    def require_no_firmware_job_in(db,mower_id,command=None):
        if command and command.get('kind')=='Pause' and 'automation_revision' not in command:return
        if Store.active_firmware_job_in(db,mower_id):
            raise ValueError('A firmware job is active or unresolved. Review it before sending another mower command.')

    def update_command(self, command_id, **changes):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload FROM commands WHERE id=?',(command_id,)).fetchone()
            if not row: raise ValueError('Command not found.')
            command = {**json.loads(row[0]), **changes}
            if changes.get('status')=='submitting':self.require_no_firmware_job_in(db,command['mower_id'],command)
            db.execute('UPDATE commands SET payload=? WHERE id=?',(json.dumps(command),command_id))
        return command

    @staticmethod
    def automation_control_in(db):
        row = db.execute('SELECT paused,revision,changed_at FROM automation_control WHERE id=1').fetchone()
        if row is None:
            return {'paused':False,'revision':0,'changed_at':None}
        return {'paused':bool(row[0]),'revision':row[1],'changed_at':row[2]}

    def automation_control(self):
        with self.connect() as db:
            return self.automation_control_in(db)

    def set_automation_paused(self, paused, expected_revision, changed_at):
        if type(paused) is not bool:
            raise ValueError('Choose whether automations should be paused.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            current = self.automation_control_in(db)
            if not paused and (type(expected_revision) is not int or expected_revision!=current['revision']):
                raise ValueError('Automation settings changed. Reload them before resuming.')
            if current['paused']==paused:
                return current
            revision = current['revision']+1
            db.execute('INSERT INTO automation_control(id,paused,revision,changed_at) VALUES(1,?,?,?) '
                       'ON CONFLICT(id) DO UPDATE SET paused=excluded.paused,revision=excluded.revision,changed_at=excluded.changed_at',
                       (int(paused),revision,changed_at))
            return {'paused':paused,'revision':revision,'changed_at':changed_at}

    @staticmethod
    def weather_rule_current_in(db,mower_id,revision):
        return db.execute('SELECT 1 FROM weather_rules WHERE mower_id=? AND revision=? AND enabled=1',
                          (mower_id,revision)).fetchone() is not None

    def begin_automated_submission(self, command_id, revision, before, **details):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload FROM commands WHERE id=?',(command_id,)).fetchone()
            if not row:
                raise ValueError('Command not found.')
            command = json.loads(row[0])
            if command['status']!='preparing':
                return False
            control = self.automation_control_in(db)
            weather_revision=command.get('weather_rule_revision')
            message=None
            if self.active_firmware_job_in(db,command['mower_id']):
                message='A firmware job is active or unresolved. No automated command was sent.'
            elif control['paused']:
                message='Automations paused before submission.'
            elif revision!=control['revision']:
                message='Automation settings changed before submission.'
            elif weather_revision is not None and not self.weather_rule_current_in(db,command['mower_id'],weather_revision):
                message='The weather rule changed before submission.'
            if message:
                command.update(before=before,status='not_sent',message=message)
            else:
                command.update(before=before,status='submitting',message='Submitting once to Husqvarna.',**details)
            db.execute('UPDATE commands SET payload=? WHERE id=?',(json.dumps(command),command_id))
            return message is None

    def command(self, command_id, mower_id):
        with self.connect() as db:
            row = db.execute('SELECT payload FROM commands WHERE id=? AND mower_id=?',(command_id,mower_id)).fetchone()
        return json.loads(row[0]) if row else None

    def commands(self, mower_id, limit=20):
        with self.connect() as db:
            rows = db.execute('SELECT payload FROM commands WHERE mower_id=? ORDER BY rowid DESC LIMIT ?',
                              (mower_id,limit)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def latest_schedule_exception(self, mower_id):
        with self.connect() as db:
            row = db.execute(f'SELECT payload {LATEST_SCHEDULE_EXCEPTION}',(mower_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def latest_profile_activation(self,mower_id):
        with self.connect() as db:
            row=db.execute("SELECT payload FROM commands WHERE mower_id=? AND json_extract(payload,'$.kind')='ActivateProfile' "
                           "AND json_extract(payload,'$.status') IN ('submitting','accepted','uncertain') ORDER BY rowid DESC LIMIT 1",
                           (mower_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def mark_interrupted_commands(self, command_id=None):
        with self.connect() as db:
            rows = (db.execute('SELECT id,payload FROM commands').fetchall() if command_id is None else
                    db.execute('SELECT id,payload FROM commands WHERE id=?',(command_id,)).fetchall())
            for command_id, payload in rows:
                command = json.loads(payload)
                if command['status'] not in ('preparing','submitting'): continue
                was_submitting = command['status'] == 'submitting'
                command.update(status='uncertain' if was_submitting else 'not_sent',
                    message='Submission was interrupted. Check status before sending another command.' if was_submitting else
                            'The request was interrupted before submission.')
                db.execute('UPDATE commands SET payload=? WHERE id=?',(json.dumps(command),command_id))

    def detail(self, mower_id, kind, key):
        with self.connect() as db:
            row=db.execute('SELECT payload FROM details WHERE mower_id=? AND kind=? AND resource_key=?',
                           (mower_id,kind,key)).fetchone()
        return json.loads(row[0]) if row else None

    def save_detail(self, mower_id, kind, key, result):
        with self.connect() as db:
            db.execute('INSERT INTO details(mower_id,kind,resource_key,payload) VALUES(?,?,?,?) '
                       'ON CONFLICT(mower_id,kind,resource_key) DO UPDATE SET payload=excluded.payload',
                       (mower_id,kind,key,json.dumps(result)))

    def all_details(self,mower_id):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM details WHERE mower_id=? ORDER BY kind,resource_key',(mower_id,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def iterate(self,source,mower_id):
        with self.connect() as db:
            cursor=db.execute('SELECT payload FROM observations WHERE source=? AND mower_id=? ORDER BY id',(source,mower_id))
            while rows:=cursor.fetchmany(100):
                for row in rows: yield json.loads(row[0])

    def maintenance(self,source,mower_id):
        with self.connect() as db:
            rows=db.execute('SELECT payload FROM maintenance WHERE source=? AND mower_id=? ORDER BY rowid DESC',(source,mower_id)).fetchall()
        return sorted((json.loads(row[0]) for row in rows),key=lambda r:r['performed_on'],reverse=True)

    def add_maintenance(self,source,mower_id,entry):
        with self.connect() as db:
            previous=db.execute('SELECT source,mower_id,payload FROM maintenance WHERE id=?',(entry['id'],)).fetchone()
            if previous:
                if previous[0:2]!=(source,mower_id) or any(json.loads(previous[2]).get(k)!=entry.get(k) for k in ('category','performed_on','note','due_on')):
                    raise ValueError('This record ID already belongs to another maintenance entry.')
                return
            db.execute('INSERT INTO maintenance(id,source,mower_id,payload) VALUES(?,?,?,?)',(entry['id'],source,mower_id,json.dumps(entry)))

    def remove_maintenance(self,source,mower_id,entry_id):
        with self.connect() as db:
            db.execute('DELETE FROM maintenance WHERE source=? AND mower_id=? AND id=?',(source,mower_id,entry_id))
